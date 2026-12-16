"""Answer key AK-DG9: no-UI-prices backend gate across Admin, Analyst, Reader, and sign-in-off.

Verifies zero UI cost figures leave any connected, snapshot, activity, start, summary, resume,
or refusal response while backend cap binding, _bind_cap authz, and audit files stay intact."""

from __future__ import annotations

import json
import sys
from contextlib import closing
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from inbox_fixtures import layout, pump, settings, status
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
from test_run_fault_resume import (
    _make_stopped_run,
    _upload_and_submit,
    _write_test_launcher,
)
from test_run_start_service import answers_for

import react_frontend
from deploy_workflow.accounts.cost_visibility import COST_KEYS
from deploy_workflow.inbox import activity, runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model.budget import Budget
from deploy_workflow.owners import cpos_launch
from deploy_workflow.run_start import service as run_service
from deploy_workflow.run_start import submissions

pytest_plugins = ["test_cost_visibility_answer_key"]


def _assert_no_cost_keys(value: Any) -> None:
    if isinstance(value, dict):
        leaked = sorted(set(value) & COST_KEYS)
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


def _seed_snapshot_and_activity(server: Any) -> tuple[Path, Path]:
    lay = server.scheduler.layout
    runs.save(
        lay,
        runs.Record(
            id="snap-1",
            pathway="credit_snapshot",
            folder="snap-1",
            status="finished",
            claimed_at="2026-12-07T08:00:00Z",
        ),
    )
    server.scheduler._records["snap-1"] = {r.id: r for r in _records(server)}["snap-1"]
    lib_dir = lay.engine / "library"
    lib_dir.mkdir(exist_ok=True)
    snap_data = {
        "catalogue": {"real": [{"id": "snap-1", "name": "Demo", "date": "2026-12-07"}]},
        "workspace": {
            "runs": {
                "snap-1": {
                    "folder": "snap-1",
                    "pathway": "credit_snapshot",
                    "evidence": {
                        "record": {
                            "cap": "30",
                            "calls": [
                                {"module": "CP-0", "settled_usd": "1.25", "http_status": 200}
                            ],
                        }
                    },
                }
            }
        },
        "activity": {},
        "chips": {},
    }
    data_js = lib_dir / "data.js"
    data_js.write_text(f"window.CREDIT_OS_DATA={json.dumps(snap_data)};\n", encoding="utf-8")
    activity.write(
        lay,
        {
            "updated": "",
            "held": "",
            "cap": "30",
            "spent": "1.25",
            "runs": [{"id": "ak-c4", "cap": "30", "spent": "1.25"}],
        },
    )
    return data_js, lay.engine / "activity.js"


@pytest.mark.parametrize("role", ["admin", "analyst", "reader"])
def test_ak_dg9_context_activity_snapshot_and_js_hide_costs(app_with_run, role) -> None:
    server, accounts = app_with_run
    data_js, act_js = _seed_snapshot_and_activity(server)
    _role(accounts, role)
    for path in ("/connected/context", "/connected/activity/ak-c4", "/api/runs/ak-c4"):
        st, body = _call(server, "GET", path)
        assert st == 200
        _assert_no_cost_keys(body)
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
    _assert_no_cost_keys(act_payload)
    assert '"cap": "30"' in act_js.read_text(encoding="utf-8")

    expected_fallback = (200, b'window.RUN_ACTIVITY={"runs":[]};\n', "no-store")
    act_js.write_text('window.RUN_ACTIVITY={"runs":[],"bad":NaN};\n', encoding="utf-8")
    assert _get_bytes(server, "/activity.js") == expected_fallback
    act_js.write_bytes(b"window.ACTIVITY = {};\n")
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
        budget = Budget(Decimal(20), lay.runs / "off-run" / "live")
        budget.reserve("a", Decimal(4), config_id="sol-medium")
        with react_frontend.make_server(root, web=web, environ={}) as server:
            thread = start_serving(server, daemon=False)
            try:
                paths = ("/connected/context", "/connected/activity/off-run", "/api/runs/off-run")
                for path in paths:
                    st, body = _call(server, "GET", path)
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

    other_sid = submissions.new(server.scheduler.layout, submissions.RunActor(99, "Other User"))
    assert _submit(server, other_sid, answers, "fake-digest")[0] == 403

    sid_changed = _draft(server)
    pre_change = _summary(server, sid_changed, answers, cap=None)
    changed = {**submissions.PATHWAY_CAP_USD, "credit_snapshot": Decimal(25)}
    monkeypatch.setattr(submissions, "PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.inbox.scheduler.PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.run_start.service.PATHWAY_CAP_USD", changed)
    st_err, refused = _submit(server, sid_changed, answers, pre_change["digest"])
    assert (st_err, refused) == (400, {"error": CHANGED})
    assert "USD" not in str(refused)


def test_ak_dg9_reader_forbidden_on_write_and_resume_routes(app) -> None:
    server, accounts = app
    _role(accounts, "reader")
    assert _call(server, "POST", "/api/submissions")[0] == 403
    assert _call(server, "GET", "/api/runs/r1/resume")[0] == 403
    assert _call(server, "POST", "/api/runs/r1/resume", {"approved": True})[0] == 403


@pytest.mark.parametrize("role", ["admin", "analyst"])
def test_ak_dg9_resume_hides_costs_without_header_and_ignores_spoof(monkeypatch, role) -> None:
    with short_folder() as name:
        base = Path(name)
        root, web, accounts, stage = base / "root", base / "web", base / "accounts", base / "stage"
        root.mkdir(), web.mkdir(), stage.mkdir()
        sched, old = _make_stopped_run(root, stage, monkeypatch, fail_on="CP-1")
        with closing(sched):
            pass
        (web / "index.html").write_text(PAGE, encoding="utf-8")
        seat = {"gpt-6.1-sol": frozenset({"medium", "high"})}
        with _served(
            root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=seat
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
    with short_folder() as name:
        base = Path(name)
        root, web, accounts, stage = base / "root", base / "web", base / "accounts", base / "stage"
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
            assert preview.get("estimate_note", "") == ""
            assert "USD" not in json.dumps(preview)

            state_file = layout(root).state / f"{old.id}.json"
            raw = json.loads(state_file.read_text(encoding="utf-8"))
            raw["cap"] = "999"
            state_file.write_text(json.dumps(raw), encoding="utf-8")
            st_err, err = _call(server, "GET", f"/api/runs/{old.id}/resume")
            assert st_err == 400 and err == {"error": run_service._LIMIT_ERROR}
            assert "USD" not in str(err) and "cap" not in str(err).lower()
