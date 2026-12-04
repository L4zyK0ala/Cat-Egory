"""Business metrics for Prometheus, computed from the database at scrape time (cached for 30 s).

Exposed on the API's /metrics next to the HTTP metrics, so one scrape target covers the whole pipeline:
domains per status, scan queue depth per status, open reviews / moderation items, AI answer validity and
the age of the newest feed build.
"""
from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import REGISTRY, Collector
from sqlalchemy import func, select

from common.config import get_settings
from database.models import (
    AIPrediction,
    AuditLog,
    CommunitySubmission,
    DataSource,
    Domain,
    FeedRelease,
    JobStatus,
    ModerationStatus,
    ReviewStatus,
    ReviewTask,
    ScanJob,
    ScanResult,
    ThreatIntelligence,
)
from database.session import session_factory

log = logging.getLogger("category.metrics")
CACHE_SECONDS = 30


class DatabaseCollector(Collector):
    def __init__(self) -> None:
        self._cache: list = []
        self._at = 0.0

    def _query(self) -> list:
        families = []
        with session_factory()() as s:
            g = GaugeMetricFamily("category_domains", "Active domains by classification status", labels=["status"])
            for status, n in s.execute(select(Domain.classification_status, func.count()).where(Domain.is_active)
                                       .group_by(Domain.classification_status)):
                g.add_metric([str(status)], n)
            families.append(g)
            g = GaugeMetricFamily("category_scan_jobs", "Scan jobs by status", labels=["status"])
            for status, n in s.execute(select(ScanJob.status, func.count()).group_by(ScanJob.status)):
                g.add_metric([str(status)], n)
            families.append(g)
            from .discovery import infra_failures_last_hour

            families.append(GaugeMetricFamily("category_infra_failures_1h", "Scans failed on our side in the last hour",
                                              value=infra_failures_last_hour(s)))
            oldest = s.scalar(select(func.min(ScanJob.queued_at)).where(
                ScanJob.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
                ScanJob.priority <= get_settings().fast_lane_max_priority))
            families.append(GaugeMetricFamily(
                "category_fast_lane_oldest_seconds", "Age of the oldest unfinished threat fast-lane scan (0 = none)",
                value=(datetime.now(UTC) - oldest).total_seconds() if oldest else 0))
            families.append(GaugeMetricFamily("category_open_reviews", "Open human-review tasks", value=s.scalar(
                select(func.count()).select_from(ReviewTask).where(ReviewTask.status == ReviewStatus.OPEN)) or 0))
            families.append(GaugeMetricFamily("category_pending_submissions", "Community items awaiting moderation",
                                              value=s.scalar(select(func.count()).select_from(CommunitySubmission).where(
                                                  CommunitySubmission.status == ModerationStatus.PENDING)) or 0))
            families.append(GaugeMetricFamily("category_active_threats", "Active threat records", value=s.scalar(
                select(func.count()).select_from(ThreatIntelligence).where(ThreatIntelligence.is_active)) or 0))
            g = GaugeMetricFamily("category_ai_predictions_24h", "AI predictions in the last 24 h by validation status",
                                  labels=["status"])
            since = datetime.now(UTC) - timedelta(hours=24)
            for status, n in s.execute(select(AIPrediction.validation_status, func.count())
                                       .where(AIPrediction.created_at >= since).group_by(AIPrediction.validation_status)):
                g.add_metric([str(status)], n)
            families.append(g)
            families.append(GaugeMetricFamily(
                "category_ai_answers_kept_24h",
                "Re-scans in the last 24 h whose page had not changed, so the AI answer was kept without asking",
                value=s.scalar(select(func.count()).select_from(ScanResult).where(
                    ScanResult.reused_prediction_id.is_not(None), ScanResult.created_at >= since)) or 0))
            from ai_providers import quota
            from common.timeutil import quota_day_start

            from .discovery import tokens_since

            settings = get_settings()
            families.append(GaugeMetricFamily(
                "category_ai_tokens_today", "AI tokens (in + out) used this EVREN day (since its daily limit reset, "
                                            "00:00 UTC by default)",
                value=tokens_since(s, quota_day_start(datetime.now(UTC), settings.evren_quota_reset_utc_hour))))
            until = quota.quota_gate(settings).paused_until()
            families.append(GaugeMetricFamily(
                "category_ai_quota_paused_seconds", "Seconds until EVREN calls resume after its daily token limit "
                                                    "was used up (0 = not paused)",
                value=(until - datetime.now(UTC)).total_seconds() if until else 0))
            families.append(GaugeMetricFamily("category_ai_daily_token_cap", "Daily AI token cap for discovery (0 = none)",
                                              value=settings.ai_daily_token_cap))
            families.append(_threat_lists_unchanged(s))
            newest = s.scalar(select(func.max(FeedRelease.generated_at)))
            families.append(GaugeMetricFamily("category_feed_age_seconds", "Seconds since the newest feed release",
                                              value=(datetime.now(UTC) - newest).total_seconds() if newest else -1))
        return families

    def collect(self):
        if time.monotonic() - self._at > CACHE_SECONDS:
            try:
                self._cache, self._at = self._query(), time.monotonic()
            except Exception as exc:  # noqa: BLE001 - metrics must never break the scrape
                log.warning("database metrics unavailable", extra={"error": type(exc).__name__})
                up = GaugeMetricFamily("category_db_metrics_up", "1 if database metrics could be collected", value=0)
                return iter([up])
        return iter([*self._cache, GaugeMetricFamily("category_db_metrics_up", "1 if database metrics could be collected",
                                                     value=1)])


def _threat_lists_unchanged(s) -> GaugeMetricFamily:
    """Per enabled candidate list synced in the last 3 days: seconds since its content last changed
    (threats/feeds.py ``_changed_at``). A list that fails to sync is not here: that is a different problem."""
    now = datetime.now(UTC)
    g = GaugeMetricFamily("category_threat_list_unchanged_seconds",
                          "Seconds since a threat candidate list last changed (enabled lists synced in the last 3 days)",
                          labels=["source"])
    enabled = select(DataSource.slug).where(DataSource.enabled)
    rows = s.execute(select(AuditLog.target_id, AuditLog.after).where(
        AuditLog.action == "source.sync", AuditLog.target_type == "data_source", AuditLog.target_id.in_(enabled),
        AuditLog.occurred_at >= now - timedelta(days=3), AuditLog.after.has_key("changed_at"))
        .order_by(AuditLog.occurred_at, AuditLog.id))  # a few syncs a day per list: the last one wins
    latest = {slug: after["changed_at"] for slug, after in rows}
    for slug, changed_at in sorted(latest.items()):
        g.add_metric([slug], (now - datetime.fromisoformat(changed_at)).total_seconds())
    return g


class HeartbeatCollector(Collector):
    """When each Celery task last succeeded (written by the worker into Redis). Separate from the database
    collector so that one failing store does not hide the other."""

    def __init__(self, client_factory=None) -> None:
        self._client_factory = client_factory

    def _client(self):
        if self._client_factory is not None:
            return self._client_factory()
        from .deps import get_redis

        return get_redis()

    def collect(self):
        from .worker import HEARTBEAT_KEY

        g = GaugeMetricFamily("category_task_last_success_timestamp_seconds",
                              "Unix time of the last successful run of each Celery task", labels=["task"])
        try:
            beats = self._client().hgetall(HEARTBEAT_KEY)
        except Exception as exc:  # noqa: BLE001 - metrics must never break the scrape
            log.warning("heartbeats unavailable", extra={"error": type(exc).__name__})
            return iter([GaugeMetricFamily("category_heartbeats_up", "1 if task heartbeats could be read", value=0)])
        for task, ts in sorted(beats.items()):
            name = task.decode() if isinstance(task, bytes) else str(task)
            g.add_metric([name], float(ts))
        return iter([g, GaugeMetricFamily("category_heartbeats_up", "1 if task heartbeats could be read", value=1)])


_installed = False


def install() -> None:
    global _installed
    if not _installed:
        REGISTRY.register(DatabaseCollector())
        REGISTRY.register(HeartbeatCollector())
        _installed = True
