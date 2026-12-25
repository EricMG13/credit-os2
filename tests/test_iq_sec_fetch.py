"""Offline acceptance examples for the IQ SEC host function."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
from contextlib import closing, nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import cast

import pytest
from iq_1b_fixtures import add_session, iq_db, sid
from public_filings_fixtures import CONTACT, Pace, Reply, Sec, ok, set_contact

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat_schema,
    notes_schema,
    outbound,
    outbound_policy,
    sdk_config,
    sec_fetch,
    thesis,
)
from deploy_workflow.public_origin import Origin
from deploy_workflow.run_start import public_sources, submissions
from deploy_workflow.signal import fetch

pytest_plugins = ["public_filings_fixtures"]

NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)
ASK = {"cik": "42", "accession": "0000000042-26-000001", "document": "example-10k.htm"}
LIST = ("data.sec.gov", "/submissions/CIK0000000042.json")
INDEX = (
    "www.sec.gov",
    "/Archives/edgar/data/42/000000004226000001/0000000042-26-000001-index.htm",
)
DOCUMENT = ("www.sec.gov", "/Archives/edgar/data/42/000000004226000001/example-10k.htm")
NAME = "SEC 10-K 2026-03-02 example-10k.htm"
BODY = b"<html><body><p>Example P annual report.</p></body></html>"
SHA = hashlib.sha256(BODY).hexdigest()
ORIGIN = {
    "name": "SEC 10-K 2026-03-02 example-10k.htm",
    "sha256": SHA,
    "provider": "SEC EDGAR",
    "url": "https://www.sec.gov/Archives/edgar/data/42/000000004226000001/example-10k.htm",
    "cik": "0000000042",
    "accession": "0000000042-26-000001",
    "form": "10-K",
    "filed": "2026-03-02",
    "document": "example-10k.htm",
    "document_type": "10-K",
    "fetched_at": "2026-03-02T12:00:00Z",
}
AUDIT_ASK = '{"accession":"0000000042-26-000001","cik":"42","document":"example-10k.htm"}'
NOTICE = "SEC filing fetch: filer 42, filing 0000000042-26-000001, document example-10k.htm"
REDIRECT = "/unused.htm"


@dataclass(frozen=True)
class Case:
    desk: public_sources.Desk
    into: sec_fetch.Into
    sec: Sec
    db_path: Path

    def call(self, arguments: object = ASK, *, key: str = "fetch-1", now: datetime = NOW):
        into = replace(self.into, turn=replace(self.into.turn, call_key=key))
        return sec_fetch.handle(self.desk, into, arguments, now=now)


@pytest.fixture
def case(tmp_path, offline):
    set_contact(tmp_path, CONTACT)
    recent = {
        "accessionNumber": ["0000000042-26-000001"],
        "form": ["10-K"],
        "filingDate": ["2026-03-02"],
        "primaryDocument": ["example-10k.htm"],
    }
    index = (
        b'<table summary="Document Format Files"><tr><td>1</td><td>Annual report</td>'
        b"<td>example-10k.htm</td><td>10-K</td></tr></table>"
    )
    sec = Sec(
        table={
            LIST: ok(json.dumps({"filings": {"recent": recent}}).encode(), "application/json"),
            INDEX: ok(index, "text/html"),
            DOCUMENT: ok(BODY, "text/html"),
        }
    )
    wiring = public_sources.Wiring(sec, sec.resolve, lambda: 1000.0, Pace(), lambda: NOW)
    desk = public_sources.Desk(tmp_path, wiring)
    db_path = tmp_path / "iq.db"
    with iq_db(db_path) as db:
        session_id = add_session(db, sid(1), label="public")
        db.commit()
        into = sec_fetch.Into(
            db,
            tmp_path / "iq-files" / session_id,
            outbound.Turn(session_id, None, "fetch-1"),
            outbound.Policy(guard=outbound.Guard(), notify=None),
        )
        yield Case(desk, into, sec, db_path)


def test_1b_2_every_request_is_built_from_the_ask(case):
    case.call()
    assert [(host, path) for host, path, _ in case.sec.requests] == [LIST, INDEX, DOCUMENT]
    accepts = ("application/json", "text/html", "application/xhtml+xml, text/html")
    for (host, _, headers), accept in zip(case.sec.requests, accepts, strict=True):
        assert headers == {
            "Host": host,
            "User-Agent": "Credit OS tests research@example.com",
            "Accept": accept,
            "Accept-Encoding": "identity",
            "Connection": "close",
        }
    assert case.into.db.execute("SELECT label FROM sessions").fetchone()[0] == "public"


def test_1b_2_a_document_the_index_does_not_list_is_never_requested(case):
    with pytest.raises(sec_fetch.SecRefused, match="^sec_refused$"):
        case.call(ASK | {"document": "not-in-index.htm"})
    assert [(host, path) for host, path, _ in case.sec.requests] == [LIST, INDEX]
    assert not case.into.folder.exists()


def test_1b_2_a_free_text_argument_is_refused_before_any_request(case):
    for key, arguments, code in (
        ("note", ASK | {"note": "Example P remark"}, "free_text"),
        ("path", ASK | {"document": "section/example.htm"}, "bad_ask"),
    ):
        with pytest.raises(outbound.OutboundRefused, match=f"^{code}$"):
            case.call(arguments, key=key)
    rows = case.into.db.execute("SELECT call_key, label, outcome FROM outbound_log ORDER BY id")
    assert [tuple(row) for row in rows] == [
        ("note", "public", "free_text"),
        ("path", "public", "bad_ask"),
    ]
    assert case.sec.requests == []


@pytest.mark.parametrize(
    ("redirect_at", "expected"),
    [(LIST, [LIST]), (INDEX, [LIST, INDEX]), (DOCUMENT, [LIST, INDEX, DOCUMENT])],
)
def test_1b_2_a_redirect_is_refused_before_the_next_request(case, redirect_at, expected):
    host, _ = redirect_at
    case.sec.table[redirect_at] = lambda: Reply(
        302, headers={"Location": f"https://{host}{REDIRECT}"}
    )
    with pytest.raises(sec_fetch.SecRefused, match="^redirect_refused$"):
        case.call()
    assert [(host, path) for host, path, _ in case.sec.requests] == expected
    assert not case.into.folder.exists()


def test_the_default_connector_is_signals_pinned_one(case, monkeypatch):
    def connect(target):
        raise AssertionError("default connector was called")

    monkeypatch.setattr(fetch, "_pinned_connection", connect)
    desk = public_sources.Desk(case.desk.root, replace(case.desk.wiring, connect=None))
    wrapped, connector = sec_fetch.no_redirect(desk)
    assert wrapped.wiring.connect is connector
    assert connector.connect is fetch._pinned_connection
    assert wrapped.wiring.resolve is case.desk.wiring.resolve
    assert case.sec.requests == []


def test_1b_2_the_host_tool_handler_stays_isolated():
    assert "sec_fetch" in outbound.HOST_TOOLS
    root = Path(__file__).resolve().parents[1]
    folders = (root / "src/deploy_workflow/iq", root / "react_frontend")
    for folder in folders:
        for path in sorted(folder.rglob("*.py")):
            # Code witness and the Admin iq.capability.web_search toggle gate this route.
            # test_p4_03b_iq_chat_routes.py covers closed admission.
            if path == root / "react_frontend/iq_chat_v2.py":
                continue
            if path != root / "src/deploy_workflow/iq/sec_fetch.py":
                source = path.read_text(encoding="utf-8")
                assert "sec_fetch.handle" not in source, path
                assert "import sec_fetch" not in source, path
                assert "import deploy_workflow.iq.sec_fetch" not in source, path
                assert "iq.sec_fetch import" not in source, path
                if folder.name == "react_frontend":
                    assert '"sec_fetch"' not in source and "'sec_fetch'" not in source, path


def test_1b_3_the_row_is_committed_before_the_first_request(case):
    def connect_with_audit(target):
        with closing(sqlite3.connect(case.db_path)) as db:
            row = db.execute(
                "SELECT session_id, label, tool, query, outcome, shown FROM outbound_log"
            ).fetchone()
            assert row == (sid(1), "public", "sec_fetch", AUDIT_ASK, "allowed", NOTICE)
            assert db.execute("SELECT sentence FROM outbound_notice").fetchone() == (NOTICE,)
        return case.sec(target)

    case.desk.wiring = replace(case.desk.wiring, connect=connect_with_audit)
    case.call()
    assert case.sec.paths() == [LIST[1], INDEX[1], DOCUMENT[1]]


def test_a_private_session_cannot_fetch(case: Case) -> None:
    db = case.into.db
    with db:
        db.execute("UPDATE sessions SET label = 'private' WHERE id = ?", (sid(1),))

    with pytest.raises(outbound.OutboundRefused, match="^private_session$"):
        case.call()
    assert case.sec.requests == []


def test_sdk_reads_policy_and_audits_in_one_immediate_transaction(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = case.into.db
    statements: list[str] = []
    monkeypatch.setattr(sdk_config.install, "connect", lambda _path: nullcontext(db))

    def policy_for(conn: sqlite3.Connection, session_id: str) -> outbound.Policy:
        assert conn is db and session_id == sid(1) and conn.in_transaction
        statements.append("policy")
        return case.into.policy

    deps = sdk_config.HookDeps(case.db_path, frozenset({"sec_fetch"}), policy_for, lambda: NOW)
    call = {"toolName": "sec_fetch", "toolArgs": ASK | {"note": "extra text"}}
    db.set_trace_callback(statements.append)
    try:
        assert sdk_config.pre_tool_guard(deps, sid(1), 7, call) == {"permissionDecision": "deny"}
    finally:
        db.set_trace_callback(None)

    boundaries = {"BEGIN", "BEGIN IMMEDIATE", "policy", "ROLLBACK", "COMMIT"}
    assert [sql for sql in statements if sql in boundaries] == [
        "BEGIN IMMEDIATE",
        "policy",
        "COMMIT",
    ]
    after_policy = statements[statements.index("policy") + 1 : statements.index("COMMIT")]
    assert any(sql.startswith("INSERT INTO outbound_log ") for sql in after_policy)
    assert db.execute("SELECT outcome FROM outbound_log").fetchone()[0] == "free_text"


@pytest.mark.parametrize(
    ("status", "before", "after"),
    [
        (None, "file_scan_unreadable", None),
        ("partial_ocr", "file_scan_partial_ocr", None),
        ("marker_hit", "mnpi_marker_hit", "mnpi_marker_hit"),
    ],
)
def test_note_lock_after_replacing_an_attachment(
    case: Case, status: str | None, before: str, after: str | None
) -> None:
    db = case.into.db
    stamp = NOW.isoformat()
    with db:
        db.execute(next(sql for sql in chat_schema.DDL if sql.startswith("CREATE TABLE files")))
        db.execute(thesis.DDL[0])
        for sql in notes_schema.DDL:
            db.execute(sql)
        db.execute(
            "INSERT INTO ideas VALUES (1, 1, 'Example', '[]', 'draft', 1, ?, ?)", (stamp, stamp)
        )
        db.execute(
            "INSERT INTO research_notes "
            "(idea_id, note_kind, mnpi_label, owner_id, status, created_at, updated_at) "
            "VALUES (1, 'note', 'public', 1, 'draft', ?, ?)",
            (stamp, stamp),
        )
        add_session(db, sid(2))
        db.execute("UPDATE sessions SET idea_id = 1")
        db.execute(
            "INSERT INTO files VALUES (1, ?, 'scan.pdf', ?, 1, 'public', NULL, 'attached')",
            (sid(2), SHA),
        )
        if status is not None:
            markers = '["CONFIDENTIAL"]' if status == "marker_hit" else "[]"
            db.execute(
                "INSERT INTO note_file_scans VALUES (1, 1, ?, ?, NULL, NULL, ?)",
                (status, markers, stamp),
            )

    assert outbound_policy.policy_for(db, sid(1)).deny_reason == before
    with db:
        db.execute("UPDATE files SET state = 'replaced' WHERE id = 1")
        db.execute(
            "INSERT INTO files VALUES (2, ?, 'replacement.pdf', ?, 1, 'public', 1, 'attached')",
            (sid(2), SHA),
        )
        db.execute(
            "INSERT INTO note_file_scans VALUES (2, 1, 'clean', '[]', NULL, NULL, ?)", (stamp,)
        )

    assert outbound_policy.policy_for(db, sid(1)).deny_reason == after


def test_a_policy_denial_reason_must_be_text() -> None:
    with pytest.raises((TypeError, ValueError), match="deny_reason"):
        outbound.Policy(outbound.Guard(), None, deny_reason=cast(str, 1))


@pytest.mark.parametrize("failure", ["resolver", "timeout", "media", "contact"])
def test_a_refusal_holds_no_adapter_text(case, caplog, monkeypatch, failure):
    secret = "https://data.sec.gov/submissions/CIK0000000042.json"

    def bad_resolver(host):
        raise OSError(secret)

    def timed_out():
        raise TimeoutError(secret)

    def bad_store(root):
        raise OSError(secret)

    if failure == "resolver":
        case.desk.wiring = replace(case.desk.wiring, resolve=bad_resolver)
    elif failure == "timeout":
        case.sec.table[LIST] = timed_out
    elif failure == "media":
        case.sec.table[DOCUMENT] = ok(BODY, "application/octet-stream")
    else:
        monkeypatch.setattr(public_sources.store, "open_db", bad_store)

    with pytest.raises(sec_fetch.SecRefused) as refused:
        case.call()
    error = refused.value
    assert error.code == str(error) == "sec_refused"
    assert error.args == ("sec_refused",)
    assert error.__cause__ is None
    assert error.__suppress_context__ is True
    assert secret not in caplog.text
    assert "0000000042" not in caplog.text


def test_the_file_is_stored_once_with_its_origin(case):
    stored = case.call()
    path = case.into.folder / NAME
    assert stored.name == NAME
    assert path.read_bytes() == BODY
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stored.sha256 == SHA
    assert stored.origin.as_json() == ORIGIN
    assert stored.label == "public"
    sql = "SELECT session_id, origin FROM sec_files"
    raw = json.dumps(ORIGIN, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert [tuple(row) for row in case.into.db.execute(sql)] == [(sid(1), raw)]
    before = path.stat()

    case.desk.wiring = replace(case.desk.wiring, now=lambda: NOW.replace(hour=13))
    assert case.call(key="fetch-2") == stored
    assert list(case.into.folder.iterdir()) == [path]
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    assert [tuple(row) for row in case.into.db.execute(sql)] == [(sid(1), raw)]

    case.sec.table[DOCUMENT] = ok(b"<p>Different bytes.</p>", "text/html")
    with pytest.raises(sec_fetch.NameTaken):
        case.call(key="fetch-3")
    assert path.read_bytes() == BODY
    assert [tuple(row) for row in case.into.db.execute(sql)] == [(sid(1), raw)]

    path.write_bytes(b"<p>Existing bytes from a different file.</p>")
    case.sec.table[DOCUMENT] = ok(BODY, "text/html")
    with pytest.raises(sec_fetch.NameTaken):
        case.call(key="fetch-4")
    assert path.read_bytes() == b"<p>Existing bytes from a different file.</p>"
    assert [tuple(row) for row in case.into.db.execute(sql)] == [(sid(1), raw)]
    assert not case.into.db.in_transaction


def test_equal_bytes_from_another_filing_cannot_reuse_the_origin(case):
    first = Origin(**ORIGIN)
    second = replace(
        first,
        accession="0000000042-26-000002",
        url="https://www.sec.gov/Archives/edgar/data/42/000000004226000002/example-10k.htm",
    )
    sec_fetch._store(case.into, first, BODY)
    sql = "SELECT * FROM sec_files"
    before = case.into.db.execute(sql).fetchall()

    with pytest.raises(sec_fetch.NameTaken, match="^name_taken$"):
        sec_fetch._store(case.into, second, BODY)

    assert len(before) == 1
    assert case.into.db.execute(sql).fetchall() == before
    assert (case.into.folder / NAME).read_bytes() == BODY


@pytest.mark.parametrize("now", [datetime(2026, 3, 2, 12), date(2026, 3, 2)])
def test_invalid_host_clock_is_refused_before_authorisation(case, now):
    with pytest.raises(sec_fetch.SecRefused, match="^sec_refused$"):
        case.call(now=now)

    assert case.into.db.execute("SELECT count(*) FROM outbound_log").fetchone()[0] == 0
    assert case.sec.requests == []


def test_connector_refusal_discards_the_original_exception(case):
    def fail_connect(target):
        raise OSError("https://data.sec.gov/submissions/CIK0000000042.json")

    case.desk.wiring = replace(case.desk.wiring, connect=fail_connect)
    with pytest.raises(sec_fetch.SecRefused, match="^sec_refused$") as refused:
        case.call()

    assert refused.value.__cause__ is None
    assert refused.value.__context__ is None


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_matching_file_with_group_or_other_access_is_refused(case):
    path = case.into.folder / NAME
    path.parent.mkdir(parents=True)
    path.write_bytes(BODY)
    path.chmod(0o644)

    with pytest.raises(sec_fetch.NameTaken, match="^name_taken$"):
        sec_fetch._store(case.into, Origin(**ORIGIN), BODY)

    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert path.read_bytes() == BODY
    assert case.into.db.execute("SELECT count(*) FROM sec_files").fetchone()[0] == 0


@pytest.mark.parametrize("preexisting", [False, True])
def test_failed_commit_removes_only_the_file_created_by_this_call(case, preexisting):
    path = case.into.folder / NAME
    published_at_commit = []

    def deny_commit(action, arg1, arg2, schema, source):
        if action == sqlite3.SQLITE_TRANSACTION and arg1 == "COMMIT":
            published_at_commit.append(path.read_bytes() if path.is_file() else None)
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    if preexisting:
        path.parent.mkdir(parents=True)
        path.write_bytes(BODY)
        path.chmod(0o600)
    db = case.into.db
    db.set_authorizer(deny_commit)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            sec_fetch._store(case.into, Origin(**ORIGIN), BODY)
    finally:
        db.set_authorizer(None)

    assert published_at_commit == [BODY]
    assert db.execute("SELECT count(*) FROM sec_files").fetchone()[0] == 0
    assert not db.in_transaction
    if preexisting:
        assert path.read_bytes() == BODY
    else:
        assert not path.exists()


def test_storage_failure_leaves_no_partial_document_or_open_transaction(case, monkeypatch):
    def fail_link(source, target):
        raise OSError("Example P private path")

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", fail_link)
        with pytest.raises(sec_fetch.SecRefused, match="^sec_refused$"):
            case.call()
    assert list(case.into.folder.iterdir()) == []
    assert case.into.db.execute("SELECT count(*) FROM sec_files").fetchone()[0] == 0
    assert not case.into.db.in_transaction
    assert case.call(key="retry").sha256 == SHA


def test_as_of_is_the_hosts_clock(case):
    utc_previous_day = datetime.fromisoformat("2026-03-02T00:10:00+01:00")
    with pytest.raises(sec_fetch.SecRefused, match="^sec_refused$"):
        case.call(now=utc_previous_day)
    assert case.sec.paths() == [LIST[1]]
    with pytest.raises(outbound.OutboundRefused, match="^free_text$"):
        case.call(ASK | {"as_of": "2026-03-02"}, key="with-date")
    assert case.sec.paths() == [LIST[1]]


def test_fetch_into_is_unchanged(case):
    layout = Layout(case.desk.root)
    sid = submissions.new(layout)
    ask = public_sources.Ask("42", "0000000042-26-000001", "example-10k.htm", NOW.date())
    reply = public_sources.fetch_into(case.desk, layout, sid, ask)
    shown = {
        "sha256": SHA,
        "provider": "SEC EDGAR",
        "url": "https://www.sec.gov/Archives/edgar/data/42/000000004226000001/example-10k.htm",
        "accession": "0000000042-26-000001",
        "form": "10-K",
        "filed": "2026-03-02",
        "documentType": "10-K",
        "fetchedAt": "2026-03-02T12:00:00Z",
    }
    assert reply == {"name": "SEC 10-K 2026-03-02 example-10k.htm", "origin": shown}
    files = submissions.files_folder(layout, sid)
    assert (files / NAME).read_bytes() == BODY
    manifest = json.loads((files.parent / public_sources.MANIFEST).read_text(encoding="utf-8"))
    assert manifest == {"schema": "public-sources/2", "files": [ORIGIN | {"kind": "sec"}]}

    case.sec.requests.clear()
    host, _ = DOCUMENT
    case.sec.table[DOCUMENT] = lambda: Reply(302, headers={"Location": f"https://{host}{REDIRECT}"})
    case.sec.table[(host, REDIRECT)] = ok(b"<p>Other document.</p>", "text/html")
    other = submissions.new(layout)
    with pytest.raises(
        public_sources.Refused, match=r"^The filing document came from another address\.$"
    ):
        public_sources.fetch_into(case.desk, layout, other, ask)
    assert case.sec.paths() == [DOCUMENT[1], "/unused.htm"]
    assert submissions.listing(submissions.files_folder(layout, other)) == {}
