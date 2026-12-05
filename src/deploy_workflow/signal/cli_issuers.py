"""The command line for issuers, company filings and the market post (the owner's powers stay on
the command line, spec 5.2).

    signal issuers list
    signal issuers add "<name>" [--aliases "a, b"] [--cik <10 digits>] [--library-key <key>]
                       --by <who>
    signal issuers edit <id> [--name ...] [--aliases ...] [--cik ...] [--library-key ...]
                                     (an option given replaces that field; "" takes it off)
    signal issuers remove <id>
    signal filings contact "<organisation> <email>"    the User-Agent the SEC asks for
    signal filings contact --clear
    signal filings status
    signal market propose [--by <who>]                 the market source, with the default series
    signal market hour <0-23>                          the UTC hour the daily post is made from
    signal market post                                 today's post now (an approved source only)
    signal market series list
    signal market series add <id> --title ... --unit ... [--short ...] [--source ...]
    signal market series remove <id>
        an id is a FRED id (DGS10), ECB:<FLOW>/<KEY> or BOE:<CODE>

A refused value raises StoreError, which the caller prints as one sentence with exit code 2.
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import UTC, datetime

from deploy_workflow.signal import cli_clean, filings, ingest, issuers, market
from deploy_workflow.signal.store import FILING, StoreError, sources

FETCH: market.Fetch = market.fetch_series  # the market post's fetch function (tests replace it)


_id = cli_clean.bounded_int()


def add_parsers(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    held = commands.add_parser("issuers", help="the issuer watchlist")
    verbs = held.add_subparsers(dest="action", required=True)
    verbs.add_parser("list")
    add = verbs.add_parser("add")
    add.add_argument("name")
    add.add_argument("--by", required=True)
    edit = verbs.add_parser("edit")
    edit.add_argument("id", type=_id)
    edit.add_argument("--name")
    for one in (add, edit):
        one.add_argument("--aliases", help="comma-separated other names and tickers")
        one.add_argument("--cik", help="the SEC CIK, 10 digits")
        one.add_argument("--library-key", help="the issuer library's key for this issuer")
    verbs.add_parser("remove").add_argument("id", type=_id)
    kept = commands.add_parser("filings", help="company filings from the SEC")
    filing = kept.add_subparsers(dest="action", required=True)
    contact = filing.add_parser("contact")
    contact.add_argument("contact", nargs="?")
    contact.add_argument("--clear", action="store_true")
    filing.add_parser("status")
    _market_parsers(commands)


def _market_parsers(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    verbs = commands.add_parser("market", help="the daily market post").add_subparsers(
        dest="action", required=True
    )
    verbs.add_parser("propose").add_argument("--by", default="owner (command line)")
    verbs.add_parser("hour").add_argument("hour", type=int)
    verbs.add_parser("post")
    series = verbs.add_parser("series").add_subparsers(dest="series_action", required=True)
    series.add_parser("list")
    add = series.add_parser("add")
    add.add_argument("id", help="DGS10 (FRED), ECB:<FLOW>/<KEY> or BOE:<CODE>")
    add.add_argument("--title", required=True)
    add.add_argument("--unit", required=True)
    add.add_argument("--short")
    add.add_argument(
        "--source",
        help="the publisher named in the row (default: FRED, the European Central Bank"
        " (ECB Data Portal) or Bank of England, by the id's provider)",
    )
    series.add_parser("remove").add_argument("id")


def _split(text: str | None) -> list[str] | None:
    return None if text is None else [part.strip() for part in text.split(",") if part.strip()]


def _line(one: issuers.Issuer, db: sqlite3.Connection) -> str:
    parts = [str(one.id), one.name]
    if one.cik:
        parts.append(f"CIK {one.cik}")
    if one.library_key:
        parts.append(f"key {one.library_key}")
    if one.aliases:
        parts.append("aliases: " + ", ".join(one.aliases))
    if one.source_id is not None:
        state = db.execute("SELECT state FROM sources WHERE id=?", (one.source_id,)).fetchone()
        parts.append(f"filings: source {one.source_id}, {state['state']}")
    return "  ".join(parts)


def _add(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    form = issuers.Form(args.name, _split(args.aliases) or (), args.cik, args.library_key)
    made = issuers.get(db, issuers.add_issuer(db, form, args.by))
    print(f"issuer {made.id} added: {made.name}")
    if made.source_id is not None:
        print(
            f"its filing source {made.source_id} waits for the owner:"
            f" signal sources approve {made.source_id}"
        )


def _proposed(db: sqlite3.Connection, source_id: int) -> bool:
    row = db.execute("SELECT state FROM sources WHERE id=?", (source_id,)).fetchone()
    return row is not None and row["state"] == "proposed"


def _edit(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    old = issuers.get(db, args.id)
    given = {"aliases": args.aliases, "cik": args.cik, "library_key": args.library_key}
    keep = frozenset(field for field, value in given.items() if value is None)
    form = issuers.Form(
        old.name if args.name is None else args.name,
        _split(args.aliases) or (),
        args.cik,
        args.library_key,
    )
    gone = issuers.edit_issuer(db, args.id, form, "owner (command line)", keep=keep)
    new = issuers.get(db, args.id)
    said = f"issuer {new.id} changed: {new.name}"
    if gone:
        said += f"; its filing source {old.source_id} is {gone}"
    # By CIK, not source id: a rename keeps the source, a new CIK links one that waits.
    if new.cik != old.cik and new.source_id is not None and _proposed(db, new.source_id):
        said += f"; its filing source {new.source_id} waits for the owner"
    print(said)


def _remove(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    old = issuers.get(db, args.id)
    gone = issuers.remove_issuer(db, args.id)
    said = f"; its filing source {old.source_id} is {gone}" if gone else ""
    print(f"issuer {args.id} removed{said}")


def _issuers(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.action == "list":
        for one in issuers.every(db):
            print(_line(one, db))
    elif args.action == "add":
        _add(db, args)
    elif args.action == "edit":
        _edit(db, args)
    else:
        _remove(db, args)


def _status(db: sqlite3.Connection) -> None:
    held = filings.contact(db)
    if held is None:
        print("contact: not set, so no filing source is fetched")
    else:
        print(f"contact: {held} (sent to {filings.SEC_HOST} only)")
    print(
        f"spacing: one filing fetch a second at most, {filings.PER_PASS} a pass,"
        " each source every 10 minutes"
    )
    now = datetime.now(UTC)
    for row in sources(db):
        if row["kind"] != FILING:
            continue
        owner = issuers.of_source(db, row["id"])
        whose = "no issuer" if owner is None else f"issuer {owner.id}, {owner.name}"
        health = ingest.health(db, row["id"], now)
        print(f"{row['id']}  {row['state']}  {health.state}  {row['name']}  ({whose})")


def _filings(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.action == "status":
        _status(db)
        return
    if args.clear and args.contact is not None:
        raise StoreError("give a contact or --clear, not both")
    if args.clear:
        filings.set_contact(db, None, datetime.now(UTC))
        print("contact cleared; no filing source is fetched until one is set")
        return
    filings.set_contact(db, args.contact or "", datetime.now(UTC))
    print(f"contact set; it is sent as the User-Agent of filing fetches to {filings.SEC_HOST} only")


def _series(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    now = datetime.now(UTC)
    if args.series_action == "list":
        for one in market.series(db):
            print(f"{one.id}  {one.short}  {one.unit}  {one.title}  ({one.source})")
        return
    if args.series_action == "add":
        market.checked_id(args.id)  # a bad id is refused first, in its own words
        if not args.short and ":" in args.id:
            raise StoreError(f"--short is needed for {args.id} (at most 20 characters)")
        short = args.short or args.id.upper()
        source = args.source if args.source is not None else market.publisher(args.id)
        market.add_series(db, market.Series(args.id, args.title, short, args.unit, source), now)
        said = f"series {args.id.strip().upper()} added"
    else:
        market.remove_series(db, args.id)
        said = f"series {args.id.strip().upper()} removed"
    print(f"{said}; the market post reads {len(market.series(db))} series")


def _post(db: sqlite3.Connection) -> None:
    outcome = market.post_now(db, datetime.now(UTC), FETCH)
    if not outcome.ok:  # no series read, or the attempt failed: exit 2 with one sentence
        raise StoreError(f"no post: {outcome.reason}")
    if outcome.story_id is None:
        print(f"no post: {outcome.reason}")
        return
    title = db.execute("SELECT title FROM stories WHERE id=?", (outcome.story_id,)).fetchone()
    print(f"posted story {outcome.story_id}: {title['title']}")
    missing = [
        row.series.short for row in market.post_rows(db, outcome.story_id) if row.latest is None
    ]
    if missing:
        print("series not read: " + ", ".join(missing))


def _market(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.action == "propose":
        made = market.propose(db, args.by)
        count = len(market.series(db))
        print(
            f"market source {made} proposed with {count} series;"
            f" approve it with: signal sources approve {made}"
        )
    elif args.action == "hour":
        market.set_hour(db, args.hour, datetime.now(UTC))
        print(f"the market post is made from {args.hour:02d}:00 UTC")
    elif args.action == "post":
        _post(db)
    else:
        _series(db, args)


def run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    """One `issuers`, `filings` or `market` command."""
    if args.command == "issuers":
        _issuers(db, args)
    elif args.command == "filings":
        _filings(db, args)
    else:
        _market(db, args)
