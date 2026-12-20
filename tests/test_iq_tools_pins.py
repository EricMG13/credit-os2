"""Task 27 acceptance examples: pinned snapshot, single-transaction view and find_issuer."""

from __future__ import annotations

import json
import os
import socket
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import pytest

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Pin
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runner import ToolContext
from proof import iq_seed
from react_frontend import admission

P2_DIGEST = "600d76529c2a23b8f95c4e07a71aa28ec90991e043543c0df7bc7bb628e8a2d3"
Q1_DIGEST = "6146db41db3576fcd416287d352e4fbeb04a9a3b2fb2ea811a04d275d9b1fdc4"


def _make_deps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from react_frontend import iq_tools

    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path.resolve()
    accounts = root / "accounts"
    accounts.mkdir()
    accounts.chmod(0o700)
    files = root / "files"
    files.mkdir()
    files.chmod(0o700)
    layout = Layout(root / "library")
    return iq_tools.ToolDeps(
        layout=layout,
        accounts=accounts,
        watchlists=WatchlistStore(accounts),
        inputs=iq_store.Store(accounts),
        chats=ChatStore(accounts),
        files=files,
    )


def test_pins_for_reads_one_view(tmp_path: Path) -> None:
    from react_frontend import iq_tools

    layout = Layout((tmp_path / "library").resolve())
    iq_seed.publish(layout, "base")
    with closing(library_store.open_db(layout.engine / "library", read_only=True)) as db:
        digests = dict(
            db.execute("SELECT folder, delivery_sha256 FROM runs WHERE folder IN ('P2', 'Q1')")
        )
    assert digests == {"P2": P2_DIGEST, "Q1": Q1_DIGEST}
    expected = (
        Pin("id:xp", "P2", P2_DIGEST, "public"),
        Pin("id:xq", "Q1", Q1_DIGEST, "private"),
    )
    assert iq_tools.pins_for(layout, ("id:xp", "id:xq")) == expected
    assert iq_tools.pins_for(layout, ("id:xp", "id:unknown")) is None
    assert iq_tools.pins_for(layout, cast(Any, "id:xp")) is None
    assert iq_tools.pins_for(layout, cast(Any, b"id:xp")) is None
    assert iq_tools.pins_for(layout, cast(Any, bytearray())) is None
    assert iq_tools.pins_for(layout, cast(Any, memoryview(b""))) is None
    assert iq_tools.pins_for(layout, cast(Any, 123)) is None
    assert iq_tools.pins_for(layout, cast(Any, ("id:xp", 123))) is None


def test_one_read_transaction_per_view(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from react_frontend import iq_tools

    layout = Layout((tmp_path / "library").resolve())
    iq_seed.publish(layout, "base")
    statements: list[str] = []
    published: list[bool] = []
    real_open = admission.open_library_ro

    def traced_open(target: Layout) -> sqlite3.Connection:
        db = real_open(target)

        def trace(sql: str) -> None:
            statements.append(sql)
            if not published and "FROM runs" in sql:
                published.append(True)
                iq_seed.publish(target, "same-day")

        db.set_trace_callback(trace)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(admission, "open_library_ro", traced_open)
        first = iq_tools.view(layout, "P2")

    assert published == [True]
    begins = [sql for sql in statements if sql.strip().upper().startswith("BEGIN")]
    ends = [sql for sql in statements if sql.strip().upper() in ("COMMIT", "ROLLBACK")]
    assert len(begins) == 1
    assert len(ends) == 1
    assert statements[0] == begins[0]
    assert statements[-1] == ends[0]
    assert first is not None
    assert first.ref.folder == "P2"
    assert first.ref.digest == P2_DIGEST
    assert first.row["folder"] == "P2"
    assert isinstance(first.payload, Mapping)
    assert first.payload["run"]["folder"] == "P2"
    assert {ref.folder for ref in first.admitted} == {"P1", "P2", "Q1", "N1", "U1"}

    second = iq_tools.view(layout, "P2")
    assert second is not None
    assert {ref.folder for ref in second.admitted} == {"P1", "P2", "P3", "Q1", "N1", "U1"}
    added = iq_tools.view(layout, "P3")
    assert added is not None
    assert added.ref.folder == "P3"


def test_a_missing_case_kind_follows_the_publication(tmp_path: Path) -> None:
    from react_frontend import iq_tools

    checked_layout = Layout((tmp_path / "checked").resolve())
    iq_seed.publish(checked_layout, "base")
    checked_view = iq_tools.view(checked_layout, "N1")
    assert checked_view is not None
    assert checked_view.ref.case_kind is None
    assert checked_view.ref.label == "public"

    legacy_layout = Layout((tmp_path / "legacy").resolve())
    iq_seed.publish(legacy_layout, "base-legacy")
    legacy_view = iq_tools.view(legacy_layout, "N1")
    assert legacy_view is not None
    assert legacy_view.ref.case_kind is None
    assert legacy_view.ref.label == "private"


def test_a_hidden_run_has_no_view(tmp_path: Path) -> None:
    from react_frontend import iq_tools

    layout = Layout((tmp_path / "library").resolve())
    iq_seed.publish(layout, "base")
    assert iq_tools.view(layout, "P2") is not None
    iq_seed.hide(layout, "P2")
    assert iq_tools.view(layout, "P2") is None
    assert iq_tools.view(layout, None) is None


def test_no_library_is_none(tmp_path: Path) -> None:
    from react_frontend import iq_tools

    layout = Layout((tmp_path / "empty").resolve())
    assert iq_tools.view(layout, "P2") is None
    assert iq_tools.pins_for(layout, ("id:xp",)) is None


def test_find_issuer_in_a_public_and_a_private_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    tools = iq_tools.lookup_tools(deps)
    assert len(tools) == 1
    tool = tools[0]
    assert tool.name == "find_issuer"
    assert tool.inbound is True

    public_ctx = ToolContext(account_id=1, session_id="s1", label="public", pinned=())
    pub = tool.run({}, public_ctx)
    assert pub.label == "public"
    assert "Example P" in pub.text
    assert "Example N" in pub.text
    assert "Example Q" not in pub.text
    assert "Example U" not in pub.text
    pub_rows = json.loads(pub.text)["issuers"]
    assert [(r["key"], r["name"], r["folder"], r["as_of"]) for r in pub_rows] == [
        ("id:xn", "Example N", "N1", "2025-09-30"),
        ("id:xp", "Example P", "P2", "2025-09-30"),
    ]

    filtered = tool.run({"query": "example p"}, public_ctx)
    assert filtered.label == "public"
    assert [r["name"] for r in json.loads(filtered.text)["issuers"]] == ["Example P"]

    hidden_query = tool.run({"query": "Example Q"}, public_ctx)
    assert hidden_query.label == "public"
    assert json.loads(hidden_query.text)["issuers"] == []
    assert "Example Q" not in hidden_query.text

    private_ctx = ToolContext(account_id=1, session_id="s2", label="private", pinned=())
    priv = tool.run({}, private_ctx)
    assert priv.label == "private"
    priv_rows = json.loads(priv.text)["issuers"]
    assert [(r["key"], r["name"], r["folder"], r["as_of"]) for r in priv_rows] == [
        ("id:xn", "Example N", "N1", "2025-09-30"),
        ("id:xp", "Example P", "P2", "2025-09-30"),
        ("id:xq", "Example Q", "Q1", "2025-09-30"),
        ("id:xu", "Example U", "U1", "2025-09-30"),
    ]


def test_find_issuer_opens_no_connection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    tool = iq_tools.lookup_tools(deps)[0]

    def _forbid_socket(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket, "socket", _forbid_socket)
    pub = tool.run({}, ToolContext(account_id=1, session_id="s1", label="public", pinned=()))
    priv = tool.run({}, ToolContext(account_id=1, session_id="s2", label="private", pinned=()))
    assert pub.label == "public"
    assert "Example P" in pub.text
    assert priv.label == "private"
    assert "Example Q" in priv.text


def test_find_issuer_validates_args_and_query_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    tool = iq_tools.lookup_tools(deps)[0]
    ctx = ToolContext(account_id=1, session_id="s1", label="public", pinned=())

    assert tool.run(cast(Any, "bad"), ctx).text == "Invalid arguments."
    assert tool.run({"query": 123}, ctx).text == "Query must be a string."
    assert tool.run({"query": "x" * 201}, ctx).text == "Query is too long."
    at_limit = tool.run({"query": "x" * 200}, ctx)
    assert at_limit.label == "public"
    assert json.loads(at_limit.text)["issuers"] == []


def test_find_issuer_mixed_excludes_private_latest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "mixed")
    tool = iq_tools.lookup_tools(deps)[0]

    public_ctx = ToolContext(account_id=1, session_id="s1", label="public", pinned=())
    pub = tool.run({}, public_ctx)
    assert pub.label == "public"
    assert "Example M" not in pub.text
    assert json.loads(tool.run({"query": "Example M"}, public_ctx).text)["issuers"] == []

    private_ctx = ToolContext(account_id=1, session_id="s2", label="private", pinned=())
    priv = tool.run({}, private_ctx)
    assert priv.label == "private"
    priv_rows = json.loads(priv.text)["issuers"]
    assert ("id:xm", "Example M", "M2", "2025-09-30") in [
        (r["key"], r["name"], r["folder"], r["as_of"]) for r in priv_rows
    ]


def test_find_issuer_reverse_mixed_never_leaks_private_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "mixed")
    updates = (
        ("private", "XM", "Alpha Confidential", "Alpha Confidential", "M1"),
        ("public", "XM", "Zebra Public", "Zebra Public", "M2"),
        ("private", "SECRET42", "Shared Public", "Shared Public", "P1"),
        ("public", None, "Shared Public", "Shared Public", "P2"),
    )
    with closing(library_store.open_db(deps.layout.engine / "library")) as db, db:
        db.executemany(
            "UPDATE runs SET case_kind=?, issuer_id=?, issuer_name=?, recorded_name=? "
            "WHERE folder=?",
            updates,
        )
    tool = iq_tools.lookup_tools(deps)[0]
    public_ctx = ToolContext(account_id=1, session_id="s1", label="public", pinned=())

    pub = tool.run({}, public_ctx)
    assert pub.label == "public"
    assert "Alpha Confidential" not in pub.text
    assert "secret42" not in pub.text.casefold()
    rows = [(r["key"], r["name"], r["folder"], r["as_of"]) for r in json.loads(pub.text)["issuers"]]
    assert rows == [
        ("id:xn", "Example N", "N1", "2025-09-30"),
        ("name:Shared Public", "Shared Public", "P2", "2025-09-30"),
        ("id:xm", "Zebra Public", "M2", "2025-09-30"),
    ]
    assert json.loads(tool.run({"query": "alpha"}, public_ctx).text)["issuers"] == []
    assert json.loads(tool.run({"query": "secret42"}, public_ctx).text)["issuers"] == []
    zebra_rows = json.loads(tool.run({"query": "zebra"}, public_ctx).text)["issuers"]
    assert [r["name"] for r in zebra_rows] == ["Zebra Public"]
    assert iq_tools.pins_for(deps.layout, ("name:Shared Public",)) is None


def test_find_issuer_deduplicates_projected_public_issuer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    iq_seed.hide(deps.layout, "N1")
    iq_seed.hide(deps.layout, "U1")
    updates = (
        ("public", None, "Alpha", "Alpha", "P1"),
        ("public", "X1", "Alpha", "Alpha", "P2"),
        ("private", "X2", "Alpha", "Alpha", "Q1"),
    )
    with closing(library_store.open_db(deps.layout.engine / "library")) as db, db:
        db.executemany(
            "UPDATE runs SET case_kind=?, issuer_id=?, issuer_name=?, recorded_name=? "
            "WHERE folder=?",
            updates,
        )
    tool = iq_tools.lookup_tools(deps)[0]
    public_ctx = ToolContext(account_id=1, session_id="s1", label="public", pinned=())
    pub = tool.run({}, public_ctx)
    assert pub.label == "public"
    rows = [(r["key"], r["name"], r["folder"], r["as_of"]) for r in json.loads(pub.text)["issuers"]]
    assert rows == [
        ("id:x1", "Alpha", "P2", "2025-09-30"),
        ("name:Alpha", "Alpha", "P1", "2025-06-30"),
    ]

    private_ctx = ToolContext(account_id=1, session_id="s2", label="private", pinned=())
    with closing(library_store.open_db(deps.layout.engine / "library")) as db, db:
        db.execute("UPDATE runs SET case_kind='private', issuer_id='X1' WHERE folder='P1'")
    priv = tool.run({"query": "id:x1"}, private_ctx)
    assert priv.label == "private"
    assert [(r["key"], r["folder"]) for r in json.loads(priv.text)["issuers"]] == [("id:x1", "P2")]


def test_find_issuer_never_emits_private_latest_key_from_public_merge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "same-day")
    iq_seed.hide(deps.layout, "N1")
    iq_seed.hide(deps.layout, "U1")
    updates = (
        ("public", None, "Alpha", "Alpha", "2025-09-30", "P1"),
        ("public", "X1", "Alpha", "Alpha", "2025-06-30", "P2"),
        ("private", "X1", "Alpha", "Alpha", "2025-12-31", "P3"),
        ("private", "X2", "Alpha", "Alpha", "2025-06-30", "Q1"),
    )
    with closing(library_store.open_db(deps.layout.engine / "library")) as db, db:
        db.executemany(
            "UPDATE runs SET case_kind=?, issuer_id=?, issuer_name=?, recorded_name=?, as_of=? "
            "WHERE folder=?",
            updates,
        )
    tool = iq_tools.lookup_tools(deps)[0]
    public_ctx = ToolContext(account_id=1, session_id="s1", label="public", pinned=())
    pub = tool.run({"query": "Alpha"}, public_ctx)
    assert pub.label == "public"
    rows = [(r["key"], r["name"], r["folder"], r["as_of"]) for r in json.loads(pub.text)["issuers"]]
    assert rows == [("name:Alpha", "Alpha", "P1", "2025-09-30")]
    assert "id:x1" not in pub.text.casefold()
    assert "id:x2" not in pub.text.casefold()

    pub_pins = iq_tools.pins_for(deps.layout, ("name:Alpha",))
    assert pub_pins is not None
    assert [(pin.run, pin.label) for pin in pub_pins] == [("P1", "public")]
    priv_pins = iq_tools.pins_for(deps.layout, ("id:x1",))
    assert priv_pins is not None
    assert [(pin.run, pin.label) for pin in priv_pins] == [("P3", "private")]


def test_find_issuer_private_name_count_does_not_skew_public_tie_break(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_tools

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "same-day")
    iq_seed.hide(deps.layout, "Q1")
    iq_seed.hide(deps.layout, "N1")
    iq_seed.hide(deps.layout, "U1")
    updates = (
        ("private", "XM", "Gamma", "Gamma", "2025-03-31", "P1"),
        ("public", "XM", "Beta", "Beta", "2025-06-30", "P2"),
        ("public", "XM", "Gamma", "Gamma", "2025-09-30", "P3"),
    )
    with closing(library_store.open_db(deps.layout.engine / "library")) as db, db:
        db.executemany(
            "UPDATE runs SET case_kind=?, issuer_id=?, issuer_name=?, recorded_name=?, as_of=? "
            "WHERE folder=?",
            updates,
        )
    tool = iq_tools.lookup_tools(deps)[0]
    public_ctx = ToolContext(account_id=1, session_id="s1", label="public", pinned=())
    pub = tool.run({}, public_ctx)
    assert pub.label == "public"
    rows = [(r["key"], r["name"], r["folder"], r["as_of"]) for r in json.loads(pub.text)["issuers"]]
    assert rows == [("id:xm", "Beta", "P3", "2025-09-30")]
