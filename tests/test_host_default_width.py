"""The CLI selects a width of two for host launches without a width setting."""

import pytest
from test_cpos_launch import launch as model_argv
from test_cpos_launch_host import (  # noqa: F401 -- `offline` is an autouse fixture
    canned,
    host_argv,
    launch,
    offline,
    printed,
    waiting_blocks,
)

from deploy_workflow.owners import cpos, cpos_launch


def test_module_width_accepts_a_caller_default():
    assert cpos_launch.module_width(None, {}, default=cpos.HOST_MODULE_WIDTH) == 2
    assert cpos_launch.module_width(None, {}) == 1


@pytest.fixture
def host_after_cp0(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CREDIT_OS_PARALLEL_MODULES", raising=False)
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--no-library")
    out = tmp_path / "out"
    (cp0,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    cp0.answer.write_text(canned(cp0), encoding="utf-8")
    return argv, out


def test_host_default_prints_two_waiting_requests(host_after_cp0, capsys):
    argv, out = host_after_cp0
    step = launch(argv, capsys)

    waiting_blocks(step, out, ("CP-1", "CP-1A"))
    assert printed(step.out, "Parallel:") == ["up to 2 at once, as asked"]


@pytest.mark.parametrize("setting", ("flag", "environment"))
def test_host_explicit_width_one_prints_one_waiting_request(
    host_after_cp0, capsys, monkeypatch, setting
):
    argv, out = host_after_cp0
    if setting == "flag":
        argv.extend(("--parallel-modules", "1"))
    else:
        monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "1")
    step = launch(argv, capsys)

    waiting_blocks(step, out, ("CP-1",))
    assert printed(step.out, "Parallel:") == []


def test_non_host_launch_resolves_default_width_one(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CREDIT_OS_PARALLEL_MODULES", raising=False)
    resolve_width = cpos_launch.module_width
    widths = []

    def record_width(*args, **kwargs):
        width = resolve_width(*args, **kwargs)
        widths.append(width)
        return width

    monkeypatch.setattr(cpos_launch, "module_width", record_width)
    step = launch(model_argv(tmp_path), capsys)

    assert step.code == 0, step.err
    assert widths == [1]
