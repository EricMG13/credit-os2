"""Frozen slice 0 answer key exercised through the connected HTTP service."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest
from library_fixtures import make_run
from test_coverage_idor_http_answer_key import _Client, _mint_accounts, _serving

import react_frontend
from deploy_workflow import http_base, update_library
from deploy_workflow.accounts import store as accounts
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import store as iq_store
from proof import iq_seed
from react_frontend import admission, iq

IQ = "/connected/iq"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
NOTE = "Spoke to management"
FIGURES = "Leverage is 6.2x"
REASON = "wrong issuer"
IDENTITIES = {"a": ("Analyst A", "AA"), "b": ("Analyst B", "AB")}
ENDPOINTS = (
    ("GET", "/inputs?run=P2", None),
    ("GET", "/marks", None),
    ("POST", "/inputs", {"kind": "reviewed", "run": "P2"}),
    ("POST", "/inputs/1/withdraw", {"rev": 1, "reason": REASON}),
    ("GET", "/unmatched", None),
    (
        "POST",
        "/unmatched/1/assign",
        {
            "run": "P2",
            "targetKey": "id:xp",
            "sourceRev": 1,
            "targetTopicId": None,
            "targetRev": None,
            "reason": REASON,
        },
    ),
)


class Case:
    def __init__(self, layout, folder, web, stack):
        self.layout = layout
        self.folder = folder
        self.web = web
        self.stack = stack
        self.sessions = _mint_accounts(folder)

    def publish(self, scenario):
        iq_seed.publish(self.layout, scenario)

    def serve(self, *, sign_in=True):
        self.stack.close()
        options = {"sign_in": True, "accounts_dir": self.folder} if sign_in else {}
        self.server = self.stack.enter_context(_serving(self.layout.root, self.web, **options))
        self.clients = {
            key: _Client(self.server, token if sign_in else None)
            for key, (_, token) in self.sessions.items()
        }
        return self

    def close(self):
        self.stack.close()

    def call(self, method, endpoint, body=None, *, who="a"):
        return self.clients[who].send(method, IQ + endpoint, body)

    def context(self):
        return _ok(self.clients["a"].send("GET", "/connected/context"), 200)

    def get(self, endpoint, *, who="a"):
        return _ok(self.call("GET", endpoint, who=who), 200)

    def overview(self, run, *, who="a"):
        return self.get(f"/inputs?run={run}", who=who)

    def marks(self):
        return self.get("/marks")

    def unmatched(self):
        return self.get("/unmatched", who="admin")

    def add(self, run, text=None, *, who="a", confirmed=True):
        body = {"kind": "reviewed", "run": run}
        if text is not None:
            body = {"kind": "note", "run": run, "text": text, "publicConfirmed": confirmed}
        return self.call("POST", "/inputs", body, who=who)

    def withdraw(self, id_, rev, *, who="a", run=None, reason=None):
        body = {"rev": rev}
        if run is not None:
            body["run"] = run
        if reason is not None:
            body["reason"] = reason
        return self.call("POST", f"/inputs/{id_}/withdraw", body, who=who)

    def assign(self, source, issuer, **changes):
        topic = issuer["topic"]
        body = {
            "run": issuer["run"],
            "targetKey": issuer["key"],
            "sourceRev": source["rev"],
            "targetTopicId": topic["id"] if topic else None,
            "targetRev": topic["rev"] if topic else None,
            "reason": REASON,
        }
        who = changes.pop("who", "admin")
        return self.call("POST", f"/unmatched/{source['id']}/assign", body | changes, who=who)

    @property
    def iq_path(self):
        return self.folder / "iq.db"

    @property
    def library_path(self):
        return self.layout.engine / "library" / "library.db"

    def rows(self, table):
        with closing(sqlite3.connect(self.iq_path)) as db:
            return db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()

    def data(self):
        return tuple(self.rows(table) for table in ("topics", "inputs", "topic_moves", "run_marks"))


@pytest.fixture
def service(tmp_path, monkeypatch):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        """<html><head><meta http-equiv="Content-Security-Policy" """
        """content="connect-src 'none'"></head><body></body></html>"""
    )
    route_module = getattr(react_frontend, "iq", None)
    if route_module is not None:
        monkeypatch.setattr(route_module, "_now", lambda: NOW)
    with ExitStack() as cleanup:

        def start(scenario="base", *, listen=True):
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            if scenario is not None:
                case.publish(scenario)
            return case.serve() if listen else case

        yield start


def _ok(reply, status=201):
    assert reply[0] == status, reply
    return reply[1]


def _error(reply, status, code, *, fields=()):
    assert reply[0] == status, reply
    assert reply[1]["error"] == code
    assert set(reply[1]) == {"error", "message", *fields}
    return reply[1]


def _badge(kind=None, who=None, *, dashed=False, others=0, differs=False, **extra):
    name, initials = IDENTITIES[who] if who else (None, None)
    return {
        "kind": kind,
        "name": name,
        "initials": initials,
        "dashed": dashed,
        "others": others,
        "differs": differs,
        **extra,
    }


def _issuer(listing, run):
    return next(issuer for issuer in listing["issuers"] if issuer["run"] == run)


def _notes(case, run):
    return [row["text"] for row in case.overview(run)["notes"]]


def _read_replies(case, runs):
    return {
        (who, endpoint): case.call("GET", endpoint, who=who)
        for who in ("a", "b", "reader", "admin")
        for endpoint in ("/marks", "/unmatched", *(f"/inputs?run={run}" for run in runs))
    }


def _compare_matched_write_replies(left, right, run, note, *, who):
    # Keep the notes in place for the publication transitions that follow.
    replies = []
    for case in (left, right):
        issuer = _issuer(case.unmatched(), run)
        assigned = case.assign(issuer["topic"], issuer)
        withdrawn = case.withdraw(note["id"], 0, who=who, reason=REASON)
        _error(assigned, 409, "source_matched")
        error = _error(withdrawn, 409, "revision_conflict", fields=("current",))
        assert error["current"] == {"id": note["id"], "rev": 1, "state": "published"}
        replies.append((assigned, withdrawn))
    assert replies[0] == replies[1]
    return replies[0]


def _check_routes(case, status, code, *, who="a", reason=None):
    for method, endpoint, body in ENDPOINTS:
        reply = _error(
            case.call(method, endpoint, body, who=who),
            status,
            code,
            fields=("reason",) if reason else (),
        )
        if reason:
            assert reply["reason"] == reason


def test_s0_1_nothing_written(service):
    case = service()
    assert case.overview("P2") == {
        "run": {"folder": "P2", "asOf": "2025-09-30", "latest": True},
        "canWrite": True,
        "canNote": True,
        "notes": [],
        "withdrawn": [],
        "reviewed": [],
        "leading": None,
    }
    assert case.marks()["issuers"]["P2"] == _badge(has=False, needs=True)
    assert case.overview("P2", who="reader")["canWrite"] is False
    assert case.data() == ([], [], [], [])


def test_s0_2_reviewed_on_latest(service):
    case = service()
    mark = _ok(case.add("P2"))
    assert case.overview("P2")["reviewed"] == [mark]
    marks = case.marks()
    assert marks["issuers"]["P2"] == _badge("reviewed", "a", has=False, needs=False)
    assert marks["runs"]["P2"] == _badge("reviewed", "a", latestRun="P2")
    assert marks["runs"]["P1"] == _badge(latestRun="P2")


def test_s0_3_first_reviewed_201_repeat_200_same_id(service):
    case = service()
    first = _ok(case.add("P2"))
    repeat = _ok(case.add("P2"), 200)
    assert repeat == first and first["id"] == first["rev"] == 1
    assert len(case.rows("inputs")) == 1


def test_s0_4_note_on_older_run(service):
    case = service()
    _ok(case.add("P2"))
    note = _ok(case.add("P1", NOTE, who="b"))
    assert note["text"] == NOTE and note["author"] == {"name": "Analyst B", "initials": "AB"}
    assert note["onThisRun"] and note["runAsOf"] == "2025-06-30"
    marks = case.marks()
    assert marks["runs"]["P1"] == _badge("note", "b", latestRun="P2")
    assert marks["runs"]["P2"] == _badge("note", "b", dashed=True, others=1, latestRun="P2")
    assert marks["issuers"]["P2"] == _badge(
        "note", "b", dashed=True, others=1, has=True, needs=False
    )
    assert case.overview("P2")["notes"] == [note | {"mine": False, "onThisRun": False}]


def test_s0_5_note_with_figures_is_labelled(service):
    case = service()
    note = _ok(case.add("P2", FIGURES, who="b"))
    assert note["text"] == FIGURES and note["figuresUnchecked"] is True
    assert case.overview("P2", who="b")["notes"] == [note]


def test_s0_6_reader_post_is_403_and_stores_nothing(service):
    case = service()
    _error(case.add("P2", NOTE, who="reader"), 403, "forbidden")
    assert case.data() == ([], [], [], [])


def test_s0_7_labels_missing_public_unrecognised_private(service):
    case = service()
    _error(case.add("Q1", NOTE, confirmed=False), 409, "private_case")
    _error(case.add("U1", NOTE), 409, "private_case")
    assert case.data() == ([], [], [], [])
    _ok(case.add("N1", NOTE))
    mark = _ok(case.add("U1"))
    assert mark["id"] == "r1" and mark["rev"] == 1
    assert _ok(case.add("U1"), 200) == mark
    assert len(case.rows("inputs")) == len(case.rows("run_marks")) == 1
    marks = case.marks()
    assert marks["issuers"]["N1"] == _badge("note", "a", has=True, needs=False)
    assert marks["runs"]["N1"] == _badge("note", "a", latestRun="N1")
    assert marks["runs"]["U1"] == _badge("reviewed", "a", latestRun="U1")
    assert marks["issuers"]["U1"] == _badge(has=False, needs=True)


def test_s0_8_private_reviewed_changes_no_issuer_fact(service):
    case = service()
    before = case.marks()
    mark = _ok(case.add("Q1"))
    after = case.marks()
    assert json.dumps(before["issuers"]) == json.dumps(after["issuers"])
    assert after["issuers"]["Q1"] == _badge(has=False, needs=True)
    assert after["runs"]["Q1"] == _badge("reviewed", "a", latestRun="Q1")
    assert case.overview("Q1")["reviewed"] == [mark]
    assert case.overview("P2")["reviewed"] == []


def test_s0_8_two_histories_differ_only_on_q1(service):
    left, right = service(), service()
    _ok(left.add("Q1"))
    reply = left.add("P1", NOTE, who="b")
    note = _ok(reply)
    assert reply == right.add("P1", NOTE, who="b")
    folders = ("P1", "P2", "Q1", "N1", "U1")
    for (who, route), first in _read_replies(left, folders).items():
        second = right.call("GET", route, who=who)
        if route == "/marks":
            assert first != second
            for section in ("issuers", "runs"):
                left_marks, right_marks = first[1][section].copy(), second[1][section].copy()
                if section == "runs":
                    assert left_marks.pop("Q1") != right_marks.pop("Q1")
                assert json.dumps(left_marks) == json.dumps(right_marks)
        elif route == "/inputs?run=Q1":
            assert first != second
        else:
            assert first == second
    _compare_matched_write_replies(left, right, "P2", note, who="b")
    assert left.rows("topics") == right.rows("topics")
    assert left.rows("inputs") == right.rows("inputs")


def _remove_run(case, folder):
    with closing(sqlite3.connect(case.library_path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("DELETE FROM runs WHERE folder = ?", (folder,))


def test_s0_8_after_q1_leaves_nothing_differs(service):
    left, right = service(), service()
    _ok(left.add("Q1"))
    reply = left.add("P1", NOTE, who="b")
    note = _ok(reply)
    assert reply == right.add("P1", NOTE, who="b")
    for case in (left, right):
        _remove_run(case, "Q1")
    assert _read_replies(left, ("P1", "P2", "Q1", "N1", "U1")) == _read_replies(
        right, ("P1", "P2", "Q1", "N1", "U1")
    )
    _compare_matched_write_replies(left, right, "P2", note, who="b")
    absent = left.withdraw("r1", 1, run="Q1")
    _error(absent, 404, "not_found")
    assert absent == right.withdraw("r1", 1, run="Q1") == left.withdraw(999999, 1)
    assert left.rows("topics") == right.rows("topics")
    with closing(sqlite3.connect(left.iq_path)) as db:
        assert db.execute("SELECT run_id, n, state FROM run_marks").fetchall() == [
            ("Q1", 1, "published")
        ]


def test_private_mark_withdraw_needs_its_admitted_run(service):
    case = service()
    _ok(case.add("Q1"))
    before = case.rows("run_marks")
    unknown = case.withdraw(999999, 1)
    _error(unknown, 404, "not_found")
    assert case.withdraw("r1", 1) == case.withdraw("r1", 1, run="P2") == unknown
    _error(case.withdraw("r1", 1, who="b", run="Q1"), 403, "forbidden")
    _error(case.withdraw("r1", 1, who="admin", run="Q1"), 400, "reason_required")
    _remove_run(case, "Q1")
    assert case.withdraw("r1", 1, run="Q1") == unknown
    assert case.rows("run_marks") == before
    case.publish("base")
    assert _ok(case.withdraw("r1", 1, run="Q1"), 200)["id"] == "r1"
    assert case.overview("Q1")["reviewed"] == []


def test_s0_9_stale_note_withdraw_and_history(service):
    case = service()
    note = _ok(case.add("P1", NOTE, who="b"))
    before = case.data()
    conflict = _error(
        case.withdraw(note["id"], 0, who="b", reason=REASON),
        409,
        "revision_conflict",
        fields=("current",),
    )
    assert conflict["current"] == {"id": 1, "rev": 1, "state": "published"}
    assert NOTE not in str(conflict) and REASON not in str(conflict) and case.data() == before
    withdrawn = _ok(case.withdraw(note["id"], 1, who="b", reason=REASON), 200)
    assert set(withdrawn) == {"id", "author", "committedAt", "withdrawnAt", "withdrawnBy", "reason"}
    assert withdrawn["committedAt"] == note["committedAt"]
    assert withdrawn["author"] == note["author"] and withdrawn["reason"] == REASON
    assert case.overview("P1")["withdrawn"] == [withdrawn]
    assert case.overview("P1")["notes"] == []
    assert case.marks()["runs"]["P1"] == _badge(latestRun="P2")


def test_s0_10_admin_needs_a_reason(service):
    case = service()
    note = _ok(case.add("P2", FIGURES, who="b"))
    before = case.data()
    _error(case.withdraw(note["id"], 1, who="admin"), 400, "reason_required")
    assert case.data() == before
    gone = _ok(case.withdraw(note["id"], 1, who="admin", reason=REASON), 200)
    assert gone["reason"] == REASON and "text" not in gone
    with closing(sqlite3.connect(case.iq_path)) as db:
        assert db.execute("SELECT withdrawn_by, withdrawn_reason FROM inputs").fetchall() == [
            (case.sessions["admin"][0].id, REASON)
        ]


def test_s0_11_disabled_author_still_named(service):
    case = service()
    note = _ok(case.add("P2", FIGURES, who="b"))
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["b"][0].id)
    assert case.overview("P2")["notes"] == [note | {"mine": False}]


def test_s0_12_removed_run_still_shows(service):
    case = service()
    _ok(case.add("P1", NOTE, who="b"))
    _remove_run(case, "P1")
    (note,) = case.overview("P2")["notes"]
    assert note["text"] == NOTE and note["runAvailable"] is False
    assert note["runAsOf"] == "2025-06-30"


def test_s0_13_key_change_binds_nothing_until_an_admin_moves(service):
    case = service("named")
    note = _ok(case.add("P0", NOTE))
    before = case.data()
    case.publish("renamed")
    assert case.data() == before and _notes(case, "P0") == _notes(case, "P1") == []
    listing = case.unmatched()
    (source,) = listing["topics"]
    target = _issuer(listing, "P1")
    assert source["key"] == "name:Example P" and [x["id"] for x in source["inputs"]] == [note["id"]]
    assert target == {"run": "P1", "key": "id:x1", "name": "Example P", "topic": None}
    result = _ok(case.assign(source, target), 200)
    assert _notes(case, "P0") == _notes(case, "P1") == [NOTE]
    assert case.unmatched()["topics"] == []
    with closing(sqlite3.connect(case.iq_path)) as db:
        assert db.execute("SELECT key FROM topics ORDER BY id").fetchall() == [
            ("name:Example P",),
            ("id:x1",),
        ]
        assert db.execute("SELECT topic_id FROM inputs").fetchall() == [(result["target"],)]
    assert len(case.rows("topic_moves")) == 1


def test_s0_14_two_tabs_withdraw_one_note(service):
    case = service()
    note = _ok(case.add("P2", NOTE))
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = sorted(
            pool.map(lambda _: case.withdraw(note["id"], 1, reason=REASON), range(2)),
            key=lambda reply: reply[0],
        )
    success = _ok(replies[0], 200)
    conflict = _error(replies[1], 409, "revision_conflict", fields=("current",))
    assert success["reason"] == REASON and "text" not in success
    assert conflict["current"] == {"id": note["id"], "rev": 2, "state": "withdrawn"}
    assert NOTE not in replies[1][2] and REASON not in replies[1][2]


def test_s0_15_no_request_between_and_a_restart(service, caplog):
    case = service("renamed")
    note = _ok(case.add("P1", NOTE))
    with caplog.at_level(logging.INFO):
        caplog.clear()
        case.publish("replaced")
        case.serve()
        assert not any(IQ in record.getMessage() for record in caplog.records)
    new = _ok(case.add("R1", FIGURES, who="b"))
    assert _notes(case, "R1") == [FIGURES]
    listing = case.unmatched()
    (source,) = listing["topics"]
    assert source["key"] == "id:x1" and source["inputs"][0]["id"] == note["id"]
    assert _issuer(listing, "R1") == {
        "run": "R1",
        "key": "id:x2",
        "name": "Example P",
        "topic": {"id": 2, "rev": 1, "inputs": 1},
    }
    assert new["id"] == 2 and case.rows("topic_moves") == []


def test_s0_15_a_returning_key_needs_no_admin(service):
    case = service("renamed")
    _ok(case.add("P1", NOTE))
    case.publish("replaced")
    case.serve()
    _ok(case.add("R1", FIGURES, who="b"))
    before = case.data()
    case.publish("renamed")
    assert _notes(case, "P1") == _notes(case, "P0") == [NOTE]
    assert [topic["key"] for topic in case.unmatched()["topics"]] == ["id:x2"]
    assert case.data() == before and case.rows("topic_moves") == []


@pytest.mark.parametrize(
    ("scenario", "latest", "needs"),
    [("same-day", "P3", True), ("same-day-swapped", "P2", False)],
)
def test_s0_16_same_day_both_orders(service, scenario, latest, needs):
    case = service(scenario)
    _ok(case.add("P2"))
    marks = case.marks()
    assert marks["runs"]["P2"]["latestRun"] == latest
    assert marks["issuers"][latest] == (
        _badge(has=False, needs=True) if needs else _badge("reviewed", "a", has=False, needs=False)
    )


def _three_topics(service):
    case = service("three-names-a")
    for folder in ("A1", "B1", "C1"):
        _ok(case.add(folder, f"Note on {folder}"))
    case.publish("three-names-b")
    return case


def test_s0_17_three_named_moves_into_one_issuer(service):
    case = _three_topics(service)
    listing = case.unmatched()
    first, second, third = listing["topics"]
    assert [topic["id"] for topic in (first, second, third)] == [1, 2, 3]
    assert [topic["key"] for topic in (first, second, third)] == [
        "name:Example P",
        "name:Example P Holdings",
        "name:Curated P",
    ]
    assert [topic["inputs"][0]["text"] for topic in (first, second, third)] == [
        "Note on A1",
        "Note on B1",
        "Note on C1",
    ]
    all_runs = ("A1", "B1", "C1", "D1", "D2", "D3")
    assert len(listing["issuers"]) == 1 and _issuer(listing, "D1")["topic"] is None
    assert all(_notes(case, folder) == [] for folder in all_runs)
    _ok(case.add("D1", NOTE, who="b"))
    target = _issuer(case.unmatched(), "D1")
    assert target["key"] == "id:x1" and target["topic"] == {"id": 4, "rev": 1, "inputs": 1}
    assert all(_notes(case, folder) == [NOTE] for folder in all_runs)
    _ok(case.assign(first, target), 200)
    listing = case.unmatched()
    assert [topic["id"] for topic in listing["topics"]] == [2, 3]
    current = _issuer(listing, "D1")
    assert current["topic"] == {"id": 4, "rev": 2, "inputs": 2}
    stale = _error(case.assign(second, target), 409, "revision_conflict", fields=("current",))
    assert stale["current"] == {"source": {"id": 2, "rev": 1}, "target": {"id": 4, "rev": 2}}
    _ok(case.assign(second, current), 200)
    current = _issuer(case.unmatched(), "D1")
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = sorted(
            pool.map(lambda _: case.assign(third, current), range(2)), key=lambda reply: reply[0]
        )
    _ok(responses[0], 200)
    _error(responses[1], 409, "revision_conflict", fields=("current",))
    listing = case.unmatched()
    current = _issuer(listing, "D1")
    assert current["topic"] == {"id": 4, "rev": 4, "inputs": 4} and listing["topics"] == []
    expected = [NOTE, "Note on C1", "Note on B1", "Note on A1"]
    assert all(_notes(case, folder) == expected for folder in all_runs)
    assert len(case.rows("topic_moves")) == 3
    with closing(sqlite3.connect(case.iq_path)) as db:
        assert db.execute("SELECT key FROM topics ORDER BY id").fetchall() == [
            ("name:Example P",),
            ("name:Example P Holdings",),
            ("name:Curated P",),
            ("id:x1",),
        ]
        assert db.execute("SELECT DISTINCT topic_id FROM inputs").fetchall() == [(4,)]
    _error(case.assign(first, current), 409, "revision_conflict", fields=("current",))
    _error(case.assign(first, current, sourceRev=2), 404, "not_found")
    _error(case.assign(current["topic"], current), 409, "source_matched")
    _error(
        case.assign(first, current, sourceRev=2, targetTopicId=None, targetRev=None),
        409,
        "revision_conflict",
        fields=("current",),
    )


def _fail_library(*_args):
    raise library_store.LibraryStoreError("fixture refused the publication")


def test_s0_18_library_states(service, monkeypatch, caplog):
    case = service()
    _ok(case.add("P2", NOTE))
    case.publish("empty")
    assert case.marks() == {"issuers": {}, "runs": {}}
    assert case.call("GET", "/inputs?run=")[0:2] == (404, {"error": "unknown report"})
    assert [topic["key"] for topic in case.unmatched()["topics"]] == ["id:xp"]
    for status in ("unreadable", "blocked", "absent"):
        with monkeypatch.context() as patch:
            if status == "unreadable":
                patch.setattr(admission, "open_library_ro", _fail_library)
            elif status == "blocked":
                patch.setattr(admission, "admitted_filter", lambda _: admission._BLOCKED_ADMISSION)
            else:
                case.close()
                case.library_path.unlink()
                case.serve()
            caplog.clear()
            _check_routes(case, 409, "library_unavailable", who="admin")
            reports = [
                record
                for record in caplog.records
                if record.name == "react_frontend.iq" and status in record.getMessage()
            ]
            assert len(reports) == len(ENDPOINTS)


def test_s0_19_withdrawn_text_is_in_no_reply(service):
    case = service()
    note = _ok(case.add("P1", NOTE, who="b"))
    _ok(case.withdraw(note["id"], 1, who="b", reason=REASON), 200)
    case.publish("empty")
    listing = case.unmatched()
    (source,) = listing["topics"]
    (row,) = source["inputs"]
    assert row["state"] == "withdrawn" and row["author"] == note["author"]
    assert row["committedAt"] == note["committedAt"] and row["reason"] == REASON
    assert "text" not in row
    for reply in _read_replies(case, ("P1", "P2")).values():
        assert NOTE not in reply[2]
        if reply[0] >= 400:
            assert REASON not in reply[2]
    for rev in (0, 1):
        reply = case.withdraw(note["id"], rev, who="b", reason=REASON)
        error = _error(reply, 409, "revision_conflict", fields=("current",))
        assert error["current"] == {"id": note["id"], "rev": 2, "state": "withdrawn"}
        assert NOTE not in reply[2] and REASON not in reply[2]


def _summary(case, *, contaminate=False):
    client = case.clients["a"]
    served = case.context()
    context = dict(served)
    for field in (
        "run_access",
        "copilot_models",
        "pathway_profiles",
        "submission_caps_usd",
        "bics",
    ):
        context.pop(field, None)
    if not contaminate:
        context.pop("iq_inputs")
    context["run"].update(as_of="2026-11-09", cutoff="2026-11-09")
    context["identity"].update(issuer_id="example-g", issuer_name="Example G")
    context["attachments"]["legal_documents"] = "none"
    sid = _ok(client.send("POST", "/api/submissions"), 200)["id"]
    uploaded = client.raw("POST", f"/api/submissions/{sid}/files?name=source.txt", b"Revenue 100.")
    assert uploaded[0] == 200
    return client.send(
        "POST",
        f"/api/submissions/{sid}/summary",
        {
            "context": context,
            "modules": [],
            "max_turns": 32,
            "level": "basic",
            "model": "gpt",
            "effort": "balanced",
            "submitted_by": "Analyst A",
        },
    )


def test_s0_20_summary_accepted_with_and_without_the_store(service):
    case = service()
    assert case.context()["iq_inputs"] is True
    good = _ok(_summary(case), 200)
    assert good["error"] == "" and good["digest"]
    bad = _ok(_summary(case, contaminate=True), 200)
    assert "iq_inputs" in bad["error"] and not bad.get("digest")
    case.serve(sign_in=False)
    assert case.context()["iq_inputs"] is False
    good = _ok(_summary(case), 200)
    assert good["error"] == "" and good["digest"]


@pytest.mark.parametrize(("endpoint", "who"), [("/marks", "a"), ("/unmatched", "admin")])
def test_s0_21_marks_reads_one_snapshot_during_a_move(service, monkeypatch, endpoint, who):
    case = service("named")
    _ok(case.add("P0", NOTE))
    _ok(case.add("P0", FIGURES, who="b"))
    case.publish("renamed")
    listing = case.unmatched()
    (source,) = listing["topics"]
    target = _issuer(listing, "P1")
    assert [row["id"] for row in source["inputs"]] == [1, 2]
    assert target["topic"] is None
    before = case.call("GET", endpoint, who=who)
    _ok(before, 200)
    writer = iq_store.Store(case.folder)
    original = iq_store.Store._db
    moved = []

    @contextmanager
    def interleave(store, *args):
        with original(store, *args) as db:

            def trace(statement):
                if not moved and statement.startswith("SELECT * FROM inputs ORDER BY id"):
                    # A different connection commits between the reader's topic and input reads.
                    moved.append(
                        writer.move_inputs(
                            source["id"],
                            target["key"],
                            source_rev=source["rev"],
                            target=None,
                            actor_id=case.sessions["admin"][0].id,
                            reason=REASON,
                            now=NOW,
                        )
                    )

            db.set_trace_callback(trace)
            yield db

    with monkeypatch.context() as patch:
        patch.setattr(iq_store.Store, "_db", interleave)
        during = case.call("GET", endpoint, who=who)
    assert len(moved) == 1
    # The reader had already read the topics when the writer committed.
    assert during == before
    assert case.marks()["issuers"]["P1"] == _badge(
        "note", "b", dashed=True, others=1, has=True, needs=True
    )
    after = case.unmatched()
    assert after["topics"] == []
    assert _issuer(after, "P1")["topic"] == {"id": 2, "rev": 1, "inputs": 2}
    assert _notes(case, "P1") == [FIGURES, NOTE]


@pytest.mark.parametrize(
    ("scenario", "reviewed_folder"),
    [
        ("ties-equal", "P2"),
        ("ties-equal-renamed", "P3"),
        ("ties-missing", "P2"),
        ("ties-one-missing", "P2"),
    ],
)
def test_s0_22_same_day_ties(service, scenario, reviewed_folder):
    case = service(scenario)
    # The logical P2 run is in folder P3 when the two folder names are exchanged.
    _ok(case.add(reviewed_folder))
    marks = case.marks()
    assert marks["runs"][reviewed_folder]["latestRun"] == "P2"
    assert marks["issuers"]["P2"] == (
        _badge("reviewed", "a", has=False, needs=False)
        if reviewed_folder == "P2"
        else _badge(has=False, needs=True)
    )


def test_s0_23_409_bodies_by_code(service, monkeypatch):
    case = service()
    note = _ok(case.add("P2", NOTE, who="b"))
    before = case.data()
    _error(
        case.withdraw(note["id"], 0, who="b", reason=REASON),
        409,
        "revision_conflict",
        fields=("current",),
    )
    with monkeypatch.context() as patch:
        patch.setattr(admission, "open_library_ro", _fail_library)
        _error(case.add("P2", NOTE), 409, "library_unavailable")
    _error(case.add("Q1", NOTE), 409, "private_case")
    issuer = _issuer(case.unmatched(), "P2")
    _error(case.assign(issuer["topic"], issuer), 409, "source_matched")
    assert case.data() == before


def test_s0_24_move_into_an_issuer_that_has_a_topic(service):
    case = service("named")
    n1 = _ok(case.add("P0", NOTE))
    case.publish("base")
    n2 = _ok(case.add("P2", FIGURES, who="b"))
    listing = case.unmatched()
    (source,) = listing["topics"]
    issuer = _issuer(listing, "P2")
    assert source["key"] == "name:Example P" and source["inputs"][0]["id"] == n1["id"]
    assert issuer["key"] == "id:xp" and issuer["topic"] == {"id": 2, "rev": 1, "inputs": 1}
    assert _notes(case, "P2") == [FIGURES]
    assert _ok(case.assign(source, issuer), 200) == {"target": 2, "rev": 2}
    second, first = case.overview("P2")["notes"]
    assert (second["id"], first["id"], first["runAvailable"]) == (n2["id"], n1["id"], False)
    assert case.unmatched()["topics"] == []
    assert len(case.rows("topic_moves")) == 1
    with closing(sqlite3.connect(case.iq_path)) as db:
        assert db.execute("SELECT key FROM topics WHERE id = 1").fetchone() == ("name:Example P",)


def test_s0_25_two_histories_one_reply(service):
    left, right = service("named"), service("named")
    first_note = left.add("P0", NOTE)
    _ok(first_note)
    assert first_note == right.add("P0", NOTE)
    before = left.data()
    left.publish("renamed")
    _read_replies(left, ("P0", "P1"))
    assert left.data() == before
    for case in (left, right):
        case.publish("retained-replaced")
        assert case.data() == before
        assert _notes(case, "P0") == _notes(case, "R1") == []
        (source,) = case.unmatched()["topics"]
        assert source["key"] == "name:Example P"
    assert _read_replies(left, ("P0", "P1", "R1")) == _read_replies(right, ("P0", "P1", "R1"))
    next_note = left.add("R1", FIGURES, who="b")
    note = _ok(next_note)
    assert next_note == right.add("R1", FIGURES, who="b")
    moves = []
    for case in (left, right):
        assert _notes(case, "P0") == _notes(case, "R1") == [FIGURES]
        listing = case.unmatched()
        (source,) = listing["topics"]
        issuer = _issuer(listing, "R1")
        assert issuer["key"] == "id:x2"
        moved = case.assign(source, issuer)
        _ok(moved, 200)
        moves.append(moved)
        assert _notes(case, "P0") == _notes(case, "R1") == [FIGURES, NOTE]
    assert moves[0] == moves[1]
    assert left.data() == right.data()
    assert _read_replies(left, ("P0", "R1")) == _read_replies(right, ("P0", "R1"))
    withdrawn = left.withdraw(note["id"], 1, who="b", reason=REASON)
    _ok(withdrawn, 200)
    assert withdrawn == right.withdraw(note["id"], 1, who="b", reason=REASON)
    assert left.data() == right.data()


def test_s0_26_get_routes_issue_no_write(service, monkeypatch):
    case = service()
    _ok(case.add("P2", NOTE))
    _ok(case.add("Q1"))
    before = case.data()
    statements = []
    original = iq_store.Store._db

    @contextmanager
    def traced(store, *args, **kwargs):
        with original(store, *args, **kwargs) as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(iq_store.Store, "_db", traced)
    _read_replies(case, ("P1", "P2", "Q1", "N1", "U1"))
    assert statements
    writes = {"INSERT", "UPDATE", "DELETE", "CREATE", "REPLACE"}
    assert not any(statement.split()[0].upper() in writes for statement in statements)
    assert case.data() == before


def test_s0_26_publisher_scheduler_and_start_up_call_nothing_of_iq(service, monkeypatch):
    case = service()
    _ok(case.add("P2", NOTE))
    _ok(case.add("Q1"))
    before = _library_replies(case)
    publisher_case = service(None, listen=False)
    _published_cases(publisher_case)
    calls = []

    def fail(*_args, **_kwargs):
        calls.append("unexpected IQ call")
        raise RuntimeError("unexpected IQ call")

    original = iq_store.Store

    def open_store(folder):
        result = original(folder)
        for name, member in vars(original).items():
            if callable(member) and name != "__init__":
                monkeypatch.setattr(original, name, fail)
        return result

    monkeypatch.setattr(iq_store, "Store", open_store)
    for name, member in vars(react_frontend.iq).items():
        if (
            getattr(member, "__module__", None) == react_frontend.iq.__name__
            and callable(member)
            and not isinstance(member, type)
        ):
            monkeypatch.setattr(react_frontend.iq, name, fail)
    case.serve()
    for _ in range(2):
        iq_seed.publish(case.layout, "base")
        update_library.update_library(publisher_case.layout.engine)
    intervals = []

    def wait(seconds):
        intervals.append(seconds)
        if len(intervals) == 2:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(react_frontend.service, "time", SimpleNamespace(sleep=wait))
        with pytest.raises(KeyboardInterrupt):
            react_frontend.service._loop(case.server.scheduler)
    assert intervals == [case.server.scheduler.settings.poll_seconds] * 2
    assert calls == []
    # The dispatcher may inspect non-IQ paths, but normal requests must bypass the route.
    assert _library_replies(case) == before
    assert calls == []


def test_iq_store_failure_is_a_logged_500_and_the_library_answers(service, monkeypatch, caplog):
    case = service()
    _ok(case.add("P2", NOTE))

    def fail(*_args):
        raise accounts.StoreError("fixture store failure")

    monkeypatch.setattr(iq_store.Store, "snapshot", fail)
    before = _library_replies(case)
    assert case.call("GET", "/inputs?run=P2")[0] == 500
    traced = [record for record in caplog.records if record.exc_info and IQ in record.getMessage()]
    assert len(traced) == 1
    assert "fixture store failure" in caplog.text and NOTE not in caplog.text
    assert _library_replies(case) == before and before[0][0] == 200


def test_s0_27_unadmitted_runs_change_no_reply(service):
    left = service("three-names-a")
    right = service("three-names-b", listen=False)
    for folder in ("D1", "D2", "D3"):
        iq_seed.hide(right.layout, folder)
    right.serve()
    notes = {}
    for folder in ("A1", "B1", "C1"):
        reply = left.add(folder, f"Note on {folder}")
        notes[folder] = _ok(reply)
        assert reply == right.add(folder, f"Note on {folder}")
        assert "x1" not in reply[2]
    for case in (left, right):
        for folder in ("A1", "B1", "C1"):
            assert _notes(case, folder) == [f"Note on {folder}"]
        listing = case.unmatched()
        assert listing["topics"] == [] and len(listing["issuers"]) == 3
        assert {item["key"] for item in listing["issuers"]} == {
            "name:Example P",
            "name:Example P Holdings",
            "name:Curated P",
        }
        assert all(item["topic"]["inputs"] == 1 for item in listing["issuers"])
    routes = ("A1", "B1", "C1", "D1", "D2", "D3")
    replies = _read_replies(right, routes)
    assert replies == _read_replies(left, routes)
    assert all("x1" not in reply[2] for reply in replies.values())
    writes = _compare_matched_write_replies(left, right, "A1", notes["A1"], who="a")
    assert all("x1" not in reply[2] for reply in writes)
    assert left.data() == right.data()
    with closing(admission.open_library_ro(right.layout)) as db:
        assert [row[0] for row in db.execute("SELECT issuer_key FROM runs")] == ["id:x1"] * 6
    for folder in ("D1", "D2", "D3"):
        iq_seed.admit(right.layout, folder)
    listing = right.unmatched()
    assert len(listing["topics"]) == 3 and len(listing["issuers"]) == 1
    assert _issuer(listing, "D1")["topic"] is None
    assert all(_notes(right, folder) == [] for folder in routes)


def test_admission_change_needs_no_step(service, monkeypatch):
    case = service("renamed", listen=False)
    iq_seed.hide(case.layout, "P1")
    case.serve()
    _ok(case.add("P0", NOTE))
    before = case.data()
    original = iq_store.Store._db
    statements = []

    @contextmanager
    def traced(store, *args, **kwargs):
        with original(store, *args, **kwargs) as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(iq_store.Store, "_db", traced)
    iq_seed.admit(case.layout, "P1")
    listing = case.unmatched()
    assert _issuer(listing, "P1")["key"] == "id:x1"
    assert listing["topics"][0]["key"] == "name:Example P"
    assert case.data() == before
    assert statements and all(
        statement.split()[0] in {"BEGIN", "SELECT", "COMMIT"} for statement in statements
    )


def test_s0_28_mixed_history_two_services(service):
    left, right = service("mixed"), service("mixed")
    _ok(left.add("M2", who="b"))
    for case in (left, right):
        marks = case.marks()
        assert marks["issuers"]["M2"] == _badge(has=False, needs=True)
        assert marks["runs"]["M1"] == _badge(latestRun="M2")
    assert left.marks()["runs"]["M2"] == _badge("reviewed", "b", latestRun="M2")
    assert right.marks()["runs"]["M2"] == _badge(latestRun="M2")
    for case in (left, right):
        _ok(case.add("M1", NOTE))
        marks = case.marks()
        assert marks["issuers"]["M2"] == _badge("note", "a", dashed=True, has=True, needs=False)
        assert marks["runs"]["M1"] == _badge("note", "a", latestRun="M2")
    assert left.marks()["runs"]["M2"] == _badge("note", "a", dashed=True, others=1, latestRun="M2")
    assert right.marks()["runs"]["M2"] == _badge("note", "a", dashed=True, latestRun="M2")
    for section, entries in (("issuers", ("M2",)), ("runs", ("M1",))):
        for entry in entries:
            assert json.dumps(left.marks()[section][entry]) == json.dumps(
                right.marks()[section][entry]
            )


_FIVE = ("G1", "G2", "G3", "G4", "G5")
_KINDS = (None, None, "unrecognised", "", "synthetic")


def _published_cases(case):
    for i, (folder, kind) in enumerate(zip(_FIVE, (None, None, False, "", "synthetic")), 1):
        run = make_run(
            case.layout.engine, folder, issuer_id=f"X{i}", issuer_name="Example G", case_kind=kind
        )
        if i == 1:
            path = run / "workflow.json"
            workflow = json.loads(path.read_text())
            del workflow["run"]["case_kind"]
            path.write_text(json.dumps(workflow))
    published = update_library.update_library(case.layout.engine)
    assert not published.excluded
    assert {row["id"] for row in published.runs} == set(_FIVE)


def _assert_publisher_cases(case):
    with closing(admission.open_library_ro(case.layout)) as db:
        rows = db.execute("SELECT folder, case_kind FROM runs ORDER BY folder")
        assert [tuple(row) for row in rows] == list(zip(_FIVE, _KINDS, strict=True))
        meta = library_store.read_meta(db)
    assert meta["case_kind_checked_by"] == meta["publisher_code_digest"]


def _library_replies(case):
    client = case.clients["a"]
    return (
        client.send("GET", "/connected/library"),
        client.send("GET", "/connected/report/P2"),
    )


def _listed_runs(case):
    reports = _ok(case.clients["a"].send("GET", "/connected/reports"), 200)
    library = _ok(case.clients["a"].send("GET", "/connected/library"), 200)
    folders = {row["id"] for row in library["catalogue"]["real"]}
    assert folders == {row["id"] for row in reports["reports"]}
    return folders


def test_s0_29_publisher_to_iq(service):
    case = service(None, listen=False)
    _published_cases(case)
    case.serve()
    _assert_publisher_cases(case)
    assert _listed_runs(case) == set(_FIVE)
    for folder in ("G1", "G2"):
        _ok(case.add(folder, NOTE))
    for folder in ("G3", "G4", "G5"):
        _error(case.add(folder, NOTE), 409, "private_case")
    assert len(case.rows("inputs")) == 2
    assert _ok(case.add("G3"))["id"] == "r1"
    marks = case.marks()
    assert marks["runs"]["G3"] == _badge("reviewed", "a", latestRun="G3")
    assert marks["issuers"]["G3"] == _badge(has=False, needs=True)


def test_s0_30_legacy_null_is_private(service):
    case, checked = service("base-legacy"), service("base")
    _error(case.add("N1", NOTE), 409, "private_case")
    assert case.rows("inputs") == []
    assert _ok(case.add("N1"))["id"] == "r1"
    marks = case.marks()
    checked_marks = checked.marks()
    assert marks["runs"]["N1"] == _badge("reviewed", "a", latestRun="N1")
    assert marks["issuers"]["N1"] == _badge(has=False, needs=True)
    for folder in ("P1", "P2", "Q1", "U1"):
        endpoint = f"/inputs?run={folder}"
        assert case.call("GET", endpoint) == checked.call("GET", endpoint)
        assert json.dumps(marks["runs"][folder]) == json.dumps(checked_marks["runs"][folder])
    for folder in ("P2", "Q1", "U1"):
        assert json.dumps(marks["issuers"][folder]) == json.dumps(checked_marks["issuers"][folder])


def test_s0_30_failed_rebuild_serves_the_legacy_publication(service, monkeypatch, caplog):
    case = service(None, listen=False)
    _published_cases(case)
    with closing(sqlite3.connect(case.library_path)) as db, db:
        db.execute("UPDATE runs SET case_kind = NULL WHERE folder = 'G3'")
        db.execute("DELETE FROM meta WHERE key = 'case_kind_checked_by'")
        db.execute("UPDATE meta SET value = ? WHERE key = 'publisher_code_digest'", ("0" * 64,))

    def broken(*_args, **_kwargs):
        raise RuntimeError("fixture publication failed")

    with monkeypatch.context() as patch:
        patch.setattr(update_library, "update_library", broken)
        case.serve()
        assert "Could not bootstrap the library publication" in caplog.text
        assert _listed_runs(case) == set(_FIVE)
        for folder in ("G1", "G3"):
            _error(case.add(folder, NOTE), 409, "private_case")
        assert case.rows("inputs") == []
        assert all(mark["kind"] is None for mark in case.marks()["issuers"].values())
    case.serve()
    _assert_publisher_cases(case)
    _ok(case.add("G1", NOTE))
    _error(case.add("G3", NOTE), 409, "private_case")


def test_s0_30_d_mark_on_a_run_now_public_is_absent(service, monkeypatch):
    case = service("base-legacy")
    mark = _ok(case.add("N1"))
    assert mark["id"] == "r1"
    before = case.rows("run_marks")
    case.publish("base")
    marks = case.marks()
    assert marks["runs"]["N1"] == _badge(latestRun="N1")
    assert marks["issuers"]["N1"] == _badge(has=False, needs=True)
    assert case.overview("N1")["reviewed"] == []
    assert case.unmatched()["topics"] == [] and _issuer(case.unmatched(), "N1")["topic"] is None
    calls = []
    original = iq_store.Store.withdraw_run_mark

    def tracked(store, *args, **kwargs):
        calls.append(args)
        return original(store, *args, **kwargs)

    monkeypatch.setattr(iq_store.Store, "withdraw_run_mark", tracked)
    unknown = case.withdraw(999999, mark["rev"])
    _error(unknown, 404, "not_found")
    assert case.withdraw("r9", mark["rev"], run="N1") == unknown
    assert case.withdraw("r1", mark["rev"], run="N1") == unknown
    assert case.withdraw("r1", mark["rev"] - 1, run="N1") == unknown
    assert case.withdraw("r1", mark["rev"], run="N1", who="admin", reason=REASON) == unknown
    assert calls == [] and case.rows("run_marks") == before
    with closing(sqlite3.connect(case.iq_path)) as db:
        assert db.execute(
            "SELECT state, rev, withdrawn_by, withdrawn_at, withdrawn_reason FROM run_marks"
        ).fetchall() == [("published", mark["rev"], None, None, None)]


def test_s0_30_d_hidden_mark_enters_no_snapshot(service, monkeypatch):
    case = service("base-legacy")
    assert _ok(case.add("N1"))["id"] == "r1"
    original = iq_store.Store.snapshot
    snapshots = []

    def tracked(store, private_runs):
        snap = original(store, private_runs)
        snapshots.append((private_runs, snap.run_marks))
        return snap

    monkeypatch.setattr(iq_store.Store, "snapshot", tracked)
    case.overview("N1")
    [(folders, marks)] = snapshots
    assert "N1" in folders and [(row.run_id, row.n) for row in marks] == [("N1", 1)]
    case.publish("base")
    for route in ("/inputs?run=N1", "/marks", "/unmatched"):
        snapshots.clear()
        case.get(route, who="admin")
        assert snapshots
        for folders, marks in snapshots:
            assert folders == {"Q1", "U1"}
            assert all(row.run_id != "N1" for row in marks)


def test_no_route_is_refused_for_a_case_kind(service):
    legacy = service("base-legacy")
    checked = service(None, listen=False)
    _published_cases(checked)
    checked.serve()
    for case, folders in ((legacy, ("P1", "P2", "Q1", "N1", "U1")), (checked, _FIVE)):
        for who in ("a", "reader", "admin"):
            case.get("/marks", who=who)
            for folder in folders:
                assert case.overview(folder, who=who)["run"]["folder"] == folder


def test_s0_31_stale_admin_selection_moves_nothing(service):
    case = service("g-named")
    _ok(case.add("G0", NOTE))
    case.publish("stale-x1")
    listing = case.unmatched()
    (source,) = listing["topics"]
    selected = _issuer(listing, "P0")
    assert source["key"] == "name:Example G"
    assert selected == {"run": "P0", "key": "id:x1", "name": "Example P", "topic": None}
    case.publish("stale-x2")
    before = case.data()
    error = _error(case.assign(source, selected), 409, "revision_conflict", fields=("current",))
    assert error["current"] == {"source": {"id": 1, "rev": 1}, "target": None}
    assert case.data() == before and _notes(case, "P0") == _notes(case, "E2") == []
    updated = _issuer(case.unmatched(), "P0")
    assert updated == selected | {"key": "id:x2"}
    _ok(case.assign(source, updated), 200)
    assert _notes(case, "P0") == _notes(case, "E2") == [NOTE]
    assert case.unmatched()["topics"] == [] and len(case.rows("topic_moves")) == 1
    with closing(sqlite3.connect(case.iq_path)) as db:
        assert db.execute("SELECT key FROM topics ORDER BY id").fetchall() == [
            ("name:Example G",),
            ("id:x2",),
        ]


def test_s0_32_refused_store_starts_with_iq_off(service, caplog):
    case = service("base", listen=False)
    with closing(sqlite3.connect(case.iq_path)) as db, db:
        db.execute("CREATE TABLE x (id INTEGER)")
    case.iq_path.chmod(0o600)
    original = case.iq_path.read_bytes()
    case.serve()
    logged = [record for record in caplog.records if "IQ store" in record.getMessage()]
    assert len(logged) == 1 and logged[0].levelno == logging.ERROR
    assert case.iq_path.read_bytes() == original
    assert case.context()["iq_inputs"] is False
    fresh = service()
    responses = _library_replies(case)
    assert all(response[0] == 200 for response in responses)
    assert responses == _library_replies(fresh)
    summary = _ok(_summary(case), 200)
    assert summary["error"] == "" and summary["digest"]
    for who in ("a", "reader", "admin"):
        reason = "not_this_build" if who == "admin" else None
        _check_routes(case, 409, "iq_unavailable", who=who, reason=reason)
        client = case.clients[who]
        status, body, headers = client.raw("HEAD", f"{IQ}/inputs")
        _, _, get_headers = client.raw("GET", f"{IQ}/inputs")
        assert status == 409 and body == b""
        assert headers["content-type"] == get_headers["content-type"]
        assert headers["content-length"] == get_headers["content-length"]
        for method in ("DELETE", "PUT", "PATCH", "OPTIONS"):
            response = case.call(method, "/inputs", who=who)
            payload = _error(response, 409, "iq_unavailable", fields=("reason",) if reason else ())
            if reason:
                assert payload["reason"] == reason
        for method, path, body in ENDPOINTS:
            raw = case.call(method, path, body, who=who)[2]
            assert str(case.folder) not in raw and logged[0].getMessage() not in raw
    assert case.iq_path.read_bytes() == original
    case.close()
    case.iq_path.unlink()
    case.serve()
    assert case.context()["iq_inputs"] is True
    assert case.marks()["issuers"]["P2"] == _badge(has=False, needs=True)
    assert case.rows("meta") and dict(case.rows("meta"))["schema_version"] == "2"


@pytest.mark.parametrize("reason", ["unknown_version", "not_private", "cannot_open"])
def test_iq_off_reason_codes(service, reason):
    if reason == "not_private" and os.name != "posix":
        pytest.skip("POSIX permissions")
    case = service("base", listen=False)
    if reason == "cannot_open":
        case.iq_path.write_bytes(b"not a database")
        case.iq_path.chmod(0o600)
    else:
        iq_store.Store(case.folder)
        if reason == "not_private":
            case.iq_path.chmod(0o644)
        else:
            with closing(sqlite3.connect(case.iq_path)) as db, db:
                db.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")
    original, mode = case.iq_path.read_bytes(), case.iq_path.stat().st_mode
    case.serve()
    _check_routes(case, 409, "iq_unavailable", who="admin", reason=reason)
    assert case.iq_path.read_bytes() == original and case.iq_path.stat().st_mode == mode


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_account_folder_open_to_others_still_stops_start_up(service, caplog):
    errors = []
    for has_iq in (False, True):
        case = service("base", listen=False)
        if has_iq:
            iq_store.Store(case.folder)
        case.folder.chmod(0o755)
        try:
            with pytest.raises(accounts.StoreError) as error:
                case.serve()
            assert type(error.value) is accounts.StoreError
            errors.append(str(error.value).replace(str(case.folder), "accounts"))
        finally:
            case.folder.chmod(0o700)
    assert errors[0] == errors[1] and "IQ store" not in caplog.text


def test_only_the_named_refusal_is_caught_at_start_up(service, monkeypatch, caplog):
    case = service("base", listen=False)

    def broken(_folder):
        raise RuntimeError("fixture startup failure")

    monkeypatch.setattr(iq_store, "Store", broken)
    with pytest.raises(RuntimeError, match="fixture startup failure"):
        case.serve()
    assert "IQ store" not in caplog.text


def test_conflict_body_is_id_rev_state_only(service):
    case = service()
    note = _ok(case.add("P2", NOTE))
    error = _error(
        case.withdraw(note["id"], 0, reason=REASON), 409, "revision_conflict", fields=("current",)
    )
    assert error["current"] == {"id": 1, "rev": 1, "state": "published"}


def test_disabled_account_is_401_and_stores_nothing(service):
    case = service()
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["a"][0].id)
    assert case.add("P2", NOTE)[0] == 401
    assert case.data() == ([], [], [], [])


def test_unknown_hidden_and_malformed_run_reply_alike(service):
    case = service()
    iq_seed.hide(case.layout, "Q1")
    absent = case.clients["a"].send("GET", "/connected/report/X9")
    assert absent[0:2] == (404, {"error": "unknown report"})
    for folder in ("Q1", "X9", "%2Fetc"):
        assert case.call("GET", f"/inputs?run={folder}") == absent
    for folder in ("Q1", "X9", "/etc"):
        assert case.add(folder, NOTE) == absent
    assert case.data() == ([], [], [], [])


def test_routes_absent_without_an_account_store(service):
    case = service("base", listen=False).serve(sign_in=False)
    assert case.context()["iq_inputs"] is False
    for method, path, body in ENDPOINTS:
        assert case.call(method, path, body)[0] == 404
    assert not case.iq_path.exists()


def test_context_says_iq_inputs_with_a_store(service):
    assert service().context()["iq_inputs"] is True


def test_post_without_origin_is_403(service):
    case = service()
    client = case.clients["a"]
    with closing(HTTPConnection("127.0.0.1", client.port, timeout=10)) as connection:
        connection.request(
            "POST",
            IQ + "/inputs",
            body=b'{"kind":"reviewed","run":"P2"}',
            headers={"Cookie": f"credit_os_session={client.token}"},
        )
        response = connection.getresponse()
        assert response.status == 403
        response.read()
    assert case.data() == ([], [], [], [])


def test_body_over_16_kib_is_413(service):
    case = service()
    assert case.add("P2", "a" * 16384)[0] == 413
    assert case.data() == ([], [], [], [])


def test_note_text_is_in_no_log_error_or_root_file(service, monkeypatch, caplog):
    case = service()

    def fail(*_args):
        raise accounts.StoreError("fixture store failure")

    with caplog.at_level(logging.DEBUG):
        _ok(case.add("P1", NOTE))
        _ok(case.add("P2"))
        _error(case.withdraw(1, 0, reason=REASON), 409, "revision_conflict", fields=("current",))
        _ok(case.withdraw(1, 1, reason=REASON), 200)
        for method, route, body in ENDPOINTS:
            reply = case.call(method, route, body, who="admin")
            if reply[0] >= 400:
                assert NOTE not in reply[2] and REASON not in reply[2]
        monkeypatch.setattr(iq_store.Store, "snapshot", fail)
        assert case.call("GET", "/marks")[0] == 500
    assert NOTE not in caplog.text and REASON not in caplog.text
    for path in case.layout.root.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert NOTE.encode() not in data and REASON.encode() not in data


def test_assign_refusals(service):
    case = service("named")
    _ok(case.add("P0", NOTE))
    case.publish("base")
    _ok(case.add("Q1"))
    _ok(case.add("N1", FIGURES))
    listing = case.unmatched()
    (source,) = listing["topics"]
    target = _issuer(listing, "P2")
    before = case.data()
    _error(case.assign(source, target, who="a"), 403, "forbidden")
    _error(case.assign(source, target, reason=""), 400, "reason_required")
    _error(case.assign(source | {"id": 9000}, target), 404, "not_found")
    assert case.assign(source, target, run="Z9")[0:2] == (404, {"error": "unknown report"})
    for changes in (
        {"sourceRev": 0},
        {"targetKey": "id:xq"},
        {"targetKey": "id:missing"},
        {"targetTopicId": 2, "targetRev": 1},
    ):
        _error(
            case.assign(source, target, **changes), 409, "revision_conflict", fields=("current",)
        )
    _error(case.assign(source, target, targetKey=None), 400, "invalid_request")
    _error(
        case.call(
            "POST",
            "/unmatched/1/assign",
            {
                "run": "P2",
                "sourceRev": 1,
                "targetTopicId": None,
                "targetRev": None,
                "reason": REASON,
            },
            who="admin",
        ),
        400,
        "invalid_request",
    )
    assert case.data() == before
    _ok(case.assign(source, target), 200)
    target = _issuer(case.unmatched(), "P2")
    _error(case.assign(source, target, sourceRev=2), 404, "not_found")


def test_assign_checks_run_in_the_spec_order(service):
    case = service("named")
    _ok(case.add("P0", NOTE))
    case.publish("base")
    _ok(case.add("P2", FIGURES))
    listing = case.unmatched()
    (source,) = listing["topics"]
    target = _issuer(listing, "P2")
    before = case.data()
    assert case.assign(source | {"id": 9000}, target, run="Z9")[0:2] == (
        404,
        {"error": "unknown report"},
    )
    _error(case.assign(target["topic"], target, targetKey="id:other"), 409, "source_matched")
    conflict = _error(
        case.assign(source, target, sourceRev=0, targetKey="id:other"),
        409,
        "revision_conflict",
        fields=("current",),
    )
    assert conflict["current"] == {"source": {"id": 1, "rev": 1}, "target": {"id": 2, "rev": 1}}
    assert case.data() == before
    _ok(case.assign(source, target), 200)
    _error(
        case.assign(source, _issuer(case.unmatched(), "P2")),
        409,
        "revision_conflict",
        fields=("current",),
    )


def test_library_falls_back_to_issuer_name_when_recorded_name_is_null(service):
    case = service("renamed")
    with closing(sqlite3.connect(case.library_path)) as db, db:
        db.execute("UPDATE runs SET recorded_name = NULL WHERE folder = 'P0'")
    _ok(case.add("P0", NOTE))
    assert _notes(case, "P1") == [NOTE]
    assert case.unmatched() == {
        "topics": [],
        "issuers": [
            {
                "run": "P1",
                "key": "id:x1",
                "name": "Example P",
                "topic": {"id": 1, "rev": 1, "inputs": 1},
            }
        ],
    }


def test_note_body_and_public_confirmation_are_required(service):
    case = service()
    for text in (" ", "a" * 2001, "inner\ttab", "no\x00nul", "no\u200bformat", "no\ud800surrogate"):
        _error(case.add("P2", text), 400, "invalid_note")
    _error(case.add("P2", NOTE, confirmed=False), 400, "public_not_confirmed")
    for kind in ("research", "recommendation", []):
        _error(case.call("POST", "/inputs", {"kind": kind, "run": "P2"}), 400, "invalid_request")
    assert case.data() == ([], [], [], [])
    assert _ok(case.add("P2", "  First line\nSecond line  "))["text"] == "First line\nSecond line"


# Independent literals from the plan's frozen seed table.
def _frozen_rows():
    june, september = "2025-06-30", "2025-09-30"
    july, october, late = "2025-07-02T09:00:00Z", "2025-10-02T09:00:00Z", "2025-10-02T15:00:00Z"
    early = {"day": june, "stamp": july}

    def row(folder, identity, name, key, **fields):
        return (
            folder,
            key,
            identity,
            name,
            name,
            fields.get("day", september),
            fields.get("stamp", october),
            fields.get("kind", "public"),
        )

    p1 = row("P1", "XP", "Example P", "id:xp", **early)
    p2 = row("P2", "XP", "Example P", "id:xp")
    p3 = row("P3", "XP", "Example P", "id:xp")
    common = [
        p1,
        row("Q1", "XQ", "Example Q", "id:xq", kind="private"),
        row("N1", "XN", "Example N", "id:xn", kind=None),
        row("U1", "XU", "Example U", "id:xu", kind="synthetic"),
    ]
    base = [*common, p2]
    named = row("P0", None, "Example P", "name:Example P", **early)
    renamed = row("P0", None, "Example P", "id:x1", **early)
    r1 = row("R1", "X2", "Example P", "id:x2", day="2025-12-31", stamp="2026-01-05T09:00:00Z")
    names = ("Example P", "Example P Holdings", "Curated P")
    old = [
        row(folder, None, name, f"name:{name}", **early)
        for folder, name in zip(("A1", "B1", "C1"), names, strict=True)
    ]
    joined = [
        row(folder, None, name, "id:x1", **early)
        for folder, name in zip(("A1", "B1", "C1"), names, strict=True)
    ] + [row(f"D{i}", "X1", name, "id:x1") for i, name in enumerate(names, 1)]
    return {
        "base": base,
        "mixed": [
            *base,
            row("M1", "XM", "Example M", "id:xm", **early),
            row("M2", "XM", "Example M", "id:xm", kind="private"),
        ],
        "same-day": [*base, row("P3", "XP", "Example P", "id:xp", stamp=late)],
        "same-day-swapped": [*common, row("P2", "XP", "Example P", "id:xp", stamp=late), p3],
        "named": [named],
        "renamed": [renamed, row("P1", "X1", "Example P", "id:x1")],
        "replaced": [r1],
        "retained-replaced": [row("P0", None, "Example P", "id:x2", **early), r1],
        "three-names-a": old,
        "three-names-b": joined,
        "ties-equal": [*base, p3],
        "ties-equal-renamed": [*common, ("P3", *p2[1:]), ("P2", *p3[1:])],
        "ties-missing": [
            *common,
            row("P2", "XP", "Example P", "id:xp", stamp=None),
            row("P3", "XP", "Example P", "id:xp", stamp="not a time"),
        ],
        "ties-one-missing": [*base, row("P3", "XP", "Example P", "id:xp", stamp=None)],
        "empty": [],
        "base-legacy": base,
        "g-named": [row("G0", None, "Example G", "name:Example G", **early)],
        "stale-x1": [
            row("P0", None, "Example P", "id:x1"),
            row("E1", "X1", "Example P", "id:x1", **early),
        ],
        "stale-x2": [
            row("P0", None, "Example P", "id:x2"),
            row("E2", "X2", "Example P", "id:x2", **early),
        ],
    }


def test_seed_rows_match_the_frozen_table(tmp_path):
    for scenario, expected in _frozen_rows().items():
        layout = Layout(tmp_path / scenario)
        iq_seed.publish(layout, scenario)
        with closing(admission.open_library_ro(layout)) as db:
            actual = db.execute(
                "SELECT folder, issuer_key, issuer_id, recorded_name, issuer_name,"
                " as_of, published_at, case_kind FROM runs ORDER BY folder"
            )
            assert [tuple(row) for row in actual] == sorted(expected), scenario
            meta = library_store.read_meta(db)
        assert update_library.published_by_current_inputs(layout.engine), scenario
        digest = meta["publisher_code_digest"]
        assert len(digest) == 64 and int(digest, 16) >= 0
        if scenario == "base-legacy":
            assert "case_kind_checked_by" not in meta
        else:
            assert meta["case_kind_checked_by"] == digest


# Mutation-kill cases (cloud run on eae59633, 2026-12-17)


def _raw(case, method, endpoint, body=None, *, who="a"):
    return case.clients[who].raw(method, IQ + endpoint, body)


def test_unit_run_ref_keeps_recorded_name_and_case_kind():
    row = {
        "recorded_name": "Recorded P",
        "issuer_name": "Issuer P",
        "folder": "F1",
        "delivery_sha256": "d" * 64,
        "case_kind": "public",
        "issuer_id": None,
        "as_of": None,
        "published_at": None,
    }
    ref = iq._run_ref(row, checked=True)
    assert (ref.name, ref.case_kind) == ("Recorded P", "public")
    assert iq._run_ref(row | {"recorded_name": None}, checked=True).name == "Issuer P"
    with pytest.raises(library_store.LibraryStoreError):
        iq._run_ref(row | {"delivery_sha256": None}, checked=True)


def test_unit_now_is_utc():
    assert iq._now().tzinfo is UTC


@pytest.mark.parametrize("value", ["abc", "١", "1a"])
def test_unit_number_refuses_non_ascii_decimal_ids(value):
    with pytest.raises(http_base.Reply) as caught:
        iq._number(value)
    assert (caught.value.status, caught.value.body["error"]) == (404, "not_found")


@pytest.mark.parametrize(
    ("method", "endpoint", "allow"),
    [
        ("PATCH", "/inputs", "GET, POST"),
        ("POST", "/marks", "GET"),
        ("GET", "/inputs/1/withdraw", "POST"),
    ],
)
def test_a_wrong_method_is_405_with_allow(service, method, endpoint, allow):
    case = service()
    status, data, headers = _raw(case, method, endpoint, b"{}" if method != "GET" else None)
    assert status == 405
    assert json.loads(data)["error"] == "method_not_allowed"
    assert headers["allow"] == allow


def test_bad_bodies_are_refused_with_their_codes(service):
    case = service()
    for body in (b"{", b"[]"):
        status, data, _ = _raw(case, "POST", "/inputs", body)
        assert (status, json.loads(data)["error"]) == (400, "invalid_request")
    _error(case.add("P2", "a" * 16384), 413, "body_too_large")


def test_a_body_without_content_length_is_411(service):
    case = service()
    client = case.clients["a"]
    conn = HTTPConnection("127.0.0.1", client.port, timeout=10)
    try:
        conn.putrequest("POST", IQ + "/inputs", skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", client.host)
        conn.putheader("Origin", f"http://{client.host}")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Cookie", f"credit_os_session={client.token}")
        conn.endheaders()
        reply = conn.getresponse()
        status, data = reply.status, reply.read()
    finally:
        conn.close()
    assert (status, json.loads(data)["error"]) == (411, "body_length_required")


def test_note_length_bounds(service):
    case = service()
    _ok(case.add("P2", "x"))
    _ok(case.add("P2", "y" * 2000))


def test_reviewed_list_holds_only_reviewed_marks_on_this_run(service):
    case = service()
    _ok(case.add("P2", "A note"))
    _ok(case.add("P1"))
    assert case.overview("P2")["reviewed"] == []


def test_inputs_needs_exactly_one_run(service):
    case = service()
    assert case.call("GET", "/inputs")[0] == 404
    assert case.call("GET", "/inputs?run=P2&run=P2")[0] == 404


def test_an_owner_withdraws_a_reviewed_mark_without_reason_but_not_a_note(service):
    case = service()
    reviewed = _ok(case.add("P2"))
    _ok(case.withdraw(reviewed["id"], reviewed["rev"]), 200)
    overview = case.overview("P2")
    assert overview["withdrawn"] == [] and overview["reviewed"] == []
    note = _ok(case.add("P2", "A note"))
    _error(case.withdraw(note["id"], note["rev"]), 400, "reason_required")


def test_a_reader_cannot_note(service):
    case = service()
    overview = case.overview("P2", who="reader")
    assert overview["canWrite"] is False and overview["canNote"] is False


def test_stored_rows_keep_run_fields_and_reviewed_drops_text(service):
    case = service()
    _ok(case.add("Q1"))
    (mark,) = case.rows("run_marks")
    assert (mark[3], mark[5]) == (iq_seed.SEPTEMBER, "private")
    _ok(case.call("POST", "/inputs", {"kind": "reviewed", "run": "P2", "text": "hello"}))
    (row,) = case.rows("inputs")
    assert (row[4], row[10]) == (None, "public")


def test_withdrawing_an_unknown_input_is_404(service):
    case = service()
    note = _ok(case.add("P2", "A note"))
    _error(case.withdraw(99, note["rev"], reason=REASON), 404, "not_found")
    mark = _ok(case.add("Q1"))
    _error(case.withdraw("r9", mark["rev"], run="Q1", reason=REASON), 404, "not_found")


def test_reasons_are_at_most_500_characters(service):
    case = service()
    note = _ok(case.add("P2", "A note"))
    _error(case.withdraw(note["id"], note["rev"], reason="x" * 501), 400, "reason_required")
    reply = case.call("POST", "/unmatched/1/assign", {"reason": "x" * 501}, who="admin")
    _error(reply, 400, "reason_required")


@pytest.mark.parametrize("rev", ["1", True, None])
def test_a_revision_must_be_an_integer(service, rev):
    case = service()
    note = _ok(case.add("P2", "A note"))
    body = {"rev": rev, "reason": REASON}
    _error(case.call("POST", f"/inputs/{note['id']}/withdraw", body), 400, "invalid_request")


def test_a_reader_cannot_withdraw(service):
    case = service()
    note = _ok(case.add("P2", "A note"))
    _error(case.withdraw(note["id"], note["rev"], who="reader", reason=REASON), 403, "forbidden")


def test_a_private_mark_withdrawal_keeps_its_reason(service):
    case = service()
    mark = _ok(case.add("Q1"))
    reply = _ok(case.withdraw(mark["id"], mark["rev"], run="Q1", reason=REASON), 200)
    assert reply["reason"] == REASON


def _unmatched_case(service):
    case = service("three-names-b", listen=False)
    for folder in ("D1", "D2", "D3"):
        iq_seed.hide(case.layout, folder)
    case.serve()
    for folder in ("A1", "B1", "C1"):
        _ok(case.add(folder, f"Note on {folder}"))
    for folder in ("D1", "D2", "D3"):
        iq_seed.admit(case.layout, folder)
    return case, case.unmatched()


def test_admin_listing_names_each_input_kind(service):
    _, listing = _unmatched_case(service)
    assert [row["kind"] for topic in listing["topics"] for row in topic["inputs"]] == ["note"] * 3


def test_a_target_selection_needs_both_fields(service):
    case, listing = _unmatched_case(service)
    source, issuer = listing["topics"][0], _issuer(listing, "D1")
    _error(case.assign(source, issuer, targetTopicId=5, targetRev=None), 400, "invalid_request")
    body = {
        "run": issuer["run"],
        "targetKey": issuer["key"],
        "sourceRev": source["rev"],
        "targetTopicId": None,
        "reason": REASON,
    }
    reply = case.call("POST", f"/unmatched/{source['id']}/assign", body, who="admin")
    _error(reply, 400, "invalid_request")


def test_an_unreadable_scheduler_record_hides_its_run(service):
    case = service(listen=False)
    case.layout.state.mkdir(parents=True, exist_ok=True)
    (case.layout.state / "P1.json").write_text("{", encoding="utf-8")
    case.serve()
    assert case.call("GET", "/inputs?run=P1")[0] == 404
    assert case.call("GET", "/inputs?run=P2")[0] == 200


def test_a_stale_case_kind_marker_is_not_checked(service):
    case = service(listen=False)
    with closing(sqlite3.connect(case.library_path)) as db, db:
        db.execute("UPDATE meta SET value = 'stale' WHERE key = 'case_kind_checked_by'")
        db.execute("UPDATE runs SET case_kind = NULL WHERE folder = 'P2'")
    library = iq._library(case.layout)
    assert library.status == "ready"
    assert next(run for run in library.runs if run.folder == "P2").label == "private"


def test_an_analyst_name_override_names_the_author(service):
    case = service()
    with closing(sqlite3.connect(case.folder / "accounts.db")) as db, db:
        account_id = case.sessions["a"][0].id
        db.execute(
            "UPDATE accounts SET analyst_name_override = 'Zed Q' WHERE id = ?", (account_id,)
        )
    _ok(case.add("P2", "A note"))
    assert case.overview("P2")["notes"][0]["author"] == {"name": "Zed Q", "initials": "ZQ"}
