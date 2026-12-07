"""Any OpenAI-compatible chat-completions API: OpenAI itself, or a local model behind Ollama, vLLM, LM Studio or
llama.cpp's server (``CATEGORY_AI_PROVIDER=openai``).

``POST {base_url}/chat/completions`` with ``Authorization: Bearer <key>`` when a key is set (local servers usually
need none). ``base_url`` includes the version path, as the OpenAI SDKs expect it: ``https://api.openai.com/v1``,
``http://ollama:11434/v1``, ``http://localhost:8000/v1``.

Differences between servers that this adapter absorbs:

* Reasoning models served by Ollama or vLLM (qwen3, deepseek-r1, ...) may put their thinking in the answer as
  ``<think>...</think>``; it is removed before the JSON is read, so braces inside it cannot be mistaken for the
  answer.
* Newer OpenAI models refuse ``max_tokens`` and want ``max_completion_tokens``: on that refusal the request is sent
  once more with the other name, which is then kept.
* 429 and 5xx are retried with back-off (honouring a numeric ``Retry-After``), as are dropped connections.

Not used here, because not every compatible server has it: JSON mode (``CATEGORY_OPENAI_JSON_MODE`` turns
``response_format`` on), image input (``CATEGORY_OPENAI_SUPPORTS_IMAGES`` for vision models) and ``temperature``
(sent only when set). EVREN keeps its own adapter (``evren.py``): idempotent retries and its daily quota pause are
specific to that gateway.
"""
from __future__ import annotations

import re
import time

import httpx

from .base import AIProvider, ProviderError
from .schemas import ClassificationInput, Completion, ProviderHealth, cached_tokens

_RETRY_STATUSES = (429, 500, 502, 503, 504)
_ERROR_KINDS = {401: "auth", 402: "credit", 403: "permission", 404: "config", 429: "rate"}
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_MAX_RETRY_AFTER = 30.0


class OpenAICompatibleProvider(AIProvider):
    name = "openai"

    def __init__(self, *, base_url: str, model: str | None, api_key: str | None = None, timeout: float = 120.0,
                 max_output_tokens: int = 3000, json_mode: bool = False, supports_images: bool = False,
                 temperature: float | None = None, max_attempts: int = 3, client: httpx.Client | None = None,
                 **kwargs) -> None:
        super().__init__(**kwargs)
        self._base_url = base_url.rstrip("/")
        self._model = model or ""
        self._api_key = api_key
        self._timeout = timeout
        self._max_output = max_output_tokens
        self._json_mode = json_mode
        self._images = supports_images
        self._temperature = temperature
        self._max_attempts = max(1, max_attempts)
        self._tokens_param = "max_tokens"
        self._client = client or httpx.Client(timeout=httpx.Timeout(timeout, connect=15.0), follow_redirects=False)

    @property
    def model(self) -> str:
        return self._model

    @property
    def supports_images(self) -> bool:
        return self._images

    def health(self) -> ProviderHealth:
        if not self._model:
            return ProviderHealth(self.name, "unconfigured", "CATEGORY_OPENAI_MODEL is not set")
        # a live request costs tokens (or loads a local model), so it is explicit: probe()
        return ProviderHealth(self.name, "unverified", f"{self._base_url}; call probe() to test a live request",
                              [self._model])

    def probe(self) -> ProviderHealth:
        """Send a minimal live request."""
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

    def _body(self, messages: list[dict], max_tokens: int) -> dict:
        body: dict = {"model": self._model, "messages": messages, self._tokens_param: max_tokens, "stream": False}
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        if self._temperature is not None:
            body["temperature"] = self._temperature
        return body

    def _chat(self, messages: list[dict], *, max_tokens: int) -> Completion:
        if not self._model:
            raise ProviderError("config", "CATEGORY_OPENAI_MODEL is not set")
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        url = f"{self._base_url}/chat/completions"
        failures, switched = 0, False
        while True:
            try:
                resp = self._client.post(url, json=self._body(messages, max_tokens), headers=headers)
            except httpx.TimeoutException:
                failures += 1
                if failures >= self._max_attempts:
                    raise ProviderError("timeout", f"no answer after {failures} attempts") from None
                time.sleep(min(2.0 * failures, 10.0))
                continue
            except httpx.HTTPError as exc:
                failures += 1
                if failures >= self._max_attempts:
                    raise ProviderError("connection", type(exc).__name__) from exc
                time.sleep(min(2.0 * failures, 10.0))
                continue
            if resp.status_code == 400 and not switched and "max_completion_tokens" in _error_detail(resp):
                self._tokens_param = ("max_completion_tokens" if self._tokens_param == "max_tokens"
                                      else "max_tokens")
                switched = True
                continue
            if resp.status_code in _RETRY_STATUSES and failures + 1 < self._max_attempts:
                failures += 1
                time.sleep(_retry_after(resp) or min(2.0 + 3.0 * failures, 10.0))
                continue
            break
        if resp.status_code != 200:
            detail = _error_detail(resp)
            raise ProviderError(_ERROR_KINDS.get(resp.status_code, "status"), detail, resp.status_code)
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderError("status", "response is not JSON") from exc
        choice = (payload.get("choices") or [{}])[0]
        usage = payload.get("usage") or {}
        return Completion(
            text=_text(choice.get("message") or {}),
            model=str(payload.get("model") or self._model),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cached_input_tokens=cached_tokens(usage),
            request_id=payload.get("id") or resp.headers.get("x-request-id"),
            finish_reason=choice.get("finish_reason"),
        )


def _text(message: dict) -> str:
    """The answer text: string content, or the text parts of a list, without any <think> block."""
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return _THINK.sub("", str(content)).strip()


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        value = float(resp.headers.get("retry-after", ""))
    except ValueError:
        return None
    return max(0.0, min(value, _MAX_RETRY_AFTER))


def _error_detail(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error") or {}
        detail = err.get("message") or err.get("code") if isinstance(err, dict) else err
    except (ValueError, AttributeError):
        detail = None
    return str(detail or resp.text[:200])[:300]
