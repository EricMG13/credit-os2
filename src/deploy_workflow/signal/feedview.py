"""Read side of Signal: feed pages, search, new-story counts and saves.

What a read delivers is a ``Reading``: the source kinds whose stories it holds, and whether For you
also holds the stories of followed issuers and the market posts. ``EVERY`` (the JSON feed routes,
the snapshot's format 2) holds every kind; ``FORMAT_1`` (the snapshot the current React reader
reads) holds the four feed kinds and keeps For you to followed topics and the viewer's groups.
A view of the stories of one issuer is ``issuer:<id>``, as one of a topic is ``topic:<id>``."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import NotRequired, TypedDict, Unpack

from deploy_workflow.intel import windows
from deploy_workflow.intel.email_parsers import MARKETS
from deploy_workflow.signal.store import (
    FILING,
    KINDS,
    MARKET,
    SOURCE_KINDS,
    VENDOR_EMAIL,
    _utc_text,
    _write_transaction,
    fts_phrase,
    kind_condition,
)

PAGE = 30
MAX_QUERY = 100


class ViewError(ValueError):
    """An unknown view, kind, topic or story, or a malformed cursor."""


@dataclass(frozen=True)
class Card:
    id: int
    title: str
    link: str
    summary: str
    source: str
    kind: str
    published_at: str
    other_sources: int
    saved: bool
    topics: tuple[str, ...]  # its topics' names, one per spelling, followed first (_fold_topics)
    category: str | None = None  # the feed's own category term (a filing's form type)
    source_id: int = 0
    display_only_url: str | None = None
    shared_excerpt_permitted: bool = True
    ai_permitted: bool = True


# A literal, so no SQL is built from a value (bandit B608); a test keeps it equal to VENDOR_EMAIL.
_PAUSED_VENDOR = (
    "s.source_id NOT IN (SELECT id FROM sources"
    " WHERE kind = 'vendor_email' AND state <> 'approved')"
)


@dataclass(frozen=True)
class Reading:
    """Which stories a read delivers (see the module docstring)."""

    kinds: tuple[str, ...] = SOURCE_KINDS
    issuers: bool = True  # For you holds followed issuers' stories and the market posts
    # Whether a vendor-email source that is not approved exists: None until `resolve` has asked
    # the store (the condition then keeps the exclusion, the safe side).
    paused: bool | None = None

    def resolve(self, db: sqlite3.Connection) -> Reading:
        """This reading with `paused` read from `db` (one indexed look), so that a store with no
        paused vendor source gets the plain kind condition and no sub-select per story."""
        if self.paused is not None:
            return self
        found = db.execute(
            "SELECT EXISTS(SELECT 1 FROM sources WHERE kind = ? AND state <> 'approved')",
            (VENDOR_EMAIL,),
        ).fetchone()[0]
        return replace(self, paused=bool(found))

    @property
    def condition(self) -> str | None:
        """The SQL condition a story row `s` meets when it is delivered: of a kind the reading
        delivers, and (while one exists, see `resolve`) not of a vendor-email source that is not
        approved (pausing one is a downward visibility change, the same rule `_filter_clauses`
        applies to the feed). None when every story is delivered."""
        kinds = kind_condition(self.kinds)
        if self.paused is False:
            return kinds
        return _both(kinds, _PAUSED_VENDOR)


EVERY = Reading()
FORMAT_1 = Reading(KINDS, issuers=False)


@dataclass(frozen=True)
class Page:
    cards: tuple[Card, ...]
    next_before: str | None
    newest: int  # highest story id in the whole store when the page was read; 0 if empty
    total_matching: int | None = None
    truncated: bool | None = None
    lanes_status: dict[str, str] | None = None


class Filters(TypedDict):
    """Optional keyword arguments of `feed`."""

    kind: NotRequired[str | None]
    query: NotRequired[str]
    before: NotRequired[str | None]
    window: NotRequired[str | None]
    date_from: NotRequired[str | None]
    date_to: NotRequired[str | None]
    market: NotRequired[str | None]
    now: NotRequired[datetime | None]


_WINDOW_PRESETS = frozenset({"1W", "1M", "3M", "6M", "YTD", "1Y"})
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_NORM_PUB = "replace(s.published_at, 'Z', '+00:00')"


_FOLLOWED = (
    "EXISTS(SELECT 1 FROM topic_stories ts JOIN topic_follows f ON f.topic_id = ts.topic_id"
    " WHERE ts.story_id = s.id AND f.user_name = ?)"
)
# For you (spec 5.6): stories in the user's followed topics or shared in a group they belong to;
# with a Reading's `issuers`, also those of followed issuers and the market posts.
_SHARED_IN = (
    "EXISTS(SELECT 1 FROM threads t JOIN group_members m"
    " ON m.group_id = t.group_id WHERE t.story_id = s.id AND m.user_name = ?)"
)
_ISSUER_FOLLOWED = (
    "EXISTS(SELECT 1 FROM issuer_stories l JOIN issuer_follows g ON g.issuer_id = l.issuer_id"
    " WHERE l.story_id = s.id AND g.user_name = ?)"
)
_MARKET_POST = f"s.source_id IN (SELECT id FROM sources WHERE kind = '{MARKET}')"
_FOR_YOU_1 = f"({_FOLLOWED} OR {_SHARED_IN})"
_FOR_YOU = f"({_FOLLOWED} OR {_SHARED_IN} OR {_ISSUER_FOLLOWED} OR {_MARKET_POST})"
_SAVED = "EXISTS(SELECT 1 FROM saves v WHERE v.story_id = s.id AND v.user_name = ?)"
_IN_TOPIC = "EXISTS(SELECT 1 FROM topic_stories ts WHERE ts.story_id = s.id AND ts.topic_id = ?)"
_IN_ISSUER = "EXISTS(SELECT 1 FROM issuer_stories l WHERE l.story_id = s.id AND l.issuer_id = ?)"


MAX_ID = 2**63 - 1


def _id(number: str, what: str) -> int:
    """A decimal id that SQLite can hold, else ViewError."""
    if (
        not number.isascii()
        or not number.isdecimal()
        or len(number) > len(str(MAX_ID))  # before int(): a huge digit string raises ValueError
        or int(number) > MAX_ID
    ):
        raise ViewError(f"invalid {what} {number!r}")
    return int(number)


def _instant(text: str, what: str) -> str:
    """The stored UTC text of a zoned ISO time, else ViewError."""
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ViewError(f"malformed {what} {text!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ViewError(f"{what} {text!r} has no time zone")
    try:
        return _utc_text(parsed)
    except OverflowError as exc:  # a year-1 or year-9999 time with an offset leaves the UTC range
        raise ViewError(f"{what} {text!r} is out of range") from exc


def _after(after: object) -> int:
    """A story id cursor: an int from 0 to MAX_ID, else ViewError."""
    if isinstance(after, bool) or not isinstance(after, int) or not 0 <= after <= MAX_ID:
        raise ViewError(f"invalid after {after!r}")
    return after


@contextmanager
def read_transaction(db: sqlite3.Connection) -> Iterator[None]:
    """One read transaction, so every read inside it sees the same committed state."""
    if db.in_transaction:
        yield
        return
    db.execute("BEGIN")
    try:
        yield
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")


def _newest(db: sqlite3.Connection) -> int:
    return int(db.execute("SELECT COALESCE(MAX(id), 0) FROM stories").fetchone()[0])


_KEYED = {"topic": ("topics", _IN_TOPIC), "issuer": ("issuers", _IN_ISSUER)}


def _view_clause(
    db: sqlite3.Connection, user_name: str, view: str, reading: Reading = EVERY
) -> tuple[str | None, list[object]]:
    """The fixed SQL condition for a validated view, with its parameters."""
    if view == "latest":
        return None, []
    if view == "foryou" and not reading.issuers:
        return _FOR_YOU_1, [user_name, user_name]
    if view == "foryou":
        return _FOR_YOU, [user_name, user_name, user_name]
    if view == "saved":
        return _SAVED, [user_name]
    prefix, _, number = view.partition(":")
    if prefix in _KEYED and number.isascii() and number.isdecimal():
        table, clause = _KEYED[prefix]
        found = _id(number, f"{prefix} id")
        if db.execute(f"SELECT 1 FROM {table} WHERE id=?", (found,)).fetchone() is None:
            raise ViewError(f"no {prefix} with id {found}")
        return clause, [found]
    raise ViewError(f"unknown view {view!r}")


def _both(first: str | None, second: str | None) -> str | None:
    """Two SQL conditions joined by AND (either may be none)."""
    if first is None or second is None:
        return first or second
    return f"{first} AND {second}"


def _cursor(before: str) -> tuple[str, int]:
    stamp, bar, number = before.rpartition("|")
    if not bar:
        raise ViewError(f"malformed cursor {before!r}")
    return _instant(stamp, "cursor time"), _id(number, "cursor id")


def _search_match(query: str) -> str | None:
    terms = query[:MAX_QUERY].split()
    return " ".join(fts_phrase(term) for term in terms) if terms else None


def _fold_topics(rows: list[sqlite3.Row]) -> tuple[str, ...]:
    """The names of a story's topics, one per spelling case-folded: the lowest topic id's
    spelling for every viewer ("telecoms" over a later "TELECOMS"); those the user follows
    (any topic of that spelling) first, then the others, each by its first topic id. `rows` are
    the story's topics by id, each with its `followed` flag."""
    held: dict[str, tuple[bool, int, str]] = {}
    for row in rows:
        key = str(row["name"]).casefold()
        first = held.get(key)
        if first is None:
            held[key] = (bool(row["followed"]), int(row["id"]), str(row["name"]))
        elif row["followed"] and not first[0]:
            held[key] = (True, first[1], first[2])
    ordered = sorted(held.values(), key=lambda one: (not one[0], one[1]))
    return tuple(name for _, _, name in ordered)


def _json_ids(ids: list[int]) -> str:
    """The ids as one JSON array text, bound as a single parameter for `json_each`."""
    return "[" + ",".join(str(int(n)) for n in ids) + "]"


def _topic_names_many(
    db: sqlite3.Connection, story_ids: list[int], user_name: str
) -> dict[int, tuple[str, ...]]:
    """`_fold_topics` of each story's topics, read in one query (the ids bound as one JSON list)."""
    rows_of: dict[int, list[sqlite3.Row]] = {n: [] for n in story_ids}
    for row in db.execute(
        "SELECT ts.story_id, t.id, t.name, f.user_name IS NOT NULL AS followed"
        " FROM topic_stories ts JOIN topics t ON t.id = ts.topic_id"
        " LEFT JOIN topic_follows f ON f.topic_id = t.id AND f.user_name = ?"
        " WHERE ts.story_id IN (SELECT value FROM json_each(?)) ORDER BY t.id",
        [user_name, _json_ids(story_ids)],
    ):
        rows_of[int(row["story_id"])].append(row)
    return {n: _fold_topics(rows) for n, rows in rows_of.items()}


# A card's columns; the one parameter is the user whose saves are read.
_CARD_SELECT = (
    "SELECT s.id, s.title, s.link, s.summary, s.published_at, s.category, s.source_id,"
    " s.display_only_url, src.shared_excerpt_permitted, src.ai_permitted,"
    " src.name AS source,"
    " src.kind AS kind,"
    " (SELECT COUNT(DISTINCT d.duplicate_source_id) FROM story_duplicates d"
    "  WHERE d.story_id = s.id) AS other_sources,"
    " EXISTS(SELECT 1 FROM saves me WHERE me.story_id = s.id AND me.user_name = ?) AS saved"
    " FROM stories s JOIN sources src ON src.id = s.source_id"
)
_CHUNK = 500  # ids per IN list, well under SQLite's variable limit


def _card(row: sqlite3.Row, topics: tuple[str, ...]) -> Card:
    excerpt_ok = bool(row["shared_excerpt_permitted"])
    is_vendor = row["kind"] == VENDOR_EMAIL
    summary = "" if (is_vendor and not excerpt_ok) else row["summary"]
    link = "" if is_vendor else str(row["link"])
    return Card(
        id=row["id"],
        title=row["title"],
        link=link,
        summary=summary,
        source=row["source"],
        kind=row["kind"],
        published_at=row["published_at"],
        other_sources=row["other_sources"],
        saved=bool(row["saved"]),
        topics=topics,
        category=row["category"],
        source_id=int(row["source_id"]),
        display_only_url=row["display_only_url"],
        shared_excerpt_permitted=excerpt_ok,
        ai_permitted=bool(row["ai_permitted"]),
    )


def feed(
    db: sqlite3.Connection,
    user_name: str,
    view: str,
    **filters: Unpack[Filters],
) -> Page:
    """One page of stories, newest first. Raises ViewError for an invalid request."""
    with read_transaction(db):
        return _read_page(db, user_name, view, filters)


def _anchor_date(now: datetime | None) -> date:
    if now is None:
        return datetime.now(UTC).date()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ViewError("now must be timezone-aware")
    return now.astimezone(UTC).date()


def _parse_iso_date(text: str, what: str) -> date:
    if _DATE_RE.fullmatch(text) is None:
        raise ViewError(f"invalid {what} date {text!r}; expected YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ViewError(f"invalid {what} date {text!r}") from exc


def _window_bounds(filters: Filters) -> tuple[str, str] | None:
    window = filters.get("window")
    date_from = filters.get("date_from")
    date_to = filters.get("date_to")
    has_window = window is not None and window != ""
    has_from = date_from is not None and date_from != ""
    has_to = date_to is not None and date_to != ""
    if not (has_window or has_from or has_to):
        return None
    anchor = _anchor_date(filters.get("now"))
    if has_from or has_to:
        if date_from is None or date_from == "" or date_to is None or date_to == "":
            raise ViewError("both from and to dates are required")
        if window not in (None, "", "custom"):
            raise ViewError(f"cannot combine window {window!r} with from/to dates")
        parsed_from = _parse_iso_date(date_from, "from")
        parsed_to = _parse_iso_date(date_to, "to")
        try:
            resolved = windows.resolve_window(
                "custom", anchor, from_date=parsed_from, to_date=parsed_to
            )
        except ValueError as exc:
            raise ViewError(str(exc)) from exc
    else:
        if not isinstance(window, str) or window not in _WINDOW_PRESETS:
            raise ViewError(f"unknown window {window!r}")
        resolved = windows.resolve_window(window, anchor)
    start_utc, next_day_utc = windows.utc_bounds(resolved)
    return start_utc.isoformat(), next_day_utc.isoformat()


def _filter_clauses(
    db: sqlite3.Connection, user_name: str, view: str, filters: Filters
) -> tuple[list[str], list[object], bool]:
    conditions: list[str] = ["src.state = 'approved'"]
    params: list[object] = []
    clause, clause_params = _view_clause(db, user_name, view)
    if clause is not None:
        conditions.append(clause)
        params += clause_params
    kind = filters.get("kind")
    if kind is not None:
        if kind not in SOURCE_KINDS:
            raise ViewError(f"unknown kind {kind!r}")
        conditions.append("src.kind = ?")
        params.append(kind)
    match = _search_match(filters.get("query", ""))
    if match is not None:
        sub = "s.id IN (SELECT rowid FROM stories_fts WHERE stories_fts MATCH ?)"
        v_off = f"(src.kind='{VENDOR_EMAIL}' AND src.shared_excerpt_permitted=0)"
        t = f"(src.kind='{FILING}' OR {v_off})"
        conditions.append(f"((NOT {t} AND {sub}) OR ({t} AND {sub}))")
        params += [match, f"{{title}} : ({match})"]
    bounds = _window_bounds(filters)
    if bounds is not None:
        conditions.append(f"({_NORM_PUB} >= ? AND {_NORM_PUB} < ?)")
        params += [bounds[0], bounds[1]]
    market = filters.get("market")
    has_market = market is not None and market != ""
    if has_market:
        if market not in MARKETS:
            raise ViewError(f"unknown market {market!r}")
        conditions.append("s.id IN (SELECT story_id FROM story_markets WHERE market = ?)")
        params.append(market)
    return conditions, params, (bounds is not None or has_market)


_COUNT_SELECT = "SELECT COUNT(*) FROM stories s JOIN sources src ON src.id = s.source_id"


def _count_matching(db: sqlite3.Connection, conditions: list[str], params: list[object]) -> int:
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return int(db.execute(_COUNT_SELECT + where, params).fetchone()[0])


def issuer_story_count(db: sqlite3.Connection, issuer_id: int, condition: str | None) -> int:
    """How many stories an issuer holds that meet `condition` (over a story row `s`; None: all)."""
    conditions = ["s.id IN (SELECT story_id FROM issuer_stories WHERE issuer_id = ?)"]
    if condition is not None:
        conditions.append(condition)
    return _count_matching(db, conditions, [issuer_id])


def _lanes_status(db: sqlite3.Connection) -> dict[str, str]:
    has_vendor = bool(
        db.execute(
            "SELECT EXISTS(SELECT 1 FROM stories s JOIN sources src ON src.id = s.source_id"
            " WHERE src.kind = ? AND src.state = 'approved')",
            (VENDOR_EMAIL,),
        ).fetchone()[0]
    )
    return {
        "archive": "searched",
        "vendor_email": "active" if has_vendor else "empty",
    }


def _read_page(db: sqlite3.Connection, user_name: str, view: str, filters: Filters) -> Page:
    conditions, params, is_filtered = _filter_clauses(db, user_name, view, filters)
    total_matching = _count_matching(db, conditions, params) if is_filtered else None
    before = filters.get("before")
    if before is not None:
        stamp, story_id = _cursor(before)
        conditions.append("(s.published_at, s.id) < (?, ?)")
        params += [stamp, story_id]
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    rows = db.execute(
        _CARD_SELECT + where + " ORDER BY s.published_at DESC, s.id DESC LIMIT ?",
        [user_name, *params, PAGE + 1],
    ).fetchall()
    names = _topic_names_many(db, [int(row["id"]) for row in rows[:PAGE]], user_name)
    cards = tuple(_card(row, names[int(row["id"])]) for row in rows[:PAGE])
    more = len(rows) > PAGE
    last = cards[-1] if more else None
    lanes = _lanes_status(db) if is_filtered else None
    truncated = more if is_filtered else None
    return Page(
        cards,
        f"{last.published_at}|{last.id}" if last else None,
        _newest(db),
        total_matching=total_matching,
        truncated=truncated,
        lanes_status=lanes,
    )


# The story ids of a view, read from the rows that put a story in it; the parameters are the
# view's own (`_view_clause`). Latest has none: every story is in it. For you is not read from one
# query: it is the newest of its followed topics' views and of the stories shared in the viewer's
# groups (and, with a Reading's `issuers`, of its followed issuers' views and the market posts:
# `_for_you`).
_MEMBERS = {
    "topic": "SELECT story_id FROM topic_stories WHERE topic_id = ?",
    "issuer": "SELECT story_id FROM issuer_stories WHERE issuer_id = ?",
    "saved": "SELECT story_id FROM saves WHERE user_name = ?",
    "foryou": (
        "SELECT ts.story_id FROM topic_stories ts JOIN topic_follows f"
        " ON f.topic_id = ts.topic_id AND f.user_name = ?"
        " UNION SELECT t.story_id FROM threads t JOIN group_members m"
        " ON m.group_id = t.group_id AND m.user_name = ? WHERE t.story_id IS NOT NULL"
    ),
}
_FOR_YOU_MORE = (
    " UNION SELECT l.story_id FROM issuer_stories l JOIN issuer_follows g"
    " ON g.issuer_id = l.issuer_id AND g.user_name = ?"
    " UNION SELECT id FROM stories WHERE source_id IN"
    f" (SELECT id FROM sources WHERE kind = '{MARKET}')"
)
# A view with more members than this is never read from them (it would sort them all); it is read
# from the newest WINDOW stories instead, so its work does not grow with the store. When the window
# holds fewer of its members than asked for, the rest are read from its own member rows, the
# highest story ids first (from the rows' index, a few times the limit), and shown in the feed's
# order after the window's: exact when story ids follow publication order among those members, as
# a feed's ingest gives them; otherwise the older part is the newest the store added.
MEMBERS_READ = 10_000
WINDOW = 20_000
WALK_FACTOR = 4


@dataclass(frozen=True)
class _Members:
    """A view's member rows (`sql` with its `params`) and the delivered stories' condition."""

    sql: str
    params: list[object]
    condition: str | None


def _members_sql(kind: str, reading: Reading) -> str | None:
    found = _MEMBERS.get(kind)
    if found is not None and kind == "foryou" and reading.issuers:
        return found + _FOR_YOU_MORE
    return found


def view_ids(
    db: sqlite3.Connection, user_name: str, view: str, limit: int, reading: Reading = EVERY
) -> list[int]:
    """The ids of the newest `limit` stories in the view that `reading` delivers, newest first
    (the feed's own order).

    Two ways to read them: walk the stories newest first until `limit` are in the view, or read
    the view's members and sort them (about members steps). A view with few members against the
    store is read from its members. Any other view is walked, but at most WALK_FACTOR times the
    steps an evenly spread view would take (`limit` * stories / members); a walk that finds fewer
    than `limit` in that many (the members are old: a topic whose keyword left the news) reads the
    members instead, as long as they are at most MEMBERS_READ. A view of more members is walked
    over the newest WINDOW stories; when that finds fewer than `limit`, the others are the newest
    of its member rows by story id (`_with_older`). Up to those bounds the ids and their order are
    those of the full walk (the older part of a big view: when ids follow publication order), and
    the work is at most a few times MEMBERS_READ or WINDOW. It opens no transaction: a caller
    reading several views holds one (`read_transaction`)."""
    reading = reading.resolve(db)
    clause, params = _view_clause(db, user_name, view, reading)
    kind = view.partition(":")[0]
    sql = _members_sql(kind, reading)
    if sql is None:  # Latest: every story is in it
        return _walk(db, reading.condition, [], limit, None)
    if kind == "foryou":
        return _for_you(db, user_name, limit, reading)
    members = _Members(sql, params, reading.condition)
    within = _both(clause, reading.condition)
    held = _held(db, members)
    if held > MEMBERS_READ:
        found = _walk(db, within, params, limit, WINDOW)
        return found if len(found) == limit else _with_older(db, members, found, limit)
    total = db.execute("SELECT COALESCE(MAX(id), 0) FROM stories").fetchone()[0]
    if held <= limit or held * held <= limit * total:
        return _from_members(db, members, limit)
    steps = WALK_FACTOR * limit * total // held + limit
    found = _walk(db, within, params, limit, steps)
    return found if len(found) == limit else _from_members(db, members, limit)


def _with_older(
    db: sqlite3.Connection, members: _Members, found: list[int], limit: int
) -> list[int]:
    """A big view whose window held only `found` (every member in it, newest first): those, then
    the newest of its other member rows by story id, in the feed's order, up to `limit` in all.
    The rows are read from their index, at most WALK_FACTOR * limit + len(found) of them."""
    rows = db.execute(
        f"{members.sql} ORDER BY story_id DESC LIMIT ?",
        [*members.params, WALK_FACTOR * limit + len(found)],
    ).fetchall()
    older = {int(row[0]) for row in rows} - set(found)
    return found + _newest_of(db, older, limit - len(found), members.condition)


def _held(db: sqlite3.Connection, members: _Members) -> int:
    """How many members the view has, counted no further than MEMBERS_READ + 1."""
    sql = f"SELECT COUNT(*) FROM (SELECT 1 FROM ({members.sql}) LIMIT ?)"
    return int(db.execute(sql, [*members.params, MEMBERS_READ + 1]).fetchone()[0])


def _shared(condition: str | None) -> str:
    """The stories shared into the groups the viewer is a member of, newest first."""
    where = "" if condition is None else f" WHERE {condition}"
    return (
        "SELECT s.id FROM threads t JOIN group_members m"
        " ON m.group_id = t.group_id AND m.user_name = ?"
        f" JOIN stories s ON s.id = t.story_id{where} GROUP BY s.id"
        " ORDER BY s.published_at DESC, s.id DESC LIMIT ?"
    )


def _market_posts(db: sqlite3.Connection, limit: int) -> set[int]:
    """The newest `limit` market posts of each market source, from its stories' index."""
    found: set[int] = set()
    for row in db.execute("SELECT id FROM sources WHERE kind=?", (MARKET,)).fetchall():
        posts = db.execute(
            "SELECT id FROM stories WHERE source_id=? ORDER BY published_at DESC, id DESC LIMIT ?",
            (row["id"], limit),
        )
        found.update(int(post[0]) for post in posts)
    return found


def _for_you(db: sqlite3.Connection, user_name: str, limit: int, reading: Reading) -> list[int]:
    """The newest `limit` of the viewer's followed topics' views and of the stories shared in
    their groups (with `reading.issuers`, also of their followed issuers' views and the market
    posts): the newest of the whole is among the newest of each part."""
    found = {int(row[0]) for row in db.execute(_shared(reading.condition), (user_name, limit))}
    follows = [("topic", "SELECT topic_id FROM topic_follows WHERE user_name=?")]
    if reading.issuers:
        follows.append(("issuer", "SELECT issuer_id FROM issuer_follows WHERE user_name=?"))
        found |= _market_posts(db, limit)
    for prefix, sql in follows:
        for row in db.execute(sql, (user_name,)).fetchall():
            found.update(view_ids(db, user_name, f"{prefix}:{row[0]}", limit, reading))
    return _newest_of(db, found, limit, reading.condition)


def _newest_of(
    db: sqlite3.Connection, ids: set[int], limit: int, condition: str | None = None
) -> list[int]:
    """The newest `limit` of the stories `ids` that meet `condition`, newest first (published
    time, then id)."""
    stamped: list[tuple[str, int]] = []
    listed = sorted(ids)
    also = "" if condition is None else f" AND {condition}"
    for start in range(0, len(listed), _CHUNK):
        part = listed[start : start + _CHUNK]
        rows = db.execute(
            "SELECT s.published_at, s.id FROM stories s WHERE s.id IN ("
            + ", ".join("?" * len(part))
            + f"){also}",
            part,
        ).fetchall()
        stamped += [(row[0], int(row[1])) for row in rows]
    return [story_id for _, story_id in sorted(stamped, reverse=True)[:limit]]


def _from_members(db: sqlite3.Connection, members: _Members, limit: int) -> list[int]:
    where = "" if members.condition is None else f" WHERE {members.condition}"
    rows = db.execute(
        f"SELECT s.id FROM ({members.sql}) d CROSS JOIN stories s ON s.id = d.story_id{where}"
        " ORDER BY s.published_at DESC, s.id DESC LIMIT ?",
        [*members.params, limit],
    ).fetchall()
    return [int(row["id"]) for row in rows]


def _walk(
    db: sqlite3.Connection,
    clause: str | None,
    params: list[object],
    limit: int,
    steps: int | None,
) -> list[int]:
    """The newest `limit` stories meeting `clause` among the newest `steps` stories (all: None)."""
    source = (
        "stories"
        if steps is None
        else ("(SELECT * FROM stories ORDER BY published_at DESC, id DESC LIMIT ?)")
    )
    where = " WHERE " + clause if clause is not None else ""
    rows = db.execute(
        f"SELECT s.id FROM {source} s{where} ORDER BY s.published_at DESC, s.id DESC LIMIT ?",
        [*([] if steps is None else [steps]), *params, limit],
    ).fetchall()
    return [int(row["id"]) for row in rows]


def cards(db: sqlite3.Connection, user_name: str, ids: list[int]) -> dict[int, Card]:
    """The card of each listed story that exists, by id; `saved` is `user_name`'s."""
    found: dict[int, Card] = {}
    for start in range(0, len(ids), _CHUNK):
        part = ids[start : start + _CHUNK]
        marks = ", ".join("?" * len(part))
        rows = db.execute(
            _CARD_SELECT + " WHERE s.id IN (" + marks + ")", [user_name, *part]
        ).fetchall()
        names = _topic_names_many(db, [int(row["id"]) for row in rows], user_name)
        found.update((int(row["id"]), _card(row, names[int(row["id"])])) for row in rows)
    return found


def other_sources_many(
    db: sqlite3.Connection, story_ids: list[int], reading: Reading = EVERY
) -> dict[int, tuple[tuple[int, str], ...]]:
    """The other sources each story (of `story_ids`) was folded from, as (id, name), in the order
    they were first seen; only sources of the kinds `reading` delivers (format 1 names no filing
    or market source). A story with none is absent. One query, the ids bound as one JSON list."""
    kept = kind_condition(reading.kinds, "d.duplicate_source_id")
    found: dict[int, list[tuple[int, str]]] = {}
    for row in db.execute(
        "SELECT d.story_id, src.id, src.name FROM story_duplicates d"
        " JOIN sources src ON src.id = d.duplicate_source_id"
        " WHERE d.story_id IN (SELECT value FROM json_each(?))"
        f"{'' if kept is None else ' AND ' + kept}"
        " GROUP BY d.story_id, d.duplicate_source_id"
        " ORDER BY d.story_id, MIN(d.seen_at), d.duplicate_source_id",
        (_json_ids(story_ids),),
    ):
        found.setdefault(int(row["story_id"]), []).append((int(row["id"]), str(row["name"])))
    return {n: tuple(rows) for n, rows in found.items()}


def new_count(
    db: sqlite3.Connection, user_name: str, view: str, after: int, reading: Reading = EVERY
) -> int:
    """Stories in the view that `reading` delivers with an id above `after`, the `newest` of an
    earlier page; counted over the view's members where it has them (each names a stored story
    once), so the count never walks the whole store."""
    floor = _after(after)
    reading = reading.resolve(db)
    clause, params = _view_clause(db, user_name, view, reading)
    members = _members_sql(view.partition(":")[0], reading)
    condition = reading.condition
    if members is not None:
        kept = (
            ""
            if condition is None
            else f" AND EXISTS(SELECT 1 FROM stories s WHERE s.id = d.story_id AND {condition})"
        )
        sql = f"SELECT COUNT(*) FROM ({members}) d WHERE d.story_id > ?{kept}"
        return int(db.execute(sql, [*params, floor]).fetchone()[0])
    within = _both(clause, condition)
    where = " AND " + within if within is not None else ""
    row = db.execute(
        "SELECT COUNT(*) FROM stories s WHERE s.id > ?" + where, [floor, *params]
    ).fetchone()
    return int(row[0])


def _require_story(db: sqlite3.Connection, story_id: int) -> None:
    if db.execute("SELECT 1 FROM stories WHERE id=?", (story_id,)).fetchone() is None:
        raise ViewError(f"no story with id {story_id}")


def save(db: sqlite3.Connection, user_name: str, story_id: int) -> None:
    with _write_transaction(db):
        _require_story(db, story_id)
        db.execute(
            "INSERT OR IGNORE INTO saves(user_name, story_id, saved_at) VALUES(?, ?, ?)",
            (user_name, story_id, _utc_text(datetime.now().astimezone())),
        )


def unsave(db: sqlite3.Connection, user_name: str, story_id: int) -> None:
    with _write_transaction(db):
        _require_story(db, story_id)
        db.execute("DELETE FROM saves WHERE user_name=? AND story_id=?", (user_name, story_id))
