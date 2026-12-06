"""EVREN's daily token limit, shared by every key of the account (other apps on it too).

Seen first on 2026-12-01, after the free period: HTTP 429 "Günlük token limitiniz aşıldı (tüm API anahtarlarınızın
toplamı)", about 10 M tokens a day, starting again at 00:00 UTC. Until then every request is refused, so asking
again (the classify task used to retry three times) only spends crawls and fills the table with errors. Once the
gateway says so, the gate below pauses all EVREN calls of every worker until the next reset; the classify tasks
leave the scan for ``requeue_quota_deferred`` (backend/app/classify_tasks.py), which queues it again after the reset.
The concurrency 429 ("en fazla 1 eşzamanlı istek") is a different, short wait: see the concurrency gate below.
"""
from __future__ import annotations

import logging
import random
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Protocol

import redis

from common.config import Settings

log = logging.getLogger("category.ai.quota")
PAUSE_KEY = "category:evren:quota-paused-until"  # unix time the pause ends
# the 429 message for the daily limit; the concurrency limit says "eşzamanlı" and is not matched
_DAILY_WORDS = ("günlük", "daily")


def is_daily_limit(status_code: int | None, detail: str) -> bool:
    text = detail.casefold()
    return status_code == 429 and "limit" in text and any(w in text for w in _DAILY_WORDS)


class QuotaGate(Protocol):
    def paused_until(self) -> datetime | None: ...
    def pause(self, until: datetime) -> None: ...


class RedisQuotaGate:
    """The pause, kept in Redis so every worker sees it. A Redis failure never blocks a call (fails open)."""

    def __init__(self, url: str) -> None:
        self._client = redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)

    def paused_until(self) -> datetime | None:
        try:
            raw = self._client.get(PAUSE_KEY)
        except redis.RedisError:
            return None
        if raw is None:
            return None
        until = datetime.fromtimestamp(float(raw), UTC)
        return until if until > datetime.now(UTC) else None

    def pause(self, until: datetime) -> None:
        seconds = int((until - datetime.now(UTC)).total_seconds())
        if seconds <= 0:
            return
        try:
            self._client.set(PAUSE_KEY, until.timestamp(), ex=seconds)
        except redis.RedisError:
            log.warning("could not store the EVREN quota pause", exc_info=True)


class MemoryQuotaGate:
    """In-process gate for tests and offline runs."""

    def __init__(self) -> None:
        self.until: datetime | None = None

    def paused_until(self) -> datetime | None:
        return self.until if self.until and self.until > datetime.now(UTC) else None

    def pause(self, until: datetime) -> None:
        self.until = until


def quota_gate(settings: Settings) -> QuotaGate:
    return RedisQuotaGate(settings.redis_url)


# ----------------------------------------------------------------------------- concurrent requests per model
#
# The gateway also limits how many requests the account may have open on one model at a time, and lowers it when the
# model is busy: 429 "Model şu an yoğun; hesabınız bu modelde en fazla 1 eşzamanlı istek açabilir" (2 normally, 1 on
# 2026-12-06 afternoon, when it refused ~60 calls an hour). Every worker of ours (and Kulvar on the same account)
# counts. The gate below keeps our own open requests per model under the limit the gateway last stated, so a call
# waits for a free slot instead of being refused, and a refused one waits and asks again within its deadline.

INFLIGHT_KEY = "category:evren:inflight:{model}"  # sorted set: one member per open request, scored by start time
LIMIT_KEY = "category:evren:limit:{model}"        # the limit the gateway last stated
_BUSY = re.compile(r"en fazla (\d+) eşzamanlı|at most (\d+) concurrent", re.IGNORECASE)


def busy_limit(status_code: int | None, detail: str) -> int | None:
    """The gateway's stated concurrency limit when ``detail`` is its "model busy" 429, else None."""
    if status_code != 429 or is_daily_limit(status_code, detail):
        return None
    text = detail.casefold()
    if "eşzamanlı" not in text and "concurrent" not in text:
        return None
    m = _BUSY.search(detail)
    return max(1, int(next(g for g in m.groups() if g))) if m else 1


class ConcurrencyGate(Protocol):
    def acquire(self, model: str, give_up_at: float) -> str | None: ...
    def release(self, model: str, token: str) -> None: ...
    def learn(self, model: str, limit: int) -> None: ...


class RedisConcurrencyGate:
    """Open-request slots per model, shared by every worker through Redis. A slot is held for at most
    ``slot_seconds`` (a crashed worker's slot frees itself); a learned limit lasts ``learn_seconds``, then the
    default applies again. A Redis failure never blocks a call (fails open)."""

    def __init__(self, url: str, default_limit: int, slot_seconds: int = 330, learn_seconds: int = 1800,
                 client: redis.Redis | None = None) -> None:
        self._client = client or redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
        self._default, self._slot, self._learn = max(1, default_limit), slot_seconds, learn_seconds

    def limit(self, model: str) -> int:
        try:
            raw = self._client.get(LIMIT_KEY.format(model=model))
        except redis.RedisError:
            return self._default
        return max(1, int(raw)) if raw else self._default

    def acquire(self, model: str, give_up_at: float) -> str | None:
        key, token = INFLIGHT_KEY.format(model=model), uuid.uuid4().hex
        while True:
            now = time.time()
            try:
                pipe = self._client.pipeline()
                pipe.zremrangebyscore(key, 0, now - self._slot)
                pipe.zadd(key, {token: now})
                pipe.expire(key, self._slot)
                pipe.zrank(key, token)
                rank = pipe.execute()[-1]
            except redis.RedisError:
                return ""  # fail open: an empty token is released as a no-op
            if rank is not None and rank < self.limit(model):
                return token  # the earliest open requests hold the slots; a later one steps back
            self.release(model, token)
            if time.monotonic() >= give_up_at:
                return None
            time.sleep(1.0 + random.random())  # noqa: S311 - jitter, not security

    def release(self, model: str, token: str) -> None:
        if not token:
            return
        try:
            self._client.zrem(INFLIGHT_KEY.format(model=model), token)
        except redis.RedisError:
            pass

    def learn(self, model: str, limit: int) -> None:
        try:
            self._client.set(LIMIT_KEY.format(model=model), max(1, limit), ex=self._learn)
        except redis.RedisError:
            pass


class MemoryConcurrencyGate:
    """In-process gate for tests and offline runs."""

    def __init__(self, default_limit: int = 2) -> None:
        self.default, self.limits, self.open = default_limit, {}, {}

    def acquire(self, model: str, give_up_at: float) -> str | None:
        held = self.open.setdefault(model, set())
        if len(held) >= self.limits.get(model, self.default):
            return None
        token = uuid.uuid4().hex
        held.add(token)
        return token

    def release(self, model: str, token: str) -> None:
        self.open.get(model, set()).discard(token)

    def learn(self, model: str, limit: int) -> None:
        self.limits[model] = limit


def concurrency_gate(settings: Settings) -> ConcurrencyGate:
    return RedisConcurrencyGate(settings.redis_url, settings.evren_max_concurrent)
