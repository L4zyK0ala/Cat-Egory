"""Yaş Mama, the local classifier, learns from published labels and guesses in shadow mode only."""
import random

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.app import classify_tasks
from classification import yasmama
from classification.engine import record_threats
from classification.yasmama import Page, Weights, fit, held_out, snapshot, train
from common.config import Settings
from crawler.storage import MemoryStore
from database.models import (
    AIPrediction,
    AssignmentOrigin,
    ClassificationStatus,
    Domain,
    DomainCategory,
    ExtractedContent,
    JobStatus,
    LocalModel,
    LocalPrediction,
    ScanJob,
    ScanReason,
    ScanResult,
    TrainingExample,
    ValidationStatus,
)
from tests.integration.test_classification import Scripted, make_scan

S = Settings(_env_file=None, local_min_train=20, local_min_examples=3, local_shadow=True)

WORDS = {
    "news": "haber son dakika gündem ekonomi spor manşet köşe yazarı gazete breaking news headlines",
    "e-commerce": "sepet ürün kargo indirim satın al fiyat ödeme kampanya shop cart checkout order",
    "government": "bakanlık kamu hizmet vatandaş başvuru resmi kurum e-devlet ministry public service",
}


def text_of(category, rng):
    words = WORDS[category].split()
    return " ".join(rng.choice(words) for _ in range(40))


# --------------------------------------------------------------------------- the model itself

def toy(n=20, seed=1):
    rng = random.Random(seed)
    pages, labels = [], []
    for category in WORDS:
        for i in range(n):
            pages.append(Page(host=f"{category}{i}.example", title=f"{category} site", text=text_of(category, rng)))
            labels.append(category)
    return pages, labels


def test_small_categories_weigh_more_but_not_as_much_as_the_big_ones_together():
    from collections import Counter

    sizes = Counter({"news": 400, "tobacco": 4})
    assert yasmama.class_weights(sizes, 0) == {"news": 1.0, "tobacco": 1.0}
    full, half = yasmama.class_weights(sizes, 1), yasmama.class_weights(sizes, 0.5)
    assert full["news"] * 400 == pytest.approx(full["tobacco"] * 4)  # 1: every category weighs the same in total
    assert half["tobacco"] / half["news"] == pytest.approx(10)  # 0.5: a 100x gap becomes 10x
    weights = [half[c] for c, n in sizes.items() for _ in range(n)]
    assert 0.5 < sum(weights) / len(weights) < 1.5  # a page still weighs about 1 on average


def test_the_model_learns_and_survives_a_round_trip_without_pickle():
    pages, labels = toy()
    model = fit(pages, labels, [1.0] * len(pages), version="v1", text_chars=2000)
    rng = random.Random(9)
    probe = [Page(host="x.example", text=text_of(c, rng)) for c in WORDS]
    guesses = model.predict(probe)
    assert [g[0][0] for g in guesses] == list(WORDS)
    assert all(0 < sum(p for _, p in g) <= 1 + 1e-6 for g in guesses) and len(guesses[0]) == 3
    again = Weights.from_bytes(model.to_bytes())
    assert [g[0][0] for g in again.predict(probe)] == list(WORDS) and again.version == "v1"


def test_two_categories_still_give_probabilities():
    pages, labels = toy()
    keep = [i for i, label in enumerate(labels) if label != "government"]
    model = fit([pages[i] for i in keep], [labels[i] for i in keep], [1.0] * len(keep), version="v", text_chars=500)
    [[(best, p), (other, q)]] = model.predict([Page(host="a.example", text="sepet kargo indirim ödeme")])
    assert best == "e-commerce" and p > q and abs(p + q - 1) < 1e-6


def test_turkish_capital_i_is_folded_like_a_person_would():
    assert yasmama._clean("İSTANBUL İl Müdürlüğü") == yasmama._clean("istanbul il müdürlüğü")


def test_a_fifth_of_domains_is_held_out_for_good():
    share = sum(held_out(i) for i in range(1, 5001)) / 5000
    assert 0.17 < share < 0.23 and held_out(42) == held_out(42)


# --------------------------------------------------------------------------- the training snapshot

def labelled(engine, name, category, origin=AssignmentOrigin.AI, confidence=0.95, text=None, seed=0):
    """A domain with a published main category and a crawled page."""
    with Session(engine) as s, s.begin():
        d = Domain(domain=name, normalized_domain=name, registrable_domain=name, public_suffix="example",
                   classification_status=ClassificationStatus.CLASSIFIED, primary_category_id=category)
        s.add(d)
        s.flush()
        s.add(DomainCategory(domain_id=d.id, category_id=category, is_primary=True, origin=origin,
                             confidence=confidence, taxonomy_version="2.0.0"))
        job = ScanJob(domain_id=d.id, reason=ScanReason.SCHEDULED, status=JobStatus.SUCCEEDED)
        s.add(job)
        s.flush()
        scan = ScanResult(scan_job_id=job.id, domain_id=d.id, requested_url=f"https://{name}/",
                          final_url=f"https://{name}/", page_title=f"{category} home")
        s.add(scan)
        s.flush()
        s.add(ExtractedContent(scan_result_id=scan.id, text_excerpt=text or text_of(category, random.Random(seed))))
        return d.id


def examples(engine):
    with Session(engine) as s:
        return {s.get(Domain, e.domain_id).normalized_domain: (e.label, e.origin) for e in s.scalars(select(TrainingExample))}


def test_the_snapshot_takes_confident_and_human_labels_only(engine, clean):
    labelled(engine, "ai.example", "news")
    labelled(engine, "ordinary.example", "news", confidence=0.85)  # >= 0.80 ordinary auto-approve
    labelled(engine, "sensitive-low.example", "illegal-gambling", confidence=0.85, text="online casino bahis")  # < 0.90
    labelled(engine, "unsure.example", "news", confidence=0.75)
    labelled(engine, "person.example", "government", origin=AssignmentOrigin.HUMAN, confidence=None)
    labelled(engine, "rule.example", "government", origin=AssignmentOrigin.RULE)
    flagged = labelled(engine, "flagged.example", "e-commerce")
    with Session(engine) as s, s.begin():
        record_threats(s, s.get(Domain, flagged), ["phishing"])  # a copy of a shop is not a shop
    with Session(engine) as s, s.begin():
        stats = snapshot(s, S)
    assert examples(engine) == {
        "ai.example": ("news", "ai"),
        "ordinary.example": ("news", "ai"),
        "person.example": ("government", "human"),
    }
    assert stats["saved"] == 3

    with Session(engine) as s, s.begin():
        stats = snapshot(s, S.model_copy(update={"local_train_on_ai_labels": False}))
    assert examples(engine) == {"person.example": ("government", "human")} and stats["removed"] == 2


def test_a_label_keeps_its_text_after_the_page_was_purged(engine, clean):
    labelled(engine, "news.example", "news", text="son dakika haberleri")
    with Session(engine) as s, s.begin():
        snapshot(s, S)
        s.execute(ExtractedContent.__table__.delete())  # retention removed the crawl artefacts
        s.scalar(select(DomainCategory)).category_id = "media"  # and a reviewer re-filed the site
    with Session(engine) as s, s.begin():
        assert snapshot(s, S)["kept_old_text"] == 1
    with Session(engine) as s:
        e = s.scalar(select(TrainingExample))
        assert (e.label, e.text) == ("media", "son dakika haberleri")


# --------------------------------------------------------------------------- training

def corpus(engine, per_category=12):
    for category in WORDS:
        for i in range(per_category):
            origin = AssignmentOrigin.HUMAN if i % 4 == 0 else AssignmentOrigin.AI
            labelled(engine, f"{category}-{i}.example", category, origin=origin, seed=i)


def test_training_stores_a_scored_model_and_keeps_only_recent_weights(engine, clean):
    corpus(engine)
    store = MemoryStore()
    with Session(engine) as s, s.begin():
        first = train(s, store, S)
        assert not isinstance(first, str), first
        assert first.is_current and first.train_examples + first.test_examples == 36
        assert set(first.metrics["train_by_category"]) == set(WORDS) and first.metrics["peak_memory_mb"] > 0
        assert sum(g["pages"] for g in first.metrics["groups"].values()) == first.test_examples
        assert first.metrics["class_balance"] == S.local_class_balance
        assert first.metrics["macro_recall"] is None or 0 <= first.metrics["macro_recall"] <= 1
        assert Weights.from_bytes(store.get(first.object_key)).classes == sorted(WORDS)
        first_version, first_key = first.version, first.object_key

    settings = S.model_copy(update={"local_keep_models": 1})
    from datetime import UTC, datetime, timedelta

    with Session(engine) as s, s.begin():
        second = train(s, store, settings, now=datetime.now(UTC) + timedelta(days=7)).version
    with Session(engine) as s:
        rows = {m.version: (m.is_current, m.object_key) for m in s.scalars(select(LocalModel))}
    assert rows[second][0] and not rows[first_version][0]
    assert rows[first_version][1] is None  # older weights deleted from storage
    with pytest.raises(KeyError):
        store.get(first_key)


def test_too_few_pages_train_nothing(engine, clean):
    labelled(engine, "one.example", "news")
    with Session(engine) as s, s.begin():
        assert "not enough" in train(s, MemoryStore(), S)
        assert s.scalar(select(func.count()).select_from(LocalModel)) == 0


# --------------------------------------------------------------------------- shadow mode

def trained(engine):
    corpus(engine)
    store = MemoryStore()
    with Session(engine) as s, s.begin():
        train(s, store, S)
    yasmama._loaded.clear()
    return store


def test_the_guess_is_stored_next_to_the_ai_answer_and_changes_nothing(engine, clean):
    store = trained(engine)
    scan_id = make_scan(engine, text="son dakika gündem manşet haber", title="Daily News")
    with Session(engine) as s, s.begin():
        out = classify_tasks.classify_scan(s, scan_id, S, provider=Scripted(), store=store)
    assert out.action == "applied"
    with Session(engine) as s:
        guess = s.scalar(select(LocalPrediction))
        assert guess.ai_prediction_id == out.prediction_ids[0] and guess.primary_category_id == "news"
        assert 0 < float(guess.confidence) <= 1 and len(guess.top) == 3
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "news.example.com"))
        assert d.primary_category_id == "news"  # the AI's answer, published as before


def test_no_guess_when_off_or_without_a_model_and_a_broken_store_is_harmless(engine, clean):
    scan_id = make_scan(engine)
    with Session(engine) as s, s.begin():  # no model yet
        assert classify_tasks.classify_scan(s, scan_id, S, provider=Scripted(), store=MemoryStore()).action == "applied"
    store = trained(engine)
    scan_id = make_scan(engine, name="other.example.com")
    with Session(engine) as s, s.begin():  # switched off
        classify_tasks.classify_scan(s, scan_id, S.model_copy(update={"local_shadow": False}), provider=Scripted(),
                                     store=store)
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(LocalPrediction)) == 0

    yasmama._loaded.clear()
    scan_id = make_scan(engine, name="third.example.com")
    with Session(engine) as s, s.begin():  # weights missing from storage: classification goes on
        out = classify_tasks.classify_scan(s, scan_id, S, provider=Scripted(), store=MemoryStore())
    assert out.action == "applied"
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(LocalPrediction)) == 0
        assert s.scalar(select(Domain.primary_category_id).where(Domain.normalized_domain == "third.example.com")) == "news"


def test_the_report_compares_with_the_ai_and_with_people(engine, clean):
    store = trained(engine)
    scan_id = make_scan(engine, text="son dakika gündem manşet haber")
    with Session(engine) as s, s.begin():
        classify_tasks.classify_scan(s, scan_id, S, provider=Scripted(), store=store)
        text = yasmama.report(s, S)
    assert "Yaş Mama" in text and "agreement with confident AI answers (1 pages)" in text
    assert "| 0.0 | 1 (100 %) | 1/1 (100 %) |" in text
    # a stable order although JSONB reorders keys: people first, thresholds rising, categories alphabetical
    assert text.index("people's labels") < text.index("confident AI labels")
    thresholds = [line.split(" | ")[0][2:] for line in text.splitlines() if line.startswith("| 0.") and "(" in line]
    assert thresholds[:5] == ["0.5", "0.7", "0.8", "0.9", "0.95"]


def test_the_report_without_a_model(engine, clean):
    with Session(engine) as s:
        assert "No model trained yet" in yasmama.report(s, S)


def test_weekly_training_does_nothing_while_shadow_mode_is_off(monkeypatch):
    monkeypatch.setattr(classify_tasks, "get_settings", lambda: Settings(_env_file=None, local_shadow=False))
    assert classify_tasks.yasmama_train.run() == "off"


# --------------------------------------------------------------------------- a container of its own, and the way back

def test_training_apart_holds_no_transaction_while_it_computes(engine, clean, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    corpus(engine)
    store, seen = MemoryStore(), []
    compute = yasmama.fit

    def watched(*args, **kw):
        with engine.connect() as c:
            seen.append(c.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                      "AND state LIKE 'idle in transaction%'")))
        return compute(*args, **kw)

    monkeypatch.setattr(yasmama, "fit", watched)
    out = yasmama.train_apart(sessionmaker(bind=engine, expire_on_commit=False), store, S)
    assert seen == [0] and out.set_aside is None
    with Session(engine) as s:
        row = s.scalar(select(LocalModel))
        assert row.is_current and row.version == out.weights.version and store.get(row.object_key)
        assert s.scalar(select(func.count()).select_from(TrainingExample)) == 36


def test_the_limit_cuts_what_is_learnt_but_not_the_exam(engine, clean):
    corpus(engine)
    with Session(engine) as s, s.begin():
        row = train(s, MemoryStore(), S.model_copy(update={"local_max_train": 24}))
        held = sum(held_out(i) for i in s.scalars(select(TrainingExample.domain_id)))
        assert row.train_examples == 24 and row.test_examples == held > 0


def scores(right, pages, alone_right, alone):
    return {"groups": {"ai": {"pages": pages, "correct": right,
                              "thresholds": {"0.8": {"answered": alone, "correct": alone_right}}}}}


def test_a_model_is_only_replaced_by_one_about_as_good():
    old = scores(780, 1000, 390, 400)
    assert yasmama.worse_than(scores(775, 1000, 390, 400), old) is None  # half a point: two trainings differ that much
    assert "78.0 %" in yasmama.worse_than(scores(740, 1000, 390, 400), old)
    assert "at least 0.8 sure" in yasmama.worse_than(scores(790, 1000, 480, 500), old)  # sure and wrong more often
    assert yasmama.worse_than(scores(790, 1000, 90, 100), old) is None  # too few sure pages to tell


def models(engine):
    with Session(engine) as s:
        return {m.version: (m.is_current, (m.metrics or {}).get("set_aside"), m.object_key is not None)
                for m in s.scalars(select(LocalModel).order_by(LocalModel.trained_at))}


def test_a_model_worse_in_the_exam_is_stored_but_not_used(engine, clean, monkeypatch):
    from datetime import UTC, datetime, timedelta

    store = trained(engine)
    [first] = models(engine)
    monkeypatch.setattr(yasmama, "worse_than", lambda new, old: "exam: worse")
    for day in (1, 2, 3):
        with Session(engine) as s, s.begin():
            row = train(s, store, S.model_copy(update={"local_keep_models": 1}), now=datetime.now(UTC) + timedelta(days=day))
            assert row.metrics["set_aside"] == "exam: worse"
            last = row.version
    state = models(engine)
    assert state[first] == (True, None, True)  # still in use, and its weights are kept although three are newer
    assert [v[0] for v in state.values()] == [True, False, False, False]
    with Session(engine) as s, s.begin():  # a person may still choose it
        assert yasmama.use(s, last) is None
        assert "no kept weights" in yasmama.use(s, "nope")
    assert models(engine)[last] == (True, None, True) and not models(engine)[first][0]


def audited(engine, version, *, agree, differ):
    """Pages the cascade would have answered but EVREN was asked too."""
    with Session(engine) as s, s.begin():
        domain_id = s.scalar(select(Domain.id).limit(1))
        for i in range(agree + differ):
            p = AIPrediction(domain_id=domain_id, provider="evren", model="m", prompt_version="p", taxonomy_version="2.0.0",
                             validation_status=ValidationStatus.VALID, confidence=0.95, requires_human_review=False,
                             primary_category_id="news" if i < agree else "e-commerce")
            s.add(p)
            s.flush()
            s.add(LocalPrediction(domain_id=domain_id, ai_prediction_id=p.id, model_version=version,
                                  primary_category_id="news", confidence=0.93, top=[["news", 0.93]]))


def test_a_model_that_does_badly_in_real_work_makes_way_for_the_one_before(engine, clean):
    from datetime import UTC, datetime, timedelta

    store = trained(engine)
    graduate(engine)
    [first] = models(engine)
    with Session(engine) as s, s.begin():
        second = train(s, store, S, now=datetime.now(UTC) + timedelta(days=7)).version
    graduate(engine)
    audited(engine, second, agree=100, differ=20)
    with Session(engine) as s, s.begin():
        assert yasmama.step_back(s, S) is None  # bad, but too few pages to be sure
    audited(engine, second, agree=40, differ=0)
    with Session(engine) as s, s.begin():
        assert yasmama.step_back(s, S) == "live: same answer as the AI on 140 of 160 pages it may answer alone"
        assert yasmama.step_back(s, S) is None
    state = models(engine)
    assert state[first][0] and not state[second][0] and state[second][1].startswith("live:")

    audited(engine, first, agree=100, differ=60)  # the earlier one fails too, and nothing is left behind it
    with Session(engine) as s, s.begin():
        assert yasmama.step_back(s, S)
        row = s.scalar(select(LocalModel).where(LocalModel.is_current))
        assert row.version == first and yasmama.graduated_categories(row.metrics) == set()  # it only watches now
        assert yasmama.rival(s, store) is None  # and the next training takes over without beating it
        assert "answers nothing alone" in yasmama.report(s, S)


def test_a_model_that_does_well_stays(engine, clean):
    trained(engine)
    graduate(engine)
    [version] = models(engine)
    audited(engine, version, agree=196, differ=4)
    with Session(engine) as s, s.begin():
        assert yasmama.live_cascade(s, S, s.scalar(select(LocalModel))) == (196, 200)
        assert yasmama.step_back(s, S) is None
    assert models(engine)[version] == (True, None, True)


def test_the_daily_check_trains_when_a_week_has_passed(engine, clean, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update
    from sqlalchemy.orm import sessionmaker

    sent = []
    monkeypatch.setattr(classify_tasks, "get_settings", lambda: S)
    monkeypatch.setattr(classify_tasks, "session_factory", lambda: sessionmaker(bind=engine))
    monkeypatch.setattr(classify_tasks.yasmama_train, "apply_async", lambda **kw: sent.append(kw))
    assert classify_tasks.yasmama_check.run() == "training"  # no model yet
    trained(engine)
    assert classify_tasks.yasmama_check.run() == "ok" and len(sent) == 1
    with Session(engine) as s, s.begin():
        s.execute(update(LocalModel).values(trained_at=datetime.now(UTC) - timedelta(days=7) + timedelta(minutes=5)))
    assert classify_tasks.yasmama_check.run() == "training" and sent[-1] == {"expires": 12 * 3600}
    monkeypatch.setattr(classify_tasks, "get_settings", lambda: Settings(_env_file=None, local_shadow=False))
    assert classify_tasks.yasmama_check.run() == "off" and len(sent) == 2


def test_training_has_a_worker_of_its_own():
    """With 40,000 pages it takes over an hour: on the main worker it would hold one of two classification slots, and
    Redis would hand the unacknowledged task out a second time after an hour."""
    from pathlib import Path

    import yaml

    from backend.app.worker import celery_app

    root = Path(__file__).resolve().parents[2] / "deployment"
    services = yaml.safe_load((root / "docker-compose.yml").read_text())["services"]
    worker = services["worker-train"]
    assert worker["command"][worker["command"].index("-Q") + 1] == "train"
    assert worker["networks"] == ["core"] and "CATEGORY_EVREN_API_KEY" not in worker["environment"]
    assert "train" not in services["worker"]["command"][services["worker"]["command"].index("-Q") + 1].split(",")
    assert "worker-train" in (root / "scripts/restore.sh").read_text()
    task = celery_app.tasks["category.train.yasmama"]
    assert celery_app.amqp.router.route({}, task.name)["queue"].name == "train"
    assert task.acks_late is False and task.soft_time_limit >= 3 * 3600


# --------------------------------------------------------------------------- over time (admin tab, report)

def shadowed(engine, store, names):
    for name in names:
        scan_id = make_scan(engine, name=name, text="son dakika gündem manşet haber", title="Daily News")
        with Session(engine) as s, s.begin():
            classify_tasks.classify_scan(s, scan_id, S, provider=Scripted(), store=store)


def test_live_counts_per_turkish_day_and_only_confident_ai_answers(engine, clean):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    store = trained(engine)
    shadowed(engine, store, ["a.example.com", "b.example.com", "c.example.com"])
    now = datetime.now(UTC)
    with Session(engine) as s, s.begin():
        ids = sorted(s.scalars(select(LocalPrediction.id)))
        s.execute(update(LocalPrediction).where(LocalPrediction.id == ids[0]).values(created_at=now - timedelta(days=1)))
        s.execute(update(LocalPrediction).where(LocalPrediction.id == ids[1]).values(ai_prediction_id=None))
        version = s.scalar(select(LocalModel.version))
    with Session(engine) as s:
        out = yasmama.live(s, S, now=now, days=7)
    days = {d["day"]: d for d in out["daily"]}
    today = (now + timedelta(hours=S.app_utc_offset_hours)).date()
    assert sorted(days) == [str(today - timedelta(days=1)), str(today)]
    assert days[str(today)]["guesses"] == 2 and days[str(today)]["compared"] == 1  # one guess has no AI answer
    assert days[str(today)]["models"] == [version]
    assert out["compared"] == 2 and out["thresholds"][0] == {"threshold": 0.0, "answered": 2, "agree": 2}
    with Session(engine) as s:
        assert [d["day"] for d in yasmama.live(s, S, now=now, days=1)["daily"]] == [str(today)]
        assert "### Per day" in yasmama.report(s, S)


def test_the_admin_tab_shows_models_and_days(engine, clean, client, admin):
    from datetime import UTC, datetime, timedelta

    assert client.get("/api/v1/admin/yasmama").status_code == 401
    empty = client.get("/api/v1/admin/yasmama", headers=admin).json()
    assert empty["current"] is None and empty["models"] == [] and empty["daily"] == []
    store = trained(engine)
    with Session(engine) as s, s.begin():
        train(s, store, S, now=datetime.now(UTC) + timedelta(minutes=1))  # a second model: history oldest first
    yasmama._loaded.clear()
    shadowed(engine, store, ["a.example.com"])
    body = client.get("/api/v1/admin/yasmama?days=7", headers=admin).json()
    assert [m["current"] for m in body["models"]] == [False, True]
    assert all("macro_recall" in m and "class_balance" in m for m in body["models"])
    assert body["current"]["version"] == body["models"][-1]["version"]
    held = body["current"]["human"] or body["current"]["ai"]
    assert [t["threshold"] for t in held["thresholds"]] == [0.5, 0.7, 0.8, 0.9, 0.95]
    assert body["alone_threshold"] == 0.8 and body["compared"] == 1
    assert body["daily"][-1]["guesses"] == 1 and body["daily"][-1]["agree"] == 1
    assert {c["category"] for c in body["categories"]} <= set(WORDS)
    assert client.get("/api/v1/admin/yasmama?days=91", headers=admin).status_code == 422


# --------------------------------------------------------------------------- Faz 3: the cascade

CASCADE = S.model_copy(update={"local_cascade": True, "local_cascade_audit_rate": 0.0, "local_cascade_threshold": 0.5,
                               "local_cascade_min_samples": 5, "confidence_auto_approve_ordinary": 0.6,
                               "confidence_extra_validation": 0.55})  # the toy model is not very sure


def graduate(engine, category="news"):
    """Give the current model held-out scores that pass the gate for ``category`` (the toy corpus is too small)."""
    with Session(engine) as s, s.begin():
        row = s.scalar(select(LocalModel).where(LocalModel.is_current))
        metrics = dict(row.metrics)
        metrics["categories"] = {**metrics["categories"], category: {
            "pages": 30, "guessed": 30, "correct": 30, "alone_guessed": 30, "alone_correct": 30}}
        row.metrics = metrics


def test_the_cascade_answers_a_graduated_category_without_the_ai(engine, clean):
    from database.models import AIPrediction

    store = trained(engine)
    graduate(engine)
    scan_id = make_scan(engine, text="son dakika gündem manşet haber", title="Daily News")
    ai = Scripted()
    with Session(engine) as s, s.begin():
        out = classify_tasks.classify_scan(s, scan_id, CASCADE, provider=ai, store=store)
    assert ai.calls == 0 and out.action == "applied"
    with Session(engine) as s:
        pred = s.get(AIPrediction, out.prediction_ids[0])
        assert pred.provider == yasmama.CASCADE_PROVIDER and pred.primary_category_id == "news"
        assert s.scalar(select(LocalPrediction)).ai_prediction_id == pred.id
        assert s.scalar(select(Domain).where(Domain.normalized_domain == "news.example.com")).primary_category_id == "news"

    # not graduated, or picked for the audit sample: the AI answers as before
    for settings in (CASCADE.model_copy(update={"local_cascade_min_samples": 31}),
                     CASCADE.model_copy(update={"local_cascade_audit_rate": 1.0})):
        scan_id = make_scan(engine, text="son dakika gündem manşet haber", title="Daily News")
        ai = Scripted()
        with Session(engine) as s, s.begin():
            classify_tasks.classify_scan(s, scan_id, settings, provider=ai, store=store)
        assert ai.calls == 1


def test_the_cascade_neither_trains_on_nor_grades_its_own_answers(engine, clean):
    from datetime import UTC, datetime

    store = trained(engine)
    graduate(engine)
    with Session(engine) as s, s.begin():
        snapshot(s, CASCADE)
    before = examples(engine)
    with Session(engine) as s:
        before_live = yasmama.live(s, CASCADE, now=datetime.now(UTC), days=1)
    scan_id = make_scan(engine, name="cascade.example.com", text="son dakika gündem manşet haber", title="Daily News")
    with Session(engine) as s, s.begin():
        assert classify_tasks.classify_scan(s, scan_id, CASCADE, provider=Scripted(), store=store).action == "applied"
        assert s.scalar(select(Domain).where(Domain.normalized_domain == "cascade.example.com")).primary_category_id == "news"

    with Session(engine) as s, s.begin():
        snapshot(s, CASCADE)
    assert examples(engine) == before  # its published answer is no training label
    with Session(engine) as s:
        after_live = yasmama.live(s, CASCADE, now=datetime.now(UTC), days=1)
    assert after_live["compared"] == before_live["compared"] and after_live["daily"] == before_live["daily"]

    # a person's decision on the same domain is a label again
    with Session(engine) as s, s.begin():
        dc = s.scalar(select(DomainCategory).join(Domain).where(Domain.normalized_domain == "cascade.example.com",
                                                               DomainCategory.is_primary,
                                                               DomainCategory.valid_to.is_(None)))
        dc.origin = AssignmentOrigin.HUMAN
    with Session(engine) as s, s.begin():
        snapshot(s, CASCADE)
    assert examples(engine)["cascade.example.com"] == ("news", "human")


def test_the_cascade_answers_sensitive_and_mirror_pages_only_under_their_rules(engine, clean, monkeypatch):
    from database.models import DataSource, DomainSourceRecord

    store = trained(engine)
    graduate(engine)
    with Session(engine) as s, s.begin():  # held-out figures that pass the strict gate for illegal-gambling
        row = s.scalar(select(LocalModel).where(LocalModel.is_current))
        row.metrics = {**row.metrics, "categories": {**row.metrics["categories"], "illegal-gambling": {
            "pages": 200, "guessed": 150, "correct": 150, "alone_guessed": 150, "alone_correct": 150,
            "strict_guessed": 120, "strict_correct": 120}}}

    class Sure:  # the toy model is never 0.97 sure: a stand-in with a fixed guess
        version = "fake"
        guess = [("illegal-gambling", 0.995), ("gaming", 0.005)]

        def predict(self, pages):
            return [self.guess for _ in pages]

    monkeypatch.setattr(yasmama, "current", lambda session, store: Sure())
    monkeypatch.setattr(yasmama, "SENSITIVE_AUDIT_RATE", 0.0)

    def ask(name, source=None, settings=CASCADE, guess=None):
        Sure.guess = guess or [("illegal-gambling", 0.995), ("gaming", 0.005)]
        scan_id = make_scan(engine, name, text="deneme bonusu canlı bahis giriş", title="Bahis")
        if source:
            with Session(engine) as s, s.begin():
                d = s.scalar(select(Domain).where(Domain.normalized_domain == name))
                s.add(DomainSourceRecord(domain_id=d.id,
                                         source_id=s.scalar(select(DataSource.id).where(DataSource.slug == source))))
        ai = Scripted(primary_category="illegal-gambling")
        with Session(engine) as s, s.begin():
            classify_tasks.classify_scan(s, scan_id, settings, provider=ai, store=store)
        return ai.calls

    assert ask("betxyz741.com") == 0                              # sure, graduated: answered locally
    assert ask("betxyz742.com", source="ct-mirror-watch") == 0   # a numbered mirror: what that watch looks for
    assert ask("betxyz743.com", source="ct-mirror-watch", guess=[("news", 0.99)]) == 1  # anything else: EVREN
    assert ask("betxyz744.com", source="ct-brand-watch") == 1    # a brand look-alike: never locally
    assert ask("nesine-giris1.com") == 1                          # a licensed brand's name
    assert ask("betxyz745.com", guess=[("illegal-gambling", 0.98), ("gambling", 0.02)]) == 1  # leans to legal
    assert ask("betxyz746.com", guess=[("illegal-gambling", 0.96), ("gaming", 0.04)]) == 1   # below 0.97
    assert ask("betxyz747.com", settings=CASCADE.model_copy(update={"local_cascade_sensitive": []})) == 1
    with Session(engine) as s:
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "betxyz741.com"))
        assert d.primary_category_id == "illegal-gambling"
