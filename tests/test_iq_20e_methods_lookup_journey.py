"""Frozen EX-20E-01 through EX-20E-04, using synthetic offline HTTP fixtures."""

import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
from functools import partial
from types import SimpleNamespace

import pytest
from test_iq_10b_e2e_controls import complete, until
from test_iq_20a_readiness import _update_run, no_external_calls
from test_iq_20b_evidence_lookup import _insert, _seal
from test_iq_skill_gate import LOAN_ID, LOAN_METHOD, _write_method, _write_skill
from test_p2_13_evidence_tools import projected

import react_frontend
from deploy_workflow.accounts import store as accounts
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, plugins, skill_gate, skill_prompts, skill_verifications
from deploy_workflow.iq.method_skills import Pair, method_digest, skill_digest
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from proof import iq_scripted_runtime as sdk
from proof import iq_seed

__all__ = ["no_external_calls", "projected"]
pytest_plugins = ["test_iq_10b_e2e_controls"]
ISSUERS = ("id:iss-a", "id:iss-b", "id:iss-c", "id:iss-d")
NAMES = ("Alder Foods", "Birch Rail", "Cedar Logistics", "Dogwood Tiles")
DIMS = {
    "period": "FY2025",
    "event": "Earnings release",
    "eventDate": "2026-09-30",
    "termsVersion": "DOC-X1",
    "instrument": "TLB",
}


def _observe_method(payload, skill_id, expected):
    row = next(row for row in payload["verifiedMethods"] if row["id"] == skill_id)
    assert (row["callable"], row["verificationStatus"], row["label"], row["withheldReason"]) == (
        expected
    )
    assert (row["pluginId"], row["pluginName"], row["name"]) == (
        "leveraged-loans",
        "Leveraged Loans",
        skill_id.split("/")[1],
    )
    return row


def _approve_method(db, admin, sources, skill_id, now):
    digest = skill_digest(sources.skills, skill_id, ())
    assert digest is not None
    pair = Pair(digest, method_digest(LOAN_METHOD, root=sources.root))
    independent_key = b"alpha\n"
    reproduced = (sources.skills / skill_id / "a.md").read_bytes()
    capture = skill_gate.RunCapture(
        pair,
        pair,
        independent_key,
        reproduced,
        reproduced == independent_key,
        now - timedelta(seconds=1),
    )
    reproduction = skill_gate.build_reproduction(capture)
    approval = skill_verifications.Approval(
        skill_id,
        pair,
        11,
        reproduction.key_sha256,
        12,
        reproduction,
        "Independent reproduction passed.",
    )
    return skill_verifications.record(db, admin, approval, now=now)


def test_ex_20e_01_verified_methods_and_stage_catalogue(wave, tmp_path, monkeypatch):
    wave.start("base")
    root, skills, texts = (tmp_path / name for name in ("method", "skills", "texts"))
    sources = plugins.Sources(root, skills, texts, {})
    monkeypatch.setattr(
        skill_gate, "activation_for", partial(skill_gate.activation_for, sources=sources)
    )
    _write_method(root, LOAN_METHOD, b"Review loan covenants.")
    amendment = "leveraged-loans/amendment-check"
    sponsor = "leveraged-loans/sponsor-profile"
    withheld = "leveraged-loans/loan-relative-value"
    for skill_id in (LOAN_ID, amendment, sponsor):
        _write_skill(skills, skill_id)
    assert not wave.rows("SELECT 1 FROM sqlite_master WHERE name='skill_verifications'")
    legacy = wave.call("GET", "/iq/skills")
    assert len(legacy["skills"]) == 28
    kinds = {row["id"]: row["catalogKind"] for row in legacy["skills"]}
    assert kinds["earnings-quality"] == "callable" and kinds["bull-and-bear"] == "catalog_only"
    _observe_method(legacy, LOAN_ID, (True, "not_verified", "unverified", None))
    with closing(accounts.open_db(wave.accounts)) as account_db:
        admin = accounts.account_by_id(account_db, wave.owner.id)
    assert admin is not None and admin.profile_type == "admin"
    now = wave.deps.clock()
    with closing(sqlite3.connect(wave.accounts / "iq.db", isolation_level=None)) as db:
        skill_verifications.create_tables(db)
        loan = _approve_method(db, admin, sources, LOAN_ID, now)
        changed = _approve_method(db, admin, sources, amendment, now)
    _write_skill(skills, amendment, b"Updated amendment check.\n")

    result = wave.call("GET", "/iq/skills")
    assert result["skills"] == legacy["skills"] and len(result["verifiedMethods"]) == 4
    verified = _observe_method(result, LOAN_ID, (True, "verified", "verified", None))
    assert verified["method"] == LOAN_METHOD
    _observe_method(result, sponsor, (True, "not_verified", "unverified", None))
    _observe_method(result, amendment, (True, "changed_since_verified", "unverified", None))
    _observe_method(result, withheld, (False, "withheld", None, "no_text"))
    wire = json.dumps(result)
    assert all(value not in wire for value in (str(tmp_path), loan.pair.skill, changed.pair.skill))


@pytest.fixture
def named_wave(wave, monkeypatch):
    runs = tuple(
        iq_seed._Run(f"{letter}1", f"ISS-{letter}", name, as_of="2026-09-30")
        for letter, name in zip("ABCD", NAMES, strict=True)
    )
    monkeypatch.setitem(iq_seed._SCENARIOS, "20e", runs)
    wave.start("20e")
    return wave


def _chain_request(wave, path, topics, *, skills=("earnings-quality", "liquidity"), **options):
    ids = {
        key: wave.post(f"{path}/evidence-check", {"issuerKey": key})["readinessReceiptId"]
        for key in topics
    }
    return {
        "topics": topics,
        "skills": skills,
        "mode": "grill",
        "readinessReceiptIds": ids,
    } | options


def test_ex_20e_02_six_labelled_steps_and_revocation(named_wave):
    wave = named_wave
    path = f"/sessions/{wave.session()}"
    request = _chain_request(wave, path, ISSUERS[:3])
    plan = wave.post(f"{path}/chains/plan", request)
    chain = wave.post(f"{path}/chains", request, status=201)
    listed = wave.call("GET", f"/iq{path}/chains")["chains"]
    assert len(listed) == 1 and listed[0]["id"] == chain["id"]
    expected = list(zip(ISSUERS[:3], NAMES[:3], strict=True)) * 2
    for payload in (plan, chain, listed[0]):
        assert [(step["topicKey"], step["topicLabel"]) for step in payload["steps"]] == expected

    denied = _chain_request(wave, path, ISSUERS[2:])
    fourth = wave.post(f"{path}/chains", denied, status=201)
    assert fourth["steps"][1]["topicLabel"] == NAMES[3]
    wave.grants("ISS-D")
    visible = wave.call("GET", f"/iq{path}/chains")
    assert [row["id"] for row in visible["chains"]] == [chain["id"]]
    refused = [
        wave.post(f"{path}/chains/plan", denied, status=400),
        wave.post(f"{path}/chains", denied, status=400),
        wave.post(f"{path}/chains/{fourth['id']}/continue", {"rev": fourth["rev"]}, status=409),
    ]
    assert [row["error"] for row in refused] == [
        "unknown_topic",
        "unknown_topic",
        "issuer_access_revoked",
    ]
    assert NAMES[3] not in json.dumps([visible, *refused])


def _revenue_amounts(replies):
    rows = json.loads(replies["facts"])["facts"]
    assert {(row["currency"], row["unit"]) for row in rows} == {("USD", "m")}
    return {(row["metric_key"], row["period"]): Decimal(row["value_exact"]) for row in rows}


def _revenue_answer(replies):
    amounts = _revenue_amounts(replies)
    [filing] = json.loads(replies["passage"])["passages"]
    prior, latest = amounts["revenue", "FY2024"], amounts["revenue", "FY2025"]
    acquired = amounts.get(("acquired_revenue", "FY2025"))
    reported = (latest / prior - 1) * 100
    if acquired is None:
        comparable = "Comparable growth withheld because acquired revenue was not disclosed."
    else:
        growth = ((latest - acquired) / prior - 1) * 100
        comparable = f"Comparable growth: {growth:+.1f}%."
    return (
        f"Reported growth: {reported:+.1f}%. {comparable} "
        f"{filing['body']} ({filing['source_name']}, p. {filing['page_ref']})"
    )


def _ask_revenue(wave, question):
    steps = [
        sdk.TurnStart("t"),
        sdk.Call("facts", "get_facts", {"run_folder": "P1", "issuer_key": "id:xp"}),
        sdk.Call("passage", "search_passages", {"query": "revenue", "issuer_key": "id:xp"}),
        sdk.Barrier(question),
    ]
    wave.scripts[question] = sdk.Script(steps)
    sid = wave.session()
    wave.send(sid, question, topicIds=["id:xp"], cosEnabled=True, webEnabled=False)

    def tool_replies():
        for client in wave.clients:
            for session in client.sessions:
                if question in session.sent and {"facts", "passage"} <= session.answered.keys():
                    return client, session.answered.copy()
        return None

    client, replies = until(tool_replies)
    # Playback waits at the barrier while the scripted model composes from real tool replies.
    steps.extend([sdk.Delta(_revenue_answer(replies)), sdk.Idle()])
    client.release(question)
    complete(wave, sid)
    return wave.call("GET", f"/iq/sessions/{sid}")["messages"][-1], replies


@pytest.mark.parametrize("fact_count", [1])
def test_ex_20e_03_full_answer_over_public_lookup(wave, projected, monkeypatch):
    """Scripted model deltas prove the 20B lookup, persistence and citation pipeline (PS).

    Live LLM reasoning (V4-K13-13) remains HELD (PH).
    """
    case = SimpleNamespace(layout=Layout(wave.root))
    shared = wave.root / "catalog"
    monkeypatch.setattr(
        react_frontend,
        "make_server",
        partial(react_frontend.make_server, shared_catalog_dir=shared),
    )
    monkeypatch.setitem(iq_seed._SCENARIOS, "20e-lookup", (iq_seed._P1,))
    wave.start("20e-lookup")
    digest = _seal(case, projected)
    with closing(open_shared_catalog(shared)) as db:
        with db:
            rows = [
                ("revenue", "FY2024", "1000", "FY2024 filing p. 21"),
                ("revenue", "FY2025", "1120", "FY2025 filing p. 21"),
                ("acquired_revenue", "FY2025", "70", "FY2025 filing p. 32"),
            ]
            _insert(db, "public_lib_facts", ("XP", "P1", digest), rows)
            db.execute(
                "INSERT INTO fts_public_passages VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    "acq",
                    "XP",
                    "P1",
                    digest,
                    "FY2025 filing",
                    "32",
                    "Acquisition contributed USD 70m to FY2025 revenue.",
                ),
            )
        first, first_replies = _ask_revenue(wave, "How did reported and comparable revenue grow?")
        amounts = _revenue_amounts(first_replies)
        prior, reported = amounts["revenue", "FY2024"], amounts["revenue", "FY2025"]
        acquired = amounts["acquired_revenue", "FY2025"]
        assert (prior, reported, acquired) == (Decimal(1000), Decimal(1120), Decimal(70))
        assert (reported - prior) / prior * 100 == Decimal("12.0")
        assert (reported - acquired - prior) / prior * 100 == Decimal("5.0")
        assert first["body"] == (
            "Reported growth: +12.0%. Comparable growth: +5.0%. "
            "Acquisition contributed USD 70m to FY2025 revenue. (FY2025 filing, p. 32)"
        )
        filing_cite = {
            "source": "FY2025 filing",
            "run": "P1",
            "asOf": "2026-09-30",
            "fileId": None,
        }
        with db:
            db.execute("DELETE FROM public_lib_facts WHERE metric_key='acquired_revenue'")
            db.execute(
                "UPDATE fts_public_passages SET body=?",
                ("Acquired revenue amount was not disclosed.",),
            )
        second, second_replies = _ask_revenue(
            wave, "What growth can the filing support without acquisition revenue?"
        )
    [passage] = json.loads(second_replies["passage"])["passages"]
    assert (passage["body"], passage["page_ref"]) == (
        "Acquired revenue amount was not disclosed.",
        "32",
    )
    assert second["body"] == (
        "Reported growth: +12.0%. "
        "Comparable growth withheld because acquired revenue was not disclosed. "
        "Acquired revenue amount was not disclosed. (FY2025 filing, p. 32)"
    )
    assert "+5.0%" not in second["body"]
    assert _revenue_amounts(second_replies) == {
        ("revenue", "FY2024"): Decimal(1000),
        ("revenue", "FY2025"): Decimal(1120),
    }
    assert first["cites"][-1] == second["cites"][-1] == filing_cite


def _plain_ask(wave):
    sid = wave.session()
    question, answer = "What is the financial year?", "The financial year is FY2025."
    wave.scripts[question] = sdk.Script([sdk.TurnStart("t"), sdk.Delta(answer), sdk.Idle()])
    wave.send(sid, question)
    complete(wave, sid)
    read = f"/iq/sessions/{sid}"
    message = wave.call("GET", read)["messages"][-1]
    assert message["body"] == answer and "typedResult" not in message
    assert not message.get("isChainStep") and not message.get("skillIds")
    assert wave.call("GET", f"{read}/chains") == {"chains": []}
    statements = (
        "SELECT 1 FROM iq_view_first WHERE session_id=?",
        "SELECT 1 FROM iq_chain_steps JOIN iq_chains ON iq_chains.id=chain_id WHERE session_id=?",
        "SELECT 1 FROM typed_results WHERE session_id=?",
    )
    for statement in statements:
        assert not wave.rows(statement, sid)


def _set_run_dimensions(wave, folder, dimensions):
    _update_run(
        SimpleNamespace(layout=Layout(wave.root)),
        folder,
        "1" * 64,
        period=dimensions["period"],
        event_date=dimensions["eventDate"],
        terms_version=dimensions["termsVersion"],
        instruments=[dimensions["instrument"]],
        scope="instrument",
    )


def _finish_grill_step(wave, path, chain, topic, *, topic_label=None):
    endpoint = f"{path}/chains/{chain['id']}/continue"
    gate = wave.post(endpoint, {"rev": chain["rev"]}, status=409)
    assert gate["error"] == "view_first_required"
    ready = wave.post(
        endpoint, {"rev": gate["chain"]["rev"], "viewFirst": {"direction": "Review downside."}}
    )
    assert (ready["status"], ready["cause"], ready["messageId"]) == ("needs_you", "confirm", None)
    answer = "Review headroom against the checked terms."
    prompt = skill_prompts.prompt_for("covenants", topic)
    wave.scripts[prompt] = sdk.Script([sdk.TurnStart("t"), sdk.Delta(answer), sdk.Idle()])
    sent = wave.post(endpoint, {"rev": ready["chain"]["rev"], "confirmStepIdx": 0})
    assert (sent["status"], sent["stepIdx"]) == ("running", 0)
    for response in (gate, ready, sent):
        assert response["chain"]["steps"][0].get("topicLabel") == topic_label
    mid = complete(wave, path.rsplit("/", 1)[-1])
    assert mid == sent["messageId"]
    return mid, answer


def test_ex_20e_04_checked_dimensions_and_grill_result(named_wave):
    wave = named_wave
    _plain_ask(wave)
    key = ISSUERS[0]
    _set_run_dimensions(wave, "A1", DIMS)
    sid = wave.session()
    path = f"/sessions/{sid}"
    checked = wave.post(f"{path}/evidence-check", {"issuerKey": key, "scope": "instrument"} | DIMS)
    rid = checked["readinessReceiptId"]
    assert {field: checked["query"][field] for field in DIMS} == DIMS
    request = {
        "topics": [key],
        "skills": ["covenants"],
        "mode": "grill",
        "readinessReceiptId": rid,
    } | DIMS
    assert wave.post(f"{path}/chains/plan", request)["evidenceOutcome"] == "use_run"
    chain = wave.post(f"{path}/chains", request, status=201)
    [(binding,)] = wave.rows(
        "SELECT value FROM meta WHERE key=?", f"chain_readiness_receipts:{chain['id']}"
    )
    assert json.loads(binding) == {key: rid}
    mid, answer = _finish_grill_step(wave, path, chain, key, topic_label=NAMES[0])
    [(result_id, chain_id, step_id, encoded)] = wave.rows(
        "SELECT id, chain_id, step_id, payload_json FROM typed_results WHERE message_id=?", mid
    )
    payload = {"body": answer, "dimensions": DIMS}
    assert (chain_id, step_id, json.loads(encoded)) == (chain["id"], "step-0", payload)
    result = wave.call("GET", f"/iq{path}")["messages"][-1]["typedResult"]
    assert (result["resultId"], result["chainId"], result["stepId"], result["payload"]) == (
        result_id,
        chain_id,
        step_id,
        payload,
    )
    [saved] = wave.call("GET", f"/iq{path}/chains")["chains"]
    assert (saved["steps"][0]["state"], saved["steps"][0]["topicLabel"]) == ("ready", NAMES[0])


def test_same_run_keeps_identical_checks_and_rebinds_changed_dimensions(named_wave):
    wave = named_wave
    key = ISSUERS[0]
    _set_run_dimensions(wave, "A1", DIMS)
    path = f"/sessions/{wave.session()}"
    request = {"topics": [key], "skills": ["covenants"], "mode": "grill"} | DIMS
    check = {"issuerKey": key, "scope": "instrument"} | DIMS
    endpoint = f"{path}/chains"
    first = wave.post(f"{path}/evidence-check", check)["readinessReceiptId"]
    chain = wave.post(endpoint, request | {"readinessReceiptId": first}, status=201)
    duplicate = wave.post(f"{path}/evidence-check", check)["readinessReceiptId"]
    assert wave.post(endpoint, request | {"readinessReceiptId": duplicate})["id"] == chain["id"]

    revised = {"event": "Preliminary earnings release"}
    fresh = wave.post(f"{path}/evidence-check", check | revised)["readinessReceiptId"]
    replacement = wave.post(endpoint, request | revised | {"readinessReceiptId": fresh}, status=201)
    assert replacement["id"] != chain["id"]
    [(binding,)] = wave.rows(
        "SELECT value FROM meta WHERE key=?", f"chain_readiness_receipts:{replacement['id']}"
    )
    assert json.loads(binding) == {key: fresh}


def test_aggregate_step_keeps_only_its_members_dimensions(named_wave):
    wave = named_wave
    alder, birch, cedar = ISSUERS[:3]
    checks = {alder: DIMS, birch: DIMS | {"period": "FY2024"}, cedar: DIMS | {"period": "FY2023"}}
    for folder, dimensions in zip(("A1", "B1", "C1"), checks.values(), strict=True):
        _set_run_dimensions(wave, folder, dimensions)
    operation = wave.call("POST", "/watchlists/save-capability")
    watchlist = wave.call(
        "POST",
        "/watchlists",
        {
            "name": "Core",
            "kind": "issuers",
            "items": [alder, birch],
            "createOperationId": operation["createOperationId"],
        },
        status=201,
    )
    wave.retained_neutral("watchlists", watchlist["id"])
    topic = f"watchlist:{watchlist['id']}"
    path = f"/sessions/{wave.session()}"
    receipts = {
        key: wave.post(
            f"{path}/evidence-check", {"issuerKey": key, "scope": "instrument"} | dimensions
        )["readinessReceiptId"]
        for key, dimensions in checks.items()
    }
    request = {
        "topics": [topic, cedar],
        "skills": ["covenants"],
        "mode": "grill",
        "termsVersion": "DOC-X1",
        "readinessReceiptIds": receipts,
    }
    chain = wave.post(f"{path}/chains", request, status=201)
    assert "topicLabel" not in chain["steps"][0]
    mid, answer = _finish_grill_step(wave, path, chain, topic)
    [(encoded,)] = wave.rows("SELECT payload_json FROM typed_results WHERE message_id=?", mid)
    assert json.loads(encoded) == {
        "body": answer,
        "dimensions": {alder: DIMS, birch: checks[birch]},
    }
    wave.grants("ISS-B")
    saved = wave.call("GET", f"/iq{path}")["messages"][-1]
    assert saved["body"] == "Unavailable" and not saved["typedResult"]["available"]
    assert "payload" not in saved["typedResult"]


def test_session_reads_flag_withholding_from_entitlements(named_wave):
    wave = named_wave
    plain_sid = wave.session()
    plain = f"/iq/sessions/{plain_sid}"
    wave.call("PATCH", plain, {"title": "Unavailable"})
    wave.send(plain_sid, "Unavailable")
    complete(wave, plain_sid)

    sid = wave.session()
    path = f"/sessions/{sid}"
    topic, skill = ISSUERS[3], "set-up-issuer"
    request = _chain_request(wave, path, [topic], skills=[skill], mode="guided")
    chain = wave.post(f"{path}/chains", request, status=201)
    skill_prompt = skill_prompts.prompt_for(skill, topic)
    wave.scripts[skill_prompt] = sdk.Script([sdk.TurnStart("t"), sdk.Barrier("partial-step")])
    sent = wave.post(
        f"{path}/chains/{chain['id']}/continue",
        {"rev": chain["rev"], "viewFirst": {"direction": "Review downside."}},
    )
    assert sent["status"] == "running"
    mid = sent["messageId"]
    until(lambda: skill_prompt in wave.arrivals)
    # Exercise a retained partial answer while the scripted step is held before settlement.
    with wave.deps.store.write() as db:
        chat.append_text(db, mid, "Review the filing.", now=wave.deps.clock())

    wave.grants("ISS-D")
    detail = wave.call("GET", f"/iq{path}")
    [message] = [message for message in detail["messages"] if message["id"] == mid]
    assert message["body"] == "Unavailable" and "typedResult" not in message
    assert message["withheld"] is True and detail["withheld"] is True
    summaries = {item["id"]: item for item in wave.call("GET", "/iq/sessions")["sessions"]}
    assert summaries[sid]["withheld"] is True

    plain_detail = wave.call("GET", plain)
    assert plain_detail["title"] == "Unavailable" and "withheld" not in plain_detail
    assert summaries[plain_sid]["title"] == "Unavailable"
    assert "withheld" not in summaries[plain_sid]
    [prompt] = [message for message in plain_detail["messages"] if message["role"] == "analyst"]
    assert prompt["body"] == "Unavailable" and "withheld" not in prompt
