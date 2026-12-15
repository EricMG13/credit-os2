"""Answer key rows K1.4 and K1.9: passcodes are salted scrypt hashes, never stored, at most four
hashes at once, through one helper shared by `check_passcode` and `set_passcode`."""

from __future__ import annotations

import hashlib
import importlib
import secrets
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from test_passcode_store import NOW

from deploy_workflow.accounts import store

SCRYPT = {"n": 2**14, "r": 8, "p": 5, "dklen": 64, "maxmem": 64 * 1024 * 1024}


@pytest.fixture
def credentials() -> ModuleType:
    return importlib.import_module("deploy_workflow.accounts.credentials")


def scrypt(passcode: str, salt: bytes) -> bytes:
    return hashlib.scrypt(passcode.encode("utf-8"), salt=salt, **SCRYPT)


def reader(db: sqlite3.Connection, number: int) -> store.Account:
    return store.register_reader(
        db, tenant_id=f"t-{number}", object_id=f"o-{number}", name=f"Reader {number}",
        email=f"reader{number}@example.org", given_name=None, family_name=None, now=NOW,
    )  # fmt: skip


def files_bytes(folder: Path) -> bytes:
    names = ("accounts.db", "accounts.db-wal", "accounts.db-shm")
    return b"".join((folder / n).read_bytes() for n in names if (folder / n).exists())


def stored(db: sqlite3.Connection, account_id: int) -> tuple[bytes, bytes]:
    row = db.execute(
        "SELECT passcode_hash, passcode_salt FROM accounts WHERE id=?", (account_id,)
    ).fetchone()
    return bytes(row[0]), bytes(row[1])


def test_k1_4_passcodes_are_salted_scrypt_and_never_stored(
    tmp_path: Path, credentials: ModuleType
) -> None:
    folder = tmp_path / "store"
    db = store.open_db(folder)
    try:
        first, second, third = (reader(db, n) for n in (1, 2, 3))
        pw, pw_long = secrets.token_urlsafe(9), secrets.token_urlsafe(768)
        assert (len(pw), len(pw_long)) == (12, 1024)
        credentials.set_passcode(db, first.id, pw, now=NOW)
        credentials.set_passcode(db, second.id, pw, now=NOW)
        credentials.set_passcode(db, third.id, pw_long, now=NOW)
        (h1, s1), (h2, s2), (h3, s3) = (stored(db, a.id) for a in (first, second, third))
        assert len(s1) == len(s2) == 16
        assert s1 != s2
        assert h1 != h2
        assert h1 == scrypt(pw, s1)
        assert h2 == scrypt(pw, s2)
        assert h3 == scrypt(pw_long, s3)
        assert credentials.check_passcode(pw, h1, s1) is True
        assert credentials.check_passcode(pw, h2, s2) is True
        assert credentials.check_passcode(pw, h1, s2) is False
        assert credentials.check_passcode(pw + "x", h1, s1) is False
        assert credentials.check_passcode(pw_long, h3, s3) is True
        saved = store.account_by_id(db, first.id)
        assert saved is not None
        assert saved.passcode_set_at == NOW
        for bad in (pw[:11], "a" * 1025, "\ud800" * 12):
            with pytest.raises(store.StoreError):
                credentials.set_passcode(db, first.id, bad, now=NOW)
        with pytest.raises(store.Missing):
            credentials.set_passcode(db, 4040, pw, now=NOW)
        assert stored(db, first.id) == (h1, s1)
        # The salt is in the files, so the search can find something: it is not looking at nothing.
        open_files = files_bytes(folder)
        assert s1 in open_files
    finally:
        db.close()
    closed_files = files_bytes(folder)
    assert s1 in closed_files
    for files in (open_files, closed_files):
        for secret in (pw, pw_long):
            assert secret.encode() not in files


class Harness:
    """Patches `hashlib.scrypt` as `credentials` sees it so each call waits for `release`."""

    def __init__(self, credentials: ModuleType, patch: pytest.MonkeyPatch) -> None:
        self.lock = threading.Lock()
        self.release = threading.Event()
        self.four_in = threading.Event()
        self.five_in = threading.Event()
        self.inside = self.peak = 0
        self.kwargs: list[dict[str, object]] = []
        patch.setattr(credentials.hashlib, "scrypt", self.scrypt)

    def scrypt(self, _password: bytes, **kwargs: object) -> bytes:
        with self.lock:
            self.inside += 1
            self.peak = max(self.peak, self.inside)
            self.kwargs.append({k: v for k, v in kwargs.items() if k != "salt"})
            if self.inside >= 4:
                self.four_in.set()
            if self.inside >= 5:
                self.five_in.set()
        try:
            self.release.wait(timeout=20)
        finally:
            with self.lock:
                self.inside -= 1
        return bytes(64)

    def run(self, fillers: list[Callable[[], object]], fifth: Callable[[], object]) -> None:
        """Start the fillers, wait until four hash, then start the fifth: it must wait."""
        done = [threading.Event() for _ in range(len(fillers) + 1)]

        def wrap(job: Callable[[], object], flag: threading.Event) -> Callable[[], None]:
            def go() -> None:
                job()
                flag.set()

            return go

        threads = [
            threading.Thread(target=wrap(job, flag), daemon=True)
            for job, flag in zip([*fillers, fifth], done, strict=True)
        ]
        try:
            for thread in threads[:-1]:
                thread.start()
            assert self.four_in.wait(timeout=10), "four hashes never ran at once"
            threads[-1].start()
            assert not self.five_in.wait(timeout=1), "a fifth hash ran while four were inside"
            assert not done[-1].is_set()
        finally:
            self.release.set()
        for thread in threads:
            thread.join(timeout=20)
        assert all(flag.is_set() for flag in done)
        assert self.peak == 4
        assert self.kwargs == [SCRYPT] * len(self.kwargs)


def test_k1_9_five_checks_run_four_at_a_time(
    monkeypatch: pytest.MonkeyPatch, credentials: ModuleType
) -> None:
    harness = Harness(credentials, monkeypatch)
    results: list[bool] = []

    def check() -> None:
        results.append(credentials.check_passcode(secrets.token_urlsafe(9), bytes(64), bytes(16)))

    harness.run([check] * 4, check)
    assert results == [True] * 5
    assert len(harness.kwargs) == 5


def test_k1_9_set_passcode_shares_the_limit_as_the_fifth_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, credentials: ModuleType
) -> None:
    folder = tmp_path / "store"
    db = store.open_db(folder)
    account = reader(db, 1)
    db.close()
    harness = Harness(credentials, monkeypatch)

    def check() -> None:
        credentials.check_passcode(secrets.token_urlsafe(9), bytes(64), bytes(16))

    def set_one() -> None:
        own = store.open_db(folder)  # its own connection, in its own thread
        try:
            credentials.set_passcode(own, account.id, secrets.token_urlsafe(9), now=NOW)
        finally:
            own.close()

    harness.run([check] * 4, set_one)
    check_db = store.open_db(folder)
    try:
        saved = store.account_by_id(check_db, account.id)
        assert saved is not None
        assert saved.passcode_set_at == NOW
    finally:
        check_db.close()
