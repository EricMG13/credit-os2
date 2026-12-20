"""Regression tests for B01-F04 (CP-8 hold-over-cap cost visibility) and B02-1061-03
(POST /api/runs/<id>/resume filtering audit IDs from retained_modules)."""

from __future__ import annotations

import json
from contextlib import closing
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from inbox_fixtures import settings
from library_fixtures import make_run
from signal_app import PAGE, short_folder
from test_auth_local_user import _served
from test_cost_visibility_answer_key import _call, _draft, _role
from test_run_fault_resume import _http_call, _serve_thread
from test_run_start_service import answers_for
from test_run_start_submissions import answers_for as sub_answers_for
from test_run_start_submissions import upload_issuer

import react_frontend
from deploy_vii.registry import LAYER_AUDIT_IDS, audit_id, audited
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.owners import cpos_launch
from deploy_workflow.run_start import service, submissions

pytest_plugins = ["inbox_fixtures"]

_SEAT = {"gpt-6.1-sol": frozenset({"medium", "high"})}
_OVER_CAP_CHANGES = (
    "not compared: CP-8's first request (about 210,000 request bytes, estimated from the "
    "earlier run's handoff sizes because this run's are not written yet) would hold up to "
    "USD 40.00, over the cap USD 30; the run is planned without CP-8"
)
_PUBLIC_OVER_CAP_CHANGES = (
    "not compared: CP-8's first request (about 210,000 request bytes, estimated from the "
    "earlier run's handoff sizes because this run's are not written yet) exceeds the run "
    "limit; the run is planned without CP-8"
)


def _resumed_record(retained: tuple[str, ...]) -> runs.Record:
    return runs.Record(
        id="20261220-000002-01",
        pathway="credit_snapshot",
        folder="20261220-000002-01",
        status="queued",
        claimed_at="2026-12-20T00:00:00Z",
        issuer_name="Acme",
        prepared=True,
        resumed_from="20261220-000001-01",
        retained_modules=retained,
        cap="30",
    )


def test_cp8_hold_over_cap_frozen_vs_non_frozen(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cpos_launch, "handoff_reservation_usd", lambda *_a: Decimal("40.00"))
    args = ("sol-medium", Decimal("30"), 1024, ("CP-0", "CP-1", "CP-8"), {"prior/CP-1.md": b"x"})
    with pytest.raises(cpos_launch.LaunchCostRefused) as frozen_exc:
        cpos_launch._cp8_hold(*args, True, 2048)
    assert "USD 40.00" in str(frozen_exc.value)
    prep = submissions._preparation_error(frozen_exc.value, tmp_path / "f", tmp_path / "w")
    assert isinstance(prep, submissions.PreparationError) and prep.cost_check is None
    assert service.visible_cost_error(prep) == service._LIMIT_ERROR

    with pytest.raises(cpos_launch._Cp8DoesNotFit) as free_exc:
        cpos_launch._cp8_hold(*args, False, 2048)
    assert "USD 40.00" in free_exc.value.note and "USD 30" in free_exc.value.note
    assert "USD" not in free_exc.value.public_note and "40.00" not in free_exc.value.public_note


@pytest.mark.parametrize("role", ["admin", "analyst"])
def test_summary_endpoint_redacts_cp8_hold_usd_in_changes_for_all_roles(
    monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    with short_folder() as name:
        root, web, accounts = (Path(name) / d for d in ("root", "web", "accounts"))
        root.mkdir(), web.mkdir(), (web / "index.html").write_text(PAGE, encoding="utf-8")
        with _served(
            root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=_SEAT
        ) as server:
            _role(accounts, role)
            sid = _draft(server)
            summary = {
                "digest": "d" * 64,
                "error": "",
                "modules": ["CP-0", "CP-1"],
                "items": [],
                "documents": [],
                "ignored": [],
                "omitted": ["what-changed"],
                "omitted_titles": ["What changed"],
                "changes": _OVER_CAP_CHANGES,
                "lookup": [],
                "web_lookup": False,
                "web_search": False,
                "model": "gpt",
                "effort": "balanced",
                "cap": "30",
            }
            monkeypatch.setattr(server.scheduler, "issue_summary", lambda *_a: dict(summary))
            st, body = _call(server, "POST", f"/api/submissions/{sid}/summary", answers_for())
            assert st == 200
            assert "USD" not in json.dumps(body) and "40.00" not in json.dumps(body)
            assert body["changes"] == _PUBLIC_OVER_CAP_CHANGES


def test_cp8_public_note_wired_to_library_snapshot_scrubbing() -> None:
    assert service.visible_changes_note(_OVER_CAP_CHANGES) == _PUBLIC_OVER_CAP_CHANGES
    assert service.visible_changes_note("changes: not compared: USD 40.00") == service._LIMIT_ERROR
    runs_map = {"r1": {"changes": {"note": f"changes: {_OVER_CAP_CHANGES}"}}}
    react_frontend._strip_snapshot_costs(runs_map)
    assert runs_map["r1"]["changes"]["note"] == f"changes: {_PUBLIC_OVER_CAP_CHANGES}"


def test_prepare_over_cap_cp8_into_summarise_redacts_changes_while_workflow_keeps_note(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with short_folder() as name:
        lay = ensure_layout(Path(name))
        sid, _ = upload_issuer(lay, tmp_path)
        make_run(lay.engine, "prior-1", as_of="2024-12-31", pathway="covenant_refinancing")
        monkeypatch.setattr(cpos_launch, "handoff_reservation_usd", lambda *_a: Decimal("40.00"))
        seen_workflow: list[dict[str, Any]] = []
        real_prepare = cpos_launch.prepare

        def spy_prepare(*args: Any, **kwargs: Any) -> cpos_launch.Prepared:
            prepared = real_prepare(*args, **kwargs)
            seen_workflow.append(
                json.loads((prepared.directory / "workflow.json").read_text("utf-8"))
            )
            return prepared

        monkeypatch.setattr(submissions, "prepare", spy_prepare)
        got = submissions._summarise(lay, sid, sub_answers_for(tmp_path))
        assert got["error"] == ""
        assert "CP-8" not in got["modules"]
        assert "USD" not in got["changes"] and "40.00" not in got["changes"]
        assert "over the cap" not in got["changes"]
        assert "exceeds the run limit; the run is planned without CP-8" in got["changes"]
        assert len(seen_workflow) == 1
        workflow_note = seen_workflow[0]["changes_note"]
        assert "USD 40.00" in workflow_note and "over the cap USD 20" in workflow_note


def test_post_resume_filters_audit_ids_while_keeping_record_intact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layer_audit = sorted(LAYER_AUDIT_IDS)[0]
    audits = sorted(audit_id(m) for m in audited(tuple(cpos_launch.METHODS)))[:2]
    assert audits and layer_audit == "CP-5QL1"
    retained = ("CP-0", "CP-1", *audits, layer_audit)
    record = _resumed_record(retained)
    with short_folder() as name, closing(Scheduler(settings(Path(name)))) as scheduler:
        monkeypatch.setattr(
            submissions,
            "issued_resume_approval",
            lambda *_a, **_kw: submissions.IssuedApproval(
                digest="d" * 64, prior="none", cap="30", encoded_limits=None
            ),
        )
        monkeypatch.setattr(scheduler, "resume", lambda *_a, **_kw: record)
        with _serve_thread(service.make_server(scheduler, "127.0.0.1", 0)) as port:
            st, body = _http_call(
                port,
                "POST",
                "/api/runs/20261220-000001-01/resume",
                {"approved": True, "digest": "d" * 64, "submitted_by": "Alex M"},
                headers={service.SHOWN_CAP_HEADER: "30"},
            )
            assert (st, body["retained_modules"]) == (200, ["CP-0", "CP-1"])
            assert record.retained_modules == retained


def test_react_frontend_post_resume_filters_audit_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    layer_audit = sorted(LAYER_AUDIT_IDS)[0]
    audits = sorted(audit_id(m) for m in audited(tuple(cpos_launch.METHODS)))[:2]
    retained = ("CP-0", "CP-1", *audits, layer_audit)
    record = _resumed_record(retained)
    with short_folder() as name:
        root, web, accounts = (Path(name) / d for d in ("root", "web", "accounts"))
        root.mkdir(), web.mkdir(), (web / "index.html").write_text(PAGE, encoding="utf-8")
        with _served(
            root, web, local_user="Eric Green", accounts_dir=accounts, copilot_models=_SEAT
        ) as server:
            _role(accounts, "analyst")
            monkeypatch.setattr(server.scheduler, "resume", lambda *_a, **_kw: record)
            port = server.server_address[1]
            hdrs = {
                "Host": f"127.0.0.1:{port}",
                "Origin": f"http://127.0.0.1:{port}",
                "Content-Type": "application/json",
            }
            req_body = {"approved": True, "digest": "d" * 64, "submitted_by": "Eric G"}
            payload = json.dumps(req_body).encode()
            with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as conn:
                conn.request(
                    "POST", "/api/runs/20261220-000001-01/resume", body=payload, headers=hdrs
                )
                resp = conn.getresponse()
                body = json.loads(resp.read())
                assert (resp.status, body["retained_modules"]) == (200, ["CP-0", "CP-1"])
                assert "cap" not in body and record.retained_modules == retained
