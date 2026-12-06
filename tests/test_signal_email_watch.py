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

        (ea_drop := tmp_path / "ea_drop").mkdir(mode=0o700)
        (ea_cl := ea_drop / ".claiming").mkdir(mode=0o000)
        try:
            with pytest.raises(PermissionError):
                watch(db, ea_drop, NOW)
        finally:
            ea_cl.chmod(0o700)

        with mock.patch.object(store, "sources", side_effect=sqlite3.OperationalError("boom")):
            b_fd2 = _fd_count()
            with pytest.raises(sqlite3.OperationalError, match="boom"):
                watch(db, drop, NOW)
            assert _fd_count() == b_fd2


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


def _load_win32_watch(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, dict[str, Any]]:
    st: dict[str, Any] = {
        "h": 0x1_0000_0000,
        "err": 0,
        "files": {},
        "closed": [],
        "disp": [],
        "renames": [],
        "fail_read": False,
        "contend": False,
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
            st["renames"].append(
                (int.from_bytes(raw[16:20], "little"), raw[20:].decode(cdc).rstrip("\x00"))
            )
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
