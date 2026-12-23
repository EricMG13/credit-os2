"""HTTP acceptance tests for IQ Slice 2 Task 5b (Order 1 routes & PD-18 serializers)."""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import zlib
from contextlib import ExitStack, closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from library_fixtures import make_run
from test_iq_http_answer_key import NOW, Case, _badge, _ok, _read_replies

from deploy_workflow import update_library
from deploy_workflow.accounts import store as accounts
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from react_frontend import iq as iq_routes

DIGEST = "d" * 64
EARLY = "2025-10-02T09:00:00+00:00"
MID = "2025-10-02T11:00:00+00:00"
LATE = "2025-10-02T13:00:00+00:00"
HOLD_MD = "Final Action Bias: Core Hold."
WATCH_MD = "Final Action Bias: Watchlist."
NONE_COMP = {"kind": "none", "text": "No model call to compare"}


@dataclass(frozen=True)
class _Spec:
    folder: str
    issuer_id: str
    name: str
    as_of: str = "2025-09-30"
    pathway: str = "credit_snapshot"
    case_kind: str | None = "public"
    cp6_md: str | None = None


@pytest.fixture(name="app")
def _app_fixture(tmp_path: Path, monkeypatch: Any) -> Any:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    csp = '<meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
    (web / "index.html").write_text(f"<html><head>{csp}</head><body></body></html>")
    monkeypatch.setattr(iq_routes, "_now", lambda: NOW)
    with ExitStack() as cleanup:

        def start(scenario: str | None = "base", *, listen: bool = True) -> Case:
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            if scenario is not None:
                case.publish(scenario)
            return case.serve() if listen else case

        yield start


def _spy_payload(monkeypatch: Any) -> list[str]:
    real_payload, seen = library_store.get_run_payload, []

    def spy(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
        seen.append(folder)
        return real_payload(db, folder)

    monkeypatch.setattr(library_store, "get_run_payload", spy)
    return seen


def _comp(
    kind: str, code: str | None = None, val: str | None = None, word: str | None = None
) -> dict[str, Any]:
    if kind == "none":
        return NONE_COMP
    if kind == "agrees":
        t = f"Agrees with the model: {word}"
        return {"kind": kind, "direction": code, "text": t, "computed": True}
    t = f"Differs from the model: analyst {word}, model {val}"
    return {"kind": kind, "analyst": code, "modelValue": val, "text": t, "computed": True}


def _cp6(body: str, *, heading: str = "Action bias", bottom: str = "Committee view.") -> str:
    return (
        "# CP-6 handoff\n\n## Request\nTest.\n\n## Findings\n\n"
        f"### Bottom line\n\n{bottom}\n\n### {heading}\n\n{body}\n\n## Sources\n- fixture\n"
    )


def _publish(case: Any, specs: list[_Spec], *, checked: bool = True) -> None:
    for spec in specs:
        mods = ("CP-0", "CP-1") if spec.cp6_md is None else ("CP-0", "CP-1", "CP-6")
        answers = {} if spec.cp6_md is None else {"CP-6": spec.cp6_md}
        run_dir = make_run(
            case.layout.engine,
            spec.folder,
            issuer_id=spec.issuer_id,
            issuer_name=spec.name,
            as_of=spec.as_of,
            pathway=spec.pathway,
            case_kind=spec.case_kind or "public",
            modules=mods,
            answers=answers,
        )
        if spec.case_kind is None:
            wf_path = run_dir / "workflow.json"
            wf = json.loads(wf_path.read_text(encoding="utf-8"))
            del wf["run"]["case_kind"]
            wf_path.write_text(json.dumps(wf), encoding="utf-8")
    published = update_library.update_library(case.layout.engine)
    if published.excluded:
        raise AssertionError(f"Excluded fixture runs: {published.excluded}")
    if not checked:
        with closing(sqlite3.connect(case.library_path)) as db, db:
            db.execute("DELETE FROM meta WHERE key = 'case_kind_checked_by'")


def _patch_cp6_output(case: Any, folder: str, **changes: Any) -> None:
    with closing(sqlite3.connect(case.library_path)) as db, db:
        q = "SELECT payload_zlib FROM run_payloads WHERE folder=?"
        row = db.execute(q, (folder,)).fetchone()
        payload = json.loads(zlib.decompress(row[0]))
        cp6_id = payload["run"]["modules"]["CP-6"]["default"]
        if changes.pop("drop_handoff", False):
            payload["handoffs"].pop(payload["outputs"][cp6_id]["sha256"], None)
        payload["outputs"][cp6_id].update(changes)
        packed = zlib.compress(json.dumps(payload).encode("utf-8"))
        db.execute("UPDATE run_payloads SET payload_zlib=? WHERE folder=?", (packed, folder))


def _insert_rec(case: Any, folder: str, grade: str | None, **opts: Any) -> int:
    with closing(sqlite3.connect(case.library_path)) as db:
        q = "SELECT issuer_key, as_of, delivery_sha256, case_kind FROM runs WHERE folder = ?"
        row = db.execute(q, (folder,)).fetchone()
    dkey = opts.get("issuer_key", "id:xp")
    key, as_of, digest, case_kind = row or (dkey, "2025-03-31", DIGEST, "public")
    author_id = opts.get("author_id", case.sessions[opts.get("who", "a")][0].id)
    wb = opts.get("withdrawn_by")
    wb_id = case.sessions[wb][0].id if wb is not None else None
    wat = LATE if wb_id is not None else None
    with closing(sqlite3.connect(case.iq_path)) as db, db:
        topic = db.execute("SELECT id FROM topics WHERE key = ?", (key,)).fetchone()
        if topic is None:
            topic = db.execute(
                "INSERT INTO topics (key, rev, kind) VALUES (?, 1, 'issuer') RETURNING id", (key,)
            ).fetchone()
        cols = (
            "topic_id, kind, author_id, grade, run_id, run_as_of, run_digest, run_case_kind,"
            " label, state, committed_at, rev, withdrawn_by, withdrawn_at, withdrawn_reason"
        )
        head = (topic[0], "recommendation", author_id, grade, folder, as_of, digest, case_kind)
        mid = (opts.get("label", "public"), opts.get("state", "published"))
        tail = (opts.get("committed_at", EARLY), 1, wb_id, wat, opts.get("withdrawn_reason"))
        sql = f"INSERT INTO inputs ({cols}) VALUES ({','.join('?' * 15)}) RETURNING id"
        return int(db.execute(sql, head + mid + tail).fetchone()[0])


def test_5a_all_nine_action_biases_over_http(app: Any) -> None:
    ow_uw = ("Add / Increase", "Overweight", "Reduce / Trim", "Exit", "Avoid", "Underweight")
    mw = ("Starter Position", "Core Hold", "Neutral")
    biases = [(b, True) for b in ow_uw] + [(b, False) for b in mw]
    case = app(None, listen=False)
    _publish(
        case,
        [
            _Spec(f"R{i}", f"X{i}", f"Ex {i}", cp6_md=_cp6(f"Final Action Bias: {b}."))
            for i, (b, _) in enumerate(biases, 1)
        ],
    )
    case.serve()
    for i in range(1, len(biases) + 1):
        _insert_rec(case, f"R{i}", "MW")
    marks = case.marks()
    for i, (bias, differs) in enumerate(biases, 1):
        folder = f"R{i}"
        assert marks["issuers"][folder] == _badge(
            "recommendation", "a", differs=differs, has=True, needs=False
        )
        assert marks["runs"][folder] == _badge(
            "recommendation", "a", differs=differs, latestRun=folder
        )
        expected = (
            _comp("differs", "MW", bias, "Market weight")
            if differs
            else _comp("agrees", "MW", word="Market weight")
        )
        assert case.overview(folder)["leading"]["comparison"] == expected


def test_5a_curated_run_key_reads_cp6_model_call(app: Any) -> None:
    case, f = app(None, listen=False), "tdg-guidance-001"
    _publish(case, [_Spec(f, "TDG", "TransDigm Group", cp6_md=_cp6(HOLD_MD))])
    with closing(sqlite3.connect(case.library_path)) as db:
        row = db.execute("SELECT run_key FROM runs WHERE folder = ?", (f,)).fetchone()
        q = "SELECT payload_zlib FROM run_payloads WHERE folder = ?"
        raw = db.execute(q, (f,)).fetchone()[0]
    payload = json.loads(zlib.decompress(raw))
    cp6_id = payload["run"]["modules"]["CP-6"]["default"]
    assert row == ("tdg-guidance",) and payload["outputs"][cp6_id]["run"] == "tdg-guidance"
    case.serve()
    _insert_rec(case, f, "Modest OW")
    marks = case.marks()
    assert marks["issuers"][f]["differs"] is True and marks["runs"][f]["differs"] is True
    comp = case.overview(f)["leading"]["comparison"]
    assert comp == _comp("differs", "OW", "Core Hold", "Overweight")


def test_5b_non_comparable_cp6_returns_no_model_call(app: Any) -> None:
    sizing = _cp6("Final Sizing Posture: Include.", heading="Portfolio posture")
    cases = (
        ("B1", "credit_snapshot", _cp6(WATCH_MD), None),
        ("B2", "credit_snapshot", _cp6("Final Action Bias: Requires More Work."), None),
        ("B3", "credit_snapshot", _cp6("Final Action Bias: Strong Buy."), None),
        ("B4", "credit_snapshot", sizing, None),
        ("B5", "portfolio_decision", sizing, None),
        ("B6", "credit_snapshot", _cp6(HOLD_MD, bottom="Not assessable: missing data."), None),
        ("B7", "credit_snapshot", _cp6(HOLD_MD), {"state": {"declared": "Blocked"}}),
        ("B8", "credit_snapshot", _cp6(HOLD_MD), {"state": {"established": False}}),
        ("B9", "credit_snapshot", None, None),
        ("B10", "credit_snapshot", _cp6(HOLD_MD), {"parseError": "broken"}),
        ("B11", "credit_snapshot", _cp6(HOLD_MD), {"drop_handoff": True}),
        ("B12", "credit_snapshot", _cp6("No bias line recorded."), None),
        ("B13", "credit_snapshot", _cp6(f"{HOLD_MD}\n\nFinal Action Bias: Avoid."), None),
    )
    case = app(None, listen=False)
    _publish(
        case,
        [
            _Spec(f, f"X{i}", f"I {i}", pathway=pw, cp6_md=md)
            for i, (f, pw, md, _) in enumerate(cases, 1)
        ],
    )
    for folder, _, _, patch in cases:
        if patch is not None:
            _patch_cp6_output(case, folder, **patch)
    case.serve()
    for folder, _, _, _ in cases:
        _insert_rec(case, folder, "MW")
    marks = case.marks()
    for folder, _, _, _ in cases:
        assert not marks["issuers"][folder]["differs"] and not marks["runs"][folder]["differs"]
        comp = case.overview(folder)["leading"]["comparison"]
        assert comp == NONE_COMP and "computed" not in comp


def test_5d_section_6_2_worked_examples_byte_for_byte(app: Any) -> None:
    starter = _cp6("Final Action Bias: Starter Position.")
    examples = (
        ("E1", "Modest UW", _cp6(HOLD_MD), True, "differs", "UW", "Core Hold", "Underweight"),
        ("E2", "Modest UW", _cp6(WATCH_MD), False, "none", None, None, None),
        ("E3", "Modest OW", starter, True, "differs", "OW", "Starter Position", "Overweight"),
        ("E4", "MW", starter, False, "agrees", "MW", None, "Market weight"),
    )
    case = app(None, listen=False)
    _publish(
        case,
        [_Spec(f, f"X{i}", f"Ex {i}", cp6_md=md) for i, (f, _, md, *_) in enumerate(examples, 1)],
    )
    case.serve()
    for folder, grade, *_ in examples:
        _insert_rec(case, folder, grade)
    marks = case.marks()
    for folder, _, _, differs, kind, code, model_val, word in examples:
        assert marks["issuers"][folder]["differs"] is differs
        assert case.overview(folder)["leading"]["comparison"] == _comp(kind, code, model_val, word)


def test_5e_order1_leader_followers_replaced_withdrawn_and_disabled(app: Any) -> None:
    case = app(None, listen=False)
    _publish(case, [_Spec("P2", "XP", "Example P", cp6_md=_cp6(HOLD_MD))])
    case.serve()
    _ok(case.add("P2", "Note on P2", who="a"))
    ow_id = _insert_rec(case, "P2", "Modest OW", who="a", committed_at="2025-10-02T12:30:00+02:00")
    tie_low = _insert_rec(case, "P2", "Modest UW", who="a", committed_at=MID)
    tie_high = _insert_rec(case, "P2", "Strong OW", who="b", committed_at=MID)
    _insert_rec(case, "P2", "Strong UW", who="a", state="replaced", committed_at=LATE)
    gone_id = _insert_rec(
        case,
        "P2",
        "Strong UW",
        state="withdrawn",
        committed_at=LATE,
        withdrawn_by="admin",
        withdrawn_reason="superseded",
    )
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["b"][0].id)

    assert case.marks()["issuers"]["P2"] == _badge(
        "recommendation", "b", differs=True, others=1, has=True, needs=False
    )
    p2 = case.overview("P2")
    assert [n["text"] for n in p2["notes"]] == ["Note on P2"] and p2["withdrawn"] == []
    lead = p2["leading"]
    assert lead["leader"]["id"] == tie_high and lead["leader"]["grade"] == "Strong OW"
    assert "text" not in lead["leader"] and "figuresUnchecked" not in lead["leader"]
    assert [f["id"] for f in lead["followers"]] == [tie_low, ow_id]
    f0, f1 = lead["followers"]
    assert f0["agrees"] is False and f0["label"] == "Differs: Modest UW, Analyst A"
    assert f1["agrees"] is True and f1["label"] == "Agrees: Modest OW, Analyst A"
    assert [w["id"] for w in lead["withdrawn"]] == [gone_id]
    w0 = lead["withdrawn"][0]
    assert "grade" not in w0 and "text" not in w0
    assert w0["reason"] == "superseded"
    assert w0["withdrawnBy"] == {"name": "Desk A", "initials": "DA"}


def test_5e_empty_withdrawn_only_and_missing_run(app: Any) -> None:
    case = app(None, listen=False)
    e0 = _Spec("E0", "XE", "Ex E", cp6_md=_cp6(HOLD_MD))
    w0 = _Spec("W0", "XW", "Ex W", cp6_md=_cp6(HOLD_MD))
    _publish(case, [e0, w0])
    case.serve()
    _insert_rec(
        case, "W0", "MW", who="a", state="withdrawn", withdrawn_by="a", withdrawn_reason="retracted"
    )
    assert case.marks()["issuers"]["E0"] == _badge(has=False, needs=True)
    assert case.marks()["issuers"]["W0"] == _badge(has=False, needs=True)
    assert case.overview("E0")["leading"] is None
    w0_lead = case.overview("W0")["leading"]
    assert w0_lead["leader"] is None and w0_lead["comparison"] is None
    assert w0_lead["followers"] == [] and len(w0_lead["withdrawn"]) == 1
    assert "grade" not in w0_lead["withdrawn"][0]

    _insert_rec(case, "E_MISS", "Modest OW", issuer_key="id:xe", who="a", committed_at=EARLY)
    assert case.marks()["issuers"]["E0"] == _badge(
        "recommendation", "a", dashed=True, differs=True, has=True, needs=True
    )
    e0_lead = case.overview("E0")["leading"]["leader"]
    assert not e0_lead["runAvailable"] and not e0_lead["onThisRun"]
    assert e0_lead["runAsOf"] == "2025-03-31"


def test_5f_and_5g_row_5_2_cases(app: Any) -> None:
    cases = (
        ("P2", WATCH_MD, HOLD_MD, False, True, False),
        ("P1", HOLD_MD, WATCH_MD, True, False, True),
    )
    for rec_run, p1_md, p2_md, dashed, p2_diff, needs in cases:
        case = app(None, listen=False)
        p1 = _Spec("P1", "XP", "Example P", as_of="2025-06-30", cp6_md=_cp6(p1_md))
        p2 = _Spec("P2", "XP", "Example P", as_of="2025-09-30", cp6_md=_cp6(p2_md))
        _publish(case, [p1, p2])
        case.serve()
        _insert_rec(case, rec_run, "Modest UW")
        marks = case.marks()
        assert marks["issuers"]["P2"] == _badge(
            "recommendation", "a", dashed=dashed, differs=p2_diff, has=True, needs=needs
        )
        assert marks["runs"]["P2"] == _badge(
            "recommendation", "a", dashed=dashed, differs=p2_diff, latestRun="P2"
        )
        expected_p1 = (
            _badge(latestRun="P2", differs=False)
            if rec_run == "P2"
            else _badge("recommendation", "a", dashed=False, differs=True, latestRun="P2")
        )
        assert marks["runs"]["P1"] == expected_p1
        june, sept = case.overview("P1")["leading"], case.overview("P2")["leading"]
        exp_as_of = "2025-09-30" if rec_run == "P2" else "2025-06-30"
        assert june["leader"]["runAsOf"] == exp_as_of and sept["leader"]["runAsOf"] == exp_as_of
        assert june["leader"]["onThisRun"] is (rec_run == "P1")
        assert sept["leader"]["onThisRun"] is (rec_run == "P2")
        rec_ov, other_ov = (sept, june) if rec_run == "P2" else (june, sept)
        assert rec_ov["comparison"]["kind"] == "differs" and other_ov["comparison"] == NONE_COMP


def test_5j_and_5k_d1016_private_label_and_case_kind_isolation(app: Any) -> None:
    specs = [
        _Spec("P1", "XP", "Example P", as_of="2025-06-30", cp6_md=_cp6(HOLD_MD)),
        _Spec("P2", "XP", "Example P", as_of="2025-09-30", cp6_md=_cp6(HOLD_MD)),
        _Spec("Q1", "XQ", "Ex Q", case_kind="private", cp6_md=_cp6("Final Action Bias: Avoid.")),
        _Spec("N1", "XN", "Example N", case_kind=None, cp6_md=_cp6(HOLD_MD)),
        _Spec("U1", "XU", "Example U", case_kind="synthetic", cp6_md=_cp6(HOLD_MD)),
    ]
    left, right = app(None, listen=False), app(None, listen=False)
    for case in (left, right):
        _publish(case, specs)
        case.serve()
        _insert_rec(case, "P1", "Modest UW", who="a", committed_at=EARLY)
        _insert_rec(case, "N1", "MW", who="a", committed_at=EARLY)
    _insert_rec(right, "P2", "Strong OW", who="b", label="private", committed_at=LATE)
    _insert_rec(right, "Q1", "Strong OW", who="b", label="private", committed_at=LATE)
    _insert_rec(right, "U1", "Strong OW", who="b", label="private", committed_at=LATE)

    assert left.marks()["issuers"]["N1"] == _badge(
        "recommendation", "a", differs=False, has=True, needs=False
    )
    assert left.overview("N1")["leading"]["leader"]["grade"] == "MW"
    routes = ("P1", "P2", "Q1", "N1", "U1")
    assert _read_replies(left, routes) == _read_replies(right, routes)

    unchecked = app(None, listen=False)
    _publish(unchecked, [specs[3]], checked=False)
    unchecked.serve()
    _insert_rec(unchecked, "N1", "MW", label="private", committed_at=EARLY)
    assert unchecked.marks()["issuers"]["N1"] == _badge(has=False, needs=True)
    assert unchecked.overview("N1")["leading"] is None


def test_5j_private_run_not_unpacked_for_public_rec(app: Any, monkeypatch: Any) -> None:
    case = app(None, listen=False)
    p1 = _Spec("P1", "XP", "Ex P", as_of="2025-06-30", cp6_md=_cp6(HOLD_MD))
    p2 = _Spec("P2", "XP", "Ex P", case_kind="private", cp6_md=_cp6("Final Action Bias: Avoid."))
    _publish(case, [p1, p2])
    case.serve()
    _insert_rec(case, "P1", "MW")
    seen = _spy_payload(monkeypatch)
    marks = case.marks()
    assert seen == ["P1"] and not marks["issuers"]["P2"]["differs"]
    assert not marks["runs"]["P2"]["differs"]
    seen.clear()
    assert case.overview("P2")["leading"]["comparison"] == NONE_COMP and seen == []


def test_5l_5m_reader_fail_closed(app: Any, monkeypatch: Any, caplog: Any) -> None:
    case = app(None, listen=False)
    p1 = _Spec("P1", "XP", "Example P", as_of="2025-06-30", cp6_md=_cp6(WATCH_MD))
    p2 = _Spec("P2", "XP", "Example P", as_of="2025-09-30", cp6_md=_cp6(HOLD_MD))
    r1 = _Spec("R1", "XR", "Example R", cp6_md=_cp6(HOLD_MD))
    _publish(case, [p1, p2, r1])
    case.serve()
    _ok(case.add("R1", "Net debt is $450m", who="a"))
    _insert_rec(case, "P1", "Modest UW", who="a", committed_at=EARLY)

    reader_view = case.overview("P1", who="reader")
    assert reader_view["canWrite"] is False and reader_view["canNote"] is False
    assert reader_view["leading"]["leader"]["grade"] == "Modest UW"
    assert not re.search(r"\$[0-9]", json.dumps(reader_view))
    r1_view = case.overview("R1")
    assert r1_view["notes"][0]["text"] == "Net debt is $450m"
    assert r1_view["notes"][0]["figuresUnchecked"] is True
    for word in ("price", "hold", "charge", "budget", "balance"):
        assert word not in json.dumps(r1_view).lower()

    real_payload = library_store.get_run_payload
    interleaved = False

    def racing_payload(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
        nonlocal interleaved
        if not interleaved and folder == "P2":
            interleaved = True
            _patch_cp6_output(case, "P2", state={"declared": "Blocked"})
        return real_payload(db, folder)

    with monkeypatch.context() as payload_patch:
        seen = _spy_payload(payload_patch)
        case.marks()
        assert sorted(seen) == ["P1", "P2"]
        seen.clear()
        assert case.overview("R1") and seen == []
        assert case.overview("P1") and seen == ["P1"]

        payload_patch.setattr(library_store, "get_run_payload", racing_payload)
        assert case.overview("P2")["leading"]["comparison"]["kind"] == "differs" and interleaved

    _assert_missing_author_and_bad_grade(case, caplog)


def _assert_missing_author_and_bad_grade(case: Any, caplog: Any) -> None:
    bad_id = _insert_rec(case, "R1", "MW", author_id=999, committed_at=LATE)
    former = {"name": "Former account", "initials": "FA"}
    badge = _badge("recommendation", others=1) | former
    with caplog.at_level(logging.WARNING, logger=iq_routes.__name__):
        marks = case.get("/marks", who="reader")
        assert marks["issuers"]["R1"] == badge | {"has": True, "needs": False}
        assert marks["runs"]["R1"] == badge | {"latestRun": "R1"}
        leader = case.overview("R1", who="reader")["leading"]["leader"]
        assert leader["id"] == bad_id and leader["author"] == former and leader["mine"] is False
    assert "IQ author account missing: 999" in caplog.messages

    # A missing follower still fails closed on Overview, where alignment needs its name.
    _insert_rec(case, "R1", "MW", committed_at=LATE)
    failed = (500, {"error": "the service failed; see its log"})
    with caplog.at_level(logging.ERROR):
        caplog.clear()
        assert case.call("GET", "/inputs?run=R1", who="reader")[:2] == failed
    assert any(r.exc_info and r.exc_info[0] is KeyError for r in caplog.records)

    with closing(sqlite3.connect(case.iq_path)) as db, db:
        db.execute(
            "UPDATE inputs SET author_id=?, grade='Hold' WHERE id=?",
            (case.sessions["a"][0].id, bad_id),
        )
    with caplog.at_level(logging.ERROR):
        caplog.clear()
        assert case.call("GET", "/marks", who="reader")[:2] == failed
        assert case.call("GET", "/inputs?run=R1", who="reader")[:2] == failed
    assert [r.exc_info[0] for r in caplog.records if r.exc_info] == [ValueError, ValueError]
