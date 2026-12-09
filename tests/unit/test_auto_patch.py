"""deployment/scripts/auto_patch.py: what gets rebuilt, when it is skipped, and the rollback (no Docker needed)."""
import datetime as dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deployment" / "scripts" / "auto_patch.py"
spec = importlib.util.spec_from_file_location("auto_patch", SCRIPT)
ap = importlib.util.module_from_spec(spec)
sys.modules["auto_patch"] = ap
spec.loader.exec_module(ap)
cve = ap.cve

BACKEND, CRAWLER = "cat-egory/backend:dev", "cat-egory/crawler:dev"


def finding(cve_id, image=BACKEND, kind="os-pkgs", fixed="1.1", pkg="libssl3"):
    return cve.Finding(cve_id, "HIGH", pkg, "1.0", fixed, image, kind)


# ------------------------------------------------------------------------------------------- compose files

def test_compose_files_follow_the_makefile(tmp_path):
    env, vps = tmp_path / ".env", tmp_path / "wg-exit.env"
    env.write_text("CATEGORY_TUNNEL_TOKEN=\nOTHER=1\n")
    assert cve.compose_files(env, vps) == ["deployment/docker-compose.yml"]
    env.write_text("CATEGORY_TUNNEL_TOKEN=abc\n")
    vps.write_text("x")
    assert cve.compose_files(env, vps) == ["deployment/docker-compose.yml", "deployment/docker-compose.public.yml",
                                           "deployment/docker-compose.vps-exit.yml"]
    cmd = cve.dc(env, vps)
    assert cmd[-2:] == ["--profile", "public"] and "abc" not in " ".join(cmd)


def test_trivy_class_is_kept():
    report = {"Results": [{"Class": "os-pkgs", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-1", "Severity": "HIGH", "PkgName": "zlib", "InstalledVersion": "1", "FixedVersion": "2"}]},
        {"Class": "lang-pkgs", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-2", "Severity": "CRITICAL", "PkgName": "jinja2", "InstalledVersion": "3"}]}]}
    assert [f.kind for f in cve.findings(report, BACKEND)] == ["os-pkgs", "lang-pkgs"]


def test_own_images_from_the_real_compose_files():
    files = ["deployment/docker-compose.yml", "deployment/docker-compose.public.yml",
             "deployment/docker-compose.vps-exit.yml"]
    stack = ap.services(files, ROOT)   # the !reset / !override tags load
    own = ap.own_images(stack)
    assert BACKEND in own and "cat-egory/frontend:dev" in own and "cat-egory/wg-exit:dev" in own
    assert not any(i.startswith("redis") or i.startswith("grafana") for i in own)
    backend = {s.name for s in own[BACKEND]}
    assert {"api", "worker", "beat", "migrate"} <= backend
    assert {s.name for s in own["cat-egory/frontend:dev"]} == {"frontend", "admin-ui"}
    assert next(s for s in own[BACKEND] if s.name == "migrate").one_shot


def test_rollback_tag():
    assert ap.rollback_tag(BACKEND) == "cat-egory/backend:rollback"
    assert ap.rollback_tag("cat-egory/postgres:18.7") == "cat-egory/postgres:rollback"


# ----------------------------------------------------------------------------------------------- decisions

def test_only_fixable_os_findings_in_own_images():
    today = dt.date(2026, 12, 7)
    found = [finding("CVE-1"), finding("CVE-2", kind="lang-pkgs"), finding("CVE-3", fixed=""),
             finding("CVE-4", image="redis:8"), finding("CVE-5"), finding("CVE-6")]
    unfixed = {found[4].key: "2026-12-03", found[5].key: "2026-11-29"}   # CVE-5 tried 4 days ago, CVE-6 8 days ago
    picked = ap.fixable(found, {BACKEND}, unfixed, today)
    assert [f.cve for f in picked] == ["CVE-1", "CVE-6"]


def test_checkout_must_be_clean_and_deployed():
    assert ap.checkout_problem("abc\n", "", "abc\n") is None
    assert "commit edilmemiş" in ap.checkout_problem("abc", " M backend/app/main.py\n", "abc")
    assert "yeni commit" in ap.checkout_problem("abd", "", "abc")
    assert ".deployed-commit yok" in ap.checkout_problem("abc", "", None)


def test_no_rebuild_starts_after_0420():
    assert not ap.too_late(dt.datetime(2026, 12, 7, 3, 31))
    assert ap.too_late(dt.datetime(2026, 12, 7, 4, 21))


def test_health_problem():
    ok = [{"Service": "api", "State": "running", "Health": "healthy"}, {"Service": "beat", "State": "running", "Health": ""}]
    assert ap.health_problem(ok, ["api", "beat"]) == (None, False)
    assert ap.health_problem(ok[:1], ["api", "beat"])[0] == "konteyner yok: beat"
    starting = [{"Service": "api", "State": "running", "Health": "starting"}]
    assert ap.health_problem(starting, ["api"]) == ("api henüz hazır değil", True)
    exited = [{"Service": "api", "State": "exited", "Health": ""}]
    assert ap.health_problem(exited, ["api"]) == ("api çalışmıyor (exited)", False)


# ------------------------------------------------------------------------------------------------- the patch

@pytest.fixture
def stack():
    return {"api": ap.Service("api", BACKEND, True, False), "worker": ap.Service("worker", BACKEND, True, False),
            "migrate": ap.Service("migrate", BACKEND, True, True), "crawler": ap.Service("crawler", CRAWLER, True, False)}


@pytest.fixture
def docker(monkeypatch):
    calls = {"run": [], "restart": [], "ids": {BACKEND: "old-b", CRAWLER: "old-c"}, "scan": {}, "health": []}

    def run(cmd, **kw):
        calls["run"].append(cmd)
        if "build" in cmd:
            for i in calls["ids"]:
                calls["ids"][i] = "new-" + i
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(ap, "run", run)
    monkeypatch.setattr(ap, "image_id", lambda i: calls["ids"][i])
    monkeypatch.setattr(cve, "scan", lambda i: calls["scan"].get(i, []))
    monkeypatch.setattr(ap, "restart", lambda dc, names: calls["restart"].append(list(names)))
    monkeypatch.setattr(ap, "wait_healthy", lambda dc, names: calls["health"].pop(0) if calls["health"] else None)
    return calls


def tags(calls):
    return [c[2:] for c in calls["run"] if c[:2] == ["docker", "tag"]]


def test_patch_restarts_only_what_got_better(stack, docker):
    targets = [finding("CVE-1"), finding("CVE-2"), finding("CVE-9", image=CRAWLER)]
    docker["scan"] = {BACKEND: [finding("CVE-2")], CRAWLER: [finding("CVE-9", image=CRAWLER)]}
    out = ap.patch(["dc"], stack, targets, dt.datetime(2026, 12, 7, 3, 35))
    build = next(c for c in docker["run"] if "build" in c)
    assert build[-2:] == ["api", "crawler"] and "--no-cache" in build and "--pull" in build
    assert out.rebuilt == ["backend"] and [f.cve for f in out.fixed] == ["CVE-1"]
    assert {f.cve for f in out.remaining} == {"CVE-2", "CVE-9"} and out.unchanged == [CRAWLER]
    assert docker["restart"] == [["api", "worker"]]          # migrate is one-shot, crawler gained nothing
    assert ["cat-egory/crawler:rollback", CRAWLER] in tags(docker)   # the crawler keeps its old image
    assert "🛠️ Cat-egory · gece yaması: backend yenilendi, 1 açık kapandı" in ap.message(out)


def test_patch_rolls_back_on_a_failed_health_check(stack, docker):
    targets = [finding("CVE-1")]
    docker["health"] = ["api: /readyz başarısız", None]
    out = ap.patch(["dc"], stack, targets, dt.datetime(2026, 12, 7, 3, 35))
    assert out.rolled_back == "api: /readyz başarısız"
    assert docker["restart"] == [["api", "worker"], ["api", "worker"]]
    assert tags(docker)[-1] == ["cat-egory/backend:rollback", BACKEND]
    assert "geri alındı" in ap.message(out) and "Eski imajlarla devam" in ap.message(out)


def test_patch_build_failure_changes_nothing(stack, monkeypatch, docker):
    def run(cmd, **kw):
        docker["run"].append(cmd)
        if "build" in cmd:
            raise subprocess.CalledProcessError(1, cmd, "", "E: Unable to fetch some archives\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(ap, "run", run)
    out = ap.patch(["dc"], stack, [finding("CVE-1")], dt.datetime(2026, 12, 7, 3, 35))
    assert "derleme başarısız (E: Unable to fetch some archives)" in out.error
    assert docker["restart"] == [] and tags(docker)[-1] == ["cat-egory/backend:rollback", BACKEND]


def test_messages_have_no_semicolons():
    texts = [ap.message(ap.Outcome(rebuilt=["backend"], fixed=[finding("CVE-1")], remaining=[finding("CVE-2")],
                                   lang_pkgs=3, unchanged=[CRAWLER])),
             ap.message(ap.Outcome(remaining=[finding("CVE-1")], skipped="son make up'tan sonra yeni commit var")),
             ap.message(ap.Outcome(rebuilt=["backend"], rolled_back="api çalışmıyor (exited)")),
             ap.message(ap.Outcome(error="derleme başarısız"))]
    assert all(";" not in t for t in texts)
    assert "Kütüphanelerde 3 açık" in texts[0] and "Değişmeyen: crawler" in texts[0]
    assert "1 açık bekliyor" in texts[1]


# --------------------------------------------------------------------------------------------------- main

def test_skipped_notice_is_sent_once_per_waiting_set(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)   # main() changes directory; this puts it back afterwards
    monkeypatch.setattr(ap, "STATE", tmp_path / "state")
    monkeypatch.setattr(ap, "ROOT", tmp_path)
    (tmp_path / ".deployed-commit").write_text("abc\n")
    monkeypatch.setattr(ap, "backup_running", lambda: False)
    monkeypatch.setattr(ap, "too_late", lambda now: False)
    monkeypatch.setattr(cve, "dc", lambda: ["dc"])
    monkeypatch.setattr(cve, "compose_files", lambda: [])
    monkeypatch.setattr(ap, "services", lambda files: {"api": ap.Service("api", BACKEND, True, False)})
    monkeypatch.setattr(cve, "trivy", lambda args, mounts=None: "")
    monkeypatch.setattr(cve, "scan", lambda image: [finding("CVE-1")])
    monkeypatch.setattr(cve, "ignored", lambda: {})
    monkeypatch.setattr(ap, "git", lambda *a: " M Makefile\n" if a[0] == "status" else "abc\n")
    sent, beats = [], []
    monkeypatch.setattr(cve, "send", sent.append)
    monkeypatch.setattr(cve, "heartbeat", beats.append)
    monkeypatch.setattr(ap, "patch", lambda *a: pytest.fail("must not build from a dirty tree"))
    records = []
    monkeypatch.setattr(cve, "record", lambda name, data: records.append((name, data)))

    assert ap.main([]) == 0 and ap.main([]) == 0
    assert records[-1] == ("auto_patch", {"result": "skipped", "fixed": 0, "left": 1,
                                          "reason": "çalışma dizininde commit edilmemiş değişiklik var"})
    assert len(sent) == 1 and "commit edilmemiş değişiklik" in sent[0]
    assert beats == ["security.auto_patch"] * 2
    assert json.loads((tmp_path / "state" / "skipped.json").read_text()) == [finding("CVE-1").key]


def test_nothing_fixable_is_quiet(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ap, "STATE", tmp_path / "state")
    monkeypatch.setattr(ap, "ROOT", tmp_path)
    monkeypatch.setattr(ap, "backup_running", lambda: False)
    monkeypatch.setattr(cve, "dc", lambda: ["dc"])
    monkeypatch.setattr(cve, "compose_files", lambda: [])
    monkeypatch.setattr(ap, "services", lambda files: {"api": ap.Service("api", BACKEND, True, False)})
    monkeypatch.setattr(cve, "trivy", lambda args, mounts=None: "")
    monkeypatch.setattr(cve, "scan", lambda image: [finding("CVE-1", kind="lang-pkgs")])
    monkeypatch.setattr(cve, "ignored", lambda: {})
    sent, beats = [], []
    monkeypatch.setattr(cve, "send", sent.append)
    monkeypatch.setattr(cve, "heartbeat", beats.append)
    records = []
    monkeypatch.setattr(cve, "record", lambda name, data: records.append((name, data)))
    assert ap.main([]) == 0 and sent == [] and beats == ["security.auto_patch"]
    assert records == [("auto_patch", {"result": "nothing", "fixed": 0, "left": 0, "reason": None})]


def test_dry_run_plan_names_the_image_and_its_services(stack):
    own = ap.own_images(stack)
    lines = ap.plan(own, [finding("CVE-1"), finding("CVE-2")])
    assert lines == ["would rebuild cat-egory/backend:dev, then restart if the new image fixes something: api, worker"
                     " (next make up: migrate)"]
    assert ap.plan(own, []) == ["would rebuild: nothing"]


def test_summary_for_the_daily_report():
    a, b, c = finding("CVE-1"), finding("CVE-2"), finding("CVE-3")
    waiting = {a.key, b.key, c.key}
    assert ap.summary(None, waiting) == {"result": "nothing", "fixed": 0, "left": 3, "reason": None}
    patched = ap.Outcome(rebuilt=["backend"], fixed=[a, a], remaining=[b])
    assert ap.summary(patched, waiting) == {"result": "patched", "fixed": 1, "left": 2, "reason": None}
    assert ap.summary(ap.Outcome(unchanged=[BACKEND], remaining=[a]), waiting)["result"] == "unchanged"
    assert ap.summary(ap.Outcome(rebuilt=["backend"], rolled_back="api /readyz"), waiting) == {
        "result": "rolled_back", "fixed": 0, "left": 3, "reason": "api /readyz"}
    assert ap.summary(ap.Outcome(error="TimeoutExpired"), set())["result"] == "error"
