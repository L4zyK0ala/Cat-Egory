"""Shared for unit and integration tests."""
from __future__ import annotations

import pytest

from ai_providers import quota
from common.config import Settings

# The defaults, whatever a local .env says: it holds the operator's switches and keys.
Settings.model_config["env_file"] = None


@pytest.fixture(autouse=True)
def quota_gate(monkeypatch):
    """EVREN's daily-limit pause lives in Redis in production; tests get their own, in memory, never paused
    unless a test pauses it."""
    gate = quota.MemoryQuotaGate()
    monkeypatch.setattr(quota, "quota_gate", lambda settings: gate)
    return gate
