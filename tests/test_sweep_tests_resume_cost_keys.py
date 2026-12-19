"""TESTS-Q-024: resume preview carries no cost keys."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from signal_app import PAGE, short_folder, start_serving
from test_auth_local_user import _served
from test_cost_visibility_answer_key import _call, _role
from test_no_ui_prices_answer_key import _SEAT, _fake_copilot
from test_run_fault_resume import _make_stopped_run

import react_frontend

pytest_plugins = ["test_cost_visibility_answer_key"]


# TESTS-Q-024: no price, cap or spending figure in any UI (2026-12-16 design grill ruling).
_SIX = ("cap_ceiling", "previous_cap", "hold", "estimated_remaining", "previous_spent",
        "previous_unsettled")  # fmt: skip


def _all_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _all_keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _all_keys(v)}
    return set()


@pytest.mark.parametrize("mode", ["admin", "analyst", "sign-in-off"])
def test_resume_preview_has_none_of_the_six_cost_keys(monkeypatch, mode: str) -> None:
    _fake_copilot(monkeypatch)
    with short_folder() as name:
        root, web, accounts, stage = (Path(name) / d for d in ("root", "web", "accounts", "stage"))
        root.mkdir(), web.mkdir(), stage.mkdir()
        sched, old = _make_stopped_run(root, stage, monkeypatch, fail_on="CP-1")
        with closing(sched):
            pass
        (web / "index.html").write_text(PAGE, encoding="utf-8")
        if mode == "sign-in-off":
            server_cm = react_frontend.make_server(root, web=web, copilot_models=_SEAT, environ={})
        else:
            server_cm = _served(
                root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=_SEAT
            )
        with server_cm as server:
            if mode != "sign-in-off":
                _role(accounts, mode)
            if mode == "sign-in-off":
                thread = start_serving(server, daemon=False)
            try:
                status, preview = _call(server, "GET", f"/api/runs/{old.id}/resume")
            finally:
                if mode == "sign-in-off":
                    server.shutdown()
                    thread.join()
        assert status == 200
        assert isinstance(preview["remaining_modules"], list) and preview["remaining_modules"]
        assert preview["digest"]
        assert not set(_SIX) & _all_keys(preview)
        assert not {"cap", "estimate", "spent", "held", "cap_usd"} & _all_keys(preview)
