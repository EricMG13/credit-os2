"""Command line for Signal sources, ingest passes and stories, the owner's moderation and
clean-up of groups, threads and comments (also open to an Admin through ``api_admin``'s routes),
of sources and digests (``cli_clean``, command line only), the owner's AI commands (``cli_ai``),
the issuers, filings and market post (``cli_issuers``) and the sources' logos (``cli_logos``)."""

from __future__ import annotations

import argparse
import logging
import os
import sqlite3
import sys
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from deploy_workflow import platform_io
from deploy_workflow.intel import sanitize
from deploy_workflow.signal import (
    ai_run,
    cli_ai,
    cli_clean,
    cli_issuers,
    cli_logos,
    email_ingest,
    email_watch,
    fetch,
    groups,
    issuers,
    threads,
)
from deploy_workflow.signal import (
    ingest as signal_ingest,
)
from deploy_workflow.signal.feeds import FeedError
from deploy_workflow.signal.fetch import FetchRefused, check_address, check_form
from deploy_workflow.signal.groups import GroupError
from deploy_workflow.signal.ingest import health, run_due
from deploy_workflow.signal.store import (
    KINDS,
    StoreError,
    create_vendor_email_source,
    open_db,
    propose_source,
    set_source_policy,
    set_source_state,
    sources,
)
from deploy_workflow.signal.texts import plural
from deploy_workflow.signal.topics import add_topic, list_topics

log = logging.getLogger(__name__)
LOOP_SECONDS = 60
MAX_DAYS = 36500  # the longest age `groups prune` takes (a hundred years)
_positive_int = cli_clean.bounded_int()
_STORIES_SQL = """
SELECT s.id, s.title, s.published_at, src.name AS source_name,
       (SELECT COUNT(DISTINCT d.duplicate_source_id) FROM story_duplicates d
        WHERE d.story_id = s.id) AS folded
FROM stories s JOIN sources src ON src.id = s.source_id
ORDER BY s.published_at DESC, s.id DESC
LIMIT ?
"""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m deploy_workflow.signal")
    parser.add_argument("--root", type=Path, required=True, help="folder holding signal/")
    commands = parser.add_subparsers(dest="command", required=True)

    srcs = commands.add_parser("sources").add_subparsers(dest="action", required=True)
    propose = srcs.add_parser("propose")
    propose.add_argument("name")
    propose.add_argument("--kind", choices=KINDS, required=True)
    propose.add_argument("--url", required=True)
    propose.add_argument("--by", required=True)
    for action in ("approve", "pause"):
        srcs.add_parser(action).add_argument("id", type=_positive_int)
    add_ve = srcs.add_parser("add-vendor-email")
    add_ve.add_argument("--domain", required=True)
    add_ve.add_argument("--name", required=True)
    add_ve.add_argument("--by", default="owner")
    pol = srcs.add_parser("set-policy")
    pol.add_argument("id", type=_positive_int)
    pol.add_argument("--shared-excerpt", choices=("0", "1"), default=None)
    pol.add_argument("--ai", choices=("0", "1"), default=None)
    srcs.add_parser("list")
    cli_clean.add_source_remove(srcs)

    topics = commands.add_parser("topics").add_subparsers(dest="action", required=True)
    new_topic = topics.add_parser("add")
    new_topic.add_argument("name")
    new_topic.add_argument("--keywords", required=True, help="comma-separated phrases")
    new_topic.add_argument("--kinds", default="", help="comma-separated; empty means every kind")
    new_topic.add_argument("--by", required=True)
    topics.add_parser("list")

    ingest = commands.add_parser("ingest")
    ingest.add_argument("--loop", action="store_true", help="a pass every 60 seconds")
    ingest.add_argument("--email-drop-dir", type=Path, default=None, help="vendor email drop root")

    imp = commands.add_parser("import", help="import an RSS or Atom feed file for a source")
    imp.add_argument("--source", type=_positive_int, required=True)
    imp.add_argument("file", type=Path)

    imp_email = commands.add_parser("import-email", help="import a vendor email envelope")
    imp_email.add_argument("--source", type=_positive_int, required=True)
    imp_email.add_argument("file", type=Path)

    stories = commands.add_parser("stories")
    stories.add_argument("--limit", type=_positive_int, default=20)
    _moderation(commands)
    cli_clean.add_digests(commands)
    cli_ai.add_parser(commands)
    cli_issuers.add_parsers(commands)
    cli_logos.add_parsers(commands)
    return parser


def _moderation(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """`threads remove <id>`, `comments remove <id>`, `groups delete <id> [--with-threads]`,
    `groups prune <id> --older-than <days>`."""
    for noun in ("threads", "comments"):
        verbs = commands.add_parser(noun).add_subparsers(dest="action", required=True)
        verbs.add_parser("remove").add_argument("id", type=_positive_int)
    held = commands.add_parser("groups").add_subparsers(dest="action", required=True)
    delete = held.add_parser("delete")
    delete.add_argument("id", type=_positive_int)
    delete.add_argument(
        "--with-threads", action="store_true", help="delete its threads and comments too"
    )
    prune = held.add_parser("prune", help="remove old topic posts that hold no comment")
    prune.add_argument("id", type=_positive_int)
    prune.add_argument(
        "--older-than", type=cli_clean.bounded_int(MAX_DAYS), required=True, metavar="DAYS"
    )


def _moderate(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.command == "threads":
        count = threads.remove_thread(db, args.id)
        print(f"thread {args.id} removed with {plural(count, 'comment line', 'comment lines')}")
    elif args.command == "comments":
        threads.moderate_comment(db, args.id, lambda: datetime.now(UTC))
        print(f"comment {args.id} removed; a removed line stays in its thread")
    elif args.action == "prune":
        before = datetime.now(UTC) - timedelta(days=args.older_than)
        count = threads.prune_topic_posts(db, args.id, before)
        print(f"group {args.id}: {plural(count, 'topic post', 'topic posts')} removed")
    else:
        groups.remove_group(db, args.id, with_threads=args.with_threads)
        print(f"group {args.id} deleted")


def _stamp(value: datetime | None, missing: str = "") -> str:
    return missing if value is None else value.astimezone(UTC).strftime("%Y-%m-%d %H:%M")


def _list_sources(db: sqlite3.Connection) -> None:
    now = datetime.now(UTC)
    for row in sources(db):
        status = health(db, row["id"], now)
        why = f"  ({status.reason})" if status.state == "failing" else ""
        print(
            f"{row['id']}  {row['state']}  {status.state}  "
            f"{_stamp(status.last_item, 'no items')}  {row['name']}{why}"
        )


def _ingest_pass(db: sqlite3.Connection, watcher: email_watch.DropDirWatcher | None = None) -> None:
    names = {row["id"]: row["name"] for row in sources(db)}
    for source_id, ok, reason in run_due(db, datetime.now(UTC)):
        print(f"{names.get(source_id, str(source_id))}: {'ok' if ok else 'failed'}: {reason}")
    if watcher is not None:
        try:
            out = watcher.poll_once(db, datetime.now(UTC))
        except OSError as error:  # the drop folder, not the store: name it
            raise StoreError(
                f"the drop directory {watcher.drop_dir} cannot be used: {error}"
            ) from error
        if not out.locked:
            print(f"drop_dir {watcher.drop_dir}: locked by another watcher")
        else:
            print(
                f"drop_dir {watcher.drop_dir}: imported {out.imported}"
                f" rejected {out.rejected} recovered {out.recovered}"
            )


def _guarded_pass(db: sqlite3.Connection, watcher: email_watch.DropDirWatcher | None) -> None:
    """One pass of a `--loop` run. Fail-open on purpose, as `service.Loop._guarded` is: a pass
    that fails (a locked or unreadable store, an unusable drop folder) is logged and noted on
    stderr, and the next tick retries; only these ordinary errors are caught, never
    KeyboardInterrupt or other BaseException."""
    try:
        _ingest_pass(db, watcher)
    except (sqlite3.Error, OSError, StoreError) as error:
        log.exception("signal ingest pass failed; the loop goes on")
        print(f"error: an ingest pass failed ({error}); trying again next time", file=sys.stderr)


def _ingest(db: sqlite3.Connection, loop: bool, drop_dir: Path | None = None) -> None:
    watcher = email_watch.DropDirWatcher(drop_dir) if drop_dir is not None else None
    try:
        _ingest_pass(db, watcher)  # the first pass is not guarded: a usage error ends the run (2)
        while loop:
            time.sleep(LOOP_SECONDS)
            _guarded_pass(db, watcher)
    except KeyboardInterrupt:
        print("stopped")
    finally:
        if watcher is not None:
            watcher.close()


def _stories(db: sqlite3.Connection, limit: int) -> None:
    for row in db.execute(_STORIES_SQL, (limit,)):
        when = _stamp(datetime.fromisoformat(row["published_at"]))
        folded = f" (+{row['folded']})" if row["folded"] else ""
        print(f"{when}  {row['source_name']}  {row['title']}{folded}")


def _split(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _topics(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.action == "add":
        by = issuers.writer_name(args.by, "who adds the topic")
        add_topic(db, args.name, _split(args.keywords), _split(args.kinds), by)
    else:
        for row in list_topics(db, ""):
            print(f"{row['id']}  {row['stories']}  {row['name']}")


def _sources(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.action == "propose":
        check_form(args.url)
        check_address(args.url)
        propose_source(
            db, args.name, args.kind, args.url, issuers.writer_name(args.by, "who proposes it")
        )
    elif args.action == "add-vendor-email":
        by = issuers.writer_name(args.by, "who adds the source")
        sid = create_vendor_email_source(db, args.name, args.domain, by)
        print(f"{sid}  {args.name.strip()}  vendor-email://{args.domain.strip().lower()}")
    elif args.action == "set-policy":
        if args.shared_excerpt is None and args.ai is None:
            raise StoreError("specify --shared-excerpt or --ai")
        ex = None if args.shared_excerpt is None else bool(int(args.shared_excerpt))
        ai = None if args.ai is None else bool(int(args.ai))
        upd = set_source_policy(
            db, args.id, shared_excerpt_permitted=ex, ai_permitted=ai, vendor_excerpt_only=True
        )
        print(f"{args.id}: excerpt={upd['shared_excerpt_permitted']} ai={upd['ai_permitted']}")
    elif args.action == "list":
        _list_sources(db)
    elif args.action == "remove":
        cli_clean.run_source_remove(db, args)
    else:
        state = "approved" if args.action == "approve" else "paused"
        set_source_state(db, args.id, state)


def _ingest_command(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    _ingest(db, args.loop, args.email_drop_dir)


def _read_feed_file(path: Path) -> bytes:
    flags = platform_io.flags("O_RDONLY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK")
    try:
        fd = platform_io.regular_open(path, flags)
        with os.fdopen(fd, "rb") as handle:
            raw = handle.read(fetch.MAX_BYTES + 1)
    except OSError as error:
        raise FeedError(f"cannot read feed file {path}: {error}") from error
    if len(raw) > fetch.MAX_BYTES:
        raise FeedError(f"feed is larger than {fetch.MAX_BYTES} bytes")
    return raw


def _import_command(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    raw = _read_feed_file(args.file)
    outcome = signal_ingest.import_feed_bytes(db, args.source, raw, datetime.now(UTC))
    row = db.execute("SELECT name FROM sources WHERE id=?", (args.source,)).fetchone()
    name = str(row["name"]) if row is not None else str(args.source)
    print(f"{name}: imported {outcome.new} new ({outcome.folded} folded)")
    if outcome.rest:
        print(
            f"{name}: {plural(outcome.rest, 'older entry', 'older entries')} skipped;"
            " run it again to take the next ones"
        )


def _import_email_command(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    flags = platform_io.flags("O_RDONLY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK")
    try:
        with os.fdopen(platform_io.regular_open(args.file, flags), "rb") as handle:
            raw = handle.read(email_ingest.EMAIL_MAX_BYTES + 1)
    except OSError as error:
        raise StoreError(f"cannot read email file {args.file}: {error}") from error
    pl = email_ingest.EmailPayload(raw, args.file.name)
    out = email_ingest.import_email_bytes(db, args.source, pl, datetime.now(UTC), transport="cli")
    print(f"source {args.source}: imported {out.new} new ({out.folded} folded)")


def _stories_command(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    _stories(db, args.limit)


Handler = Callable[[sqlite3.Connection, argparse.Namespace], None]
_HANDLERS: dict[str, Handler] = {
    "sources": _sources,
    "topics": _topics,
    "ingest": _ingest_command,
    "import": _import_command,
    "import-email": _import_email_command,
    "digests": cli_clean.run_digests,
    "threads": _moderate,
    "comments": _moderate,
    "groups": _moderate,
    "issuers": cli_issuers.run,
    "filings": cli_issuers.run,
    "market": cli_issuers.run,
    "logos": cli_logos.run,
    "stories": _stories_command,
}


def _dispatch(args: argparse.Namespace) -> None:
    if (
        args.command == "import-email"
        or (args.command == "sources" and args.action == "add-vendor-email")
        or (args.command == "ingest" and args.email_drop_dir is not None)
    ):
        email_watch.require_private_mail_root(args.root)
    db = open_db(args.root)
    try:
        _HANDLERS[args.command](db, args)
    finally:
        db.close()


def _ai(args: argparse.Namespace, setup: ai_run.Setup) -> int:
    db = open_db(args.root)
    try:
        return cli_ai.run(db, args, setup)
    finally:
        db.close()


def _db_file(root: Path) -> Path:
    return root / "signal" / "signal.db"


def main(argv: Sequence[str] | None = None, ai: ai_run.Setup | None = None) -> int:
    """Run one command; 2 on a usage error, a store that cannot be used or a refused address.

    `ai` is what the AI commands read (the launching environment and the project's rulings by
    default)."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exit_:
        return exit_.code if isinstance(exit_.code, int) else 2
    try:
        if args.command == "ai":
            return _ai(args, ai_run.Setup() if ai is None else ai)
        _dispatch(args)
    except (StoreError, FetchRefused, FeedError, GroupError, sanitize.QuarantineError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (sqlite3.Error, OverflowError, OSError) as error:  # a store that cannot be used
        print(f"error: the store {_db_file(args.root)} cannot be used: {error}", file=sys.stderr)
        return 2
    return 0
