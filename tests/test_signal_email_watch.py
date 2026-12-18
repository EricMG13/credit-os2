"""Tests for drop-directory watcher: POSIX permissions/races/FDs, CLI, and mocked 64-bit Win32."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import errno
import importlib.util
import json
import os
import sqlite3
import struct
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from deploy_workflow.signal import cli, email_ingest, email_watch, store

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _env(dom: str, subj: str, body: str, mid: str = "<w1@v>") -> bytes:
    h = f"From: D <d@{dom}>\r\nSubject: {subj}\r\nDate: Tue, 01 Dec 2026 11:00:00 +0000\r\n"
    raw = f"{h}Message-ID: {mid}\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{body}".encode()
    return json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "1.0",
            "mailbox_folder": "Inbox",
            "exported_at_utc": "2026-12-01T11:05:00Z",
            "raw_eml_b64": base64.b64encode(raw).decode(),
        }
    ).encode("utf-8")


AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # no geteuid on Windows


def _fd_count() -> int:
    return len(os.listdir("/dev/fd")) if Path("/dev/fd").exists() else 0


def _mk_drop(base: Path) -> tuple[Path, Path, Path, Path]:
    drop = base / "drop"
    drop.mkdir(mode=0o700)
    (inc := drop / "incoming").mkdir(mode=0o700)
    (sp := inc / "spglobal.com").mkdir(mode=0o700)
    tgt = base / "secret.txt"
    tgt.write_text("secret", encoding="utf-8")
    return drop, inc, sp, tgt


def test_drop_dir_guards_symlinks_and_fd_cleanup(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX permission/FD checks")
    assert email_ingest.DropDirWatcher is email_watch.DropDirWatcher
    assert email_ingest.watch_drop_dir_once is email_watch.watch_drop_dir_once
    drop, inc, _, tgt = _mk_drop(tmp_path)
    watch = email_watch.watch_drop_dir_once

    with closing(store.open_db(tmp_path / "r")) as db:
        store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        for bad_mode in (0o777, 0o770):
            drop.chmod(bad_mode)
            with pytest.raises(PermissionError):
                watch(db, drop, NOW)
        drop.chmod(0o700)
        (sym := tmp_path / "sym_drop").symlink_to(drop)
        (sym_lock := tmp_path / "sym_lock").mkdir(mode=0o700)
        (sym_lock / ".watcher.lock").symlink_to(tgt)
        (inc_sym := tmp_path / "inc_sym").mkdir(mode=0o700)
        (inc_sym / "incoming").symlink_to(inc)
        (inc_reg := tmp_path / "inc_reg").mkdir(mode=0o700)
        (inc_reg / "incoming").write_bytes(b"not-dir")

        for p in (sym, inc_sym):
            with pytest.raises(PermissionError):
                watch(db, p, NOW)
        with pytest.raises(store.StoreError):
            watch(db, inc_reg, NOW)
        b_fd = _fd_count()
        with pytest.raises(OSError) as lexc:
            watch(db, sym_lock, NOW)
        assert lexc.value.errno == errno.ELOOP and _fd_count() == b_fd

        with mock.patch.object(store, "sources", side_effect=sqlite3.OperationalError("boom")):
            b_fd2 = _fd_count()
            with pytest.raises(sqlite3.OperationalError, match="boom"):
                watch(db, drop, NOW)
            assert _fd_count() == b_fd2


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission checks")
@pytest.mark.skipif(AS_ROOT, reason="root enters any folder")
def test_drop_dir_unreadable_claiming_folder_raises_permission_error(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path / "r")) as db:
        store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        (ea_drop := tmp_path / "ea_drop").mkdir(mode=0o700)
        (ea_cl := ea_drop / ".claiming").mkdir(mode=0o000)
        try:
            with pytest.raises(PermissionError):
                email_watch.watch_drop_dir_once(db, ea_drop, NOW)
        finally:
            ea_cl.chmod(0o700)


def test_drop_dir_recovery_ingest_and_cli(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX drop-dir test")
    root = tmp_path / "r"
    drop, inc, sp, tgt = _mk_drop(tmp_path)
    (unk := inc / "unknown.example").mkdir(mode=0o700)
    (cl := drop / ".claiming").mkdir(mode=0o700)
    (cl / "old.claim").write_bytes(b"partial")
    (cl / "bad.claim").symlink_to(tgt)
    (unk / "u.json").write_bytes(b"{}")
    (sp / "ok.json").write_bytes(_env("spglobal.com", "SP Drop", "Secret body"))
    (sp / "bare.eml").write_bytes(b"From: a@spglobal.com\r\n\r\nhi")

    with closing(store.open_db(root)) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        out = email_watch.watch_drop_dir_once(db, drop, NOW)
        assert out == email_watch.WatcherOutcome(True, recovered=1, imported=1, rejected=2)
        assert not (cl / "old.claim").exists() and not (cl / "bad.claim").exists() and tgt.exists()
        sum_sql = "SELECT summary FROM stories WHERE source_id=?"
        assert db.execute(sum_sql, (sid,)).fetchone()[0] == ""
        codes = {r[0] for r in db.execute("SELECT reason_code FROM email_ingest_audit").fetchall()}
        exp_c = {"RECOVERED_INTERRUPTED_CLAIM", "REJECT_SYMLINK", "REJECT_UNKNOWN_DOMAIN_DIR"}
        assert exp_c <= codes

    (sp / "cli.json").write_bytes(_env("spglobal.com", "SP CLI", "Body", "<w2@v>"))
    assert cli.main(["--root", str(root), "ingest", "--email-drop-dir", str(drop)]) == 0
    with closing(store.open_db(root)) as db:
        assert db.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 2


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX drop-dir test")
@pytest.mark.parametrize("pause_during_parse", [False, True])
def test_paused_drop_source_retains_refusal_attribution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pause_during_parse: bool
) -> None:
    drop, _, domain, _ = _mk_drop(tmp_path)
    path = domain / "paused.json"
    path.write_bytes(_env("spglobal.com", "Credit update", "Daily credit commentary."))
    root = tmp_path / "r"
    with closing(store.open_db(root)) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        if pause_during_parse:
            parse = email_ingest.email_parsers.parse_vendor_envelope

            def pause(raw: bytes, **kwargs: Any) -> Any:
                parsed = parse(raw, **kwargs)
                with closing(store.open_db(root)) as second:
                    store.set_source_state(second, sid, "paused")
                return parsed

            monkeypatch.setattr(email_ingest.email_parsers, "parse_vendor_envelope", pause)
        else:
            store.set_source_state(db, sid, "paused")

        assert email_watch.watch_drop_dir_once(db, drop, NOW) == email_watch.WatcherOutcome(
            True, recovered=0, imported=0, rejected=1
        )
        audit = db.execute(
            "SELECT source_id, transport, reason_code FROM email_ingest_audit"
        ).fetchall()
        assert len(audit) == 1
        assert tuple(audit[0][:2]) == (sid, "drop_dir")
        assert audit[0]["reason_code"] != "REJECT_UNKNOWN_DOMAIN_DIR"
        check = store.last_check(db, sid)
        assert check is not None and (check["ok"], check["reason"]) == (0, audit[0]["reason_code"])
        assert db.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 0
    assert not path.exists() and not list((drop / ".claiming").iterdir())


def test_posix_flock_contention_and_claim_toctou_races(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX flock/TOCTOU checks")
    root = tmp_path / "r"
    drop, _, sp, tgt = _mk_drop(tmp_path)
    with closing(store.open_db(root)) as db:
        store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")

    code = (
        "import sys; from datetime import UTC, datetime; from pathlib import Path; "
        "from deploy_workflow.signal import email_watch, store; "
        f"db=store.open_db(Path({str(root)!r})); "
        f"w=email_watch.DropDirWatcher(Path({str(drop)!r})); w.acquire(db, datetime.now(UTC)); "
        f"(Path({str(drop)!r})/'.claiming'/'live.claim').write_bytes(b'busy'); "
        "print('LOCKED', flush=True); sys.stdin.readline(); w.close(); db.close()"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        assert proc.stdout is not None and proc.stdout.readline().strip() == "LOCKED"
        with closing(store.open_db(root)) as db:
            assert email_watch.watch_drop_dir_once(db, drop, NOW).locked is False
            assert (drop / ".claiming" / "live.claim").read_bytes() == b"busy"
    finally:
        proc.communicate("\n", timeout=5)
        assert proc.returncode == 0

    orig_rename = os.rename

    def _mk_dir(d: Any, dfd: int | None) -> None:
        os.mkdir(d, 0o700, dir_fd=dfd)
        (drop / ".claiming" / str(d) / "nested").write_bytes(b"1")

    def swap_with(act: Any) -> Any:
        def _wrap(s: Any, d: Any, **kw: Any) -> None:
            orig_rename(s, d, **kw)
            os.unlink(d, dir_fd=kw.get("dst_dir_fd"))
            act(d, kw.get("dst_dir_fd"))

        return _wrap

    with closing(store.open_db(root)) as db:
        q = "SELECT reason_code FROM email_ingest_audit ORDER BY id DESC LIMIT 1"
        cases = (
            ("a.json", lambda d, fd: os.symlink(tgt, d, dir_fd=fd), "REJECT_SYMLINK"),
            ("b.json", _mk_dir, "REJECT_MALFORMED_ENVELOPE"),
            ("c.json", lambda d, fd: os.mkfifo(d, 0o600, dir_fd=fd), "REJECT_MALFORMED_ENVELOPE"),
        )
        for fn, act, exp in cases:
            (sp / fn).write_bytes(b"{}")
            with mock.patch("os.rename", side_effect=swap_with(act)):
                out = email_watch.watch_drop_dir_once(db, drop, NOW)
            assert out.rejected == 1 and list((drop / ".claiming").iterdir()) == []
            assert db.execute(q).fetchone()[0] == exp


class _WinErr(OSError):
    def __init__(self, code: int = 0) -> None:
        super().__init__(code, "win32")
        self.winerror = code


def _simulate_win_acl(k32: Any, st: dict[str, Any]) -> None:
    sid_header = bytes((1, 1, 0, 0, 0, 0, 0, 5))
    user_sid = sid_header + struct.pack("<I", 1001)
    peer_sid = sid_header + struct.pack("<I", 1002)
    owner = ctypes.create_string_buffer(user_sid)
    acl = ctypes.create_string_buffer(struct.pack("<BBHHH", 2, 0, 28, 1, 0))
    ace = ctypes.create_string_buffer(struct.pack("<BBHI", 0, 0, 20, 1) + user_sid)

    def _get_token(_token: Any, _kind: int, buf: Any, size: int, needed: Any) -> int:
        ctypes.cast(needed, ctypes.POINTER(wt.DWORD)).contents.value = ctypes.sizeof(
            ctypes.c_void_p
        )
        if not size:
            return 0
        ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(owner)
        return 1

    def _get_acl(*args: Any) -> int:
        for idx, value in ((3, owner), (5, acl), (7, acl)):
            ctypes.cast(args[idx], ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(value)
        return 0

    def _get_ace(_acl: Any, _idx: int, result: Any) -> int:
        ace[8:20] = peer_sid if st["public_acl"] else user_sid
        ctypes.cast(result, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(ace)
        return 1

    def _equal_sid(a: Any, b: Any) -> bool:
        return bool(ctypes.string_at(a, 12) == ctypes.string_at(b, 12))

    k32.IsValidAcl.return_value = True
    k32.GetTokenInformation.side_effect = _get_token
    k32.GetSecurityInfo.side_effect = _get_acl
    k32.GetAce.side_effect = _get_ace
    k32.EqualSid.side_effect = _equal_sid


def _load_win32_watch(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, dict[str, Any]]:
    st: dict[str, Any] = {
        "h": 0x1_0000_0000,
        "err": 0,
        "files": {},
        "closed": [],
        "disp": [],
        "renames": [],
        "rename_attempts": [],
        "rename_errors": {},
        "fail_read": False,
        "contend": False,
        "public_acl": False,
    }

    def _create(*args: Any) -> int:
        p = str(args[0])
        if st["contend"] and p.endswith(".watcher.lock"):
            st["err"] = 32
            return int(ctypes.c_void_p(-1).value or -1)
        st["h"] += 1
        a = 0x10 if Path(p).is_dir() else 0x400 if "sym" in p else 0x80
        st["files"][st["h"]] = {"path": p, "attrs": a}
        return int(st["h"])

    def _gfi(h: wt.HANDLE, _c: int, buf: Any, _s: int) -> int:
        a = st["files"][int(h.value or 0)]["attrs"]
        buf[:40] = b"\x00" * 32 + a.to_bytes(4, "little") + b"\x00" * 4
        return 1

    def _sfi(h: wt.HANDLE, cls: int, buf: Any, sz: int) -> int:
        if cls == 3:
            raw = ctypes.string_at(buf, sz)
            cdc = "utf-32-le" if ctypes.sizeof(ctypes.c_wchar) == 4 else "utf-16-le"
            dst = raw[20:].decode(cdc).rstrip("\x00")
            st["rename_attempts"].append((int(h.value or 0), raw[0], dst))
            if code := st["rename_errors"].pop(dst, 0):
                st["err"] = code
                return 0
            st["renames"].append((int.from_bytes(raw[16:20], "little"), dst))
        elif cls == 4:
            st["disp"].append(st["files"][int(h.value or 0)]["path"])
        return 1

    def _read(_h: wt.HANDLE, _b: Any, _n: int, got: Any, _o: Any) -> int:
        if st["fail_read"]:
            st["err"] = 5
            return 0
        ctypes.cast(got, ctypes.POINTER(wt.DWORD)).contents.value = 0
        return 1

    k32 = mock.Mock()
    _simulate_win_acl(k32, st)
    k32.CreateFileW.side_effect, k32.GetFileInformationByHandleEx.side_effect = _create, _gfi
    k32.SetFileInformationByHandle.side_effect, k32.ReadFile.side_effect = _sfi, _read
    k32.CloseHandle.side_effect = lambda h: st["closed"].append(int(h.value or 0)) or 1
    monkeypatch.setattr(sys, "platform", "win32")
    patches = (
        ("WinDLL", lambda *a, **k: k32),
        ("set_last_error", lambda e: st.__setitem__("err", e)),
        ("get_last_error", lambda: int(st["err"])),
        ("WinError", _WinErr),
        ("wintypes", wt),
    )
    for attr, val in patches:
        monkeypatch.setattr(ctypes, attr, val, raising=False)
    spec = importlib.util.spec_from_file_location("_win32_email_watch", email_watch.__file__)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, st


def test_win32_64bit_handles_rename_disposition_read_and_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod, st = _load_win32_watch(monkeypatch)
    assert mod._K32.CreateFileW.restype == wt.HANDLE and mod._K32.ReadFile.restype == wt.BOOL
    (drop := tmp_path / "drop_🔥").mkdir()
    (cl := drop / ".claiming").mkdir()
    (inc := drop / "incoming").mkdir()
    (inc / "a.json").write_bytes(b"{}")
    for fn in ("orphan.claim", "sym.claim"):
        (cl / fn).write_bytes(b"a")
        mod._claim_read(cl, cl, fn, delete_only=True)
    assert len(st["disp"]) == 2 and st["renames"] == []

    st["fail_read"] = True
    with pytest.raises(OSError):
        mod._claim_read(inc, cl, "a.json")
    fn_len, dst = st["renames"][0]
    assert Path(dst).is_absolute() and fn_len == len(dst.encode("utf-16-le"))
    assert len(st["disp"]) == 3 and len(st["closed"]) >= 3

    with (
        mock.patch.object(mod, "_dir_open", side_effect=[drop, OSError("claim failed")]),
        pytest.raises(OSError, match="claim failed"),
    ):
        mod._lock_open(drop)
    assert any(h > 0x1_0000_0000 for h in st["closed"])
    st["contend"] = True
    assert mod._lock_open(drop) is None


@pytest.mark.parametrize(("renamed", "expected_disposals"), [(False, 0), (True, 1)])
def test_win32_refusal_disposes_only_a_moved_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, renamed: bool, expected_disposals: int
) -> None:
    mod, st = _load_win32_watch(monkeypatch)
    (incoming := tmp_path / "incoming").mkdir()
    (claiming := tmp_path / ".claiming").mkdir()
    (incoming / "mail.json").write_bytes(b"{}")
    received = []

    def refuse_read(_handle: int, _target: Path, mark_renamed: Any) -> bytes:
        if renamed:
            mark_renamed()
        raise mod.sanitize.QuarantineError("REJECT_MALFORMED_ENVELOPE")

    def record_refusal(error: Any) -> Any:
        received.append(error.reason_code)
        return mod._ClaimResult(imported=False, durable=True)

    monkeypatch.setattr(mod, "_read_claim", refuse_read)
    result = mod._claim_read(incoming, claiming, "mail.json", process=record_refusal)
    assert result == (False, True)
    assert received == ["REJECT_MALFORMED_ENVELOPE"]
    assert len(st["closed"]) == 1
    assert len(st["disp"]) == expected_disposals


def test_watcher_leaves_exporter_staging_file_until_final_rename(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX drop fixture")
    drop, _, domain, _ = _mk_drop(tmp_path)
    staged = domain / "mail.json.tmp"
    raw = _env("spglobal.com", "Ratings note", "A public report.")
    staged.write_bytes(raw)

    with closing(store.open_db(tmp_path / "desk")) as db:
        store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        assert email_watch.watch_drop_dir_once(db, drop, NOW) == email_watch.WatcherOutcome(True)
        assert staged.read_bytes() == raw
        assert db.execute("SELECT COUNT(*) FROM email_ingest_audit").fetchone()[0] == 0
        staged.rename(domain / "mail.json")
        assert email_watch.watch_drop_dir_once(db, drop, NOW).imported == 1


@pytest.mark.parametrize("exposed_dir", ("drop", "incoming", "domain", "claiming"))
def test_watcher_refuses_group_or_world_readable_drop_directories(
    tmp_path: Path, exposed_dir: str
) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX permissions")
    drop, incoming, domain, _ = _mk_drop(tmp_path)
    claiming = drop / ".claiming"
    claiming.mkdir(mode=0o700)
    path = {"drop": drop, "incoming": incoming, "domain": domain, "claiming": claiming}[exposed_dir]
    path.chmod(0o750)
    mail = domain / "envelope.json"
    raw = _env("spglobal.com", "Ratings note", "A public report.")
    mail.write_bytes(raw)

    with closing(store.open_db(tmp_path / "desk")) as db:
        store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        with pytest.raises(PermissionError, match="unsafe drop directory"):
            email_watch.watch_drop_dir_once(db, drop, NOW)
        assert db.execute("SELECT COUNT(*) FROM email_ingest_audit").fetchone()[0] == 0
        assert mail.read_bytes() == raw


def test_win32_watcher_refuses_acl_open_to_another_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drop, _, domain, _ = _mk_drop(tmp_path)
    envelope = domain / "vendor.json"
    raw = _env("spglobal.com", "Ratings note", "A public report.")
    envelope.write_bytes(raw)
    mod, simulated = _load_win32_watch(monkeypatch)
    simulated["public_acl"] = True

    with pytest.raises(PermissionError, match="private"):
        mod._lock_open(drop)

    assert envelope.read_bytes() == raw
    assert simulated["renames"] == [] and simulated["disp"] == []


def test_watcher_recovers_only_files_with_a_claim_suffix(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX drop fixture")
    drop, _, _, _ = _mk_drop(tmp_path)
    claiming = drop / ".claiming"
    claiming.mkdir(mode=0o700)
    (claiming / "interrupted.claim").write_bytes(b"old envelope")
    other = claiming / "unrelated.txt"
    other.write_bytes(b"keep")

    with closing(store.open_db(tmp_path / "desk")) as db:
        assert email_watch.watch_drop_dir_once(db, drop, NOW).recovered == 1
        assert other.read_bytes() == b"keep"
        assert not (claiming / "interrupted.claim").exists()


def test_watcher_reports_a_failed_claim_unlink_after_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX unlink failure")
    drop, _, domain, _ = _mk_drop(tmp_path)
    raw = _env("spglobal.com", "Ratings note", "A public report.")
    (domain / "envelope.json").write_bytes(raw)
    unlink = os.unlink

    def fail_claim_unlink(path: str, *, dir_fd: int | None = None) -> None:
        if dir_fd is not None and path.endswith(".claim"):
            raise OSError(errno.EIO, "claim unlink failed")
        unlink(path, dir_fd=dir_fd)

    with closing(store.open_db(tmp_path / "desk")) as db:
        store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        monkeypatch.setattr(email_watch.os, "unlink", fail_claim_unlink)
        with pytest.raises(OSError, match="claim unlink failed"):
            email_watch.watch_drop_dir_once(db, drop, NOW)
        assert db.execute("SELECT title FROM stories").fetchone()[0] == "Ratings note"
        (claim,) = (drop / ".claiming").glob("*.claim")
        assert claim.read_bytes() == raw


def _assert_pending_retry(db: sqlite3.Connection, drop: Path, domain: Path, raw: bytes) -> None:
    assert not list((drop / ".claiming").iterdir())
    assert raw in [file.read_bytes() for file in domain.iterdir()]
    assert db.execute("SELECT 1 FROM stories").fetchall() == []
    assert db.execute("SELECT 1 FROM source_checks").fetchall() == []
    assert db.execute("SELECT 1 FROM email_ingest_audit").fetchall() == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX drop-dir test")
@pytest.mark.parametrize("arrival", ["none", "same-id", "distinct-id"])
def test_store_error_returns_the_original_claim_for_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, arrival: str
) -> None:
    drop, _, domain, _ = _mk_drop(tmp_path)
    first = _env("spglobal.com", "Original", "Private body one.")
    second_id = "<w2@v>" if arrival == "distinct-id" else "<w1@v>"
    later = _env("spglobal.com", "Later arrival", "Private body two.", second_id)
    path = domain / "mail.json"
    path.write_bytes(first)

    def fail_import(*_args: Any, **_kwargs: Any) -> None:
        assert not path.exists()
        if arrival != "none":
            path.write_bytes(later)
        raise store.StoreError("private error details")

    with closing(store.open_db(tmp_path / "desk")) as db, email_watch.DropDirWatcher(drop) as w:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        with monkeypatch.context() as patch:
            patch.setattr(email_watch, "import_email_bytes", fail_import)
            assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True)
        _assert_pending_retry(db, drop, domain, first)
        assert f"source {sid}" in caplog.text and "StoreError" in caplog.text
        assert "private error details" not in caplog.text and "Private body" not in caplog.text
        claimed = sorted((f.name, f.read_bytes()) for f in domain.iterdir() if f != path)
        if arrival == "none":
            assert path.read_bytes() == first and not claimed
        else:
            assert path.read_bytes() == later
            ((name, original),) = claimed
            assert not name.startswith(".") and name.endswith(".json") and original == first
        assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(
            True, imported=1 if arrival == "none" else 2
        )
        assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True)
        rows = [row[0] for row in db.execute("SELECT title FROM stories ORDER BY title")]
        if arrival == "same-id":
            assert len(rows) == 1 and rows[0] in {"Original", "Later arrival"}
        else:
            assert rows == (
                ["Later arrival", "Original"] if arrival == "distinct-id" else ["Original"]
            )
        reasons = [row[0] for row in db.execute("SELECT reason_code FROM email_ingest_audit")]
        assert reasons == ["IMPORTED"] * (1 if arrival == "none" else 2)
        assert not list(domain.iterdir()) and not list((drop / ".claiming").iterdir())


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX drop-dir test")
@pytest.mark.parametrize("case", ["valid", "malformed", "paused", "unreadable"])
def test_busy_database_returns_claims_for_import_and_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, case: str
) -> None:
    drop, _, domain, _ = _mk_drop(tmp_path)
    raw = b"{}" if case == "malformed" else _env("spglobal.com", "Ratings", "Private body.")
    path = domain / "mail.json"
    path.write_bytes(raw)
    if case == "unreadable":

        def refuse_read(*_args: Any) -> bytes:
            raise email_watch.sanitize.QuarantineError("REJECT_OVERSIZE_ENVELOPE")

        monkeypatch.setattr(email_watch, "_read_claim", refuse_read)
    root = tmp_path / "desk"
    with closing(store.open_db(root)) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        if case == "paused":
            store.set_source_state(db, sid, "paused")
        db.execute("PRAGMA busy_timeout=0")
        with closing(store.open_db(root)) as holder, email_watch.DropDirWatcher(drop) as w:
            holder.execute("BEGIN IMMEDIATE")
            assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True)
            assert path.read_bytes() == raw
            _assert_pending_retry(db, drop, domain, raw)
            assert f"source {sid}" in caplog.text and "OperationalError" in caplog.text
            assert "database is locked" not in caplog.text and "Private body" not in caplog.text
            holder.rollback()
        expected = {
            "valid": "IMPORTED",
            "malformed": "REJECT_MALFORMED_ENVELOPE",
            "paused": "REJECT_SOURCE_NOT_APPROVED",
            "unreadable": "REJECT_OVERSIZE_ENVELOPE",
        }[case]
        with email_watch.DropDirWatcher(drop) as fresh:
            assert fresh.poll_once(db, NOW) == email_watch.WatcherOutcome(
                True, imported=int(case == "valid"), rejected=int(case != "valid")
            )
            assert fresh.poll_once(db, NOW) == email_watch.WatcherOutcome(True)
        audits = db.execute("SELECT source_id, reason_code FROM email_ingest_audit")
        assert [tuple(row) for row in audits] == [(sid, expected)]
        check = store.last_check(db, sid)
        assert check is not None and check["ok"] == int(case == "valid")
        assert check["reason"] == ("1 new (imported)" if case == "valid" else expected)
        assert db.execute("SELECT count(*) FROM stories").fetchone()[0] == int(case == "valid")
        assert not list(domain.iterdir()) and not list((drop / ".claiming").iterdir())


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX drop-dir test")
@pytest.mark.skipif(AS_ROOT, reason="root reads any file")
def test_posix_read_error_returns_claim_until_permissions_are_restored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    drop, _, domain, _ = _mk_drop(tmp_path)
    raw = _env("spglobal.com", "Ratings", "Private body.")
    path = domain / "mail.json"
    path.write_bytes(raw)
    path.chmod(0o200)
    with closing(store.open_db(tmp_path / "desk")) as db, email_watch.DropDirWatcher(drop) as w:
        store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True)
        path.chmod(0o600)
        assert path.read_bytes() == raw
        _assert_pending_retry(db, drop, domain, raw)
        assert "PermissionError" in caplog.text and "Private body" not in caplog.text
        assert "mail.json" not in caplog.text and ".claim" not in caplog.text
        assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True, imported=1)
        assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX drop-dir test")
@pytest.mark.parametrize("failure", [errno.EPERM, errno.ENOTSUP, errno.EXDEV])
def test_posix_unsupported_restore_surfaces_error_and_keeps_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: int
) -> None:
    drop, _, domain, _ = _mk_drop(tmp_path)
    raw = _env("spglobal.com", "Ratings", "Private body.")
    path = domain / "mail.json"
    path.write_bytes(raw)

    def fail_link(*_args: Any, **_kwargs: Any) -> None:
        raise OSError(failure, "link unavailable")

    with closing(store.open_db(tmp_path / "desk")) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        store.set_source_state(db, sid, "paused")
        monkeypatch.setattr(email_watch.os, "link", fail_link)
        with (
            mock.patch.object(email_watch, "audit_fail", side_effect=store.StoreError("private")),
            pytest.raises(OSError) as error,
        ):
            email_watch.watch_drop_dir_once(db, drop, NOW)
        assert error.value.errno == failure
        (claim,) = (drop / ".claiming").iterdir()
        assert claim.read_bytes() == raw and not path.exists()
        assert db.execute("SELECT 1 FROM email_ingest_audit").fetchall() == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX drop-dir test")
def test_busy_startup_retries_orphan_recovery_on_the_same_watcher(tmp_path: Path) -> None:
    drop, _, _, _ = _mk_drop(tmp_path)
    (claiming := drop / ".claiming").mkdir(mode=0o700)
    (old := claiming / "old.claim").write_bytes(b"Interrupted mail.")
    root = tmp_path / "desk"
    with (
        closing(store.open_db(root)) as db,
        closing(store.open_db(root)) as holder,
        email_watch.DropDirWatcher(drop) as w,
    ):
        db.execute("PRAGMA busy_timeout=0")
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            w.poll_once(db, NOW)
        assert old.read_bytes() == b"Interrupted mail."
        assert db.execute("SELECT 1 FROM email_ingest_audit").fetchall() == []
        holder.rollback()
        assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True, recovered=1)
        assert w.poll_once(db, NOW) == email_watch.WatcherOutcome(True)
        assert not old.exists()
        audits = db.execute("SELECT source_id, reason_code FROM email_ingest_audit")
        assert [tuple(row) for row in audits] == [(None, "RECOVERED_INTERRUPTED_CLAIM")]
        assert db.execute("SELECT 1 FROM stories").fetchall() == []


@pytest.mark.parametrize("failure", ["read", "refusal", "unmoved", "pre-move"])
def test_win32_retry_disposition_keeps_the_original_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    mod, st = _load_win32_watch(monkeypatch)
    (incoming := tmp_path / "incoming").mkdir()
    (claiming := tmp_path / ".claiming").mkdir()
    original = incoming / ("sym.msg" if failure == "unmoved" else "mail.MSG")
    original.write_bytes(b"{}")
    st["fail_read"] = failure == "read"
    st["rename_errors"][str(original)] = 183
    read_claim = mod._read_claim
    received = []

    def read_with_failure(*args: Any) -> bytes:
        if failure == "pre-move":
            raise PermissionError(errno.EACCES, "unable to move")
        value = read_claim(*args)
        if failure == "refusal":
            raise mod.sanitize.QuarantineError("REJECT_OVERSIZE_ENVELOPE")
        return value

    def retry(value: Any) -> Any:
        received.append(value.reason_code)
        return mod._ClaimResult(False, False)

    monkeypatch.setattr(mod, "_read_claim", read_with_failure)
    if failure == "pre-move":
        with pytest.raises(PermissionError, match="unable to move"):
            mod._claim_read(incoming, claiming, original.name, process=retry)
    else:
        assert mod._claim_read(incoming, claiming, original.name, process=retry) == (False, False)
    assert len(st["closed"]) == 1 and st["disp"] == []
    if failure in {"unmoved", "pre-move"}:
        assert st["rename_attempts"] == []
        assert received == (["REJECT_SYMLINK"] if failure == "unmoved" else [])
    else:
        claim, occupied, alternate = st["rename_attempts"]
        (handle,) = st["closed"]
        assert claim[0] == occupied[0] == alternate[0] == handle
        assert Path(claim[2]).parent == claiming and Path(claim[2]).suffix == ".claim"
        assert occupied[1:] == (0, str(original)) and alternate[1] == 0
        fresh = Path(alternate[2])
        assert fresh.parent == incoming and fresh != original
        assert fresh.suffix.casefold() == ".msg" and not fresh.name.startswith(".")
        assert received == (["REJECT_OVERSIZE_ENVELOPE"] if failure == "refusal" else [])
