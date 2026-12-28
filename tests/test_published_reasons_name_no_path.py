"""D-DLV3-001, the other publishers of the same kind of value: a reason built from an operating
system error names its kind, never the server's absolute path. Each error below carries the path
the way the operating system raises it."""

import errno
from pathlib import Path
from typing import Any, Never

import pytest
from test_method_scripts import cp3c

from deploy_workflow import changes, changes_publication, credit_snapshot, method_scripts
from deploy_workflow import sector_rv_refresh as srv


def _denied(path: Path) -> PermissionError:
    return PermissionError(errno.EACCES, "Permission denied", str(path))


def _raises(error: Exception) -> Any:
    def raiser(*_args: object, **_kwargs: object) -> Never:
        raise error

    return raiser


@pytest.mark.parametrize(
    ("error", "named"),
    [
        (None, "PermissionError"),
        (ValueError("a figure is not a number"), "a figure is not a number"),
    ],
)
def test_comparison_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception | None, named: str
) -> None:
    series = dict.fromkeys(changes_publication.HISTORY_LABELS)
    monkeypatch.setattr(changes_publication, "_same_custom_scope", lambda *_: True)
    monkeypatch.setattr(changes_publication, "_index", lambda *_: series)
    monkeypatch.setattr(
        changes_publication,
        "_immediate_measures_match",
        _raises(error or _denied(tmp_path / "CP-1.md")),
    )
    pack = {"run_history": [], "measure_series": [], "measures": []}
    problem = changes_publication.evidence_problem(pack, {}, tmp_path)
    assert problem is not None and "could not be verified" in problem and named in problem
    assert str(tmp_path) not in problem


@pytest.mark.parametrize(
    ("error", "named"),
    [(None, "PermissionError"), (ValueError("no dated handoff"), "no dated handoff")],
)
def test_earlier_run_not_compared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception | None, named: str
) -> None:
    earlier = tmp_path / "runs" / "earlier"
    earlier.mkdir(parents=True)
    monkeypatch.setattr(changes, "_candidate", _raises(error or _denied(earlier / "workflow.json")))
    skipped: list[str] = []
    changes.find_viable_priors(
        tmp_path,
        folder="now",
        issuer_id="a",
        issuer_name="Alpha",
        case_kind="synthetic",
        pathway="full",
        as_of="2026-01-01",
        method=("method", "headings"),  # type: ignore[arg-type]  # handed to _candidate only
        skipped=skipped,
    )
    (line,) = skipped
    assert line.startswith("earlier: ") and named in line
    assert str(tmp_path) not in line


def test_unreadable_refresh_receipt(tmp_path: Path) -> None:
    (tmp_path / srv.RECEIPT_FILENAME).mkdir()  # reading it raises a real OSError with its path
    gap = credit_snapshot._failed_rv_gap(tmp_path)
    assert gap is not None and srv.RECEIPT_FILENAME in gap.reason
    assert "Error" in gap.reason and str(tmp_path) not in gap.reason


def test_refresher_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A folder name with a space: sanitize_text alone leaves the part after it.
    folder = tmp_path / "my runs"
    folder.mkdir()
    output = folder / "refreshed.xlsx"
    output.write_bytes(b"x")
    monkeypatch.setattr(srv, "regular_open", _raises(_denied(output)))
    raw, reason = srv._read_regular_output(output)
    assert raw is None and "PermissionError" in reason
    assert "runs" not in reason and "refreshed.xlsx" not in reason

    monkeypatch.setattr(srv.subprocess, "run", _raises(_denied(folder / "refresh.exe")))
    request = srv.RefreshRequest("run", "book.xlsx", output, "0" * 64, "2026-01-01", "2026-01-01")
    reply = srv.WorkPcCommandRefresher(["refresh"]).refresh(request, output)
    assert not reply.ok and "PermissionError" in reply.reason
    assert "runs" not in reply.reason and "refresh.exe" not in reply.reason


def test_method_check_that_cannot_open_its_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(method_scripts, "_loaded", _raises(_denied(tmp_path / "script.py")))
    (outcome,) = method_scripts.run("CP-3C", cp3c())
    assert outcome.status == "not checked"
    assert outcome.reason == "the check could not run: PermissionError"
