"""EVREN's daily token limit, shared by every key of the account (other apps on it too).

Seen first on 2026-12-01, after the free period: HTTP 429 "Günlük token limitiniz aşıldı (tüm API anahtarlarınızın
toplamı)", about 10 M tokens a day, starting again at 00:00 UTC. Until then every request is refused, so asking
again (the classify task used to retry three times) only spends crawls and fills the table with errors. Once the
gateway says so, the gate below pauses all EVREN calls of every worker until the next reset; the classify tasks
leave the scan for ``requeue_quota_deferred`` (backend/app/classify_tasks.py), which queues it again after the reset.
The concurrency 429 ("en fazla 1 eşzamanlı istek") is a different, short wait and stays an ordinary "rate" error.
"""
from __future__ import annotations

import logging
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
