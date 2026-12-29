"""Frozen EX-60B-06 through EX-60B-08 against the real catalogue."""

import ast
from dataclasses import replace
from pathlib import Path

import pytest
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, app, host
from test_iq_60a_validation import _block

from deploy_workflow.iq import app_store, app_trial
from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError

__all__ = ["app", "host"]


@pytest.fixture
def definition(app):
    return dict(app, blocks=[_block("leverage", "evidence_link", 0, "")], inputs=[])


@pytest.fixture
def docs():
    return [
        {
            "docId": f"L{i}",
            "revision": "rev-1",
            "label": f"Loan {i}",
            "contentSha256": str(i) * 64,
            "access": "permitted",
            "readability": "unreadable" if i == 2 else "readable",
            "clauses": {"leverage": None if i == 1 else "4.50x"},
        }
        for i in range(1, 6)
    ]


@pytest.fixture
def run(host, definition, docs):
    host.execute("PRAGMA query_only = ON")
    writes = host.total_changes
    inputs = {
        "definition": definition,
        "documents": docs,
        "actor": ALICE,
        "authority": AUTH,
        "now": NOW,
        "hmac_key": b"offline-fixture",
    }

    def evaluate(**changes):
        try:
            return app_trial.evaluate_trial_grid(host, **(inputs | changes))
        finally:
            assert host.total_changes == writes
            assert not host.in_transaction

    return evaluate


def _cells(grid):
    return [row["cells"][0] for row in grid["rows"]]


def _confirm(grid):
    prior = {row["docId"]: {c["blockId"]: dict(c) for c in row["cells"]} for row in grid["rows"]}
    return dict(prior_cells=prior, trial_receipt=grid["trialReceipt"], trial_confirmed=True)


def test_ex_60b_06_trial_cap_and_states(run):
    grid = run()
    assert grid["columns"] == ["leverage"]
    assert (grid["trialLimit"], grid["trialCount"], grid["remainingCount"]) == (3, 3, 2)
    assert grid["modelCalls"] == 0 and grid["trialReceipt"] and not grid["bulkOfferAllowed"]
    assert [row["rowStatus"] for row in grid["rows"][3:]] == ["queued_for_bulk"] * 2
    assert [(c["status"], c["statusLabel"], c["valueText"]) for c in _cells(grid)] == [
        ("absent_full_search", "Absent in fully searched document", None),
        ("unreadable_evidence", "Unreadable evidence", None),
        ("found", "Found", "4.50x"),
        ("not_attempted", "Not attempted", None),
        ("not_attempted", "Not attempted", None),
    ]
    assert all(c["depHash"] is None and c["resultId"] is None for c in _cells(grid)[3:])


def test_ex_60b_07_refused_and_positive_confirmation(run, docs, definition):
    denied = [dict(docs[0], access="denied", clauses={"leverage": "withheld"}), *docs[1:]]
    cells = _cells(run(documents=denied))
    assert (cells[0]["status"], cells[0]["statusLabel"], cells[0]["valueText"]) == (
        "refused",
        "Refused",
        None,
    )
    assert cells[3]["status"] == "not_attempted"
    confirmation = _confirm(run())
    assert run(**confirmation)["bulkOfferAllowed"] is True
    assert not run(**(confirmation | {"trial_confirmed": False}))["bulkOfferAllowed"]
    assert not run(**confirmation, documents=docs[:3])["bulkOfferAllowed"]
    assert not run(**confirmation, actor=BOB)["bulkOfferAllowed"]
    definition["statusTaxonomy"]["refused"] = "Access refused"
    assert _cells(run(documents=denied))[0]["statusLabel"] == "Access refused"


@pytest.mark.parametrize("change", ["receipt", "unicode", "resultId", "valueText", "omitted"])
def test_ex_60b_07_reject_tampering_without_changing_results(run, change):
    initial = run()
    submitted = _confirm(initial)
    if change in ("receipt", "unicode"):
        submitted["trial_receipt"] += "0" if change == "receipt" else "é"
    elif change == "omitted":
        del submitted["prior_cells"]
    else:
        submitted["prior_cells"]["L3"]["leverage"][change] = "altered"
    grid = run(**submitted)
    assert grid["bulkOfferAllowed"] is False and grid["recheckedCount"] == 0
    assert grid["trialReceipt"] == initial["trialReceipt"]
    for actual, original in zip(_cells(grid), _cells(initial), strict=True):
        assert all(actual[k] == original[k] for k in ("depHash", "resultId", "status", "valueText"))
        assert "replacedPriorResultId" not in actual
    if change in ("receipt", "unicode"):
        assert all(c["reused"] for c in _cells(grid)[:3])


@pytest.mark.parametrize(
    ("mutation", "status", "value"),
    [
        ({"readability": "unreadable"}, "unreadable_evidence", None),
        ({"clauses": {"leverage": "5.00x"}}, "found", "5.00x"),
        ({"access": "denied"}, "refused", None),
        ({"revision": "rev-2"}, "found", "4.50x"),
        ({"contentSha256": "b" * 64}, "found", "4.50x"),
    ],
)
def test_ex_60b_07_receipt_binds_each_document_field(run, docs, mutation, status, value):
    initial = run()
    docs[2].update(mutation)
    grid = run(**_confirm(initial))
    old, new = _cells(initial)[2], _cells(grid)[2]
    assert grid["bulkOfferAllowed"] is False and grid["trialReceipt"] != initial["trialReceipt"]
    assert new["depHash"] != old["depHash"] and new["resultId"] != old["resultId"]
    assert (new["status"], new["valueText"]) == (status, value)


def test_ex_60b_08_selective_recheck(run, docs):
    initial = run()
    docs[1].update(revision="rev-2", contentSha256="a" * 64, readability="readable")
    docs[1]["clauses"] = {"leverage": "3.75x"}
    docs[3].update(revision="rev-2")
    grid = run(prior_cells=_confirm(initial)["prior_cells"])
    assert grid["recheckedCount"] == 1
    old, new = _cells(initial), _cells(grid)
    for i in (0, 2):
        assert new[i]["reused"] and new[i]["resultId"] == old[i]["resultId"]
    assert not new[1]["reused"] and new[1]["resultId"] != old[1]["resultId"]
    assert new[1]["replacedPriorResultId"] == old[1]["resultId"]
    assert (new[1]["status"], new[1]["valueText"]) == ("found", "3.75x")
    assert new[3:] == old[3:]


@pytest.mark.parametrize(
    "update",
    [
        {"revision": None},
        {"revision": " "},
        {"revision": "rev\x00"},
        {"label": ""},
        {"docId": "L2"},
        {"contentSha256": "A" * 64},
        {"access": []},
        {"readability": "partial"},
        {"clauses": {"leverage": "\x00"}},
        {"clauses": {"bad\x00field": None}},
        {"extra": True},
    ],
)
def test_closed_document_schema(run, docs, update):
    doc = docs[0] | update
    if update == {"revision": None}:
        del doc["revision"]
    with pytest.raises(app_store.AppRefused, match="^invalid_request$") as error:
        run(documents=[doc, *docs[1:]])
    assert error.value.status == 422


def test_definition_and_runtime_refusals(run, definition):
    def unavailable():
        raise AuthorityUnavailableError

    method = {"methodId": "ll-2-loan-grid", "methodVersion": "MV-1"}
    definition["blocks"][0]["methodRef"] = method
    with pytest.raises(app_store.AppRefused, match="^method_unavailable$") as held:
        run(documents=[])
    assert held.value.status == 422
    with pytest.raises(app_store.AppRefused, match="^executable_content_forbidden$"):
        run(definition=dict(definition, suggestedText="<script>"))
    with pytest.raises(app_store.AppForbidden):
        run(actor=replace(ALICE, profile_type="reader"))
    with pytest.raises(app_store.AppUnavailable):
        run(authority=unavailable)
    with pytest.raises(app_store.AppUnavailable):
        run(hmac_key=b"")


def test_no_provider_imports():
    tree = ast.parse(Path(app_trial.__file__).read_text())
    nodes = (node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)))
    imports = {ast.unparse(node) for node in nodes}
    assert imports <= {
        "import hmac",
        "import re",
        "from collections.abc import Mapping",
        "from datetime import datetime",
        "from hashlib import sha256",
        "from sqlite3 import Connection",
        "from typing import NotRequired, TypedDict, TypeGuard, Unpack, cast",
        "from deploy_workflow.iq import app_store, app_validator, connectors",
        "from deploy_workflow.iq.app_catalogue import load_app_catalogue",
        "from deploy_workflow.iq.values import InvalidValue, aware_utc",
        "from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError",
    }
