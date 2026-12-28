"""B3c: the `invite-admin` question at a real terminal (ruling K-01).

The stand-in streams in `test_invite_admin_cli` have no file descriptor, so they cannot show
where `input()` writes its prompt. At a real terminal, with `readline` not imported, CPython's
`input()` writes the prompt to the C `stderr`. This test runs the command with a pseudo-terminal
for stdin and stdout and a pipe for stderr: the question must be on the terminal, and the error
stream must be empty on success.
"""

from __future__ import annotations

import os
import select
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime

import pytest
from test_invite_admin_cli import PIPE, Term, by_email, no_passcode

from deploy_workflow.accounts import cli, invites, store

pty = pytest.importorskip("pty", reason="needs a POSIX pseudo-terminal (not on Windows)")

QUESTION = "Type yes to continue: "
EMAIL = "ada@example.org"
SECONDS = 30


def _read_until_closed(master: int) -> bytes:
    """Everything the child wrote to the terminal, until it closes it or goes quiet."""
    screen = b""
    while True:
        ready, _, _ = select.select([master], [], [], SECONDS)
        if not ready:
            return screen
        try:
            chunk = os.read(master, 4096)
        except OSError:  # EIO once the child has closed its end (Linux)
            return screen
        if not chunk:
            return screen
        screen += chunk


def test_the_question_goes_to_the_terminal_and_the_error_stream_stays_empty(tmp_path):
    folder = tmp_path.resolve() / "store"
    db = store.open_db(folder)
    invites.create_account(
        db, name="Ada Lovelace", email=EMAIL, profile_type="reader", now=datetime.now(UTC)
    )
    db.close()
    master, slave = pty.openpty()
    try:
        child = subprocess.Popen(
            [sys.executable, "-m", "deploy_workflow.accounts", "--accounts-dir", str(folder),
             "accounts", "invite-admin", "--email", EMAIL],
            stdin=slave, stdout=slave, stderr=subprocess.PIPE, start_new_session=True,
        )  # fmt: skip
    except BaseException:
        os.close(slave)
        os.close(master)
        raise
    try:
        os.close(slave)
        os.write(master, b"yes\n")  # the line discipline holds it until the command reads
        screen = _read_until_closed(master).decode(errors="replace")
        _, err = child.communicate(timeout=60)  # stdin is the terminal: nothing is sent
        error_stream = err.decode()
        code = child.returncode
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        if child.stderr:
            child.stderr.close()
        os.close(master)
    assert code == 0, error_stream
    assert QUESTION in screen
    assert "Code: " in screen
    assert error_stream == ""
    db = store.open_db(folder, create=False)
    try:
        account = by_email(db, EMAIL)
        assert account.profile_type == "admin"
        assert not account.disabled
        assert no_passcode(db, account.id)
    finally:
        db.close()


class _Stdout(Term):
    """A terminal stand-in whose write fails on the `Code:` line."""

    def __init__(self, fail: BaseException | None = None) -> None:
        super().__init__(True)
        self.fail = fail

    def write(self, text: str) -> int:
        if self.fail is not None and text.startswith("Code: "):
            raise self.fail
        return super().write(text)


def _create(monkeypatch, folder, out: Term) -> tuple[int, str]:
    err = Term(False)
    monkeypatch.setattr(sys, "stdin", Term(True))
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    who = ["--name", "Ada", "--email", EMAIL]
    argv = ["--accounts-dir", str(folder), "accounts", "invite-admin", *who]
    return cli.main(argv, environ={}), err.getvalue()


def test_a_character_device_that_is_not_a_console_is_not_a_terminal_on_windows(
    tmp_path, monkeypatch
):
    folder = tmp_path.resolve() / "store"
    monkeypatch.setattr(cli, "_WINDOWS", True)  # NUL answers isatty() true on Windows
    monkeypatch.setattr(cli, "_console", lambda stream: False)  # GetConsoleMode refuses it
    code, err = _create(monkeypatch, folder, _Stdout())
    assert (code, err) == (2, PIPE)
    assert not folder.exists()


def test_ctrl_c_while_the_invite_is_printed_ends_with_the_fixed_sentence(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "store"
    code, err = _create(monkeypatch, folder, _Stdout(KeyboardInterrupt()))
    assert (code, err) == (2, cli._NOT_SHOWN + "\n")


def test_a_store_that_fails_to_close_after_the_shown_invite_is_noted_not_an_error(
    tmp_path, monkeypatch
):
    folder = tmp_path.resolve() / "store"
    real, out = sqlite3.connect, _Stdout()

    class Failing(sqlite3.Connection):
        def close(self) -> None:
            super().close()
            raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Failing, **k))
        code, err = _create(monkeypatch, folder, out)
    assert code == 0
    assert "Code: " in out.getvalue()
    assert "could not be closed cleanly" in err
    assert "disk I/O error" in err
    assert "cannot be used" not in err
    db = store.open_db(folder, create=False)
    try:
        assert by_email(db, EMAIL).profile_type == "admin"
    finally:
        db.close()
