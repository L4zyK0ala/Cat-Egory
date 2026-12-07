"""EVREN LLM gateway adapter (https://evren.ssyz.org.tr/).

What is verified and what is not is tracked in documentation/EVREN_INTEGRATION.md. In short, as of
2026-10-31 a separate working client confirmed (and Cat-egory itself on 2026-11-08):

* OpenAI-compatible ``POST {base}/v1/chat/completions`` on ``https://evren-llmapi.ssyz.org.tr``
* ``Authorization: Bearer <key>``; ``Idempotency-Key`` header accepted
* image input as ``image_url`` data URIs on vision-capable models
* error statuses 401 auth, 402 credit, 403 permission, 429 rate; 502/503/504 are transient
* since 2026-12-01 a daily token limit for the whole account (429, "Günlük token limitiniz aşıldı"), starting again
  at 00:00 UTC: answered with a pause of every EVREN call until then (``ai_providers/quota.py``)
* the response ``model`` may carry a vendor prefix (``qwen/...``)

NOT verified (therefore not relied upon): ``response_format`` / JSON mode (off by default, see
``evren_json_mode``), ``temperature`` support, a model-listing endpoint, rate limits, context sizes.
"""
from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime

import httpx

from common.timeutil import next_quota_reset

from .base import AIProvider, ProviderError
from .quota import ConcurrencyGate, QuotaGate, busy_limit, is_daily_limit
from .schemas import ClassificationInput, Completion, ProviderHealth, cached_tokens

# Models seen working through the gateway on 2026-10-31. Availability can change without notice: list what the
# gateway serves now with `python -m ai_providers.evren_probe models` (in the worker).
KNOWN_MODELS: dict[str, dict] = {
    "qwen3.8-flash-next": {"images": True, "max_output": 16384},
    "deepseek-v4.1-flash": {"images": True, "max_output": 65536},
    "gemma-4-31b": {"images": True, "max_output": 16384},
    "glm-5.3": {"images": False, "max_output": 16384},
    "qwen3-vl-30b": {"images": True, "max_output": 16384},  # listed by GET /v1/models on 2026-11-20 (vision_chat)
}
# Taken out of service. EVREN's user poll of 2-6 Nov 2026 retired mimo-v2.6-pro; requests for it are answered by
# deepseek-v4.1-flash until 2027-01-01, then fail. Our 2026-11-15 comparison agrees: the two picked the same
# primary category on 35 of 35 sites, so "mimo" results there are deepseek's.
RETIRED_MODELS: dict[str, str] = {
    "mimo-v2.6-pro": "retired by EVREN in Nov 2026; answered by deepseek-v4.1-flash until 2027-01-01, then fails",
}
_RETRY_STATUSES = (502, 503, 504)
_ERROR_KINDS = {401: "auth", 402: "credit", 403: "permission", 429: "rate"}
# Verified 2026-11-08: while the first request with an Idempotency-Key is still running, a retry with the same
# key gets HTTP 409 {"error": {"code": "conflict", "message": "bu Idempotency-Key ile bir istek zaten işleniyor"}};
# once it finishes, the same key returns its answer (HTTP 200). 425 and the message are accepted too, in case
# the gateway changes the status code.
_IN_PROGRESS_STATUSES = (409, 425)
_IN_PROGRESS_WORDS = ("işleniyor", "in progress", "processing")


class EvrenProvider(AIProvider):
    name = "evren"

    def __init__(self, *, api_key: str | None, base_url: str, model: str, timeout: float = 180.0,
                 deadline: float = 270.0, json_mode: bool = False, max_output_tokens: int = 3000,
                 max_attempts: int = 3, client: httpx.Client | None = None, quota_gate: QuotaGate | None = None,
                 quota_reset_utc_hour: int = 0, concurrency_gate: ConcurrencyGate | None = None,
                 thinking: bool | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._json_mode = json_mode
        self._thinking = thinking  # None: leave it to the key's setting on the gateway
        self._max_output = min(max_output_tokens, KNOWN_MODELS.get(model, {}).get("max_output", max_output_tokens))
        self._max_attempts = max_attempts
        self._timeout = timeout
        self._deadline = max(deadline, 1.0)
        self._client = client or httpx.Client(timeout=httpx.Timeout(timeout, connect=15.0), follow_redirects=False)
        self._quota_gate = quota_gate
        self._quota_reset_hour = quota_reset_utc_hour
        self._concurrency = concurrency_gate

    @property
    def model(self) -> str:
        return self._model

    @property
    def supports_images(self) -> bool:
        # Unknown models are treated as text-only until verified.
        return bool(KNOWN_MODELS.get(self._model, {}).get("images", False))

    def health(self) -> ProviderHealth:
        if not self._api_key:
            return ProviderHealth(self.name, "unconfigured", "CATEGORY_EVREN_API_KEY is not set")
        if self._model in RETIRED_MODELS:
            return ProviderHealth(self.name, "error", f"model {self._model!r} is {RETIRED_MODELS[self._model]}",
                                  [self._model])
        if self._model not in KNOWN_MODELS:
            return ProviderHealth(self.name, "unverified", f"model {self._model!r} has not been verified",
                                  [self._model])
        # No model-listing endpoint is verified; a real probe costs quota, so it is explicit (probe()).
        return ProviderHealth(self.name, "unverified", "configured; call probe() to test a live request",
                              [self._model])

    def probe(self) -> ProviderHealth:
        """Send a minimal live request. Consumes a small amount of quota."""
        try:
            completion = self._chat([{"role": "user", "content": 'Reply with {"ok": true}'}], max_tokens=20)
        except ProviderError as exc:
            return ProviderHealth(self.name, "error", str(exc), [self._model])
        return ProviderHealth(self.name, "ok", f"live request succeeded ({completion.model})", [completion.model])

    def _complete(self, system: str, user: str, image_data_url: str | None, data: ClassificationInput) -> Completion:
        content: str | list[dict] = user
        if image_data_url:
            content = [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": image_data_url}}]
        messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
        return self._chat(messages, max_tokens=self._max_output)

    def _chat(self, messages: list[dict], *, max_tokens: int) -> Completion:
        if not self._api_key:
            raise ProviderError("config", "CATEGORY_EVREN_API_KEY is not set")
        if self._quota_gate is not None and (until := self._quota_gate.paused_until()):
            # not sent: the account's daily limit is used up and every request would be refused
            raise ProviderError("quota", f"daily token limit reached; paused until {until:%Y-%m-%d %H:%M} UTC")
        body: dict = {"model": self._model, "messages": messages, "max_tokens": max_tokens, "stream": False}
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        if self._thinking is not None:
            body["thinking"] = self._thinking  # EVREN's switch for the model's hidden reasoning (billed as output)
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Idempotency-Key": str(uuid.uuid4()),  # same key on retries -> gateway de-duplicates
        }
        url = f"{self._base_url}/v1/chat/completions"
        # Every retry reuses the Idempotency-Key, so a request that timed out on our side but finished at the
        # gateway is answered from its cache instead of being run (and billed) twice. While it is still running
        # the gateway says so; we wait and ask again until the overall deadline.
        give_up_at = time.monotonic() + self._deadline
        slot = self._concurrency.acquire(self._model, give_up_at) if self._concurrency is not None else ""
        if slot is None:
            raise ProviderError("rate", f"no free request slot for {self._model} within {self._deadline:.0f}s")
        try:
            resp = self._post(url, body, headers, give_up_at)
        finally:
            if self._concurrency is not None:
                self._concurrency.release(self._model, slot)
        return self._answer(resp)

    def _post(self, url: str, body: dict, headers: dict, give_up_at: float) -> httpx.Response:
        failures, polls, busy = 0, 0, 0
        while True:
            remaining = give_up_at - time.monotonic()
            if remaining <= 0:
                if busy:
                    raise ProviderError("rate", f"model busy for {self._deadline:.0f}s ({busy} refusals)", 429)
                raise ProviderError("timeout", f"no answer within {self._deadline:.0f}s")
            try:
                resp = self._client.post(url, json=body, headers=headers,
                                         timeout=httpx.Timeout(min(self._timeout, remaining), connect=15.0))
            except httpx.TimeoutException:
                failures += 1  # the gateway may still be working on it; the same key picks up its result
                if failures >= self._max_attempts:
                    raise ProviderError("timeout", f"no answer after {failures} attempts") from None
                wait = 1.0
            except httpx.HTTPError as exc:
                failures += 1
                if failures >= self._max_attempts:
                    raise ProviderError("connection", type(exc).__name__) from exc
                wait = min(2 + 3 * failures, 10)
            else:
                if _in_progress(resp):
                    polls += 1
                    wait = min(5.0 * polls, 15.0)
                elif (limit := busy_limit(resp.status_code, _error_detail(resp))) is not None:
                    # the model is busy for this account: wait for one of the open requests to finish, keep the key
                    busy += 1
                    if self._concurrency is not None:
                        self._concurrency.learn(self._model, limit)
                    wait = min(3.0 * busy, 15.0)
                elif resp.status_code in _RETRY_STATUSES and failures + 1 < self._max_attempts:
                    failures += 1
                    wait = min(2 + 3 * failures, 10)
                else:
                    break
            time.sleep(max(0.0, min(wait, give_up_at - time.monotonic())))
        return resp

    def _answer(self, resp: httpx.Response) -> Completion:
        if resp.status_code != 200:
            detail = _error_detail(resp)
            if is_daily_limit(resp.status_code, detail):
                if self._quota_gate is not None:
                    self._quota_gate.pause(next_quota_reset(datetime.now(UTC), self._quota_reset_hour))
                raise ProviderError("quota", detail, resp.status_code)
            raise ProviderError(_ERROR_KINDS.get(resp.status_code, "status"), detail, resp.status_code)
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderError("status", "response is not JSON") from exc
        choice = (payload.get("choices") or [{}])[0]
        usage = payload.get("usage") or {}
        model = str(payload.get("model") or self._model).rsplit("/", 1)[-1]
        return Completion(
            text=(choice.get("message") or {}).get("content") or "",
            model=model,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cached_input_tokens=cached_tokens(usage),
            request_id=payload.get("id") or resp.headers.get("x-request-id"),
            finish_reason=choice.get("finish_reason"),
        )


def _in_progress(resp: httpx.Response) -> bool:
    """The gateway is still running the first request made with this Idempotency-Key."""
    if resp.status_code in _IN_PROGRESS_STATUSES:
        return True
    if not 400 <= resp.status_code < 500 or resp.status_code in _ERROR_KINDS:
        return False
    detail = _error_detail(resp).lower()
    return "idempotency" in detail and any(w in detail for w in _IN_PROGRESS_WORDS)


def _error_detail(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error") or {}
        detail = err.get("message") or err.get("code") if isinstance(err, dict) else err
    except ValueError:
        detail = None
    return str(detail or resp.text[:200])[:300]
