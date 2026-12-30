"""AK-68 extras: temp bundles removed, bundle digest and stage-1 prompts stable across arms."""

import ast
import hashlib
import json
import shutil
import subprocess
import tempfile

import pytest
from test_qa_s9b_retest import FAKE_CODEX, ROUTES, TOOL, calls, load_tool, run
from test_qa_s9b_retest import world as retest_world

world = retest_world


def _records(out):
    return [json.loads(x) for x in (out / "retest-record.jsonl").read_text().splitlines()]


def test_temp_bundles_are_removed(world, monkeypatch):
    tmp_path, frozen, _ = world
    root = tmp_path / "scratch"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    code, _ = run(tmp_path, frozen)
    assert code == 0
    assert list(root.iterdir()) == []


def test_failed_call_still_removes_bundle(world, monkeypatch):
    tmp_path, frozen, bin_dir = world
    root = tmp_path / "scratch"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    (bin_dir / "fail_on").write_text("1")
    code, _ = run(tmp_path, frozen)
    assert code != 0
    assert list(root.iterdir()) == []


def test_digests_stable_across_runs_and_route_arms(world):
    tmp_path, frozen, bin_dir = world
    code, out = run(tmp_path, frozen)
    assert code == 0
    first = _records(out)
    other = tmp_path / "second"
    other.mkdir()
    swapped = ["--stage1-model", "gpt-6.2-sol", "--stage1-effort", "medium"]
    argv = ["--frozen", str(frozen), "--out", str(other / "out"), *swapped]
    argv += ["--stage1-tier", "ultrafast", "--stage2-model", "gpt-6-luna"]
    argv += ["--stage2-effort", "high", "--stage2-tier", "fast", "--call-timeout", "60"]
    assert load_tool().main(argv) == 0
    second = _records(other / "out")
    for a, b in zip(first[:3], second[:3], strict=True):
        assert a["bundle_sha256"] == b["bundle_sha256"]
        assert a["prompt_sha256"] == b["prompt_sha256"]
    assert first[0]["bundle_sha256"] != first[1]["bundle_sha256"]
    assert len(calls(bin_dir)) == 8
    assert first[-1]["prompt_sha256"] != second[-1]["prompt_sha256"]
    assert first[-1]["bundle_sha256"] != second[-1]["bundle_sha256"]
    assert first[-1]["template_sha256"] == second[-1]["template_sha256"]
    stage2_text = calls(bin_dir)[3]["files"]["REQUEST.md"].split("\n\nStage-1 answer for ", 1)[0]
    assert first[-1]["template_sha256"] == hashlib.sha256(stage2_text.encode()).hexdigest()
    frozen_bytes = b"".join(
        path.encode() + b"\0" + (frozen / path).read_bytes() + b"\0"
        for path in (
            "handoffs/CP-1.md",
            "handoffs/CP-2.md",
            "handoffs/CP-2A.md",
            "method.md",
            "sources/a.txt",
        )
    )
    for arm in (first, second):
        assert {row["frozen_sha256"] for row in arm} == {hashlib.sha256(frozen_bytes).hexdigest()}
        for row in arm[:3]:
            assert row["template_sha256"] == row["prompt_sha256"]


@pytest.mark.parametrize("retry_truncates", [False, True])
def test_stage2_truncated_read_retries_once(world, retry_truncates):
    tmp_path, frozen, bin_dir = world
    for number in range(3, 18):
        (frozen / "handoffs" / f"CP-{number}.md").write_text("Fiscal 2025 cash was 12.\n")
    extra = f"""
if number == 19 or (number == 20 and {retry_truncates}):
    item = dict(id="read", type="command_execution", command="cat REQUEST.p*.md",
                aggregated_output="".join(v for k, v in sorted(files.items())
                                          if k.startswith("REQUEST.p")))
    print(json.dumps(dict(type="item.completed", item=item)))
else:
    answer.write_text("Fiscal 2025 cash was 12. " * 28)
"""
    (bin_dir / "codex").write_text(FAKE_CODEX + extra)
    code, out = run(tmp_path, frozen)
    assert code == 0
    made = calls(bin_dir)
    rows = _records(out)
    assert len(made) == len(rows) == 20
    first, retry = rows[-2:]
    assert [row["retry"] for row in rows] == [False] * 19 + [True]
    assert [row["truncated_unresolved"] for row in rows] == [False] * 19 + [retry_truncates]
    assert first["error"].startswith("TruncatedRead:")
    assert first["truncated_outputs"] == 1
    assert retry["error"] is None
    assert retry["truncated_outputs"] == int(retry_truncates)
    for key in ("prompt_sha256", "bundle_sha256", "frozen_sha256", "template_sha256"):
        assert first[key] == retry[key]
    assert made[-2]["files"] == made[-1]["files"]
    assert (
        made[-2]["argv"][made[-2]["argv"].index("-C") + 1]
        != (made[-1]["argv"][made[-1]["argv"].index("-C") + 1])
    )
    assert {path.name for path in (out / "events").glob("stage2-CP-5*.events.jsonl")} == {
        "stage2-CP-5.events.jsonl",
        "stage2-CP-5.retry.events.jsonl",
    }
    expected = "FAKE ANSWER 20\n" if retry_truncates else "Fiscal 2025 cash was 12. " * 28
    assert (out / "stage2/CP-5.md").read_text() == expected


def test_event_type_error_recorded_without_retry(world):
    tmp_path, frozen, bin_dir = world
    extra = '\nprint(json.dumps(dict(type="turn.completed", usage=None)))\n'
    (bin_dir / "codex").write_text(FAKE_CODEX + extra)
    code, out = run(tmp_path, frozen)
    assert code == 1
    assert len(calls(bin_dir)) == 1
    (row,) = _records(out)
    assert row["error"] == "TypeError: completed Codex turn has no token usage"
    assert row["retry"] is False
    assert not list((out / "stage1").iterdir())


def test_unexpected_call_failure_still_has_record(world, monkeypatch):
    tmp_path, frozen, _ = world

    def failed(*args, **kwargs):
        raise RuntimeError("unexpected failure")

    tool = load_tool()
    monkeypatch.setattr(tool, "call_codex", failed)
    out = tmp_path / "out"
    with pytest.raises(RuntimeError, match="unexpected failure"):
        tool.main(["--frozen", str(frozen), "--out", str(out), *ROUTES])
    (row,) = _records(out)
    assert row["error"] == "RuntimeError: unexpected failure"
    assert not list((out / "stage1").iterdir())


def test_retest_does_not_import_subprocess():
    imports = [
        node for node in ast.walk(ast.parse(TOOL.read_text())) if isinstance(node, ast.Import)
    ]
    assert all(alias.name != "subprocess" for node in imports for alias in node.names)
    assert not any(
        isinstance(node, ast.ImportFrom) and node.module == "subprocess"
        for node in ast.walk(ast.parse(TOOL.read_text()))
    )


def test_timeout_stops_and_records_type_without_answer(world, monkeypatch):
    tmp_path, frozen, _ = world
    out = tmp_path / "out"
    tool = load_tool()

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("codex", 1)

    monkeypatch.setattr(tool, "call_codex", timeout)
    try:
        code = tool.main(["--frozen", str(frozen), "--out", str(out), *ROUTES])
    except subprocess.TimeoutExpired:
        code = 1
    assert code != 0
    (row,) = _records(out)
    assert row["error"].startswith("TimeoutExpired:")
    assert row["retry"] is False
    assert not list((out / "stage1").iterdir())


@pytest.mark.parametrize(
    "kind", ["nested", "aliased", "case_alias", "contains", "existing", "dangling"]
)
def test_refuses_overlapping_or_existing_output(world, kind, capsys):
    tmp_path, frozen, bin_dir = world
    out = frozen / "sources" / "arm1"
    if kind == "aliased":
        alias = tmp_path / "alias"
        alias.symlink_to(frozen / "sources", target_is_directory=True)
        out = alias / "arm1"
    elif kind == "case_alias":
        alias = frozen.with_name(frozen.name.upper())
        if not alias.exists():
            pytest.skip("test requires a case-insensitive filesystem")
        out = alias / "sources" / "arm1"
    elif kind == "contains":
        out = tmp_path
    elif kind == "existing":
        out = tmp_path / "existing"
        out.mkdir()
    elif kind == "dangling":
        out = tmp_path / "dangling"
        out.symlink_to(tmp_path / "missing", target_is_directory=True)
    before = sorted(tmp_path.rglob("*"))
    code, _ = run(tmp_path, frozen, "--out", str(out))
    assert code == 2
    assert "refused:" in capsys.readouterr().err
    assert sorted(tmp_path.rglob("*")) == before
    assert calls(bin_dir) == []


def test_refuses_frozen_folder_without_handoffs(world, capsys):
    tmp_path, frozen, bin_dir = world
    shutil.rmtree(frozen / "handoffs")
    code, out = run(tmp_path, frozen)
    assert code == 2
    assert "holds no handoffs" in capsys.readouterr().err
    assert calls(bin_dir) == []
    assert not out.exists()


def test_bundle_copy_error_removes_scratch(world, monkeypatch):
    tmp_path, frozen, bin_dir = world
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))

    def failed_copy(*args, **kwargs):
        raise OSError("copy failed")

    monkeypatch.setattr(shutil, "copyfile", failed_copy)
    try:
        code, _ = run(tmp_path, frozen)
        assert code == 1
    except OSError as error:
        assert str(error) == "copy failed"
    assert calls(bin_dir) == []
    assert list(scratch.iterdir()) == []


def test_record_keeps_boundary_telemetry(world, monkeypatch):
    tmp_path, frozen, _ = world
    out = tmp_path / "out"
    tool = load_tool()

    def blocked(route, bundle, events, telemetry, options=None):
        telemetry.blocked_read = ["denied.txt"]
        telemetry.outside_path_suspects = ["outside.txt"]
        telemetry.unaudited_commands = ["unverifiable command"]
        telemetry.events_file = events.name
        raise ValueError("blocked read")

    monkeypatch.setattr(tool, "call_codex", blocked)
    assert tool.main(["--frozen", str(frozen), "--out", str(out), *ROUTES]) == 1
    (row,) = _records(out)
    assert row["blocked_read"] == ["denied.txt"]
    assert row["outside_path_suspects"] == ["outside.txt"]
    assert row["unaudited_commands"] == ["unverifiable command"]
    assert row["unaudited_count"] == 1
    assert row["events_file"] == "stage1-CP-1.events.jsonl"


def test_unaudited_command_in_codex_events_is_recorded(world):
    tmp_path, frozen, bin_dir = world
    command = "wc -c CP-{1,2}.md | sort -nr | head -10"
    extra = f"""
if number == 1:
    item = dict(id="read", type="command_execution", command={command!r},
                aggregated_output="25 CP-1.md")
    print(json.dumps(dict(type="item.completed", item=item)))
"""
    (bin_dir / "codex").write_text(FAKE_CODEX + extra)

    code, out = run(tmp_path, frozen)

    assert code == 0
    first, *rest = _records(out)
    assert first["unaudited_commands"] == [command]
    assert first["unaudited_count"] == 1
    assert all(row["unaudited_commands"] == [] and row["unaudited_count"] == 0 for row in rest)


@pytest.mark.parametrize("change", ["source_contents", "extra_directory"])
def test_frozen_change_stops_before_next_call(world, capsys, change):
    tmp_path, frozen, bin_dir = world
    sources = frozen / "sources"
    extra = f"""
if number == 1:
    sources = Path({str(sources)!r})
    if {change!r} == "source_contents":
        (sources / "a.txt").write_text("changed source\\n")
    else:
        (sources / "unexpected").mkdir()
"""
    (bin_dir / "codex").write_text(FAKE_CODEX + extra)

    code, out = run(tmp_path, frozen)

    assert len(calls(bin_dir)) == 1
    assert code == 1
    assert "frozen folder changed during the run" in capsys.readouterr().err
    assert sorted(path.name for path in (out / "stage1").iterdir()) == ["CP-1.md"]
    assert not list((out / "stage2").iterdir())
    (row,) = _records(out)
    assert row["module"] == "CP-1"
