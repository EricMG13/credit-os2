"""B3c answer key, part 1: the host command `accounts invite-admin` (spec section 8), what it
does: rows KC.1, KC.3 (with `yes`), KC.4 and the folders. Refusals are in
`test_invite_admin_refusals`.

The terminal is a stand-in `sys.stdin` and `sys.stdout` that answer `isatty`; the command's own
`input()` reads through `readline`. Nothing else is replaced; the clock is real. Rulings: what the
command says before the question, the question and the invite go to standard output; a refusal goes
to the error stream only; an interrupted read (Ctrl-C) is input that cannot be read (exit 2, no
change, no traceback); an account without an `email_key` does not hold its email for this
command."""

from __future__ import annotations

import io
import logging
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from account_fixtures import make_account
from test_invites import (
    PRINTED,
    TRIGGERS,
    count_of,
    key_of,
    make_active,
    open_store,
    prepared,
    redeem,
    rows_of,
    snapshot_rows,
    store_bytes,
    write,
)

from deploy_workflow.accounts import attempts, cli, credentials, invites, sessions, store

ANYCODE = re.compile(PRINTED.pattern, re.IGNORECASE)
PIPE = (
    "error: run this at a terminal: the invite code is shown once on screen and written nowhere\n"
)
QUESTION = "Type yes to continue: "
CODE = re.compile(r"^Code: (\S+)$", re.MULTILINE)
UNTIL = re.compile(r"^Valid until (\d{4}-\d\d-\d\d \d\d:\d\d) UTC\. ", re.MULTILINE)
EMAIL = "ada@example.org"
NAME = "Ada Lovelace"
OTHER = "other@example.org"
MIXED, TYPED = "Ada@Example.org", "  ADA@Example.org "  # as stored, and as typed
MAKES = (
    f"This makes {NAME} an Admin, enables the account, ends its sessions and removes its passcode."
)
FILES = ("accounts.db", "accounts.db-wal", "accounts.db-shm")


class Term(io.StringIO):
    def __init__(self, tty: bool, typed: str = "", fail: BaseException | None = None) -> None:
        super().__init__(typed)
        self.tty, self.fail = tty, fail

    def isatty(self) -> bool:
        return self.tty

    def readline(self, size: int = -1) -> str:
        if self.fail is not None:
            raise self.fail
        return super().readline(size)


class Ran(NamedTuple):
    code: int
    out: str
    err: str


def run_cli(
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    *,
    answer: str = "",
    fail: BaseException | None = None,
    tty: tuple[bool, bool] = (True, True),
) -> Ran:
    out, err = Term(tty[1]), Term(False)
    monkeypatch.setattr(sys, "stdin", Term(tty[0], answer, fail))
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    return Ran(cli.main(argv, environ={}), out.getvalue(), err.getvalue())


def invite_admin(
    monkeypatch: pytest.MonkeyPatch, folder: Path, email: str, name: str | None = None, **kw: Any
) -> Ran:
    who = ["--email", email] if name is None else ["--name", name, "--email", email]
    return run_cli(
        monkeypatch, ["--accounts-dir", str(folder), "accounts", "invite-admin", *who], **kw
    )


def now() -> datetime:
    return datetime.now(UTC)


def shown(out: str) -> tuple[str, datetime]:
    code, until = CODE.search(out), UNTIL.search(out)
    assert code and until and PRINTED.fullmatch(code.group(1))
    return code.group(1), datetime.strptime(until.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)


def text_of(name: str, email: str, out: str) -> str:
    code, until = shown(out)
    return (
        f"Invite for {name} <{email}> (Admin)\nCode: {code}\n"
        f"Valid until {until:%Y-%m-%d %H:%M} UTC. It works once and cannot be shown again.\n"
        'Open Credit OS, choose "I have an invite", and set your passcode.\n'
    )


def no_passcode(db, account_id: int) -> bool:
    sql = "SELECT passcode_hash, passcode_salt, passcode_set_at FROM accounts WHERE id=?"
    return tuple(db.execute(sql, (account_id,)).fetchone()) == (None, None, None)


def by_email(db, email: str) -> store.Account:
    (found,) = [a for a in store.list_accounts(db) if a.email_key == key_of(email)]
    return found


def rows_of_account(db, account_id: int) -> list[tuple[object, ...]]:
    sql = "SELECT * FROM {} WHERE {}=? ORDER BY 1"
    tables = [("accounts", "id")] + [(t, "account_id") for t in ("sessions", "devices", "invites")]
    return [tuple(r) for t, c in tables for r in db.execute(sql.format(t, c), (account_id,))]


# A disabled Reader holding a passcode, a live session, a remembered browser and an invite.
def loaded_reader(db, email: str = EMAIL, name: str = NAME) -> tuple[store.Account, str, str, str]:
    account = make_active(db, name, email)
    old = invites.reset(db, account.id, now=now())[1]
    with store.write_transaction(db):
        credentials.write_passcode_in(db, account.id, prepared()[1], now=now())
        device = attempts.mint_device_in(db, account.id, now=now())
    session = sessions.mint_session(db, account.id, now=now())
    attempts.count(db, attempts.device_bucket(device), now=now())
    write(db, "UPDATE accounts SET disabled=1 WHERE id=?", account.id)
    return account, session, device, old.code


def seed_counts(db, email: str) -> list[str]:
    buckets = [attempts.new_bucket(key_of(email)), attempts.invite_bucket(key_of(email))]
    for bucket in buckets:
        for _ in range(2):
            attempts.count(db, bucket, now=now())
    return buckets


def check_no_leak(caplog: pytest.LogCaptureFixture, folder: Path, code: str, err: str) -> None:
    seen = [caplog.text, err, *os.environ.values()]
    seen += [f"{r.getMessage()} {vars(r)}" for r in caplog.records]
    for form in (code.lower(), code.lower().replace("-", "")):
        assert not [t for t in seen if form in t.lower()]
        assert form.encode() not in store_bytes(folder).lower()
    assert {p.name for p in folder.iterdir()} <= set(FILES)


@pytest.mark.parametrize("crowded", [False, True], ids=["empty-folder", "store-with-others"])
def test_new_admin_and_the_invite_text(tmp_path, monkeypatch, caplog, crowded):
    caplog.set_level(logging.DEBUG)
    folder, others, before = tmp_path / "store", [], []
    if crowded:
        db = open_store(tmp_path)
        others = [make_active(db, f"Person {n}", f"p{n}@example.org") for n in (1, 2)]
        before = [rows_of_account(db, o.id) for o in others]
        db.close()
    ran = invite_admin(monkeypatch, folder, "  Ada@Example.org ", NAME)
    assert (ran.code, ran.err) == (0, "") and QUESTION not in ran.out  # no question
    code, until = shown(ran.out)
    assert ran.out == text_of(NAME, "Ada@Example.org", ran.out)  # the whole text, nothing else
    assert abs(until - (now() + timedelta(days=7))) < timedelta(minutes=2)
    db = open_store(tmp_path)
    ada = by_email(db, EMAIL)
    assert (ada.profile_type, ada.disabled, ada.display_name, ada.email) == (
        "admin", False, NAME, "Ada@Example.org",
    )  # fmt: skip
    assert [rows_of_account(db, o.id) for o in others] == before
    rows = {r["id"]: r for r in store.account_directory(db, states_at=now())}
    assert rows[ada.id]["state"] == "invited"
    assert redeem(db, EMAIL, code, now=now()) is not None  # the code works, once
    assert redeem(db, EMAIL, code, now=now()) is None
    pending = credentials.begin_sign_in(db, key_of(EMAIL), now=now())
    assert pending and credentials.judge_sign_in(pending, prepared()[0])
    assert credentials.finish_sign_in(db, pending, now=now()) is not None
    check_no_leak(caplog, folder, code, ran.err)


def test_recovery_says_what_it_does_and_asks(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    db = open_store(tmp_path)
    held, session, device, old_code = loaded_reader(db)
    other = make_active(db, "Other Person", OTHER)  # a bystander with a session, a browser, a count
    other_session = sessions.mint_session(db, other.id, now=now())
    with store.write_transaction(db):
        other_device = attempts.mint_device_in(db, other.id, now=now())
    attempts.count(db, attempts.device_bucket(other_device), now=now())
    third, third_invite = invites.create_account(  # and one with a pending invite
        db, name="Third Person", email="third@example.org", profile_type="reader", now=now()
    )
    bystanders = (other, third)
    before = [rows_of_account(db, o.id) for o in bystanders]
    db.close()
    folder = tmp_path / "store"
    ran = invite_admin(monkeypatch, folder, EMAIL, "Someone Else", answer="yes\n")
    assert (ran.code, ran.err) == (0, "")
    ignored = f"--name is ignored: the account keeps its name {NAME}"
    assert ran.out.index(ignored) < ran.out.index(MAKES) < ran.out.index(QUESTION)
    assert ran.out.endswith(text_of(NAME, EMAIL, ran.out))
    code, until = shown(ran.out)
    assert abs(until - (now() + timedelta(days=7))) < timedelta(minutes=2)
    db = open_store(tmp_path)
    ada = store.account_by_id(db, held.id)
    assert ada and (ada.profile_type, ada.disabled, ada.display_name) == ("admin", False, NAME)
    assert no_passcode(db, ada.id)
    assert sessions.session_account(db, session, now=now()) is None  # ended
    assert rows_of(db, "devices", ada.id) == 0
    assert count_of(db, attempts.device_bucket(device)) is None
    assert rows_of(db, "invites", ada.id) == 1
    assert redeem(db, EMAIL, old_code, now=now()) is None  # the old invite is gone
    assert [rows_of_account(db, o.id) for o in bystanders] == before
    assert count_of(db, attempts.device_bucket(other_device)) == 1
    assert sessions.session_account(db, other_session, now=now()) is not None
    assert redeem(db, "third@example.org", third_invite.code, now=now()) is not None
    assert redeem(db, EMAIL, code, now=now()) is not None
    check_no_leak(caplog, folder, code, ran.err)


def test_recovery_finds_the_email_by_the_store_rule_and_keeps_name_id_and_email(
    tmp_path, monkeypatch
):
    db = open_store(tmp_path)
    held, *_ = loaded_reader(db, "Ada.Held@Example.org", "Held Person")
    made = make_account(
        db, "Entra P", "Entra.P@Example.org", now=now(), tenant_id="t", object_id="o"
    )
    write(db, "UPDATE accounts SET email_key=? WHERE id=?", key_of(made.email), made.id)
    db.close()  # `made` is an Entra identity as the version 3 upgrade leaves it: with its key
    for typed, who in (("  ADA.held@example.ORG ", held), ("  entra.p@EXAMPLE.org", made)):
        ran = invite_admin(monkeypatch, tmp_path / "store", typed, answer="yes\n")
        assert (ran.code, ran.err) == (0, "") and "ignored" not in ran.out
        assert ran.out.endswith(text_of(who.display_name, who.email, ran.out))
        db = open_store(tmp_path)
        after = store.account_by_id(db, who.id)
        assert after and (after.display_name, after.identity_key) == (
            who.display_name, who.identity_key,
        )  # fmt: skip
        assert (after.email, after.profile_type, after.disabled) == (who.email, "admin", False)
        assert len(store.list_accounts(db)) == 2
        assert redeem(db, typed, shown(ran.out)[0], now=now()) is not None
        db.close()


def test_an_email_held_only_by_an_account_without_a_key_is_a_new_email(tmp_path, monkeypatch):
    db = open_store(tmp_path)  # Entra sign-in leaves no email_key: such a person is invited afresh
    # make_account always sets email_key since #781; register_reader (Entra) leaves it NULL.
    old = store.register_reader(
        db,
        tenant_id="t",
        object_id="o",
        name="Entra P",
        email="Entra.P@Example.org",
        given_name=None,
        family_name=None,
        now=now(),
    )
    assert old.email_key is None
    session = sessions.mint_session(db, old.id, now=now())
    with store.write_transaction(db):
        attempts.mint_device_in(db, old.id, now=now())
    before, snap = rows_of_account(db, old.id), snapshot_rows(db)
    db.close()
    ran = invite_admin(monkeypatch, tmp_path / "store", "entra.p@example.org", answer="yes\n")
    assert ran.code == 2 and ran.err.startswith("error:") and "Traceback" not in ran.err
    assert snapshot_rows(open_store(tmp_path)) == snap
    ran = invite_admin(monkeypatch, tmp_path / "store", "entra.p@example.org", "New Admin")
    assert (ran.code, ran.err) == (0, "") and QUESTION not in ran.out
    db = open_store(tmp_path)
    new = by_email(db, "entra.p@example.org")
    assert (new.id != old.id, new.profile_type, new.display_name) == (True, "admin", "New Admin")
    assert rows_of_account(db, old.id) == before
    assert sessions.session_account(db, session, now=now()) is not None


def test_the_only_admin_can_be_recovered(tmp_path, monkeypatch):
    db = open_store(tmp_path)
    only = make_active(db, NAME, EMAIL, "admin")
    session = sessions.mint_session(db, only.id, now=now())
    db.close()
    ran = invite_admin(monkeypatch, tmp_path / "store", EMAIL, answer="yes\n")
    assert ran.code == 0, ran.err
    db = open_store(tmp_path)
    after = store.account_by_id(db, only.id)
    assert after and after.profile_type == "admin" and no_passcode(db, after.id)
    assert sessions.session_account(db, session, now=now()) is None
    assert redeem(db, EMAIL, shown(ran.out)[0], now=now()) is not None


@pytest.mark.parametrize("existing", [True, False])
def test_a_failed_insert_of_the_invite_changes_nothing(tmp_path, monkeypatch, existing):
    db = open_store(tmp_path)
    if existing:
        loaded_reader(db, MIXED)
    seed_counts(db, EMAIL)  # counts that must still be there
    write(db, TRIGGERS["invites"])
    before = snapshot_rows(db)
    db.close()
    ran = invite_admin(monkeypatch, tmp_path / "store", TYPED, NAME, answer="yes\n")
    assert ran.code == 2 and ran.err.startswith("error:") and "Traceback" not in ran.out + ran.err
    assert ANYCODE.search(ran.out + ran.err) is None
    assert snapshot_rows(open_store(tmp_path)) == before


@pytest.mark.parametrize("existing", [False, True])
def test_wrong_attempts_for_that_email_are_cleared_and_others_stay(tmp_path, monkeypatch, existing):
    db = open_store(tmp_path)
    if existing:
        loaded_reader(db, MIXED)  # stored in mixed case, typed in another
    mine, theirs = seed_counts(db, EMAIL), seed_counts(db, OTHER)
    db.close()
    name = None if existing else NAME
    ran = invite_admin(monkeypatch, tmp_path / "store", TYPED, name, answer="yes\n")
    assert ran.code == 0
    db = open_store(tmp_path)
    assert [count_of(db, b) for b in mine] == [None, None]
    assert [count_of(db, b) for b in theirs] == [2, 2]


@pytest.mark.parametrize("place", ["front", "middle", "end"])
def test_accounts_dir_works_in_all_three_places(tmp_path, monkeypatch, place):
    folder, tail = str(tmp_path / "store"), ["invite-admin", "--name", NAME, "--email", EMAIL]
    argv = {
        "front": ["--accounts-dir", folder, "accounts", *tail],
        "middle": ["accounts", "--accounts-dir", folder, *tail],
        "end": ["accounts", *tail, "--accounts-dir", folder],
    }[place]
    assert run_cli(monkeypatch, argv).code == 0
    assert by_email(open_store(tmp_path), EMAIL).profile_type == "admin"


@pytest.mark.parametrize(
    "action", ["list", "disable 1", "enable 1", "type 1 admin", "analyst-name 1 X"]
)
def test_the_other_actions_still_refuse_a_missing_store(tmp_path, monkeypatch, action):
    folder = tmp_path / "store"
    ran = run_cli(monkeypatch, ["--accounts-dir", str(folder), "accounts", *action.split()])
    assert ran.code == 2 and "there is no account store" in ran.err and not folder.exists()
