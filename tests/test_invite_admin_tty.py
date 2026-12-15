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
import subprocess
import sys
from datetime import UTC, datetime

import pytest

from deploy_workflow.accounts import invites, store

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
    assert error_stream == ""
