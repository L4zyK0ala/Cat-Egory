"""Numbered mirrors of illegal-betting families need no review once the AI or the name settles them (engine.mirror_rule)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from classification.confidence import DEFAULT_POLICY
from classification.engine import apply_categories, settle_mirror_reviews
from classification.taxonomy import default_taxonomy
from database.models import (
    AssignmentOrigin,
    ClassificationStatus,
    DataSource,
    DomainCategory,
    DomainSourceRecord,
    ReviewStatus,
    ReviewTask,
)
from tests.integration.test_classification import Scripted, current, domain, make_scan, reviews, run

GAMBLING = {"primary_category": "illegal-gambling", "secondary_categories": []}
PARKED = {"primary_category": "parked-domains", "secondary_categories": []}


def mirror(engine, name):
    scan = make_scan(engine, name, text="Bu alan adı satılık", title=name)
    with Session(engine) as s, s.begin():
        src = s.scalar(select(DataSource.id).where(DataSource.slug == "ct-mirror-watch"))
        s.add(DomainSourceRecord(domain_id=domain(engine, name).id, source_id=src))
    return scan


def source_of(engine, name):
    with Session(engine) as s:
        return s.scalar(select(DataSource.slug).join(DomainCategory, DomainCategory.source_id == DataSource.id)
                        .where(DomainCategory.domain_id == domain(engine, name).id, DomainCategory.is_primary,
                               DomainCategory.valid_to.is_(None)))


def test_an_unsure_ai_answer_on_a_mirror_is_published(engine, clean):
    out = run(engine, mirror(engine, "superbet123.com"),
              Scripted(**GAMBLING, confidence=0.62, requires_human_review=True))
    assert (out.action, out.reason) == ("applied", "mirror_ai")
    assert current(engine, "superbet123.com") == [("illegal-gambling", True, "ai")]
    assert reviews(engine) == []
    # the same answer for a domain that is not a known family's mirror still goes to a person
    run(engine, make_scan(engine, "superbet-news.com"), Scripted(**GAMBLING, confidence=0.62, requires_human_review=True))
    assert reviews(engine) == [("model_requested_review", "open")]


def test_a_parked_mirror_with_a_betting_name_is_labelled_by_the_rule(engine, clean):
    out = run(engine, mirror(engine, "casinoroyal77.com"), Scripted(**PARKED, confidence=0.97))
    assert (out.action, out.reason) == ("applied", "mirror_parked")
    assert current(engine, "casinoroyal77.com") == [("illegal-gambling", True, "rule")]
    assert source_of(engine, "casinoroyal77.com") == "cat-egory-mirror-rule"  # a rule, not the AI's answer
    # a parked mirror without a betting word is just parked
    run(engine, mirror(engine, "starmedia77.com"), Scripted(**PARKED, confidence=0.97))
    assert current(engine, "starmedia77.com") == [("parked-domains", True, "ai")]
    # once the page goes live as something else, the AI's confident answer replaces the rule's label
    run(engine, make_scan(engine, "casinoroyal77.com"), Scripted(primary_category="news", confidence=0.97))
    assert current(engine, "casinoroyal77.com")[0][:2] == ("news", True)


def test_threat_claims_and_people_are_never_skipped(engine, clean):
    run(engine, mirror(engine, "megabet55.com"), Scripted(**GAMBLING, confidence=0.95, risk_categories=["scam"]))
    assert reviews(engine) == [("risk_claim", "open")]  # a threat claim still goes to a person
    with Session(engine) as s, s.begin():  # a person decided the site's category before
        apply_categories(s, s.get(type(domain(engine, "megabet55.com")), domain(engine, "megabet55.com").id),
                         primary="sports", secondary=[], confidence=None, origin=AssignmentOrigin.HUMAN,
                         taxonomy=default_taxonomy(), status=ClassificationStatus.VERIFIED)
    run(engine, make_scan(engine, "megabet55.com"), Scripted(**PARKED, confidence=0.97))
    assert current(engine, "megabet55.com") == [("sports", True, "human")]


def test_reviews_opened_before_the_rule_are_settled(engine, clean):
    from database.models import AIPrediction

    for name, cat, conf, reason in (("bigbet10.com", "illegal-gambling", 0.7, "model_requested_review"),
                                    ("slotking20.com", "parked-domains", 0.6, "low_confidence"),
                                    ("dailynews30.com", "parked-domains", 0.6, "low_confidence"),  # no betting word
                                    ("vipbet40.com", "illegal-gambling", 0.9, "risk_claim")):  # a threat claim
        mirror(engine, name)
        with Session(engine) as s, s.begin():
            d = domain(engine, name)
            p = AIPrediction(domain_id=d.id, provider="evren", model="m", prompt_version="x", taxonomy_version="3.0.0",
                             validation_status="valid", primary_category_id=cat, confidence=conf,
                             risk_flags=["scam"] if reason == "risk_claim" else [])
            s.add(p)
            s.flush()
            s.add(ReviewTask(domain_id=d.id, ai_prediction_id=p.id, reason=reason))
    with Session(engine) as s, s.begin():
        assert settle_mirror_reviews(s, policy=DEFAULT_POLICY, taxonomy=default_taxonomy(), dry_run=True) == \
            {"ai": 1, "parked": 1}
    assert all(status == "open" for _, status in reviews(engine))  # a dry run changes nothing
    with Session(engine) as s, s.begin():
        settle_mirror_reviews(s, policy=DEFAULT_POLICY, taxonomy=default_taxonomy())
    assert current(engine, "bigbet10.com") == [("illegal-gambling", True, "ai")]
    assert current(engine, "slotking20.com") == [("illegal-gambling", True, "rule")]
    with Session(engine) as s:
        still_open = {s.get(type(domain(engine, "bigbet10.com")), t.domain_id).normalized_domain
                      for t in s.scalars(select(ReviewTask).where(ReviewTask.status == ReviewStatus.OPEN))}
    assert still_open == {"dailynews30.com", "vipbet40.com"}


def decoy(engine, name, final_url, label=None):
    """A family mirror whose page ends on ``final_url`` (the scan's redirect)."""
    from database.models import ScanResult

    scan = mirror(engine, name)
    with Session(engine) as s, s.begin():
        s.get(ScanResult, scan).final_url = final_url
        if label:
            for rec in s.scalars(select(DomainSourceRecord).where(DomainSourceRecord.domain_id == domain(engine, name).id,
                                                                  DomainSourceRecord.source_category.is_(None))):
                rec.source_category = f"mirror: {label}"
    return scan


def test_a_mirror_behind_a_decoy_gets_its_familys_category(engine, clean):
    # a betting mirror redirected to Google's DNS page, and the AI judged that page (2026-12-15)
    out = run(engine, decoy(engine, "showbetz783.com", "https://dns.google/",
                            "illegal-gambling (showbetz*, like showbetz700.com)"),
              Scripted(primary_category="web-hosting", confidence=0.97))
    assert (out.action, out.reason) == ("applied", "mirror_decoy")
    assert current(engine, "showbetz783.com") == [("illegal-gambling", True, "rule")]
    assert source_of(engine, "showbetz783.com") == "cat-egory-mirror-rule"
    # a protected site (Facebook) and a registry's holding page; a piracy family keeps its own category
    run(engine, decoy(engine, "camvitrinx146.monster", "https://www.facebook.com/",
                      "illegal-gambling (camvitrinx*, like camvitrinx120.monster)"),
        Scripted(primary_category="social-networking", confidence=0.97))
    assert current(engine, "camvitrinx146.monster") == [("illegal-gambling", True, "rule")]
    run(engine, decoy(engine, "dizifilmx12.xyz", "https://registrypool.com/", "piracy (dizifilmx*, like dizifilmx9.xyz)"),
        Scripted(primary_category="web-hosting", confidence=0.95))
    assert current(engine, "dizifilmx12.xyz") == [("piracy", True, "rule")]
    assert reviews(engine) == []


def test_a_redirect_that_is_no_decoy_is_judged_as_before(engine, clean):
    # the family's next numbered mirror is no decoy: the AI sees what is there
    run(engine, decoy(engine, "casinomaxi657.com", "https://www.casinomaxi9322.com/",
                      "illegal-gambling (casinomaxi*, like casinomaxi600.com)"),
        Scripted(primary_category="news", confidence=0.97))
    assert current(engine, "casinomaxi657.com")[0][:3] == ("news", True, "ai")
    # without a family label the name must say betting before a decoy means anything
    run(engine, decoy(engine, "starmedia78.com", "https://dns.google/"),
        Scripted(primary_category="search-engines", confidence=0.97))
    assert current(engine, "starmedia78.com")[0][:3] == ("search-engines", True, "ai")
    run(engine, decoy(engine, "fenombetx962.com", "https://dns.google/"),
        Scripted(primary_category="search-engines", confidence=0.97))
    assert current(engine, "fenombetx962.com") == [("illegal-gambling", True, "rule")]
    # a domain the mirror watch did not queue is never touched by the rule
    scan = make_scan(engine, "betterliving.com")
    with Session(engine) as s, s.begin():
        from database.models import ScanResult

        s.get(ScanResult, scan).final_url = "https://dns.google/"
    run(engine, scan, Scripted(primary_category="search-engines", confidence=0.97))
    assert current(engine, "betterliving.com")[0][:3] == ("search-engines", True, "ai")


def test_settle_relabels_mirrors_published_as_their_decoy(engine, clean):
    run(engine, decoy(engine, "kingbet55.com", "https://dns.google/"),
        Scripted(primary_category="search-engines", confidence=0.97))
    with Session(engine) as s, s.begin():  # as the AI published it before the decoy rule existed
        d = s.get(type(domain(engine, "kingbet55.com")), domain(engine, "kingbet55.com").id)
        apply_categories(s, d, primary="search-engines", secondary=[], confidence=0.97, origin=AssignmentOrigin.AI,
                         taxonomy=default_taxonomy(), status=ClassificationStatus.CLASSIFIED)
    run(engine, decoy(engine, "luckybet66.com", "https://www.google.com/"),
        Scripted(primary_category="news", confidence=0.97))
    with Session(engine) as s, s.begin():  # a person decided this one: never relabelled
        d = s.get(type(domain(engine, "luckybet66.com")), domain(engine, "luckybet66.com").id)
        apply_categories(s, d, primary="url-shorteners", secondary=[], confidence=None, origin=AssignmentOrigin.HUMAN,
                         taxonomy=default_taxonomy(), status=ClassificationStatus.VERIFIED)
    assert current(engine, "kingbet55.com")[0][:3] == ("search-engines", True, "ai")
    with Session(engine) as s, s.begin():
        assert settle_mirror_reviews(s, policy=DEFAULT_POLICY, taxonomy=default_taxonomy(), dry_run=True) == \
            {"decoy_published": 1}
    assert current(engine, "kingbet55.com")[0][:3] == ("search-engines", True, "ai")  # a dry run changes nothing
    with Session(engine) as s, s.begin():
        settle_mirror_reviews(s, policy=DEFAULT_POLICY, taxonomy=default_taxonomy())
    assert current(engine, "kingbet55.com") == [("illegal-gambling", True, "rule")]
    assert current(engine, "luckybet66.com") == [("url-shorteners", True, "human")]
