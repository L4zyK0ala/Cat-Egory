import fakeredis
import idna
import pytest
from sqlalchemy.orm import Session, sessionmaker

from common.config import Settings
from integrations import lookalike
from integrations.brand_watch import default_watchlist
from integrations.ct_watch import handle
from integrations.engine import sync
from tests.integration.test_classification import Scripted, domain, make_scan, run
from tests.integration.test_integrations import approved

TOP_CSV = b"GlobalRank,TldRank,Domain\n1,1,google.com\n2,2,amazon.com\n3,3,wikipedia.org\n"
ENTRY = {"name": "Top", "kind": "dataset", "format": "csv", "feed_url": "https://lists.example.com/top.csv",
         "discover": True}


@pytest.fixture
def top_source(engine, clean, monkeypatch):
    monkeypatch.setattr(lookalike, "TOP_SOURCE", "test-top-lookalike")
    monkeypatch.setattr(lookalike, "_cache", None)
    with Session(engine) as s, s.begin():
        approved(s, "test-top-lookalike", ENTRY)
        sync(s, "test-top-lookalike", data=TOP_CSV, entry=ENTRY)
    yield
    lookalike._cache = None


def test_lookalike_of_popular_site_goes_to_a_person_and_can_be_flagged(engine, top_source, client, admin):
    fake = idna.encode("аmazon.com", uts46=True).decode()  # Cyrillic а
    out = run(engine, make_scan(engine, fake), Scripted(primary_category="e-commerce", confidence=0.99))
    assert (out.action, out.reason) == ("review", "lookalike_of:amazon.com")
    assert client.get(f"/api/v1/domain/{fake}").json()["categories"] == []  # nothing published

    task = client.get("/api/v1/admin/reviews", headers=admin).json()["items"][0]
    r = client.post(f"/api/v1/admin/reviews/{task['id']}/decision", headers=admin,
                    json={"action": "set", "primary": "e-commerce", "risk": ["lookalike-domain", "phishing"]})
    assert r.status_code == 200
    risk = client.get(f"/api/v1/domain/{fake}").json()["risk"]
    assert risk["lookalike_domain"] and risk["phishing"]

    # the protected site itself is classified normally
    assert run(engine, make_scan(engine, "amazon.com"), Scripted(primary_category="e-commerce")).action == "applied"


def test_ct_stream_queues_homographs_of_popular_sites(engine, top_source):
    names = [idna.encode("gооgle.com", uts46=True).decode(), "google.com", "amazom.com", "random-shop.net"]
    with Session(engine) as s:
        top = lookalike.load_top_index(s, 1000)
    queued = handle(names, default_watchlist(), fakeredis.FakeRedis(), Settings(_env_file=None),
                    sessionmaker(bind=engine), top)
    assert queued == 2


def test_parked_lookalikes_are_watched_not_queued(engine, top_source, client, admin, capsys):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from backend import cli
    from database.models import ClassificationStatus, Domain, ReviewStatus, ReviewTask

    parked = dict(primary_category="parked-domains", secondary_categories=[])
    out = run(engine, make_scan(engine, "amazom.com"), Scripted(confidence=0.96, **parked))
    assert (out.action, out.reason) == ("watch", "parked_lookalike")
    with Session(engine) as s:
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "amazom.com"))
        assert d.classification_status == ClassificationStatus.REANALYZE and d.primary_category_id is None
        assert timedelta(days=6) < d.next_scan - datetime.now(UTC) <= timedelta(days=7)  # re-checked weekly
    # parked however unsure the model is (reviewers kept "parked" on all 400 such pages); a threat claim or a real
    # page still goes to a person
    assert run(engine, make_scan(engine, "amazan.com"), Scripted(confidence=0.45, **parked)).action == "watch"
    assert run(engine, make_scan(engine, "anazon.com"),
               Scripted(confidence=0.97, risk_categories=["phishing"], **parked)).action == "review"
    assert run(engine, make_scan(engine, "amazcn.com"), Scripted(primary_category="banking")).action == "review"

    # queues: look-alikes and threat claims apart from category questions
    run(engine, make_scan(engine, "news.example.com"), Scripted(confidence=0.6))
    by_queue = {q: [i["domain"] for i in client.get("/api/v1/admin/reviews", headers=admin,
                                                    params={"queue": q}).json()["items"]]
                for q in ("categories", "threats", "all")}
    assert by_queue["categories"] == ["news.example.com"]
    assert by_queue["threats"] == ["anazon.com", "amazcn.com"] and len(by_queue["all"]) == 3
    stats = client.get("/api/v1/stats").json()
    assert (stats["pending_reviews"], stats["pending_threat_candidates"]) == (1, 2)

    # a review opened before the rule existed (sure, parked) is closed by the triage command
    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "amazom.com"))
        s.add(ReviewTask(domain_id=d.id, reason="lookalike_of:amazon.com", status=ReviewStatus.OPEN,
                         ai_prediction_id=out.prediction_ids[0]))
    assert cli.main(["triage-lookalikes"]) == 0 and "dry run: would close 1" in capsys.readouterr().out
    assert cli.main(["triage-lookalikes", "--yes"]) == 0 and "closed 1 parked" in capsys.readouterr().out
    assert client.get("/api/v1/stats").json()["pending_threat_candidates"] == 2  # the threat claim and the real page


def test_threat_flags_on_popular_or_official_sites_need_confirmation(engine, top_source, client, admin, make_key):
    """A subdomain of a popular site (here amazon.com from the top list), a brand's official domain or a .gov.tr
    name is almost never a threat: the API asks for confirmation (409 protected_domain) first."""
    names = ["api-glb.smoot.amazon.com", "giris.akbank.com", "ornek.gov.tr", "random-shop.net"]
    for name in names:
        run(engine, make_scan(engine, name), Scripted(confidence=0.6))  # opens a category review
    tasks = {t["domain"]: t["id"] for t in client.get("/api/v1/admin/reviews", headers=admin).json()["items"]}

    def decide(name, **extra):
        return client.post(f"/api/v1/admin/reviews/{tasks[name]}/decision", headers=admin,
                           json={"action": "approve", "risk": ["scam"]} | extra)

    for name, owner in (("api-glb.smoot.amazon.com", "amazon.com"), ("giris.akbank.com", "akbank.com"),
                        ("ornek.gov.tr", ".gov.tr")):
        r = decide(name)
        assert r.status_code == 409 and r.json()["error"]["code"] == "protected_domain", name
        assert r.json()["error"]["details"]["owner"] == owner
    assert decide("api-glb.smoot.amazon.com", confirm_protected=True).status_code == 200
    assert decide("random-shop.net").status_code == 200  # an ordinary site: no question

    # the same guard on the admin threats API and when accepting a "this is phishing" report
    body = {"domain": "giris.akbank.com", "types": ["phishing"], "evidence": "login form on the page"}
    assert client.post("/api/v1/admin/threats", headers=admin, json=body).status_code == 409
    assert client.post("/api/v1/admin/threats", headers=admin, json=body | {"confirm_protected": True}).status_code == 201
    client.post("/api/v1/community/report", headers=make_key("contributor")[0], json={
        "domain": "ornek.gov.tr", "type": "false_negative", "category": "phishing",
        "reason": "The page asks for e-Devlet passwords."})
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    r = client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin, json={"action": "accept"})
    assert r.status_code == 409
    assert client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin,
                       json={"action": "accept", "confirm_protected": True}).status_code == 200


def test_parked_lookalike_whose_only_claim_is_the_name_is_watched(engine, top_source):
    """gsoogle.com: parked page, the model adds "lookalike-domain" because of the name alone."""
    parked = dict(primary_category="parked-domains", secondary_categories=[], confidence=0.95)
    out = run(engine, make_scan(engine, "gooogle.com"), Scripted(risk_categories=["lookalike-domain"], **parked))
    assert (out.action, out.reason) == ("watch", "parked_lookalike")
    out = run(engine, make_scan(engine, "googie.com"),
              Scripted(risk_categories=["lookalike-domain", "phishing"], **parked))
    assert out.action == "review"  # any claim beyond the name: a person decides
    out = run(engine, make_scan(engine, "goog1e.com"),
              Scripted(risk_categories=["lookalike-domain"], requires_human_review=True, **parked))
    assert out.action == "watch"  # on a look-alike the model asks for a person because of the name alone
    out = run(engine, make_scan(engine, "gooqle.com"),
              Scripted(risk_categories=["lookalike-domain", "suspicious"], **parked))
    assert (out.action, out.reason) == ("watch", "parked_lookalike")  # patteon.com: a vague claim, no page evidence
    out = run(engine, make_scan(engine, "googlle.com"),
              Scripted(risk_categories=["suspicious", "scam"], **parked))
    assert out.action == "review"  # a concrete claim still goes to a person


def test_unsure_parked_lookalikes_are_watched_too(engine, top_source, capsys):
    from sqlalchemy import select

    from backend import cli
    from database.models import AIPrediction, Domain, ReviewStatus, ReviewTask

    parked = dict(primary_category="parked-domains", secondary_categories=[], risk_categories=["lookalike-domain"])
    second = Scripted(model="second", primary_category="business")
    out = run(engine, make_scan(engine, "gooogle.com"), Scripted(confidence=0.8, **parked), second=second)
    assert (out.action, len(out.prediction_ids), second.calls) == ("watch", 1, 0)  # no second model needed
    assert run(engine, make_scan(engine, "googel.com"), Scripted(confidence=0.4, **parked)).action == "watch"

    # reviews opened before: unsure parked pages are closed; one where a later answer saw a real page stays
    with Session(engine) as s, s.begin():
        for name, conf, later in (("goog1e.com", 0.8, None), ("gogle.com", 0.5, None), ("googie.com", 0.8, "business")):
            make = Domain(domain=name, normalized_domain=name, registrable_domain=name, public_suffix="com")
            s.add(make)
            s.flush()
            first = AIPrediction(domain_id=make.id, provider="evren", model="m", prompt_version="x",
                                 taxonomy_version="3.0.0", validation_status="valid", primary_category_id="parked-domains",
                                 confidence=conf, risk_flags=["lookalike-domain"])
            s.add(first)
            s.flush()
            if later:
                s.add(AIPrediction(domain_id=make.id, provider="evren", model="second", prompt_version="x",
                                   taxonomy_version="3.0.0", validation_status="valid", primary_category_id=later,
                                   confidence=0.8))
            s.add(ReviewTask(domain_id=make.id, reason="brand_lookalike", ai_prediction_id=first.id))
    with Session(engine) as s:
        names, left = cli.triage_lookalikes(s, dry_run=True)
        assert cli.second_opinion_tasks(s) == []
    assert sorted(names) == ["gogle.com", "goog1e.com"] and left == {"models_disagree": 1}
    assert cli.main(["triage-lookalikes", "--yes"]) == 0
    with Session(engine) as s:
        still = [s.get(Domain, t.domain_id).normalized_domain
                 for t in s.scalars(select(ReviewTask).where(ReviewTask.status == ReviewStatus.OPEN))]
    assert still == ["googie.com"]


def test_a_second_opinion_queued_twice_asks_the_model_once(engine, top_source):
    from backend import cli
    from backend.app.classify_tasks import second_opinion_for_task
    from tests.integration.test_classification import S

    run(engine, make_scan(engine, "news.example.com"), Scripted(confidence=0.8))  # 0.70-0.89: a second model may settle
    with Session(engine) as s:
        (task_id,) = cli.second_opinion_tasks(s)
    first, again = Scripted(model="second", primary_category="banking"), Scripted(model="second")
    for provider in (first, again):  # the CLI was run twice before the worker got to it
        with Session(engine) as s, s.begin():
            second_opinion_for_task(s, task_id, S, second=provider)
    assert (first.calls, again.calls) == (1, 0)
    with Session(engine) as s:
        assert cli.second_opinion_tasks(s) == []


def test_a_registrable_already_judged_harmless_is_not_queued_again(engine, top_source, capsys):
    """teb.pl: a Polish school group; every subdomain matched the "teb" token and went to a person."""
    from sqlalchemy import select

    from backend import cli
    from classification.engine import harmless_registrable
    from database.models import ReviewStatus, ReviewTask, ThreatIntelligence

    def judged(name):  # the watcher queued it, a person decided its look-alike review, with no threat flag
        queued([name])
        out = run(engine, make_scan(engine, name), Scripted(primary_category="education", confidence=0.95))
        assert out.reason == "brand_lookalike"
        with Session(engine) as s, s.begin():
            for t in s.scalars(select(ReviewTask).where(ReviewTask.status == ReviewStatus.OPEN)):
                t.status = ReviewStatus.DONE

    def queued(names):
        return handle(names, default_watchlist(), fakeredis.FakeRedis(), Settings(_env_file=None), sessionmaker(bind=engine))

    for name in ("portal.teb.pl", "moodle.teb.pl"):
        judged(name)
    with Session(engine) as s:
        assert not harmless_registrable(s, "teb.pl")  # two are not enough
    judged("rekrutacja.teb.pl")
    with Session(engine) as s:
        assert harmless_registrable(s, "teb.pl")
        assert not harmless_registrable(s, "temporary.site")  # shared hosting: every subdomain a different site
    assert queued(["dziennik.teb.pl"]) == 0
    assert queued(["teb-giris.com"]) == 1  # another registrable still comes

    # an open review under it from before is closed by the triage command
    with Session(engine) as s, s.begin():  # as if the watcher had queued it before the rule
        from database.models import DataSource, DomainSourceRecord
        make_scan(engine, "kursy.teb.pl")
        src = s.scalar(select(DataSource.id).where(DataSource.slug == "ct-brand-watch"))
        s.add(DomainSourceRecord(domain_id=domain(engine, "kursy.teb.pl").id, source_id=src))
    run(engine, make_scan(engine, "kursy.teb.pl"), Scripted(primary_category="education", confidence=0.95))
    with Session(engine) as s:
        names, _ = cli.triage_lookalikes(s, dry_run=True)
    assert "kursy.teb.pl" in names

    # a threat flag anywhere under it brings it back to people; a flag taken back does not
    from sqlalchemy import update

    from classification.engine import record_threats
    with Session(engine) as s, s.begin():
        record_threats(s, s.merge(domain(engine, "moodle.teb.pl")), ["suspicious"])
    with Session(engine) as s:
        assert not harmless_registrable(s, "teb.pl") and s.scalar(select(ThreatIntelligence.id)) is not None
    with Session(engine) as s, s.begin():
        s.execute(update(ThreatIntelligence).values(is_active=False))  # withdrawn by a person
    with Session(engine) as s:
        assert harmless_registrable(s, "teb.pl")
    with Session(engine) as s, s.begin():  # the site was a threat and expired: that still counts
        s.execute(update(ThreatIntelligence).values(raw={"expired_at": "2026-12-06T00:00:00+00:00"}))
    with Session(engine) as s:
        assert not harmless_registrable(s, "teb.pl")
