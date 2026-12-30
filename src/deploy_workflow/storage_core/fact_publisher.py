"""Trusted-host publication and live checks for Library and search projections."""

import hashlib
import json
import logging
import ntpath
import os
import re
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import ExitStack, closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from deploy_workflow import platform_io
from deploy_workflow.handoff_contract import (
    SIGNAL_AUTHORITY_NOTE,
    AdmittedSignalSet,
    SignalAuthorityRevoked,
)

from . import _check_database_paths, _check_entry, _checked_local_folder
from .fts import sanitize_fts5_query
from .host_private import HOST_PRIVATE_FILE, _is_inside, open_host_private
from .protocols import StoreError, TrustZone, TrustZoneViolation
from .shared_catalog import SHARED_CATALOG_FILE, open_shared_catalog

_LOG = logging.getLogger(__name__)
_DIGEST = re.compile(r"[0-9a-f]{64}")
_MAX_SEAL_BYTES = 64 << 20
_CATALOGS = {"shared_catalog": SHARED_CATALOG_FILE, "host_private": HOST_PRIVATE_FILE}
_READ_ERRORS = (OSError, sqlite3.Error, StoreError)
_BAD_SEALS = (FileNotFoundError, ValueError, OverflowError, RecursionError, SignalAuthorityRevoked)
_ATTEMPT = re.compile(r"(requests/([A-Z0-9-]+)/[0-9a-f]{64}/[1-9][0-9]*)\.response\.md")
_FACT_WRITES = {
    "shared_catalog": (
        """SELECT id, value_exact, unit, currency, lifecycle FROM public_lib_facts
        WHERE issuer_id = ? AND run_folder = ? AND run_digest = ? AND module = ?
        AND metric_key = ? AND period = ? AND source_locator = ? ORDER BY id LIMIT 1""",
        """INSERT INTO public_lib_facts (issuer_id, run_folder, run_digest, module, metric_key,
        period, source_locator, value_exact, unit, currency, lifecycle, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'published', ?)""",
        """UPDATE public_lib_facts SET value_exact = ?, unit = ?, currency = ?,
        lifecycle = 'published', updated_at = ? WHERE id = ?""",
    ),
    "host_private": (
        """SELECT id, value_exact, unit, currency, lifecycle FROM private_lib_facts
        WHERE issuer_id = ? AND run_folder = ? AND run_digest = ? AND module = ?
        AND metric_key = ? AND period = ? AND source_locator = ? ORDER BY id LIMIT 1""",
        """INSERT INTO private_lib_facts (issuer_id, run_folder, run_digest, module, metric_key,
        period, source_locator, value_exact, unit, currency, lifecycle, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'published', ?)""",
        """UPDATE private_lib_facts SET value_exact = ?, unit = ?, currency = ?,
        lifecycle = 'published', updated_at = ? WHERE id = ?""",
    ),
}


@dataclass(frozen=True)
class LibFact:
    """One exact, sourced fact selected by the trusted host."""

    issuer_id: str
    module: str
    metric_key: str
    period: str
    value_exact: str | None
    unit: str | None
    currency: str | None
    source_locator: str
    mnpi_label: Literal["public", "private"]


def _authority_db(files: Mapping[str, Path], name: str) -> sqlite3.Connection:
    if (path := files.get(name)) is None:
        raise StoreError("The projection authority is unavailable.")
    path = _checked_local_folder(path.parent) / path.name
    _check_database_paths(path)
    db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def _catalog_db(
    files: Mapping[str, Path], zone: TrustZone, *, read_only: bool = True
) -> sqlite3.Connection:
    if (path := files.get(_CATALOGS[zone])) is None:
        raise StoreError("The projection store is unavailable.")
    if zone == "host_private":
        _check_projection_folders(files)
        db = open_host_private(path.parent, read_only=read_only)
    else:
        db = open_shared_catalog(path.parent, read_only=read_only)
    db.row_factory = sqlite3.Row
    return db


def _engine_dir(files: Mapping[str, Path]) -> Path:
    return files["library.db"].absolute().parent.parent


def _check_projection_folders(files: Mapping[str, Path]) -> None:
    if (shared := files.get(SHARED_CATALOG_FILE)) is None:
        raise StoreError("The shared projection store is unavailable.")
    if (host := files.get(HOST_PRIVATE_FILE)) is None:
        return
    private = _checked_local_folder(host.parent)
    roots = {shared.parent, files.get("signal.db", shared).parent}
    if "library.db" in files:
        roots.add(_engine_dir(files).parent)
    for root in map(_checked_local_folder, roots):
        if _is_inside(private, root) or _is_inside(root, private):
            raise TrustZoneViolation("Projection store folders must be separate.")


def _signal_source(db: sqlite3.Connection, source_id: object) -> sqlite3.Row | None:
    row: sqlite3.Row | None = db.execute(
        """SELECT kind, url, ai_permitted, ai_epoch, shared_excerpt_permitted, excerpt_epoch
        FROM sources WHERE id = ? AND state = 'approved' AND kind != 'market'""",
        (source_id,),
    ).fetchone()
    return row


def _admitted_signal_is_current(
    files: Mapping[str, Path],
    admitted: AdmittedSignalSet,
    signal_db: sqlite3.Connection | None = None,
) -> bool:
    if not admitted.items:
        return True
    with ExitStack() as stack:
        db = signal_db
        if db is None:
            db = stack.enter_context(closing(_authority_db(files, "signal.db")))
            db.execute("BEGIN")
        identity = db.execute("SELECT value FROM meta WHERE key = 'store_id'").fetchone()
        if identity is None or identity[0] != admitted.signal_store_id:
            return False
        for item in admitted.items:
            source = _signal_source(db, item.source_id)
            if source is None or (source["kind"], source["url"]) != (
                item.source_kind,
                item.source_url,
            ):
                return False
            # CP-OS admits public filing metadata without the AI permission for story text.
            if item.source_kind == "filing":
                if item.used_excerpt:
                    return False
            elif not _signal_policy_matches(
                source,
                item.ai_epoch,
                item.excerpt_epoch,
                needs_excerpt=item.used_excerpt and item.source_kind == "vendor_email",
            ):
                return False
    return True


def _signal_policy_matches(
    source: sqlite3.Row, ai_epoch: object, excerpt_epoch: object, *, needs_excerpt: bool
) -> bool:
    return (source["ai_permitted"], source["ai_epoch"]) == (1, ai_epoch) and (
        not needs_excerpt
        or (source["shared_excerpt_permitted"], source["excerpt_epoch"]) == (1, excerpt_epoch)
    )


def _seal_bytes(path: Path, digest: object = None) -> bytes:
    path = _checked_local_folder(path.parent) / path.name
    _check_entry(path)
    fd = platform_io.regular_open(path, os.O_RDONLY | platform_io.flags("O_NONBLOCK"))
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(_MAX_SEAL_BYTES + 1)
    if len(raw) > _MAX_SEAL_BYTES or (
        digest is not None and hashlib.sha256(raw).hexdigest() != digest
    ):
        raise StoreError("The delivery seal bytes do not match the recorded digest.")
    return raw


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _seal_json(raw: bytes) -> dict[str, object]:
    obj = json.loads(raw, object_pairs_hook=_unique_keys)
    if not isinstance(obj, dict):
        raise StoreError("A seal must be a JSON object.")
    return obj


def _receipt_authority(manifest: Mapping[str, object]) -> AdmittedSignalSet:
    if (
        manifest.get("signal_authority_schema") != "signal_authority/1"
        or manifest.get("legacy_signal_origins", {}) != {}
    ):
        raise StoreError("The delivery manifest lacks current Signal provenance.")
    return AdmittedSignalSet.from_dict(manifest.get("signal_authority"))


def _children(folder: Path) -> list[Path]:
    try:
        return list(_checked_local_folder(folder).iterdir())
    except FileNotFoundError:
        return []


def _check_attempt(stem: Path, admitted: AdmittedSignalSet, response_sha: str = "") -> None:
    review = _seal_json(_seal_bytes(stem.with_suffix(".review.json")))
    pin = review.get("signal_authority_sha256")
    if not isinstance(pin, str) or (response_sha and review.get("response_sha256") != response_sha):
        raise StoreError("The delivery references an unsealed attempt.")
    attempt = AdmittedSignalSet.from_dict(
        _seal_json(_seal_bytes(stem.with_suffix(SIGNAL_AUTHORITY_NOTE), pin))
    )
    if attempt.union(admitted) != admitted:
        raise StoreError("The attempt's Signal authority contradicts the delivery.")


def _check_requests(directory: Path, handoffs: object, admitted: AdmittedSignalSet) -> None:
    if not isinstance(handoffs, dict):
        raise StoreError("The delivery handoff index is invalid.")
    # Only selected attempts contribute to a real delivery's aggregate.
    for module, entry in handoffs.items():
        rel = entry.get("path", "") if isinstance(entry, dict) else ""
        match = _ATTEMPT.fullmatch(rel.replace("\\", "/")) if isinstance(rel, str) else None
        if match is None or match[2] != module:
            raise StoreError("The delivery attempt path is invalid.")
        digest = entry.get("sha256")
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise StoreError("The delivery attempt response digest is invalid.")
        _check_attempt(directory / match[1], admitted, digest)
    for module_dir in _children(directory / "requests"):
        news = module_dir.name == "CP-NEWS"
        if module_dir.name in handoffs or (handoffs and not news):
            continue
        attempts = {
            sidecar.with_name(sidecar.name.split(".", 1)[0])
            for fingerprint in _children(module_dir)
            for sidecar in _children(fingerprint)
            if sidecar.name.endswith((SIGNAL_AUTHORITY_NOTE, ".review.json"))
        }
        if news and not attempts:
            raise StoreError("The delivery contains unsealed CP-NEWS evidence.")
        for attempt in attempts:
            _check_attempt(attempt, admitted)


def _seal_authority(run_dir: Path, digest: str) -> AdmittedSignalSet:
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        raise StoreError("A delivery seal requires its SHA-256 digest.")
    manifest = _seal_json(_seal_bytes(run_dir / f"delivery-{digest}.json", digest))
    admitted = _receipt_authority(manifest)
    for folder in (run_dir, *_children(run_dir / "deliveries")):
        if folder != run_dir and not folder.is_dir() and not folder.is_symlink():
            continue
        try:
            raw = _seal_bytes(folder / "delivery.json")
        except FileNotFoundError:
            continue
        if _receipt_authority(_seal_json(raw)) != admitted:
            raise StoreError("The inner delivery receipt contradicts the delivery seal.")
    _check_requests(run_dir, manifest.get("handoffs", {}), admitted)
    return admitted


def _verify_seal(
    files: Mapping[str, Path],
    run_dir: Path,
    digest: str,
    signal_db: sqlite3.Connection | None = None,
) -> None:
    try:
        admitted = _seal_authority(run_dir, digest)
        if not _admitted_signal_is_current(files, admitted, signal_db):
            raise StoreError("The delivery seal's Signal authority is no longer current.")
    except _BAD_SEALS as error:
        raise StoreError("The delivery seal could not be verified.") from error


def _fact_key(fact: LibFact, run_dir: Path, digest: str) -> tuple[str, ...]:
    origin = (fact.issuer_id, run_dir.name, digest, fact.module)
    return (*origin, fact.metric_key, fact.period, fact.source_locator)


def _put_facts(
    db: sqlite3.Connection, zone: TrustZone, run_dir: Path, digest: str, facts: list[LibFact]
) -> None:
    find, insert, update = _FACT_WRITES[zone]
    updated_at = datetime.now(UTC).isoformat()
    for fact in facts:
        key = _fact_key(fact, run_dir, digest)
        current = db.execute(find, key).fetchone()
        values = (fact.value_exact, fact.unit, fact.currency)
        if current is None:
            db.execute(insert, (*key, *values, updated_at))
        elif current["lifecycle"] == "staged" or (
            current["lifecycle"] == "published" and tuple(current)[1:4] != values
        ):
            db.execute(update, (*values, updated_at, current["id"]))


def publish_run_facts(
    files: Mapping[str, Path], run_dir: Path, delivery_sha256: str, facts: Iterable[LibFact]
) -> None:
    """Publish exact facts after checking the delivery seal and live source policy."""
    _check_projection_folders(files)
    try:
        _verify_seal(files, run_dir, delivery_sha256)
    except (OSError, sqlite3.Error) as error:
        raise StoreError("The delivery seal could not be verified.") from error
    batches: dict[TrustZone, list[LibFact]] = {"shared_catalog": [], "host_private": []}
    for fact in facts:
        module = fact.module
        if not isinstance(module, str) or not module or module != module.strip().upper():
            raise StoreError("A fact must have a canonical module name.")
        if fact.mnpi_label not in ("public", "private"):
            raise StoreError("A fact must have an explicit public or private label.")
        batches["shared_catalog" if fact.mnpi_label == "public" else "host_private"].append(fact)
    private = batches["host_private"]
    if private and HOST_PRIVATE_FILE not in files:
        raise StoreError("The private projection store is unavailable.")
    if not any(batches.values()):
        return
    # Match the backup barrier's path order when taking both projection write locks.
    zones = sorted(
        (zone for zone in batches if zone == "shared_catalog" or private),
        key=lambda zone: os.fspath(files[_CATALOGS[zone]].resolve()),
    )
    with ExitStack() as stack:
        stores = {}
        for zone in zones:
            db = stack.enter_context(closing(_catalog_db(files, zone, read_only=False)))
            stack.enter_context(db)
            db.execute("BEGIN IMMEDIATE")
            stores[zone] = db
        public = stores["shared_catalog"]
        _put_facts(public, "shared_catalog", run_dir, delivery_sha256, batches["shared_catalog"])
        if private:
            public.executemany(
                """DELETE FROM public_lib_facts WHERE run_folder = ? AND run_digest = ?
                AND module = ? AND metric_key = ? AND period = ? AND source_locator = ?""",
                (_fact_key(fact, run_dir, delivery_sha256)[1:] for fact in private),
            )
            public.commit()
            _put_facts(stores["host_private"], "host_private", run_dir, delivery_sha256, private)


def _signal_is_current(db: sqlite3.Connection, row: sqlite3.Row) -> bool:
    source = _signal_source(db, row["source_id"])
    excerpt = row["excerpt"]
    return (
        source is not None
        and source["kind"] == row["kind"]
        and (excerpt is None or isinstance(excerpt, str))
        and _signal_policy_matches(
            source,
            row["ai_epoch"],
            row["excerpt_epoch"],
            needs_excerpt=bool(excerpt) or source["kind"] == "vendor_email",
        )
    )


def _note_is_current(db: sqlite3.Connection, row: sqlite3.Row) -> bool:
    live = db.execute(
        """SELECT idea_id, mnpi_label, owner_id FROM research_notes
        WHERE idea_id = ? AND status = 'published'""",
        (row["note_id"],),
    ).fetchone()
    return live is not None and (str(live[0]), live[1], str(live[2])) == (
        str(row["note_id"]),
        row["mnpi_label"],
        str(row["owner_id"]),
    )


def _legacy_note_is_current(db: sqlite3.Connection, row: sqlite3.Row) -> bool:
    if not _note_is_current(db, row):
        return False
    operations = db.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='pub_operations'"
    ).fetchone()
    if operations is None:
        return True
    match = db.execute(
        "SELECT 1 FROM pub_operations WHERE note_id = ?", (row["note_id"],)
    ).fetchone()
    return match is None


def _read_search(files: Mapping[str, Path], zone: TrustZone, query: str) -> list[dict[str, object]]:
    match = sanitize_fts5_query(query)
    if not match:
        return []
    if zone == "host_private":
        authority, current = "iq.db", _legacy_note_is_current
        select = """SELECT * FROM fts_notes WHERE fts_notes MATCH ? AND mnpi_label = 'public'
            ORDER BY rank, rowid"""
    else:
        authority, current = "signal.db", _signal_is_current
        select = "SELECT * FROM fts_signal WHERE fts_signal MATCH ? ORDER BY rank, rowid"
    try:
        with (
            closing(_catalog_db(files, zone)) as catalog,
            closing(_authority_db(files, authority)) as live,
        ):
            rows = catalog.execute(select, (match,)).fetchall()
            live.execute("BEGIN")
            return [dict(row) for row in rows if current(live, row)]
    except _READ_ERRORS as error:
        _LOG.warning("Search projection %s withheld (%s).", zone, type(error).__name__)
        return []


def read_signal(files: Mapping[str, Path], query: str) -> list[dict[str, object]]:
    """Search Signal using literal terms, then check live source permissions."""
    return _read_search(files, "shared_catalog", query)


def read_notes(files: Mapping[str, Path], query: str) -> list[dict[str, object]]:
    """Search legacy public Notes that have no recorded publication audience."""
    return _read_search(files, "host_private", query)


class _LiveRuns:
    """Check each run against its Library row, disk seal and live Signal authority."""

    def __init__(
        self,
        files: Mapping[str, Path],
        db: sqlite3.Connection,
        signal_db: sqlite3.Connection | None = None,
    ) -> None:
        self._files = files
        self._db = db
        self._signal_db = signal_db
        self._runs = _engine_dir(files) / "runs"
        self._checked: dict[str, sqlite3.Row | None] = {}

    def _load(self, folder: str) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self._db.execute(
            """SELECT NULLIF(issuer_id, '') AS issuer_id, NULLIF(issuer_key, '') AS issuer_key,
                manifest_sha256,
                json_extract(run_summary_json, '$._publisher.payload.run.forecastWithheld') AS held,
                json_extract(run_summary_json, '$.payload.run.forecastWithheld') AS nested_hold,
                json_extract(run_summary_json, '$.forecastWithheld') AS direct_hold
            FROM runs WHERE folder = ? AND publication_verified = 1
                AND CASE WHEN json_valid(run_summary_json)
                    THEN json_type(run_summary_json) = 'object' ELSE 0 END""",
            (folder,),
        ).fetchone()
        if row is None or not isinstance(digest := row["manifest_sha256"], str):
            return None
        try:
            _verify_seal(self._files, self._runs / folder, digest, self._signal_db)
        except StoreError:
            _LOG.warning("Run projection withheld because its delivery seal is unverified.")
            return None
        return row

    def allows(self, row: sqlite3.Row, *, forecast_sensitive: bool) -> bool:
        folder = row["run_folder"]
        bad = not isinstance(folder, str) or not folder or folder.startswith(".")
        if bad or ntpath.isreserved(folder) or ntpath.basename(folder) != folder:
            return False
        if folder not in self._checked:
            self._checked[folder] = self._load(folder)
        live, issuer_id = self._checked[folder], row["issuer_id"]
        return (
            live is not None
            and row["run_digest"] == live["manifest_sha256"]
            and isinstance(issuer_id, str)
            and issuer_id.strip() != ""
            and issuer_id in (live["issuer_id"], live["issuer_key"])
            and not (
                forecast_sensitive and (live["held"] or live["nested_hold"] or live["direct_hold"])
            )
        )


def _is_model(module: object) -> bool:
    return isinstance(module, str) and module.strip().upper() == "CP-MODEL"


def read_lib_facts(
    files: Mapping[str, Path], trust_zone: TrustZone, issuer_id: str
) -> list[dict[str, object]]:
    """Read current facts. The host caller must authorize access to a private issuer."""
    if trust_zone == "host_private":
        select = """SELECT * FROM private_lib_facts
            WHERE issuer_id = ? AND lifecycle = 'published' ORDER BY id"""
    else:
        select = """SELECT * FROM public_lib_facts
            WHERE issuer_id = ? AND lifecycle = 'published' ORDER BY id"""
    try:
        with (
            closing(_catalog_db(files, trust_zone)) as catalog,
            closing(_authority_db(files, "library.db")) as library,
        ):
            rows = catalog.execute(select, (issuer_id,)).fetchall()
            library.execute("BEGIN")
            runs = _LiveRuns(files, library)
            return [
                dict(row)
                for row in rows
                if runs.allows(row, forecast_sensitive=_is_model(row["module"]))
            ]
    except _READ_ERRORS as error:
        _LOG.warning("Library fact projection withheld (%s).", type(error).__name__)
        return []
