"""Capture review events from licensed Signal stories and verified replacements."""

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Context, Decimal, localcontext
from pathlib import Path
from uuid import uuid4

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import monitoring_lineage as lineage
from deploy_workflow.iq import monitoring_schema, signal_carry, staleness, thesis
from deploy_workflow.iq.publication_service import Refused
from deploy_workflow.signal import store
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import issuer_grant_key

ChronologySync = Callable[[sqlite3.Connection, sqlite3.Connection, int, datetime], bool]
MONITORING_ERRORS = (
    sqlite3.Error,
    signal_carry.NoLongerPermitted,
    OSError,
    RuntimeError,
    LookupError,
    ValueError,
    TypeError,
    AttributeError,
    ArithmeticError,
)
_SPREAD = "signal_spread"
_TERMS = "executed_terms"
_FORWARD = "forward"
_BACKFILL = "backfill"
type _Dbs = tuple[sqlite3.Connection, sqlite3.Connection]
type _Scope = tuple[int, int, int, str, str | None]
type _Window = tuple[int, int, int, datetime, datetime | None]


@dataclass(frozen=True)
class MonitoringContext:
    iq: sqlite3.Connection
    host: sqlite3.Connection
    signal_root: Path
    now: Callable[[], datetime]
    chronology_sync: ChronologySync | None = None


@dataclass
class _Cursor:
    last_scan_story_id: int = 0
    max_published_at: str | None = None
    backfill_after_id: int = 0
    backfill_upper_id: int = 0
    next_pass: str = _FORWARD


def story_digest_v1(store_id: str, canonical_issuer: str, row: sqlite3.Row) -> str:
    identity = ("id", "source_id", "title", "link", "link_key", "title_key")
    stamps = ("published_at", "fetched_at")
    keys = (*identity, *stamps, "summary", "category", "display_only_url", "fetch_eligible")
    values = [store_id, canonical_issuer, *(row[key] for key in keys)]
    raw = json.dumps(values, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def job_status(iq: sqlite3.Connection) -> list[sqlite3.Row]:
    """Read operational status for the Admin caller."""
    return list(iq.execute("SELECT * FROM monitoring_jobs ORDER BY job_name"))


def _set_paused(ctx: MonitoringContext, name: str, *, paused: bool) -> None:
    with write_transaction(ctx.iq):
        if not lineage.monitoring_writes_enabled(ctx.host):
            raise Refused(503, "monitoring_writes_disabled")
        sql = """INSERT INTO monitoring_jobs(job_name,cursor_json,updated_at,paused)
                 VALUES (?, '{}', ?2, ?3) ON CONFLICT(job_name) DO UPDATE SET
                 paused = ?3, updated_at = ?2, last_error = CASE WHEN ?3 THEN last_error END,
                 retry_count = CASE WHEN ?3 THEN retry_count ELSE 0 END"""
        ctx.iq.execute(sql, (name, utc_text(ctx.now()), paused))


def pause_job(ctx: MonitoringContext, name: str) -> None:
    _set_paused(ctx, name, paused=True)


def resume_job(ctx: MonitoringContext, name: str) -> None:
    _set_paused(ctx, name, paused=False)


def _halted(iq: sqlite3.Connection, name: str) -> bool:
    sql = """SELECT 1 FROM monitoring_jobs WHERE job_name = ?
             AND (paused OR retry_count >= max_retries)"""
    return iq.execute(sql, (name,)).fetchone() is not None


def _run_job(
    ctx: MonitoringContext, name: str, run: Callable[[datetime], int], *, background: bool = False
) -> int:
    error: Exception | None = None
    count, iq = 0, ctx.iq
    with write_transaction(iq), write_transaction(ctx.host):
        if not lineage.monitoring_writes_enabled(ctx.host):
            if background:
                return 0
            raise Refused(503, "monitoring_writes_disabled")
        if (background and not monitoring_schema.has_monitoring_tables(iq)) or _halted(iq, name):
            return 0
        now = ctx.now()
        at = utc_text(now)
        sql = """INSERT OR IGNORE INTO monitoring_jobs(job_name, cursor_json, updated_at)
                 VALUES (?, '{}', ?)"""
        iq.execute(sql, (name, at))
        # Retain the write lock while recording the failure of the rolled-back attempt.
        iq.execute("SAVEPOINT capture")
        try:
            count = run(now)
        except MONITORING_ERRORS as caught:
            iq.execute("ROLLBACK TO capture")
            error = caught
        iq.execute("RELEASE capture")
        sql = """UPDATE monitoring_jobs SET last_error = ?1, updated_at = ?2,
                 last_success_at = CASE WHEN ?1 IS NULL THEN ?2 ELSE last_success_at END,
                 retry_count = CASE WHEN ?1 IS NULL THEN 0
                               ELSE min(retry_count + 1, max_retries) END WHERE job_name = ?3"""
        iq.execute(sql, (type(error).__name__ if error is not None else None, at, name))
    if error is not None:
        raise error
    return count


def _roots(ctx: MonitoringContext, now: datetime, note_id: int | None = None) -> Iterator[int]:
    sql = """SELECT idea_id FROM research_notes WHERE supersedes_id IS NULL
             AND status IN ('published', 'superseded', 'withdrawn') ORDER BY idea_id"""
    iq = ctx.iq
    roots = (
        [r[0] for r in iq.execute(sql)] if note_id is None else [lineage.lineage_root(iq, note_id)]
    )
    for root in roots:
        if ctx.chronology_sync is None or ctx.chronology_sync(ctx.iq, ctx.host, root, now):
            yield root


def _host_seq(host: sqlite3.Connection, root_id: int) -> int:
    table = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'note_lineage_order'"
    sql = "SELECT COALESCE(MAX(seq), 0) FROM note_lineage_order WHERE lineage_root_id = ?"
    return int(host.execute(sql, (root_id,)).fetchone()[0]) if host.execute(table).fetchone() else 0


def _insert(dbs: _Dbs, key: str, scope: _Scope, evidence: dict[str, object], at: str) -> int:
    iq, host = dbs
    event_id = uuid4().hex
    values = (event_id, *scope[:3], key.partition(":")[0], key, *scope[3:])
    sql = """INSERT OR IGNORE INTO review_events(event_id, lineage_root_id, origin_note_id,
             current_note_id, trigger_kind, idempotency_key, issuer_id, instrument_id,
             scope_level, status, reason_summary, evidence_json, opened_at, updated_at)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?)"""
    level = "issuer" if scope[4] is None else "instrument"
    inserted = iq.execute(sql, (*values, level, evidence["summary"], json.dumps(evidence), at, at))
    if inserted.rowcount:
        sql = """INSERT INTO review_event_history(event_id, to_status, note_id, detail_json,
                                                  recorded_at) VALUES (?, 'open', ?, ?, ?)"""
        detail = {"prev_rev": 0, "new_rev": 1, "host_seq": _host_seq(host, scope[0])}
        iq.execute(sql, (event_id, scope[2], json.dumps(detail, separators=(",", ":")), at))
    return inserted.rowcount


def _story_ids(db: sqlite3.Connection, cursor: _Cursor, limit: int) -> list[int]:
    upper = cursor.backfill_upper_id or cursor.last_scan_story_id
    after = cursor.backfill_after_id
    sql = "SELECT id FROM stories WHERE id > ? AND id <= ? ORDER BY id LIMIT ?"
    backfill = [row[0] for row in db.execute(sql, (after, upper, max(1, limit // 2)))]
    forward_limit = max(1, limit - limit // 2) if backfill else limit
    forward_sql = "SELECT id FROM stories WHERE id > ? ORDER BY id LIMIT ?"
    bounds = (cursor.last_scan_story_id, forward_limit)
    forward = [row[0] for row in db.execute(forward_sql, bounds)]
    if limit == 1 and forward and backfill:
        if cursor.next_pass == _FORWARD:
            backfill = []
        else:
            forward = []
    if forward:
        cursor.last_scan_story_id = forward[-1]
        cursor.next_pass = _BACKFILL
    if backfill:
        after = backfill[-1]
        cursor.next_pass = _FORWARD
    if not db.execute(sql, (after, upper, 1)).fetchone():
        after, upper = 0, cursor.last_scan_story_id
    cursor.backfill_after_id, cursor.backfill_upper_id = after, upper
    return forward + backfill


def _windows(ctx: MonitoringContext, now: datetime) -> dict[str, list[_Window]]:
    windows: dict[str, list[_Window]] = defaultdict(list)
    for root in _roots(ctx, now):
        if (tip := lineage.effective_delivered_edition(ctx.iq, ctx.host, root)) is None:
            continue
        chain = lineage.delivered_chain(ctx.iq, ctx.host, root)
        for edition, successor in zip(chain, (*chain[1:], None), strict=True):
            start = staleness._aware_timestamp(edition.version_created_at)
            end = staleness._aware_timestamp(successor.published_at) if successor else None
            version = thesis.latest_version(ctx.iq, edition.note_id)
            if start is None or (successor and end is None) or version is None:
                continue
            for issuer in set(map(issuer_grant_key, version.issuers)):
                windows[issuer].append((root, edition.note_id, tip.note_id, start, end))
    return windows


def _spread(row: sqlite3.Row, threshold: Decimal, identity: str, issuer: str) -> dict[str, object]:
    moves = staleness._MOVE.finditer(row["summary"])
    match = next(moves, None)
    if match is None or next(moves, None) is not None:
        return {}
    before, after = (Decimal(level.replace("−", "-")) for level in match.groups())
    with localcontext(Context(prec=38)):
        delta = after - before
        if delta.copy_abs() <= threshold:
            return {}
        levels = (before, after, delta)
        old, new, move = (format((value or Decimal(0)).normalize(), "f") for value in levels)
    day = re.search(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b", row["summary"])
    source = (row["source_id"], row["kind"], row["url"], True)
    carried = signal_carry.Carried(*source, row["ai_epoch"], row["excerpt_epoch"], identity)
    return {
        "story_id": row["id"],
        "published_at": row["published_at"],
        "observation_date": day[0] if day else None,
        "before_bps": old,
        "after_bps": new,
        "delta_bps": move,
        "source_ref": "Signal",
        "summary": f"Spread moved from {old} to {new} bps.",
        "story_digest_v1": story_digest_v1(identity, issuer, row),
        "carried_sources": [asdict(carried)],
    }


def _capture(
    ctx: MonitoringContext, db: sqlite3.Connection, ids: str, identity: str, now: datetime
) -> int:
    sql = """SELECT s.*, i.library_key, src.kind, src.url, src.ai_epoch, src.excerpt_epoch
             FROM stories s JOIN sources src ON src.id = s.source_id
             JOIN issuer_stories link ON link.story_id = s.id
             JOIN issuers i ON i.id = link.issuer_id
             WHERE s.id IN (SELECT value FROM json_each(?))
               AND i.library_key IS NOT NULL AND length(trim(i.library_key)) > 0
               AND src.state = 'approved' AND src.kind NOT IN ('filing', 'market')
               AND src.ai_permitted = 1 AND src.shared_excerpt_permitted = 1"""
    threshold, windows = staleness._threshold(ctx.host), _windows(ctx, now)
    count, at = 0, utc_text(now)
    for row in db.execute(sql, (ids,)):
        story_at = staleness._aware_timestamp(row["published_at"])
        if not (raw := row["library_key"]) or not raw.strip() or story_at is None:
            continue
        issuer = issuer_grant_key(raw)
        if issuer not in windows or not (evidence := _spread(row, threshold, identity, issuer)):
            continue
        for root, origin, current, start, end in windows[issuer]:
            if start <= story_at and (end is None or story_at <= end):
                key = f"signal_spread:{root}:{issuer}:{identity}:{row['id']}"
                scope = (root, origin, current, issuer, None)
                count += _insert((ctx.iq, ctx.host), key, scope, evidence, at)
    return count


def _scan(ctx: MonitoringContext, now: datetime, limit: int) -> int:
    if limit < 1:
        raise ValueError("batch_limit must be positive")
    iq = ctx.iq
    sql = "SELECT cursor_json FROM monitoring_jobs WHERE job_name = 'signal_spread'"
    cursor = _Cursor(**json.loads(iq.execute(sql).fetchone()[0]))
    with closing(signal_carry.open_signal_ro(ctx.signal_root)) as db, read_transaction(db):
        identity = store.get_meta(db, "store_id")
        if identity is None or not re.fullmatch(r"[0-9a-f]{16}", identity):
            raise ValueError("Invalid Signal store identity")
        ids = json.dumps(_story_ids(db, cursor, limit))
        latest = staleness._aware_timestamp(cursor.max_published_at)
        spans = "SELECT published_at FROM stories WHERE id IN (SELECT value FROM json_each(?))"
        for (stamp,) in db.execute(spans, (ids,)):
            instant = staleness._aware_timestamp(stamp)
            if instant is not None and (latest is None or instant > latest):
                latest, cursor.max_published_at = instant, stamp
        count = _capture(ctx, db, ids, identity, now)
    sql = "UPDATE monitoring_jobs SET cursor_json = ? WHERE job_name = 'signal_spread'"
    iq.execute(sql, (json.dumps(asdict(cursor)),))
    return count


def run_signal_spread_scan(ctx: MonitoringContext, *, batch_limit: int = 100) -> int:
    return _run_job(ctx, _SPREAD, lambda now: _scan(ctx, now, batch_limit))


def on_signal_updated(ctx: MonitoringContext) -> None:
    _run_job(ctx, _SPREAD, lambda now: _scan(ctx, now, 100), background=True)


def evaluate_executed_terms_in_tx(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    *,
    root_id: int,
    now: datetime,
    replacement_id: str | None = None,
) -> int:
    """Evaluate under the caller's IQ write lock after chronology synchronization."""
    if _halted(iq, _TERMS) or not lineage.monitoring_writes_enabled(host):
        return 0
    if (tip := lineage.effective_delivered_edition(iq, host, root_id)) is None:
        return 0
    sql = "SELECT doc_pins_json FROM monitoring_publish_ops WHERE note_id = ?"
    raw = next(iq.execute(sql, (tip.note_id,)), ("[]",))[0]
    sql = """SELECT r.replacement_id, r.preliminary_doc_id, r.executed_doc_id, r.summary,
                    pre.evidence_url AS preliminary_url, exe.evidence_url AS executed_url
             FROM doc_replacements r JOIN doc_versions pre ON pre.doc_id = r.preliminary_doc_id
             JOIN doc_versions exe ON exe.doc_id = r.executed_doc_id
             WHERE (r.preliminary_doc_id, r.issuer_id, r.instrument_id) = (?, ?, ?)
               AND (?4 IS NULL OR r.replacement_id = ?4)"""
    count, at = 0, utc_text(now)
    for pin in lineage.parse_frozen_doc_pins(raw) or ():
        if pin.role != "current_basis":
            continue
        scope = (root_id, tip.note_id, tip.note_id, pin.issuer_id, pin.instrument_id)
        for row in iq.execute(sql, (*pin[:3], replacement_id)):
            key = f"executed_terms:{root_id}:{row['replacement_id']}"
            evidence = dict(row) | {"bound_claim_id": pin.claim_id}
            count += _insert((iq, host), key, scope, evidence, at)
    return count


def evaluate_executed_terms(
    ctx: MonitoringContext, *, replacement_id: str | None = None, note_id: int | None = None
) -> int:
    def run(now: datetime) -> int:
        return sum(
            evaluate_executed_terms_in_tx(
                ctx.iq, ctx.host, root_id=root, now=now, replacement_id=replacement_id
            )
            for root in _roots(ctx, now, note_id)
        )

    return _run_job(ctx, _TERMS, run)
