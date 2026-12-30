"""Answer key AK-DG9: no-UI-prices backend gate across Admin, Analyst, Reader, and sign-in-off.

Verifies zero UI cost figures leave any connected, snapshot, activity, start, summary, resume,
or refusal response while backend cap binding, _bind_cap authz, and audit files stay intact."""

from __future__ import annotations

import json
import re
import sys
from contextlib import closing
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from inbox_fixtures import FAKE, KEY, layout, pass_launcher_plans, pump, settings, status
from signal_app import PAGE, short_folder, start_serving
from test_auth_local_user import _served
from test_cost_visibility_answer_key import (
    CHANGED,
    FULL_CAP,
    _call,
    _custom_answers,
    _draft,
    _records,
    _role,
    _submit,
    _summary,
)
from test_run_fault_resume import _make_stopped_run, _upload_and_submit, _write_test_launcher
from test_run_start_service import answers_for

import react_frontend
from deploy_workflow.accounts.cost_visibility import COST_KEYS
from deploy_workflow.inbox import activity, runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model.budget import Budget
from deploy_workflow.owners import cpos_launch
from deploy_workflow.run_start import submissions

pytest_plugins = ["test_cost_visibility_answer_key"]

_SEAT = {"gpt-6.1-sol": frozenset({"medium", "high"})}
_CAP_ERR = (
    "could not be started: run ak-c4: cap '999' is not an amount above zero "
    "and at most the credit_snapshot cap USD 30"
)
_LIMIT_ERR = "This run's limit configuration changed and needs review."


def _assert_no_cost_keys(value: Any, *, top_ignore: frozenset[str] = frozenset()) -> None:
    if isinstance(value, dict):
        leaked = sorted((set(value) - top_ignore) & COST_KEYS)
        assert not leaked, f"cost keys leaked to UI payload: {leaked}"
        for nested in value.values():
            _assert_no_cost_keys(nested)
    elif isinstance(value, list):
        for item in value:
            _assert_no_cost_keys(item)


def _get_bytes(server: Any, path: str) -> tuple[int, bytes, str]:
    port = server.server_address[1]
    with closing(HTTPConnection("127.0.0.1", port, timeout=20)) as conn:
        conn.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
        resp = conn.getresponse()
        return resp.status, resp.read(), resp.getheader("Cache-Control", "")


def _fake_copilot(monkeypatch: pytest.MonkeyPatch) -> None:
    pass_launcher_plans(monkeypatch)
    monkeypatch.setenv(KEY, "test-key-not-real")
    monkeypatch.setenv("COPILOT_CLI_PATH", FAKE)


def _seed_snapshot_and_activity(server: Any) -> tuple[Path, Path]:
    lay, ts = server.scheduler.layout, "2026-12-07T08:00:00Z"
    seed = (
        ("ak-c4", "running", _CAP_ERR),
        ("prov-1", "failed", "stopped: provider"),
        ("snap-1", "finished", ""),
    )
    for run_id, st, reason in seed:
        runs.save(lay, runs.Record(run_id, "credit_snapshot", run_id, st, ts, reason=reason))
    live = lay.runs / "ak-c4"
    live.mkdir(parents=True, exist_ok=True)
    Budget(Decimal(20), live / "live").reserve("a", Decimal(4), config_id="sol-medium")
    lib_dir = lay.engine / "library"
    lib_dir.mkdir(exist_ok=True)
    calls = [{"module": "CP-0", "settled_usd": "1.25", "http_status": 200}]
    snap_entry = {
        "folder": "snap-1",
        "pathway": "credit_snapshot",
        "evidence": {"record": {"cap": "30", "calls": calls}},
    }
    snap_data = {
        "catalogue": {"real": [{"id": "snap-1", "name": "Demo", "date": "2026-12-07"}]},
        "workspace": {"runs": {"snap-1": snap_entry}},
        "activity": {},
        "chips": {},
    }
    data_js = lib_dir / "data.js"
    data_js.write_text(f"window.CREDIT_OS_DATA={json.dumps(snap_data)};\n", encoding="utf-8")
    run_row = {"id": "ak-c4", "cap": "30", "spent": "1.25", "held": "1.00", "reason": _CAP_ERR}
    activity.write(
        lay,
        {
            "updated": "",
            "held": "Waiting for a Copilot seat.",
            "cap": "30",
            "spent": "1.25",
            "runs": [run_row],
        },
    )
    return data_js, lay.engine / "activity.js"


@pytest.mark.parametrize("role", ["admin", "analyst", "reader"])
def test_ak_dg9_context_activity_snapshot_and_js_hide_costs(app, role) -> None:
    server, accounts = app
    data_js, act_js = _seed_snapshot_and_activity(server)
    _role(accounts, role)
    for path in (
        "/connected/context",
        "/connected/activity",
        "/connected/activity/ak-c4",
        "/api/runs/ak-c4",
    ):
        st, body = _call(server, "GET", path)
        assert st == 200
        ignore = frozenset({"held"}) if path == "/connected/activity" else frozenset()
        _assert_no_cost_keys(body, top_ignore=ignore)
        assert "999" not in json.dumps(body) and "USD" not in json.dumps(body)
    st_p, body_p = _call(server, "GET", "/connected/activity/prov-1")
    assert st_p == 200 and "model provider call" in body_p["reason"]
    st_snap, snap = _call(server, "GET", "/connected/snapshot")
    assert st_snap == 200
    rec = snap["workspace"]["runs"]["snap-1"]["evidence"]["record"]
    assert "cap" not in rec and rec["calls"] == [{"module": "CP-0", "http_status": 200}]
    assert '"settled_usd": "1.25"' in data_js.read_text(encoding="utf-8")

    st_js, raw_js, cache = _get_bytes(server, "/activity.js")
    assert (st_js, cache) == (200, "no-store")
    text_js = raw_js.decode("utf-8")
    assert text_js.startswith("window.RUN_ACTIVITY=")
    act_payload, _ = json.JSONDecoder().raw_decode(text_js, len("window.RUN_ACTIVITY="))
    assert act_payload["held"] == "Waiting for a Copilot seat."
    _assert_no_cost_keys(act_payload, top_ignore=frozenset({"held"}))
    assert "999" not in text_js and "USD" not in text_js
    assert act_payload["runs"][0]["reason"] == _LIMIT_ERR
    assert '"cap": "30"' in act_js.read_text(encoding="utf-8")

    expected_fallback = (200, b'window.RUN_ACTIVITY={"runs":[]};\n', "no-store")
    for bad_js in (
        'window.RUN_ACTIVITY={"runs":[],"bad":NaN};\n',
        'window.RUN_ACTIVITY={"runs":[],"x":' + "[" * 1200 + "]" * 1200 + "};\n",
        'window.RUN_ACTIVITY={"runs":[]};alert(1);\n',
        "window.ACTIVITY = {};\n",
    ):
        act_js.write_text(bad_js, encoding="utf-8")
        assert _get_bytes(server, "/activity.js") == expected_fallback


def test_ak_dg9_sign_in_off_hides_costs_and_binds_cap() -> None:
    with short_folder() as name:
        root, web = Path(name) / "root", Path(name) / "web"
        root.mkdir(), web.mkdir(), (web / "index.html").write_text(PAGE, encoding="utf-8")
        lay = Layout(root)
        lay.state.mkdir(parents=True, exist_ok=True)
        runs.save(
            lay,
            runs.Record(
                id="off-run",
                pathway="credit_snapshot",
                folder="off-run",
                status="running",
                claimed_at="2026-12-07T08:00:00Z",
            ),
        )
        Budget(Decimal(20), lay.runs / "off-run" / "live").reserve(
            "a", Decimal(4), config_id="sol-medium"
        )
        with react_frontend.make_server(root, web=web, copilot_models=_SEAT, environ={}) as server:
            thread = start_serving(server, daemon=False)
            try:
                for p in ("/connected/context", "/connected/activity/off-run", "/api/runs/off-run"):
                    st, body = _call(server, "GET", p)
                    assert st == 200
                    _assert_no_cost_keys(body)
                sid, answers = _draft(server), answers_for()
                summary = _summary(server, sid, answers, cap="1")
                _assert_no_cost_keys(summary)
                st_sub, reply = _submit(server, sid, answers, summary["digest"], shown_cap="1")
                assert st_sub == 200
                _assert_no_cost_keys(reply)
                assert [r.cap for r in _records(server) if r.id != "off-run"] == [FULL_CAP]
            finally:
                server.shutdown(), thread.join()


@pytest.mark.parametrize("role", ["admin", "analyst"])
def test_ak_dg9_summary_submit_bind_cap_and_authz_before_cap_probe(app, role, monkeypatch) -> None:
    server, accounts = app
    _role(accounts, role)
    sid, answers = _draft(server), answers_for()
    summary = _summary(server, sid, answers, cap="1")
    _assert_no_cost_keys(summary)
    _assert_no_cost_keys(_summary(server, _draft(server), _custom_answers(), cap="1"))

    st_sub, reply = _submit(server, sid, answers, summary["digest"], shown_cap="1")
    assert st_sub == 200
    _assert_no_cost_keys(reply)
    assert [r.cap for r in _records(server)] == [FULL_CAP]

    other_sid = submissions.new(server.scheduler.layout, submissions.RunActor(99, "Other U"))
    assert _submit(server, other_sid, answers, "fake-digest")[0] == 403
    bad_answers = answers_for()
    bad_answers["context"]["run"]["pathway"] = []
    open_sid = _draft(server)
    assert _submit(server, open_sid, bad_answers, "bad-digest")[0] == 400
    for q_name in ("USD%20500m%20Term%20Loan.pdf", "Interest%20Rate%20Cap%20of%205%25.pdf"):
        url = f"/api/submissions/{open_sid}/files?name={q_name}"
        st_del, err_del = _call(server, "DELETE", url)
        assert st_del == 400 and err_del["error"].endswith("is not stored")

    sid_changed = _draft(server)
    pre_change = _summary(server, sid_changed, answers, cap=None)
    changed = {**submissions.PATHWAY_CAP_USD, "credit_snapshot": Decimal(25)}
    monkeypatch.setattr(submissions, "PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.inbox.scheduler.PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.run_start.service.PATHWAY_CAP_USD", changed)
    st_err, refused = _submit(server, sid_changed, answers, pre_change["digest"])
    assert (st_err, refused) == (400, {"error": CHANGED}) and "USD" not in str(refused)


def test_ak_dg9_reader_forbidden_on_write_and_resume_routes(app) -> None:
    server, accounts = app
    _role(accounts, "reader")
    assert _call(server, "POST", "/api/submissions")[0] == 403
    assert _call(server, "GET", "/api/runs/r1/resume")[0] == 403
    assert _call(server, "POST", "/api/runs/r1/resume", {"approved": True})[0] == 403


@pytest.mark.parametrize("role", ["admin", "analyst"])
def test_ak_dg9_resume_hides_costs_without_header_and_ignores_spoof(monkeypatch, role) -> None:
    _fake_copilot(monkeypatch)
    with short_folder() as name:
        root, web, accounts, stage = (Path(name) / d for d in ("root", "web", "accounts", "stage"))
        root.mkdir(), web.mkdir(), stage.mkdir()
        sched, old = _make_stopped_run(root, stage, monkeypatch, fail_on="CP-1")
        with closing(sched):
            pass
        (web / "index.html").write_text(PAGE, encoding="utf-8")
        with _served(
            root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=_SEAT
        ) as server:
            _role(accounts, role)
            st_run, run_detail = _call(server, "GET", f"/api/runs/{old.id}")
            assert st_run == 200
            _assert_no_cost_keys(run_detail)
            st_get, preview = _call(server, "GET", f"/api/runs/{old.id}/resume")
            assert st_get == 200
            _assert_no_cost_keys(preview)
            payload = {
                "approved": True,
                "digest": preview["digest"],
                "submitted_by": preview["submitted_by"],
            }
            st_post, resumed = _call(
                server, "POST", f"/api/runs/{old.id}/resume", payload, shown_cap="999"
            )
            assert st_post == 200
            _assert_no_cost_keys(resumed)
            assert Decimal({r.id: r for r in _records(server)}[resumed["run"]].cap) > 0


def test_ak_dg9_non_gpt_resume_and_cap_of_error_hide_monetary_text(monkeypatch) -> None:
    _fake_copilot(monkeypatch)
    with short_folder() as name:
        root, web, accounts, stage = (Path(name) / d for d in ("root", "web", "accounts", "stage"))
        root.mkdir(), web.mkdir(), stage.mkdir()
        monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, "1")
        launcher = _write_test_launcher(root)
        calls_log = root / "claude_calls.log"
        monkeypatch.setenv(
            "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-1"})
        )
        sched = Scheduler(settings(root, launcher=(sys.executable, launcher)))
        old = _upload_and_submit(
            sched,
            root,
            stage,
            pathway="lite_credit_assessment",
            model="claude",
            effort="high",
            level="advanced",
        )
        pump(sched, lambda: status(root) == ["failed"], limit=120)
        sched.close()
        (web / "index.html").write_text(PAGE, encoding="utf-8")
        seat = {"claude-opus-5.5": frozenset({"medium", "high"})}
        with _served(
            root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=seat
        ) as server:
            _role(accounts, "admin")
            st_get, preview = _call(server, "GET", f"/api/runs/{old.id}/resume")
            assert st_get == 200
            _assert_no_cost_keys(preview)
            assert preview.get("estimate_note", "") == "" and "USD" not in json.dumps(preview)

            state_file = layout(root).state / f"{old.id}.json"
            raw = json.loads(state_file.read_text(encoding="utf-8"))
            raw["reason"] = _CAP_ERR
            state_file.write_text(json.dumps(raw), encoding="utf-8")
            for ep in (f"/api/runs/{old.id}", f"/api/runs/{old.id}/resume"):
                st_r, body_r = _call(server, "GET", ep)
                assert st_r == 200 and body_r["reason"] == _LIMIT_ERR
                if ep.endswith("/resume"):  # a new hash each run, so it can hold "999" by chance
                    assert re.fullmatch(r"[0-9a-f]{64}", body_r.pop("digest"))
                assert "999" not in json.dumps(body_r) and "USD" not in json.dumps(body_r)

            raw["cap"] = "999"
            state_file.write_text(json.dumps(raw), encoding="utf-8")
            st_err, err = _call(server, "GET", f"/api/runs/{old.id}/resume")
            assert (st_err, err) == (400, {"error": _LIMIT_ERR})


_FILE_REFUSALS = (
    "--sources: USD 500m Notes.pdf has no extractable text (scanned image?)",
    "Filed after the as-of date 2026-06-30: USD 750m Notes OM.pdf (filed 2026-07-02).",
    "--sources: Interest Rate Cap of 5% Confirmation.pdf changed while it was read; try again",
)


def test_ak_dg9_summary_refusal_naming_a_file_keeps_its_own_text(app, monkeypatch) -> None:
    """A figure-free refusal that only names a file ("USD 500m Notes.pdf") is shown as written;
    one that states the cap or a cost figure is shown as the limit text, never the figure."""
    server, accounts = app
    _role(accounts, "analyst")
    sid = _draft(server)
    for message in _FILE_REFUSALS:
        monkeypatch.setattr(server.scheduler, "issue_summary", lambda *_a, m=message: {"error": m})
        st, body = _call(server, "POST", f"/api/submissions/{sid}/summary", answers_for())
        assert (st, body["error"]) == (200, message)
    for message in (
        "--cap 5: one sol-high call holds up to USD 6.00",
        "--cap 5: one sol-high call holds up to USD 6.00 for USD 500 Notes.pdf",
        "the run's cap is now USD 25, not the one the summary showed",
    ):
        monkeypatch.setattr(server.scheduler, "issue_summary", lambda *_a, m=message: {"error": m})
        st, body = _call(server, "POST", f"/api/submissions/{sid}/summary", answers_for())
        assert (st, body["error"]) == (200, _LIMIT_ERR)


@pytest.mark.parametrize("name", ["USD 500 Notes.pdf", "Market Cap 2025 Review.pdf"])
@pytest.mark.parametrize("corrupt", [False, True])
def test_ak_dg9_summary_keeps_named_source_read_failure(app, monkeypatch, name, corrupt) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    created, draft = _call(server, "POST", "/api/submissions")
    assert created == 200
    sid = draft["id"]
    status, _body = _call(
        server,
        "POST",
        f"/api/submissions/{sid}/files?name={name.replace(' ', '%20')}",
        b"%PDF-1.4",
    )
    assert status == 200

    # Simulate the two parser failures while leaving the real refusal path in place.
    def parse_pages(*_args, **_kwargs) -> list[str]:
        if corrupt:
            raise ValueError("damaged PDF")
        return []

    monkeypatch.setattr(cpos_launch, "_source_pages", parse_pages)
    status, body = _call(server, "POST", f"/api/submissions/{sid}/summary", answers_for())
    expected = (
        f"--sources: cannot read {name}: damaged PDF"
        if corrupt
        else f"--sources: {name} has no extractable text (scanned image?)"
    )
    assert (status, body["error"]) == (200, expected)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (
            "--sources: USD 500 Notes.pdf has no extractable text (scanned image?)",
            "--sources: USD 500 Notes.pdf has no extractable text (scanned image?)",
        ),
        (
            "--sources: Market Cap 2025 Review.pdf has no extractable text (scanned image?)",
            "--sources: Market Cap 2025 Review.pdf has no extractable text (scanned image?)",
        ),
        ("--cap 5: one sol-high call holds up to USD 6.00 for USD 500 Notes.pdf", _LIMIT_ERR),
    ],
)
def test_ak_dg9_activity_keeps_legacy_named_source_failure(app, reason, expected) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    lay = server.scheduler.layout
    runs.save(
        lay,
        runs.Record(
            "file-read",
            "credit_snapshot",
            "file-read",
            "failed",
            "2026-12-07T08:00:00Z",
            reason=reason,
        ),
    )
    activity.write(
        lay, {"updated": "", "held": "", "runs": [{"id": "file-read", "reason": reason}]}
    )
    status, run = _call(server, "GET", "/connected/activity/file-read")
    assert (status, run["reason"]) == (200, expected)
    status, run = _call(server, "GET", "/api/runs/file-read")
    assert (status, run["reason"]) == (200, expected)
    status, listing = _call(server, "GET", "/connected/activity")
    assert status == 200
    assert next(row["reason"] for row in listing["ended"] if row["id"] == "file-read") == expected
    status, raw_js, _cache = _get_bytes(server, "/activity.js")
    assert status == 200
    payload, _ = json.JSONDecoder().raw_decode(raw_js.decode("utf-8"), len("window.RUN_ACTIVITY="))
    assert payload["runs"][0]["reason"] == expected


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        ("damaged PDF", "--sources: cannot read USD 500 Notes.pdf: damaged PDF"),
        ("the provider reserved USD 6.00", _LIMIT_ERR),
    ],
)
def test_legacy_source_error_checks_the_detail_for_costs(
    app, monkeypatch, detail, expected
) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    sid = _draft(server)
    message = f"--sources: cannot read USD 500 Notes.pdf: {detail}"
    monkeypatch.setattr(server.scheduler, "issue_summary", lambda *_: {"error": message})
    assert _call(server, "POST", f"/api/submissions/{sid}/summary", answers_for()) == (
        200,
        {"error": expected},
    )


def test_summary_hides_a_launcher_reservation_that_exceeds_the_limit(app, monkeypatch) -> None:
    server, accounts = app
    _role(accounts, "admin")
    sid = _draft(server)
    monkeypatch.setattr(cpos_launch, "_first_call_hold", lambda *_a, **_kw: Decimal(31))
    assert _call(server, "POST", f"/api/submissions/{sid}/summary", answers_for()) == (
        200,
        {"error": _LIMIT_ERR},
    )


@pytest.mark.parametrize("name", ["USD 500 Notes.pdf", "Market Cap 2025 Review.pdf"])
def test_ak_dg9_resume_keeps_named_source_failure(app, monkeypatch, name) -> None:
    server, accounts = app
    _role(accounts, "analyst")
    reason = f"--sources: {name} has no extractable text (scanned image?)"
    monkeypatch.setattr(server.scheduler, "issue_resume_preview", lambda *_: {"reason": reason})
    status, preview = _call(server, "GET", "/api/runs/file-read/resume")
    assert (status, preview["reason"]) == (200, reason)

    def refuse(*_args) -> None:
        raise submissions.Refused(reason)

    monkeypatch.setattr(server.scheduler, "issue_resume_preview", refuse)
    assert _call(server, "GET", "/api/runs/file-read/resume") == (400, {"error": reason})


def test_ak_dg9_resume_cap_refusal_keeps_its_instruction_without_a_figure(app, monkeypatch) -> None:
    server, accounts = app
    refusal = submissions.CostRefused(
        "The custom selection's spending cap now exceeds the earlier run's cap; "
        "start a new run from these files instead.",
        "This run's limit configuration changed and needs review. "
        "Start a new run from these files instead.",
    )

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise refusal

    monkeypatch.setattr(server.scheduler, "issue_resume_preview", refuse)
    _role(accounts, "analyst")
    st, body = _call(server, "GET", "/api/runs/any-run/resume")
    assert st == 400
    assert "start a new run from these files instead" in body["error"].lower()
    assert "USD" not in body["error"] and "spending cap" not in body["error"]
    _role(accounts, "reader")
    st_reader, body_reader = _call(server, "GET", "/api/runs/any-run/resume")
    assert st_reader == 403
    reader_text = json.dumps(body_reader)
    assert "USD" not in reader_text and "spending cap" not in reader_text.lower()
    _role(accounts, "admin")
    # D1431: no role sees cap wording (F-5, 2026-12-16 ruling); Admin gets the public text too
    assert _call(server, "GET", "/api/runs/any-run/resume") == (
        400,
        {
            "error": "This run's limit configuration changed and needs review. "
            "Start a new run from these files instead."
        },
    )


@pytest.mark.parametrize(
    "runs_value",
    [["spent USD 1.25 of USD 30"], {"r": {"cap": "30"}}, "USD 30", [["cap", "USD 30"]]],
)
def test_ak_dg9_activity_js_non_object_rows_fail_closed_to_empty_listing(runs_value) -> None:
    raw = f"window.RUN_ACTIVITY={json.dumps({'runs': runs_value})};\n".encode()
    cleaned = react_frontend._strip_activity_js_payload(raw)
    assert cleaned is not None and b"USD" not in cleaned and b'"30"' not in cleaned
    payload, _ = json.JSONDecoder().raw_decode(cleaned.decode(), len("window.RUN_ACTIVITY="))
    assert payload["runs"] == []
