#!/usr/bin/env python3
"""Per-container metrics for node-exporter's textfile collector (run as root, as a systemd service).

    sudo python3 deployment/scripts/container_metrics.py --once      # write the file once and exit
    sudo python3 deployment/scripts/container_metrics.py --print     # print the metrics instead of writing them

Installed by ``make container-metrics`` (run it again after changing this file): the script is copied to
``/usr/local/lib/cat-egory/`` and runs as ``cat-egory-container-metrics.service``, refreshing the file every 30
seconds. Why a host service and not cAdvisor: the stack never mounts the Docker socket into a container (the socket
is root on the host), and process-exporter names programs, not containers. This runs where root already is (like
docker-cleanup.sh), asks Docker only for names, state and restart counts (``docker inspect``), and reads CPU and
memory from each container's cgroup (v2) under ``/sys/fs/cgroup``.

Covers every container on the host (all projects share one Docker), labelled by container name and its compose
project and service. Written to ``containers.prom`` in the textfile directory, renamed into place so node-exporter
never reads half a file. Metrics (``name``, ``project``, ``service`` on each):

* ``category_container_state{state}`` 1 for the current state (running, restarting, exited, paused, created, dead)
* ``category_container_health_status{status}`` 1 for healthy / unhealthy / starting (running containers with a
  healthcheck; a stopped one keeps its last status, which says nothing)
* ``category_container_restarts`` restarts by the restart policy since the container was created
* ``category_container_started_timestamp_seconds``, ``category_container_exit_code`` (when not running)
* running containers: ``category_container_cpu_seconds_total`` (rate() of it = cores used),
  ``category_container_cpu_limit_cores``, ``category_container_memory_working_set_bytes`` (memory.current minus
  inactive file cache, what the OOM killer weighs), ``category_container_memory_limit_bytes``,
  ``category_container_oom_kills_total``
* ``category_container_metrics_last_success_timestamp_seconds`` (no labels): ContainerMetricsStale watches it
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

TEXTFILE_DIR = Path(os.environ.get("TEXTFILE_DIR", "/var/lib/node_exporter/textfile"))
OUT_NAME = "containers.prom"
CGROUP_ROOT = Path("/sys/fs/cgroup")
PROC_ROOT = Path("/proc")
DOCKER = shutil.which("docker") or "/usr/bin/docker"

HELP = {
    "category_container_state": ("gauge", "1 for the container's current state."),
    "category_container_health_status": ("gauge", "1 for the healthcheck's current status."),
    "category_container_restarts": ("gauge", "Restarts by the restart policy since the container was created."),
    "category_container_started_timestamp_seconds": ("gauge", "When the container last started."),
    "category_container_exit_code": ("gauge", "Exit code of a container that is not running."),
    "category_container_cpu_seconds_total": ("counter", "CPU time used by the container's cgroup."),
    "category_container_cpu_limit_cores": ("gauge", "CPU limit in cores (only when one is set)."),
    "category_container_memory_working_set_bytes": ("gauge", "memory.current minus inactive file cache."),
    "category_container_memory_limit_bytes": ("gauge", "Memory limit (only when one is set)."),
    "category_container_oom_kills_total": ("counter", "Processes the OOM killer ended inside the container."),
    "category_container_metrics_last_success_timestamp_seconds": ("gauge", "When container_metrics.py last wrote."),
}


@dataclass
class Metrics:
    lines: dict[str, list[str]] = field(default_factory=dict)

    def add(self, name: str, labels: dict[str, str], value: float | int) -> None:
        body = ",".join(f'{k}="{escape(v)}"' for k, v in labels.items())
        sample = f"{name}{{{body}}}" if body else name
        self.lines.setdefault(name, []).append(f"{sample} {fmt(value)}")

    def render(self) -> str:
        out: list[str] = []
        for name, (kind, text) in HELP.items():
            if name not in self.lines:
                continue
            out += [f"# HELP {name} {text}", f"# TYPE {name} {kind}", *self.lines[name]]
        return "\n".join(out) + "\n"


def escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def fmt(value: float | int) -> str:
    if isinstance(value, int) or float(value).is_integer():
        return str(int(value))
    return repr(float(value))


def parse_time(value: str) -> float | None:
    """Docker's RFC 3339 time with nanoseconds -> epoch seconds; None for the zero time of a never-started one."""
    if not value or value.startswith("0001-"):
        return None
    m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)$", value)
    if not m:
        return None
    base, frac, tz = m.groups()
    stamp = dt.datetime.fromisoformat(base + ("+00:00" if tz == "Z" else tz))
    return stamp.timestamp() + (float("0." + frac) if frac else 0.0)


def cgroup_dir(pid: int, proc_root: Path = PROC_ROOT, cgroup_root: Path = CGROUP_ROOT) -> Path | None:
    """The cgroup v2 directory of a process (the unified hierarchy's ``0::`` line)."""
    try:
        text = (proc_root / str(pid) / "cgroup").read_text()
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("0::"):
            path = cgroup_root / line[3:].lstrip("/")
            return path if path.is_dir() else None
    return None


def _kv(path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            out[parts[0]] = int(parts[1])
    return out


def read_cgroup(path: Path) -> dict[str, float]:
    """CPU seconds, working set, limits and OOM kills from one cgroup v2 directory (missing files are skipped)."""
    out: dict[str, float] = {}
    try:
        out["cpu_seconds"] = _kv(path / "cpu.stat")["usage_usec"] / 1e6
    except (OSError, KeyError):
        pass
    try:
        current = int((path / "memory.current").read_text())
        inactive = _kv(path / "memory.stat").get("inactive_file", 0)
        out["working_set"] = max(current - inactive, 0)
    except (OSError, ValueError):
        pass
    try:
        raw = (path / "memory.max").read_text().strip()
        if raw != "max":
            out["memory_limit"] = int(raw)
    except (OSError, ValueError):
        pass
    try:
        quota, period = (path / "cpu.max").read_text().split()
        if quota != "max" and int(period) > 0:
            out["cpu_limit"] = int(quota) / int(period)
    except (OSError, ValueError):
        pass
    try:
        out["oom_kills"] = _kv(path / "memory.events").get("oom_kill", 0)
    except OSError:
        pass
    return out


def collect(containers: list[dict], now: float, proc_root: Path = PROC_ROOT,
            cgroup_root: Path = CGROUP_ROOT) -> Metrics:
    """Build every metric from ``docker inspect`` output plus the running containers' cgroups."""
    m = Metrics()
    for c in containers:
        conf_labels = (c.get("Config") or {}).get("Labels") or {}
        labels = {
            "name": str(c.get("Name", "")).lstrip("/"),
            "project": conf_labels.get("com.docker.compose.project", ""),
            "service": conf_labels.get("com.docker.compose.service", ""),
        }
        state = c.get("State") or {}
        status = str(state.get("Status", "unknown"))
        m.add("category_container_state", {**labels, "state": status}, 1)
        health = (state.get("Health") or {}).get("Status")
        if health and status == "running":  # a stopped container keeps its last status (migrate: "unhealthy")
            m.add("category_container_health_status", {**labels, "status": str(health)}, 1)
        m.add("category_container_restarts", labels, int(c.get("RestartCount") or 0))
        started = parse_time(str(state.get("StartedAt", "")))
        if started is not None:
            m.add("category_container_started_timestamp_seconds", labels, round(started, 3))
        if status != "running":
            m.add("category_container_exit_code", labels, int(state.get("ExitCode") or 0))
            continue
        pid = int(state.get("Pid") or 0)
        cg = cgroup_dir(pid, proc_root, cgroup_root) if pid > 0 else None
        if cg is None:
            continue
        stats = read_cgroup(cg)
        for key, name in (("cpu_seconds", "category_container_cpu_seconds_total"),
                          ("cpu_limit", "category_container_cpu_limit_cores"),
                          ("working_set", "category_container_memory_working_set_bytes"),
                          ("memory_limit", "category_container_memory_limit_bytes"),
                          ("oom_kills", "category_container_oom_kills_total")):
            if key in stats:
                m.add(name, labels, round(stats[key], 6) if isinstance(stats[key], float) else stats[key])
    m.add("category_container_metrics_last_success_timestamp_seconds", {}, int(now))
    return m


def docker_inspect() -> list[dict]:
    ids = subprocess.run([DOCKER, "ps", "-aq", "--no-trunc"], check=True, stdin=subprocess.DEVNULL,  # noqa: S603
                         capture_output=True, text=True, timeout=30).stdout.split()
    if not ids:
        return []
    # A container removed between the two calls makes inspect exit non-zero but still print the others.
    res = subprocess.run([DOCKER, "inspect", *ids], stdin=subprocess.DEVNULL,  # noqa: S603 (ids from docker ps)
                         capture_output=True, text=True, timeout=60)
    try:
        return json.loads(res.stdout or "[]")
    except json.JSONDecodeError:
        raise RuntimeError(f"docker inspect failed: {res.stderr.strip()[:200]}") from None


def write(text: str, directory: Path = TEXTFILE_DIR) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".containers.", dir=directory)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, directory / OUT_NAME)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def run_once(print_only: bool) -> None:
    text = collect(docker_inspect(), time.time()).render()
    if print_only:
        sys.stdout.write(text)
    else:
        write(text)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--interval", type=float, default=30.0, help="seconds between refreshes (default 30)")
    ap.add_argument("--once", action="store_true", help="write once and exit")
    ap.add_argument("--print", action="store_true", help="print the metrics once instead of writing them")
    args = ap.parse_args(argv)
    if args.print or args.once:
        run_once(args.print)
        return 0
    if not TEXTFILE_DIR.is_dir():
        print(f"{TEXTFILE_DIR} does not exist (make cleanup-timer creates it)", file=sys.stderr)
        return 1
    while True:
        started = time.monotonic()
        try:
            run_once(False)
        except Exception as exc:  # noqa: BLE001 (keep running; the timestamp goes stale, ContainerMetricsStale)
            print(f"container metrics failed: {exc}", file=sys.stderr, flush=True)
        time.sleep(max(args.interval - (time.monotonic() - started), 1.0))


if __name__ == "__main__":
    sys.exit(main())
