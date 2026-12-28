"""Offline answer key for the launcher side of AK-55."""

import hashlib
import json
from pathlib import Path

import pytest
from test_cpos_launch_host import host_argv, launch, offline, snapshot  # noqa: F401

SCOPE = Path(__file__).resolve().parents[1] / "docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md"
CUT = b"Register scope in this transport: do not write"


def _copy_scope(path, *, no_cut=False):
    original = SCOPE.read_bytes()
    if no_cut:
        original = b"\n".join(
            b"Register scope in this transport: no register is cut."
            if line.startswith(CUT)
            else line
            for line in original.split(b"\n")
        )
    path.write_bytes(original)
    return hashlib.sha256(original).hexdigest()


def _deep_argv(tmp_path):
    argv = host_argv(tmp_path, "--no-library")
    context = Path(argv[argv.index("--context") + 1])
    data = json.loads(context.read_bytes())
    data["run"]["pathway"] = "deep_credit_assessment"
    context.write_text(json.dumps(data), encoding="utf-8")
    return argv


@pytest.mark.parametrize("config,live", [("copilot-sol-medium", False), ("host", True)])
def test_ak55_launcher_refuses_provider_options(tmp_path, capsys, config, live):
    argv = host_argv(tmp_path, "--modules", "CP-2", "--no-library")
    argv[argv.index("--config") + 1] = config
    if live:
        argv.append("--live")
    out = tmp_path / "out"
    result = launch([*argv, "--register-scope", str(out / "scope.md")], capsys)
    assert result.code == 2
    assert (
        "--config host calls no provider and does not take --live"
        if live
        else "--register-scope requires --config host"
    ) in result.err
    assert not out.exists()


@pytest.mark.parametrize("via_symlink", [False, True])
def test_ak55_launcher_refuses_a_scope_resolving_outside_out(tmp_path, capsys, via_symlink):
    argv = host_argv(tmp_path, "--modules", "CP-2", "--no-library")
    outside = tmp_path / "scope.md"
    _copy_scope(outside)
    out = tmp_path / "out"
    candidate = outside
    if via_symlink:
        out.mkdir()
        candidate = out / "scope.md"
        candidate.symlink_to(outside)
    before = snapshot(out)
    result = launch([*argv, "--register-scope", str(candidate)], capsys)
    assert result.code == 2
    assert "--register-scope" in result.err and "inside --out" in result.err
    assert snapshot(out) == before


def test_ak55_launcher_builds_and_reopens_a_no_cut_run(tmp_path, capsys):
    argv = _deep_argv(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    scope = out / "local-scope.md"
    sha = _copy_scope(scope, no_cut=True)
    original = SCOPE.read_bytes()
    override = [*argv, "--register-scope", str(scope)]
    result = launch(override, capsys)
    assert result.code == 3, result.err
    instructions = {path.stem: path.read_bytes() for path in (out / "instructions").glob("*.md")}
    assert {"CP-0", "CP-2", "CP-5"} <= instructions.keys()
    assert all(CUT not in text for text in instructions.values())
    assert b"CP-2: T2.7 Financial Profile Scorecard" not in instructions["CP-5"]
    workflow = (out / "workflow.json").read_bytes()
    assert sha in json.dumps(json.loads(workflow))
    assert SCOPE.read_bytes() == original

    assert launch(argv, capsys).code == 3
    assert (out / "workflow.json").read_bytes() == workflow
    _copy_scope(scope)
    before = snapshot(out)
    refused = launch(override, capsys)
    assert refused.code == 2
    assert "--register-scope" in refused.err
    assert snapshot(out) == before


def test_ak55_repository_scope_and_identical_local_file_build_identical_instructions(
    tmp_path, capsys
):
    argv = _deep_argv(tmp_path)
    assert launch(argv, capsys).code == 3
    out = tmp_path / "out"
    default = snapshot(out / "instructions")
    assert CUT in (out / "instructions" / "CP-2.md").read_bytes()

    local = tmp_path / "local-run"
    local.mkdir()
    copy = local / SCOPE.name
    _copy_scope(copy)
    argv[argv.index("--out") + 1] = str(local)
    result = launch([*argv, "--register-scope", str(copy)], capsys)
    assert result.code == 3, result.err
    assert snapshot(local / "instructions") == default
