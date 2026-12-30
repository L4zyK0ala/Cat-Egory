"""Administrative command line.

    python -m backend.cli create-admin --email you@example.org --name "Your Name"
    python -m backend.cli create-user  --email mod@example.org --name Mod --role moderator [--password]
    python -m backend.cli create-key   --email mod@example.org --name laptop --scopes scans:read,scans:write
    python -m backend.cli list-keys    [--email mod@example.org] [--active]
    python -m backend.cli revoke-key   --prefix abcdefghij
    python -m backend.cli revoke-sessions [--email you@example.org]    # sign out of the admin UI everywhere
    python -m backend.cli reclassify-provider --provider mock [--yes]
    python -m backend.cli reclassify-category --category gambling [--matching WORDS|piracy] [--limit N] [--yes]
    python -m backend.cli suggest-robots-blocked [--yes]
    python -m backend.cli apply-registry-rules [--yes]
    python -m backend.cli daily-report [--send]
    python -m backend.cli third-party-hosts [--days 30] [--min-sites 3] [--limit 100] [--turkish] [--tsv]

In Docker: ``docker compose ... exec api python -m backend.cli ...`` (add ``-it`` for --password prompts).
API keys are printed exactly once and stored only as hashes.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app import audit
from backend.app.security import EXPLICIT_SCOPES, ROLE_SCOPES, generate_api_key, hash_password, validate_scopes
from common.config import get_settings
from database.models import ApiKey, Role, User
from database.session import session_factory


class CliError(Exception):
    pass


def _user(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise CliError(f"no user with email {email}")
    return user


def create_user(session: Session, *, email: str, name: str, role: Role, password: str | None = None) -> User:
    email = email.strip().lower()
    if "@" not in email or len(email) > 320:
        raise CliError("invalid email address")
    if session.scalar(select(User).where(User.email == email)) is not None:
        raise CliError(f"user {email} already exists")
    user = User(email=email, display_name=name.strip()[:100] or email, role=role,
                password_hash=hash_password(password) if password else None)
    session.add(user)
    session.flush()
    audit.record(session, action="user.create", target_type="user", target_id=user.id,
                 after={"email": email, "role": role.value, "password": bool(password)})
    return user


def create_key(session: Session, user: User, *, name: str, scopes: list[str] | None = None,
               rate_limit: int | None = None, expires_days: int | None = None) -> tuple[ApiKey, str]:
    role = Role(user.role)
    scopes = validate_scopes(role, scopes if scopes is not None else sorted(ROLE_SCOPES[role] - EXPLICIT_SCOPES))
    new = generate_api_key()
    key = ApiKey(user_id=user.id, name=name[:100], prefix=new.prefix, key_hash=new.key_hash, scopes=scopes,
                 rate_limit_per_minute=rate_limit,
                 expires_at=datetime.now(UTC) + timedelta(days=expires_days) if expires_days else None)
    session.add(key)
    session.flush()
    audit.record(session, action="api_key.create", target_type="api_key", target_id=key.id,
                 after={"user_id": user.id, "prefix": new.prefix, "scopes": scopes, "expires_days": expires_days})
    return key, new.key


def revoke_key(session: Session, prefix: str) -> ApiKey:
    key = session.scalar(select(ApiKey).where(ApiKey.prefix == prefix))
    if key is None:
        raise CliError(f"no key with prefix {prefix}")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        audit.record(session, action="api_key.revoke", target_type="api_key", target_id=key.id,
                     after={"prefix": prefix})
    return key


def key_state(key: ApiKey, now: datetime) -> str:
    """revoked, expired (past ``expires_at``: no longer accepted) or active."""
    if key.revoked_at is not None:
        return "revoked"
    if key.expires_at is not None and key.expires_at <= now:
        return "expired"
    return "active"


def revoke_sessions(session: Session, email: str | None = None) -> int:
    """Revoke every admin UI sign-in key not yet revoked (still valid or expired). Returns how many."""
    from backend.app.api.session import SESSION_KEY_NAME

    stmt = select(ApiKey).where(ApiKey.name == SESSION_KEY_NAME, ApiKey.revoked_at.is_(None))
    if email:
        stmt = stmt.where(ApiKey.user_id == _user(session, email).id)
    keys = list(session.scalars(stmt))
    now = datetime.now(UTC)
    for key in keys:
        key.revoked_at = now
    if keys:
        audit.record(session, action="api_key.revoke_sessions", target_type="api_key", target_id=len(keys),
                     after={"prefixes": [k.prefix for k in keys], "email": email})
    return len(keys)


def deactivate_source_domains(session: Session, slug: str, *, dry_run: bool = False) -> tuple[int, int]:
    """Hide domains whose ONLY source is ``slug`` (e.g. a test import) and cancel their queued scans.
    Domains also reported by any other source are left alone. Returns (domains, cancelled_scans)."""
    from sqlalchemy import exists, update

    from database.models import DataSource, Domain, DomainSourceRecord, JobStatus, ScanJob

    source = session.scalar(select(DataSource).where(DataSource.slug == slug))
    if source is None:
        raise CliError(f"no data source {slug}")
    other = exists(select(DomainSourceRecord.id).where(DomainSourceRecord.domain_id == Domain.id,
                                                       DomainSourceRecord.source_id != source.id))
    mine = exists(select(DomainSourceRecord.id).where(DomainSourceRecord.domain_id == Domain.id,
                                                      DomainSourceRecord.source_id == source.id))
    ids = list(session.scalars(select(Domain.id).where(Domain.is_active, mine, ~other)))
    if dry_run or not ids:
        return len(ids), 0
    session.execute(update(Domain).where(Domain.id.in_(ids)).values(is_active=False))
    cancelled = session.execute(update(ScanJob).where(ScanJob.domain_id.in_(ids), ScanJob.status == JobStatus.QUEUED)
                                .values(status=JobStatus.CANCELLED, error_code="source_deactivated")).rowcount
    audit.record(session, action="domains.deactivate_source", target_type="data_source", target_id=slug,
                 after={"domains": len(ids), "cancelled_scans": cancelled})
    return len(ids), cancelled


def reclassify_provider(session: Session, provider: str, *, dry_run: bool = False) -> tuple[int, int]:
    """Re-scan (and so re-classify) active domains whose latest AI prediction came from ``provider``, e.g. after
    switching from the offline mock to a real model. Their open review tasks that carry such a prediction are
    closed first, so nobody approves the old answer. Human decisions are kept. Returns (domains, closed_tasks)."""
    from datetime import UTC, datetime

    from sqlalchemy import func

    from backend.app.services.domains import queue_scans
    from database.models import AIPrediction, ClassificationStatus, Domain, ReviewStatus, ReviewTask, ScanReason

    latest = (select(AIPrediction.domain_id, AIPrediction.provider,
                     func.row_number().over(partition_by=AIPrediction.domain_id,
                                            order_by=(AIPrediction.created_at.desc(), AIPrediction.id.desc()))
                     .label("rn")).subquery())
    ids = list(session.scalars(select(Domain.id).join(latest, latest.c.domain_id == Domain.id)
                               .where(Domain.is_active, latest.c.rn == 1, latest.c.provider == provider)
                               .order_by(Domain.id)))
    tasks = list(session.scalars(select(ReviewTask).join(AIPrediction, AIPrediction.id == ReviewTask.ai_prediction_id)
                                 .where(ReviewTask.domain_id.in_(ids), ReviewTask.status == ReviewStatus.OPEN,
                                        AIPrediction.provider == provider))) if ids else []
    if dry_run or not ids:
        return len(ids), len(tasks)
    now = datetime.now(UTC)
    for task in tasks:
        task.status, task.decided_at = ReviewStatus.SKIPPED, now
        task.decision_note = f"prediction from provider {provider!r}; domain queued for re-classification"
    for domain in session.scalars(select(Domain).where(Domain.id.in_(ids),
                                                       Domain.classification_status == ClassificationStatus.NEEDS_REVIEW)):
        domain.classification_status = ClassificationStatus.REANALYZE
    queued = queue_scans(session, ids, reason=ScanReason.RESCAN, priority=3, requested_by_id=None)
    audit.record(session, action="domains.reclassify_provider", target_type="ai_provider", target_id=provider,
                 after={"domains": len(ids), "closed_review_tasks": len(tasks), "queued_scans": queued})
    return len(ids), len(tasks)


# Words that hint at pirated films, series, sports streams or software (folded: ı→i, ş→s, ç→c, ğ→g, ö→o, ü→u),
# matched in the domain name, page title and description: `reclassify-category --matching piracy` (taxonomy 3.0.0).
HINTS = {"piracy": ("izle", "dizi", "hdfilm", "film izle", "filmizle", "full hd", "1080p", "torrent", "crack", "keygen",
                    "warez", "apk mod", "mod apk", "iptv", "mac izle", "macizle", "canli mac", "taraftarium", "justin",
                    "selcuksport", "altyazili", "turkce dublaj", "bolum", "sezon", "anime", "manga oku", "watch free",
                    "free movies", "full movie", "123movies", "putlocker", "fmovies", "yabanci dizi")}
_FOLD = str.maketrans("ıİşŞçÇğĞöÖüÜ", "iissccggoouu")


def reclassify_category(session: Session, category: str, *, dry_run: bool = False, matching: str | None = None,
                        limit: int | None = None) -> list[str]:
    """Scan again, and ask the model again, every active domain whose main category is ``category`` (several:
    comma-separated): after a taxonomy change, e.g. 2.0.0 split gambling into licensed (gambling) and
    illegal-gambling. ``matching``: only domains whose name, page title or description contains one of these
    comma-separated words (or a named set from HINTS, e.g. "piracy"), so a narrow split does not re-ask the model
    about every streaming site. ``limit``: at most this many. AI answers are replaced as usual; a domain a person
    verified goes back to a person when the new answer differs (conflicts_with_human_decision). Returns the names."""
    from backend.app.services.domains import queue_scans
    from database.models import Domain, ScanReason, ScanResult

    categories = [c.strip() for c in category.split(",") if c.strip()]
    rows = session.execute(select(Domain.id, Domain.normalized_domain).where(
        Domain.is_active, Domain.primary_category_id.in_(categories)).order_by(Domain.id)).all()
    if matching:
        words = HINTS.get(matching) or tuple(w.strip().lower() for w in matching.split(",") if w.strip())
        newest = (select(func.max(ScanResult.id)).where(ScanResult.domain_id.in_([i for i, _ in rows]),
                                                        ScanResult.url_id.is_(None), ScanResult.page_title.is_not(None))
                  .group_by(ScanResult.domain_id))
        pages = {d: f"{t or ''} {m or ''}" for d, t, m in session.execute(
            select(ScanResult.domain_id, ScanResult.page_title, ScanResult.meta_description)
            .where(ScanResult.id.in_(newest))).all()} if rows else {}
        rows = [(i, name) for i, name in rows
                if any(w in f"{name} {pages.get(i, '')}".translate(_FOLD).lower() for w in words)]
    if limit is not None:
        rows = rows[:limit]
    if dry_run or not rows:
        return [name for _, name in rows]
    queued = queue_scans(session, [i for i, _ in rows], reason=ScanReason.RESCAN, priority=3, requested_by_id=None)
    audit.record(session, action="domains.reclassify_category", target_type="category", target_id=category,
                 after={"domains": len(rows), "queued_scans": queued, "matching": matching})
    return [name for _, name in rows]


def robots_blocked_domains(session: Session) -> list[tuple[int, str]]:
    """Domains without a category whose latest scan was refused by their robots.txt, not asked about yet."""
    from sqlalchemy import exists

    from classification.engine import ROBOTS_BLOCKED
    from database.models import Domain, JobStatus, ReviewTask, ScanJob

    latest = (select(ScanJob.domain_id, ScanJob.status, ScanJob.error_code,
                     func.row_number().over(partition_by=ScanJob.domain_id,
                                            order_by=(ScanJob.queued_at.desc(), ScanJob.id.desc())).label("rn"))
              .subquery())
    asked = exists(select(ReviewTask.id).where(ReviewTask.domain_id == Domain.id, ReviewTask.reason == ROBOTS_BLOCKED))
    return [(i, n) for i, n in session.execute(
        select(Domain.id, Domain.normalized_domain).join(latest, latest.c.domain_id == Domain.id)
        .where(latest.c.rn == 1, latest.c.status == JobStatus.BLOCKED, latest.c.error_code == "robots_disallowed",
               Domain.is_active, Domain.primary_category_id.is_(None), ~asked)
        .order_by(Domain.id))]


def suggest_robots_blocked(session: Session, *, dry_run: bool = False) -> list[str]:
    """Ask the model, from the name only, about every site closed to bots (category.classify.name_only). Each answer
    goes to the review queue; nothing is published without a person. Returns the domain names."""
    rows = robots_blocked_domains(session)
    if dry_run or not rows:
        return [n for _, n in rows]
    from backend.app.worker import celery_app

    for domain_id, _ in rows:
        celery_app.send_task("category.classify.name_only", args=[domain_id], queue="classify")
    audit.record(session, action="domains.suggest_robots_blocked", target_type="domain", target_id=None,
                 after={"domains": len(rows)})
    return [n for _, n in rows]


def apply_registry_rules(session: Session, *, dry_run: bool = False) -> list[str]:
    """Apply registry allocation rules (classification/registry_rules.py) to live domains whose latest scan failed
    or was refused and that nothing else classified, e.g. public sites that drop bot traffic. New scans do this
    automatically; this catches up domains scanned before the rules existed. Returns the domain names."""
    from classification.registry_rules import apply_rule, rule_for
    from database.models import Domain, JobStatus, ScanJob, ScanResult

    done: list[str] = []
    for domain in session.scalars(select(Domain).where(Domain.is_active, Domain.normalized_domain.like("%.tr"))
                                  .order_by(Domain.id)):
        if rule_for(domain.normalized_domain) is None:
            continue
        job = session.scalar(select(ScanJob).where(ScanJob.domain_id == domain.id)
                             .order_by(ScanJob.queued_at.desc()).limit(1))
        if job is None or job.status not in (JobStatus.FAILED, JobStatus.BLOCKED) \
                or job.error_code == "resolves_to_blocked_ip":
            continue
        scan = session.scalar(select(ScanResult).where(ScanResult.domain_id == domain.id, ScanResult.url_id.is_(None))
                              .order_by(ScanResult.created_at.desc()).limit(1))
        if scan is None or not scan.resolved_ips:  # never resolved: maybe not registered at all
            continue
        if dry_run:
            from classification.engine import current_assignments
            from database.models import AssignmentOrigin

            if all(r.origin == AssignmentOrigin.RULE for r in current_assignments(session, domain.id)):
                done.append(domain.normalized_domain)
        elif apply_rule(session, domain):
            done.append(domain.normalized_domain)
    if done and not dry_run:
        audit.record(session, action="domains.apply_registry_rules", target_type="registry_rules",
                     target_id="tr", after={"domains": done[:200], "count": len(done)})
    return done


def second_opinion_tasks(session: Session) -> list[int]:
    """Open reviews a second model can settle (oldest first): the first model was 0.70-0.89 sure of a category,
    or 0.70-0.89 sure that a look-alike's page is parked."""
    from database.models import ReviewStatus, ReviewTask

    ids = set(session.scalars(select(ReviewTask.id).where(ReviewTask.status == ReviewStatus.OPEN,
                                                          ReviewTask.reason == "needs_extra_validation")))
    ids |= {task.id for task, _, verdict in _lookalike_verdicts(session) if verdict == "second_opinion"}
    return sorted(ids)


def _lookalike_verdicts(session: Session):
    """(task, prediction, verdict) for every open look-alike review (classification.engine.parked_check)."""
    from backend.app.classify_tasks import policy_from
    from classification.engine import is_lookalike_reason, lookalike_verdict
    from database.models import AIPrediction, ReviewStatus, ReviewTask

    policy = policy_from(get_settings())
    rows = session.execute(select(ReviewTask, AIPrediction).join(AIPrediction, AIPrediction.id == ReviewTask.ai_prediction_id)
                           .where(ReviewTask.status == ReviewStatus.OPEN).order_by(ReviewTask.id)).all()
    for task, pred in rows:
        if is_lookalike_reason(task.reason):
            yield task, pred, lookalike_verdict(session, task, pred, policy)


DISTILL_WORDS = {
    "repeat": "a person flagged it before, same page kind: the flag stays",
    "restricted": "gambling, adult or piracy: the category is published",
    "mirror": "parked mirror of a betting family: labelled by the mirror rule",
    "clean_name": "only the name looks alike, all checks clean: watched, not asked",
    "emptied": "flagged and now parked or empty: the flag stays",
    "unranked": "unsure answer about a little-known site: waits, not published",
    "reopened": "waited, and visitors asked about it: open again",
    "wait": "waits for VirusTotal's second answer, not shown",
    "bulk": "for a person, on the bulk screen",
    "sample": "published answers drawn at random, for a person to check",
    "card": "for a person, one by one",
}


def distill_text(result: dict[str, list[str]], *, dry_run: bool, listed: str | None = None) -> str:
    if listed:
        return "\n".join(result.get(listed, [])) or f"nothing under {listed!r}; rules: {', '.join(DISTILL_WORDS)}"
    lines = ["dry run, nothing changed:" if dry_run else "done:"]
    for rule, names in result.items():
        shown = f"   e.g. {', '.join(names[:3])}" if names else ""
        lines.append(f"  {rule:11} {len(names):5}  {DISTILL_WORDS.get(rule, '')}{shown}")
    return "\n".join(lines)


def triage_lookalikes(session: Session, *, dry_run: bool = False) -> tuple[list[str], dict[str, int]]:
    """Close open look-alike reviews whose page the model calls parked with auto-approve confidence and no risk
    beyond the name (the rule new classifications follow, classification.engine.parked_check). The domains stay
    watched: re-checked every ``lookalike_recheck_days``; a changed page comes back to a person. Certificate-log
    look-alikes under a registrable name a person already found harmless (classification.engine
    harmless_registrable) are closed too. Returns the closed domains and how many of the rest were left, by reason."""
    from classification.engine import close_lookalike_reviews, harmless_registrable, watch_parked_lookalike
    from database.models import Domain

    settings = get_settings()
    names, left, harmless = [], {}, {}
    for task, pred, verdict in list(_lookalike_verdicts(session)):
        domain = session.get(Domain, task.domain_id)
        if verdict != "parked" and (task.reason == "brand_lookalike" or task.reason.startswith("lookalike_of:")):
            reg = domain.registrable_domain
            if reg not in harmless:
                harmless[reg] = harmless_registrable(session, reg)
            if harmless[reg]:  # a person found this registrable harmless several times already
                names.append(domain.normalized_domain)
                if not dry_run:
                    close_lookalike_reviews(session, domain, f"harmless registrable {reg}: decided before")
                continue
        if verdict != "parked":
            left[verdict] = left.get(verdict, 0) + 1
            continue
        names.append(domain.normalized_domain)
        if not dry_run:
            watch_parked_lookalike(session, domain, f"parked look-alike (prediction {pred.id}); watched",
                                   settings.lookalike_recheck_days)
    if names and not dry_run:
        audit.record(session, action="reviews.triage_lookalikes", target_type="review",
                     after={"closed": len(names), "left": left, "recheck_days": settings.lookalike_recheck_days})
    return names, left


def _watch(domain, days: int) -> None:
    from database.models import ClassificationStatus

    if domain.classification_status not in (ClassificationStatus.CLASSIFIED, ClassificationStatus.VERIFIED):
        domain.classification_status = ClassificationStatus.REANALYZE
    domain.next_scan = datetime.now(UTC) + timedelta(days=days)


def retry_infra_failures(session: Session, *, hours: int = 48, dry_run: bool = False) -> list[str]:
    """Re-queue domains whose latest scan failed on our side (crawler.result.INFRA_ERRORS: sandbox, crawler,
    storage, egress proxy) within the last ``hours``, e.g. after a reboot. Returns the domains."""
    from sqlalchemy import func

    from backend.app.services.domains import queue_scans
    from crawler.result import INFRA_ERRORS
    from database.models import Domain, JobStatus, ScanJob, ScanReason

    since = datetime.now(UTC) - timedelta(hours=hours)
    latest = (select(ScanJob.domain_id, ScanJob.status, ScanJob.error_code,
                     func.row_number().over(partition_by=ScanJob.domain_id,
                                            order_by=(ScanJob.queued_at.desc(), ScanJob.id.desc())).label("rn"))
              .where(ScanJob.queued_at >= since).subquery())
    rows = session.execute(select(Domain.id, Domain.normalized_domain).join(latest, latest.c.domain_id == Domain.id)
                           .where(Domain.is_active, latest.c.rn == 1, latest.c.status == JobStatus.FAILED,
                                  latest.c.error_code.in_(sorted(INFRA_ERRORS)))
                           .order_by(Domain.id)).all()
    if rows and not dry_run:
        queued = queue_scans(session, [r[0] for r in rows], reason=ScanReason.RESCAN, priority=5, requested_by_id=None)
        audit.record(session, action="scans.retry_infra_failures", target_type="scan_job",
                     after={"domains": len(rows), "queued": queued, "hours": hours})
    return [r[1] for r in rows]


def _password(args) -> str | None:
    if not getattr(args, "password", False):
        return None
    first = getpass.getpass("Password (min 12 chars): ")
    if first != getpass.getpass("Repeat: "):
        raise CliError("passwords do not match")
    return first


def _print_key(key: ApiKey, secret: str) -> None:
    print(f"API key (shown only once, store it now):\n\n  {secret}\n")
    print(f"prefix={key.prefix} scopes={','.join(key.scopes)} expires={key.expires_at or 'never'}")


def calibration_text(session: Session) -> str:
    from classification import calibration

    def pct(v):
        return "-" if v is None else f"{100 * v:.1f} %"

    data = calibration.report(session)
    lines = [f"Reviewed AI answers: {data['samples']} (a band is reliable from {data['min_samples_per_band']})", ""]
    for name, m in data["models"].items():
        r = m["random"]
        lines += [f"== {name}", f"all reviewed answers: ECE {m['ece']}, Brier {m['brier']} "
                  "(mostly unsure answers sent to a person: not the accuracy of what is published)"]
        lines += [f"  {b['band']}: {b['count']:>5} answers, right {pct(b['accuracy'])}, stated {pct(b['mean_confidence'])}"
                  + ("" if b["reliable"] else "  (few)") for b in m["bands"]]
        lines += [f"random verification samples: {r['n']} answers, right {pct(r['accuracy'])} "
                  f"(95 %: {pct(r['low'])} - {pct(r['high'])}), stated {pct(r['mean_confidence'])}, "
                  f"ECE {r['ece']}, Brier {r['brier']}"]
        lines += [f"  {c['category']:<24} {c['n']:>4}  right {pct(c['accuracy'])}  (95 %: {pct(c['low'])} - {pct(c['high'])})"
                  for c in r["categories"]]
        lines.append("")
    return "\n".join(lines)


def mfa_enroll(session: Session, email: str, app_secret: str, ask=input, say=print) -> bool:
    """Show a new secret and backup codes, and save them only once the app's first code is right.

    The secret and the codes are shown once, on purpose, to the person enrolling. They must reach a terminal only,
    never a file or a log: mfa_command refuses to run when the output is redirected."""
    from backend.app import audit, mfa

    user = session.scalar(select(User).where(User.email == email.strip().lower()).with_for_update())
    if user is None or not user.is_active:
        raise CliError(f"no active user {email}")
    secret = mfa.new_secret()
    codes, hashes = mfa.new_backup_codes()
    grouped = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    say(f"Add this account to your authenticator app (Aegis, Google Authenticator, 1Password ...).\n"
        f"  key (type it in):  {grouped}\n  or as a link/QR:   {mfa.otpauth_uri(secret, user.email)}\n"
        f"Backup codes, each works once if the phone is lost. Keep them offline, not in a chat or a repo:")
    for code in codes:
        say(f"  {code}")
    step = mfa.matching_step(secret, ask("6-digit code from the app: "), last_step=None)
    if step is None:
        say("That code is not right; nothing was changed. Run the command again.")
        return False
    user.totp_secret = mfa.seal(secret, app_secret)
    user.totp_enabled_at = datetime.now(UTC)
    user.totp_last_step = step
    user.totp_backup_codes = hashes
    audit.record(session, action="user.mfa_enabled", target_type="user", target_id=user.id,
                 after={"backup_codes": len(hashes)})
    say(f"Second factor is on for {user.email}. Sign-in now asks for a code.")
    return True


def mfa_disable(session: Session, email: str) -> None:
    from backend.app import audit

    user = session.scalar(select(User).where(User.email == email.strip().lower()).with_for_update())
    if user is None:
        raise CliError(f"no user {email}")
    user.totp_secret, user.totp_enabled_at, user.totp_last_step, user.totp_backup_codes = None, None, None, []
    audit.record(session, action="user.mfa_disabled", target_type="user", target_id=user.id)


def mfa_command(args) -> int:
    settings = get_settings()
    app_secret = settings.fingerprint_secret.get_secret_value() if settings.fingerprint_secret else ""
    try:
        with session_factory()() as session, session.begin():
            if args.command == "mfa-enroll":
                if not (sys.stdin.isatty() and sys.stdout.isatty()):
                    print("error: mfa-enroll shows a secret; run it in a terminal (docker compose exec -it), "
                          "not with its output redirected or piped", file=sys.stderr)
                    return 1
                return 0 if mfa_enroll(session, args.email, app_secret) else 1
            if not args.yes:
                print(f"dry run: would turn the second factor off for {args.email} (add --yes)")
                return 0
            mfa_disable(session, args.email)
            print(f"second factor is off for {args.email}; enrol again with mfa-enroll")
            return 0
    except (CliError, EOFError) as exc:
        print(f"error: {exc or 'no input'}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.cli", description="Cat-egory administration")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("create-admin", help="create an admin user and an API key with all admin scopes")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--password", action="store_true", help="also set a password (prompted)")

    p = sub.add_parser("create-user", help="create a user")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--role", choices=[r.value for r in Role], default=Role.CONTRIBUTOR.value)
    p.add_argument("--password", action="store_true", help="set a password (prompted)")

    p = sub.add_parser("create-key", help="create an API key for an existing user")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True, help="label, e.g. 'laptop' or 'import-script'")
    p.add_argument("--scopes", help="comma separated; default: everything the user's role allows")
    p.add_argument("--rate-limit", type=int, help="requests per minute (default: server setting)")
    p.add_argument("--expires-days", type=int)

    sub.add_parser("calibration", help="how well stated confidence matches people's decisions (ECE, Brier, bands)")

    p = sub.add_parser("mfa-enroll", help="turn on the second factor (TOTP) for a staff account; interactive")
    p.add_argument("--email", required=True)
    p = sub.add_parser("mfa-disable", help="turn the second factor off for an account (lost phone and backup codes)")
    p.add_argument("--email", required=True)
    p.add_argument("--yes", action="store_true")

    p = sub.add_parser("list-keys", help="list API keys (never shows secrets)")
    p.add_argument("--email")
    p.add_argument("--active", action="store_true", help="only keys that still work (not revoked, not expired)")

    p = sub.add_parser("revoke-key", help="revoke an API key")
    p.add_argument("--prefix", required=True)

    p = sub.add_parser("revoke-sessions", help="revoke all admin UI sign-in keys (signs out every browser)")
    p.add_argument("--email", help="only this user's sign-ins")

    p = sub.add_parser("deactivate-source-domains",
                       help="hide domains known ONLY from one source (e.g. a test import) and cancel their scans")
    p.add_argument("--source", required=True, help="data source slug, e.g. file-import")
    p.add_argument("--yes", action="store_true", help="really do it (default is a dry run)")

    p = sub.add_parser("reclassify-provider",
                       help="re-scan domains whose latest AI answer came from one provider (e.g. mock)")
    p.add_argument("--provider", required=True, help="provider name, e.g. mock")
    p.add_argument("--yes", action="store_true", help="really do it (default is a dry run)")

    p = sub.add_parser("reclassify-category",
                       help="re-scan and re-classify the domains whose main category is this one (taxonomy change)")
    p.add_argument("--category", required=True, help="category id(s), comma-separated, e.g. gambling")
    p.add_argument("--matching", help="only names / titles containing one of these words (comma-separated), or a "
                                      "named set: " + ", ".join(HINTS))
    p.add_argument("--limit", type=int, help="at most this many domains")
    p.add_argument("--yes", action="store_true", help="really do it (default is a dry run)")

    p = sub.add_parser("suggest-robots-blocked",
                       help="ask the model, from the name only, about sites whose robots.txt shuts out bots (to review)")
    p.add_argument("--yes", action="store_true", help="really do it (default is a dry run)")

    p = sub.add_parser("apply-registry-rules",
                       help="classify unreadable .gov.tr/.edu.tr/... domains from their registry allocation rule")
    p.add_argument("--yes", action="store_true", help="really do it (default is a dry run)")

    p = sub.add_parser("second-opinion",
                       help="ask the second EVREN model about open mid-confidence reviews (run in the worker)")
    p.add_argument("--yes", action="store_true", help="really queue them (default is a dry run)")

    p = sub.add_parser("triage-lookalikes",
                       help="close open look-alike reviews of parked pages (kept under watch, re-checked weekly)")
    p.add_argument("--yes", action="store_true", help="really do it (default is a dry run)")

    p = sub.add_parser("retry-infra-failures",
                       help="re-queue domains whose last scan failed on our side (sandbox, crawler, storage)")
    p.add_argument("--hours", type=int, default=48, help="look back this many hours (default 48)")
    p.add_argument("--yes", action="store_true", help="really queue them (default is a dry run)")

    p = sub.add_parser("requeue-quota",
                       help="classify again the scans EVREN's daily token limit held back (also done daily at "
                            "00:15 UTC); run in the worker")
    p.add_argument("--days", type=int, default=7, help="look back this many days (default 7)")
    p.add_argument("--yes", action="store_true", help="really queue them (default is a dry run)")

    p = sub.add_parser("settle-mirrors",
                       help="publish open reviews of illegal-betting mirrors the mirror rule now settles, and "
                            "relabel mirrors published as the decoy they redirect to "
                            "(classification.engine.mirror_rule)")
    p.add_argument("--yes", action="store_true", help="really publish them (default is a dry run)")

    p = sub.add_parser("distill-queue",
                       help="close the open reviews a measured rule answers and show what is left for a person "
                            "(classification/distill.py); the worker does it every 15 minutes with CATEGORY_QUEUE_DISTILL")
    p.add_argument("--yes", action="store_true", help="really close them (default is a dry run)")
    p.add_argument("--list", metavar="RULE", help="dry run: name every domain of one rule")

    p = sub.add_parser("sgb-check",
                       help="check threat domains against the national SGB/USOM list now (run in the worker)")
    p.add_argument("--limit", type=int, default=30, help="domains to ask about (default 30, max 200)")

    p = sub.add_parser("virustotal-check", help="look threat domains up on VirusTotal now (run in the worker)")
    p.add_argument("--limit", type=int, default=20, help="domains to ask about (default 20, max 40; 16 s apart)")

    sub.add_parser("octryx-sync", help="pull Octryx's findings now (run in the worker)")

    p = sub.add_parser("set-password", help="set or change a user's password (admin UI sign-in)")
    p.add_argument("--email", required=True)

    p = sub.add_parser("third-party-hosts",
                       help="outside names (ad networks, trackers, CDNs) scanned home pages load, by how many sites "
                            "(read-only; backend/app/third_party.py)")
    p.add_argument("--days", type=int, default=30, help="seen in the last N days (default 30)")
    p.add_argument("--min-sites", type=int, default=3, help="loaded by at least N sites (default 3)")
    p.add_argument("--limit", type=int, default=100, help="rows to print (default 100)")
    p.add_argument("--turkish", action="store_true", help="count only Turkish sites (.tr or CrUX Türkiye)")
    p.add_argument("--tsv", action="store_true", help="tab-separated output, for a spreadsheet")

    p = sub.add_parser("daily-report", help="print the daily Telegram summary (yesterday, Türkiye time)")
    p.add_argument("--send", action="store_true", help="also send it to Telegram now (run in the worker)")

    args = parser.parse_args(argv)
    if args.command == "third-party-hosts":  # read-only
        from backend.app.third_party import summary

        with session_factory()() as session:
            totals, rows = summary(session, now=datetime.now(UTC), days=max(1, args.days),
                                   min_sites=max(1, args.min_sites), limit=max(1, min(args.limit, 5000)),
                                   turkish_only=args.turkish)
        if args.tsv:
            print("name\tsites\tturkish_sites\thosts\tkinds\texamples")
            for r in rows:
                print(f"{r.registrable}\t{r.sites}\t{r.turkish_sites}\t{r.hosts}\t{','.join(r.kinds)}\t"
                      f"{' '.join(r.examples)}")
            return 0
        print(f"last {args.days} days: {totals['sites']} sites measured ({totals['turkish_sites']} Turkish), "
              f"{totals['names']} outside names; showing those on >= {args.min_sites} sites")
        print(f"{'sites':>6} {'tr':>6} {'hosts':>5}  name  [request types]  e.g.")
        for r in rows:
            print(f"{r.sites:6} {r.turkish_sites:6} {r.hosts:5}  {r.registrable}  [{','.join(r.kinds)}]  "
                  f"{' '.join(r.examples)}")
        return 0
    if args.command == "daily-report":  # read-only; the optional send is a network call
        from backend.app.report_tasks import build, read_heartbeats, read_security, send_telegram

        with session_factory()() as session:
            text = build(session, datetime.now(UTC), read_heartbeats(), read_security())
        print(text)
        if args.send:
            settings = get_settings()
            if not (settings.alert_telegram_token and settings.alert_telegram_chat_id):
                print("CATEGORY_ALERT_TELEGRAM_TOKEN / _CHAT_ID are not set in this container (use the worker)")
                return 1
            send_telegram(text, settings.alert_telegram_token.get_secret_value(), settings.alert_telegram_chat_id)
            print("-> sent")
        return 0
    if args.command == "sgb-check":  # network lookups: outside the CLI transaction, committed as it goes
        from backend.app.threat_tasks import run_sgb_check

        def show(name: str, matches: list[dict]) -> None:
            cats = ", ".join(sorted({str(m.get("category")) for m in matches}))
            print(f"  {name}: {'on the list (' + cats + ')' if matches else 'not on the list'}", flush=True)

        print("asking the SGB list (one domain per second) ...", flush=True)
        counts = run_sgb_check(limit=max(1, min(args.limit, 200)), progress=show)
        if counts.get("busy"):
            print("another check is running (the hourly task); try again in a few minutes")
            return 0
        print(f"checked {counts['checked']} domains, {counts['listed']} on the SGB list"
              + (" (stopped after an API error; try again later)" if counts["errors"] else ""))
        return 0
    if args.command == "octryx-sync":  # network lookup: outside the CLI transaction
        from backend.app.threat_tasks import run_octryx_sync

        print(run_octryx_sync())
        return 0
    if args.command == "virustotal-check":  # network lookups: outside the CLI transaction, committed as it goes
        from backend.app.threat_tasks import run_virustotal_check

        def report(name: str, matches: list[dict]) -> None:
            if not matches:
                print(f"  {name}: no record on VirusTotal", flush=True)
                return
            m = matches[0]
            print(f"  {name}: {m['malicious'] + m['suspicious']}/{m['total']} vendors flag it", flush=True)

        print("asking VirusTotal (one domain every 16 seconds) ...", flush=True)
        counts = run_virustotal_check(limit=max(1, min(args.limit, 40)), progress=report)
        if counts.get("disabled"):
            print("CATEGORY_VIRUSTOTAL_API_KEY is not set in this container (use the worker)")
            return 1
        if counts.get("busy"):
            print("another check is running (the scheduled task); try again in a few minutes")
            return 0
        print(f"checked {counts['checked']} domains, {counts['listed']} flagged by at least one vendor"
              + (" (stopped after an API error or a used-up quota; try again later)" if counts["errors"] else ""))
        return 0
    if args.command in ("mfa-enroll", "mfa-disable"):
        return mfa_command(args)
    if args.command == "calibration":
        with session_factory()() as session:
            print(calibration_text(session))
        return 0
    try:
        with session_factory()() as session, session.begin():
            if args.command == "create-admin":
                user = create_user(session, email=args.email, name=args.name, role=Role.ADMIN, password=_password(args))
                key, secret = create_key(session, user, name="initial admin key")
                print(f"created admin user {user.email} (id {user.id})")
                _print_key(key, secret)
            elif args.command == "create-user":
                user = create_user(session, email=args.email, name=args.name, role=Role(args.role),
                                   password=_password(args))
                print(f"created {user.role} user {user.email} (id {user.id})")
            elif args.command == "create-key":
                scopes = [s.strip() for s in args.scopes.split(",") if s.strip()] if args.scopes else None
                key, secret = create_key(session, _user(session, args.email), name=args.name, scopes=scopes,
                                         rate_limit=args.rate_limit, expires_days=args.expires_days)
                _print_key(key, secret)
            elif args.command == "list-keys":
                stmt = select(ApiKey, User.email).join(User, User.id == ApiKey.user_id).order_by(ApiKey.id)
                if args.email:
                    stmt = stmt.where(User.email == args.email.strip().lower())
                now = datetime.now(UTC)
                for key, email in session.execute(stmt):
                    state = key_state(key, now)
                    if args.active and state != "active":
                        continue
                    expires = key.expires_at.strftime("%Y-%m-%d %H:%M") if key.expires_at else "never"
                    print(f"{key.prefix}  {state:7}  {email:30}  {key.name:20}  {','.join(key.scopes)}  "
                          f"expires={expires}  last_used={key.last_used_at or '-'}")
            elif args.command == "set-password":
                user = _user(session, args.email)
                user.password_hash = hash_password(_password(argparse.Namespace(password=True)) or "")
                audit.record(session, action="user.set_password", target_type="user", target_id=user.id)
                print(f"password set for {user.email}; sign in at the admin UI")
            elif args.command == "revoke-key":
                key = revoke_key(session, args.prefix)
                print(f"revoked {key.prefix}")
            elif args.command == "revoke-sessions":
                print(f"revoked {revoke_sessions(session, args.email)} sign-in keys; sign in again at the admin UI")
            elif args.command == "deactivate-source-domains":
                domains, cancelled = deactivate_source_domains(session, args.source, dry_run=not args.yes)
                if args.yes:
                    print(f"deactivated {domains} domains, cancelled {cancelled} queued scans")
                else:
                    print(f"dry run: {domains} domains would be deactivated (add --yes to do it)")
            elif args.command == "apply-registry-rules":
                names = apply_registry_rules(session, dry_run=not args.yes)
                verb = "classified" if args.yes else "dry run: would classify"
                print(f"{verb} {len(names)} domains" + (f": {', '.join(names[:20])}" if names else ""))
            elif args.command == "second-opinion":
                from ai_providers.registry import get_second_opinion

                ids = second_opinion_tasks(session)
                if get_second_opinion() is None:
                    raise CliError("no second model: set CATEGORY_EVREN_SECOND_MODEL (different from "
                                   "CATEGORY_EVREN_MODEL) and run this in the worker container")
                if not args.yes:
                    print(f"dry run: {len(ids)} open reviews would get a second opinion (add --yes to do it)")
                else:
                    from backend.app.worker import celery_app

                    for task_id in ids:
                        celery_app.send_task("category.classify.second_opinion", args=[task_id])
                    print(f"queued {len(ids)} reviews for a second opinion: when both models agree, a category is "
                          "published or a parked look-alike is watched; the rest stay for a person")
            elif args.command == "triage-lookalikes":
                names, left = triage_lookalikes(session, dry_run=not args.yes)
                verb = "closed" if args.yes else "dry run: would close"
                print(f"{verb} {len(names)} parked or already-judged look-alike reviews"
                      + (f": {', '.join(names[:10])} ..." if names else ""))
                hints = {"second_opinion": "parked, 0.70-0.89 sure: run second-opinion",
                         "low_confidence": "parked, under 0.70: a person decides",
                         "models_disagree": "the second model disagreed: a person decides",
                         "other_risk": "parked, but a claim beyond the name: a person decides",
                         "injection": "page aims text at classifiers: a person decides",
                         "not_parked": "a real page: a person decides"}
                for verdict, n in sorted(left.items(), key=lambda kv: -kv[1]):
                    print(f"  left open: {n:4}  {hints.get(verdict, verdict)}")
            elif args.command == "retry-infra-failures":
                names = retry_infra_failures(session, hours=args.hours, dry_run=not args.yes)
                verb = "queued" if args.yes else "dry run: would queue"
                print(f"{verb} {len(names)} domains for a new scan" + (f": {', '.join(names[:10])} ..." if names else ""))
            elif args.command == "requeue-quota":
                from backend.app.classify_tasks import queue_quota_deferred, quota_paused

                if quota_paused(get_settings()):
                    print("EVREN's daily limit is still used up; nothing queued (run it after the reset)")
                else:
                    n = queue_quota_deferred(session, get_settings(), days=args.days, dry_run=not args.yes)
                    print(f"{'queued' if args.yes else 'dry run: would queue'} {n} scans for classification")
            elif args.command == "settle-mirrors":
                from backend.app.classify_tasks import policy_from
                from classification.engine import settle_mirror_reviews
                from classification.taxonomy import default_taxonomy

                counts = settle_mirror_reviews(session, policy=policy_from(get_settings()), taxonomy=default_taxonomy(),
                                               dry_run=not args.yes)
                if counts and args.yes:
                    audit.record(session, action="reviews.settle_mirrors", target_type="review", after=counts)
                print(f"{'published' if args.yes else 'dry run: would publish'} {sum(counts.values())} mirrors: "
                      f"AI said illegal-gambling {counts.get('ai', 0)}, parked with a betting name {counts.get('parked', 0)}, "
                      f"behind a decoy {counts.get('decoy', 0)}, published as their decoy {counts.get('decoy_published', 0)}")
            elif args.command == "distill-queue":
                from backend.app.classify_tasks import run_distill

                print(distill_text(run_distill(get_settings(), dry_run=not args.yes), dry_run=not args.yes,
                                   listed=args.list))
            elif args.command == "suggest-robots-blocked":
                names = suggest_robots_blocked(session, dry_run=not args.yes)
                verb = "asked about" if args.yes else "dry run: would ask about"
                print(f"{verb} {len(names)} domains closed to bots" + (f": {', '.join(names[:10])} ..." if names else ""))
            elif args.command == "reclassify-category":
                names = reclassify_category(session, args.category, dry_run=not args.yes, matching=args.matching,
                                            limit=args.limit)
                verb = "queued" if args.yes else "dry run: would queue"
                print(f"{verb} {len(names)} domains for re-classification" + (f": {', '.join(names[:10])} ..." if names else ""))
            elif args.command == "reclassify-provider":
                domains, tasks = reclassify_provider(session, args.provider, dry_run=not args.yes)
                if args.yes:
                    print(f"queued {domains} domains for re-classification, closed {tasks} open review tasks")
                else:
                    print(f"dry run: {domains} domains, {tasks} open review tasks (add --yes to do it)")
    except (CliError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
