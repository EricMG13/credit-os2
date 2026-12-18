"""SIGNAL-Q-001: CLI inputs that skipped the shared checks or the exit-2 error mapping."""

import contextlib
import io
import sqlite3
from pathlib import Path

import pytest

from deploy_workflow.signal.cli import main
from deploy_workflow.signal.store import open_db


def _run(root: Path, *args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(["--root", str(root), *args])
    return code, out.getvalue(), err.getvalue()


def _count(root: Path, table: str) -> int:
    db = sqlite3.connect(root / "signal" / "signal.db")
    try:
        return int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608
    finally:
        db.close()


def _refused(root: Path, *args: str) -> str:
    code, _, err = _run(root, *args)
    assert code == 2
    assert err.startswith("error: ")
    assert "Traceback" not in err
    return err


@pytest.mark.parametrize("by", ["", "  ", "Caf\udce9", "\u200b"])
def test_topics_add_refuses_a_bad_author(tmp_path: Path, by: str) -> None:
    _refused(tmp_path, "topics", "add", "T", "--keywords", "oil", "--by", by)
    assert _count(tmp_path, "topics") == 0


@pytest.mark.parametrize("by", ["", "  ", "Caf\udce9"])
def test_sources_propose_refuses_a_bad_author(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, by: str
) -> None:
    monkeypatch.setattr("deploy_workflow.signal.cli.check_address", lambda url: None)
    args = ("sources", "propose", "S", "--kind", "news", "--url", "https://a.example/f", "--by", by)
    _refused(tmp_path, *args)
    assert _count(tmp_path, "sources") == 0


@pytest.mark.parametrize("owner", ["   ", "\u200b"])
def test_digests_remove_owner_that_is_no_name_is_exit_2(tmp_path: Path, owner: str) -> None:
    open_db(tmp_path).close()
    _refused(tmp_path, "digests", "remove", "--owner", owner)


def test_missing_drop_directory_is_named_not_blamed_on_the_store(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    drop = tmp_path / "no-such-drop"
    err = _refused(root, "ingest", "--email-drop-dir", str(drop))
    assert str(drop) in err
    assert "the store" not in err


def test_a_schema_version_that_is_not_a_number_is_exit_2(tmp_path: Path) -> None:
    open_db(tmp_path).close()
    path = tmp_path / "signal" / "signal.db"
    raw = sqlite3.connect(path)
    raw.execute("UPDATE meta SET value='abc' WHERE key='schema_version'")
    raw.commit()
    raw.close()
    err = _refused(tmp_path, "stories")
    assert "schema version" in err
