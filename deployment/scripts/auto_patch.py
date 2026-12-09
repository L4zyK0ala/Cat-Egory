#!/usr/bin/env python3
"""Nightly patch of the stack's own images when a fix for an OS package is out (run as root from the repository).

    sudo python3 deployment/scripts/auto_patch.py             # patch if needed, one Telegram message if it did
    sudo python3 deployment/scripts/auto_patch.py --dry-run   # say what would be rebuilt; change nothing

Installed as a nightly timer (03:30, after the 02:30 backup) by ``make patch-timer``. How it works:

* Only images this repository builds (``cat-egory/*``) and only HIGH/CRITICAL findings that Trivy files under OS
  packages with a fixed version. Those are fixed by what ``make rebuild`` does: fresh base images and
  ``apt-get upgrade`` / ``apk upgrade`` without the build cache. Python and npm pins need a code change (Dependabot)
  and third-party images a new tag: both are only counted in the message, never touched.
* It rebuilds only from a clean checkout at the commit ``make up`` last deployed (``.deployed-commit``), so a
  half-finished change in the working tree never ships at night.
* It waits while the backup runs and never starts a rebuild after 04:20.
* Each image is tagged ``:rollback`` first. The new image is scanned before anything restarts: if it fixes nothing,
  the old image is put back and nothing restarts. Otherwise the services on it restart (``--no-deps``) and must pass
  the health checks: every container running, Docker health "healthy" where defined, ``/readyz`` of both APIs
  (database and Redis) and the crawler self-test. If one fails, the old images return and the message says which.
* Findings a rebuild could not fix (no package in the distribution yet) are not tried again for seven days.
* A run that ends without an error records the ``security.auto_patch`` heartbeat; AutoPatchStale fires after three
  days without one. The CVE watch (cve_watch.py, 08:30) keeps reporting new findings as before.
* Every run (not ``--dry-run``) leaves the night in numbers for the daily summary (``cve_watch.record``): what it
  did, how many findings closed and how many OS findings with a fix are still open in our images.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STATE = Path("/var/lib/cat-egory/auto-patch")
DEPLOYED = Path(".deployed-commit")      # written by `make up` / `make rebuild`
HEARTBEAT = "security.auto_patch"
BACKUP_UNIT = "cat-egory-backup.service"
OWN_PREFIX = "cat-egory/"
LAST_START = dt.time(4, 20)              # no rebuild starts later than this
RETRY_DAYS = 7                           # a finding a rebuild could not fix waits this long
HEALTH_TIMEOUT = 300                     # seconds for the restarted containers to settle
MAX_LINES = 8
READYZ = ("import urllib.request,sys; "
          "sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=10).status == 200 else 1)")
PROBES = {   # service -> command run inside it after a restart; exit 0 = healthy
    "api": ["python", "-c", READYZ],
    "admin-api": ["python", "-c", READYZ],
    "crawler": ["python", "-m", "crawler.selftest"],
}


def _load_cve_watch():
    spec = importlib.util.spec_from_file_location("cve_watch", HERE / "cve_watch.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["cve_watch"] = module   # dataclasses look the module up while the class is made
    spec.loader.exec_module(module)
    return module


cve = _load_cve_watch()
run = cve.run


# ----------------------------------------------------------------------------------------------------- the stack

@dataclass
class Service:
    name: str
    image: str
    builds: bool        # has a build section: `compose build <name>` makes the image
    one_shot: bool      # restart: "no" (migrate): not restarted here, the next run uses the new image


def _tolerant_yaml(text: str) -> dict:
    """Compose files use !reset / !override; the values under them do not matter here."""
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    return yaml.load(text, Loader=Loader) or {}  # noqa: S506 (SafeLoader subclass)


def services(files: list[str], root: Path = Path(".")) -> dict[str, Service]:
    """Service -> image as the given compose files define it (later files override earlier ones per key)."""
    merged: dict[str, dict] = {}
    for f in files:
        for name, spec in (_tolerant_yaml((root / f).read_text()).get("services") or {}).items():
            merged.setdefault(name, {}).update({k: v for k, v in (spec or {}).items() if v is not None})
    out = {}
    for name, spec in merged.items():
        if spec.get("image"):
            out[name] = Service(name, spec["image"], bool(spec.get("build")), str(spec.get("restart", "")) == "no")
    return out


def own_images(stack: dict[str, Service]) -> dict[str, list[Service]]:
    """Images this repository builds -> every service that runs them."""
    built = {s.image for s in stack.values() if s.builds and s.image.startswith(OWN_PREFIX)}
    return {image: sorted((s for s in stack.values() if s.image == image), key=lambda s: s.name) for image in sorted(built)}


def rollback_tag(image: str) -> str:
    """cat-egory/backend:dev -> cat-egory/backend:rollback"""
    return image.split("@")[0].rsplit(":", 1)[0] + ":rollback"


# ------------------------------------------------------------------------------------------------------ decisions

def fixable(found: list, images: set[str], unfixed: dict[str, str], today: dt.date) -> list:
    """OS-package findings with a fix, in our own images, not tried in vain during the last RETRY_DAYS."""
    def recent(key: str) -> bool:
        tried = unfixed.get(key)
        return tried is not None and (today - dt.date.fromisoformat(tried)).days < RETRY_DAYS
    return [f for f in found if f.image in images and f.kind == "os-pkgs" and f.fixed and not recent(f.key)]


def checkout_problem(head: str, status: str, deployed: str | None) -> str | None:
    """Why the working tree must not be built tonight, or None."""
    if status.strip():
        return "çalışma dizininde commit edilmemiş değişiklik var"
    if deployed is None:
        return "son make up'ın commit'i bilinmiyor (.deployed-commit yok, bir kez make up yapın)"
    if head.strip() != deployed.strip():
        return "son make up'tan sonra yeni commit var"
    return None


def too_late(now: dt.datetime) -> bool:
    return now.time() > LAST_START


@dataclass
class Outcome:
    rebuilt: list[str] = field(default_factory=list)       # short image names that now run a new image
    unchanged: list[str] = field(default_factory=list)     # rebuilt, but fixed nothing: old image kept
    fixed: list = field(default_factory=list)              # findings gone from the new images
    remaining: list = field(default_factory=list)          # fixable findings still there
    rolled_back: str | None = None                         # the failed health check
    skipped: str | None = None                             # why nothing was built
    error: str | None = None
    lang_pkgs: int = 0                                     # library findings (need Dependabot), counted only


def message(o: Outcome) -> str:
    short = cve.short
    if o.error:
        return f"⚠️ Cat-egory · gece yaması tamamlanamadı: {o.error}\nAyrıntı: journalctl -u cat-egory-auto-patch"
    if o.skipped:
        lines = [f"ℹ️ Cat-egory · gece yaması atlandı: {o.skipped}.",
                 f"Düzeltmesi yayımlanmış {len(cve.grouped(o.remaining))} açık bekliyor. Elle: make rebuild"]
        return "\n".join(lines)
    if o.rolled_back:
        return (f"⚠️ Cat-egory · gece yaması geri alındı\n"
                f"Yenilenen imaj: {', '.join(o.rebuilt)}. Sağlık kontrolü geçmedi: {o.rolled_back}\n"
                f"Eski imajlarla devam ediliyor. Ayrıntı: journalctl -u cat-egory-auto-patch")
    groups = cve.grouped(o.fixed)
    lines = [f"🛠️ Cat-egory · gece yaması: {', '.join(o.rebuilt)} yenilendi, {len(groups)} açık kapandı"]
    lines += [cve.line(f, imgs) for f, imgs in groups[:MAX_LINES]]
    if len(groups) > MAX_LINES:
        lines.append(f"… ve {len(groups) - MAX_LINES} tane daha.")
    left = cve.grouped(o.remaining)
    if left:
        lines.append(f"Kalan: {len(left)} (dağıtımda paket henüz yok, {RETRY_DAYS} gün sonra yeniden denenir)")
    if o.unchanged:
        lines.append(f"Değişmeyen: {', '.join(short(i) for i in o.unchanged)}")
    if o.lang_pkgs:
        lines.append(f"Kütüphanelerde {o.lang_pkgs} açık var. Onlar kod değişikliği ister (Dependabot).")
    lines.append("Sağlık kontrolleri geçti.")
    return "\n".join(lines)


def summary(o: Outcome | None, waiting: set[str]) -> dict:
    """The night for the daily summary. ``o`` is None when there was nothing to try. ``waiting``: keys of the OS
    findings with a fix in our images, including those tried in vain lately (they are still open)."""
    if o is None:
        return {"result": "nothing", "fixed": 0, "left": len(waiting), "reason": None}
    fixed = {f.key for f in o.fixed}
    result = ("error" if o.error else "rolled_back" if o.rolled_back else "skipped" if o.skipped
              else "patched" if o.rebuilt else "unchanged")
    return {"result": result, "fixed": len(fixed), "left": len(waiting - fixed),
            "reason": o.error or o.rolled_back or o.skipped}


def plan(own: dict[str, list[Service]], targets: list) -> list[str]:
    """What tonight's run would do, per image (for --dry-run)."""
    images = sorted({f.image for f in targets})
    if not images:
        return ["would rebuild: nothing"]
    lines = []
    for image in images:
        restart = [s.name for s in own[image] if not s.one_shot]
        later = [s.name for s in own[image] if s.one_shot]
        lines.append(f"would rebuild {image}, then restart if the new image fixes something: {', '.join(restart)}"
                     + (f" (next make up: {', '.join(later)})" if later else ""))
    return lines


# ---------------------------------------------------------------------------------------------------------- steps

def git(*args: str) -> str:
    return run(["git", "-c", f"safe.directory={ROOT}", *args]).stdout


def backup_running() -> bool:
    state = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", BACKUP_UNIT],  # noqa: S603, S607
                           capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
    return state in ("active", "activating", "reloading", "deactivating")


def image_id(image: str) -> str | None:
    try:
        return cve.image_id(image)
    except subprocess.CalledProcessError:
        return None


def container_states(dc: list[str], names: list[str]) -> list[dict]:
    out = run([*dc, "ps", "-a", "--format", "json", *names]).stdout.strip()
    if not out:
        return []
    if out.startswith("["):
        return json.loads(out)
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def health_problem(rows: list[dict], names: list[str]) -> tuple[str | None, bool]:
    """(what is wrong, whether waiting longer can help)."""
    seen = {r.get("Service") for r in rows}
    missing = [n for n in names if n not in seen]
    if missing:
        return f"konteyner yok: {', '.join(missing)}", True
    for r in rows:
        state, health = r.get("State", ""), r.get("Health", "")
        if state != "running":
            return f"{r.get('Service')} çalışmıyor ({state})", state in ("created", "restarting")
        if health == "starting":
            return f"{r.get('Service')} henüz hazır değil", True
        if health not in ("", "healthy"):
            return f"{r.get('Service')} sağlıksız ({health})", True
    return None, False


def wait_healthy(dc: list[str], names: list[str], timeout: int = HEALTH_TIMEOUT) -> str | None:
    deadline = time.monotonic() + timeout
    while True:
        problem, may_settle = health_problem(container_states(dc, names), names)
        if problem is None:
            break
        if not may_settle or time.monotonic() > deadline:
            return problem
        time.sleep(10)
    for name in names:
        probe = PROBES.get(name)
        if probe is None:
            continue
        try:
            run([*dc, "exec", "-T", name, *probe], timeout=180)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return f"{name}: {' '.join(probe[:3]) if name == 'crawler' else '/readyz'} başarısız"
    return None


def restart(dc: list[str], names: list[str]) -> None:
    run([*dc, "up", "-d", "--no-deps", *names], timeout=900)


# ----------------------------------------------------------------------------------------------------------- main

def patch(dc: list[str], stack: dict[str, Service], targets: list, now: dt.datetime) -> Outcome:
    own = own_images(stack)
    images = sorted({f.image for f in targets})
    outcome = Outcome(remaining=list(targets))
    builders = sorted({next(s.name for s in own[i] if s.builds) for i in images})
    old = {i: image_id(i) for i in images}
    for i in images:
        run(["docker", "tag", i, rollback_tag(i)])
    try:
        run([*dc, "build", "--pull", "--no-cache", *builders], timeout=3600)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        for i in images:   # a failed build may still have moved a tag
            run(["docker", "tag", rollback_tag(i), i])
        tail = exc.stderr.strip().splitlines()[-1:] if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else []
        outcome.error = f"derleme başarısız ({' '.join(tail) or type(exc).__name__})"
        return outcome

    before = {f.key for f in targets}
    changed: list[str] = []
    fixed, remaining = [], []
    for i in images:
        after = {f.key for f in cve.scan(i)} if image_id(i) != old[i] else before
        mine = [f for f in targets if f.image == i]
        gone = [f for f in mine if f.key not in after]
        if gone:
            changed.append(i)
            fixed += gone
            remaining += [f for f in mine if f.key in after]
        else:
            run(["docker", "tag", rollback_tag(i), i])   # nothing gained: keep running what ran before
            outcome.unchanged.append(i)
            remaining += mine
    outcome.fixed, outcome.remaining = fixed, remaining
    outcome.rebuilt = [cve.short(i) for i in changed]
    if not changed:
        return outcome

    names = [s.name for i in changed for s in own[i] if not s.one_shot]
    restart(dc, names)
    problem = wait_healthy(dc, names)
    if problem:
        for i in changed:
            run(["docker", "tag", rollback_tag(i), i])
        restart(dc, names)
        again = wait_healthy(dc, names)
        outcome.rolled_back = problem + ("" if again is None else f". Eski imajla da sorun var: {again}")
    return outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--dry-run", action="store_true", help="say what would be rebuilt; change nothing")
    args = parser.parse_args(argv)
    os.chdir(ROOT)
    STATE.mkdir(parents=True, exist_ok=True)
    os.chmod(STATE, 0o700)

    while backup_running() and not args.dry_run:
        if too_late(dt.datetime.now()):
            print("backup still running at the last start time; nothing done", file=sys.stderr)
            return 0   # the backup's own alerts cover a stuck backup
        time.sleep(60)

    dc = cve.dc()
    stack = services(cve.compose_files())
    own = own_images(stack)
    cve.trivy(["image", "--download-db-only", "--quiet"])
    found = []
    for image in own:
        try:
            found += cve.scan(image)
        except (subprocess.CalledProcessError, json.JSONDecodeError) as exc:
            print(f"could not scan {image}: {type(exc).__name__}", file=sys.stderr)
    skip = cve.ignored()
    found = [f for f in found if not cve.accepted(f, skip)]
    unfixed_file = STATE / "unfixed.json"
    unfixed: dict[str, str] = json.loads(unfixed_file.read_text()) if unfixed_file.exists() else {}
    today = dt.date.today()
    targets = fixable(found, set(own), unfixed, today)
    lang = len(cve.grouped([f for f in found if f.kind == "lang-pkgs"]))
    print(f"{len(own)} own images, {len(cve.grouped(targets))} fixable OS findings, {lang} library findings")

    if args.dry_run:
        for f, imgs in cve.grouped(targets):
            print(cve.line(f, imgs))
        print("\n".join(plan(own, targets)))
        return 0
    still_open = {f.key for f in fixable(found, set(own), {}, today)}   # tried lately or not
    if not targets:
        cve.record("auto_patch", summary(None, still_open))
        cve.heartbeat(HEARTBEAT)
        return 0

    deployed = DEPLOYED.read_text() if DEPLOYED.exists() else None
    problem = checkout_problem(git("rev-parse", "HEAD"), git("status", "--porcelain"), deployed)
    if problem is None and too_late(dt.datetime.now()):
        problem = "yedek geç bitti, rebuild için saat çok ilerledi"
    if problem:
        outcome = Outcome(remaining=targets, skipped=problem)
    else:
        try:
            outcome = patch(dc, stack, targets, dt.datetime.now())
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            outcome = Outcome(error=type(exc).__name__)
    outcome.lang_pkgs = lang

    if not outcome.skipped and not outcome.error:
        for f in outcome.remaining:
            unfixed[f.key] = today.isoformat()   # tried tonight in vain: wait RETRY_DAYS from now
        for f in outcome.fixed:
            unfixed.pop(f.key, None)
        unfixed_file.write_text(json.dumps(unfixed, indent=0, sort_keys=True))

    notify = bool(outcome.rebuilt or outcome.rolled_back or outcome.error)
    if outcome.skipped:   # once per set of waiting findings, not every night while the tree stays dirty
        waiting = sorted(f.key for f in outcome.remaining)
        notified = STATE / "skipped.json"
        notify = not notified.exists() or json.loads(notified.read_text()) != waiting
        notified.write_text(json.dumps(waiting))
    text = message(outcome)
    if notify:
        try:
            cve.send(text)
        except RuntimeError as exc:
            print(f"not sent: {exc}", file=sys.stderr)
    print(text if (outcome.rebuilt or outcome.rolled_back or outcome.skipped or outcome.error)
          else "rebuilt, but nothing was fixed yet; old images kept")
    cve.record("auto_patch", summary(outcome, still_open))
    if outcome.error or outcome.rolled_back:
        return 1   # no heartbeat
    cve.heartbeat(HEARTBEAT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
