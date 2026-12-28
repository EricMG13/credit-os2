"""Offline regression tests for PR #636 pre-merge findings."""

import hashlib
import json
import os
from pathlib import Path

import pytest
from test_cpos_launch_host import host_argv, launch, offline, snapshot  # noqa: F401
from test_qa_s1d_register_scope import CUT, _copy_scope, _deep_argv

from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_launch_methods import (
    REGISTER_SCOPE,
    active_scope_cuts,
    pinned_scope_cuts,
    register_scope_override,
)


def test_cp2_scorecard_writes_t27_when_scope_has_no_cuts(tmp_path, capsys):
    argv = _deep_argv(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    scope = out / "scope.md"
    _copy_scope(scope, no_cut=True)
    opened = launch([*argv, "--register-scope", str(scope)], capsys)
    assert opened.code == 3, opened.err

    cp2 = (out / "instructions/CP-2.md").read_bytes()
    assert b"which stays unwritten." not in cp2
    assert b"T2.7 Financial Profile Scorecard, which you also write as its own register." in cp2
    assert all(b"T2.7" not in line for line in cp2.splitlines() if line.startswith(CUT))


def test_cp2_scorecard_is_identical_with_the_repository_cuts(tmp_path, capsys):
    argv = _deep_argv(tmp_path)
    assert launch(argv, capsys).code == 3
    default = (tmp_path / "out/instructions/CP-2.md").read_bytes()
    assert b"which stays unwritten." in default

    local = tmp_path / "local"
    local.mkdir()
    scope = local / "scope.md"
    _copy_scope(scope)
    argv[argv.index("--out") + 1] = str(local)
    assert launch([*argv, "--register-scope", str(scope)], capsys).code == 3
    assert (local / "instructions/CP-2.md").read_bytes() == default


@pytest.mark.parametrize(
    "change", ["outside", "wrong_module", "symlink", "symlink_directory", "unplanned", "digest"]
)
def test_host_reopen_refuses_invalid_instruction_pin(tmp_path, capsys, change):
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    initial = launch(argv, capsys)
    assert initial.code == 3, initial.err
    out = tmp_path / "out"
    manifest = out / "workflow.json"
    data = json.loads(manifest.read_bytes())
    module = "CP-1"
    pin = data["instructions"][module]
    instruction = out / pin["path"]
    outside = tmp_path / "outside.md"
    if change in ("outside", "symlink"):
        outside.write_bytes(instruction.read_bytes())
        if change == "outside":
            pin.update(
                path="../outside.md", sha256=hashlib.sha256(outside.read_bytes()).hexdigest()
            )
        else:
            instruction.unlink()
            instruction.symlink_to(outside)
    elif change == "wrong_module":
        pin.update(data["instructions"]["CP-0"])
    elif change == "symlink_directory":
        module = "CP-0"
        directory = instruction.parent
        moved = directory.rename(tmp_path / "moved-instructions")
        directory.symlink_to(moved, target_is_directory=True)
    elif change == "unplanned":
        module = "CP-2"
        extra = out / "instructions/CP-2.md"
        extra.write_bytes(instruction.read_bytes())
        data["instructions"][module] = {**pin, "path": "instructions/CP-2.md"}
    else:
        pin["sha256"] = "0" * 64
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    before = snapshot(out)

    reopened = launch(argv, capsys)
    assert reopened.code == 2, reopened.err
    assert module in reopened.err
    assert snapshot(out) == before


def test_host_reopen_preserves_valid_instruction_pins(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    initial = launch(argv, capsys)
    assert initial.code == 3, initial.err
    out = tmp_path / "out"
    before = snapshot(out)
    reopened = launch(argv, capsys)
    assert reopened.code == 3, reopened.err
    assert "Answer needed: CP-0, attempt 1/3" in reopened.out
    assert snapshot(out) == before


@pytest.mark.parametrize("drop_conversion", [False, True], ids=["pin-only", "pin-and-conversion"])
def test_host_reopen_refuses_missing_planned_pin(tmp_path, capsys, drop_conversion):
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    (tmp_path / "drop" / "notice.html").write_text(
        "<html><body><p>Example Synthetic Group notice of results for the period.</p>"
        "</body></html>",
        encoding="utf-8",
    )
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    out = tmp_path / "out"
    manifest = out / "workflow.json"
    data = json.loads(manifest.read_bytes())
    del data["instructions"]["CP-1"]
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if drop_conversion:
        staged = sorted((out / "source-text").iterdir())
        assert staged, "fixture stages no HTML conversion"
        staged[0].unlink()
    before = snapshot(out)
    reopened = launch(argv, capsys)
    assert reopened.code == 2, (reopened.code, reopened.err[-400:])
    assert "CP-1" in reopened.err
    assert snapshot(out) == before


def test_host_reopen_keeps_altered_valid_pin(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    assert launch(argv, capsys).code == 3
    out = tmp_path / "out"
    manifest = out / "workflow.json"
    data = json.loads(manifest.read_bytes())
    pinned = out / "instructions/CP-1.md"
    altered = pinned.read_bytes() + b"\nLegacy pinned line kept verbatim.\n"
    pinned.write_bytes(altered)
    data["instructions"]["CP-1"]["sha256"] = hashlib.sha256(altered).hexdigest()
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    before = snapshot(out)
    reopened = launch(argv, capsys)
    assert reopened.code == 3, reopened.err
    assert "Answer needed: CP-0, attempt 1/3" in reopened.out
    digest = hashlib.sha256(altered).hexdigest()
    after = snapshot(out)
    assert {k: after[k] for k in before} == before  # nothing held was rewritten
    assert set(after) - set(before) == {f"inputs/{digest}"}  # cpos's retained copy of the pin
    assert (out / "inputs" / digest).read_bytes() == altered


def test_pinned_scope_uses_the_method_section():
    fake_sha, actual_sha = "a" * 64, "b" * 64
    header = f"=== {REGISTER_SCOPE} § CP-2 sha256"
    instructions = (
        f"{header} {fake_sha} ===\n"
        "Register scope in this transport: do not write T2.7. Any figure ...\n\n"
        f"{METHOD_MARK}{header} {actual_sha} ===\n"
        "Register scope in this transport: do not write T2.8. Any figure ...\n"
    )
    assert pinned_scope_cuts("CP-2", instructions.encode()) == (actual_sha, "T2.8")


def test_register_scope_override_accepts_a_relative_run_directory(tmp_path):
    scope = tmp_path / "scope.md"
    sha = _copy_scope(scope, no_cut=True)
    directory = Path(os.path.relpath(tmp_path))
    with register_scope_override(scope, directory, read_bytes=Path.read_bytes):
        assert active_scope_cuts("CP-2") == (f"register-scope-sha256:{sha}", "")
