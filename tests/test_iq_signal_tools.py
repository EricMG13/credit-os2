"""Frozen retrieval and entitlement examples for the withheld Signal tools."""

from __future__ import annotations

import ast
import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from iq_1b_fixtures import iq_db, sid

from deploy_workflow.iq import rv_tools, signal_carry, signal_tools
from deploy_workflow.signal import ai_ledger, ai_pass, store
from deploy_workflow.signal.feeds import Entry

NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)
DOMAIN = "vendor.example.test"
BASE = "https://news.example.test"


def _source(db: sqlite3.Connection, suffix: str, state: str = "approved") -> int:
    sid = store.propose_source(db, "Example P", "news", f"{BASE}/{suffix}", "owner")
    store.set_source_state(db, sid, state)
    return sid


def _story(db: sqlite3.Connection, sid: int, title: str, at: datetime, summary: str = "") -> int:
    next_id = store.fresh_id(db, "stories")
    link = f"{BASE}/story/{next_id}"
    assert store.add_story(db, sid, Entry(title, link, at, summary), at) == "new"
    return next_id


def _vendor(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(store, "VENDOR_FAMILY_BY_DOMAIN", {DOMAIN: "Example Q"})
    return store.create_vendor_email_source(db, "Example Q", DOMAIN, "owner")


def _ids(result: signal_carry.ToolResult) -> list[int]:
    return [row["story_id"] for row in json.loads(result.text)]


def _must_not_open(root: Path) -> sqlite3.Connection:
    raise AssertionError("Signal store opened")


def test_only_admitted_sources_are_returned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = "Example P refinancing"
    with closing(store.open_db(tmp_path)) as db:
        approved = _source(db, "approved")
        story = _story(db, approved, title, NOW, "Example P priced a term loan")
        proposed = _source(db, "proposed", "proposed")
        paused = _source(db, "paused", "paused")
        revoked = _source(db, "revoked")
        store.set_source_policy(db, revoked, ai_permitted=False)
        with db:
            filing = store.insert_source(db, "Example Q", "filing", f"{BASE}/filings", "owner")
            market = store.insert_source(db, "Example Q", "market", f"{BASE}/market", "owner")
        for sid in (filing, market):
            store.set_source_state(db, sid, "approved")
        excluded = [
            _story(db, sid, title, NOW) for sid in (proposed, paused, revoked, filing, market)
        ]
        vendor = _vendor(db, monkeypatch)
        store.set_source_policy(db, vendor, ai_permitted=True)
        excerpt = _story(db, vendor, "Example Q notice", NOW, "Example refinancing excerpt")

    args = {"query": "Example refinancing"}
    result = signal_tools.handle_search(tmp_path, args, now=NOW)
    assert (result.label, result.origin) == ("private", "host")
    assert result.text == (
        '[{"link":"https://news.example.test/story/1","source":"Example P","story_id":1,'
        '"summary":"Example P priced a term loan","title":"Example P refinancing"}]'
    )
    assert _ids(result) == [story]
    for sid in excluded:
        with pytest.raises(signal_tools.ToolRefused, match="^not_found$"):
            signal_tools.handle_item(tmp_path, {"story_id": sid}, now=NOW)
    hidden = signal_tools.handle_item(tmp_path, {"story_id": excerpt}, now=NOW)
    assert json.loads(hidden.text)["link"] == ""
    assert json.loads(hidden.text)["summary"] == ""
    assert hidden.sources[0].used_excerpt is False

    with closing(store.open_db(tmp_path)) as db:
        store.set_source_policy(db, vendor, shared_excerpt_permitted=True)
    visible = signal_tools.handle_search(tmp_path, args, now=NOW)
    assert _ids(visible) == [excerpt, story]
    assert json.loads(visible.text)[0]["summary"] == "Example refinancing excerpt"
    assert visible.sources[0].used_excerpt is True


def test_permission_is_filtered_before_the_limit(tmp_path: Path) -> None:
    title = "Example P refinancing"
    with closing(store.open_db(tmp_path)) as db:
        permitted = _source(db, "approved")
        revoked = _source(db, "revoked")
        old = _story(db, permitted, title, NOW - timedelta(seconds=2))
        new = _story(db, permitted, title, NOW - timedelta(seconds=1))
        _story(db, revoked, title, NOW)
        store.set_source_policy(db, revoked, ai_permitted=False)

    def ids(limit: int) -> list[int]:
        args = {"query": "Example refinancing", "limit": limit}
        return _ids(signal_tools.handle_search(tmp_path, args, now=NOW))

    assert ids(1) == [new]
    assert ids(2) == [new, old]
    with closing(store.open_db(tmp_path)) as db:
        tie = _story(db, permitted, title, NOW - timedelta(seconds=1))
    assert ids(2) == [tie, new]


def test_signal_arguments_and_refusals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Text(str):
        pass

    class Args(dict[str, object]):
        pass

    query = {"query": "Example"}
    with monkeypatch.context() as patched:
        patched.setattr(signal_carry, "open_signal_ro", _must_not_open)
        for arguments in (
            None,
            {},
            Args(query),
            {Text("query"): "Example"},
            {**query, "extra": "key"},
            *({**query, "limit": limit} for limit in (0, 21, True, "3", float("nan"))),
            *({"query": value} for value in ("x" * 401, "!", "\ud800", Text("Example"))),
        ):
            with pytest.raises(signal_tools.ToolRefused, match="^bad_ask$"):
                signal_tools.handle_search(tmp_path, arguments, now=NOW)
        for arguments in (None, {}, {"story_id": True}, {"story_id": 2**63}):
            with pytest.raises(signal_tools.ToolRefused, match="^bad_ask$"):
                signal_tools.handle_item(tmp_path, arguments, now=NOW)

    with closing(store.open_db(tmp_path)) as db:
        sid = _source(db, "approved")
        tomorrow = _story(db, sid, "Example P tomorrow", NOW + timedelta(days=1))
        revoked = _source(db, "revoked")
        hidden = _story(db, revoked, "Example P today", NOW)
        store.set_source_policy(db, revoked, ai_permitted=False)
    empty = signal_tools.handle_search(tmp_path, query, now=NOW)
    assert empty.text == "[]"
    assert empty.sources == ()
    for story_id in (tomorrow, hidden, 99):
        with pytest.raises(signal_tools.ToolRefused) as refused:
            signal_tools.handle_item(tmp_path, {"story_id": story_id}, now=NOW)
        assert (str(refused.value), refused.value.args) == ("not_found", ("not_found",))


def test_the_publication_cutoff_is_the_full_timestamp_for_both_handlers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    second = timedelta(seconds=1)
    with closing(store.open_db(tmp_path)) as db:
        sid = _source(db, "approved")
        title = "Example P cutoff"
        before = _story(db, sid, title, NOW - second)
        at = _story(db, sid, title, NOW)
        after = _story(db, sid, title, NOW + second)

    def search_at(limit: int, now: datetime) -> list[int]:
        args = {"query": "Example cutoff", "limit": limit}
        return _ids(signal_tools.handle_search(tmp_path, args, now=now))

    def item_at(story_id: int, now: datetime) -> int:
        result = signal_tools.handle_item(tmp_path, {"story_id": story_id}, now=now)
        return int(json.loads(result.text)["story_id"])

    assert search_at(20, NOW) == [at, before]
    assert search_at(1, NOW) == [at]
    assert [item_at(story_id, NOW) for story_id in (before, at)] == [before, at]
    for hidden in (after, 99):
        with pytest.raises(signal_tools.ToolRefused) as refused:
            item_at(hidden, NOW)
        assert (str(refused.value), refused.value.args) == ("not_found", ("not_found",))
    assert search_at(20, NOW + second) == [after, at, before]
    assert [item_at(story_id, NOW + second) for story_id in (before, at, after)] == [
        before,
        at,
        after,
    ]
    monkeypatch.setattr(signal_carry, "open_signal_ro", _must_not_open)
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError):
        search_at(20, naive)
    with pytest.raises(ValueError):
        item_at(at, naive)


def test_each_item_carries_its_source_as_signal_records_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(store.open_db(tmp_path)) as db:
        vendor = _vendor(db, monkeypatch)
        store.set_source_policy(db, vendor, ai_permitted=True, shared_excerpt_permitted=True)
        store.set_source_policy(db, vendor, ai_permitted=False, shared_excerpt_permitted=False)
        store.set_source_policy(db, vendor, ai_permitted=True, shared_excerpt_permitted=True)
        story = _story(db, vendor, "Example Q covenant", NOW, "a" * 301)
        source = next(s for s in ai_pass.pending(db, NOW) if s.id == story).as_admitted()
        store_id = ai_ledger.store_id(db)

    item = signal_tools.item(tmp_path, story, now=NOW)
    assert item.carried.admitted() == source
    assert item.carried.admitted() == ai_ledger.AdmittedSource(
        vendor, "vendor_email", "vendor-email://vendor.example.test", True, 2, 2
    )
    assert item.carried.store_id == store_id
    assert item.summary == "a" * 300
    result = signal_tools.handle_item(tmp_path, {"story_id": story}, now=NOW)
    assert result.text == (
        '{"link":"","source":"Example Q","story_id":1,"summary":"'
        + "a" * 300
        + '","title":"Example Q covenant"}'
    )
    assert result.sources == (item.carried,)
    result = signal_tools.handle_search(tmp_path, {"query": "Example Q covenant"}, now=NOW)
    assert result.sources == (item.carried,)


def test_whitespace_summary_matches_signals_excerpt_entitlement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(store.open_db(tmp_path)) as db:
        vendor = _vendor(db, monkeypatch)
        store.set_source_policy(db, vendor, ai_permitted=True, shared_excerpt_permitted=True)
        story_id = _story(db, vendor, "Example Q covenant", NOW, "   ")
        source = next(s for s in ai_pass.pending(db, NOW) if s.id == story_id).as_admitted()

    assert source.used_excerpt is False
    item = signal_tools.item(tmp_path, story_id, now=NOW)
    assert item.carried.used_excerpt == source.used_excerpt


def test_a_revocation_between_retrieval_and_release_withholds(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db, iq_db() as iq:
        source = _source(db, "approved")
        _story(db, source, "Example P covenant", NOW)
        result = signal_tools.handle_search(tmp_path, {"query": "Example covenant"}, now=NOW)
        session = signal_carry.Holder("session", sid(1))
        signal_carry.carry(iq, session, result.sources, now=NOW)
        iq.commit()
        retained = signal_carry.carried(iq, (session,))
        assert len(retained) == 1
        assert signal_carry.before_release(tmp_path, retained) == signal_carry.Release()
        store.set_source_policy(db, source, ai_permitted=False)
        assert signal_carry.before_release(tmp_path, retained) == signal_carry.Withhold(
            "a source is no longer permitted", True
        )


def test_signal_store_is_only_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    opened: list[sqlite3.Connection] = []
    statements: list[str] = []
    open_ro = signal_carry.open_signal_ro

    def trace(root: Path) -> sqlite3.Connection:
        db = open_ro(root)
        db.set_trace_callback(statements.append)
        opened.append(db)
        return db

    monkeypatch.setattr(signal_carry, "open_signal_ro", trace)
    folder = tmp_path / "signal"
    # An active Signal writer already owns SQLite's WAL sidecars.
    with closing(store.open_db(tmp_path)) as db:
        sid = _source(db, "approved")
        story = _story(db, sid, "Example P covenant", NOW)
        files = {p.name for p in folder.iterdir()}
        durable = {
            name: (folder / name).read_bytes() for name in files if not name.endswith("-shm")
        }
        assert signal_tools.item(tmp_path, story, now=NOW).story_id == story
        assert {p.name for p in folder.iterdir()} == files
        assert {name: (folder / name).read_bytes() for name in durable} == durable
    assert [sql.split()[0] for sql in statements] == [
        "BEGIN",
        "SELECT",
        "SELECT",
        "SELECT",
        "ROLLBACK",
    ]
    assert len(opened) == 1
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].execute("SELECT 1")

    missing = tmp_path / "missing"
    with pytest.raises(signal_carry.NoLongerPermitted, match="^a source is no longer permitted$"):
        signal_tools.item(missing, story, now=NOW)
    assert not missing.exists()

    path = folder / "signal.db"
    path.write_bytes(b"Example Q is not a database")
    with caplog.at_level(logging.ERROR), pytest.raises(signal_carry.NoLongerPermitted) as failure:
        signal_tools.item(tmp_path, story, now=NOW)
    assert not failure.value.confirmed
    assert failure.value.__context__ is None
    assert len(caplog.records) == 1
    assert str(path) not in caplog.text and "Example Q" not in caplog.text


def test_withheld_tools_are_exactly_these_modules_tools() -> None:
    expected = {"signal_search", "signal_item", "rv_book_rows"}
    names = {signal_tools.SEARCH_TOOL, signal_tools.ITEM_TOOL, rv_tools.ROWS_TOOL}
    assert names == expected == signal_carry.WITHHELD_TOOLS
    assert all(not signal_carry.registrable(name) for name in names)

    modules = {"signal_tools", "rv_tools"}
    root = Path(__file__).resolve().parents[1]
    rv_source = root / "src/deploy_workflow/iq/rv_tools.py"
    for directory in ("src", "react_frontend"):
        for path in (root / directory).rglob("*.py"):
            tree = ast.parse(path.read_bytes(), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if (
                        path == rv_source
                        and node.module == "deploy_workflow.iq.signal_tools"
                        and [alias.name for alias in node.names] == ["ToolRefused"]
                    ):
                        continue
                    assert node.module.rsplit(".", 1)[-1] not in modules, path
                if isinstance(node, ast.Import | ast.ImportFrom):
                    imported = {name.name.rsplit(".", 1)[-1] for name in node.names}
                    assert not (modules & imported), path
