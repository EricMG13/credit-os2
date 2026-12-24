"""Serve the Credit Snapshot of one admitted, finished run.

`credit-snapshot.html` opens the connected shell. `?download=1` attaches a portable HTML file.
Any other query is refused before the run is read or built.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import stat
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from contextlib import closing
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
    platform_io,
    recommendation_review,
)
from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts import entitlements
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.platform_io import (
    RuntimeAssetEscape,
    flags,
    fsync_directory,
    regular_open,
    runtime_asset_dir,
)
from deploy_workflow.run_start import reference_portfolio
from deploy_workflow.run_start.submissions import Refused as NoRunStore
from deploy_workflow.storage_core import _check_entry
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import DelivRevisionDto

from . import artifacts

SNAPSHOT = re.compile(r"/connected/deliverables/([^/]+)/credit-snapshot\.html")
SNAPSHOT_REVISION_PATH = "connected/deliverables/snapshot"
REVIEW = re.compile(r"/connected/deliverables/([^/]+)/recommendation-review\.json")
HTML = "text/html; charset=utf-8"
_EDITIONS = "editions"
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


def _cached_report(
    run: credit_snapshot.SnapshotRun,
    *,
    assets_dir: Path | None = None,
    publication: credit_snapshot_html.SnapshotPublication | None = None,
) -> bytes:
    """Share baseline builds. Published analyst state never enters the shared cache."""
    if publication is not None:
        with _BUILD_SEMAPHORE:
            return credit_snapshot_html.html_bytes(
                _run_payload(run), assets_dir=assets_dir, publication=publication
            )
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
    return _cached_report(run, assets_dir=assets_dir, publication=publication)


def _revision_analyst_state(revision: DelivRevisionDto) -> dict[str, Any]:
    state: object = json.loads(revision.analyst_state_json)
    if type(state) is not dict:
        raise ValueError("Snapshot revision analyst state must be an object")
    return state


def snapshot_publication(revision: DelivRevisionDto) -> credit_snapshot_html.SnapshotPublication:
    state = _revision_analyst_state(revision)
    name = state.get("analystName")
    author = name.strip() if isinstance(name, str) and name.strip() else "Author not recorded"
    return credit_snapshot_html.SnapshotPublication(
        revision.version, author, revision.created_at, state
    )


def _edition_file(host_private_dir: Path, sha256: str) -> Path:
    if re.fullmatch(r"[0-9a-f]{64}", sha256) is None:
        raise StoreError("Invalid Snapshot edition digest")
    folder = host_private_dir / _EDITIONS
    _check_entry(folder, directory=True)
    path = folder / f"{sha256}.html"
    _check_entry(path)
    return path


def _read_edition_file(path: Path) -> bytes | None:
    try:
        descriptor = regular_open(path, os.O_RDONLY | flags("O_NONBLOCK", "O_CLOEXEC"))
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, "rb") as stream:
        return stream.read()


def archive_snapshot_edition(host_private_dir: Path, sha256: str, data: bytes) -> None:
    """Durably store the edition before its publication transaction can commit."""
    path = _edition_file(host_private_dir, sha256)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    existing = _read_edition_file(path)
    if existing is None:
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(descriptor, "wb") as stream:
                if os.name == "posix":
                    os.fchmod(stream.fileno(), 0o600)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            platform_io.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
    elif existing != data:
        raise StoreError("Snapshot archive does not match the published edition")
    fsync_directory(path.parent)
    fsync_directory(host_private_dir)


def _download_archive(host_private_dir: Path, revision: DelivRevisionDto) -> bytes | None:
    try:
        data = _read_edition_file(_edition_file(host_private_dir, revision.html_sha256))
    except (StoreError, OSError) as error:
        _LOG.warning("Snapshot archive unavailable (%s)", type(error).__name__)
        raise http_base.refuse(409, "stale_run") from None
    if data is not None and hashlib.sha256(data).hexdigest() != revision.html_sha256:
        raise http_base.refuse(409, "stale_run")
    return data


def _snapshot_response(
    run: credit_snapshot.SnapshotRun,
    serving: Serving,
    revision: DelivRevisionDto | None,
    archived: bytes | None,
    draft: DelivRevisionDto | None = None,
) -> tuple[bytes, str]:
    if serving.query == "download=1":
        if archived is not None:
            return archived, credit_snapshot_html.STANDALONE_CSP
        publication = snapshot_publication(revision) if revision is not None else None
        data = portable_snapshot_bytes(run, assets_dir=serving.assets_dir, publication=publication)
        if revision is not None and hashlib.sha256(data).hexdigest() != revision.html_sha256:
            raise http_base.refuse(409, "stale_run")
        return data, credit_snapshot_html.STANDALONE_CSP
    nonce = secrets.token_urlsafe(24)
    config = None
    state = None
    if draft is not None:
        config = {
            "endpoint": f"/{SNAPSHOT_REVISION_PATH}/{draft.id}",
            "csrfHeader": "X-CSRF-Token",
            "csrfToken": serving.csrf_token,
            "revisionId": draft.id,
            "version": draft.version,
            "runDigest": draft.run_digest,
        }
        state = _revision_analyst_state(draft)
        if state:
            state = {**state, "schema": "credit-snapshot-analyst/1", "initialMode": "edit"}
    with _BUILD_SEMAPHORE:
        data = credit_snapshot_html.render_html(
            _run_payload(run),
            assets_dir=serving.assets_dir,
            mode="connected",
            nonce=nonce,
            connected_config=config,
            initial_analyst_state=state,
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


def load_snapshot_run(
    layout: Layout,
    folder: str,
    revision: DelivRevisionDto | None,
    *,
    include_references: bool = True,
) -> credit_snapshot.SnapshotRun:
    path = layout.runs / folder
    _require_revision_seal(path, revision)
    run = credit_snapshot.load_run(path, _stores(layout, folder) if include_references else ())
    _require_revision_seal(path, revision)
    return run


def _require_revision_seal(path: Path, revision: DelivRevisionDto | None) -> None:
    if revision is not None:
        seal = library_index.report_completion(path).get("delivery_sha256")
        if seal != revision.run_digest:
            raise http_base.refuse(409, "stale_run")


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
    accounts_dir: Path | None = None
    csrf_token: str | None = None


def _revision_store(serving: Serving) -> Path | None:
    folder = serving.host_private_dir or serving.accounts_dir
    if folder is None:
        return None
    if not _plain_folder(folder):
        raise StoreError("Snapshot store directory unavailable")
    try:
        (folder / HOST_PRIVATE_FILE).lstat()
    except FileNotFoundError:
        # An archive or a SQLite sidecar is evidence that the missing database was initialized.
        entries = {entry.name for entry in folder.iterdir()}
        expected = (_EDITIONS, *(f"{HOST_PRIVATE_FILE}{s}" for s in ("-wal", "-shm", "-journal")))
        if entries.intersection(expected) or (serving.host_private_dir is not None and entries):
            raise
        if serving.host_private_dir is not None:
            _LOG.warning("Snapshot host database missing from the configured directory")
        return None
    return folder


def _published_revision(
    layout: Layout, folder: str, serving: Serving
) -> tuple[Path, DelivRevisionDto] | None:
    try:
        private = _revision_store(serving)
        if private is None:
            return None
        with (
            closing(
                entitlements.open_host_private(private, shared_root=layout.root, read_only=True)
            ) as db,
            db,
        ):
            db.execute("BEGIN")
            issuers = db.execute(
                """SELECT DISTINCT issuer_id FROM deliv_revisions
                   WHERE run_folder = ? AND state != 'draft' LIMIT 2""",
                (folder,),
            ).fetchall()
            if not issuers:
                return None
            if len(issuers) > 1:
                raise http_base.refuse(403, "forbidden")
            row = db.execute(
                """SELECT id, issuer_id, run_folder, run_digest, owner_id, mnpi_label,
                          entitlement_scope, state, base_version, version, supersedes_id,
                          analyst_state_json, html_sha256, created_at
                   FROM deliv_revisions
                   WHERE issuer_id = ? AND run_folder = ? AND state != 'draft'
                   ORDER BY version DESC LIMIT 1""",
                (issuers[0][0], folder),
            ).fetchone()
            if row is None:
                raise StoreError("Snapshot edition disappeared during lookup")
            revision = DelivRevisionDto(*row)
            actor = serving.account_id
            if revision.state == "published" and (
                revision.mnpi_label == "public"
                or (actor is not None and entitlements.can_read_private(db, revision, actor))
            ):
                return private, revision
            raise http_base.refuse(403, "forbidden")
    except (sqlite3.ProgrammingError, sqlite3.InterfaceError):
        raise
    except (StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Snapshot store unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "snapshot_store_unavailable") from None


def _latest_draft(layout: Layout, folder: str, serving: Serving) -> DelivRevisionDto | None:
    private = serving.host_private_dir
    if serving.query or serving.account_id is None or private is None or not serving.csrf_token:
        return None
    try:
        if _revision_store(serving) is None:
            return None
        with closing(
            entitlements.open_host_private(private, shared_root=layout.root, read_only=True)
        ) as db:
            rows = db.execute(
                """SELECT draft.* FROM deliv_revisions AS draft
                   WHERE draft.run_folder = ? AND draft.owner_id = ? AND draft.state = 'draft'
                     AND NOT EXISTS (
                         SELECT 1 FROM deliv_revisions AS newer
                         WHERE newer.issuer_id = draft.issuer_id
                           AND newer.run_folder = draft.run_folder AND newer.version > draft.version
                     )
                   LIMIT 2""",
                (folder, serving.account_id),
            ).fetchall()
        if len(rows) > 1:
            raise http_base.refuse(403, "forbidden")
        return DelivRevisionDto(*rows[0]) if rows else None
    except (sqlite3.ProgrammingError, sqlite3.InterfaceError):
        raise
    except (StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Snapshot draft store unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "snapshot_store_unavailable") from None


def _current_draft(path: Path, draft: DelivRevisionDto | None) -> DelivRevisionDto | None:
    if (
        draft is not None
        and library_index.report_completion(path).get("delivery_sha256") != draft.run_digest
    ):
        _LOG.warning("Ignoring stale Snapshot draft for run %r", path.name)
        return None
    return draft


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
    published = _published_revision(layout, folder, serving)
    revision = published[1] if published is not None else None
    draft = _latest_draft(layout, folder, serving)
    path = layout.engine / "runs" / folder
    if not _plain_folder(path):
        _LOG.warning(
            "credit snapshot refused for run %r: the run folder is not a plain folder", folder
        )
        raise http_base.refuse(404, "credit snapshot unavailable")
    archived = (
        _download_archive(*published)
        if published is not None and serving.query == "download=1"
        else None
    )
    try:
        draft = _current_draft(path, draft)
        run = load_snapshot_run(layout, folder, revision, include_references=archived is None)
        draft = _current_draft(path, draft)
    except (library_index.Refused, OSError) as reason:
        why = reason if isinstance(reason, library_index.Refused) else type(reason).__name__
        _LOG.warning("credit snapshot refused for run %r: %s", folder, why)
        raise http_base.refuse(404, "credit snapshot unavailable") from None
    try:
        data, policy = _snapshot_response(run, serving, revision, archived, draft)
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
