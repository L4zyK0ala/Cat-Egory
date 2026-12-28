"""Which model takes the second look at an ad or tracker name (ai_providers/registry.py)."""
import pytest

from ai_providers.registry import get_second_look
from common.config import Settings


@pytest.mark.parametrize(("settings", "model"), [
    ({"ai_provider": "evren"}, "deepseek-v4.1-flash"),
    ({"ai_provider": "evren", "adtech_second_model": "other"}, "other"),
    ({"ai_provider": "evren", "adtech_second_model": "", "evren_second_model": "spare"}, "spare"),
    ({"ai_provider": "evren", "adtech_second_model": "", "evren_second_model": ""}, "qwen3.8-flash-next"),  # itself, asked again
    ({"ai_provider": "openai", "openai_model": "a", "openai_second_model": "b"}, "b"),
    ({"ai_provider": "openai", "openai_model": "a"}, "a"),
])
def test_second_look_model(settings, model):
    assert get_second_look(Settings(_env_file=None, evren_api_key="k", **settings)).model == model
