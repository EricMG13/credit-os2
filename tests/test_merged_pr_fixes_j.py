"""Group J: a backup left by a failed chat install is re-taken, not a permanent refusal."""

import os
import sqlite3
from contextlib import closing

import pytest
from test_iq_chat_store import CHAT_TABLES, _digests, _fail_install, _note, _tables

from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq.chat_backup import BACKUP
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import FILE, Store


def test_chat_install_succeeds_after_a_failed_install_and_a_later_input(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    store = Store(tmp_path)
    with monkeypatch.context() as patch:
        _fail_install(patch, after_last=False)
        with pytest.raises(StoreError):
            ChatStore(tmp_path)
    backup = tmp_path / BACKUP
    stale = _digests(backup)
    _note(store, "Written after the failed install")
    assert _digests(tmp_path / FILE) != stale

    ChatStore(tmp_path)

    assert CHAT_TABLES <= _tables(tmp_path / FILE)
    assert _digests(backup) != stale
    with closing(sqlite3.connect(backup)) as db:
        texts = [row[0] for row in db.execute("SELECT text FROM inputs")]
    assert texts == ["Written after the failed install"]


def _failed_then_other_installed(install, live, monkeypatch):
    from test_iq_install import _inject, other, probe

    family, neighbour = probe(), other()
    armed = _inject(monkeypatch, "execute", "CREATE TABLE probe_items")
    with pytest.raises(StoreError):
        install.ensure(live.parent, family)
    armed["on"] = False
    install.ensure(live.parent, neighbour)


def test_a_failed_removal_of_a_stale_backup_is_a_path_free_store_error(tmp_path, monkeypatch):
    from pathlib import Path

    from iq_install_fixtures import PROBE_BACKUP, make_slice_0
    from test_iq_install import probe

    from deploy_workflow.iq import install

    live = make_slice_0(tmp_path)
    _failed_then_other_installed(install, live, monkeypatch)
    backup = live.with_name(PROBE_BACKUP)
    prior = backup.read_bytes()
    real_replace = os.replace

    def refuse(source, destination):
        if Path(destination).name == PROBE_BACKUP:
            raise PermissionError(13, "denied", str(destination))
        return real_replace(source, destination)

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(StoreError) as caught:
        install.ensure(live.parent, probe())
    assert str(live.parent) not in str(caught.value)
    assert backup.read_bytes() == prior


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_a_non_stale_fault_in_a_leftover_backup_is_refused_and_kept(tmp_path, monkeypatch):
    from iq_install_fixtures import PROBE_BACKUP, make_slice_0
    from test_iq_install import probe

    from deploy_workflow.iq import install

    live = make_slice_0(tmp_path)
    _failed_then_other_installed(install, live, monkeypatch)
    backup = live.with_name(PROBE_BACKUP)
    backup.chmod(0o644)
    image = backup.read_bytes()

    with pytest.raises(install.CopyFailed):
        install.ensure(live.parent, probe())

    assert backup.read_bytes() == image
