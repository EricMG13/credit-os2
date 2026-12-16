"""The accounts command line.

Commands: `passcode set <type>`, `accounts list`, `accounts disable <id>`, `accounts enable <id>`,
`accounts type <id> <type>`, `accounts analyst-name <id> <name>` and
`accounts invite-admin --email <email> [--name <name>]`. `--accounts-dir` goes before
the group, between the group and the action, or after the action; the rightmost one wins.

A passcode is read only with `getpass.getpass` at a terminal, never from an argument, an
environment variable or a pipe. Nothing here logs, and no message carries a passcode.

`invite-admin` shows an invite code once, on standard output at a terminal; the code is never
logged, put in a message, an argument, the environment or a file. What it says before the question,
the question and the invite go to standard output; a refusal goes only to the error stream.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sqlite3
import sys
import warnings
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple, NoReturn, TextIO

from deploy_workflow.accounts import credentials, invites, passcodes, store

_ENV_FOLDER = "CREDIT_OS_ACCOUNTS_DIR"
_NO_FOLDER = f"error: name the account store's folder with --accounts-dir or {_ENV_FOLDER}"
_NO_ARGUMENT = (
    "error: a passcode is never taken as an argument; run the command without it and type the"
    " passcode at the prompt"
)
_NEEDS_TERMINAL = "error: a passcode is read only at a terminal prompt; nothing was set"
_NO_ENTRY = "error: no passcode was entered; nothing was set"
_NOT_UNDERSTOOD = (
    "error: the command was not understood; see python -m deploy_workflow.accounts --help"
)
_NO_STORE = f"error: there is no account store in {{folder}}; check --accounts-dir or {_ENV_FOLDER}"
_NOT_TEXT = "error: the passcode could not be read as text; nothing was set"
_DIFFER = "error: the two entries differ; nothing was set"
_NO_TERMINAL = (
    "error: run this at a terminal: the invite code is shown once on screen and written nowhere"
)
_EXTRA = "error: invite-admin takes only --name and --email; nothing was changed"
_BAD_EMAIL = "error: --email is not a usable sign-in address; nothing was changed"
_BAD_NAME = (
    f"error: --name needs 1 to {store.MAX_DISPLAY_NAME} printable characters; nothing was changed"
)
_NAME_NEEDED = "error: no account holds this email, so --name is required; nothing was changed"
_QUESTION = "Type yes to continue: "
_NOT_CONFIRMED = "error: not confirmed; nothing was changed"
_NO_ANSWER = "error: the answer could not be read; nothing was changed"
_NOT_SHOWN = (
    "error: the account was changed, but the invite may not have been shown in full; run the"
    " command again to get a new code"
)
_NOT_CLOSED = (
    "warning: the invite was shown and the account saved, but the account store could not be"
    " closed cleanly:"
)
_WINDOWS = sys.platform == "win32"


class _Parser(argparse.ArgumentParser):
    """Sub-parsers use this class too. argparse's own messages quote what was typed, which could
    be a passcode, so a usage error prints the usage line and one fixed sentence instead."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        print(_NOT_UNDERSTOOD, file=sys.stderr)
        raise SystemExit(2)


def _account_id(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a positive whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive whole number")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m deploy_workflow.accounts", allow_abbrev=False)
    parser.add_argument("--accounts-dir", default=None)  # text: Path("") would become "."

    def command(commands: argparse._SubParsersAction[_Parser], name: str) -> _Parser:
        """A group or command that also takes --accounts-dir; the rightmost one given wins."""
        parsed = commands.add_parser(name, allow_abbrev=False)
        parsed.add_argument("--accounts-dir", default=argparse.SUPPRESS)
        return parsed

    groups = parser.add_subparsers(dest="group", required=True)
    passcode = command(groups, "passcode").add_subparsers(dest="action", required=True)
    set_cmd = command(passcode, "set")
    set_cmd.add_argument("type", choices=passcodes.PASSCODE_TYPES)
    accounts = command(groups, "accounts").add_subparsers(dest="action", required=True)
    command(accounts, "list")
    command(accounts, "disable").add_argument("id", type=_account_id)
    command(accounts, "enable").add_argument("id", type=_account_id)
    change = command(accounts, "type")
    change.add_argument("id", type=_account_id)
    change.add_argument("type", choices=store.PROFILE_TYPES)
    analyst_name = command(accounts, "analyst-name")
    analyst_name.add_argument("id", type=_account_id)
    analyst_name.add_argument("name", nargs="+")
    invite_admin = command(accounts, "invite-admin")
    invite_admin.add_argument("--name", action="append", default=None)
    invite_admin.add_argument("--email", action="append", default=None)
    return parser


def _read_passcode(profile_type: str) -> str | None:
    """Prompt twice at the terminal; print the error and return None if it cannot be done."""
    if sys.stdin is None or not sys.stdin.isatty():
        print(_NEEDS_TERMINAL, file=sys.stderr)
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            first = getpass.getpass(f"New {profile_type} passcode: ")
            second = getpass.getpass(f"Repeat the {profile_type} passcode: ")
    except getpass.GetPassWarning:
        print(_NEEDS_TERMINAL, file=sys.stderr)
        return None
    except EOFError:
        print(_NO_ENTRY, file=sys.stderr)
        return None
    except UnicodeDecodeError:  # the message would carry the typed byte, so print a fixed one
        print(_NOT_TEXT, file=sys.stderr)
        return None
    if first != second:
        print(_DIFFER, file=sys.stderr)
        return None
    return first


def _run(db: sqlite3.Connection, args: argparse.Namespace) -> int:
    if args.group == "passcode":
        value = _read_passcode(args.type)
        if value is None:
            return 2
        passcodes.set_passcode(db, args.type, passcode=value, now=datetime.now(UTC))
        print(f"{args.type} passcode set")
    elif args.action == "list":
        accounts = store.list_accounts(db)
        for a in accounts:
            state = "disabled" if a.disabled else "active"
            print(f"{a.id}\t{a.display_name}\t{a.email}\t{a.profile_type}\t{state}")
        if not accounts:
            print("no accounts")
    elif args.action == "disable":
        store.disable_account(db, args.id)
        print(f"account {args.id} disabled")
    elif args.action == "analyst-name":
        name = " ".join(args.name)
        store.set_analyst_name_override(db, args.id, name)
        print(f"account {args.id} analyst name is now {name}")
    elif args.action == "enable":
        store.enable_account(db, args.id)
        print(f"account {args.id} enabled")
    else:
        store.set_profile_type(db, args.id, args.type)
        print(f"account {args.id} is now {args.type}")
    return 0


def _folder(given: str | None, environ: Mapping[str, str]) -> Path | None:
    """The folder from the flag, else the environment; None when neither names one."""
    text = given if given is not None else environ.get(_ENV_FOLDER)
    return Path(text) if text else None


def _absent(path: Path) -> bool:
    """True only when the file is plainly missing; any other stat failure is left for open_db to
    report as an unusable store."""
    try:
        path.stat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


def _usage_error(parser: argparse.ArgumentParser) -> int:
    try:
        parser.error("")
    except SystemExit as exit_:
        return int(exit_.code) if isinstance(exit_.code, int) else 2
    return 2


def _serve(folder: Path, args: argparse.Namespace) -> int:
    database = folder / "accounts.db"
    new_store = _absent(database)
    if args.group == "accounts" and new_store and folder.is_absolute():
        print(_NO_STORE.format(folder=folder), file=sys.stderr)
        return 2
    try:
        db = store.open_db(folder)
        try:
            code = _run(db, args)
        finally:
            db.close()
        return code
    except store.StoreError as error:
        print(f"error: {error}", file=sys.stderr)
    except (sqlite3.Error, OSError) as error:
        print(
            f"error: the account store {folder / 'accounts.db'} cannot be used: {error}",
            file=sys.stderr,
        )
    return 2


def _console(stream: TextIO) -> bool:
    """Windows only: does the console API accept the stream's handle? `isatty()` is true there for
    every character device, NUL included. A stand-in with no descriptor keeps its `isatty()`."""
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        try:
            descriptor = stream.fileno()
        except (AttributeError, OSError, ValueError):
            return True
        try:
            handle = msvcrt.get_osfhandle(descriptor)
        except OSError:
            return False
        mode = ctypes.c_uint32()
        get_mode = ctypes.windll.kernel32.GetConsoleMode
        return bool(get_mode(ctypes.c_void_p(handle), ctypes.byref(mode)))
    return True


def _is_terminal(stream: TextIO | None) -> bool:
    if stream is None:
        return False
    try:
        tty = stream.isatty()
    except (OSError, ValueError):
        return False
    return tty and (not _WINDOWS or _console(stream))


def _both_terminals() -> bool:
    return _is_terminal(sys.stdin) and _is_terminal(sys.stdout)


def _holder(db: sqlite3.Connection, email_key: str) -> store.Account | None:
    """The account whose `email_key` is this one; an account without a key holds no email here."""
    row = db.execute("SELECT id FROM accounts WHERE email_key=?", (email_key,)).fetchone()
    return None if row is None else store.account_by_id(db, int(row["id"]))


def _printable(text: str) -> str:
    """`text` with what the terminal's encoding cannot hold replaced, so a name never crashes."""
    encoding = sys.stdout.encoding or "utf-8"
    return text.encode(encoding, "replace").decode(encoding, "replace")


def _confirmed(lines: Sequence[str]) -> bool:
    """Print `lines`, then ask once, on standard output. Only exactly `yes` (the line end
    removed) is a yes; a line with no line end is input that ended. The answer is never
    echoed."""
    try:
        for text in lines:
            print(text)
        sys.stdout.write(_QUESTION)
        sys.stdout.flush()
        line = sys.stdin.readline()
    except (EOFError, KeyboardInterrupt, UnicodeDecodeError, OSError):  # fixed text, no typed byte
        print(_NO_ANSWER, file=sys.stderr)
        return False
    if not line.endswith("\n"):
        print(_NO_ANSWER, file=sys.stderr)
        return False
    if line.removesuffix("\n").removesuffix("\r") != "yes":
        print(_NOT_CONFIRMED, file=sys.stderr)
        return False
    return True


def _recover(
    db: sqlite3.Connection, account: store.Account, *, name_given: bool
) -> tuple[store.Account, invites.Invite] | None:
    """Make an existing account an enabled Admin with a fresh invite, after a yes. One transaction;
    a failure inside changes nothing. None when the answer was not a yes."""
    shown = _printable(account.display_name)
    lines = [f"--name is ignored: the account keeps its name {shown}"] if name_given else []
    lines.append(
        f"This makes {shown} an Admin, enables the account, ends its sessions and removes its"
        " passcode."
    )
    if not _confirmed(lines):
        return None
    made = invites._make_invite(datetime.now(UTC))  # hashed before the write lock
    with store.write_transaction(db):
        store._enable_account_locked(db, account.id)
        db.execute("UPDATE accounts SET profile_type='admin' WHERE id=?", (account.id,))
        reset = invites._reset_locked(db, account.id, made)
    return reset, invites.Invite(invites.print_code(made.code), made.expires)


def _print_invite(account: store.Account, invite: invites.Invite) -> None:
    """One line at a time, so the ASCII code line never shares a string with the name."""
    print(f"Invite for {_printable(account.display_name)} <{account.email}> (Admin)")
    print(f"Code: {invite.code}")
    print(
        f"Valid until {invite.expires_at:%Y-%m-%d %H:%M} UTC. It works once and cannot be shown"
        " again."
    )
    print('Open Credit OS, choose "I have an invite", and set your passcode.')


def _show(account: store.Account, invite: invites.Invite) -> int:
    """Show the invite after the commit. If that fails the change stands: say so, with no code."""
    try:
        _print_invite(account, invite)
    except (OSError, UnicodeError, KeyboardInterrupt):  # fixed message: the code is in none
        print(_NOT_SHOWN, file=sys.stderr)
        return 2
    return 0


def _invite_in(
    db: sqlite3.Connection, email: str, name: str | None, *, name_given: bool, email_key: str
) -> tuple[store.Account, invites.Invite] | None:
    account = _holder(db, email_key)
    if account is not None:
        return _recover(db, account, name_given=name_given)
    if name is None:
        print(_NAME_NEEDED, file=sys.stderr)
        return None
    return invites.create_account(
        db, name=name, email=email, profile_type="admin", now=datetime.now(UTC)
    )


class _Checked(NamedTuple):
    email: str
    email_key: str
    name: str | None
    folder: Path


def _checked(
    args: argparse.Namespace, extra: Sequence[str], env: Mapping[str, str]
) -> _Checked | str:
    """Spec section 8, in order: terminals, extras, email, name, folder. The values, or the
    refusal sentence (it never echoes what was typed)."""
    if not _both_terminals():
        return _NO_TERMINAL
    emails: Sequence[str] = args.email or ()
    names: Sequence[str] = args.name or ()
    if extra or len(emails) > 1 or len(names) > 1:  # never repeated: may be a secret
        return _EXTRA
    raw_email = emails[0] if emails else None
    email_key = None if raw_email is None else credentials.normalise_email(raw_email)
    if raw_email is None or email_key is None:
        return _BAD_EMAIL
    raw_name = names[0] if names else None
    name = None
    if raw_name is not None:
        try:
            name = invites._check_name(raw_name)
        except invites.InvalidName:
            return _BAD_NAME
    folder = _folder(args.accounts_dir, env)
    return _NO_FOLDER if folder is None else _Checked(raw_email, email_key, name, folder)


def _close(db: sqlite3.Connection, *, committed: bool) -> None:
    """Close the store. After a committed invite a failure is only noted (the change and the invite
    stand; the error text never holds the code); on any other run it is the run's error."""
    try:
        db.close()
    except sqlite3.Error as error:
        if not committed:
            raise
        print(f"{_NOT_CLOSED} {error}", file=sys.stderr)


def _invite_admin(args: argparse.Namespace, extra: Sequence[str], env: Mapping[str, str]) -> int:
    """Spec section 8, in order: the arguments, only then the store."""
    checked = _checked(args, extra, env)
    if isinstance(checked, str):
        print(checked, file=sys.stderr)
        return 2
    email, email_key, name, folder = checked
    if name is None and folder.is_absolute() and _absent(folder / "accounts.db"):
        print(_NAME_NEEDED, file=sys.stderr)  # a new email: nothing to create yet
        return 2
    try:
        # only a run with a name may create the store; a relative folder is open_db's refusal
        db = store.open_db(folder, create=name is not None)
        committed = False
        try:
            done = _invite_in(
                db,
                email,
                name,
                name_given=args.name is not None,
                email_key=email_key,
            )
            if done is None:
                return 2
            committed = True
            return _show(*done)  # only after the commit
        finally:
            _close(db, committed=committed)
    except store.StoreError as error:
        print(f"error: {error}", file=sys.stderr)
    except (sqlite3.Error, OSError) as error:
        print(
            f"error: the account store {folder / 'accounts.db'} cannot be used: {error}",
            file=sys.stderr,
        )
    return 2


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    env = os.environ if environ is None else environ
    try:
        parser = _parser()
        args, extra = parser.parse_known_args(argv)
        if args.group == "accounts" and args.action == "invite-admin":
            return _invite_admin(args, extra, env)
        if any(item.startswith("-") for item in extra):  # an unknown or abbreviated option
            parser.error("")
    except SystemExit as exit_:
        return int(exit_.code) if isinstance(exit_.code, int) else 2
    if extra:
        if args.group != "passcode":
            return _usage_error(parser)
        print(_NO_ARGUMENT, file=sys.stderr)
        return 2
    folder = _folder(args.accounts_dir, env)
    if folder is None:
        print(_NO_FOLDER, file=sys.stderr)
        return 2
    return _serve(folder, args)
