"""AK-68: the CP-5 re-test harness (tools/qa_cp5_retest.py), offline, with a fake `codex`."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from deploy_workflow.owners import cpos, cpos_launch
from deploy_workflow.owners.cpos_launch_prompts import CP5_AUDIT_TEXT, CP5_HYBRID_BLOCK

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/qa_cp5_retest.py"
MODULES = ("CP-1", "CP-2", "CP-2A")
FAKE_CODEX = f"""#!{sys.executable}
import json, sys
from pathlib import Path

here = Path(__file__).resolve().parent
argv = sys.argv[1:]
stdin = sys.stdin.read()
bundle = Path(argv[argv.index("-C") + 1])
answer = Path(argv[argv.index("-o") + 1])
log = here / "calls.jsonl"
number = len(log.read_text().splitlines()) + 1 if log.exists() else 1
files = {{p.name: p.read_text() for p in bundle.iterdir() if p.is_file()}}
row = {{"argv": argv, "stdin": stdin, "files": files}}
with log.open("a") as stream:
    stream.write(json.dumps(row) + "\\n")
settings = [argv[i + 1] for i, flag in enumerate(argv) if flag == "-c"]
effort = [s.split("=", 1)[1] for s in settings if s.startswith("model_reasoning_effort=")]
tier = [s.split("=", 1)[1].strip('"') for s in settings if s.startswith("service_tier=")]
route = {{
    "model": argv[argv.index("-m") + 1],
    "reasoning_effort": effort[0],
    "service_tier": tier[0],
}}
print(json.dumps({{"type": "thread.started", "thread_id": "t"}}))
print(json.dumps({{"type": "turn.started", **route}}))
usage = {{"input_tokens": 100 + number, "output_tokens": 10 + number}}
print(json.dumps({{"type": "turn.completed", "usage": usage}}))
failing = here / "fail_on"
if failing.exists() and int(failing.read_text()) == number:
    sys.stderr.write("simulated failure\\n")
    sys.exit(1)
answer.write_text(f"FAKE ANSWER {{number}}\\n")
"""
ROUTES = (
    "--stage1-model", "gpt-6-luna", "--stage1-effort", "high", "--stage1-tier", "fast",
    "--stage2-model", "gpt-6.2-sol", "--stage2-effort", "medium", "--stage2-tier", "ultrafast",
)  # fmt: skip


def load_tool():
    assert TOOL.is_file(), f"tools/qa_cp5_retest.py does not exist at {TOOL}"
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        spec = importlib.util.spec_from_file_location("qa_cp5_retest", TOOL)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


@pytest.fixture
def world(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "codex"
    fake.write_text(FAKE_CODEX, encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    frozen = tmp_path / "frozen"
    (frozen / "handoffs").mkdir(parents=True)
    for name in MODULES:
        (frozen / "handoffs" / f"{name}.md").write_text(f"# {name}\nSynthetic {name}.\n")
    (frozen / "method.md").write_text("Synthetic method text.\n")
    (frozen / "sources").mkdir()
    (frozen / "sources" / "a.txt").write_text("synthetic source\n")
    return tmp_path, frozen, bin_dir


def run(tmp_path, frozen, *extra):
    out = tmp_path / "out"
    argv = ["--frozen", str(frozen), "--out", str(out), *ROUTES, "--call-timeout", "60", *extra]
    return load_tool().main(argv), out


def calls(bin_dir):
    path = bin_dir / "calls.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def settings(call):
    argv = call["argv"]
    return [argv[i + 1] for i, flag in enumerate(argv) if flag == "-c"]


def test_ak68_routes_record_and_no_replay(world, monkeypatch):
    tmp_path, frozen, bin_dir = world
    seen = "dev_ledger" in sys.modules or "dev_dispatch" in sys.modules
    ledger = ROOT / ".superpowers/dev.sqlite"
    ledger_before = ledger.stat().st_mtime_ns if ledger.exists() else None

    def forbidden(*args, **kwargs):
        raise AssertionError("the harness must not call a launcher replay function")

    for owner, name in (
        (cpos, "replay_handoffs"),
        (cpos, "run_handoffs"),
        (cpos_launch, "prepare"),
    ):
        monkeypatch.setattr(owner, name, forbidden)
    code, out = run(tmp_path, frozen)
    assert code == 0
    made = calls(bin_dir)
    assert len(made) == 4
    for call in made[:3]:
        assert call["argv"][call["argv"].index("-m") + 1] == "gpt-6-luna"
        assert "model_reasoning_effort=high" in settings(call)
        assert 'service_tier="priority"' in settings(call)
    last = made[3]
    assert last["argv"][last["argv"].index("-m") + 1] == "gpt-6.2-sol"
    assert "model_reasoning_effort=medium" in settings(last)
    assert 'service_tier="ultrafast"' in settings(last)
    first = made[0]["files"]
    assert first["REQUEST.md"].startswith(CP5_AUDIT_TEXT)
    assert "Synthetic method text." in first["REQUEST.md"]
    assert "CP-1.md" in first["REQUEST.md"]
    assert first["CP-1.md"] == (frozen / "handoffs/CP-1.md").read_text()
    assert "method.md" in first
    request = last["files"]["REQUEST.md"]
    assert request.startswith(CP5_HYBRID_BLOCK)
    for name in MODULES:
        assert name in request
    for number in (1, 2, 3):
        assert f"FAKE ANSWER {number}" in request
    rows = [json.loads(x) for x in (out / "retest-record.jsonl").read_text().splitlines()]
    assert [(r["stage"], r["module"]) for r in rows] == [
        (1, "CP-1"), (1, "CP-2"), (1, "CP-2A"), (2, "CP-5"),
    ]  # fmt: skip
    luna = {"model": "gpt-6-luna", "effort": "high", "tier": "fast"}
    sol = {"model": "gpt-6.2-sol", "effort": "medium", "tier": "ultrafast"}
    for row, call, route in zip(rows, made, (luna, luna, luna, sol), strict=True):
        assert row["requested"] == route
        assert row["observed"] == route
        assert row["exit"] == 0
        assert row["tokens_in"] > 100
        assert row["tokens_out"] > 10
        assert row["compacted"] is False
        assert row["wall_seconds"] >= 0
        sha = hashlib.sha256(call["files"]["REQUEST.md"].encode()).hexdigest()
        assert row["prompt_sha256"] == sha
        assert len(row["bundle_sha256"]) == 64
    assert (out / "stage1/CP-2A.md").read_text() == "FAKE ANSWER 3\n"
    assert (out / "stage2/CP-5.md").read_text() == "FAKE ANSWER 4\n"
    assert ("dev_ledger" in sys.modules or "dev_dispatch" in sys.modules) == seen
    assert (ledger.stat().st_mtime_ns if ledger.exists() else None) == ledger_before


@pytest.mark.parametrize("kind", ["symlink", "extra_entry", "extra_module_name"])
def test_ak68_refuses_file_outside_frozen(world, kind):
    tmp_path, frozen, bin_dir = world
    if kind == "symlink":
        secret = tmp_path / "outside.txt"
        secret.write_text("not for Codex\n")
        (frozen / "handoffs/CP-3.md").symlink_to(secret)
    elif kind == "extra_entry":
        (frozen / "notes.txt").write_text("extra\n")
    else:
        (frozen / "handoffs/notes.md").write_text("not a CP module\n")
    code, out = run(tmp_path, frozen)
    assert code != 0
    assert calls(bin_dir) == []
    assert not (out / "stage1").exists() or not any((out / "stage1").iterdir())


def test_ak68_failed_call_writes_no_answer(world):
    tmp_path, frozen, bin_dir = world
    (bin_dir / "fail_on").write_text("2")
    code, out = run(tmp_path, frozen)
    assert code != 0
    assert len(calls(bin_dir)) == 2
    assert (out / "stage1/CP-1.md").read_text() == "FAKE ANSWER 1\n"
    assert not (out / "stage1/CP-2.md").exists()
    assert not (out / "stage1/CP-2A.md").exists()
    assert not (out / "stage2").exists() or not any((out / "stage2").iterdir())
    rows = [json.loads(x) for x in (out / "retest-record.jsonl").read_text().splitlines()]
    assert [(r["stage"], r["module"], r["exit"]) for r in rows] == [
        (1, "CP-1", 0), (1, "CP-2", 1),
    ]  # fmt: skip
