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


def _files(folder, *others):
    live = folder / FILE
    wal = live.with_name(FILE + "-wal")
    held = {p: p.read_bytes() for p in (live, *others) if p.exists()}
    return held, wal.read_bytes() if wal.exists() else b""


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
    assert _files(folder) == before


def test_only_the_chat_store_passes_copy():
    """Exactly one `ensure` call carries `copy=`, and it is the chat store's."""
    found = []
    for path in sorted(_SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name == "ensure" and any(k.arg == "copy" for k in node.keywords):
                found.append(path.relative_to(_SRC).as_posix())
    assert found == ["iq/chat_store.py"]


def test_chat_accepts_a_file_holding_the_real_1b_and_alerts_tables(
    folder, monkeypatch, chat_store
):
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
    after = _files(folder, folder / _BACKUP)
    assert after[0] == before[0]
    assert after[1] == before[1]
