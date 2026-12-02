"""The application's day. Stored times stay in UTC; "today" and daily totals follow Türkiye time (GMT+3, all year)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone


def local_midnight(now: datetime, utc_offset_hours: int) -> datetime:
    """The start of ``now``'s day in that offset, as an aware datetime."""
    local = now.astimezone(timezone(timedelta(hours=utc_offset_hours)))
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def quota_day_start(now: datetime, reset_utc_hour: int) -> datetime:
    """The last time at or before ``now`` when a daily quota that starts again at ``reset_utc_hour`` (UTC) reset."""
    now = now.astimezone(UTC)
    start = now.replace(hour=reset_utc_hour, minute=0, second=0, microsecond=0)
    return start if start <= now else start - timedelta(days=1)


def next_quota_reset(now: datetime, reset_utc_hour: int) -> datetime:
    """The next time after ``now`` when that daily quota starts again."""
    return quota_day_start(now, reset_utc_hour) + timedelta(days=1)
