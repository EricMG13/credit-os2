"""Frozen EX-60B-01 through EX-60B-08 at the HTTP boundary."""

import json
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from functools import partial
from sqlite3 import OperationalError
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_auth_deny_by_default import APPS, GATE_BODY
from test_iq_60a_catalogue import GRANT, NOW, STAMP, B, _field, _state
from test_iq_60a_routes import (
    DATA_VERSION,
    SESSION_TIMES,
    UNAVAILABLE,
    Live,
    _create,
    _operation,
    app,
    host,
    live,
)
from test_iq_60b_preview import ISSUERS, _approve, _record
from test_iq_60b_preview import UNAVAILABLE as UNAVAILABLE_BLOCK
from test_iq_60b_trial import definition, docs

from deploy_workflow.accounts import sessions, store
from deploy_workflow.http_base import Reply
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from react_frontend import _SignalReplies, routes_apps, routes_notes

__all__ = ["app", "definition", "docs", "host", "live"]
PREVIEW, TRIAL = APPS + "/preview", APPS + "/trial-grid"
SAVED = {"appId": "rv_app_1"}
FORBIDDEN = b'{"error": "forbidden"}'
INVALID = (422, b'{"error": "invalid_request"}')
TOO_LARGE = (413, b'{"error": "payload_too_large"}')
OVERSIZED = b" " * 65537


@pytest.fixture(autouse=True)
def _authority_clock(monkeypatch):
    monkeypatch.setattr(routes_apps, "read_authority", partial(read_authority, clock=lambda: NOW))


def _bind(issuers=ISSUERS, *, cutoff=None):
    return {"bindings": {"issuers": list(issuers), "period": "2026", "cutoffDate": cutoff}}


@contextmanager
def _read_only(live: Live, host, monkeypatch):
    statements = []

    def open_reader(folder, *, shared_root, read_only):
        assert folder == live.host and read_only is True
        db = open_host_private(folder, shared_root=shared_root, read_only=read_only)
        db.set_trace_callback(statements.append)
        return db

    with closing(store.open_db(live.accounts)) as accounts, monkeypatch.context() as patch:
        patch.setattr(routes_apps, "open_host_private", open_reader)
        now = datetime.now(UTC)
        token = sessions.mint_session(accounts, live.owner_id, now=now - 2 * sessions.REFRESH_AFTER)
        assert sessions.refresh_due(accounts, token, now=now)
        times = accounts.execute(SESSION_TIMES).fetchall()
        versions = [db.execute(DATA_VERSION).fetchone() for db in (host, accounts)]

        def request(method, path, body=None, *, as_token=token):
            status, headers, raw = live.request(method, path, body, token=as_token)
            assert "Set-Cookie" not in headers
            return status, headers, raw

        yield request, statements
        assert accounts.execute(SESSION_TIMES).fetchall() == times
        assert [db.execute(DATA_VERSION).fetchone() for db in (host, accounts)] == versions


def test_preview_cohort_distinct_issuers_and_read_only(live, app, host, monkeypatch):
    with host:
        for issuer, value in zip(ISSUERS, ("180", "220", "260"), strict=True):
            _record(host, issuer, value)
    with _read_only(live, host, monkeypatch) as (request, _):
        for issuers, expected in ((ISSUERS, "220"), (ISSUERS[:2], None), (ISSUERS[:1] * 3, None)):
            body = {"definition": app, **_bind(issuers)}
            status, _, raw = request("POST", PREVIEW, json.dumps(body).encode().ljust(65536))
            result = json.loads(raw)
            assert (status, result["modelCalls"], result["completionStatus"]) == (
                200,
                0,
                "complete",
            )
            comparison = result["blocks"][-1]
            assert comparison["cohortMedian"] == expected
            warning = "Cohort median requires at least 3 comparable issuers."
            assert comparison["warnings"] == ([warning] if expected is None else [])


def test_saved_preview_cutoff_sparse_and_newer_withheld(live, app, host):
    app["defaultCutoffPolicy"] = "accepted_utc_inclusive"
    assert live.call("POST", APPS, _create(app))[0] == 201
    later = (NOW + timedelta(hours=1)).isoformat()
    with host:
        _record(host, "issuer_a", ingested=later)
        _record(host, "issuer_b", "220")
        _record(host, "issuer_c", published=None)
        _record(host, "issuer_later", published=later)
    preview = partial(live.call, "POST", PREVIEW)
    status, result = preview(SAVED | _bind(ISSUERS[1:], cutoff=STAMP))
    assert status == 200
    block = result["blocks"][1]
    hit, sparse = block["rows"]
    assert (block["status"], hit["issuerId"], hit["valueText"]) == ("sparse", "issuer_b", "220")
    assert sparse == {
        "issuerId": "issuer_c",
        "status": "not_recorded",
        "displayText": "Not recorded",
        "valueText": None,
    }
    body = SAVED | _bind(("issuer_a", "issuer_later", "issuer_sparse"), cutoff=STAMP)
    assert [row["valueText"] for row in preview(body)[1]["blocks"][1]["rows"]] == [
        "180",
        None,
        None,
    ]
    with host:
        _record(host, "issuer_a", rev="r2", status="withheld", created=later)
    status, result = preview(body)
    assert (status, result["blocks"][1:]) == (200, [UNAVAILABLE_BLOCK] * 3)


@pytest.mark.parametrize(("active_age", "observation_age"), [(90, 75), (30, 45)])
def test_preview_dual_freshness_and_null_display(live, app, host, active_age, observation_age):
    assert live.call("POST", APPS, _create(app))[0] == 201
    with host:
        sql = """INSERT INTO connector_versions SELECT connector_id, 2, display_name, operator_name,
        operator_contact, source_class, approved_endpoints_json, credential_binding_name,
        schema_sha256, audience_json, supported_dimensions_json, ?, cutoff_policy, rights_json,
        created_by, created_at FROM connector_versions WHERE connector_id='conn_rv' AND version=1"""
        host.execute(sql, (active_age,))
        approval = """INSERT INTO connector_audit_ops VALUES
            ('conn_rv', 100, 'op-2', 'approve', ?, 0, 2, 'approved', '{"activeVersion":2}', ?)"""
        host.execute(approval, (B, STAMP))
        _field(host, "conn_rv", 2)
        _state(host, "conn_rv", 2)
        observed = (NOW - timedelta(seconds=observation_age)).isoformat()
        _record(host, "issuer_a", observed=observed)
        _record(host, "issuer_b", status="missing")
        _record(host, "issuer_c", status="incompatible")
        _record(host, "issuer_null", None)
    status, result = live.call("POST", PREVIEW, SAVED | _bind((*ISSUERS, "issuer_null")))
    assert status == 200
    rows = result["blocks"][1]["rows"]
    assert [row["status"] for row in rows] == ["stale", "missing", "incompatible", "fresh"]
    assert all(row["valueText"] is row["displayText"] is None for row in rows[1:])


def test_preview_issuer_access_and_identical_saved_refusals(live, app, host, monkeypatch):
    issuer, connector = "dogwood_tiles", "conn_dogwood"
    audience = {"scope": "private_issuer", "account_ids": [], "issuer_ids": [issuer]}
    with host:
        _approve(host, connector, audience=audience, label="Dogwood Tiles Feed")
        host.execute(GRANT, (issuer, live.owner_id, STAMP))
        _record(host, issuer, connector=connector)
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = connector
    assert live.call("POST", APPS, _create(app))[0] == 201
    monkeypatch.setattr(
        _SignalReplies, "date_time_string", lambda self: "Tue, 29 Dec 2026 15:00:00 GMT"
    )
    draft = {"definition": app, **_bind((issuer,))}
    saved = SAVED | _bind((issuer,))
    with _read_only(live, host, monkeypatch) as (request, _):
        post = partial(request, "POST", PREVIEW)
        status, _, raw = post(saved)
        assert status == 200 and json.loads(raw)["blocks"][1]["rows"][0]["valueText"] == "180"
        denied = post(draft | {"simulateRestricted": True})
        assert post(draft, as_token=live.other) == denied
        for block in app["blocks"][1:3]:
            block["capabilityPin"]["connectorId"] = "conn_nope"
        assert post(draft) == denied
        status, _, raw = denied
        result = json.loads(raw)
        expected = (200, "incomplete", "Not complete")
        assert (status, result["completionStatus"], result["completionLabel"]) == expected
        assert result["blocks"][1:] == [UNAVAILABLE_BLOCK] * 3
        assert all(word not in raw.lower() for word in (b"dogwood", b"conn_dogwood", b"oas_bps"))
        denied_saved = post(saved, as_token=live.reader)
        assert (
            denied_saved == post(saved, as_token=live.other) == post(saved | {"appId": "unknown"})
        )
        assert denied_saved[::2] == (404, UNAVAILABLE)
        assert {name for name in denied_saved[1] if name.lower().startswith("x-")} == {
            "X-Content-Type-Options",
        }
        assert post(draft, as_token=live.reader)[::2] == (403, FORBIDDEN)


def test_preview_migration_and_mixed_block_refusals(live, app, host, monkeypatch):
    with host:
        _approve(host, "conn_old")
    first, second = app["blocks"][1:3]
    first["capabilityPin"]["connectorId"] = "conn_old"
    assert live.call("POST", APPS, _create(app))[0] == 201
    with host:
        _state(host, "conn_old", status="suspended")
        _approve(host, "conn_rv", 2, scale="100", digest="c" * 64)
    with _read_only(live, host, monkeypatch) as (request, statements):
        status, _, raw = request("POST", PREVIEW, SAVED | _bind())
        result = json.loads(raw)
        assert (status, result["completionStatus"], result["liveStatus"]) == (
            200,
            "not_run",
            "obsolete_capability_schema",
        )
        assert result["blocks"] == [] and result["modelCalls"] == 0
        assert result["migrationPreview"]["fieldChanges"] == {"scale": ["1", "100"]}
        first["capabilityPin"]["connectorId"] = "conn_nope"
        second["display"]["density"] = "<script>"
        draft = {"definition": app, **_bind()}
        assert request("POST", PREVIEW, draft)[::2] == (
            422,
            b'{"error": "executable_content_forbidden"}',
        )
        second["display"]["density"] = "comfortable"
        second["methodRef"]["methodId"] = "ll-2-loan-grid"
        assert request("POST", PREVIEW, draft)[::2] == (422, b'{"error": "method_unavailable"}')
        second["inputBindings"][0]["from"] = "block:cmp"
        assert request("POST", PREVIEW, draft)[::2] == (422, b'{"error": "cycle_detected"}')
        assert all("connector_observations" not in sql for sql in statements)


@pytest.mark.parametrize("path", [PREVIEW, TRIAL])
def test_methods_size_and_authority_precedence(live, host, monkeypatch, path):
    with _read_only(live, host, monkeypatch) as (request, _):
        for method in ("GET", "DELETE"):
            for token in ("", live.other):
                status, headers, _ = request(method, path, as_token=token)
                assert (status, headers["Allow"]) == (405, "POST")
        post = partial(request, "POST", path)
        assert post(OVERSIZED, as_token="")[::2] == (401, GATE_BODY)
        assert post(OVERSIZED, as_token=live.reader)[::2] == TOO_LARGE
        status, _, raw = post(b"{", as_token=live.reader)
        assert status == 422 and json.loads(raw)["error"] == "invalid_json"
        assert json.loads(raw)["refusals"][0]["code"] == "invalid_json"
        assert post({}, as_token=live.reader)[::2] == INVALID
        monkeypatch.delenv(AUTHORITY_ENV)
        assert post(OVERSIZED, as_token=live.reader)[::2] == (503, UNAVAILABLE)

    direct = SimpleNamespace(command="POST", account=SimpleNamespace(disabled=True))
    with pytest.raises(Reply) as refused:
        routes_apps.request(direct, path, None)
    assert (refused.value.status, refused.value.body) == (404, {"error": "unavailable"})


@pytest.mark.parametrize("changes", [{"host_private_dir": None}, {"preview": True}])
def test_unavailable_route_configuration_precedes_body(live, monkeypatch, changes):
    def request(handler, path, routes):
        routes_apps.request(handler, path, routes._replace(**changes))

    monkeypatch.setattr(routes_notes, "_app_request", request)
    for path in (PREVIEW, TRIAL):
        assert live.request("POST", path, OVERSIZED, token=live.reader)[::2] == (503, UNAVAILABLE)


def test_unreadable_host_precedes_body(live, monkeypatch):
    def unavailable(*args, read_only, **kwargs):
        assert read_only is True
        raise OperationalError

    monkeypatch.setattr(routes_apps, "open_host_private", unavailable)
    for path in (PREVIEW, TRIAL):
        assert live.request("POST", path, OVERSIZED, token=live.reader)[::2] == (503, UNAVAILABLE)


def test_reserved_ids(live, app, host, monkeypatch):
    for key in ("preview", "trial-grid"):
        assert live.call("POST", APPS, _create(app, key)) == (422, {"error": "invalid_app_id"})
        assert live.request("GET", f"{APPS}/{key}/versions")[::2] == (404, UNAVAILABLE)
    with _read_only(live, host, monkeypatch) as (request, _):
        for path in (PREVIEW + "/versions", TRIAL + "/archive"):
            assert request("POST", path, {})[::2] == (404, UNAVAILABLE)


@pytest.mark.parametrize(
    ("path", "base", "bad_fields"),
    [
        (
            PREVIEW,
            SAVED | _bind(),
            [
                {"definition": {}},
                {"appId": None},
                {"bindings": []},
                {"simulateRestricted": 1},
                {"extra": True},
            ],
        ),
        (PREVIEW, _bind(), [{}, {"definition": []}]),
        (PREVIEW, {}, [SAVED]),
        (TRIAL, {}, [{"definition": {}}, {"documents": []}]),
        (
            TRIAL,
            {"definition": {}, "documents": []},
            [
                {"definition": None},
                {"documents": {}},
                {"priorCells": []},
                {"trialConfirmed": 1},
                {"trialReceipt": []},
                {"extra": True},
            ],
        ),
    ],
)
def test_closed_envelopes_precede_grants(live, path, base, bad_fields):
    post = partial(live.request, "POST", path, token=live.reader)
    for fields in bad_fields:
        assert post(base | fields)[::2] == INVALID


def test_saved_preview_bindings_precede_ownership(live, app, host, monkeypatch):
    assert live.call("POST", APPS, _create(app))[0] == 201
    preview = Mock(wraps=routes_apps.app_preview.preview_app)
    monkeypatch.setattr(routes_apps.app_preview, "preview_app", preview)
    denied = (("rv_app_1", live.other), ("missing_app", live.owner), ("rv_app_1", live.reader))
    with _read_only(live, host, monkeypatch) as (request, statements):
        post = partial(request, "POST", PREVIEW)
        for key, token in (("rv_app_1", live.owner), *denied):
            assert post({"appId": key, "bindings": {}}, as_token=token)[::2] == INVALID
        preview.assert_not_called()
        app_tables = ("app_state", "app_definitions")
        assert not any(table in sql.lower() for sql in statements for table in app_tables)
        bindings = {"issuers": ["issuer_a"], "period": None, "cutoffDate": None}
        for key, token in denied:
            payload = {"appId": key, "bindings": bindings}
            assert post(payload, as_token=token)[::2] == (404, UNAVAILABLE)


def test_saved_preview_pins_displayed_version_and_revision(live, app):
    assert live.call("POST", APPS, _create(app))[0] == 201
    item = APPS + "/rv_app_1"
    edit = _operation(1, "edit", definition=app | {"title": "Revised credit check"})
    assert live.call("POST", item + "/versions", edit)[0] == 201
    rollback = _operation(2, "rollback", targetVersion=1)
    assert live.call("POST", item + "/rollback-pointer", rollback)[0] == 200
    post = partial(live.call, "POST", PREVIEW)
    payload = SAVED | _bind()
    for stale in ({"expectedVersion": 2}, {"expectedRev": 2}):
        assert post(payload | stale) == (409, {"error": "stale_revision"})
    for malformed in ({"expectedVersion": True}, {"expectedRev": None}):
        assert post(payload | malformed) == (422, {"error": "invalid_request"})
    status, result = post(payload | {"expectedVersion": 1, "expectedRev": 3})
    assert (status, result["appVersion"], result["appRev"]) == (200, 1, 3)
    draft = {"definition": app} | _bind()
    status, result = post(draft)
    assert status == 200 and {"appVersion", "appRev"}.isdisjoint(result)
    assert post(draft | {"expectedRev": 1}) == (422, {"error": "invalid_request"})


def _cells(grid):
    return [row["cells"][0] for row in grid["rows"]]


def test_trial_evidence_ceiling_round_trips(live, definition, docs):
    post = partial(live.call, "POST", TRIAL)
    body = {"definition": definition, "documents": docs}
    docs[2]["clauses"]["leverage"] = "x" * (33 * 1024)
    assert post(body) == (422, {"error": "trial_evidence_too_large"})
    docs[2]["clauses"]["leverage"] = ""
    available = 24_576 - len(json.dumps(docs).encode("utf-8"))
    docs[2]["clauses"]["leverage"] = "x" * (available + 1)
    assert post(body) == (422, {"error": "trial_evidence_too_large"})
    docs[2]["clauses"]["leverage"] = "x" * available
    assert len(json.dumps(docs).encode("utf-8")) == 24_576
    status, grid = post(body)
    assert status == 200 and grid["trialReceipt"]
    prior = {
        row["docId"]: {cell["blockId"]: cell for cell in row["cells"]} for row in grid["rows"][:3]
    }
    confirmation = body | {
        "priorCells": prior,
        "trialConfirmed": True,
        "trialReceipt": grid["trialReceipt"],
    }
    assert len(json.dumps(confirmation).encode("utf-8")) <= 65536
    status, confirmed = post(confirmation)
    assert status == 200 and confirmed["bulkOfferAllowed"] is True


def test_trial_refuses_when_confirmation_metadata_exceeds_request_limit(live, definition, docs):
    definition["statusTaxonomy"]["refused"] = "x" * 18_000
    for doc in docs[:3]:
        doc["access"] = "denied"
    payload = {"definition": definition, "documents": docs}
    assert len(json.dumps(payload).encode("utf-8")) < 65536
    assert live.call("POST", TRIAL, payload) == (422, {"error": "trial_evidence_too_large"})


def _check_trial_confirmation(trial, docs, grid, confirmed):
    old = _cells(grid)
    assert trial(**confirmed)["bulkOfferAllowed"] is True
    for change in ({"trialReceipt": grid["trialReceipt"] + "0"}, {"priorCells": None}):
        rejected = trial(**(confirmed | change))
        assert rejected["bulkOfferAllowed"] is False and rejected["recheckedCount"] == 0
        for cell, original in zip(_cells(rejected), old, strict=True):
            assert cell | {"reused": original["reused"]} == original
        if "trialReceipt" in change:
            assert all(cell["reused"] for cell in _cells(rejected)[:3])
    for fields, expected in (
        ({"readability": "unreadable"}, ("unreadable_evidence", None)),
        ({"clauses": {"leverage": "5.00x"}}, ("found", "5.00x")),
        ({"access": "denied"}, ("refused", None)),
    ):
        changed = [*docs[:2], docs[2] | fields, *docs[3:]]
        rejected = trial(documents=changed, **confirmed)
        cell = _cells(rejected)[2]
        assert rejected["bulkOfferAllowed"] is False
        assert (cell["status"], cell["valueText"]) == expected
        assert all(cell[key] != old[2][key] for key in ("depHash", "resultId"))


def test_trial_http_confirmation_and_selective_recheck(live, host, monkeypatch, definition, docs):
    with _read_only(live, host, monkeypatch) as (request, _):
        body = {"definition": definition, "documents": docs}

        def trial(**changes):
            status, _, raw = request("POST", TRIAL, body | changes)
            assert status == 200
            return json.loads(raw)

        grid = trial(priorCells=None, trialReceipt=None, trialConfirmed=False)
        assert (grid["trialLimit"], grid["trialCount"], grid["remainingCount"]) == (3, 3, 2)
        assert grid["modelCalls"] == 0 and grid["trialReceipt"] and not grid["bulkOfferAllowed"]
        old = _cells(grid)
        assert [row["rowStatus"] for row in grid["rows"][3:]] == ["queued_for_bulk"] * 2
        assert [(cell["status"], cell["statusLabel"], cell["valueText"]) for cell in old] == [
            ("absent_full_search", "Absent in fully searched document", None),
            ("unreadable_evidence", "Unreadable evidence", None),
            ("found", "Found", "4.50x"),
            ("not_attempted", "Not attempted", None),
            ("not_attempted", "Not attempted", None),
        ]
        denied = _cells(trial(documents=[docs[0] | {"access": "denied"}, *docs[1:]]))[0]
        assert (denied["status"], denied["statusLabel"], denied["valueText"]) == (
            "refused",
            "Refused",
            None,
        )
        prior = {
            row["docId"]: {"leverage": cell} for row, cell in zip(grid["rows"], old, strict=True)
        }
        confirmed = {
            "priorCells": prior,
            "trialReceipt": grid["trialReceipt"],
            "trialConfirmed": True,
        }
        _check_trial_confirmation(trial, docs, grid, confirmed)
        revised = {"revision": "rev-2", "contentSha256": "a" * 64, "readability": "readable"}
        revised["clauses"] = {"leverage": "3.75x"}
        docs[1].update(revised)
        rechecked = trial(priorCells=prior)
        new = _cells(rechecked)
        assert rechecked["recheckedCount"] == 1 and rechecked["bulkOfferAllowed"] is False
        assert all(new[i]["reused"] and new[i]["resultId"] == old[i]["resultId"] for i in (0, 2))
        assert not new[1]["reused"] and new[1]["resultId"] != old[1]["resultId"]
        assert new[1]["replacedPriorResultId"] == old[1]["resultId"]
        assert (new[1]["status"], new[1]["valueText"]) == ("found", "3.75x")
        assert new[3:] == old[3:]
        assert request("POST", TRIAL, body, as_token=live.reader)[::2] == (403, FORBIDDEN)


def test_trial_refuses_unsafe_definitions(live, host, monkeypatch, definition, docs):
    with _read_only(live, host, monkeypatch) as (request, statements):
        post = partial(request, "POST", TRIAL)
        body = {"definition": definition, "documents": docs}
        scripted = definition | {"suggestedText": "<script>"}
        status, _, raw = post(body | {"definition": scripted})
        assert status == 422 and json.loads(raw)["error"] == "executable_content_forbidden"
        block = definition["blocks"][0]
        block["methodRef"] = {"methodId": "ll-2-loan-grid", "methodVersion": "MV-1"}
        status, _, raw = post(body)
        assert status == 422 and json.loads(raw)["error"] == "method_unavailable"
        binding = {"slot": "evidence", "from": "block:leverage", "expectedKind": "evidence_list"}
        block.update(methodRef=None, inputBindings=[binding])
        status, _, raw = post(body)
        assert status == 422 and json.loads(raw)["error"] == "cycle_detected"
        assert all("connector_observations" not in sql for sql in statements)
