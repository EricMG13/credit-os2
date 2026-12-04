"""Audit S2.4: the --max-turns bound (E-RN-08); the unreadable-record log line (S2.3 ride-along)."""

import logging

import pytest

from deploy_workflow import http_base
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.owners.cpos_launch import main
from react_frontend.run_activity import reply
from tests.test_cpos_launch import context_file, issuer_folder

_MESSAGE = "--max-turns must be a whole number from 1 to 64"


def _argv(tmp_path, turns):
    return [
        *("--context", str(context_file(tmp_path)), "--sources", str(issuer_folder(tmp_path))),
        *("--config", "sol-medium", "--cap", "15", "--out", str(tmp_path / "out")),
        *("--max-turns", str(turns)),
    ]


@pytest.mark.parametrize("turns", [0, -1, 65, 1000])
def test_max_turns_outside_one_to_sixty_four_exits_2_before_any_run_folder(tmp_path, capsys, turns):
    assert main(_argv(tmp_path, turns)) == 2
    assert _MESSAGE in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("turns", [1, 64])
def test_max_turns_bounds_are_accepted(tmp_path, capsys, turns):
    assert main(_argv(tmp_path, turns)) == 0
    assert _MESSAGE not in capsys.readouterr().err
    assert (tmp_path / "out").exists()


def test_second_read_success_logs_no_invented_exception_class(tmp_path, monkeypatch, caplog):
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    (layout.state / "x.json").write_text("{not json")
    monkeypatch.setattr(runs, "_load", lambda path: object())  # the re-read succeeds
    monkeypatch.setattr(runs, "load_readable", lambda _l: ([], {"x.json"}))
    with caplog.at_level(logging.ERROR), pytest.raises(http_base.Reply):
        reply(layout, "x")
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "ValueError" not in text
    assert "readable on re-read" in text
