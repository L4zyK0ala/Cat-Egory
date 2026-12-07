"""The EVREN probe: reads the gateway, never prints the key, refuses retired models in comparisons."""
import json

import httpx
import pytest

from ai_providers import evren_probe
from ai_providers.evren import KNOWN_MODELS, RETIRED_MODELS, EvrenProvider
from classification.model_compare import check_models
from common.config import get_settings

KEY = "test-evren-key-not-real"


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("CATEGORY_EVREN_API_KEY", KEY)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def client(seen, answer):
    def handle(request: httpx.Request):
        seen.append(request)
        return answer(request)
    return httpx.Client(transport=httpx.MockTransport(handle))


def test_models_lists_what_the_gateway_serves(key, capsys):
    seen = []
    def answer(_):
        return httpx.Response(200, json={"data": [{"id": "qwen3.8-flash-next"}, {"id": "clef", "owned_by": "evren"}]})
    with client(seen, answer) as http:
        assert evren_probe.models(http) == 0
    out = capsys.readouterr().out
    assert "- qwen3.8-flash-next" in out.splitlines() and "- clef" in out
    assert seen[0].url.path == "/v1/models" and seen[0].headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in out


def test_moderation_sends_only_the_fixed_samples_and_shows_usage_headers(key, capsys):
    seen = []
    def answer(_):
        return httpx.Response(200, headers={"x-ratelimit-remaining": "1199", "x-request-id": "abc"},
                              json={"results": [{"flagged": False}] * 3, "usage": {"total_tokens": 0}})
    with client(seen, answer) as http:
        assert evren_probe.moderation(http) == 0
    sent = json.loads(seen[0].content)
    assert seen[0].url.path == "/v1/moderations"
    assert sent == {"model": "qwen3-guard-4b", "input": evren_probe.SAMPLES}
    out = capsys.readouterr().out
    assert "header x-ratelimit-remaining: 1199" in out and "x-request-id" not in out
    assert '"total_tokens": 0' in out and KEY not in out


def test_without_a_key_it_says_where_to_run(monkeypatch):
    monkeypatch.setenv("CATEGORY_EVREN_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(SystemExit, match="worker"):
        evren_probe._auth()
    get_settings.cache_clear()


def test_a_retired_model_is_refused_with_the_reason():
    assert "mimo-v2.6-pro" in RETIRED_MODELS and "mimo-v2.6-pro" not in KNOWN_MODELS
    with pytest.raises(ValueError, match="deepseek-v4.1-flash until 2027-01-01"):
        check_models("qwen3.8-flash-next,mimo-v2.6-pro")
    health = EvrenProvider(api_key="k", base_url="https://x.example", model="mimo-v2.6-pro").health()
    assert health.status == "error" and "retired" in health.detail


def test_clef_and_quota_probes(key, capsys):
    seen = []

    def answer(request):
        if request.url.path == "/v1/quota":
            return httpx.Response(200, json={"daily_used_tokens": 10, "remaining_cr": "0"},
                                  headers={"X-Evren-Credits-Remaining": "41.25"})
        if request.url.path == "/api/v1/billing/balance":
            return httpx.Response(404, json={"error": "not here"})
        return httpx.Response(422, json={"detail": [{"loc": ["body", "questions", "kind"], "msg": "options: required"}]})
    with client(seen, answer) as http:
        assert evren_probe.quota(http) == 0
        assert evren_probe.decision(http) == 1
    sent = json.loads(seen[2].content)
    assert seen[2].url.path == "/v1/systemone" and sent["model"] == "clef"
    assert {q["type"] for q in sent["questions"].values()} == {"noul", "choice", "score"}
    out = capsys.readouterr().out
    assert '"remaining_cr": "0"' in out and "options: required" in out and KEY not in out
    assert "header x-evren-credits-remaining: 41.25" in out  # the balance to trust (remaining_cr can read "0")
    assert "/api/v1/billing/balance -> HTTP 404" in out


def test_cache_probe_sends_the_production_prompt_twice(key, capsys):
    seen = []

    def answer(request):
        cached = 0 if len(seen) == 1 else 2900
        return httpx.Response(200, json={
            "id": "r", "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3100, "completion_tokens": 40,
                      "prompt_tokens_details": {"cached_tokens": cached}}})
    with client(seen, answer) as http:
        assert evren_probe.cache(http, "qwen3.8-flash-next", False) == 0
    first, second = (json.loads(r.content) for r in seen)
    assert first == second  # the same request twice, so the second can come from the cache
    assert first["thinking"] is False and first["messages"][0]["role"] == "system"
    out = capsys.readouterr().out
    assert "cached input tokens: 0" in out and "cached input tokens: 2900" in out and KEY not in out


def test_terms_prints_the_whole_text(key, capsys):
    seen = []

    def answer(request):
        if request.url.path == "/v1/terms/status":
            return httpx.Response(200, json={"accepted": True, "version": "2026-10"})
        return httpx.Response(200, json={"version": "2026-10", "text": "Madde 1. Çıktılar...\nMadde 2. Saklama..."})
    with client(seen, answer) as http:
        assert evren_probe.terms(http) == 0
    out = capsys.readouterr().out
    assert "Madde 1. Çıktılar...\nMadde 2. Saklama..." in out and '"accepted": true' in out and KEY not in out


def test_comparison_takes_thinking_variants(monkeypatch):
    from classification import model_compare

    assert check_models("qwen3.8-flash-next,qwen3.8-flash-next:nothink") == [
        "qwen3.8-flash-next", "qwen3.8-flash-next:nothink"]
    assert model_compare.split_model("gemma-4-31b:think") == ("gemma-4-31b", True)
    assert model_compare.split_model("gemma-4-31b") == ("gemma-4-31b", None)
    assert model_compare.takes_images("qwen3.8-flash-next:nothink") is True
    with pytest.raises(ValueError, match="unknown model"):
        check_models("qwen3.8-flash-next:fast")
    monkeypatch.setenv("CATEGORY_EVREN_API_KEY", KEY)
    get_settings.cache_clear()
    provider = model_compare.make_provider(get_settings(), "qwen3.8-flash-next:nothink")
    get_settings.cache_clear()
    assert provider.model == "qwen3.8-flash-next" and provider._thinking is False
