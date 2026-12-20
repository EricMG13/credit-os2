"""A rejected symlink in the drop directory is removed, not audited on every poll (SIGNAL-Q-017)."""

from __future__ import annotations

import base64
import errno
import json
import os
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_signal_email_watch import _load_win32_watch, _WinErr

from deploy_workflow.signal import email_watch, ingest, store

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def _envelope(domain: str, message_id: str) -> bytes:
    head = f"From: D <d@{domain}>\r\nSubject: S1\r\nDate: Tue, 01 Dec 2026 11:00:00 +0000\r\n"
    raw = f"{head}Message-ID: {message_id}\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nbody"
    return json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "1.0",
            "mailbox_folder": "Inbox",
            "exported_at_utc": "2026-12-01T11:05:00Z",
            "raw_eml_b64": base64.b64encode(raw.encode()).decode(),
        }
    ).encode()


def _audit_rows(db: store.sqlite3.Connection) -> int:
    return int(db.execute("SELECT COUNT(*) FROM email_ingest_audit").fetchone()[0])


def test_symlinks_are_unlinked_once_and_targets_survive(tmp_path: Path) -> None:
    drop = tmp_path / "drop"
    drop.mkdir(mode=0o700)
    domain = drop / "incoming" / "spglobal.com"
    domain.mkdir(parents=True, mode=0o700)
    (drop / "incoming").chmod(0o700)
    target = tmp_path / "target"
    target.write_text("x")
    (domain / "zz.json").symlink_to(target)
    (drop / "incoming" / "top.json").symlink_to(target)
    with closing(store.open_db(tmp_path / "root")) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        (domain / "a.json").write_bytes(_envelope("spglobal.com", "<a@v>"))
        email_watch.watch_drop_dir_once(db, drop, NOW)
        assert not (domain / "zz.json").is_symlink()
        assert not (drop / "incoming" / "top.json").is_symlink()
        assert target.read_text() == "x"
        rows = _audit_rows(db)
        checks = db.execute("SELECT COUNT(*) FROM source_checks WHERE source_id=?", (sid,))
        checks_before = checks.fetchone()[0]
        email_watch.watch_drop_dir_once(db, drop, NOW + timedelta(minutes=1))
        assert _audit_rows(db) == rows
        again = db.execute("SELECT COUNT(*) FROM source_checks WHERE source_id=?", (sid,))
        assert again.fetchone()[0] == checks_before
        assert ingest.health(db, sid, NOW + timedelta(minutes=2)) is not None


_POSIX_ONLY = pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="platform lacks dir_fd")
_DbEnv = tuple[Path, Path, Path, Path, store.sqlite3.Connection, int]
_CtxPair = tuple[email_watch._Ctx, email_watch._Ctx]
_StagedEnv = tuple[Path, Path, Path, store.sqlite3.Connection, int, _CtxPair]


@contextmanager
def _db_env(tmp_path: Path) -> Iterator[_DbEnv]:
    (drop := tmp_path / "drop").mkdir(mode=0o700)
    (domain := drop / "incoming" / "spglobal.com").mkdir(parents=True, mode=0o700)
    (drop / "incoming").chmod(0o700)
    (claim_dir := drop / ".claiming").mkdir(mode=0o700)
    (target := tmp_path / "target").write_text("x", encoding="utf-8")
    with closing(store.open_db(tmp_path / "root")) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        yield drop, domain, claim_dir, target, db, sid


@contextmanager
def _staged_env(tmp_path: Path) -> Iterator[_StagedEnv]:
    with _db_env(tmp_path) as (_, domain, claim_dir, target, db, sid):
        src_ctx = email_watch._dir_open(domain)
        claim_ctx = email_watch._dir_open(claim_dir)
        try:
            yield domain, claim_dir, target, db, sid, (src_ctx, claim_ctx)
        finally:
            for ctx in (claim_ctx, src_ctx):
                if isinstance(ctx, int):
                    os.close(ctx)


def test_reject_symlink_unlinks_before_audit_so_post_audit_file_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _db_env(tmp_path) as (drop, domain, _, target, db, _):
        (link := domain / "zz.json").symlink_to(target)
        real_audit_fail = email_watch.audit_fail

        def swap_during_audit(*args: Any, **kwargs: Any) -> bool:
            if link.is_symlink():
                link.unlink()
            link.write_bytes(b"fresh-regular")
            return real_audit_fail(*args, **kwargs)

        monkeypatch.setattr(email_watch, "audit_fail", swap_during_audit)
        assert email_watch.watch_drop_dir_once(db, drop, NOW).rejected == 1
        assert link.exists() and not link.is_symlink()
        assert link.read_bytes() == b"fresh-regular" and target.read_text(encoding="utf-8") == "x"


def test_reject_symlink_rechecks_lstat_before_unlink(tmp_path: Path) -> None:
    with _staged_env(tmp_path) as (domain, _, _, db, sid, fds):
        (regular := domain / "not_a_link.json").write_bytes(b"keep-me")
        assert email_watch._reject_symlink(db, fds, sid, regular.name, NOW) is False
        assert regular.read_bytes() == b"keep-me" and _audit_rows(db) == 0


def test_symlink_remains_recoverable_when_audit_fail_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _db_env(tmp_path) as (drop, domain, claim_dir, target, db, _):
        (domain / "zz.json").symlink_to(target)
        real_audit_fail = email_watch.audit_fail

        def locked(*_args: Any, **_kwargs: Any) -> bool:
            raise store.sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(email_watch, "audit_fail", locked)
        with pytest.raises(store.sqlite3.OperationalError, match="database is locked"):
            email_watch.watch_drop_dir_once(db, drop, NOW)
        claims = list(claim_dir.glob("*.claim"))
        assert _audit_rows(db) == 0 and len(claims) == 1 and claims[0].is_symlink()
        monkeypatch.setattr(email_watch, "audit_fail", real_audit_fail)
        email_watch.watch_drop_dir_once(db, drop, NOW + timedelta(minutes=1))
        assert not list(claim_dir.glob("*.claim")) and _audit_rows(db) == 1
        row = db.execute("SELECT reason_code FROM email_ingest_audit").fetchone()
        assert row[0] == "REJECT_SYMLINK" and target.read_text(encoding="utf-8") == "x"


def _swap_on_rename(
    monkeypatch: pytest.MonkeyPatch, link: Path, replace_with: Callable[[], None]
) -> list[bool]:
    real_rename, swapped = os.rename, []

    def wrapped(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
        if src == "zz.json" and not swapped:
            swapped.append(True)
            link.unlink()
            replace_with()
        real_rename(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "rename", wrapped)
    return swapped


@_POSIX_ONLY
def test_reject_symlink_restores_non_symlink_swapped_before_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _staged_env(tmp_path) as (domain, _, target, db, sid, fds):
        (link := domain / "zz.json").symlink_to(target)
        swapped = _swap_on_rename(monkeypatch, link, lambda: link.write_bytes(b"real-envelope"))
        assert email_watch._reject_symlink(db, fds, sid, "zz.json", NOW) is False
        assert swapped and link.exists() and not link.is_symlink()
        assert link.read_bytes() == b"real-envelope" and _audit_rows(db) == 0


def test_vanished_symlink_between_dir_list_and_lstat_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _db_env(tmp_path) as (drop, domain, _, target, db, _):
        (link := domain / "zz.json").symlink_to(target)
        real_is_symlink = email_watch._is_symlink_entry

        def vanish_before_lstat(ctx: Any, name: str) -> bool:
            if name == "zz.json" and link.is_symlink():
                link.unlink()
            return real_is_symlink(ctx, name)

        monkeypatch.setattr(email_watch, "_is_symlink_entry", vanish_before_lstat)
        outcome = email_watch.watch_drop_dir_once(db, drop, NOW)
        assert outcome == email_watch.WatcherOutcome(True, 0, 0, 0)
        assert _audit_rows(db) == 0 and target.read_text(encoding="utf-8") == "x"


@_POSIX_ONLY
def test_reject_symlink_vanished_claim_after_rename_skips_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _staged_env(tmp_path) as (domain, claim_dir, target, db, sid, fds):
        (domain / "zz.json").symlink_to(target)
        real_rename = os.rename
        restore_calls: list[tuple[Any, ...]] = []

        def rename_then_vanish(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
            real_rename(src, dst, *args, **kwargs)
            if src == "zz.json":
                (claim_dir / str(dst)).unlink()

        monkeypatch.setattr(os, "rename", rename_then_vanish)
        monkeypatch.setattr(email_watch, "_restore_claim", lambda *a: restore_calls.append(a))
        assert email_watch._reject_symlink(db, fds, sid, "zz.json", NOW) is False
        assert not restore_calls and _audit_rows(db) == 0


@_POSIX_ONLY
def test_reject_symlink_restores_directory_swapped_before_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _staged_env(tmp_path) as (domain, claim_dir, target, db, sid, fds):
        (link := domain / "zz.json").symlink_to(target)

        def make_dir() -> None:
            link.mkdir(mode=0o700)
            (link / "keep.txt").write_text("dir-content", encoding="utf-8")

        swapped = _swap_on_rename(monkeypatch, link, make_dir)
        assert email_watch._reject_symlink(db, fds, sid, "zz.json", NOW) is False
        assert swapped and link.is_dir() and not link.is_symlink()
        assert (link / "keep.txt").read_text(encoding="utf-8") == "dir-content"
        assert not list(claim_dir.iterdir()) and _audit_rows(db) == 0
        assert target.read_text(encoding="utf-8") == "x"


@_POSIX_ONLY
def test_restore_dir_claim_collision_in_incoming_uses_dot_retry(tmp_path: Path) -> None:
    with _db_env(tmp_path) as (drop, domain, claim_dir, _, db, _):
        (staged := claim_dir / "c1.claim").mkdir(mode=0o700)
        (staged / "keep.json").write_bytes(_envelope("spglobal.com", "<keep@v>"))
        inc_fd = email_watch._dir_open(drop / "incoming")
        claim_fd = email_watch._dir_open(claim_dir)
        try:
            email_watch._restore_dir_claim(inc_fd, claim_fd, "c1.claim", domain.name)
        finally:
            os.close(claim_fd)
            os.close(inc_fd)
        assert not list(claim_dir.iterdir())
        (retry_dir,) = list((drop / "incoming").glob(".retry-*"))
        assert (retry_dir / "keep.json").exists()
        assert email_watch.watch_drop_dir_once(db, drop, NOW) == email_watch.WatcherOutcome(True)
        assert (retry_dir / "keep.json").exists() and _audit_rows(db) == 0


@_POSIX_ONLY
def test_restore_dir_claim_retries_on_rename_race(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _db_env(tmp_path) as (drop, domain, claim_dir, _, _, _):
        domain.rmdir()
        (staged := claim_dir / "c1.claim").mkdir(mode=0o700)
        (staged / "keep.json").write_bytes(b"{}")
        real_rename, raced = os.rename, []

        def collide_once(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
            if dst == "spglobal.com" and not raced:
                raced.append(True)
                domain.mkdir(mode=0o700)
                (domain / "other.json").write_bytes(b"{}")
                raise OSError(errno.ENOTEMPTY, "not empty")
            real_rename(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, "rename", collide_once)
        inc_fd = email_watch._dir_open(drop / "incoming")
        claim_fd = email_watch._dir_open(claim_dir)
        try:
            email_watch._restore_dir_claim(inc_fd, claim_fd, "c1.claim", "spglobal.com")
        finally:
            os.close(claim_fd)
            os.close(inc_fd)
        assert raced and not list(claim_dir.iterdir())
        (retry_dir,) = list((drop / "incoming").glob(".retry-*"))
        assert (retry_dir / "keep.json").exists()


def test_win32_reject_symlink_staged_rejects_and_guards_races(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _db_env(tmp_path) as (_, domain, claim_dir, target, db, sid):
        mod, st = _load_win32_watch(monkeypatch)
        (domain / "sym.json").symlink_to(target)
        assert mod._reject_symlink_staged(db, (domain, claim_dir), sid, "sym.json", NOW) is True
        assert len(st["renames"]) == 1 and len(st["disp"]) == 1 and len(st["closed"]) == 1
        assert _audit_rows(db) == 1

        (domain / "swap.json").symlink_to(target)
        with monkeypatch.context() as patch:
            patch.setattr(mod, "_win_attrs", lambda _h: 0x80)
            rejected = mod._reject_symlink_staged(db, (domain, claim_dir), sid, "swap.json", NOW)
            assert rejected is False
        assert len(st["renames"]) == 1 and len(st["disp"]) == 1 and len(st["closed"]) == 2
        assert _audit_rows(db) == 1

        (domain / "sym_busy.json").symlink_to(target)
        with monkeypatch.context() as patch:
            patch.setattr(mod, "_win_open", lambda *_a, **_k: (_ for _ in ()).throw(_WinErr(32)))
            assert (
                mod._reject_symlink_staged(db, (domain, claim_dir), sid, "sym_busy.json", NOW)
                is False
            )
        assert len(st["renames"]) == 1 and len(st["disp"]) == 1 and _audit_rows(db) == 1

        (domain / "sym_err.json").symlink_to(target)
        monkeypatch.setattr(
            mod,
            "audit_fail",
            lambda *_a, **_k: (_ for _ in ()).throw(store.sqlite3.OperationalError("locked")),
        )
        with pytest.raises(store.sqlite3.OperationalError, match="locked"):
            mod._reject_symlink_staged(db, (domain, claim_dir), sid, "sym_err.json", NOW)
        assert len(st["renames"]) == 2 and len(st["disp"]) == 1 and len(st["closed"]) == 3
        assert _audit_rows(db) == 1
