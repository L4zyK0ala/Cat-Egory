"""deployment/scripts/monitor_watch.py: when it acts, what it sends and what it remembers (no Docker needed)."""
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deployment" / "scripts" / "monitor_watch.py"
spec = importlib.util.spec_from_file_location("monitor_watch", SCRIPT)
mw = importlib.util.module_from_spec(spec)
sys.modules["monitor_watch"] = mw
spec.loader.exec_module(mw)

DOWN = ["prometheus çalışmıyor", "alertmanager çalışmıyor"]


class Recorder:
    def __init__(self, after=()):
        self.after, self.acted, self.sent = list(after), 0, []

    def act(self):
        self.acted += 1
        return self.after

    def send(self, text):
        self.sent.append(text)


def run(state, found, rec, now=1000.0):
    return mw.step(state, found, act=rec.act, send=rec.send, now=now)


def test_problems():
    assert mw.problems({"prometheus", "alertmanager", "api"}, True) == []
    assert mw.problems({"api"}, False) == DOWN
    assert mw.problems({"prometheus", "alertmanager"}, False) == ["Prometheus /-/ready cevabı vermiyor"]
    assert mw.problems(None, False) == ["Docker cevap vermiyor"]


def test_all_well_is_silent():
    rec = Recorder()
    assert run({}, [], rec) == {}
    assert rec.acted == 0 and rec.sent == []


def test_one_failed_check_only_counts():
    rec = Recorder()
    state = run({}, DOWN, rec)
    assert state == {"failures": 1, "since": 1000.0, "notified": False}
    assert rec.acted == 0 and rec.sent == []


def test_start_that_fixes_it_sends_one_message():
    rec = Recorder(after=[])
    state = run(run({}, DOWN, rec), DOWN, rec, now=1300.0)
    assert state == {}
    assert rec.acted == 1 and len(rec.sent) == 1
    assert "yeniden başlattım" in rec.sent[0] and "prometheus çalışmıyor" in rec.sent[0]


def test_start_that_fails_sends_once_then_once_on_recovery():
    rec = Recorder(after=DOWN)
    state = run(run({}, DOWN, rec), DOWN, rec, now=1300.0)
    assert state["notified"] and rec.acted == 1 and len(rec.sent) == 1 and "işe yaramadı" in rec.sent[0]
    for t in (1600.0, 1900.0):               # still down: no new start, no new message
        state = run(state, DOWN, rec, now=t)
    assert rec.acted == 1 and len(rec.sent) == 1
    assert run(state, [], rec, now=1000.0 + 30 * 60) == {}
    assert len(rec.sent) == 2 and "30 dk" in rec.sent[1]


def test_prometheus_url_follows_env(tmp_path):
    env = tmp_path / ".env"
    assert mw.prometheus_url(env) == "http://127.0.0.1:9091"
    env.write_text("CATEGORY_ADMIN_BIND=192.0.2.5\nPROMETHEUS_PORT=9191\n")
    assert mw.prometheus_url(env) == "http://192.0.2.5:9191"


def test_running_reads_compose(monkeypatch):
    calls = []

    def fake(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="api\nprometheus\n\n", stderr="")

    monkeypatch.setattr(mw.cve, "run", fake)
    assert mw.running() == {"api", "prometheus"}
    assert calls[0][-4:] == ["ps", "--status", "running", "--services"]

    def broken(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd, stderr="Cannot connect to the Docker daemon")

    monkeypatch.setattr(mw.cve, "run", broken)
    assert mw.running() is None
    assert mw.start() == "Cannot connect to the Docker daemon"
