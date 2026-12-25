"""The chat store uses the installer (PR 1a-50; spec INK-10, INK-14, ruling I8-40)."""

import ast
import importlib
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from iq_install_fixtures import CHAT_SHA256, hand_install, make_slice_0, probe

from deploy_workflow.iq.store import FILE

_REAL_CONNECT = sqlite3.connect
_WRITES = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER")
_BACKUP = "iq.db.before-chat-1"
_SRC = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow"


@pytest.fixture
def install():
    return importlib.import_module("deploy_workflow.iq.install")


@pytest.fixture
def chat_store():
    return importlib.import_module("deploy_workflow.iq.chat_store")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    make_slice_0(tmp_path)
    return tmp_path


def _trace(monkeypatch):
    seen = []

    def connect(*args, **kwargs):
        db = _REAL_CONNECT(*args, **kwargs)
        db.set_trace_callback(seen.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    return seen


def _writes(seen):
    return [s for s in seen if s.lstrip().upper().startswith(_WRITES) or "IMMEDIATE" in s]


def _files(folder, *named):
    """Inode and bytes of `iq.db` and each named file (which must exist), and the WAL's bytes."""
    live = folder / FILE
    held = {}
    for path in (live, *named):
        assert path.exists(), path
        held[path] = (path.stat().st_ino, path.read_bytes())
    wal = live.with_name(FILE + "-wal")
    return held, wal.read_bytes() if wal.exists() else None


def _unchanged(before, after):
    """F12: the same inode and bytes; a WAL that was absent stays absent or empty."""
    assert after[0] == before[0]
    if before[1] is None:
        assert not after[1]
    else:
        assert after[1] == before[1]


def test_chat_accepts_a_file_holding_another_familys_triggers(
    folder, monkeypatch, install, chat_store
):
    """INK-14: another family's trigger no longer makes chat refuse (D1481)."""
    chat_store.ChatStore(folder)
    family = probe()
    install.ensure(folder, family)
    for call in (lambda: chat_store.ChatStore(folder), lambda: install.ensure(folder, family)):
        with monkeypatch.context() as patch:
            seen = _trace(patch)
            call()
        assert _writes(seen) == []


def test_the_chat_family_is_byte_identical(chat_store):
    """INK-10: the constants an installed file depends on."""
    chat = chat_store.CHAT
    assert chat.backup == "iq.db.before-chat-1"
    assert chat.version_key == "chat_schema_version"
    assert chat.hash_key == "chat_schema_sha256"
    assert chat.sha256 == CHAT_SHA256
    assert chat.version == 1
    assert chat_store._CHAT_SCHEMA == chat.schema
    assert chat.backup == importlib.import_module("deploy_workflow.iq.chat_backup").BACKUP
    assert chat.sha256 == importlib.import_module("deploy_workflow.iq.chat_schema").DDL_SHA256


def test_a_chat_file_installed_by_hand_is_accepted(folder, monkeypatch, chat_store):
    """INK-10: the file the old code made is accepted with no write and no backup."""
    ddl = importlib.import_module("deploy_workflow.iq.chat_schema").DDL
    hand_install(folder / FILE, ddl, "chat", CHAT_SHA256)
    before = _files(folder)
    with monkeypatch.context() as patch:
        seen = _trace(patch)
        chat_store.ChatStore(folder)
    assert _writes(seen) == []
    assert not (folder / _BACKUP).exists()
    _unchanged(before, _files(folder))


def _is_ensure(node, names):
    return (isinstance(node, ast.Name) and node.id in names) or (
        isinstance(node, ast.Attribute) and node.attr == "ensure"
    )


def test_only_the_chat_store_passes_copy():
    """Only the chat store reaches `ensure` with `copy=`; nothing touches `_install`."""
    found, private = [], []
    for path in sorted(_SRC.rglob("*.py")):
        rel = path.relative_to(_SRC).as_posix()
        nodes = list(ast.walk(ast.parse(path.read_text(encoding="utf-8"))))
        imports = [n for n in nodes if isinstance(n, ast.ImportFrom | ast.Import)]
        names = {"ensure"} | {
            a.asname for n in imports for a in n.names if a.name == "ensure" and a.asname
        }
        if rel != "iq/install.py":
            private += [rel for n in nodes if isinstance(n, ast.Attribute) and n.attr == "_install"]
            private += [
                rel for n in imports for a in n.names if a.name.split(".")[-1] == "_install"
            ]
        for node in nodes:
            if not isinstance(node, ast.Call):
                continue
            keys = [k.arg for k in node.keywords]
            if (_is_ensure(node.func, names) and ("copy" in keys or None in keys)) or (
                "copy" in keys and any(_is_ensure(a, names) for a in node.args)
            ):
                found.append(rel)
    assert found == ["iq/chat_store.py"]
    assert private == []


def test_chat_accepts_a_file_holding_the_real_1b_and_alerts_tables(folder, monkeypatch, chat_store):
    """I8-40: chat accepts a file that also holds the real slice 1b and alerts DDL."""
    schema_1b = importlib.import_module("deploy_workflow.iq.schema_1b")
    alerts_schema = importlib.import_module("deploy_workflow.iq.alerts_schema")
    chat_store.ChatStore(folder)
    with closing(_REAL_CONNECT(folder / FILE)) as db, db:
        schema_1b.create_all(db)
        alerts_schema.create_tables(db)
    before = _files(folder, folder / _BACKUP)
    with monkeypatch.context() as patch:
        seen = _trace(patch)
        chat_store.ChatStore(folder)
    assert _writes(seen) == []
    _unchanged(before, _files(folder, folder / _BACKUP))
