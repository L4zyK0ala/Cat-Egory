#!/usr/bin/env python3
"""Watch the watcher: tell Telegram when Prometheus or Alertmanager is down (run as root from the repository).

    sudo python3 deployment/scripts/monitor_watch.py           # one check; `make monitor-watch` runs it every 5 min
    sudo python3 deployment/scripts/monitor_watch.py --check   # print the state; start, send and remember nothing

A stopped Prometheus sends no alert about itself. After the power cut of 07.12.2026 Docker brought the stack back but
left prometheus and alertmanager exited, and nothing alerted for 13 hours. This runs on the host, outside the stack:

* Healthy means both containers are running and Prometheus answers ``/-/ready`` on its published port
  (CATEGORY_ADMIN_BIND / PROMETHEUS_PORT in ``.env``, as in docker-compose.yml).
* After two failed checks in a row (about ten minutes, so the restarts of ``make up`` pass quietly) it runs
  ``docker compose start prometheus alertmanager``. ``start`` only starts containers that exist, so after
  ``make down`` it does nothing. A minute later it checks again.
* One Telegram message when a problem is confirmed (saying whether the start fixed it) and, if it did not, one more
  when it is over. Nothing while everything is fine. The bot and chat are the alert ones
  (CATEGORY_ALERT_TELEGRAM_TOKEN / _CHAT_ID in ``.env``), read by cve_watch.send and never printed.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path("/var/lib/cat-egory/monitor-watch")
SERVICES = ("prometheus", "alertmanager")
CONFIRM = 2          # failed checks in a row before acting
SETTLE = 60          # seconds between `docker compose start` and the check after it


def _load_cve_watch():
    spec = importlib.util.spec_from_file_location("cve_watch", HERE / "cve_watch.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["cve_watch"] = module   # dataclasses look the module up while the class is made
    spec.loader.exec_module(module)
    return module


cve = _load_cve_watch()


def prometheus_url(env: Path = Path(".env")) -> str:
    bind = (cve.env_value("CATEGORY_ADMIN_BIND", env) if env.exists() else "") or "127.0.0.1"
    port = (cve.env_value("PROMETHEUS_PORT", env) if env.exists() else "") or "9091"
    return f"http://{bind}:{port}"


def ready(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/-/ready", timeout=10) as r:  # noqa: S310 (our own http address)
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def running() -> set[str] | None:
    """The compose services that run now; None when Docker does not answer."""
    try:
        out = cve.run([*cve.dc(), "ps", "--status", "running", "--services"], timeout=60).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    return {line.strip() for line in out.splitlines() if line.strip()}


def problems(services: set[str] | None, is_ready: bool) -> list[str]:
    """What is wrong, in the words of the Telegram message; empty when all is well."""
    if services is None:
        return ["Docker cevap vermiyor"]
    found = [f"{name} çalışmıyor" for name in SERVICES if name not in services]
    if "prometheus" in services and not is_ready:
        found.append("Prometheus /-/ready cevabı vermiyor")
    return found


def check(url: str) -> list[str]:
    return problems(running(), ready(url))


def start() -> str:
    try:
        cve.run([*cve.dc(), "start", *SERVICES], timeout=180)
    except subprocess.CalledProcessError as exc:
        lines = (exc.stderr or "").strip().splitlines()
        return lines[-1] if lines else "start failed"
    except (subprocess.TimeoutExpired, OSError) as exc:
        return type(exc).__name__
    return ""


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def step(state: dict, found: list[str], *, act: Callable[[], list[str]], send: Callable[[str], None],
         now: float) -> dict:
    """One check: returns the new state. ``act`` starts the containers and returns the problems after it."""
    if not found:
        if state.get("notified"):
            minutes = round((now - state.get("since", now)) / 60)
            send(f"✅ Cat-Egory izleme yeniden çalışıyor (yaklaşık {minutes} dk sonra). Alarmlar yine gelir.")
        return {}
    state = {"failures": state.get("failures", 0) + 1, "since": state.get("since", now),
             "notified": state.get("notified", False)}
    if state["failures"] < CONFIRM or state["notified"]:
        return state
    after = act()
    if not after:
        send("⚠️ Cat-Egory izleme durmuştu: " + ", ".join(found) + ". docker compose start ile yeniden başlattım, "
             "şimdi çalışıyor. Bu arada gelmesi gereken alarmlar gelmemiş olabilir.")
        return {}
    send("🚨 Cat-Egory izleme çalışmıyor: " + ", ".join(after) + ". docker compose start işe yaramadı. Bu sürede "
         "hiçbir alarm gelmez. Bakmak için: sudo make ps")
    state["notified"] = True
    return state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="print the state; start, send and remember nothing")
    args = parser.parse_args(argv)
    os.chdir(HERE.parents[1])
    url = prometheus_url()
    found = check(url)
    if args.check:
        print(f"{url}: " + ("; ".join(found) if found else "ok"))
        return 1 if found else 0

    STATE.mkdir(parents=True, exist_ok=True)
    os.chmod(STATE, 0o700)
    state_file = STATE / "state.json"

    def act() -> list[str]:
        error = start()
        if error:
            print(f"docker compose start: {error}", file=sys.stderr)
        time.sleep(SETTLE)
        return check(url)

    try:
        new = step(load(state_file), found, act=act, send=cve.send, now=time.time())
    except RuntimeError as exc:   # Telegram unreachable: keep the old state, the next run tries again
        print(f"not sent: {exc}", file=sys.stderr)
        return 1
    state_file.write_text(json.dumps(new))
    if found:
        print("; ".join(found), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
