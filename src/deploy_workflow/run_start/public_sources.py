"""SEC filings fetched into a submission before Submit, as source files.

Ruling: ``docs/rulings/2026-11-30-public-filings-at-run-start.md``. An Analyst or Admin finds a
registrant (``search``), lists its filings up to the run's as-of date (``filings_of``), lists one
filing's documents (``documents``) and fetches one document into the submission (``fetch_into``).
A fetched file is stored through ``submissions.add_file``, so the uploads' name rules, limits,
reading and digest apply to it unchanged; nothing here starts a run or calls a model.

Rules:
- Only ``www.sec.gov`` and ``data.sec.gov`` are reached. Every address is built here from a
  registrant number (1 to 10 digits), a filing number (``0001590895-26-000010``) and a document
  name the filing's own index lists; the browser never sends an address. Each fetch is Signal's
  (``signal.fetch.fetch_document``): https only, public addresses only, the connection pinned to
  the checked address, and a redirect to any other host refused before it is looked up.
- The SEC asks every automated client to say who is asking. The contact is the one the owner set
  for Signal (``signal filings contact``), sent to the SEC host only; with none set nothing is
  fetched. Every request takes Signal's one-per-second slot (``filings.claim_slot``), shared with
  Signal's own filing fetches across processes. So the feature exists only where Signal is hosted
  (the live application): elsewhere the service holds no ``Desk`` and ``status`` says why.
- A filing filed after the as-of date is neither listed nor fetched.
- The company list, a registrant's filing list and a filing's index are kept for
  ``CACHE_SECONDS`` (at most ``CACHE_ENTRIES`` and ``CACHE_BYTES``), so choosing filings does not
  ask the SEC again. A desk makes at most ``SLOTS`` SEC requests at once and refuses the next. A
  document is fetched each time it is asked for.
- A fetched file's origin (``public_origin.Origin``) is recorded beside the submission's files
  (``MANIFEST``) and, at Submit, kept for the run (``kept_for_run``). An origin is shown only
  while the stored file still has the fetched bytes.

Default selection (ruling, rule 6): the latest annual report filed by the as-of date, each
quarterly report filed after it, and each 8-K with item 2.02 (results) filed after it. For such
an 8-K the file wanted is its earnings release, the filing's EX-99.1 exhibit (``release``).
Debt documents (rule 7) are a filing's EX-4 and EX-10 exhibits (``debt``); the filings that may
carry them are marked ``agreements``: annual and quarterly reports, and 8-Ks with item 1.01 or
2.03. Older agreements a report only cites are found by listing the older filing's documents.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import logging
import os
import re
import shutil
import socket
import sqlite3
import threading
import time
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any, Self
from urllib.parse import urlsplit

from deploy_workflow import public_origin
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.public_origin import Origin
from deploy_workflow.research.webfetch import ConnectionLike, ConnectionTarget
from deploy_workflow.run_start import submissions
from deploy_workflow.run_start.submissions import Refused
from deploy_workflow.signal import fetch, filings, store

__all__ = [
    "Desk",
    "Wiring",
    "documents",
    "fetch_document",
    "fetch_into",
    "filings_of",
    "kept_for_run",
    "listed",
    "origin_of",
    "record",
    "search",
    "status",
    "stored_name",
]

log = logging.getLogger(__name__)

SEC_WWW = "www.sec.gov"
SEC_DATA = "data.sec.gov"
TICKERS_URL = f"https://{SEC_WWW}/files/company_tickers.json"
SUBMISSIONS_URL = f"https://{SEC_DATA}/submissions/CIK{{cik}}.json"
ARCHIVE_URL = f"https://{SEC_WWW}/Archives/edgar/data/{{cik}}/{{folder}}"
USER_AGENT = "Mozilla/5.0 (compatible; credit-os-public-filings/1.0)"
LIST_BYTES = 8 * 1024 * 1024
INDEX_BYTES = 2 * 1024 * 1024
DOCUMENT_BYTES = submissions.MAX_FILE
LIST_SECONDS = 30
DOCUMENT_SECONDS = 120
CACHE_SECONDS = 600.0
CACHE_ENTRIES = 64
CACHE_BYTES = 64 * 1024 * 1024  # what the cache holds at most, all entries together
SLOTS = 3  # SEC requests one desk makes at once; another is refused, never queued
MAX_MATCHES = 20
MAX_ROWS = 120
MANIFEST = public_origin.SUBMISSION_FILE
PREFIX = "SEC"  # stored names: SEC <form> <filed> [<type> ]<document>, no folder
ANNUAL = frozenset({"10-K", "10-KT", "20-F", "40-F"})
QUARTERLY = frozenset({"10-Q"})
CURRENT = frozenset({"8-K", "6-K"})
LISTED = (
    ANNUAL | QUARTERLY | CURRENT | frozenset(f"{form}/A" for form in ANNUAL | QUARTERLY | CURRENT)
)
RESULTS_ITEM = "2.02"
AGREEMENT_ITEMS = frozenset({"1.01", "2.03"})
RELEASE_TYPE = "EX-99.1"
DEBT_PREFIXES = ("EX-4", "EX-10")
_HTML = frozenset({"text/html", "application/xhtml+xml"})
MEDIA_BY_SUFFIX: Mapping[str, frozenset[str]] = {
    ".htm": _HTML,
    ".html": _HTML,
    ".txt": frozenset({"text/plain"}),
    ".pdf": frozenset({"application/pdf"}),
}
_JSON = frozenset({"application/json"})

NOT_HOSTED = (
    "Filings are fetched from the SEC only in the live application, where Signal runs. "
    "Upload the files instead."
)
NO_CONTACT = (
    "Filings are not fetched: the SEC asks every automated client to say who is asking, and the "
    "owner has not set that contact (signal filings contact). Upload the files instead."
)
NO_STORE = "Filings are not fetched: Signal's store could not be opened. Upload the files instead."
BUSY = "Other filings are being fetched from the SEC right now. Try again in a moment."
AVAILABLE = filings.WITH_CONTACT

_CIK = re.compile(r"[0-9]{1,10}")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
_DOCUMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,150}")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TYPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .()-]{0,39}")  # EX-99.1, 10-K, EX-101.SCH
_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9 /.-]{0,19}")
_ITEM = re.compile(r"[0-9]{1,2}\.[0-9]{2}")
INDEX_TABLE = "Document Format Files"  # the summary of the index page's documents table
_TEXT_LIMIT = 200
_MANIFEST_LOCK = threading.Lock()
# The drafts a carry is running onto (``carrying``). Read and written under ``_MANIFEST_LOCK``.
_CARRYING: set[str] = set()
_CARRY_READ: dict[str, list[public_origin.Record]] = {}  # a running carry's one strict read


def _system_clock() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Wiring:
    """What a fetch runs on; the defaults are the production values. Tests give a connector, a
    resolver, the fetch clock, the pacing's clock and wait, and the time a record is stamped
    with."""

    connect: Callable[[ConnectionTarget], ConnectionLike] | None = None  # None: the pinned one
    resolve: Callable[[str], Iterable[str]] | None = None  # None: the system's
    clock: Callable[[], float] = time.monotonic
    pace: filings.Pace = field(default_factory=filings.Pace)
    now: Callable[[], datetime] = _system_clock


class Desk:
    """What the live application holds for public filings: the shared root (Signal's store under
    it holds the contact and the pacing slot), the wiring, and the short-lived cache."""

    def __init__(self, root: Path, wiring: Wiring | None = None) -> None:
        self.root = root
        self.wiring = wiring or Wiring()
        self._cache: dict[str, tuple[float, bytes]] = {}
        self._lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(SLOTS)

    def cached(self, url: str) -> bytes | None:
        with self._lock:
            held = self._cache.get(url)
            if held is None or self.wiring.clock() - held[0] > CACHE_SECONDS:
                return None
            return held[1]

    def keep(self, url: str, body: bytes) -> None:
        """Keep ``body``, dropping the oldest entries past ``CACHE_ENTRIES`` or ``CACHE_BYTES``."""
        if len(body) > CACHE_BYTES:
            return
        with self._lock:
            self._cache[url] = (self.wiring.clock(), body)
            while (
                len(self._cache) > CACHE_ENTRIES
                or sum(len(held) for _, held in self._cache.values()) > CACHE_BYTES
            ):
                oldest = min(self._cache, key=lambda key: self._cache[key][0])
                del self._cache[oldest]

    def report_store_error(self, action: str, error: Exception) -> None:
        """The Start run diagnostic when Signal cannot provide contact or pacing."""
        log.warning("public filings: Signal's store could not be %s (%s)", action, error)


@dataclass(frozen=True)
class _Kind:
    """One kind of SEC request: the word its refusals use, its limits and the media it takes."""

    what: str
    accept: str
    max_bytes: int
    seconds: int
    media: frozenset[str]
    cached: bool = True
    exact: bool = False  # the answer must come from the address asked, not a redirect's


_COMPANIES = _Kind("SEC company list", "application/json", LIST_BYTES, LIST_SECONDS, _JSON)
_FILINGS = _Kind("SEC filing list", "application/json", LIST_BYTES, LIST_SECONDS, _JSON)
_INDEX = _Kind("SEC filing index", "text/html", INDEX_BYTES, LIST_SECONDS, _HTML)


@dataclass(frozen=True)
class Filing:
    """One row of a registrant's filing list."""

    accession: str
    form: str
    filed: str
    period: str
    items: tuple[str, ...]
    document: str  # the primary document; "" when it is not a plain file name
    description: str


@dataclass(frozen=True)
class Document:
    """One row of a filing's index: a document and its type in the filing."""

    document: str
    type: str
    description: str
    size: int | None


@dataclass(frozen=True)
class Ask:
    """What the browser asks to fetch: never an address."""

    cik: str
    accession: str
    document: str
    as_of: date


@dataclass(frozen=True)
class Fetched:
    cik: str
    filing: Filing
    row: Document
    url: str
    body: bytes


def _plain(text: object, limit: int = _TEXT_LIMIT) -> str:
    """Server text as one printable line of at most ``limit`` characters."""
    shown = " ".join(str(text).split())
    return "".join(ch for ch in shown if ch.isprintable())[:limit]


def _ten(cik: str) -> str:
    """A registrant number as the SEC writes it in its addresses: ten digits."""
    if not isinstance(cik, str) or not _CIK.fullmatch(cik.strip()):
        raise Refused("a registrant number is 1 to 10 digits")
    return f"{int(cik.strip()):010d}"


def _accession(text: str) -> str:
    if not isinstance(text, str) or not _ACCESSION.fullmatch(text):
        raise Refused("a filing number has the form 0001590895-26-000010")
    return text


def _media(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def _contact(desk: Desk) -> str:
    """The owner's SEC contact, taking the next pacing slot; ``Refused`` when there is none."""
    try:
        db = store.open_db(desk.root)
    except (OSError, sqlite3.Error, store.StoreError) as error:
        desk.report_store_error("opened", error)
        raise Refused(NO_STORE) from None
    try:
        agent = filings.contact(db)
        if agent is None:
            raise Refused(NO_CONTACT)
        filings.claim_slot(db, desk.wiring.pace)
        return agent
    except sqlite3.Error as error:  # a store Signal holds locked past its wait
        desk.report_store_error("used", error)
        raise Refused(NO_STORE) from None
    finally:
        db.close()


def _system_resolve(host: str) -> Iterable[str]:
    """The system's addresses for ``host``, as Signal's own default resolver gives them."""
    return [str(info[4][0]) for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def _only(host: str, resolve: Callable[[str], Iterable[str]] | None) -> fetch.Resolver:
    """``resolve`` for ``host`` alone: a redirect elsewhere is refused before it is looked up."""
    looked_up = resolve if resolve is not None else _system_resolve

    def only(asked: str) -> Iterable[str]:
        if asked != host:
            raise fetch.FetchRefused(f"a redirect to another host, {_plain(asked, 80)}, is refused")
        return looked_up(asked)

    return only


def _get(desk: Desk, url: str, kind: _Kind) -> bytes:
    """The body of ``url`` (an SEC address built here), checked against ``kind``."""
    if kind.cached and (held := desk.cached(url)) is not None:
        return held
    if not desk.slots.acquire(blocking=False):
        raise Refused(BUSY)
    try:
        body = _fetched(desk, url, kind)
    finally:
        desk.slots.release()
    if kind.cached:
        desk.keep(url, body)
    return body


def _fetched(desk: Desk, url: str, kind: _Kind) -> bytes:
    """``url``'s body from the SEC, in Signal's next slot, under ``kind``'s rules."""
    host = (urlsplit(url).hostname or "").lower()
    agent = _contact(desk)
    rules = fetch.Rules(
        what=kind.what,
        accept=kind.accept,
        user_agent=USER_AGENT,
        total_seconds=kind.seconds,
        max_bytes=kind.max_bytes,
    )
    try:
        got = fetch.fetch_document(
            url,
            rules,
            resolve=_only(host, desk.wiring.resolve),
            wiring=fetch.Wiring(desk.wiring.connect, desk.wiring.clock),
            declared=fetch.Declared(host, agent),
        )
    except fetch.FetchRefused as error:
        raise Refused(f"The {kind.what} could not be fetched: {error}.") from None
    if (urlsplit(got.url).hostname or "").lower() != host or (kind.exact and got.url != url):
        raise Refused(f"The {kind.what} came from another address.")
    sent = _media(got.content_type)
    if sent not in kind.media:
        named = f"'{_plain(sent, 60)}'" if sent else "no content type"
        raise Refused(f"The SEC sent {named} for the {kind.what}.")
    return got.body


def _json(raw: bytes, what: str) -> Any:
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        raise Refused(f"The {what} could not be read.") from None


# --- status and search ----------------------------------------------------------------------


def status(desk: Desk | None) -> dict[str, Any]:
    """Whether filings can be fetched here, and the sentence that says so. Fetches nothing."""
    if desk is None:
        return {"available": False, "message": NOT_HOSTED}
    try:
        db = store.open_db(desk.root)
    except (OSError, sqlite3.Error, store.StoreError) as error:
        log.warning("public filings: Signal's store could not be opened (%s)", error)
        return {"available": False, "message": NO_STORE}
    try:
        held = filings.contact(db)
    finally:
        db.close()
    if held is None:
        return {"available": False, "message": NO_CONTACT}
    return {"available": True, "message": AVAILABLE}


def _companies(doc: object) -> list[tuple[str, str, str]]:
    """(ten-digit CIK, ticker, name) for each well-formed row of the SEC's company list."""
    rows = doc.values() if isinstance(doc, dict) else []
    found = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cik, ticker, name = row.get("cik_str"), row.get("ticker"), row.get("title")
        if type(cik) is int and 0 < cik < 10**10 and isinstance(ticker, str):
            found.append((f"{cik:010d}", _plain(ticker, 20), _plain(name if name else "", 120)))
    return found


def search(desk: Desk, query: object) -> dict[str, Any]:
    """Registrants whose ticker is ``query`` or whose name holds it; a number is a registrant
    number, answered from that registrant's own filing list."""
    text = query.strip() if isinstance(query, str) else ""
    if not 1 <= len(text) <= 100:
        raise Refused("Type a ticker, a company name or a registrant number (CIK).")
    if _CIK.fullmatch(text):
        cik = _ten(text)
        doc = _json(_get(desk, SUBMISSIONS_URL.format(cik=cik), _FILINGS), _FILINGS.what)
        name, tickers = _registrant(doc)
        return {"matches": [{"cik": cik, "ticker": ", ".join(tickers), "name": name}]}
    rows = _companies(_json(_get(desk, TICKERS_URL, _COMPANIES), _COMPANIES.what))
    return {"matches": _matches(rows, text.casefold())}


def _matches(rows: list[tuple[str, str, str]], wanted: str) -> list[dict[str, str]]:
    """Exact tickers first, then names holding the text; one match per registrant, its tickers
    (share classes) joined, at most ``MAX_MATCHES``."""
    exact = [row for row in rows if row[1].casefold() == wanted]
    named = [row for row in rows if row not in exact and wanted in row[2].casefold()]
    tickers: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for cik, ticker, name in [*exact, *named]:
        tickers.setdefault(cik, []).append(ticker)
        names.setdefault(cik, name)
    return [
        {"cik": cik, "ticker": ", ".join(tickers[cik]), "name": names[cik]}
        for cik in list(names)[:MAX_MATCHES]
    ]


# --- a registrant's filings ------------------------------------------------------------------


def _registrant(doc: object) -> tuple[str, list[str]]:
    if not isinstance(doc, dict):
        raise Refused(f"The {_FILINGS.what} could not be read.")
    tickers = doc.get("tickers")
    shown = (
        [_plain(t, 20) for t in tickers if isinstance(t, str)] if isinstance(tickers, list) else []
    )
    return _plain(doc.get("name") or "", 120), shown


def _column(recent: Mapping[str, Any], key: str, length: int) -> list[Any]:
    """One column of the filing list; a column the list does not have is blank."""
    values = recent.get(key)
    return values if isinstance(values, list) and len(values) == length else [""] * length


def _filing(row: Mapping[str, Any]) -> Filing | None:
    accession, form, filed = row["accessionNumber"], row["form"], row["filingDate"]
    if not all(isinstance(value, str) for value in (accession, form, filed)):
        return None
    if not (_ACCESSION.fullmatch(accession) and _FORM.fullmatch(form) and _DAY.fullmatch(filed)):
        return None
    items = row["items"] if isinstance(row["items"], str) else ""
    period, document = row["reportDate"], row["primaryDocument"]
    return Filing(
        accession,
        form,
        filed,
        period if isinstance(period, str) and _DAY.fullmatch(period) else "",
        tuple(item.strip() for item in items.split(",") if _ITEM.fullmatch(item.strip())),
        document if isinstance(document, str) and _DOCUMENT.fullmatch(document) else "",
        _plain(row["primaryDocDescription"] or "", 120),
    )


def _all_filings(doc: object) -> list[Filing]:
    """Every well-formed row of a filing list's recent filings, newest first."""
    listing = doc.get("filings") if isinstance(doc, dict) else None
    recent = listing.get("recent") if isinstance(listing, dict) else None
    numbers = recent.get("accessionNumber") if isinstance(recent, dict) else None
    if not isinstance(recent, dict) or not isinstance(numbers, list):
        raise Refused(f"The {_FILINGS.what} could not be read.")
    keys = (
        "accessionNumber",
        "form",
        "filingDate",
        "reportDate",
        "items",
        "primaryDocument",
        "primaryDocDescription",
    )
    columns = {key: _column(recent, key, len(numbers)) for key in keys}
    rows = [
        _filing({key: columns[key][index] for key in keys})
        for index in range(len(numbers))  # one row per filing number
    ]
    found = [row for row in rows if row is not None]
    return sorted(found, key=lambda row: (row.filed, row.accession), reverse=True)


def _preselected(rows: list[Filing]) -> set[str]:
    """The default selection (ruling, rule 6), among rows already cut at the as-of date: the
    latest annual report, each quarterly report and results 8-K filed after it. A report whose
    document is not a plain file name cannot be fetched whole and is left for the analyst."""
    annual = next((row for row in rows if row.form in ANNUAL), None)
    if annual is None:
        return set()
    after = [row for row in rows if row.filed > annual.filed]
    reports = [annual, *(row for row in after if row.form in QUARTERLY)]
    results = {row.accession for row in after if _is_results(row)}
    return {row.accession for row in reports if row.document} | results


def _is_results(row: Filing) -> bool:
    return row.form == "8-K" and RESULTS_ITEM in row.items


def is_results_filing(row: Filing) -> bool:
    """Whether the row is an earnings release or a periodic results report."""
    return _is_results(row) or row.form in ANNUAL or row.form in QUARTERLY


def _may_hold_agreements(row: Filing) -> bool:
    base = row.form.removesuffix("/A")
    if base in ANNUAL or base in QUARTERLY:
        return True
    return base == "8-K" and bool(AGREEMENT_ITEMS.intersection(row.items))


def _within_rows(rows: list[Filing], chosen: set[str]) -> list[Filing]:
    """The rows listed, newest first: every preselected one, however old, then the newest others
    while there are fewer than ``MAX_ROWS``."""
    others = [row.accession for row in rows if row.accession not in chosen]
    kept = chosen.union(others[: max(0, MAX_ROWS - len(chosen))])
    return [row for row in rows if row.accession in kept]


def _listing(desk: Desk, cik: str) -> tuple[object, list[Filing]]:
    doc = _json(_get(desk, SUBMISSIONS_URL.format(cik=cik), _FILINGS), _FILINGS.what)
    return doc, [row for row in _all_filings(doc) if row.form in LISTED]


def results_filings(desk: Desk, cik: object) -> tuple[Filing, ...]:
    """A registrant's listed results filings, newest first."""
    ten = _ten(cik if isinstance(cik, str) else "")
    _, rows = _listing(desk, ten)
    return tuple(row for row in rows if is_results_filing(row))


def filings_of(desk: Desk, cik: object, as_of: date) -> dict[str, Any]:
    """A registrant's periodic and current reports filed by ``as_of``, newest first, each marked
    as preselected, an earnings release, or a filing that may carry debt documents. ``more``
    counts those not listed; ``kept_older``, sent only when there are any, the preselected ones
    listed from beyond the newest ``MAX_ROWS``."""
    ten = _ten(cik if isinstance(cik, str) else "")
    doc, rows = _listing(desk, ten)
    name, tickers = _registrant(doc)
    shown = [row for row in rows if row.filed <= as_of.isoformat()]
    chosen = _preselected(shown)
    listed = _within_rows(shown, chosen)
    kept_older = len(chosen.difference(row.accession for row in shown[:MAX_ROWS]))
    return {
        "cik": ten,
        "name": name,
        "tickers": tickers,
        "as_of": as_of.isoformat(),
        "later": len(rows) - len(shown),
        "more": len(shown) - len(listed),
        **({"kept_older": kept_older} if kept_older else {}),
        "rows": [
            {
                "accession": row.accession,
                "form": row.form,
                "filed": row.filed,
                "period": row.period,
                "items": list(row.items),
                "document": row.document,
                "description": row.description,
                "release": _is_results(row),
                "agreements": _may_hold_agreements(row),
                "preselected": row.accession in chosen,
            }
            for row in listed
        ],
    }


def _filed_by(desk: Desk, cik: str, accession: str, as_of: date) -> Filing:
    """The listed filing ``accession`` of ``cik``; ``Refused`` when it is not one filed by
    ``as_of``."""
    _, rows = _listing(desk, cik)
    found = next((row for row in rows if row.accession == accession), None)
    if found is None:
        raise Refused("That filing is not among the registrant's listed filings.")
    if found.filed > as_of.isoformat():
        raise Refused(f"That filing was filed on {found.filed}, after the as-of date.")
    return found


# --- a filing's documents --------------------------------------------------------------------


class _IndexTable(HTMLParser):
    """The rows of an index page's documents table (``INDEX_TABLE``), each the text of its cells.
    The standard library's parser reads the page once, so its time grows with the page's size
    and never with the square of it, whatever the page holds."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._depth = 0  # tables open from the documents table inward; 0 outside it
        self._done = False
        self._cells: list[str] | None = None
        self._text: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._done:
            return
        if tag == "table" and (self._depth or dict(attrs).get("summary") == INDEX_TABLE):
            self._depth += 1
        elif self._depth == 1 and tag == "tr":
            self._cells = []
        elif self._depth == 1 and tag == "td" and self._cells is not None:
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if self._done or not self._depth:
            return
        if tag == "table":
            self._depth -= 1
            self._done = self._depth == 0
        elif tag == "td" and self._text is not None and self._cells is not None:
            self._cells.append(" ".join("".join(self._text).split()))
            self._text = None
        elif tag == "tr" and self._cells is not None:
            self.rows.append(self._cells)
            self._cells = None

    def handle_data(self, data: str) -> None:
        if self._text is not None:
            self._text.append(data)


def _index_rows(page: str) -> list[Document]:
    """The documents of an index page's "Document Format Files" table that a run can read."""
    table = _IndexTable()
    table.feed(page)
    table.close()
    rows: list[Document] = []
    for cells in table.rows:
        if len(cells) < 4:
            continue
        name, kind = cells[2].split(" ")[0], cells[3]
        readable = PurePosixPath(name).suffix.lower() in MEDIA_BY_SUFFIX
        if _DOCUMENT.fullmatch(name) and ".." not in name and _TYPE.fullmatch(kind) and readable:
            size = cells[4] if len(cells) > 4 else ""
            described = _plain(cells[1], 120)
            rows.append(Document(name, kind, described, int(size) if size.isdigit() else None))
    return rows


def _index(desk: Desk, cik: str, filing: Filing) -> list[Document]:
    folder = ARCHIVE_URL.format(cik=int(cik), folder=filing.accession.replace("-", ""))
    raw = _get(desk, f"{folder}/{filing.accession}-index.htm", _INDEX)
    found = _index_rows(raw.decode("utf-8", "replace"))
    if not found:
        raise Refused("The SEC filing index lists no document a run can read.")
    return found


def _is_debt(kind: str) -> bool:
    return kind.upper().startswith(DEBT_PREFIXES)


def documents(desk: Desk, cik: object, accession: object, as_of: date) -> dict[str, Any]:
    """The documents of one listed filing, each marked as an earnings release or a debt
    document."""
    ten = _ten(cik if isinstance(cik, str) else "")
    filing = _filed_by(
        desk, ten, _accession(accession if isinstance(accession, str) else ""), as_of
    )
    return {
        "accession": filing.accession,
        "form": filing.form,
        "filed": filing.filed,
        "documents": [
            {
                "document": row.document,
                "type": row.type,
                "description": row.description,
                "size": row.size,
                "release": row.type.upper() == RELEASE_TYPE,
                "debt": _is_debt(row.type),
            }
            for row in _index(desk, ten, filing)
        ],
    }


# --- fetching one document into a submission -------------------------------------------------


def stored_name(filing: Filing, row: Document) -> str:
    """``SEC <form> <filed> [<type> ]<document>``: the prefix and the form keep the files together
    and in order; the document's own name keeps its suffix. A bare file name, never a folder: the
    Evidence page opens and cites a supplied file only by one (``credit_os_chips.is_file_name``)."""
    form = filing.form.replace("/", "-")
    kind = "" if row.type == filing.form else f"{row.type.replace('/', '-')} "
    return f"{PREFIX} {form} {filing.filed} {kind}{row.document}"


def _open_submission(layout: Layout, sid: str) -> Path:
    """The submission's folder, while files may still be added to it."""
    files = submissions.files_folder(layout, sid)
    if files.name != "files":
        raise Refused("this submission has been submitted")
    return files.parent


def fetch_document(desk: Desk, ask: Ask) -> Fetched:
    """Fetch the bytes of a document listed in the requested filing's index."""
    ten = _ten(ask.cik)
    filing = _filed_by(desk, ten, _accession(ask.accession), ask.as_of)
    row = next((item for item in _index(desk, ten, filing) if item.document == ask.document), None)
    if row is None:
        raise Refused("That document is not listed in the filing's index.")
    folder_url = ARCHIVE_URL.format(cik=int(ten), folder=filing.accession.replace("-", ""))
    url = f"{folder_url}/{row.document}"
    media = MEDIA_BY_SUFFIX[PurePosixPath(row.document).suffix.lower()]
    accept = ", ".join(sorted(media))
    kind = _Kind("filing document", accept, DOCUMENT_BYTES, DOCUMENT_SECONDS, media, False, True)
    body = _get(desk, url, kind)
    return Fetched(ten, filing, row, url, body)


def origin_of(desk: Desk, got: Fetched, name: str) -> Origin:
    return Origin(
        name=name,
        sha256=hashlib.sha256(got.body).hexdigest(),
        provider=public_origin.PROVIDER_SEC,
        url=got.url,
        cik=got.cik,
        accession=got.filing.accession,
        form=got.filing.form,
        filed=got.filing.filed,
        document=got.row.document,
        document_type=got.row.type,
        fetched_at=desk.wiring.now().astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def fetch_into(desk: Desk, layout: Layout, sid: str, ask: Ask) -> dict[str, Any]:
    """Fetch one document of a listed filing into the submission; its stored name and origin."""
    _open_submission(layout, sid)
    got = fetch_document(desk, ask)
    name = stored_name(got.filing, got.row)
    staged = submissions.stage_file(layout, sid, name, io.BytesIO(got.body), len(got.body))
    with staged as (stored, place):
        origin = origin_of(desk, got, stored)
        _commit_record(layout, sid, origin, place=place)
    return {"name": stored, "origin": origin.shown()}


def _read_manifest(folder: Path) -> list[public_origin.Record]:
    return public_origin.read_file(folder / MANIFEST)


def _checked(record: public_origin.Record, answers: Mapping[str, bytes]) -> None:
    """``ValueError`` unless ``record`` reads back as itself and ``answers`` are exactly the bytes
    of the answers it lists, each under its own SHA-256."""
    if public_origin.loads(public_origin.dumps([record])) != [record]:
        raise ValueError(f"{record.name} is not a well-formed record")
    listed_shas = (
        {a.sha256 for a in record.answers} if isinstance(record, public_origin.Written) else set()
    )
    if set(answers) != listed_shas:
        raise ValueError(f"the answers kept for {record.name} are not the ones it lists")
    if any(hashlib.sha256(body).hexdigest() != sha for sha, body in answers.items()):
        raise ValueError(f"an answer of {record.name} is not the SHA-256 it is kept under")


def _stored_sha(files: Path, name: object) -> str | None:
    """The SHA-256 of the file stored under ``name`` in ``files``; None for no such regular file or
    a name that is not a stored one."""
    parts = name.split("/") if isinstance(name, str) else []
    if not parts or any(part in ("", ".", "..") for part in parts):
        return None
    return public_origin.file_sha256(files.joinpath(*parts))


_SHA256_TEXT = re.compile(r"[0-9a-f]{64}")


def _drop_failed(
    files: Path, record: public_origin.Record, wrote: Sequence[str], given: str | None
) -> None:
    """Take a failed record's stored file (from ``files``, the folder the file was added to, open
    or sealed) and the answers this call wrote that no other held record lists out of the
    submission. Never raises: what cannot be removed is logged."""
    name = record.name
    parts = name.split("/") if isinstance(name, str) else []
    kept_earlier = False  # an earlier accepted record of these very bytes stays, with its answers
    if parts and all(part not in ("", ".", "..") for part in parts):
        target = files.joinpath(*parts)
        try:
            sha = record.sha256
            ours = sha if isinstance(sha, str) and _SHA256_TEXT.fullmatch(sha) else given
            current = public_origin.file_sha256(target)
            earlier = any(  # an accepted record already holds these bytes or the standing file
                held.name == name and held.sha256 in (ours, current)
                for held in _read_manifest(files.parent)
            )
            kept_earlier = earlier
            if ours is not None and not earlier and current == ours:  # not stored since
                target.unlink()
                for parent in target.parents:  # no empty folder is left where a file was
                    if parent == files or any(parent.iterdir()):
                        break
                    parent.rmdir()
        except OSError as error:
            log.warning("public sources: %s was not removed: %s", name, error)
    others = {
        a.sha256
        for held in _read_manifest(files.parent)
        if (kept_earlier or held.name != name) and isinstance(held, public_origin.Written)
        for a in held.answers
    }
    for sha in set(wrote) - others:
        try:
            (public_origin.submission_answers(files) / sha).unlink(missing_ok=True)
        except OSError as error:
            log.warning("public sources: an answer of %s was not removed: %s", name, error)


def _restore_manifest(manifest: Path, prior: bytes | None, sid: str) -> None:
    try:
        if prior is None:
            manifest.unlink(missing_ok=True)
        else:
            public_origin.write_atomic(manifest, prior)
    except OSError as error:
        log.warning("public sources: manifest rollback failed for %s: %s", sid, error)


def _commit_record(
    layout: Layout,
    sid: str,
    item: public_origin.Record,
    answers: Mapping[str, bytes] | None = None,
    *,
    place: Callable[[], None] | None = None,
) -> None:
    files = submissions.files_folder(layout, sid)
    folder = files.parent
    wrote: list[str] = []
    given = None if place is not None else _stored_sha(files, item.name)
    with _MANIFEST_LOCK:
        try:
            if sid in _CARRYING:  # a carry's records and copies are not to be crossed by this one
                raise ValueError("a carry onto the draft is running")
            if place is None and _stored_sha(files, item.name) != item.sha256:
                raise ValueError("the stored file is no longer the fetched one")
            _checked(item, answers or {})
            for sha256, body in (answers or {}).items():
                wrote.append(sha256)
                public_origin.write_atomic(
                    public_origin.plain_folder(folder / public_origin.SUBMISSION_ANSWERS) / sha256,
                    body,
                )
            manifest = folder / MANIFEST
            prior_records = _read_manifest(folder)
            prior = manifest.read_bytes() if place is not None and manifest.exists() else None
            kept = [held for held in prior_records if held.name != item.name]
            public_origin.write_atomic(manifest, public_origin.dumps([*kept, item]))
            if place is not None:
                try:
                    place()
                except BaseException:
                    _restore_manifest(manifest, prior, sid)
                    raise
        except (ValueError, TypeError, OSError) as error:  # TypeError: a field of a wrong type
            log.warning("public sources: the record of %s could not be kept (%s)", sid, error)
            try:  # a seal since may have moved the files
                files = submissions.files_folder(layout, sid)
            except Refused:
                log.warning(
                    "public sources: the files of %s could not be found again after a failed "
                    "record; cleaning the folder read at entry",
                    sid,
                )
            _drop_failed(files, item, wrote, given)
            raise Refused(
                "The file was fetched but its origin could not be kept; try again."
            ) from None


def record(
    layout: Layout,
    sid: str,
    record: public_origin.Record,
    answers: Mapping[str, bytes] | None = None,
) -> None:
    """Add ``record`` to the submission's records (one per stored name), with the bytes of its
    answers (by SHA-256, exactly the ones it lists, each verified) kept beside them. Whatever
    cannot be written, or does not check, is a ``Refused`` that takes the file (open or sealed,
    wherever it was added) and the answers written by this call with it, so no fetched file is
    held without its origin."""
    _commit_record(layout, sid, record, answers)


def listed(layout: Layout, sid: str) -> list[dict[str, str]]:
    """The fetched SEC files the submission still holds as fetched, each with its stored name."""
    held = public_origin.sec_only(
        public_origin.submission_records(submissions.files_folder(layout, sid))
    )
    return [{"name": origin.name, **origin.shown()} for origin in held]


class Uncarried(frozenset[str]):
    """The names ``uncarried`` found stuck, with the earlier run's records as it read them (the
    one strict read a carry's later steps use)."""

    records: list[public_origin.Record]

    def __new__(cls, names: Iterable[str], records: list[public_origin.Record]) -> Self:
        self = super().__new__(cls, names)
        self.records = records
        return self


def uncarried(layout: Layout, run_id: str, drop: Path) -> Uncarried:
    """The earlier run's written files whose records cannot come with them into a draft: their
    bytes under ``drop`` or their kept answers are not held. ``Refused`` when its record file is a
    link or cannot be read, or loses a row (a malformed row, a name twice): which files are written
    is then unknown, so none is carried."""
    try:
        raw = public_origin.run_bytes(layout.engine, run_id)
        records = [] if raw is None else public_origin.loads_all(raw)
    except ValueError:  # an id the records cannot name
        raise Refused("unknown run") from None
    except public_origin.RecordsUnreadable as error:
        log.warning("public sources: run %s's records cannot be read: %s", run_id, error)
        raise Refused(
            "The earlier run's origin records cannot be read, so its files cannot be carried."
        ) from None
    written = [r for r in records if isinstance(r, public_origin.Written)]
    kept = public_origin.answers_folder(layout.engine, run_id)
    held = {r.name for r in public_origin.still_held(written, drop, kept)}
    return Uncarried((r.name for r in written if r.name not in held), records)


def carried(layout: Layout, sid: str, run_id: str) -> None:
    """After a carry, the earlier run's records for the files now held with the same bytes, with
    the answers of its written records. A written record comes even when an answer cannot (logged):
    the summary and Submit then refuse it as missing its answers, so a written file is never held
    without its record. A name whose draft record still matches the draft's file keeps that record.
    The records file is written only when its records change."""
    files = submissions.files_folder(layout, sid)
    held = public_origin.file_held(_run_held(layout, sid, run_id), files)
    if not held:
        return
    with _MANIFEST_LOCK:
        coming = _not_standing(files, held)
        for origin in coming:
            _carry_answers(layout, files, run_id, origin)
        _write_merged(files, coming)


def _run_held(layout: Layout, sid: str, run_id: str) -> list[public_origin.Record]:
    """The earlier run's records whose file in its drop still has the recorded bytes: from the
    strict read ``uncarried`` made for the carry running onto ``sid``, else read from the run."""
    read = _CARRY_READ.get(sid)
    if read is None:
        return public_origin.read_run(layout.engine, run_id, answers=False)
    return public_origin.file_held(read, layout.engine / "drops" / run_id)


@contextlib.contextmanager
def carrying(sid: str, stuck: Uncarried | None = None) -> Iterator[None]:
    """Around one carry onto draft ``sid`` (its records, copies and ``carried``): one at a time per
    draft. A second carry while one runs is ``Refused`` (logged) before it writes a record or copies
    a file, so the carry that writes a name's record is the carry that copies its file: no carried
    file is held under a record for other bytes, whichever copy lands first. ``stuck`` (from
    ``uncarried``): the carry's later steps use its one read of the earlier run's records."""
    with _MANIFEST_LOCK:
        if sid in _CARRYING:
            log.warning("public sources: a carry onto %s was refused: another is running", sid)
            raise Refused(CARRY_RUNNING)
        _CARRYING.add(sid)
        if stuck is not None:
            _CARRY_READ[sid] = stuck.records
    try:
        yield
    finally:
        with _MANIFEST_LOCK:
            _CARRYING.discard(sid)
            _CARRY_READ.pop(sid, None)


COPY_FAILED = "The earlier run's origin records could not be copied; try again."
CARRY_RUNNING = "Another carry onto this draft is still running; try again when it has finished."


def _not_standing(files: Path, incoming: list[public_origin.Record]) -> list[public_origin.Record]:
    """``incoming`` less the names whose record in the draft still has the bytes the draft holds:
    a carry never replaces such a record (call with ``_MANIFEST_LOCK`` held)."""
    standing = {r.name for r in public_origin.file_held(_read_manifest(files.parent), files)}
    return [r for r in incoming if r.name not in standing]


def _write_merged(files: Path, coming: list[public_origin.Record]) -> None:
    """``coming`` written into the draft's records, replacing those of the same names; the file is
    written only when its records change (call with ``_MANIFEST_LOCK`` held)."""
    names = {r.name for r in coming}
    current = _read_manifest(files.parent)
    merged = public_origin.dumps([*(o for o in current if o.name not in names), *coming])
    if merged != public_origin.dumps(current):
        public_origin.write_atomic(files.parent / MANIFEST, merged)


def carry_records(
    layout: Layout, sid: str, run_id: str, names: Collection[str], stuck: Collection[str]
) -> None:
    """Before a carry copies ``names`` (the earlier run's files) into the draft: the earlier run's
    records for them, with their answers, written into the draft's records first, so a copied file
    is never held without its record, whatever fails or seals after. ``Refused`` (logged) when a
    record or an answer cannot be written, or when a name is in ``stuck`` (``uncarried``): nothing
    is then copied. When the records file cannot be written after answers were copied, those
    answers stay in the draft's answers folder: verified public bytes no record lists, which the
    draft's sweep removes."""
    if blocked := [name for name in names if name in stuck]:
        one = len(blocked) == 1
        raise Refused(
            f"Cannot be carried with {'its origin' if one else 'their origins'}: "
            f"{'; '.join(blocked)}. Leave {'it' if one else 'them'} out of the carry, or add "
            f"{'it' if one else 'them'} again from {'its source' if one else 'their sources'}."
        )
    files = submissions.files_folder(layout, sid)
    wanted = set(names)
    held = _run_held(layout, sid, run_id)
    incoming = [r for r in held if r.name in wanted]
    if not incoming:
        return
    with _MANIFEST_LOCK:
        try:
            coming = _not_standing(files, incoming)
            for record in coming:
                public_origin.copy_answers(
                    record,
                    public_origin.answers_folder(layout.engine, run_id),
                    public_origin.submission_answers(files),
                )
            _write_merged(files, coming)
        except OSError as error:
            log.warning("public sources: run %s's records were not carried: %s", run_id, error)
            raise Refused(COPY_FAILED) from None


def _carry_answers(layout: Layout, files: Path, run_id: str, held: public_origin.Record) -> None:
    """Copy a written record's answers from the earlier run into the submission; one that cannot
    be is logged (the record is then refused for its answers)."""
    try:
        public_origin.copy_answers(
            held,
            public_origin.answers_folder(layout.engine, run_id),
            public_origin.submission_answers(files),
        )
    except OSError as error:
        log.warning(
            "public sources: an answer of %s is not carried from run %s: %s",
            held.name,
            run_id,
            error,
        )


@contextmanager
def kept_for_run(layout: Layout, run_id: str, sealed: Path, as_of: str) -> Iterator[None]:
    """Keep the records of the sealed files that still hold the fetched bytes for a new run, and
    each written record's answers (verified) under the run's answers folder; then run the body
    (which saves the run's record). If anything fails the run's records and answers are removed
    again, and only those: ``OSError`` up front when the run already has either. Nothing is
    written when no record is held. The records read here are checked against ``as_of`` (filed
    after it, written for another date, answers missing) before anything is written: a carry may
    have landed since Submit's earlier check, and ``Refused`` is raised as that check does, so no
    written record reaches the keeping without its answers."""
    records = _read_manifest(sealed.parent)
    submissions.refuse_filed_after_as_of(sealed, as_of, records)
    submissions.refuse_written_for_other_as_of(sealed, as_of, records)
    submissions.refuse_written_answers_missing(sealed, records)
    answers = public_origin.submission_answers(sealed)
    held = public_origin.still_held(records, sealed, answers)
    if not held:
        yield
        return
    path = public_origin.run_file(layout.engine, run_id)
    kept = public_origin.answers_folder(layout.engine, run_id)
    for folder in (path.parent, kept.parent):
        if folder.is_symlink():
            raise OSError(f"the kept-records folder is a link: {folder}")
    if os.path.lexists(path) or os.path.lexists(kept.parent):  # never touch what is not ours
        raise OSError(f"run {run_id} already has kept records")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for record in held:
            public_origin.copy_answers(record, answers, kept)
        public_origin.write_atomic(path, public_origin.dumps(held))
        yield
    except BaseException:  # removes only what this call created (both were absent above)
        path.unlink(missing_ok=True)
        try:
            shutil.rmtree(kept.parent)
        except FileNotFoundError:
            pass
        except OSError as error:
            log.warning("public sources: run %s's answers were not removed: %s", run_id, error)
        raise


def ask_of(body: object) -> Ask:
    """The fetch request's body as an ``Ask``; ``Refused`` for any other shape."""
    if not isinstance(body, dict) or set(body) != {"cik", "accession", "document", "as_of"}:
        raise Refused("the request needs cik, accession, document and as_of")
    values = [body[key] for key in ("cik", "accession", "document", "as_of")]
    if not all(isinstance(value, str) for value in values):
        raise Refused("the request needs cik, accession, document and as_of")
    if not _DOCUMENT.fullmatch(values[2]) or ".." in values[2]:
        raise Refused("that is not a document name the SEC lists")
    return Ask(values[0], values[1], values[2], as_of_date(values[3]))


def as_of_date(text: object) -> date:
    """An as-of date in YYYY-MM-DD form; ``Refused`` otherwise."""
    if not isinstance(text, str) or not _DAY.fullmatch(text):
        raise Refused("Set the as-of date first: filings filed after it are not offered.")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise Refused("Set the as-of date first: filings filed after it are not offered.") from None
