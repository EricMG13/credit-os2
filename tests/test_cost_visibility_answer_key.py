"""Answer key AK-C1..C3, C5, C6, C13, C14 (docs/superpowers/specs/2026-12-07-last-items.md
section 6.4, service half): a non-Admin account is shown no cost figure and the service binds the
cap itself. Expected values are the spec's rows. Do not edit them to pass.

Real app, loopback, no provider: ``--local-user`` mode with the account's role flipped in the
account store between requests (the app reads the role on every request)."""

from __future__ import annotations

import copy
import json
import threading
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from signal_app import PAGE, short_folder, start_serving
from test_auth_local_user import _served
from test_run_start_service import answers_for

from deploy_workflow.accounts import store as acct_store
from deploy_workflow.inbox import runs
from deploy_workflow.run_start import submissions

FULL_CAP = "30"
CHANGED = "The run limit changed since this summary. Review the run again."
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


def _draft(server: Any) -> str:
    status, made = _call(server, "POST", "/api/submissions")
    assert status == 200
    sid = str(made["id"])
    uploaded, _ = _call(
        server, "POST", f"/api/submissions/{sid}/files?name=source.txt", b"Revenue was 100."
    )
    assert uploaded == 200
    return sid


def _custom_answers() -> dict[str, Any]:
    answers = answers_for(level="advanced", modules=["CP-4"])
    answers["context"]["run"]["pathway"] = "custom"
    return answers


def _summary(server: Any, sid: str, answers: dict[str, Any], cap: str | None = FULL_CAP) -> Any:
    status, summary = _call(
        server, "POST", f"/api/submissions/{sid}/summary", answers, shown_cap=cap
    )
    assert status == 200 and summary["error"] == "", summary
    return summary


def _records(server: Any) -> list[runs.Record]:
    return runs.load_all(server.scheduler.layout)


# --- AK-C1 ---------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["analyst", "reader"])
def test_ak_c1_context_has_no_caps_for_a_non_admin(app, role) -> None:
    server, accounts = app
    _role(accounts, role)
    status, context = _call(server, "GET", "/connected/context")
    assert status == 200 and "submission_caps_usd" not in context


def test_ak_c1_an_admin_context_keeps_the_caps_as_on_main(app) -> None:
    server, accounts = app
    _role(accounts, "admin")
    _, context = _call(server, "GET", "/connected/context")
    assert context["submission_caps_usd"][LITE] == "20"
    assert context["submission_caps_usd"]["credit_snapshot"] == FULL_CAP
    assert context["submission_caps_usd"]["custom"] == "50"


def test_ak_c1_without_sign_in_the_caps_are_shown_as_today() -> None:
    from react_frontend import make_server

    with short_folder() as name:
        root, web = Path(name) / "root", Path(name) / "web"
        root.mkdir(), web.mkdir(), (web / "index.html").write_text(PAGE, encoding="utf-8")
        with make_server(root, web=web, environ={}) as server:
            thread = start_serving(server, daemon=False)
            try:
                _, context = _call(server, "GET", "/connected/context")
            finally:
                server.shutdown(), thread.join()
    assert context["submission_caps_usd"]["credit_snapshot"] == FULL_CAP


# --- AK-C2, AK-C3 --------------------------------------------------------------------------


def test_ak_c2_a_full_summary_has_no_cap_or_estimate_for_an_analyst(app) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    summary = _summary(server, _draft(server), answers_for(), cap=None)
    assert "cap" not in summary and "estimate" not in summary
    assert summary["modules"] and summary["preset_modules"] and summary["digest"]
    _role(accounts, "admin")
    assert _summary(server, _draft(server), answers_for())["cap"] == FULL_CAP


def test_ak_c3_a_custom_summary_has_no_estimate_or_cap_for_an_analyst(app) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    summary = _summary(server, _draft(server), _custom_answers(), cap=None)
    assert "cap" not in summary and "estimate" not in summary and summary["modules"]
    _role(accounts, "admin")
    admin = _summary(server, _draft(server), _custom_answers(), cap="50")
    assert admin["cap"] == admin["estimate"]["cap"] and admin["estimate"]["rows"]


# --- AK-C5, AK-C6, AK-C13 -----------------------------------------------------------------


def _submit(server: Any, sid: str, answers: dict[str, Any], digest: str, **header: Any) -> Any:
    return _call(
        server,
        "POST",
        f"/api/submissions/{sid}/submit",
        {"answers": answers, "digest": digest},
        **header,
    )


def test_ak_c5_an_analyst_submits_with_no_header_and_the_cap_is_the_pathways(app) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    sid, answers = _draft(server), answers_for()
    summary = _summary(server, sid, answers, cap=None)
    status, reply = _submit(server, sid, answers, summary["digest"])
    assert status == 200 and "cap" not in reply and reply["status"] == "queued"
    assert [record.cap for record in _records(server)] == [FULL_CAP]


def test_a_header_an_analyst_sends_is_ignored(app) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    sid, answers = _draft(server), answers_for()
    summary = _summary(server, sid, answers, cap="1")
    assert _submit(server, sid, answers, summary["digest"], shown_cap="1")[0] == 200
    assert [record.cap for record in _records(server)] == [FULL_CAP]


def test_ak_c6_an_admin_submit_with_no_header_is_refused(app) -> None:
    server, accounts = app
    _role(accounts, "admin")
    sid, answers = _draft(server), answers_for()
    summary = _summary(server, sid, answers)
    status, refused = _submit(server, sid, answers, summary["digest"])
    assert status == 400 and "does not show this pathway's cap of USD 30" in refused["error"]
    assert _records(server) == []
    assert _submit(server, sid, answers, summary["digest"], shown_cap=FULL_CAP)[0] == 200


def _stable(record: runs.Record) -> dict[str, Any]:
    ignored = {"id", "folder", "claimed_at", "submission"}
    return {key: value for key, value in asdict(record).items() if key not in ignored}


def test_ak_c13_an_analyst_run_is_recorded_as_an_admins_of_the_same_summary(app) -> None:
    server, accounts = app
    answers = answers_for()
    _role(accounts, "admin")
    first = _draft(server)
    admin_summary = _summary(server, first, answers)
    assert _submit(server, first, answers, admin_summary["digest"], shown_cap=FULL_CAP)[0] == 200
    _role(accounts, "analyst")
    second = _draft(server)
    analyst_summary = _summary(server, second, answers, cap=None)
    assert _submit(server, second, answers, analyst_summary["digest"])[0] == 200
    admin_run, analyst_run = _records(server)
    assert _stable(admin_run) == _stable(analyst_run)
    drops = server.scheduler.layout.drops
    assert (drops / admin_run.id / "context.json").read_bytes() == (
        drops / analyst_run.id / "context.json"
    ).read_bytes()


def test_a_cap_changed_since_the_summary_refuses_an_analyst_without_a_figure(
    app, monkeypatch
) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    sid, answers = _draft(server), answers_for()
    summary = _summary(server, sid, answers, cap=None)
    changed = {**submissions.PATHWAY_CAP_USD, "credit_snapshot": Decimal(25)}
    monkeypatch.setattr(submissions, "PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.inbox.scheduler.PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.run_start.service.PATHWAY_CAP_USD", changed)
    status, refused = _submit(server, sid, answers, summary["digest"])
    assert (status, refused) == (400, {"error": CHANGED})
    assert _records(server) == []


# --- AK-C14 --------------------------------------------------------------------------------


def test_ak_c14_an_analyst_custom_run_launches_at_the_issued_cap(app, monkeypatch) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    real = submissions._custom_estimate

    def issued_37(prepared: Any) -> tuple[str, dict[str, Any]]:
        _, shown = real(prepared)
        return "37", {**shown, "cap": "37"}

    monkeypatch.setattr(submissions, "_custom_estimate", issued_37)
    sid, answers = _draft(server), _custom_answers()
    summary = _summary(server, sid, answers, cap=None)
    assert "cap" not in summary
    status, reply = _submit(server, sid, answers, summary["digest"])
    assert status == 200 and "cap" not in reply
    assert [record.cap for record in _records(server)] == ["37"]


@pytest.mark.parametrize("role", ["admin", "analyst"])
def test_a_repeated_submit_returns_the_taken_run_for_either_role(app, role) -> None:
    """Probe c-b1a2_resubmit_idempotency: 'Submitting again is safe' holds for an Analyst too."""
    server, accounts = app
    _role(accounts, role)
    shown = FULL_CAP if role == "admin" else None
    sid, answers = _draft(server), answers_for()
    summary = _summary(server, sid, answers, cap=shown)
    first = _submit(server, sid, answers, summary["digest"], shown_cap=shown)
    assert first[0] == 200, first
    again = _submit(server, sid, answers, summary["digest"], shown_cap=shown)
    assert again == first, f"{role}: repeat gave {again}, first gave {first}"
    assert len(_records(server)) == 1


def test_a_concurrent_summary_between_bind_and_record_leaks_no_figure(app, monkeypatch) -> None:
    """Probe c-b1a2_submit_race_leak: the scheduler's changed-cap refusal reaches an Analyst
    figure-free, with the same text as the service's."""
    server, accounts = app
    _role(accounts, "analyst")
    sid, full = _draft(server), answers_for()
    lite = copy.deepcopy(full)
    lite["context"]["run"]["pathway"] = LITE
    summary = _summary(server, sid, full, cap=None)
    real_seal = submissions.seal
    seen: list[object] = []

    def seal_after_a_concurrent_summary(*args: Any, **kwargs: Any) -> Any:
        if not seen:
            out: list[object] = []
            t = threading.Thread(
                target=lambda: out.append(
                    _call(server, "POST", f"/api/submissions/{sid}/summary", lite)
                )
            )
            t.start(), t.join(30)
            seen.append(out)
        return real_seal(*args, **kwargs)

    monkeypatch.setattr(submissions, "seal", seal_after_a_concurrent_summary)
    _, reply = _submit(server, sid, full, summary["digest"])
    assert "USD" not in str(reply), f"Analyst refusal states a figure: {reply}"
    assert CHANGED in str(reply), reply


# --- AK-C4: run detail ---------------------------------------------------------------------

RUN_FIGURES = ("cap", "spent", "settled_spent", "held")


@pytest.fixture
def app_with_run() -> Iterator[tuple[Any, Path]]:
    from deploy_workflow.inbox.layout import Layout
    from deploy_workflow.model.budget import Budget

    with short_folder() as name:
        root, web, accounts = (Path(name) / d for d in ("root", "web", "accounts"))
        root.mkdir(), web.mkdir(), (web / "index.html").write_text(PAGE, encoding="utf-8")
        layout = Layout(root)
        layout.state.mkdir(parents=True, exist_ok=True)
        runs.save(
            layout,
            runs.Record(
                id="ak-c4",
                pathway="credit_snapshot",
                folder="ak-c4",
                status="running",
                claimed_at="2026-12-07T08:00:00Z",
            ),
        )
        live = layout.runs / "ak-c4"
        live.mkdir(parents=True, exist_ok=True)
        budget = Budget(Decimal(20), live / "live")
        budget.reserve("a", Decimal(8), config_id="sol-medium")
        budget.settle("a", Decimal("7.31"))
        budget.reserve("b", Decimal("1.07"), config_id="sol-medium")
        seat = {"gpt-6.1-sol": frozenset({"medium", "high"})}
        with _served(
            root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=seat
        ) as server:
            yield server, accounts


@pytest.mark.parametrize("role", ["analyst", "reader"])
def test_ak_c4_run_detail_has_no_figures_for_a_non_admin(app_with_run, role) -> None:
    server, accounts = app_with_run
    _role(accounts, role)
    status, run = _call(server, "GET", "/connected/activity/ak-c4")
    assert status == 200
    assert not [key for key in RUN_FIGURES if key in run]
    assert {"held_reason", "modules", "events"} <= run.keys()


def test_ak_c4_an_admin_run_detail_keeps_the_figures_as_on_main(app_with_run) -> None:
    server, accounts = app_with_run
    _role(accounts, "admin")
    _, run = _call(server, "GET", "/connected/activity/ak-c4")
    assert (run["spent"], run["settled_spent"], run["held"]) == ("8.38", "7.31", "1.07")
    assert "cap" in run
