"""Sweep backend lows: library index path refusal."""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import re
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy_workflow import (
    credit_os_catalogue,
    credit_snapshot,
    credit_snapshot_html,
    http_base,
    library_index,
    recommendation_review,
    update_library,
)
from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.library_index import Refused, read_inside
from deploy_workflow.owners import cpos, cpos_history
from react_frontend import deliverables


def test_read_inside_refuses_nul_in_path(tmp_path: Path) -> None:
    with pytest.raises(Refused):
        read_inside(tmp_path, "a\x00b")


@pytest.mark.parametrize(
    "relative", [chr(0xD800), "x/" + chr(0xDBFF) + ".md", chr(0xDCFF), "a\x00b"]
)
def test_read_inside_refuses_lone_surrogates_and_nul(tmp_path: Path, relative: str) -> None:
    (tmp_path / "x").mkdir()
    with pytest.raises(Refused):
        read_inside(tmp_path, relative)


def test_read_inside_uses_o_nofollow_and_fstat_against_symlink_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("platform lacks O_NOFOLLOW")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    target = tmp_path / "note.txt"
    target.write_text("ok", encoding="utf-8")
    real_lstat = os.lstat
    swapped = False

    def swap_after_lstat(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == target and not swapped:
            swapped = True
            target.unlink()
            target.symlink_to(outside)
        return st

    monkeypatch.setattr(os, "lstat", swap_after_lstat)
    with pytest.raises(Refused, match="is a link"):
        read_inside(tmp_path, "note.txt")
    assert swapped


def test_read_inside_checks_fstat_size_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "big.txt"
    target.write_text("x", encoding="utf-8")
    monkeypatch.setattr(
        os,
        "fstat",
        lambda _fd: SimpleNamespace(
            st_mode=stat.S_IFREG | 0o644,
            st_size=library_index.MAX_FILE_BYTES + 1,
        ),
    )
    with pytest.raises(Refused, match="larger than 64 MiB"):
        read_inside(tmp_path, "big.txt")


def test_read_inside_refuses_intermediate_directory_swapped_to_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks O_NOFOLLOW or dir_fd open")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "view.json").write_text("secret", encoding="utf-8")
    folder = tmp_path / "run"
    mid = folder / "deliveries" / "d1"
    mid.mkdir(parents=True)
    (mid / "view.json").write_text("ok", encoding="utf-8")
    real_lstat = os.lstat
    swapped = False

    def swap_mid_after_lstat(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == mid and not swapped:
            swapped = True
            (mid / "view.json").unlink()
            mid.rmdir()
            mid.symlink_to(outside)
        return st

    monkeypatch.setattr(os, "lstat", swap_mid_after_lstat)
    with pytest.raises(Refused, match="is a link"):
        read_inside(folder, "deliveries/d1/view.json")
    assert swapped


def test_read_inside_refuses_run_folder_swapped_to_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks O_NOFOLLOW or dir_fd open")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "workflow.json").write_text("{}", encoding="utf-8")
    folder = tmp_path / "run"
    folder.mkdir()
    target = folder / "workflow.json"
    target.write_text('{"ok": true}', encoding="utf-8")
    real_lstat = os.lstat
    swapped = False

    def swap_folder_after_lstat(
        path: Path | str, *args: object, **kwargs: object
    ) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == target and not swapped:
            swapped = True
            target.unlink()
            folder.rmdir()
            folder.symlink_to(outside)
        return st

    monkeypatch.setattr(os, "lstat", swap_folder_after_lstat)
    with pytest.raises(Refused, match="is a link"):
        read_inside(folder, "workflow.json")
    assert swapped


def _register_open_spy(monkeypatch: pytest.MonkeyPatch, open_spy: object) -> None:
    real_open = os.open
    monkeypatch.setattr(os, "open", open_spy)
    monkeypatch.setattr(os, "supports_dir_fd", os.supports_dir_fd | {open_spy})
    assert real_open in os.supports_dir_fd


def _deny(secret: Path) -> object:
    def fail(*_args: object) -> object:
        raise PermissionError(errno.EACCES, "Permission denied", str(secret))

    return fail


def _snapshot_request(tmp_path: Path) -> tuple[Layout, re.Match[str], dict[str, object]]:
    layout = Layout(tmp_path)
    (layout.runs / "run-1").mkdir(parents=True)
    match = deliverables.SNAPSHOT.fullmatch("/connected/deliverables/run-1/credit-snapshot.html")
    assert match is not None
    return layout, match, {"workspace": {"runs": {"r1": {"folder": "run-1"}}}}


def test_read_inside_refuses_enotdir_on_root_folder_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks O_NOFOLLOW or dir_fd open")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "workflow.json").write_text("{}", encoding="utf-8")
    folder = tmp_path / "run"
    folder.mkdir()
    target = folder / "workflow.json"
    target.write_text('{"ok": true}', encoding="utf-8")
    real_lstat, real_open, swapped, enotdir_raised = os.lstat, os.open, False, False

    def swap_folder_after_lstat(
        path: Path | str, *args: object, **kwargs: object
    ) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == target and not swapped:
            swapped = True
            target.unlink()
            folder.rmdir()
            folder.symlink_to(outside)
        return st

    def open_spy(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        nonlocal enotdir_raised
        if (
            dir_fd is None
            and Path(os.fsdecode(path)) == folder
            and flags & getattr(os, "O_DIRECTORY", 0)
        ):
            enotdir_raised = True
            raise OSError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), str(folder))
        if dir_fd is None:
            return real_open(path, flags, mode)
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "lstat", swap_folder_after_lstat)
    _register_open_spy(monkeypatch, open_spy)
    with pytest.raises(Refused, match="is a link"):
        read_inside(folder, "workflow.json")
    assert swapped and enotdir_raised


def test_read_inside_refuses_enotdir_on_intermediate_symlink_before_closing_dir_fd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if (
        not hasattr(os, "O_NOFOLLOW")
        or os.open not in os.supports_dir_fd
        or os.stat not in os.supports_dir_fd
    ):
        pytest.skip("platform lacks O_NOFOLLOW or dir_fd open/stat")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "view.json").write_text("secret", encoding="utf-8")
    folder = tmp_path / "run"
    mid = folder / "deliveries" / "d1"
    mid.mkdir(parents=True)
    (mid / "view.json").write_text("ok", encoding="utf-8")
    real_lstat, real_open, real_stat = os.lstat, os.open, os.stat
    swapped = enotdir_raised = probed_open_dir_fd = False

    def swap_mid_after_lstat(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == mid and not swapped:
            swapped = True
            (mid / "view.json").unlink()
            mid.rmdir()
            mid.symlink_to(outside)
        return st

    def open_spy(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        nonlocal enotdir_raised
        if (
            dir_fd is not None
            and os.fsdecode(path) == "d1"
            and flags & getattr(os, "O_DIRECTORY", 0)
        ):
            enotdir_raised = True
            raise OSError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), "d1")
        if dir_fd is None:
            return real_open(path, flags, mode)
        return real_open(path, flags, mode, dir_fd=dir_fd)

    def stat_spy(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        *,
        dir_fd: int | None = None,
        follow_symlinks: bool = True,
    ) -> os.stat_result:
        nonlocal probed_open_dir_fd
        if dir_fd is not None and os.fsdecode(path) == "d1" and not follow_symlinks:
            assert stat.S_ISDIR(os.fstat(dir_fd).st_mode)
            probed_open_dir_fd = True
        if dir_fd is None:
            return real_stat(path, follow_symlinks=follow_symlinks)
        return real_stat(path, dir_fd=dir_fd, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(os, "lstat", swap_mid_after_lstat)
    monkeypatch.setattr(os, "open", open_spy)
    monkeypatch.setattr(os, "stat", stat_spy)
    monkeypatch.setattr(os, "supports_dir_fd", os.supports_dir_fd | {open_spy, stat_spy})
    with pytest.raises(Refused, match="is a link"):
        read_inside(folder, "deliveries/d1/view.json")
    assert swapped and enotdir_raised and probed_open_dir_fd


def test_read_inside_maps_non_symlink_enotdir_to_not_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks dir_fd open")
    (tmp_path / "note.txt").write_text("ok", encoding="utf-8")

    def open_spy(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        raise OSError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), str(path))

    _register_open_spy(monkeypatch, open_spy)
    with pytest.raises(Refused, match="is not a file"):
        read_inside(tmp_path, "note.txt")


@pytest.mark.parametrize(
    ("code", "exc_type"), [(errno.EACCES, PermissionError), (errno.EIO, OSError)]
)
def test_read_inside_propagates_open_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, exc_type: type[OSError]
) -> None:
    if os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks dir_fd open")
    target = tmp_path / "note.txt"
    target.write_text("ok", encoding="utf-8")
    real_open = os.open

    def open_spy(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        if Path(os.fsdecode(path)).name == target.name:
            raise OSError(code, os.strerror(code), str(target))
        if dir_fd is None:
            return real_open(path, flags, mode)
        return real_open(path, flags, mode, dir_fd=dir_fd)

    _register_open_spy(monkeypatch, open_spy)
    with pytest.raises(exc_type) as info:
        read_inside(tmp_path, "note.txt")
    assert not isinstance(info.value, Refused)
    assert info.value.errno == code


@pytest.mark.parametrize(
    ("code", "exc_type"), [(errno.EACCES, PermissionError), (errno.EIO, OSError)]
)
def test_read_inside_propagates_lstat_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, exc_type: type[OSError]
) -> None:
    target = tmp_path / "note.txt"
    target.write_text("ok", encoding="utf-8")

    def lstat_spy(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        raise OSError(code, os.strerror(code), str(path))

    monkeypatch.setattr(os, "lstat", lstat_spy)
    with pytest.raises(exc_type) as info:
        read_inside(tmp_path, "note.txt")
    assert not isinstance(info.value, Refused)
    assert info.value.errno == code


@pytest.mark.parametrize(
    ("code", "message"),
    [
        (errno.ENOENT, "is missing"),
        (errno.ENOTDIR, "is missing"),
        (errno.EILSEQ, "is missing"),
        (errno.EINVAL, "is missing"),
        (errno.ENAMETOOLONG, "is missing"),
        (errno.ELOOP, "is a link"),
    ],
)
def test_read_inside_maps_lstat_refusal_errnos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, message: str
) -> None:
    def lstat_spy(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        raise OSError(code, os.strerror(code), str(path))

    monkeypatch.setattr(os, "lstat", lstat_spy)
    with pytest.raises(Refused, match=message):
        read_inside(tmp_path, "note.txt")


def test_read_inside_refuses_dcff_as_missing(tmp_path: Path) -> None:
    with pytest.raises(Refused, match="is missing"):
        read_inside(tmp_path, chr(0xDCFF))


def test_call_records_and_execution_record_handle_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "live" / "calls.jsonl"
    monkeypatch.setattr(library_index, "read_inside", _deny(secret))
    assert library_index.call_records(tmp_path) == []
    record = library_index.execution_record(tmp_path)
    assert record["config"] is None and record["calls"] == 0


def test_recommendation_review_redacts_oserror_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_folder = tmp_path / "run"
    run_folder.mkdir()
    run_meta = {"run_id": "run-1", "issuer_id": "issuer-1", "issuer_name": "Acme Corp"}
    run_meta |= {"as_of": "2026-01-01", "pathway": "full"}
    manifest_bytes = json.dumps(
        {
            "run": run_meta,
            "handoffs": {
                module: {"path": f"{module}.md", "sha256": "0" * 64}
                for module in recommendation_review.MODULES
            },
        }
    ).encode("utf-8")
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    (run_folder / f"delivery-{manifest_sha}.json").write_bytes(manifest_bytes)
    completion_bytes = json.dumps(
        {"kind": library_index.REPORT_KIND, "delivery_manifest_sha256": manifest_sha}
    ).encode("utf-8")
    completion_sha = hashlib.sha256(completion_bytes).hexdigest()
    (run_folder / f"completed-{completion_sha}.json").write_bytes(completion_bytes)
    secret = tmp_path / "secret-dir" / "CP-2.md"
    real_read_inside = library_index.read_inside

    def fail_handoff(folder: Path, relative: str) -> bytes:
        if relative == "CP-2.md":
            raise PermissionError(errno.EACCES, "Permission denied", str(secret))
        return real_read_inside(folder, relative)

    monkeypatch.setattr(library_index, "read_inside", fail_handoff)
    result = recommendation_review.review_run(run_folder)
    assert not result.ran
    assert result.not_run == recommendation_review.FACTORS
    assert "PermissionError" in result.reason
    assert str(tmp_path) not in result.reason
    assert "secret-dir" not in result.reason


def test_catalogue_pinned_context_redacts_oserror_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "secret-dir" / "workflow.json"
    issues: list[str] = []
    monkeypatch.setattr(credit_os_catalogue, "read_inside", _deny(secret))
    assert credit_os_catalogue.pinned_context(tmp_path / "run-1", issues) is None
    assert len(issues) == 1
    assert "PermissionError" in issues[0]
    assert str(tmp_path) not in issues[0]


def test_update_library_pack_of_redacts_oserror_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "secret-dir" / "changes.json"
    monkeypatch.setattr(update_library, "read_pinned", _deny(secret))
    run = {"id": "run-1", "changes": {"pack": {"path": "changes.json", "sha256": "0" * 64}}}
    pack, problem = update_library.pack_of(tmp_path, run, {})
    assert pack is None
    assert problem == "changes.json could not be read (PermissionError)"
    assert str(tmp_path) not in problem


def test_credit_snapshot_pinned_context_redacts_oserror_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "secret-dir" / "context.json"
    monkeypatch.setattr(library_index, "read_pinned", _deny(secret))
    result = credit_snapshot._pinned_context(
        tmp_path,
        {"sha256": "0" * 64},
        {"issuer_name": "Acme", "as_of": "2026-01-01", "pathway": "full"},
    )
    assert isinstance(result, credit_snapshot.ContextGap)
    assert "PermissionError" in result.reason
    assert str(tmp_path) not in result.reason


def test_deliverables_reply_redacts_oserror_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    layout, match, snapshot = _snapshot_request(tmp_path)
    secret = tmp_path / "secret-dir" / "report.json"
    monkeypatch.setattr(credit_snapshot, "load_run", _deny(secret))
    with (
        caplog.at_level(logging.WARNING, logger=deliverables.__name__),
        pytest.raises(http_base.Reply) as info,
    ):
        deliverables.reply(match, layout, re.compile(r"[a-z0-9-]+"), snapshot)
    assert info.value.status == 404
    assert info.value.body == {"error": "credit snapshot unavailable"}
    assert "PermissionError" in caplog.text
    assert str(tmp_path) not in caplog.text
    assert "secret-dir" not in caplog.text
    assert str(tmp_path) not in str(info.value.body)


def test_deliverables_reply_propagates_asset_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, match, snapshot = _snapshot_request(tmp_path)
    folder_pattern = re.compile(r"[a-z0-9-]+")

    def fake_load(folder: Path, stores: object) -> object:
        return object()

    def fail_render(run: object, *, assets_dir: Path | None = None) -> bytes:
        raise FileNotFoundError("missing snapshot.js")

    monkeypatch.setattr(credit_snapshot, "load_run", fake_load)
    monkeypatch.setattr(deliverables, "_cached_report", fail_render)
    with pytest.raises(FileNotFoundError, match="missing snapshot.js"):
        deliverables.reply(
            match, layout, folder_pattern, snapshot, deliverables.Serving(query="download=1")
        )

    def fail_inline(payload: object, **options: object) -> str:
        raise FileNotFoundError("missing inline snapshot.js")

    monkeypatch.setattr(deliverables, "_run_payload", lambda _run: {})
    monkeypatch.setattr(credit_snapshot_html, "render_html", fail_inline)
    with pytest.raises(FileNotFoundError, match="missing inline snapshot.js"):
        deliverables.reply(match, layout, folder_pattern, snapshot)


@pytest.mark.parametrize("mode", ["delivery", "completed", "host", "withheld"])
def test_cpos_recorded_delivery_redacts_oserror_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    run_folder = tmp_path / "run"
    delivery_dir = run_folder / "deliveries" / "d1"
    delivery_dir.mkdir(parents=True)
    receipt = delivery_dir / "delivery.json"
    receipt.write_text(
        json.dumps({"files": {"forecast_exact.json": "0" * 64, "CP-1.md": "0" * 64}}),
        encoding="utf-8",
    )
    completion_bytes = json.dumps({"delivery_sha256": "0" * 64}).encode("utf-8")
    completion_name = f"completed-{hashlib.sha256(completion_bytes).hexdigest()}.json"
    (run_folder / completion_name).write_bytes(completion_bytes)
    targets = {
        "delivery": "deliveries/d1/delivery.json",
        "completed": completion_name,
        "host": completion_name,
        "withheld": "deliveries/d1/forecast_exact.json",
    }
    secret = tmp_path / "secret-dir" / targets[mode]
    real_read_inside = library_index.read_inside

    def fail_read(folder: Path, relative: str) -> bytes:
        if relative == targets[mode]:
            raise PermissionError(errno.EACCES, "Permission denied", str(secret))
        return real_read_inside(folder, relative)

    monkeypatch.setattr(library_index, "read_inside", fail_read)
    with pytest.raises(ValueError, match="PermissionError") as info:
        if mode == "host":
            cpos._host_delivered(run_folder, b"{}", receipt)
        elif mode == "withheld":
            cpos._report_withheld_model(run_folder, receipt)
        else:
            cpos._recorded_delivery(run_folder)
    assert str(info.value) == (
        "cpos_delivered: PermissionError; the folder is finished, start a new run"
    )
    assert str(tmp_path) not in str(info.value)
    assert "secret-dir" not in str(info.value)


def test_cpos_history_run_signal_authority_redacts_oserror_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_folder = tmp_path / "run"
    run_folder.mkdir()
    secret = tmp_path / "secret-dir" / "delivery.json"
    monkeypatch.setattr(library_index, "read_inside", _deny(secret))
    with pytest.raises(SignalAuthorityRevoked, match="signal_authority_manifest_invalid") as info:
        cpos_history.run_signal_authority(run_folder, manifest_sha="0" * 64)
    assert str(info.value) == "signal_authority_manifest_invalid"
    assert str(tmp_path) not in str(info.value)
    assert "secret-dir" not in str(info.value)


def test_read_inside_refuses_symlink_folder_before_lstat_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    folder = tmp_path / "run"
    folder.symlink_to(outside)
    real_lstat, child_checked = os.lstat, False

    def spy_lstat(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        nonlocal child_checked
        if Path(path) == folder / "workflow.json":
            child_checked = True
            raise PermissionError(errno.EACCES, "denied", str(outside / "workflow.json"))
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", spy_lstat)
    with pytest.raises(Refused, match="workflow.json is a link"):
        read_inside(folder, "workflow.json")
    assert not child_checked


def test_read_inside_refuses_file_swapped_to_directory_before_fdopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks dir_fd open")
    target = tmp_path / "note.txt"
    target.write_text("ok", encoding="utf-8")
    real_lstat, swapped = os.lstat, False

    def swap_after_lstat(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == target and not swapped:
            swapped = True
            target.unlink()
            target.mkdir()
        return st

    monkeypatch.setattr(os, "lstat", swap_after_lstat)
    with pytest.raises(Refused, match="is not a file"):
        read_inside(tmp_path, "note.txt")
    assert swapped
