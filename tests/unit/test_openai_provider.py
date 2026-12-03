"""ai_providers/openai_compat.py against a fake OpenAI-compatible server (respx): request shape, the quirks of
different servers (think blocks, max_completion_tokens, list content), retries and errors, and the registry."""
import json

import httpx
import pytest
import respx

from ai_providers import openai_compat
from ai_providers.base import ProviderError
from ai_providers.openai_compat import OpenAICompatibleProvider
from ai_providers.registry import available, get_provider, get_second_opinion
from ai_providers.schemas import ClassificationInput, Screenshot, ValidationStatus
from common.config import Settings

BASE = "http://ollama.test:11434/v1"
URL = f"{BASE}/chat/completions"


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(openai_compat.time, "sleep", slept.append)
    return slept


def _input(**kw):
    fields = {"title": "Acme AI", "text": "We build machine learning software."} | kw
    return ClassificationInput(url="https://example.com/", domain="example.com", **fields)


def _answer(**over):
    body = {"domain": "example.com", "primary_category": "artificial-intelligence",
            "secondary_categories": ["software"], "confidence": 0.93, "language": "en",
            "site_type": "business", "description": "AI company.",
            "evidence": [{"type": "text", "observation": "mentions machine learning software"}],
            "requires_human_review": False}
    body.update(over)
    return json.dumps(body)


def _completion(content, model="qwen3:14b"):
    return {"id": "chatcmpl-1", "model": model,
            "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1100, "completion_tokens": 140}}


def _provider(**kw):
    return OpenAICompatibleProvider(base_url=BASE, model=kw.pop("model", "qwen3:14b"), **kw)


@respx.mock
def test_request_shape_without_a_key_and_a_valid_answer():
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=_completion(_answer())))
    result = _provider().classify(_input())
    assert result.ok and result.provider == "openai" and result.model == "qwen3:14b"
    assert result.output.primary_category == "artificial-intelligence"
    assert (result.input_tokens, result.output_tokens) == (1100, 140)
    request = route.calls.last.request
    assert "authorization" not in request.headers  # local servers need no key
    body = json.loads(request.content)
    assert body["model"] == "qwen3:14b" and body["max_tokens"] == 3000 and body["stream"] is False
    assert "response_format" not in body and "temperature" not in body
    assert isinstance(body["messages"][1]["content"], str)  # no image unless the model takes them


@respx.mock
def test_key_json_mode_temperature_and_images_when_configured():
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json=_completion(_answer(), model="gpt-4.1-mini")))
    provider = OpenAICompatibleProvider(base_url="https://api.openai.com/v1/", model="gpt-4.1-mini", api_key="sk-test",
                                        json_mode=True, temperature=0.1, supports_images=True)
    shot = Screenshot(data=b"\x89PNG", mime_type="image/png")
    assert provider.classify(_input(screenshot=shot)).ok
    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer sk-test"
    body = json.loads(request.content)
    assert body["response_format"] == {"type": "json_object"} and body["temperature"] == 0.1
    parts = body["messages"][1]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")


@respx.mock
def test_think_block_is_removed_before_the_json_is_read():
    thinking = '<think>The page says {"maybe": "software"}... no, AI.</think>\n'
    respx.post(URL).mock(return_value=httpx.Response(200, json=_completion(thinking + _answer())))
    result = _provider().classify(_input())
    assert result.ok and result.output.primary_category == "artificial-intelligence"
    assert "<think>" not in result.raw_text


@respx.mock
def test_list_content_parts_are_joined():
    content = [{"type": "text", "text": _answer()}, {"type": "refusal", "refusal": ""}]
    respx.post(URL).mock(return_value=httpx.Response(200, json=_completion(content)))
    assert _provider().classify(_input()).ok


@respx.mock
def test_max_completion_tokens_is_used_when_the_server_asks_and_kept():
    refusal = httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'max_tokens' is not supported "
                                                             "with this model. Use 'max_completion_tokens' instead."}})
    route = respx.post(URL).mock(side_effect=[refusal, httpx.Response(200, json=_completion(_answer())),
                                              httpx.Response(200, json=_completion(_answer()))])
    provider = _provider()
    assert provider.classify(_input()).ok
    assert provider.classify(_input()).ok
    sent = [json.loads(c.request.content) for c in route.calls]
    assert "max_tokens" in sent[0] and "max_completion_tokens" in sent[1] and "max_completion_tokens" in sent[2]


@respx.mock
def test_rate_limit_and_server_errors_are_retried_honouring_retry_after(no_sleep):
    route = respx.post(URL).mock(side_effect=[httpx.Response(429, headers={"retry-after": "7"}),
                                              httpx.Response(503),
                                              httpx.Response(200, json=_completion(_answer()))])
    assert _provider().classify(_input()).ok
    assert route.call_count == 3 and no_sleep[0] == 7.0


@respx.mock
@pytest.mark.parametrize(("status", "kind"), [(401, "auth"), (402, "credit"), (403, "permission"),
                                              (404, "config"), (429, "rate"), (500, "status")])
def test_error_statuses(status, kind):
    respx.post(URL).mock(return_value=httpx.Response(status, json={"error": {"message": "nope"}}))
    with pytest.raises(ProviderError) as err:
        _provider()._chat([{"role": "user", "content": "x"}], max_tokens=5)
    assert err.value.kind == kind and err.value.status_code == status


@respx.mock
def test_connection_errors_give_up_after_the_attempts():
    route = respx.post(URL).mock(side_effect=httpx.ConnectError("refused"))
    result = _provider().classify(_input())
    assert result.status is ValidationStatus.PROVIDER_ERROR and "connection" in result.errors[0]
    assert route.call_count == 3


@respx.mock
def test_no_model_makes_no_request_and_health_says_so():
    route = respx.post(URL)
    provider = _provider(model=None)
    assert provider.health().status == "unconfigured"
    assert provider.classify(_input()).status is ValidationStatus.PROVIDER_ERROR
    assert route.call_count == 0


def test_registry_builds_it_from_settings_with_a_second_opinion():
    settings = Settings(_env_file=None, ai_provider="openai", openai_base_url=BASE, openai_model="qwen3:14b",
                        openai_second_model="llama3.1:8b", openai_api_key="")
    assert "openai" in available()
    provider = get_provider(settings=settings)
    assert isinstance(provider, OpenAICompatibleProvider) and provider.model == "qwen3:14b"
    second = get_second_opinion(settings)
    assert isinstance(second, OpenAICompatibleProvider) and second.model == "llama3.1:8b"
    same = Settings(_env_file=None, ai_provider="openai", openai_model="m", openai_second_model="m")
    assert get_second_opinion(same) is None
