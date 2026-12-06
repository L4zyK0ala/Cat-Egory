"""deployment/scripts/container_metrics.py: metrics from docker inspect output and cgroup v2 files (no Docker)."""
import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "deployment" / "scripts" / "container_metrics.py"
spec = importlib.util.spec_from_file_location("container_metrics", SCRIPT)
cm = importlib.util.module_from_spec(spec)
sys.modules["container_metrics"] = cm  # dataclasses look the module up while the class is made
spec.loader.exec_module(cm)


def container(name, status="running", pid=0, restarts=0, health=None, exit_code=0, service=None,
              started="2026-12-03T06:50:01.123456789Z"):
    state = {"Status": status, "Pid": pid, "ExitCode": exit_code, "StartedAt": started}
    if health:
        state["Health"] = {"Status": health}
    labels = {"com.docker.compose.project": "cat-egory", "com.docker.compose.service": service or name}
    return {"Name": f"/cat-egory-{name}-1", "State": state, "RestartCount": restarts, "Config": {"Labels": labels}}


def fake_host(tmp_path, pid, files):
    proc = tmp_path / "proc"
    cgroot = tmp_path / "cgroup"
    cg = cgroot / "system.slice" / f"docker-{pid}.scope"
    cg.mkdir(parents=True)
    for name, text in files.items():
        (cg / name).write_text(text)
    (proc / str(pid)).mkdir(parents=True)
    (proc / str(pid) / "cgroup").write_text(f"0::/system.slice/docker-{pid}.scope\n")
    return proc, cgroot


CGROUP_FILES = {
    "cpu.stat": "usage_usec 2500000\nuser_usec 2000000\nsystem_usec 500000\n",
    "memory.current": "300000000\n",
    "memory.stat": "anon 200000000\nfile 120000000\ninactive_file 100000000\n",
    "memory.max": "402653184\n",
    "cpu.max": "25000 100000\n",
    "memory.events": "low 0\nhigh 0\nmax 4\noom 2\noom_kill 1\n",
}


def test_running_container_reads_its_cgroup(tmp_path):
    proc, cgroot = fake_host(tmp_path, 4242, CGROUP_FILES)
    text = cm.collect([container("worker", pid=4242, restarts=3, health="healthy")], 1_800_000_000,
                      proc, cgroot).render()
    lab = 'name="cat-egory-worker-1",project="cat-egory",service="worker"'
    assert f'category_container_state{{{lab},state="running"}} 1' in text
    assert f'category_container_health_status{{{lab},status="healthy"}} 1' in text
    assert f"category_container_restarts{{{lab}}} 3" in text
    assert f"category_container_cpu_seconds_total{{{lab}}} 2.5" in text
    assert f"category_container_cpu_limit_cores{{{lab}}} 0.25" in text
    assert f"category_container_memory_working_set_bytes{{{lab}}} 200000000" in text  # current - inactive_file
    assert f"category_container_memory_limit_bytes{{{lab}}} 402653184" in text
    assert f"category_container_oom_kills_total{{{lab}}} 1" in text
    assert f"category_container_started_timestamp_seconds{{{lab}}} 1796280601.123" in text
    assert "category_container_metrics_last_success_timestamp_seconds 1800000000" in text
    assert "category_container_exit_code" not in text
    # HELP and TYPE once per metric, before its samples
    assert text.count("# TYPE category_container_state gauge") == 1
    assert "# TYPE category_container_cpu_seconds_total counter" in text


def test_no_limits_and_stopped_containers(tmp_path):
    files = dict(CGROUP_FILES, **{"memory.max": "max\n", "cpu.max": "max 100000\n"})
    proc, cgroot = fake_host(tmp_path, 7, files)
    never = container("migrate", status="exited", exit_code=0, started="0001-01-01T00:00:00Z", health="unhealthy")
    text = cm.collect([container("api", pid=7), container("crawler", status="exited", exit_code=137), never],
                      1_800_000_000, proc, cgroot).render()
    assert "category_container_memory_limit_bytes" not in text
    assert "category_container_cpu_limit_cores" not in text
    assert 'category_container_exit_code{name="cat-egory-crawler-1",project="cat-egory",service="crawler"} 137' in text
    assert 'state="exited"} 1' in text
    assert 'category_container_started_timestamp_seconds{name="cat-egory-migrate-1"' not in text
    assert "category_container_health_status" not in text  # a stopped container's last health status is stale


def test_running_container_without_a_readable_cgroup_keeps_state(tmp_path):
    text = cm.collect([container("api", pid=99999)], 1_800_000_000, tmp_path / "proc", tmp_path / "cg").render()
    assert 'state="running"} 1' in text
    assert "category_container_cpu_seconds_total" not in text


def test_label_values_are_escaped_and_plain_containers_have_empty_compose_labels():
    c = {"Name": '/odd"name\\x', "State": {"Status": "created"}, "RestartCount": 0, "Config": {"Labels": None}}
    text = cm.collect([c], 0).render()
    assert 'category_container_state{name="odd\\"name\\\\x",project="",service="",state="created"} 1' in text


def test_parse_time():
    assert cm.parse_time("1970-01-01T00:00:01.5Z") == 1.5
    assert cm.parse_time("1970-01-01T03:00:01+03:00") == 1.0
    assert cm.parse_time("0001-01-01T00:00:00Z") is None
    assert cm.parse_time("garbage") is None


def test_write_replaces_the_file_atomically(tmp_path):
    (tmp_path / cm.OUT_NAME).write_text("old\n")
    cm.write("new\n", tmp_path)
    assert (tmp_path / cm.OUT_NAME).read_text() == "new\n"
    assert [p.name for p in tmp_path.iterdir()] == [cm.OUT_NAME]
    assert oct((tmp_path / cm.OUT_NAME).stat().st_mode & 0o777) == "0o644"


def test_the_vps_tunnel_is_read_from_the_wg_exit_container():
    calls = []

    def wg(name):
        calls.append(name)
        return {"peers": 1, "handshake": 1765000000, "received": 20_000_000, "sent": 900_000}

    text = cm.collect([container("wg-exit", pid=0), container("worker", pid=0),
                       container("wg-exit", status="exited", service="wg-exit")], 1765000100.0, wg=wg).render()
    assert calls == ["cat-egory-wg-exit-1"]  # only the running wg-exit container is asked
    assert 'category_wg_exit_peers{name="cat-egory-wg-exit-1",project="cat-egory",service="wg-exit"} 1' in text
    assert 'category_wg_exit_latest_handshake_timestamp_seconds{name="cat-egory-wg-exit-1"' in text
    assert "category_wg_exit_received_bytes_total{" in text and "# TYPE category_wg_exit_sent_bytes_total counter" in text
    # no tunnel yet, or wg failed: nothing about it, the rest still written
    quiet = cm.collect([container("wg-exit", pid=0)], 1.0, wg=lambda name: None).render()
    assert "category_wg_exit" not in quiet and "category_container_state" in quiet


def test_wg_output_is_parsed_and_keys_are_never_asked_for(monkeypatch):
    assert cm.parse_wg("Abc=\t1765000000\n", "Abc=\t123\t45\n") == {
        "peers": 1, "handshake": 1765000000, "received": 123, "sent": 45}
    assert cm.parse_wg("Abc=\t0\n", "Abc=\t0\t0\n")["handshake"] == 0  # never shook hands
    assert cm.parse_wg("garbage", "Abc=\tx\t1\n") is None
    seen = []

    class Done:
        returncode, stdout = 0, "Abc=\t1765000000\n"

    def run(args, **kw):
        seen.append(args)
        out = Done()
        if args[-1] == "transfer":
            out.stdout = "Abc=\t10\t20\n"
        return out

    monkeypatch.setattr(cm.subprocess, "run", run)
    assert cm.wg_stats("cat-egory-wg-exit-1") == {"peers": 1, "handshake": 1765000000, "received": 10, "sent": 20}
    assert [a[-1] for a in seen] == ["latest-handshakes", "transfer"]
    assert not any(word in a for a in seen for word in ("dump", "showconf", "private-key", "preshared-keys"))
