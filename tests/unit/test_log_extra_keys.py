"""``extra`` keys that clash with LogRecord's own attributes (``name``, ``msg``, ``module``…) make the log call raise
KeyError, and only when that level is enabled, so a test run at the default WARNING level never notices. In
production it killed every adtech probe right after it finished (crawler/tasks.py, 18–20.12.2026)."""
import ast
import logging
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESERVED = set(vars(logging.LogRecord("n", 0, "p", 0, "m", None, None))) | {"message", "asctime"}
SKIP = {".venv", "node_modules", ".git", "frontend"}


def clashes() -> list[str]:
    found = []
    for path in ROOT.rglob("*.py"):
        if SKIP.intersection(path.relative_to(ROOT).parts):
            continue
        for node in ast.walk(ast.parse(path.read_text(), str(path))):
            if not isinstance(node, ast.Call):
                continue
            for kw in node.keywords:
                if kw.arg == "extra" and isinstance(kw.value, ast.Dict):
                    found += [f"{path.relative_to(ROOT)}:{node.lineno}: {k.value}" for k in kw.value.keys
                              if isinstance(k, ast.Constant) and k.value in RESERVED]
    return found


def test_no_log_extra_key_overwrites_a_logrecord_attribute():
    assert clashes() == []


def test_the_scan_sees_a_clash():
    bad = ROOT / "tests/unit/_clash_probe_tmp.py"
    bad.write_text('import logging\nlogging.getLogger().info("x", extra={"name": "y"})\n')
    try:
        assert clashes() == ["tests/unit/_clash_probe_tmp.py:2: name"]
    finally:
        bad.unlink()


def test_the_adtech_probe_returns_its_result_with_info_logging_on(monkeypatch, caplog):
    from crawler import probe as probe_module
    from crawler import tasks

    caplog.set_level(logging.INFO, logger=tasks.log.name)
    monkeypatch.setattr(probe_module, "probe", lambda payload, settings: {"name": payload["name"], "sites": []})
    out = tasks.adtech_probe.run({"judgement_id": 5, "name": "adnet.example", "sites": []})
    assert out == {"name": "adnet.example", "sites": [], "judgement_id": 5}
    assert any(r.getMessage() == "adtech probe finished" and r.host == "adnet.example" for r in caplog.records)

    def boom(payload, settings):
        raise RuntimeError("browser gone")

    monkeypatch.setattr(probe_module, "probe", boom)
    out = tasks.adtech_probe.run({"judgement_id": 6, "name": "adnet.example", "sites": []})
    assert out == {"name": "adnet.example", "error": "RuntimeError", "judgement_id": 6}
