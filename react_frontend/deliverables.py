"""Serve the Credit Snapshot of one admitted, finished run.

`credit-snapshot.html` opens the connected shell. `?download=1` attaches a portable HTML file.
Any other query is refused before the run is read or built.
"""

from __future__ import annotations

import dataclasses
import hashlib
import logging
import math
import os
import re
import secrets
import stat
import threading
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from deploy_workflow import (
    credit_snapshot,
    credit_snapshot_html,
    credit_snapshot_payload,
    http_base,
    library_index,
    recommendation_review,
)
from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.platform_io import RuntimeAssetEscape, runtime_asset_dir
from deploy_workflow.run_start import reference_portfolio
from deploy_workflow.run_start.submissions import Refused as NoRunStore

from . import artifacts

SNAPSHOT = re.compile(r"/connected/deliverables/([^/]+)/credit-snapshot\.html")
REVIEW = re.compile(r"/connected/deliverables/([^/]+)/recommendation-review\.json")
HTML = "text/html; charset=utf-8"
_LOG = logging.getLogger(__name__)

MAX_CACHED_REPORTS = 16
MAX_CONCURRENT_BUILDS = 2


class _Updater(Protocol):
    def update(self, data: bytes, /) -> None: ...


@dataclass
class _InFlight:
    generation: int = 0
    done: threading.Event = field(default_factory=threading.Event)
    data: bytes | None = None
    refused_reason: str | None = None
    error_summary: str | None = None


_CACHE_LOCK = threading.Lock()
_BUILD_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_BUILDS)
_CACHE: OrderedDict[str, bytes] = OrderedDict()
_IN_FLIGHT: dict[str, _InFlight] = {}
_CACHE_GENERATION = 0


def clear_cache() -> None:
    """Clear the cached Credit Snapshot pages (primarily for tests)."""
    global _CACHE_GENERATION
    with _CACHE_LOCK:
        _CACHE_GENERATION += 1
        _CACHE.clear()
        _IN_FLIGHT.clear()


def _feed_bytes(hasher: _Updater, tag: bytes, payload: bytes) -> None:
    hasher.update(tag)
    hasher.update(len(payload).to_bytes(8, "big"))
    hasher.update(payload)


def _feed_text(hasher: _Updater, tag: bytes, text: str) -> None:
    _feed_bytes(hasher, tag, text.encode("utf-8", "surrogatepass"))


def _scalar_bytes(value: object) -> tuple[bytes, bytes] | None:
    result: tuple[bytes, bytes] | None = None
    if value is None:
        result = (b"NONE", b"")
    elif isinstance(value, bool):
        result = (b"BOOL", b"\x01" if value else b"\x00")
    elif isinstance(value, int):
        result = (b"INT_", str(value).encode("utf-8"))
    elif isinstance(value, float):
        text = "nan" if math.isnan(value) else repr(value)
        result = (b"FLT_", text.encode("utf-8"))
    elif isinstance(value, Decimal):
        result = (b"DEC_", str(value).encode("utf-8"))
    elif isinstance(value, str):
        result = (b"STR_", value.encode("utf-8", "surrogatepass"))
    elif isinstance(value, bytes):
        result = (b"BYT_", value)
    elif isinstance(value, datetime):
        result = (b"DTTM", value.isoformat().encode("utf-8"))
    elif isinstance(value, date):
        result = (b"DATE", value.isoformat().encode("utf-8"))
    return result


def _feed_dataclass(hasher: _Updater, value: Any) -> None:
    cls = type(value)
    _feed_text(hasher, b"DCLS", f"{cls.__module__}.{cls.__qualname__}")
    dc_fields = dataclasses.fields(value)
    hasher.update(len(dc_fields).to_bytes(8, "big"))
    for item in dc_fields:
        _feed_text(hasher, b"FLDN", item.name)
        _feed_digest(hasher, getattr(value, item.name))


def _feed_mapping(hasher: _Updater, mapping: Mapping[Any, Any]) -> None:
    items = sorted(mapping.items(), key=lambda item: (type(item[0]).__qualname__, repr(item[0])))
    hasher.update(b"MAP_")
    hasher.update(len(items).to_bytes(8, "big"))
    for key, val in items:
        _feed_digest(hasher, key)
        _feed_digest(hasher, val)


def _feed_sequence(hasher: _Updater, tag: bytes, items: Sequence[object]) -> None:
    hasher.update(tag)
    hasher.update(len(items).to_bytes(8, "big"))
    for item in items:
        _feed_digest(hasher, item)


def _feed_set(hasher: _Updater, tag: bytes, items: AbstractSet[object]) -> None:
    digests: list[bytes] = []
    for item in items:
        sub = hashlib.sha256()
        _feed_digest(sub, item)
        digests.append(sub.digest())
    digests.sort()
    hasher.update(tag)
    hasher.update(len(digests).to_bytes(8, "big"))
    for item_digest in digests:
        hasher.update(item_digest)


def _feed_digest(hasher: _Updater, value: object) -> None:
    scalar = _scalar_bytes(value)
    if scalar is not None:
        _feed_bytes(hasher, scalar[0], scalar[1])
    elif not isinstance(value, type) and dataclasses.is_dataclass(value):
        _feed_dataclass(hasher, value)
    elif isinstance(value, BaseModel):
        _feed_text(hasher, b"PYD_", type(value).__qualname__)
        _feed_digest(hasher, value.model_dump(mode="json"))
    elif isinstance(value, Mapping):
        _feed_mapping(hasher, value)
    elif isinstance(value, (tuple, list)):
        _feed_sequence(hasher, b"TUPL" if isinstance(value, tuple) else b"LIST", value)
    elif isinstance(value, (set, frozenset)):
        _feed_set(hasher, b"SET_" if isinstance(value, set) else b"FSET", value)
    else:
        raise TypeError(f"unsupported fingerprint value: {type(value).__qualname__}")


def _run_fingerprint(run: credit_snapshot.SnapshotRun) -> str:
    hasher = hashlib.sha256()
    _feed_digest(hasher, run)
    return hasher.hexdigest()


def _lookup_or_join(digest: str) -> bytes | tuple[_InFlight, bool]:
    with _CACHE_LOCK:
        cached = _CACHE.get(digest)
        if cached is not None:
            _CACHE.move_to_end(digest)
            return cached
        existing = _IN_FLIGHT.get(digest)
        if existing is not None:
            return existing, False
        flight = _InFlight(generation=_CACHE_GENERATION)
        _IN_FLIGHT[digest] = flight
        return flight, True


def _wait_for_flight(flight: _InFlight) -> bytes:
    flight.done.wait()
    if flight.refused_reason is not None:
        raise library_index.Refused(flight.refused_reason)
    if flight.error_summary is not None:
        raise RuntimeError(f"credit snapshot build failed: {flight.error_summary}")
    if flight.data is None:
        raise RuntimeError("singleflight leader finished without data or error")
    return flight.data


def _record_flight_error(flight: _InFlight, exc: BaseException) -> None:
    if isinstance(exc, library_index.Refused):
        flight.refused_reason = str(exc)
        return
    detail = str(exc)
    name = type(exc).__qualname__
    flight.error_summary = f"{name}: {detail}" if detail else name


def _run_payload(run: credit_snapshot.SnapshotRun) -> dict[str, Any]:
    return credit_snapshot_payload.build_payload(credit_snapshot.gather(run))


def _build_html(run: credit_snapshot.SnapshotRun, assets_dir: Path | None) -> bytes:
    data = credit_snapshot_html.html_bytes(_run_payload(run), assets_dir=assets_dir)
    if not isinstance(data, bytes):
        raise TypeError("html_bytes must return bytes")
    return data


def _feed_asset(hasher: Any, path: Path) -> None:
    """Fold what `path` is now into `hasher`: absent, a link, another kind, or a regular file's
    identity, size, mtime and content digest (a same-size edit in one mtime tick still shows)."""
    try:
        st = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        hasher.update(b"MISS")
        return
    if stat.S_ISLNK(st.st_mode) or getattr(path, "is_junction", lambda: False)():
        hasher.update(b"LINK" + str(st.st_ino).encode())
    elif not stat.S_ISREG(st.st_mode):
        hasher.update(b"OTHR")
    else:
        hasher.update(f"{st.st_dev}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}".encode())
        try:
            data = http_base.read_regular(path, _LOG)
        except OSError:
            data = None
        hasher.update(b"MISS" if data is None else hashlib.sha256(data).digest())


def _cache_key(run: credit_snapshot.SnapshotRun, assets_dir: Path | None) -> str | None:
    """The run's fingerprint, the resolved bundle folder (the default one when none is given) and
    the state of every asset the page inlines, so an edited or replaced asset never serves stale."""
    root = credit_snapshot_html.default_project_root()
    try:
        public = runtime_asset_dir("web/public", root=root)
        effective = (
            assets_dir
            if assets_dir is not None
            else runtime_asset_dir("web/dist/snapshot-assets", root=root)
        )
    except RuntimeAssetEscape:
        # Leave the refusal to the renderer and bypass cached pages.
        return None
    hasher = hashlib.sha256()
    for asset in (
        effective,
        effective / "snapshot.js",
        effective / "snapshot.css",
        public,
        public / "symbol.svg",
        public / "fonts",
        *(public / "fonts" / name for _, name, _, _ in credit_snapshot_html.FONT_FILES),
    ):
        _feed_asset(hasher, asset)
    return f"{_run_fingerprint(run)}:{effective.resolve()}:{hasher.hexdigest()}"


def _build_and_store(
    digest: str,
    flight: _InFlight,
    run: credit_snapshot.SnapshotRun,
    assets_dir: Path | None = None,
) -> bytes:
    completed = False
    try:
        with _BUILD_SEMAPHORE:
            data = _build_html(run, assets_dir)
        with _CACHE_LOCK:
            if flight.generation == _CACHE_GENERATION:
                _CACHE[digest] = data
                _CACHE.move_to_end(digest)
                while len(_CACHE) > MAX_CACHED_REPORTS:
                    _CACHE.popitem(last=False)
            flight.data = data
            completed = True
        return data
    except BaseException as exc:
        with _CACHE_LOCK:
            flight.data = None
            _record_flight_error(flight, exc)
        raise
    finally:
        with _CACHE_LOCK:
            if not completed and flight.refused_reason is None and flight.error_summary is None:
                flight.error_summary = "credit snapshot build aborted"
            if _IN_FLIGHT.get(digest) is flight:
                _IN_FLIGHT.pop(digest, None)
            flight.done.set()


def _cached_report(run: credit_snapshot.SnapshotRun, *, assets_dir: Path | None = None) -> bytes:
    try:
        digest = _cache_key(run, assets_dir)
    except TypeError as error:
        _LOG.warning("credit snapshot fingerprint skipped (%s); building uncached", error)
        digest = None
    if digest is None:
        with _BUILD_SEMAPHORE:
            return _build_html(run, assets_dir)

    slot = _lookup_or_join(digest)
    if isinstance(slot, bytes):
        return slot
    flight, leader = slot
    if not leader:
        return _wait_for_flight(flight)
    return _build_and_store(digest, flight, run, assets_dir)


def portable_snapshot_bytes(
    run: credit_snapshot.SnapshotRun,
    *,
    assets_dir: Path | None = None,
    publication: credit_snapshot_html.SnapshotPublication | None = None,
) -> bytes:
    """Build from an admitted run and, if supplied, an authorized publication."""
    if publication is None:
        return _cached_report(run, assets_dir=assets_dir)
    with _BUILD_SEMAPHORE:
        return credit_snapshot_html.html_bytes(
            _run_payload(run), assets_dir=assets_dir, publication=publication
        )


def _snapshot_response(run: credit_snapshot.SnapshotRun, serving: Serving) -> tuple[bytes, str]:
    if serving.query == "download=1":
        data = portable_snapshot_bytes(run, assets_dir=serving.assets_dir)
        return data, credit_snapshot_html.STANDALONE_CSP
    nonce = secrets.token_urlsafe(24)
    with _BUILD_SEMAPHORE:
        data = credit_snapshot_html.render_html(
            _run_payload(run), assets_dir=serving.assets_dir, mode="connected", nonce=nonce
        ).encode("utf-8")
    return data, credit_snapshot_html.connected_csp(nonce)


def _stores(layout: Layout, folder: str) -> list[portfolios.Store]:
    stores = [portfolios.Store(reference_portfolio.standing_root(layout))]
    try:
        stores.append(reference_portfolio.run_store(layout, folder))
    except NoRunStore:
        pass  # a folder that is not a run id has no run store of its own: standing store only
    return stores


def _plain_folder(path: Path) -> bool:
    """A real directory: a link or junction is not followed, and a missing folder is not one."""
    return (
        path.is_dir()
        and not path.is_symlink()
        and not getattr(path, "is_junction", lambda: False)()
    )


_DISPOSITIONS = {"": "inline", "download=1": "attachment"}
_NAME_ID = re.compile(r"[a-z0-9-]+")
_NAME_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def snapshot_filename(issuer_id: str, as_of: str) -> str:
    """The download's name from the run's issuer ID and as-of date; the plain name when either is
    absent or outside `[a-z0-9-]` / `YYYY-MM-DD`."""
    if _NAME_ID.fullmatch(issuer_id) and _NAME_DATE.fullmatch(as_of):
        return f"{issuer_id}-credit-snapshot-{as_of}.html"
    return "credit-snapshot.html"


@dataclass(frozen=True)
class Serving:
    """Request mode, built bundle location and optional host-side publication context."""

    query: str = ""
    assets_dir: Path | None = None
    account_id: int | None = None
    host_private_dir: Path | None = None


def reply(
    match: re.Match[str],
    layout: Layout,
    folder_pattern: re.Pattern[str],
    snapshot: dict[str, Any] | None,
    serving: Serving | None = None,
) -> http_base.Reply:
    folder, _ = artifacts.admitted(match[1], folder_pattern, snapshot)
    serving = serving or Serving()
    disposition = _DISPOSITIONS.get(serving.query)
    if disposition is None:
        raise http_base.refuse(400, "invalid deliverable query")
    path = layout.engine / "runs" / folder
    if not _plain_folder(path):
        _LOG.warning(
            "credit snapshot refused for run %r: the run folder is not a plain folder", folder
        )
        raise http_base.refuse(404, "credit snapshot unavailable")
    try:
        run = credit_snapshot.load_run(path, _stores(layout, folder))
    except (library_index.Refused, OSError) as reason:
        why = reason if isinstance(reason, library_index.Refused) else type(reason).__name__
        _LOG.warning("credit snapshot refused for run %r: %s", folder, why)
        raise http_base.refuse(404, "credit snapshot unavailable") from None
    try:
        data, policy = _snapshot_response(run, serving)
    except library_index.Refused as reason:
        _LOG.warning("credit snapshot refused for run %r: %s", folder, reason)
        raise http_base.refuse(404, "credit snapshot unavailable") from None
    try:
        issuer_id = library_index.workflow_run(path)[2].get("issuer_id")
    except (library_index.Refused, OSError) as reason:
        # The file name never costs the page: the report is verified and built, so a
        # workflow.json that fails only now gives the plain name.
        why = reason if isinstance(reason, library_index.Refused) else type(reason).__name__
        _LOG.warning(
            "credit snapshot for run %r: the file name falls back to plain: %s", folder, why
        )
        issuer_id = None
    return http_base.Reply(
        200,
        data,
        {
            "Content-Type": HTML,
            "Content-Disposition": (
                f'{disposition}; filename="{snapshot_filename(str(issuer_id or ""), run.as_of)}"'
            ),
            "Content-Security-Policy": f"{policy}; frame-ancestors 'none'",
            "X-Frame-Options": "DENY",
            "Cache-Control": "no-store",
        },
    )


def review_reply(
    match: re.Match[str],
    layout: Layout,
    folder_pattern: re.Pattern[str],
    snapshot: dict[str, Any] | None,
) -> http_base.Reply:
    """The D666 cross-check; the reason it did not run names files, so it is logged, not sent."""
    folder, _ = artifacts.admitted(match[1], folder_pattern, snapshot)
    path = layout.engine / "runs" / folder
    if not _plain_folder(path):
        _LOG.warning("recommendation review refused for run %r: not a plain folder", folder)
        raise http_base.refuse(404, "recommendation review unavailable")
    result = recommendation_review.review_run(path)
    body = {
        "label": result.label,
        "ran": result.ran,
        "not_run": list(result.not_run),
        "contradictions": [
            {**asdict(c), "figures": list(c.figures)} for c in result.contradictions
        ],
    }
    return http_base.Reply(200, body, {"Cache-Control": "no-store"})
