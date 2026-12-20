"""The probe's result travels crawler → scan worker → core worker (backend/app/adtech_auto.py).

The crawler's Redis user can only write to the scan and fast queues (deployment/redis/crawler.acl; the real rules
are exercised in test_crawler_redis_acl.py), and only the core worker holds the provider's key. The judge goes to its
maintenance queue: the classify queue can hold hundreds of classifications (192 on 2026-12-20)."""
from pathlib import Path

from backend.app import adtech_auto
from backend.app.worker import celery_app

ROOT = Path(__file__).resolve().parents[2]


def test_the_crawler_hands_the_result_to_the_scan_queue():
    link = adtech_auto.probe_link()
    assert link.task == "category.scan.adtech_handoff" and link.options["queue"] == "scan"
    assert "%W~scan*" in (ROOT / "deployment/redis/crawler.acl").read_text()
    compose = (ROOT / "deployment/docker-compose.yml").read_text()
    scan_worker = compose.split("\n  worker-scan:\n", 1)[1].split("\n  worker-fast:\n", 1)[0]
    assert '"-Q", "scan"' in scan_worker
    assert "category.scan.adtech_handoff" in celery_app.tasks


def test_handoff_passes_it_on_to_the_judge_on_the_maintenance_queue(monkeypatch):
    sent = []
    monkeypatch.setattr(adtech_auto.judge, "apply_async", lambda **kw: sent.append(kw))
    result = {"judgement_id": 7, "name": "adnet.example", "sites": []}
    adtech_auto.handoff.run(result)
    assert sent == [{"args": [result], "queue": "maintenance"}]
    adtech_auto.handoff.run(["not", "an", "object"])
    assert len(sent) == 1


def test_the_worker_with_the_provider_key_reads_the_maintenance_queue():
    compose = (ROOT / "deployment/docker-compose.yml").read_text()
    worker = compose.split("\n  worker:\n", 1)[1].split("\n  worker-scan:\n", 1)[0]
    queues = worker.split('"-Q", "', 1)[1].split('"', 1)[0].split(",")
    assert "maintenance" in queues and "<<: *worker-env" in worker


def test_auto_sends_probes_with_that_link(monkeypatch):
    calls = []
    payload = {"judgement_id": 1, "name": "adnet.example", "sites": ["a.com.tr", "b.com.tr"]}

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def begin(self):
            return self

    monkeypatch.setattr(adtech_auto, "session_factory", lambda: Session)
    monkeypatch.setattr(adtech_auto, "start", lambda session, settings, now: [payload])
    monkeypatch.setattr("backend.app.classify_tasks.quota_paused", lambda settings: False)
    monkeypatch.setattr(celery_app, "send_task", lambda name, **kw: calls.append((name, kw)))
    assert adtech_auto.auto.run() == 1
    name, kw = calls[0]
    assert name == "category.crawl.adtech_probe" and kw["queue"] == "crawl"
    assert kw["link"].task == "category.scan.adtech_handoff" and kw["link"].options["queue"] == "scan"
