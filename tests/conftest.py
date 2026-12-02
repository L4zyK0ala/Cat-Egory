"""Shared for unit and integration tests."""
from __future__ import annotations

import pytest

from ai_providers import quota


@pytest.fixture(autouse=True)
def quota_gate(monkeypatch):
    """EVREN's daily-limit pause lives in Redis in production; tests get their own, in memory, never paused
    unless a test pauses it."""
    gate = quota.MemoryQuotaGate()
    monkeypatch.setattr(quota, "quota_gate", lambda settings: gate)
    return gate
