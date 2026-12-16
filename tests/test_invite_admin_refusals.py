"""B3c answer key, part 2: what `accounts invite-admin` refuses (spec section 8, order and
confirmation). A refusal leaves the store, and a missing folder, as it was; its message goes to the
error stream only, shows no traceback, and echoes no control character or code. The helpers are
those of `test_invite_admin_cli`."""

from __future__ import annotations

import io
import secrets
import sqlite3
import subprocess
import sys
import unicodedata
from types import SimpleNamespace
from typing import Any

import pytest
from test_invite_admin_cli import (
    ANYCODE,
    EMAIL,
    MAKES,
    MIXED,
    NAME,
    OTHER,
    PIPE,
    QUESTION,
    TYPED,
    Term,
    by_email,
    invite_admin,
    loaded_reader,
    open_store,
    run_cli,
    seed_counts,
    snapshot_rows,
    text_of,
)

from deploy_workflow.accounts import cli, store

TTYS = [(False, True), (True, False), (False, False)]
REFUSED = [  # (email, name): each breaks one rule only
    ("not-an-email", NAME), ("a@b", NAME), ("ünï@example.org", NAME), ("a b@example.org", NAME),
    ("a" * 250 + "@x.org", NAME), (EMAIL, None), (EMAIL, ""), (EMAIL, "   "),
    (EMAIL, "\x07\x1b"), (EMAIL, "N" * 61),
]  # fmt: skip


def control_chars(text: str) -> list[str]:
    return [c for c in text if unicodedata.category(c) in ("Cc", "Cf") and c != "\n"]


@pytest.mark.parametrize("ttys", TTYS)
def test_a_pipe_is_refused_before_anything_else(tmp_path, monkeypatch, ttys):
    folder = tmp_path / "store"
    for email, name in ((EMAIL, NAME), ("not-an-email", NAME), (EMAIL, "")):  # terminal rule first
        ran = invite_admin(monkeypatch, folder, email, name, tty=ttys)
        assert (ran.code, ran.out, ran.err) == (2, "", PIPE)
    assert not folder.exists()


@pytest.mark.parametrize("ttys", TTYS)
@pytest.mark.parametrize("email, name", [(MIXED, None), (OTHER, NAME)], ids=["recovery", "new"])
def test_a_pipe_is_refused_on_an_existing_store_too(tmp_path, monkeypatch, ttys, email, name):
    db = open_store(tmp_path)
    loaded_reader(db, MIXED)
    seed_counts(db, MIXED)
    before = snapshot_rows(db)
    db.close()
    ran = invite_admin(monkeypatch, tmp_path / "store", email, name, answer="yes\n", tty=ttys)
    assert (ran.code, ran.out, ran.err) == (2, "", PIPE)
    assert snapshot_rows(open_store(tmp_path)) == before


def test_one_real_child_process_with_piped_streams(tmp_path):
    folder = tmp_path / "store"
    cmd = [sys.executable, "-m", "deploy_workflow.accounts", "--accounts-dir", str(folder)]
    result = subprocess.run(
        [*cmd, "accounts", "invite-admin", "--name", NAME, "--email", EMAIL],
        input=b"yes\n", capture_output=True, start_new_session=True, timeout=120, check=False,
    )  # fmt: skip
    assert (result.returncode, result.stdout, result.stderr.decode()) == (2, b"", PIPE)
    assert not folder.exists()


@pytest.mark.parametrize("email, name", REFUSED)
def test_a_bad_email_or_name_leaves_the_folder_missing(tmp_path, monkeypatch, email, name):
    folder = tmp_path / "store"
    ran = invite_admin(monkeypatch, folder, email, name)
    assert (ran.code, ran.out) == (2, "") and ran.err.startswith("error:") and ran.err != PIPE
    assert "Traceback" not in ran.err and not control_chars(ran.err) and not folder.exists()


@pytest.mark.parametrize("extra", [["--code", "{}"], ["--passcode", "{}"], ["{}"]])
def test_an_extra_argument_is_refused_and_never_repeated(tmp_path, monkeypatch, extra):
    folder, secret = tmp_path / "store", "x" + secrets.token_urlsafe(9)
    argv = ["--accounts-dir", str(folder), "accounts", "invite-admin", "--name", NAME]
    ran = run_cli(monkeypatch, [*argv, "--email", EMAIL, *(x.format(secret) for x in extra)])
    assert (ran.code, ran.out) == (2, "") and secret not in ran.err and not folder.exists()
    # the key words no wording for this refusal, so: it is not argparse's rejection of an
    # unknown command (which is what today's code gives), it is the command's own refusal
    assert ran.err.startswith("error:") and "the command was not understood" not in ran.err


@pytest.mark.parametrize(
    "name, cleaned",
    [("Ada\x1b[31m Lovelace\x07", "Ada[31m Lovelace"), ("Ada\tLove\nlace", "Ada Love lace")],
)
def test_a_name_is_cleaned_as_the_store_cleans_it_or_refused_unechoed(
    tmp_path, monkeypatch, name, cleaned
):
    ran = invite_admin(monkeypatch, tmp_path / "store", EMAIL, name)
    assert not control_chars(ran.out + ran.err)
    if ran.code == 0:  # cleaned: stored and printed as the store's own rule gives it
        assert ran.err == "" and ran.out == text_of(cleaned, EMAIL, ran.out)
        assert (
            open_store(tmp_path).execute("SELECT display_name FROM accounts").fetchone()[0]
            == cleaned
        )
    else:
        assert (ran.code, ran.out) == (2, "") and ran.err.startswith("error:")
        assert not (tmp_path / "store").exists()


@pytest.mark.parametrize(
    "email, name", [(EMAIL, ""), (EMAIL, "N" * 61), (EMAIL, "\x07\x1b"), (OTHER, None)]
)
def test_on_an_existing_store_a_bad_name_or_no_name_is_refused_before_the_question(
    tmp_path, monkeypatch, email, name
):
    db = open_store(tmp_path)
    loaded_reader(db)
    before = snapshot_rows(db)
    db.close()
    ran = invite_admin(monkeypatch, tmp_path / "store", email, name, answer="yes\n")
    assert (ran.code, ran.out) == (2, "") and ran.err.startswith("error:")
    assert "Traceback" not in ran.err and snapshot_rows(open_store(tmp_path)) == before


def refused_after_the_question(tmp_path, monkeypatch, **kw):
    """Recovery of a stored `Ada@Example.org`, typed another way, that must change nothing."""
    db = open_store(tmp_path)
    loaded_reader(db, MIXED)
    seed_counts(db, EMAIL)  # counts that must still be there
    before = snapshot_rows(db)
    db.close()
    ran = invite_admin(monkeypatch, tmp_path / "store", TYPED, **kw)
    assert ran.code == 2 and ran.err.startswith("error:") and "Traceback" not in ran.err
    assert ran.out.index(MAKES) < ran.out.index(QUESTION)  # said before the answer is read
    assert ran.out.split(QUESTION)[-1].strip() == "" and "error" not in ran.out
    assert ANYCODE.search(ran.out + ran.err) is None
    assert snapshot_rows(open_store(tmp_path)) == before
    return ran


@pytest.mark.parametrize(
    "answer", ["Yes\n", "y\n", "yes please\n", "\n", "YES\n", "no\n", " yes\n", "yes \n"]
)
def test_anything_but_yes_changes_nothing(tmp_path, monkeypatch, answer):
    refused_after_the_question(tmp_path, monkeypatch, answer=answer)


@pytest.mark.parametrize(
    "fail",
    [None, KeyboardInterrupt(), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")],
    ids=["end-of-input", "interrupted", "not-text"],
)
def test_an_unreadable_answer_changes_nothing_and_shows_no_traceback(tmp_path, monkeypatch, fail):
    ran = refused_after_the_question(tmp_path, monkeypatch, fail=fail)
    for bad in ("\\xff", "0xff", "invalid start byte"):
        assert bad not in ran.out + ran.err


def test_a_store_that_fails_to_close_after_failed_show_reports_not_closed_and_not_shown(
    tmp_path, monkeypatch
):
    folder = tmp_path.resolve() / "store"
    real = sqlite3.connect

    class Failing(sqlite3.Connection):
        def close(self) -> None:
            super().close()
            raise sqlite3.OperationalError("disk I/O error")

    class InterruptedStdout(Term):
        def write(self, text: str) -> int:
            if text.startswith("Code: "):
                raise KeyboardInterrupt
            return super().write(text)

    out, err = InterruptedStdout(True), Term(False)
    monkeypatch.setattr(sys, "stdin", Term(True))
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Failing, **k))
        argv = ["--accounts-dir", str(folder), "accounts", "invite-admin", "--name", NAME]
        code = cli.main([*argv, "--email", EMAIL], environ={})
    stderr = err.getvalue()
    assert code == 2
    assert cli._NOT_SHOWN in stderr
    assert "could not be closed cleanly" in stderr
    assert "disk I/O error" in stderr
    assert "cannot be used" not in stderr
    db = store.open_db(folder, create=False)
    try:
        assert by_email(db, EMAIL).profile_type == "admin"
    finally:
        db.close()


@pytest.mark.parametrize("which", ["stdin", "stdout"])
def test_a_closed_text_wrapper_is_refused_as_not_a_terminal(tmp_path, monkeypatch, which):
    folder = tmp_path / "store"
    closed = io.TextIOWrapper(io.BytesIO())
    closed.close()
    err = Term(False)
    monkeypatch.setattr(sys, "stdin", closed if which == "stdin" else Term(True))
    monkeypatch.setattr(sys, "stdout", closed if which == "stdout" else Term(True))
    monkeypatch.setattr(sys, "stderr", err)
    argv = ["--accounts-dir", str(folder), "accounts", "invite-admin", "--name", NAME]
    code = cli.main([*argv, "--email", EMAIL], environ={})
    assert (code, err.getvalue()) == (2, PIPE)
    assert not folder.exists()


def test_console_handles_stream_without_fileno_on_windows(monkeypatch):
    class NoDescriptor:
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace())
    monkeypatch.setattr(cli, "_WINDOWS", True)
    stream: Any = NoDescriptor()
    assert cli._console(stream) is True
    assert cli._is_terminal(stream) is True


@pytest.mark.parametrize(
    "flags",
    [
        ["--email", EMAIL, "--email", OTHER],
        ["--email", EMAIL, "--email", EMAIL],
        ["--email", EMAIL, "--name", NAME, "--name", "Other"],
    ],
)
def test_repeated_email_or_name_flags_are_refused_cleanly(tmp_path, monkeypatch, flags):
    folder = tmp_path / "store"
    argv = ["--accounts-dir", str(folder), "accounts", "invite-admin", *flags]
    ran = run_cli(monkeypatch, argv)
    assert (ran.code, ran.out, ran.err) == (2, "", cli._EXTRA + "\n")
    assert not folder.exists()
    piped = run_cli(monkeypatch, argv, tty=(False, True))
    assert (piped.code, piped.out, piped.err) == (2, "", PIPE)
