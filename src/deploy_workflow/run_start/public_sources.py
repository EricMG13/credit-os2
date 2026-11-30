"""SEC filings fetched into a submission before Submit, as source files: finding the issuer.

Ruling: ``docs/rulings/2026-11-30-public-filings-at-run-start.md``. An Analyst or Admin asks
whether filings can be fetched here (``status``) and finds a registrant (``search``); nothing
here starts a run or calls a model.

Rules:
- Only ``www.sec.gov`` and ``data.sec.gov`` are reached. Every address is built here; the browser
  never sends an address. Each fetch is Signal's (``signal.fetch.fetch_document``): https only,
  public addresses only, the connection pinned to the checked address, and a redirect to any
  other host refused before it is looked up.
- The SEC asks every automated client to say who is asking. The contact is the one the owner set
  for Signal (``signal filings contact``), sent to the SEC host only; with none set nothing is
  fetched. Every request takes Signal's one-per-second slot (``filings.claim_slot``), shared with
  Signal's own filing fetches across processes. So the feature exists only where Signal is hosted
  (the live application): elsewhere the service holds no ``Desk`` and ``status`` says why.
- The company list and a registrant's filing list are kept for ``CACHE_SECONDS`` (at most
  ``CACHE_ENTRIES`` and ``CACHE_BYTES``), so a search does not ask the SEC again. A desk makes at
  most ``SLOTS`` SEC requests at once and refuses the next.
"""

from __future__ import annotations

import json
import logging
import re
import socket
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from deploy_workflow.research.webfetch import ConnectionLike, ConnectionTarget
from deploy_workflow.run_start.submissions import Refused
from deploy_workflow.signal import fetch, filings, store

__all__ = [
    "Desk",
    "Wiring",
    "search",
    "status",
]

log = logging.getLogger(__name__)

SEC_WWW = "www.sec.gov"
SEC_DATA = "data.sec.gov"
TICKERS_URL = f"https://{SEC_WWW}/files/company_tickers.json"
SUBMISSIONS_URL = f"https://{SEC_DATA}/submissions/CIK{{cik}}.json"
USER_AGENT = "Mozilla/5.0 (compatible; credit-os-public-filings/1.0)"
LIST_BYTES = 8 * 1024 * 1024
LIST_SECONDS = 30
CACHE_SECONDS = 600.0
CACHE_ENTRIES = 64
CACHE_BYTES = 64 * 1024 * 1024  # what the cache holds at most, all entries together
SLOTS = 3  # SEC requests one desk makes at once; another is refused, never queued
MAX_MATCHES = 20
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
_TEXT_LIMIT = 200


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


def _plain(text: object, limit: int = _TEXT_LIMIT) -> str:
    """Server text as one printable line of at most ``limit`` characters."""
    shown = " ".join(str(text).split())
    return "".join(ch for ch in shown if ch.isprintable())[:limit]


def _ten(cik: str) -> str:
    """A registrant number as the SEC writes it in its addresses: ten digits."""
    if not isinstance(cik, str) or not _CIK.fullmatch(cik.strip()):
        raise Refused("a registrant number is 1 to 10 digits")
    return f"{int(cik.strip()):010d}"


def _media(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def _contact(desk: Desk) -> str:
    """The owner's SEC contact, taking the next pacing slot; ``Refused`` when there is none."""
    try:
        db = store.open_db(desk.root)
    except (OSError, sqlite3.Error, store.StoreError) as error:
        log.warning("public filings: Signal's store could not be opened (%s)", error)
        raise Refused(NO_STORE) from None
    try:
        agent = filings.contact(db)
        if agent is None:
            raise Refused(NO_CONTACT)
        filings.claim_slot(db, desk.wiring.pace)
        return agent
    except sqlite3.Error as error:  # a store Signal holds locked past its wait
        log.warning("public filings: Signal's store could not be used (%s)", error)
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


def _registrant(doc: object) -> tuple[str, list[str]]:
    if not isinstance(doc, dict):
        raise Refused(f"The {_FILINGS.what} could not be read.")
    tickers = doc.get("tickers")
    shown = (
        [_plain(t, 20) for t in tickers if isinstance(t, str)] if isinstance(tickers, list) else []
    )
    return _plain(doc.get("name") or "", 120), shown
