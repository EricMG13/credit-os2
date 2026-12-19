"""Acceptance examples for immutable IQ drafts and their forked revisions."""

from __future__ import annotations

import errno
import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from iq_1b_fixtures import add_session, iq_db, sid

from deploy_workflow.iq import drafts, signal_carry
from deploy_workflow.iq.outbound import Turn
from deploy_workflow.signal import ai_ledger, store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
ONE_SHA = "7692c3ad3540bb803c020b3aee66cd8887123234ea0c6e7143c0add73ff431ed"
TWO_SHA = "3fc4ccfe745870e2c0d99f71f30ff0656c8dedd41cc1d7d3d376b0dbe685e2f3"


def _add_sessions(db: sqlite3.Connection) -> None:
    for number, label in ((1, "public"), (2, "private"), (3, "private")):
        add_session(db, sid(number), label=label)
    db.commit()


def _place(db: sqlite3.Connection, root: Path, session: int = 1) -> drafts.Place:
    def folder_of(session_id: str) -> Path:
        return root / session_id

    return drafts.Place(db, folder_of, Turn(sid(session), None, "draft-call"))


def _write(place: drafts.Place, content: bytes = b"one") -> drafts.Draft:
    return drafts.write(place, drafts.NewDraft("a.md", content, "model"), now=NOW)


def _rows(db: sqlite3.Connection, session: int = 1) -> list[tuple[int, int | None]]:
    return [
        (row[0], row[1])
        for row in db.execute(
            "SELECT id, replaces FROM drafts WHERE session_id = ? ORDER BY id", (sid(session),)
        )
    ]


def _copy(db: sqlite3.Connection, source: int, target: int) -> int:
    db.execute("BEGIN IMMEDIATE")
    with db:
        return drafts.copy_rows(db, sid(source), sid(target), now=NOW)


def test_draft_takes_the_sessions_label_and_never_a_lower_one(tmp_path: Path) -> None:
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        first = _write(place)
        assert first.label == "public"
        db.execute("UPDATE sessions SET label = 'private' WHERE id = ?", (sid(1),))
        db.commit()
        second = _write(place, b"two")
        assert second.label == "private"
        assert second.replaces == first.id
        assert drafts.read(place, first.id)[0].label == "public"
        for other_id in (first.id, 999):
            with pytest.raises(drafts.Missing) as missing:
                drafts.read(_place(db, tmp_path, 2), other_id)
            assert missing.value.args == ()
        for statement in (
            "UPDATE drafts SET label = 'public' WHERE id = 2",
            "DELETE FROM drafts WHERE id = 1",
            "INSERT OR REPLACE INTO drafts SELECT * FROM drafts WHERE id = 1",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(statement)
        assert drafts.read(place, second.id)[0].label == "private"
        assert _rows(db) == [(first.id, None), (second.id, first.id)]


def test_earlier_and_later_contents_are_read_independently(tmp_path: Path) -> None:
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        first = _write(place)
        folder = tmp_path / sid(1) / "drafts"
        original = (folder / ONE_SHA).stat()
        second = _write(place, b"two")
        assert _rows(db) == [(first.id, None), (second.id, first.id)]
        assert (first.sha256, second.sha256) == (ONE_SHA, TWO_SHA)
        assert drafts.read(place, first.id) == (first, b"one")
        assert drafts.read(place, second.id) == (second, b"two")
        assert (folder / ONE_SHA).read_bytes() == b"one"
        assert (folder / TWO_SHA).read_bytes() == b"two"
        assert (folder / ONE_SHA).stat().st_mtime_ns == original.st_mtime_ns
        assert {path.name for path in folder.iterdir()} == {ONE_SHA, TWO_SHA}
        if os.name == "posix":
            assert stat.S_IMODE(original.st_mode) == 0o600
            assert stat.S_IMODE((folder / TWO_SHA).stat().st_mode) == 0o600


def test_a_fork_reads_the_same_bytes_through_its_rows(tmp_path: Path) -> None:
    with iq_db() as db:
        _add_sessions(db)
        source = _place(db, tmp_path)
        fork = _place(db, tmp_path, 2)
        first = _write(source)
        second = drafts.write(source, drafts.NewDraft("a.md", b"two", "sandbox"), now=NOW)
        assert _copy(db, 1, 2) == 2
        (first_copy, _), (second_copy, _) = _rows(db, 2)
        assert {first_copy, second_copy}.isdisjoint({first.id, second.id})

        def check_fork() -> None:
            copied, body = drafts.read(fork, first_copy)
            assert body == b"one"
            assert (copied.session_id, copied.stored_in, copied.sha256) == (sid(2), sid(1), ONE_SHA)
            assert (copied.label, copied.origin, copied.replaces) == ("public", "model", None)
            copied, body = drafts.read(fork, second_copy)
            assert body == b"two"
            assert (copied.session_id, copied.stored_in, copied.sha256) == (sid(2), sid(1), TWO_SHA)
            assert (copied.label, copied.origin, copied.replaces) == (
                "public",
                "sandbox",
                first_copy,
            )
            assert not (tmp_path / "2" / "drafts").exists()

        check_fork()
        _write(source, b"three")
        check_fork()
        assert _rows(db, 2) == [(first_copy, None), (second_copy, first_copy)]


def test_a_failed_write_leaves_no_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    fdopen = os.fdopen
    folder = tmp_path / sid(1) / "drafts"

    @contextmanager
    def fail_bytes(fd: int, mode: str) -> Iterator[Any]:
        with fdopen(fd, mode) as stream:

            class FailingFile:
                def write(self, content: bytes) -> int:
                    stream.write(content[:1])
                    raise OSError("Example P private draft bytes")

            yield FailingFile()

    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        with monkeypatch.context() as patch:
            patch.setattr(os, "fdopen", fail_bytes)
            with pytest.raises(drafts.DraftRefused, match="^damaged$"):
                _write(place)
        assert _rows(db) == []
        assert list(folder.iterdir()) == []
        assert not db.in_transaction
        db.execute("""
            CREATE TEMP TRIGGER draft_write_failure BEFORE INSERT ON drafts
            BEGIN SELECT RAISE(ABORT, 'Example P private draft row'); END
            """)
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            _write(place)
        assert _rows(db) == []
        assert not db.in_transaction
        assert (folder / ONE_SHA).read_bytes() == b"one"
        db.execute("DROP TRIGGER draft_write_failure")
        draft = _write(place)
        assert drafts.read(place, draft.id) == (draft, b"one")
        assert len(caplog.records) == 2
        assert "Example P" not in caplog.text
        assert str(folder) not in caplog.text


def test_failed_fdopen_closes_descriptor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    descriptors: list[int] = []

    def fail_open(fd: int, _mode: str) -> None:
        descriptors.append(fd)
        raise OSError("stream setup failed")

    with iq_db() as db:
        _add_sessions(db)
        monkeypatch.setattr(os, "fdopen", fail_open)
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            _write(_place(db, tmp_path))
        [descriptor] = descriptors
        try:
            os.fstat(descriptor)
        except OSError as error:
            assert error.errno == errno.EBADF
        else:
            os.close(descriptor)
            pytest.fail("staging descriptor was left open")
        assert _rows(db) == []
        assert list((tmp_path / sid(1) / "drafts").iterdir()) == []


def test_missing_folder_is_damaged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with iq_db() as db:
        _add_sessions(db)
        folders: dict[str, Path] = {}
        place = drafts.Place(db, folders.__getitem__, Turn(sid(1), None, "draft-call"))
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            _write(place)
        assert not _rows(db) and not list(tmp_path.iterdir()) and not db.in_transaction
        existing = _write(_place(db, tmp_path))
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.read(place, existing.id)
        assert _rows(db) == [(existing.id, None)] and not db.in_transaction
        assert len(caplog.records) == 2
        for record in caplog.records:
            assert "KeyError" in record.message and not record.exc_info


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX filesystem entries")
@pytest.mark.parametrize("entry", ["directory symlink", "file symlink", "fifo"])
def test_drafts_refuse_symlinks_and_special_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str
) -> None:
    folder, outside = tmp_path / sid(1) / "drafts", tmp_path / "outside"
    outside.mkdir()
    final = folder / ONE_SHA
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        draft = _write(place)
        if entry == "directory symlink":
            final.rename(outside / ONE_SHA)
            folder.rmdir()
            folder.symlink_to(outside, target_is_directory=True)
        elif entry == "file symlink":
            final.rename(outside / ONE_SHA)
            final.symlink_to(outside / ONE_SHA)
        else:
            final.unlink()
            os.mkfifo(final)
            open_fd, open_path = os.open, Path.open

            def guarded_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
                if path == final:
                    assert flags & os.O_NONBLOCK
                return open_fd(path, flags, *args, **kwargs)

            def no_blocking_open(path: Path, *args: Any, **kwargs: Any) -> Any:
                assert path != final
                return open_path(path, *args, **kwargs)

            monkeypatch.setattr(os, "open", guarded_open)
            monkeypatch.setattr(Path, "open", no_blocking_open)

        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            _write(place, b"two" if entry == "directory symlink" else b"one")
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.read(place, draft.id)
        assert not (outside / TWO_SHA).exists()
        assert _rows(db) == [(draft.id, None)]
        assert not list(folder.glob("*.part"))


def test_drafts_survive_a_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "iq.db"
    with iq_db(db_path) as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        first = _write(place)
        second = _write(place, b"two")
    with closing(sqlite3.connect(db_path)) as reopened:
        place = _place(reopened, tmp_path)
        assert drafts.read(place, first.id) == (first, b"one")
        assert drafts.read(place, second.id) == (second, b"two")
        (tmp_path / sid(1) / "drafts" / ONE_SHA).write_bytes(b"changed")
        with pytest.raises(drafts.DraftRefused) as refused:
            drafts.read(place, first.id)
        assert refused.value.code == "damaged"
        assert drafts.read(place, second.id) == (second, b"two")


def test_an_interrupted_write_does_not_block_the_next(tmp_path: Path) -> None:
    folder = tmp_path / sid(1) / "drafts"
    folder.mkdir(parents=True)
    partials = (folder / f"{ONE_SHA}.part", folder / "interrupted.part")
    for part in partials:
        part.write_bytes(b"incomplete")
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        new = drafts.NewDraft("Example P.md", b"one", "model")
        draft = drafts.write(place, new, now=NOW)
        assert draft.name == "Example P.md"
        assert drafts.read(place, draft.id) == (draft, b"one")
        assert (folder / ONE_SHA).read_bytes() == b"one"
        assert all(part.read_bytes() == b"incomplete" for part in partials)
        assert len(list(folder.iterdir())) == 3


def test_an_unreferenced_final_file_is_reused_or_refused(tmp_path: Path) -> None:
    folder = tmp_path / sid(1) / "drafts"
    folder.mkdir(parents=True)
    final = folder / ONE_SHA
    final.write_bytes(b"one")
    before = final.stat()
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        assert _rows(db) == []
        draft = _write(place)
        assert drafts.read(place, draft.id) == (draft, b"one")
        after = final.stat()
        assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
        assert list(folder.iterdir()) == [final]

        wrong = folder / TWO_SHA
        wrong.write_bytes(b"wrong")
        with pytest.raises(drafts.DraftRefused) as refused:
            _write(place, b"two")
        assert refused.value.code == "damaged"
        assert _rows(db) == [(draft.id, None)]
        assert wrong.read_bytes() == b"wrong"
        assert {path.name for path in folder.iterdir()} == {ONE_SHA, TWO_SHA}


def test_a_fork_of_a_fork_keeps_the_replaces_chain(tmp_path: Path) -> None:
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        texts = (b"one", b"two", b"three")
        for content in texts:
            _write(place, content)
        assert _copy(db, 1, 2) == 3
        assert _copy(db, 2, 3) == 3

        ids: set[int] = set()
        for session in (1, 2, 3):
            place = _place(db, tmp_path, session)
            rows = _rows(db, session)
            (first, _), (second, _), (third, _) = rows
            assert rows == [(first, None), (second, first), (third, second)]
            assert ids.isdisjoint((first, second, third))
            ids.update((first, second, third))
            assert tuple(drafts.read(place, key)[1] for key in (first, second, third)) == texts
            assert all(
                drafts.read(place, key)[0].stored_in == sid(1) for key in (first, second, third)
            )


def test_a_failed_copy_leaves_no_row(tmp_path: Path) -> None:
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        first, second = _write(place), _write(place, b"two")
        db.execute(f"""
            CREATE TEMP TRIGGER draft_copy_failure BEFORE INSERT ON drafts
            WHEN NEW.session_id = '{sid(2)}' AND NEW.replaces IS NOT NULL
            BEGIN SELECT RAISE(ABORT, 'Example P second revision'); END
            """)
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE sessions SET rev = 2 WHERE id = ?", (sid(2),))
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.copy_rows(db, sid(1), sid(2), now=NOW)
        assert db.in_transaction
        db.rollback()
        assert _rows(db, 2) == []
        assert _rows(db) == [(first.id, None), (second.id, first.id)]
        assert db.execute("SELECT rev FROM sessions WHERE id = ?", (sid(2),)).fetchone()[0] == 1
        db.execute("DROP TRIGGER draft_copy_failure")
        assert _copy(db, 1, 2) == 2


def test_copy_to_missing_session_adds_no_rows(tmp_path: Path) -> None:
    with iq_db() as db:
        _add_sessions(db)
        draft = _write(_place(db, tmp_path))
        db.execute("BEGIN IMMEDIATE")
        with db:
            with pytest.raises(drafts.DraftRefused, match="^damaged$"):
                drafts.copy_rows(db, sid(1), sid(99), now=NOW)
            assert db.in_transaction
        assert _rows(db, 99) == [] and _rows(db) == [(draft.id, None)]


def test_a_draft_carries_its_sessions_records(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as signal_db, iq_db() as db:
        _add_sessions(db)
        url = "https://news.example.test/example-p"
        source_id = store.propose_source(signal_db, "Example P", "news", url, "owner")
        store.set_source_state(signal_db, source_id, "approved")
        row = store.set_source_policy(signal_db, source_id, ai_permitted=True)
        admitted = ai_ledger.AdmittedSource(
            source_id, "news", url, False, row["ai_epoch"], row["excerpt_epoch"]
        )
        record = signal_carry.from_admitted(admitted, ai_ledger.store_id(signal_db))
        signal_carry.carry(db, signal_carry.Holder("session", sid(1)), (record,), now=NOW)
        db.commit()
        place = _place(db, tmp_path)
        draft = _write(place)
        assert signal_carry.carried(db, (signal_carry.Holder("draft", draft.id),)) == (record,)
        assert signal_carry.SG3_WITNESSED is False
        with pytest.raises(drafts.Missing):
            drafts.read(place, draft.id)
        assert _copy(db, 1, 2) == 1
        [(copied_id, previous)] = _rows(db, 2)
        assert previous is None
        assert signal_carry.carried(db, (signal_carry.Holder("draft", copied_id),)) == (record,)
        with pytest.raises(drafts.Missing):
            drafts.read(_place(db, tmp_path, 2), copied_id)


@pytest.mark.parametrize(
    ("name", "content", "origin", "code"),
    [
        ("a/b.md", b"one", "model", "bad_name"),
        ("a\\b.md", b"one", "model", "bad_name"),
        ("..", b"one", "model", "bad_name"),
        ("CON.md", b"one", "model", "bad_name"),
        ("nul.txt", b"one", "model", "bad_name"),
        ("Lpt3.csv", b"one", "model", "bad_name"),
        ("a .md", b"one", "model", "bad_name"),
        ("...md", b"one", "model", "bad_name"),
        ("a.md.", b"one", "model", "bad_name"),
        ("a.md ", b"one", "model", "bad_name"),
        ("\ud800.md", b"one", "model", "bad_name"),
        ("book.xlsx", b"one", "model", "bad_name"),
        ("book.xlsm", b"one", "model", "bad_name"),
        ("x.exe", b"one", "model", "bad_name"),
        ("a.md", b"x" * (2 * 1024 * 1024 + 1), "model", "too_large"),
        ("a.md", b"\xff\xfe\x00", "model", "bad_type"),
        ("a.md", b"\x80abc", "model", "bad_type"),
        (None, b"one", "model", "bad_name"),
        ("a.md", "one", "model", "bad_type"),
        ("a.md", b"one", [], "bad_type"),
    ],
)
def test_draft_names_and_types(
    tmp_path: Path, name: Any, content: Any, origin: Any, code: str
) -> None:
    with iq_db() as db:
        _add_sessions(db)
        place = _place(db, tmp_path)
        with pytest.raises(drafts.DraftRefused) as refused:
            drafts.write(place, drafts.NewDraft(name, content, origin), now=NOW)
        assert refused.value.code == code
        assert refused.value.args == (code,)
        assert _rows(db) == []
        assert not db.in_transaction
        assert not list(tmp_path.iterdir())
