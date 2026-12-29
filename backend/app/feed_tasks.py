"""Periodic feed regeneration (queue ``feeds``)."""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from classification.taxonomy import default_taxonomy
from common.config import get_settings
from database.session import session_factory
from feeds.builder import build

from .worker import celery_app

log = logging.getLogger("category.feeds")


@celery_app.task(name="category.feeds.build", ignore_result=True, soft_time_limit=1800, time_limit=1900)
def build_feeds() -> int:
    from crawler.storage import S3Store

    settings = get_settings()
    store = S3Store(settings)
    with session_factory()() as session, session.begin():
        if settings.adtech_lists:
            from .adtech import expire_stale

            expired = expire_stale(session, now=datetime.now(UTC), days=settings.adtech_stale_days)
            if expired:
                log.info("ad and tracker names withdrawn, not seen", extra={"count": expired})
        releases = build(session, store, default_taxonomy(), adtech=settings.adtech_lists,
                         mobile=settings.mobile_threats_list,
                         homepage=settings.public_site_url.rstrip("/") + "/feeds")
    log.info("feeds built", extra={"new_releases": len(releases)})
    return len(releases)
