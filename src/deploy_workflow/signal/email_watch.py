"""Drop-directory watcher (POSIX + 64-bit Win32) with exclusive locking and crash recovery."""

from __future__ import annotations

import ctypes
import errno
import logging
import os
import shutil
import sqlite3
import stat
import struct
import sys
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Self
from uuid import uuid4

from deploy_workflow import platform_io
from deploy_workflow.intel import sanitize
from deploy_workflow.signal import store
from deploy_workflow.signal.email_ingest import (
    EMAIL_MAX_BYTES,
    EmailPayload,
    SourceNotApproved,
    audit_fail,
    import_email_bytes,
)
from deploy_workflow.signal.store import VENDOR_EMAIL, Missing, StoreError

log = logging.getLogger(__name__)


class WatcherOutcome(NamedTuple):
    """Result of one exclusive drop-directory poll pass."""

    locked: bool
    recovered: int = 0
    imported: int = 0
    rejected: int = 0


class _ClaimResult(NamedTuple):
    imported: bool
    durable: bool


_ClaimInput = bytes | sanitize.QuarantineError | None
_ClaimProcessor = Callable[[_ClaimInput], _ClaimResult]
_RESTORE_ATTEMPTS = 4


def _restore_target(fn: str, attempt: int) -> str:
    # Keep the extension, including the .msg refusal semantics.
    return fn if attempt == 0 else f"retry-{uuid4().hex}{os.path.splitext(fn)[1]}"


def _read_retry(err: OSError) -> _ClaimResult:
    log.warning("drop_dir claim read retry (%s, errno %s)", type(err).__name__, err.errno)
    return _ClaimResult(False, False)


if sys.platform != "win32":
    import fcntl

    _Ctx = int

    def _dir_open(path: str | Path, parent: int | None = None) -> int:
        flags = platform_io.flags("O_RDONLY", "O_DIRECTORY", "O_NOFOLLOW", "O_CLOEXEC")
        try:
            fd = os.open(path, flags, dir_fd=parent)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise PermissionError(f"symlinked drop directory refused: {path}") from exc
            if exc.errno == errno.ENOTDIR:
                try:
                    st = os.lstat(path, dir_fd=parent)
                except OSError:
                    st = None
                if st is not None:
                    if stat.S_ISLNK(st.st_mode):
                        raise PermissionError(f"symlinked drop directory refused: {path}") from exc
                    raise StoreError(f"drop path is not a directory: {path}") from exc
            raise
        try:
            st = os.fstat(fd)
            if not stat.S_ISDIR(st.st_mode):
                raise StoreError(f"drop path is not a directory: {path}")
            if st.st_uid != os.geteuid() or (st.st_mode & 0o077):
                raise PermissionError(f"unsafe drop directory permissions or owner: {path}")
        except BaseException:
            os.close(fd)
            raise
        return fd

    def _lock_open(drop_dir: Path) -> tuple[int, int, int] | None:
        drop_fd, keep = _dir_open(drop_dir), False
        lock_fd: int | None = None
        try:
            lf = platform_io.flags("O_CREAT", "O_RDWR", "O_NOFOLLOW", "O_CLOEXEC")
            lock_fd = os.open(".watcher.lock", lf, 0o600, dir_fd=drop_fd)
            st = os.fstat(lock_fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid():
                raise PermissionError("unsafe .watcher.lock file")
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if isinstance(exc, BlockingIOError) or exc.errno in (
                    errno.EAGAIN,
                    errno.EWOULDBLOCK,
                ):
                    return None
                raise
            with suppress(FileExistsError):
                os.mkdir(".claiming", 0o700, dir_fd=drop_fd)
            res = (drop_fd, lock_fd, _dir_open(".claiming", drop_fd))
            keep = True
            return res
        finally:
            if not keep:
                if lock_fd is not None:
                    with suppress(OSError):
                        os.close(lock_fd)
                with suppress(OSError):
                    os.close(drop_fd)

    def _dir_list(ctx: int) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for n in sorted(os.listdir(ctx)):
            m = os.lstat(n, dir_fd=ctx).st_mode
            k = "lnk" if stat.S_ISLNK(m) else "dir" if stat.S_ISDIR(m) else "reg"
            out.append((n, k if k != "reg" or stat.S_ISREG(m) else "other"))
        return out

    def _cleanup_claim(claim_fd: int, fn: str) -> None:
        try:
            os.unlink(fn, dir_fd=claim_fd)
        except FileNotFoundError:
            return
        except OSError as exc:
            if exc.errno not in (errno.EISDIR, errno.EPERM):
                raise
            with suppress(FileNotFoundError):
                shutil.rmtree(fn, dir_fd=claim_fd)

    def _read_claim(claim_fd: int, cname: str) -> bytes:
        fl = platform_io.flags("O_RDONLY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK", "O_BINARY")
        try:
            h_fd = os.open(cname, fl, dir_fd=claim_fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise sanitize.QuarantineError("REJECT_SYMLINK") from exc
            if exc.errno == errno.EISDIR:
                raise sanitize.QuarantineError("REJECT_MALFORMED_ENVELOPE") from exc
            raise
        try:
            st = os.fstat(h_fd)
            if not stat.S_ISREG(st.st_mode):
                raise sanitize.QuarantineError("REJECT_MALFORMED_ENVELOPE")
            if st.st_size > EMAIL_MAX_BYTES:
                raise sanitize.QuarantineError("REJECT_OVERSIZE_ENVELOPE")
        except BaseException:
            os.close(h_fd)
            raise
        with os.fdopen(h_fd, "rb") as handle:
            return handle.read(EMAIL_MAX_BYTES + 1)

    _DIR_COLLISION_ERRNOS = (errno.EEXIST, errno.ENOTEMPTY, errno.ENOTDIR)

    def _restore_dir_claim(src_fd: int, claim_fd: int, cname: str, fn: str) -> None:
        # stdlib lacks RENAME_NOREPLACE; stat + retry on collision avoids clobbering a concurrent
        # target, and a dot-prefixed .retry-* name prevents poll_once treating it as unknown domain.
        for attempt in range(_RESTORE_ATTEMPTS):
            target = fn if attempt == 0 else f".retry-{uuid4().hex}"
            try:
                os.stat(target, dir_fd=src_fd, follow_symlinks=False)
            except FileNotFoundError:
                try:
                    os.rename(cname, target, src_dir_fd=claim_fd, dst_dir_fd=src_fd)
                except OSError as err:
                    if err.errno in _DIR_COLLISION_ERRNOS:
                        continue
                    log.warning("drop_dir dir restore %s failed (%s)", cname, err)
                    return
                if attempt > 0:
                    log.warning("drop_dir restored directory %s as %s", fn, target)
                return
            except OSError as err:
                log.warning("drop_dir dir stat %s failed (%s)", target, err)
                return
        log.warning("drop_dir left directory claim %s in .claiming after collisions", cname)

    def _restore_claim(src_fd: int, claim_fd: int, cname: str, fn: str) -> None:
        try:
            is_dir = stat.S_ISDIR(os.lstat(cname, dir_fd=claim_fd).st_mode)
        except FileNotFoundError:
            return
        if is_dir:
            _restore_dir_claim(src_fd, claim_fd, cname, fn)
            return
        for attempt in range(_RESTORE_ATTEMPTS):
            target = _restore_target(fn, attempt)
            try:
                os.link(
                    cname, target, src_dir_fd=claim_fd, dst_dir_fd=src_fd, follow_symlinks=False
                )
            except FileExistsError:
                if attempt == _RESTORE_ATTEMPTS - 1:
                    raise
            else:
                os.unlink(cname, dir_fd=claim_fd)
                return

    def _reject_symlink_staged(
        db: sqlite3.Connection,
        fds: tuple[int, int],
        sid: int | None,
        name: str,
        now: datetime,
    ) -> bool:
        """Stage a symlink in ``.claiming`` before auditing; restore swapped non-symlinks."""
        src_fd, claim_fd = fds
        if not _check_symlink(src_fd, name):
            return False
        cname = f"{uuid4().hex}.claim"
        try:
            os.rename(name, cname, src_dir_fd=src_fd, dst_dir_fd=claim_fd)
        except FileNotFoundError:
            return False
        if (is_link := _check_symlink(claim_fd, cname)) is None:
            return False
        if not is_link:
            _restore_claim(src_fd, claim_fd, cname, name)
            return False
        rejected = not audit_fail(db, sid, "REJECT_SYMLINK", now)
        try:
            _cleanup_claim(claim_fd, cname)
        except OSError as err:
            log.warning(
                "drop_dir could not remove a rejected symlink (%s, errno %s)",
                type(err).__name__,
                err.errno,
            )
        return rejected

    def _claim_read(
        src_fd: int,
        claim_fd: int,
        fn: str,
        *,
        delete_only: bool = False,
        process: _ClaimProcessor | None = None,
    ) -> bytes | _ClaimResult:
        if delete_only:
            if process is None:
                _cleanup_claim(claim_fd, fn)
                return b""
            delete_result = process(None)
            if delete_result.durable:
                _cleanup_claim(claim_fd, fn)
            return delete_result
        cname = f"{uuid4().hex}.claim"
        os.rename(fn, cname, src_dir_fd=src_fd, dst_dir_fd=claim_fd)
        if process is None:
            try:
                return _read_claim(claim_fd, cname)
            finally:
                _cleanup_claim(claim_fd, cname)
        try:
            raw = _read_claim(claim_fd, cname)
        except sanitize.QuarantineError as err:
            result = process(err)
        except OSError as err:
            result = _read_retry(err)
        else:
            result = process(raw)
        if result.durable:
            _cleanup_claim(claim_fd, cname)
        else:
            _restore_claim(src_fd, claim_fd, cname, fn)
        return result

else:
    from ctypes import wintypes

    _Ctx = Path
    _K32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ADVAPI = ctypes.WinDLL("advapi32", use_last_error=True)
    _H, _DW, _P = wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p
    _K32.CreateFileW.argtypes = [wintypes.LPCWSTR, _DW, _DW, _P, _DW, _DW, _H]
    _K32.CreateFileW.restype = wintypes.HANDLE
    _K32.GetFileInformationByHandleEx.argtypes = [_H, ctypes.c_int, _P, _DW]
    _K32.GetFileInformationByHandleEx.restype = wintypes.BOOL
    _K32.SetFileInformationByHandle.argtypes = [_H, ctypes.c_int, _P, _DW]
    _K32.SetFileInformationByHandle.restype = wintypes.BOOL
    _K32.ReadFile.argtypes = [_H, _P, _DW, ctypes.POINTER(_DW), _P]
    _K32.ReadFile.restype = wintypes.BOOL
    _K32.CloseHandle.argtypes = [_H]
    _K32.CloseHandle.restype = wintypes.BOOL

    _K32.LocalFree.argtypes = [_H]
    _K32.LocalFree.restype = _H
    _ADVAPI.GetTokenInformation.argtypes = [_H, ctypes.c_int, _P, _DW, ctypes.POINTER(_DW)]
    _ADVAPI.GetTokenInformation.restype = wintypes.BOOL
    _ADVAPI.GetSecurityInfo.argtypes = [_H, ctypes.c_int, _DW, _P, _P, _P, _P, _P]
    _ADVAPI.GetSecurityInfo.restype = _DW
    _ADVAPI.IsValidAcl.argtypes = [_P]
    _ADVAPI.IsValidAcl.restype = wintypes.BOOL
    _ADVAPI.GetAce.argtypes = [_P, _DW, ctypes.POINTER(_P)]
    _ADVAPI.GetAce.restype = wintypes.BOOL
    _ADVAPI.EqualSid.argtypes = [_P, _P]
    _ADVAPI.EqualSid.restype = wintypes.BOOL

    def _wchk(ok: int | bool) -> None:
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def _win_open(path: Path, acc: int, shr: int, disp: int, fl: int) -> int:
        h = _K32.CreateFileW(str(path), acc, shr, None, disp, fl, None)
        inv = ctypes.c_void_p(-1).value
        if h is None or (inv is not None and int(h) == inv):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(h)

    def _win_attrs(h: int) -> int:
        buf = ctypes.create_string_buffer(40)  # FILE_BASIC_INFO: FileAttributes at offset 32
        _wchk(_K32.GetFileInformationByHandleEx(wintypes.HANDLE(h), 0, buf, 40))
        return int(struct.unpack_from("<I", buf.raw, 32)[0])

    def _win_dispose(h: int) -> None:
        disp = ctypes.create_string_buffer(b"\x01")  # FILE_DISPOSITION_INFO: DeleteFile=1
        _wchk(_K32.SetFileInformationByHandle(wintypes.HANDLE(h), 4, disp, 1))

    def _win_rename(h: int, target: Path, *, replace: bool = True) -> None:
        dst = os.path.abspath(target)
        enc = dst.encode("utf-16-le")
        wlen = len(enc) // 2

        class _Ren(ctypes.Structure):
            _fields_ = [
                ("R", wintypes.BOOLEAN),
                ("H", _H),
                ("L", ctypes.c_uint32),
                ("N", ctypes.c_wchar * wlen),
            ]

        ren = _Ren(replace, None, len(enc), dst)
        _wchk(_K32.SetFileInformationByHandle(_H(h), 3, ctypes.byref(ren), ctypes.sizeof(ren)))

    def _restore_claim(h: int, src_ctx: Path, fn: str) -> None:
        for attempt in range(_RESTORE_ATTEMPTS):
            try:
                _win_rename(h, src_ctx / _restore_target(fn, attempt), replace=False)
            except OSError as err:
                # ERROR_FILE_EXISTS and ERROR_ALREADY_EXISTS
                if getattr(err, "winerror", None) not in (80, 183):
                    raise
                if attempt == _RESTORE_ATTEMPTS - 1:
                    raise
            else:
                return

    def _read_claim(h: int, claim_ctx: Path, on_rename: Callable[[], None]) -> bytes:
        attrs = _win_attrs(h)
        if attrs & 0x400:
            raise sanitize.QuarantineError("REJECT_SYMLINK")
        if attrs & 0x10:
            raise sanitize.QuarantineError("REJECT_MALFORMED_ENVELOPE")
        _win_rename(h, claim_ctx / f"{uuid4().hex}.claim")
        on_rename()
        buf, got, out = ctypes.create_string_buffer(65536), wintypes.DWORD(), bytearray()
        while len(out) <= EMAIL_MAX_BYTES:
            _wchk(_K32.ReadFile(wintypes.HANDLE(h), buf, 65536, ctypes.byref(got), None))
            if got.value == 0:
                break
            out.extend(buf.raw[: got.value])
            if len(out) > EMAIL_MAX_BYTES:
                raise sanitize.QuarantineError("REJECT_OVERSIZE_ENVELOPE")
        return bytes(out)

    def _win_token_user() -> ctypes.Array[ctypes.c_char]:
        # GetCurrentProcessToken's query-only pseudo-handle and the TokenUser class.
        token, needed = _H(-4), _DW()
        _ADVAPI.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))
        if needed.value == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        info = ctypes.create_string_buffer(needed.value)
        _wchk(_ADVAPI.GetTokenInformation(token, 1, info, needed.value, ctypes.byref(needed)))
        return info

    def _win_acl_user_only(acl: ctypes.c_void_p, user: int) -> bool:
        if not acl.value or not _ADVAPI.IsValidAcl(acl):
            return False  # A null DACL grants everyone access.
        count = struct.unpack_from("<H", ctypes.string_at(acl, 8), 4)[0]
        if count > 1000:
            return False
        for index in range(count):
            ace = _P()
            _wchk(_ADVAPI.GetAce(acl, index, ctypes.byref(ace)))
            if ace.value is None:
                return False
            kind, _, size = struct.unpack("<BBH", ctypes.string_at(ace, 4))
            if kind == 1:  # ACCESS_DENIED_ACE
                continue
            if kind != 0 or size < 16 or not _ADVAPI.EqualSid(ace.value + 8, user):
                return False
        return True

    def _win_require_private(handle: int, path: Path) -> None:
        info = _win_token_user()  # Keep the TOKEN_USER and its SID alive through comparison.
        user = ctypes.cast(info, ctypes.POINTER(_P))[0]
        owner, acl, descriptor = _P(), _P(), _P()
        result = _ADVAPI.GetSecurityInfo(
            _H(handle),
            1,
            5,
            ctypes.byref(owner),
            None,
            ctypes.byref(acl),
            None,
            ctypes.byref(descriptor),
        )
        if result:
            raise ctypes.WinError(result)
        try:
            if (
                user is None
                or not owner.value
                or not _ADVAPI.EqualSid(owner, user)
                or not _win_acl_user_only(acl, user)
            ):
                raise PermissionError(f"drop directory must be private to the current user: {path}")
        finally:
            _K32.LocalFree(descriptor)

    def _dir_open(path: str | Path, parent: Path | None = None) -> Path:
        target = Path(path) if parent is None else parent / str(path)
        h = _win_open(target, 0x20080, 7, 3, 0x02200000)
        try:
            if (attrs := _win_attrs(h)) & 0x400:
                raise PermissionError(f"reparse point directory refused: {target}")
            if not (attrs & 0x10):
                raise StoreError(f"drop path is not a directory: {target}")
            _win_require_private(h, target)
        finally:
            _K32.CloseHandle(wintypes.HANDLE(h))
        return target

    def _lock_open(drop_dir: Path) -> tuple[Path, int, Path] | None:
        root = _dir_open(drop_dir)
        try:
            lh = _win_open(root / ".watcher.lock", 0xC0000000, 0, 4, 0x04200000)
        except OSError as exc:
            if getattr(exc, "winerror", None) in (32, 33):
                return None
            raise
        try:
            if _win_attrs(lh) & 0x410:
                raise PermissionError("unsafe .watcher.lock")
            claim_dir = root / ".claiming"
            claim_dir.mkdir(exist_ok=True)
            return root, lh, _dir_open(claim_dir)
        except BaseException:
            _K32.CloseHandle(wintypes.HANDLE(lh))
            raise

    def _dir_list(ctx: Path) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for n in sorted(os.listdir(ctx)):
            st = (ctx / n).lstat()
            m, attrs = st.st_mode, getattr(st, "st_file_attributes", 0)
            k = "lnk" if (attrs & 0x400) or stat.S_ISLNK(m) else "dir" if stat.S_ISDIR(m) else "reg"
            out.append((n, k if k != "reg" or stat.S_ISREG(m) else "other"))
        return out

    def _claim_read(
        src_ctx: Path,
        claim_ctx: Path,
        fn: str,
        *,
        delete_only: bool = False,
        process: _ClaimProcessor | None = None,
    ) -> bytes | _ClaimResult:
        src = (claim_ctx if delete_only else src_ctx) / fn
        h = _win_open(src, 0x80110000, 0, 3, 0x02200000)
        dispose = False
        renamed = False

        def mark_renamed() -> None:
            nonlocal renamed
            renamed = True

        try:
            if process is None:
                return b"" if delete_only else _read_claim(h, claim_ctx, mark_renamed)
            if delete_only:
                result = process(None)
            else:
                try:
                    raw = _read_claim(h, claim_ctx, mark_renamed)
                except sanitize.QuarantineError as err:
                    result = process(err)
                except OSError as err:
                    if not renamed:
                        raise
                    result = _read_retry(err)
                else:
                    result = process(raw)
            dispose = result.durable
            if renamed and not dispose:
                _restore_claim(h, src_ctx, fn)
            return result
        finally:
            try:
                if (dispose or process is None) and (delete_only or renamed):
                    _win_dispose(h)
            finally:
                _K32.CloseHandle(wintypes.HANDLE(h))

    def _reject_symlink_staged(
        db: sqlite3.Connection,
        fds: tuple[Path, Path],
        sid: int | None,
        name: str,
        now: datetime,
    ) -> bool:
        src_ctx, claim_ctx = fds
        if not _check_symlink(src_ctx, name):
            return False
        try:
            h = _win_open(src_ctx / name, 0x80110000, 0, 3, 0x02200000)
        except FileNotFoundError:
            return False
        except OSError as err:
            if getattr(err, "winerror", None) in (32, 33):
                return False
            raise
        dispose = False
        try:
            if not (_win_attrs(h) & 0x400):
                return False
            _win_rename(h, claim_ctx / f"{uuid4().hex}.claim")
            rejected = not audit_fail(db, sid, "REJECT_SYMLINK", now)
            dispose = True
            return rejected
        finally:
            try:
                if dispose:
                    _win_dispose(h)
            except OSError as err:
                log.warning(
                    "drop_dir could not remove a rejected symlink (%s, errno %s)",
                    type(err).__name__,
                    err.errno,
                )
            finally:
                _K32.CloseHandle(wintypes.HANDLE(h))


def require_private_directory(path: Path) -> None:
    """Check ownership and privacy before vendor mail can be accepted."""
    directory = _dir_open(path)
    if isinstance(directory, int):
        os.close(directory)


def require_private_mail_root(root: Path) -> None:
    """Require private vendor storage for CLI and HTTP writes."""
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        require_private_directory(root)
    except PermissionError as exc:
        raise StoreError("vendor email requires a private root owned by the service user") from exc

    folder = root / "signal"
    paths = (folder, *(folder / f"signal.db{suffix}" for suffix in ("", "-wal", "-shm")))
    if any(path.is_symlink() or path.is_junction() for path in paths):
        raise StoreError("vendor email storage must stay inside the private root")


def _is_staging_name(name: str) -> bool:
    """Leave exporter working files in place until their final atomic rename."""
    return name.startswith(".") or name.casefold().endswith((".tmp", ".part", ".partial"))


def _bound_vendor_domains(db: sqlite3.Connection) -> dict[str, int]:
    return {
        str(r["url"]).removeprefix("vendor-email://").strip().lower(): int(r["id"])
        for r in store.sources(db)
        if r["kind"] == VENDOR_EMAIL and str(r["url"]).startswith("vendor-email://")
    }


def _is_symlink_entry(ctx: _Ctx, name: str) -> bool:
    st = os.lstat(name, dir_fd=ctx) if isinstance(ctx, int) else (ctx / name).lstat()
    if isinstance(ctx, int):
        return stat.S_ISLNK(st.st_mode)
    return bool(getattr(st, "st_file_attributes", 0) & 0x400) or stat.S_ISLNK(st.st_mode)


def _check_symlink(ctx: _Ctx, name: str) -> bool | None:
    try:
        return _is_symlink_entry(ctx, name)
    except FileNotFoundError:
        return None


def _reject_symlink(
    db: sqlite3.Connection,
    ctx: tuple[_Ctx, _Ctx],
    sid: int | None,
    name: str,
    now: datetime,
) -> bool:
    """Stage, audit, and remove a symlink via ``.claiming`` (restoring swapped non-symlinks)."""
    return _reject_symlink_staged(db, ctx, sid, name, now)


class DropDirWatcher:
    """Exclusive-lock drop-folder watcher recovering interrupted claims before polling."""

    def __init__(self, drop_dir: Path) -> None:
        self.drop_dir = drop_dir
        self._drop: _Ctx | None = None
        self._lock_fd: int | None = None
        self._claim: _Ctx | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Release the watcher lock and any open directory descriptors."""
        if sys.platform == "win32" and self._lock_fd is not None:
            _K32.CloseHandle(wintypes.HANDLE(self._lock_fd))
        elif sys.platform != "win32":
            for fd in (self._claim, self._lock_fd, self._drop):
                if isinstance(fd, int):
                    with suppress(OSError):
                        os.close(fd)
        self._drop, self._lock_fd, self._claim = None, None, None

    def acquire(self, db: sqlite3.Connection, now: datetime) -> int | None:
        """Acquire exclusive `.watcher.lock` and recover orphaned `.claim` files once."""
        if db.in_transaction:
            raise StoreError("drop watcher requires an idle database connection")
        if self._lock_fd is not None:
            return 0
        if (opened := _lock_open(self.drop_dir)) is None:
            return None
        self._drop, self._lock_fd, self._claim = opened
        rec = 0
        try:
            for name, kind in _dir_list(self._claim):
                if name.endswith(".claim") and kind in ("reg", "lnk"):
                    code = "RECOVERED_INTERRUPTED_CLAIM" if kind == "reg" else "REJECT_SYMLINK"

                    def audit_recovery(_value: _ClaimInput, audit_code: str = code) -> _ClaimResult:
                        audit_fail(db, None, audit_code, now)
                        return _ClaimResult(False, True)

                    _claim_read(
                        self._claim,
                        self._claim,
                        name,
                        delete_only=True,
                        process=audit_recovery,
                    )
                    rec += int(kind == "reg")
        except (StoreError, sqlite3.OperationalError):
            self.close()
            raise
        return rec

    def _ingest_entry(
        self, db: sqlite3.Connection, src: _Ctx, sid: int | None, fn: str, now: datetime
    ) -> _ClaimResult:
        if self._claim is None:
            raise RuntimeError("drop watcher claim directory not open")

        def decide(value: _ClaimInput) -> _ClaimResult:
            if isinstance(value, sanitize.QuarantineError):
                audit_fail(db, sid, value.reason_code, now)
                return _ClaimResult(False, True)
            if value is None or sid is None:
                audit_fail(db, None, "REJECT_UNKNOWN_DOMAIN_DIR", now)
                return _ClaimResult(False, True)
            try:
                import_email_bytes(db, sid, EmailPayload(value, fn), now, transport="drop_dir")
            except sanitize.QuarantineError:
                pass  # Ingest already committed the refusal audit.
            except SourceNotApproved:
                audit_fail(db, sid, "REJECT_SOURCE_NOT_APPROVED", now)
            except Missing:
                audit_fail(db, None, "REJECT_UNKNOWN_DOMAIN_DIR", now)
            else:
                return _ClaimResult(True, True)
            return _ClaimResult(False, True)

        def process(value: _ClaimInput) -> _ClaimResult:
            try:
                return decide(value)
            except (StoreError, sqlite3.OperationalError) as err:
                log.warning("drop_dir claim retry for source %s (%s)", sid, type(err).__name__)
                return _ClaimResult(False, False)

        result = _claim_read(src, self._claim, fn, process=process)
        if not isinstance(result, _ClaimResult):
            raise TypeError("claim processor returned an invalid result")
        return result

    def _poll_domain(
        self, db: sqlite3.Connection, inc: _Ctx, name: str, sid: int | None, now: datetime
    ) -> tuple[int, int]:
        if self._claim is None:
            raise RuntimeError("drop watcher claim directory not open")
        dom, imp, rej = _dir_open(name, inc), 0, 0
        try:
            for fn, ek in _dir_list(dom):
                if _is_staging_name(fn):
                    continue
                if ek == "lnk":
                    rej += _reject_symlink(db, (dom, self._claim), sid, fn, now)
                elif ek == "reg":
                    result = self._ingest_entry(db, dom, sid, fn, now)
                    imp += result.imported
                    rej += result.durable and not result.imported
        finally:
            if isinstance(dom, int):
                os.close(dom)
        return imp, rej

    def poll_once(self, db: sqlite3.Connection, now: datetime) -> WatcherOutcome:
        """Run one exclusive drop-dir pass; returns `locked=False` if lock is held."""
        if (recovered := self.acquire(db, now)) is None:
            return WatcherOutcome(locked=False)
        if self._drop is None or self._claim is None:
            raise RuntimeError("drop watcher root directory not open")
        try:
            inc = _dir_open("incoming", self._drop)
        except FileNotFoundError:
            return WatcherOutcome(True, recovered, 0, 0)
        imp, rej = 0, 0
        try:
            bindings = _bound_vendor_domains(db)
            for name, kind in _dir_list(inc):
                if _is_staging_name(name):
                    continue
                if kind == "reg":
                    rej += self._ingest_entry(db, inc, None, name, now).durable
                elif kind == "lnk":
                    rej += _reject_symlink(db, (inc, self._claim), None, name, now)
                elif kind == "dir":
                    di, dr = self._poll_domain(
                        db, inc, name, bindings.get(name.strip().lower()), now
                    )
                    imp, rej = imp + di, rej + dr
        finally:
            if isinstance(inc, int):
                os.close(inc)
        return WatcherOutcome(True, recovered, imp, rej)


def watch_drop_dir_once(db: sqlite3.Connection, drop_dir: Path, now: datetime) -> WatcherOutcome:
    """Acquire exclusive watcher lock, recover interrupted claims, and ingest `incoming/`."""
    with DropDirWatcher(drop_dir) as watcher:
        return watcher.poll_once(db, now)
