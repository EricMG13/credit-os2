"""Answer key AK-C17..C19 (docs/superpowers/specs/2026-12-07-last-items.md 6.4, service half):
the context reply carries each pathway's typical time and depth. Expected values are the
spec's rows. Do not edit them to pass.

Real app, loopback, no provider: ``--local-user`` mode with the account's role flipped in the
account store between requests (the app reads the role on every request)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from signal_app import PAGE, short_folder
from test_auth_local_user import _served

from deploy_vii.contracts import PATHWAY_MODULES
from deploy_workflow.accounts import store as acct_store
from deploy_workflow.inbox import runs

LITE = "lite_credit_assessment"


@pytest.fixture
def app() -> Iterator[tuple[Any, Path]]:
    with short_folder() as name:
        root, web, accounts = (Path(name) / d for d in ("root", "web", "accounts"))
        root.mkdir(), web.mkdir(), (web / "index.html").write_text(PAGE, encoding="utf-8")
        seat = {"gpt-6.1-sol": frozenset({"medium", "high"})}
        with _served(
            root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=seat
        ) as server:
            yield server, accounts


def _role(accounts: Path, role: str) -> None:
    with closing(acct_store.open_db(accounts)) as db:
        acct_store.set_profile_type(db, 1, role)


def _call(
    server: Any,
    method: str,
    path: str,
    body: Any = None,
    *,
    shown_cap: str | None = None,
) -> tuple[int, Any]:
    port = server.server_address[1]
    headers = {"Host": f"127.0.0.1:{port}"}
    if method != "GET":
        headers["Origin"] = f"http://127.0.0.1:{port}"
    data = body  # bytes go as sent (a file); anything else as JSON
    if body is not None and not isinstance(body, bytes):
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if shown_cap is not None:
        headers["X-Shown-Cap"] = shown_cap
    with closing(HTTPConnection("127.0.0.1", port, timeout=20)) as connection:
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse()
        text = response.read()
        return response.status, json.loads(text) if text else None


# --- AK-C17, AK-C18, AK-C19 (service half) -------------------------------------------------


def _finish(
    server: Any, durations: list[int], status: runs.Status = "finished", **fields: Any
) -> None:
    layout = server.scheduler.layout
    layout.state.mkdir(parents=True, exist_ok=True)
    for minutes in durations:
        stamp = len(list(layout.state.glob("*.json")))
        record = runs.Record(
            f"run-{stamp:03d}", LITE, f"run-{stamp:03d}", status, "2026-12-01T09:00:00+00:00"
        )
        end = f"2026-12-01T{9 + (minutes // 60):02d}:{minutes % 60:02d}:00+00:00"
        runs.save(
            layout,
            replace(
                record,
                started_at="2026-12-01T09:00:00+00:00",
                ended_at=end,
                **fields,
            ),
        )


def _finish_seconds(server: Any, seconds: int, count: int) -> None:
    layout = server.scheduler.layout
    layout.state.mkdir(parents=True, exist_ok=True)
    for _ in range(count):
        stamp = len(list(layout.state.glob("*.json")))
        record = runs.Record(
            f"run-{stamp:03d}",
            LITE,
            f"run-{stamp:03d}",
            "finished",
            "2026-12-01T09:00:00+00:00",
            started_at="2026-12-01T09:00:00+00:00",
            ended_at=f"2026-12-01T09:00:{seconds:02d}+00:00",
        )
        runs.save(layout, record)


def _lite(server: Any) -> dict[str, Any]:
    _, context = _call(server, "GET", "/connected/context")
    return context["pathway_profiles"][LITE]


def test_ak_c17_the_typical_time_is_the_median_of_five_finished_runs(app) -> None:
    server, accounts = app
    _finish(server, [20, 22, 25, 30, 41])
    _finish(server, [90], "capped")
    _finish(server, [90], "failed")
    _role(accounts, "analyst")
    analyst = _lite(server)
    assert analyst["typical_minutes"] == 25
    assert set(analyst) == {"typical_minutes", "depth"}
    _role(accounts, "admin")
    assert _lite(server)["typical_minutes"] == 25


def test_ak_c18_four_finished_runs_give_no_time(app) -> None:
    server, accounts = app
    _finish(server, [20, 22, 25, 30])
    _finish(server, [90], "capped")
    _role(accounts, "analyst")
    assert _lite(server)["typical_minutes"] is None


def test_resumed_runs_do_not_count_toward_the_median_d443(app) -> None:
    server, accounts = app
    _finish(server, [20, 22, 25, 30, 41])
    _finish(server, [3], resumed_from="run-000")
    _role(accounts, "analyst")
    assert _lite(server)["typical_minutes"] == 25


def test_a_narrowed_module_selection_does_not_count_d443(app) -> None:
    server, accounts = app
    _finish(server, [20, 22, 25, 30, 41])
    _finish(server, [3], modules=("CP-0", "CP-1"))
    _finish(server, [3], modules=("CP-0",), preset_modules=("CP-0", "CP-1"))
    _role(accounts, "analyst")
    assert _lite(server)["typical_minutes"] == 25


def test_whole_runs_recorded_with_their_modules_count_d443(app) -> None:
    server, accounts = app
    whole = tuple(PATHWAY_MODULES[LITE])
    without_forecast = tuple(m for m in whole if m != "CP-MODEL")
    _finish(server, [20, 22], modules=whole)
    _finish(server, [25], modules=without_forecast)
    _finish(server, [30], modules=("CP-0",), preset_modules=("CP-0",))
    _finish(server, [41], modules=whole[:2], preset_modules=tuple(reversed(whole[:2])))
    _role(accounts, "analyst")
    assert _lite(server)["typical_minutes"] == 25


def test_four_whole_runs_and_a_resumed_run_give_no_time_d443(app) -> None:
    server, accounts = app
    _finish(server, [20, 22, 25, 30])
    _finish(server, [3], resumed_from="run-000")
    _role(accounts, "analyst")
    assert _lite(server)["typical_minutes"] is None


def test_a_sub_minute_median_gives_no_time_but_keeps_depth(app) -> None:
    server, accounts = app
    _finish_seconds(server, 10, 5)
    _role(accounts, "analyst")
    profile = _lite(server)
    assert profile["typical_minutes"] is None
    assert 1 <= profile["depth"] <= 5


def test_ak_c19_depth_levels_follow_the_module_counts() -> None:
    from react_frontend.pathway_profile import depth

    counts = [4, 9, 9, 20, 24]
    assert [depth(count, counts) for count in counts] == [1, 2, 2, 4, 5]
    assert depth(12, counts) == 4  # Custom with 12 selected modules: fewer = 3


def test_the_offered_pathways_all_carry_a_depth(app) -> None:
    server, _ = app
    _, context = _call(server, "GET", "/connected/context")
    profiles = context["pathway_profiles"]
    assert LITE in profiles and "custom" not in profiles and "short_snapshot" not in profiles
    assert all(1 <= p["depth"] <= 5 for p in profiles.values())
