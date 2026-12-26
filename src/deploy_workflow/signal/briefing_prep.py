"""Briefing candidate retrieval, §2.5 entitlement matrix, RRF fusion, and web search."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlsplit

from deploy_workflow import reference_portfolios
from deploy_workflow.accounts import store as acct_store
from deploy_workflow.accounts import watchlists
from deploy_workflow.intel import email_parsers, fusion, grounding, leak_guard, windows
from deploy_workflow.research import weblookup, websearch
from deploy_workflow.signal import ai_ledger, briefings, store
from deploy_workflow.signal.fold import link_key
from deploy_workflow.signal.store import FILING, MARKET, VENDOR_EMAIL

log = logging.getLogger(__name__)
SUMMARY_LIMIT, TITLE_LIMIT, MAX_BRIEFING_WEB_SEARCHES = 300, 500, 8
MAX_ITEMS_IN_PROMPT, MAX_TOPIC_QUERY_CHARS = 40, 120
_NO_USABLE_WEB_RESULT = "no usable result"
_TOK_RE = re.compile(r"[a-z0-9]{2,}")
_KIND_TO_CAT = {"rating action": "rating_action", "regulatory case": "regulator_decision"}


@dataclass(frozen=True)
class Candidate:
    story_id: int
    title: str
    prompt_summary: str
    prompt_why: str | None
    link: str
    published_at: str
    published_utc: datetime
    source_name: str
    category: str | None
    admitted: ai_ledger.AdmittedSource
    event_category: str
    publisher_family: str
    corroborators: tuple[fusion.Corroborator, ...] = ()


@dataclass(frozen=True)
class WebItem:
    item_id: str
    title: str
    snippet: str
    published_date: str | None
    source_host: str
    url: str


@dataclass(frozen=True)
class BriefingContext:
    claim: ai_ledger.BriefingClaim
    caller: briefings.ScopePrincipal
    briefing: sqlite3.Row
    store_id: str
    window: windows.DateWindow | None
    markets: tuple[str, ...]
    issuers: tuple[str, ...] | None
    scope_label: str


def _briefing_source_ok(db: sqlite3.Connection, src: ai_ledger.AdmittedSource) -> bool:
    sql = (
        "SELECT state, kind, url, ai_permitted, shared_excerpt_permitted, ai_epoch, excerpt_epoch"
        " FROM sources WHERE id = ?"
    )
    row = db.execute(sql, (src.source_id,)).fetchone()
    if row is None or row[0] != "approved" or row[1] == MARKET:
        return False
    if (row[1], row[2]) != (src.source_kind, src.source_url):
        return False
    if row[1] == FILING:
        return True
    if (int(row[3]), int(row[5])) != (1, src.ai_epoch):
        return False
    if row[1] == VENDOR_EMAIL and src.used_excerpt:
        return (int(row[4]), int(row[6])) == (1, src.excerpt_epoch)
    return True


def verify_briefing_sources(
    db: sqlite3.Connection,
    expected_store_id: str | None,
    sources: Sequence[ai_ledger.AdmittedSource],
) -> None:
    """Verify store identity and briefing source entitlements, preserving filing metadata."""
    live = store.get_meta(db, "store_id")
    bad_store = not live or (expected_store_id is not None and live != expected_store_id)
    if bad_store or any(not _briefing_source_ok(db, src) for src in sources):
        raise ai_ledger.SourceRevoked("source sharing or AI permission revoked")


def resolve_briefing_window(row: sqlite3.Row, now: datetime) -> windows.DateWindow | None:
    anchor, preset = now.astimezone(UTC).date(), str(row["window_preset"])
    if preset != "custom":
        return windows.resolve_window(preset, anchor)
    d_from = date.fromisoformat(str(row["date_from"]))
    d_to = date.fromisoformat(str(row["date_to"]))
    if d_from > anchor:
        return None
    return windows.resolve_window("custom", anchor, from_date=d_from, to_date=min(d_to, anchor))


def effective_markets(row: sqlite3.Row) -> tuple[str, ...] | None:
    raw = tuple(str(m) for m in json.loads(str(row["markets"])))
    if row["scope_kind"] != "market":
        return raw
    mkt = str(row["scope_ref"])
    return None if (raw and mkt not in raw) else (mkt,)


def scope_label(kind: str, issuers: tuple[str, ...] | None, ref: str) -> str:
    if kind in ("private_watchlist", "private_fund", "shared_watchlist", "shared_portfolio"):
        return f"Selected public issuers ({0 if issuers is None else len(issuers)})"
    if kind == "public_issuer":
        return f"Public issuer: {ref}"
    return f"Market: {ref}" if kind == "market" else "Desk all"


def resolve_scope_issuers(
    caller: briefings.ScopePrincipal,
    row: sqlite3.Row,
    scope_provider: briefings.ScopeProvider | None,
) -> tuple[bool, tuple[str, ...] | None]:
    kind, ref = str(row["scope_kind"]), str(row["scope_ref"])
    try:
        if not briefings._can_read(scope_provider, caller, kind, ref):
            return False, None
        if kind in ("desk_all", "market"):
            return True, None
        if scope_provider is not None:
            strict_fn = getattr(scope_provider, "resolve_issuers_strict", None)
            resolved = (
                strict_fn(caller, kind, ref)
                if callable(strict_fn)
                else scope_provider.resolve_issuers(caller, kind, ref)
            )
            return (False, None) if resolved is None else (True, resolved)
        if kind == "public_issuer" and briefings.valid_public_ref(kind, ref):
            return True, (ref,)
        return False, None
    except (
        briefings.ScopeResolutionError,
        reference_portfolios.StoreError,
        watchlists.WatchlistError,
        acct_store.StoreError,
        sqlite3.Error,
        OSError,
        ValueError,
    ) as err:
        log.warning("scope resolution failed for %s (%s): %s", kind, ref, type(err).__name__)
        raise briefings.ScopeResolutionError("scope unavailable") from err


def _publisher_family(kind: str, source_url: str, source_name: str) -> str:
    if kind == VENDOR_EMAIL:
        dom = source_url.removeprefix("vendor-email://").strip().lower()
        return email_parsers.VENDOR_FAMILY_BY_DOMAIN.get(dom, dom or source_name.lower())
    return urlsplit(source_url).netloc.lower() or source_name.strip().lower()


def _event_category(row: sqlite3.Row) -> str:
    kind = str(row["source_kind"])
    fixed = {
        FILING: "official_filing",
        "regulator": "regulator_decision",
        "ratings": "rating_action",
    }
    if kind in fixed:
        return fixed[kind]
    if isinstance(ai_kind := row["ai_kind"], str) and ai_kind in _KIND_TO_CAT:
        return _KIND_TO_CAT[ai_kind]
    cat = row["category"]
    return cat if (isinstance(cat, str) and cat in fusion.CATEGORY_MULTIPLIER) else "commentary"


def _parse_utc(text: str) -> datetime:
    dt = datetime.fromisoformat(text)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _issuer_entities(
    db: sqlite3.Connection, scope_issuers: Sequence[str]
) -> tuple[list[grounding.IssuerEntity], set[int]]:
    wanted = {name.casefold() for name in scope_issuers if name.strip()}
    if not wanted:
        return [], set()
    entities, matched_db_ids, seen_names = [], set[int](), set[str]()
    for r in db.execute("SELECT id, name, aliases, cik FROM issuers").fetchall():
        aliases = tuple(str(a) for a in json.loads(str(r["aliases"])))
        names_cf = {str(r["name"]).casefold(), *(a.casefold() for a in aliases)}
        if names_cf & wanted:
            matched_db_ids.add(int(r["id"]))
            seen_names.update(names_cf)
            entities.append(
                grounding.IssuerEntity(f"db:{r['id']}", str(r["name"]), aliases, (), (), r["cik"])
            )
    for raw in scope_issuers:
        if raw.strip() and raw.casefold() not in seen_names:
            entities.append(grounding.IssuerEntity(f"raw:{raw}", raw))
    story_ids: set[int] = set()
    if matched_db_ids:
        linked = db.execute(
            "SELECT story_id FROM issuer_stories"
            " WHERE issuer_id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(matched_db_ids)),),
        ).fetchall()
        story_ids.update(int(r[0]) for r in linked)
    return entities, story_ids


def _matches_topic(query: str, title: str, summary: str, why: str | None) -> bool:
    cleaned = query.strip().casefold()
    if not cleaned:
        return True
    hay = " ".join(part for part in (title, summary, why or "") if part).casefold()
    tokens = _TOK_RE.findall(cleaned)
    return all(tok in hay for tok in tokens) if tokens else cleaned in hay


def _corroborators_map(
    db: sqlite3.Connection, story_ids: Sequence[int]
) -> dict[int, tuple[fusion.Corroborator, ...]]:
    if not story_ids:
        return {}
    sql = (
        "SELECT d.story_id, d.duplicate_source_id, src.name, src.kind, src.url"
        " FROM story_duplicates d JOIN sources src ON src.id = d.duplicate_source_id"
        " WHERE d.story_id IN (SELECT value FROM json_each(?)) ORDER BY d.duplicate_source_id"
    )
    out: dict[int, list[fusion.Corroborator]] = {}
    for r in db.execute(sql, (json.dumps(list(story_ids)),)).fetchall():
        sid = int(r["story_id"])
        fam = _publisher_family(str(r["kind"]), str(r["url"]), str(r["name"]))
        out.setdefault(sid, []).append(
            fusion.Corroborator(f"dup:{sid}:{r['duplicate_source_id']}", fam, "", f"story:{sid}")
        )
    return {k: tuple(v) for k, v in out.items()}


def _build_candidate(row: sqlite3.Row, corrs: tuple[fusion.Corroborator, ...]) -> Candidate:
    kind, ex_ok = str(row["source_kind"]), bool(row["shared_excerpt_permitted"])
    if kind == FILING:
        p_sum, p_why, link, used_ex = "", None, str(row["link"]), False
    elif kind == VENDOR_EMAIL:
        link = ""
        if not ex_ok:
            p_sum, p_why, used_ex = "", None, False
        else:
            p_sum = str(row["summary"])[:SUMMARY_LIMIT]
            p_why = None if row["ai_why"] is None else str(row["ai_why"])
            used_ex = bool(p_sum.strip() or (p_why and p_why.strip()))
    else:
        p_sum = str(row["summary"])[:SUMMARY_LIMIT]
        p_why = None if row["ai_why"] is None else str(row["ai_why"])
        link, used_ex = str(row["link"]), False
    admitted = ai_ledger.AdmittedSource(
        int(row["source_id"]),
        kind,
        str(row["source_url"]),
        used_ex,
        int(row["ai_epoch"]),
        int(row["excerpt_epoch"]),
    )
    return Candidate(
        int(row["id"]),
        str(row["title"])[:TITLE_LIMIT],
        p_sum,
        p_why,
        link,
        str(row["published_at"]),
        _parse_utc(str(row["published_at"])),
        str(row["source_name"]),
        None if row["category"] is None else str(row["category"]),
        admitted,
        _event_category(row),
        _publisher_family(kind, str(row["source_url"]), str(row["source_name"])),
        corrs,
    )


def load_candidates(db: sqlite3.Connection, ctx: BriefingContext) -> list[Candidate]:
    """Load and filter eligible briefing stories enforcing the §2.5 data-use matrix."""
    if ctx.window is None or (ctx.issuers is not None and not ctx.issuers):
        return []
    start_utc, end_utc = windows.utc_bounds(ctx.window)
    sql = (
        "SELECT s.id, s.title, s.summary, s.link, s.published_at, s.category,"
        " src.id AS source_id, src.name AS source_name, src.kind AS source_kind,"
        " src.url AS source_url, src.shared_excerpt_permitted, src.ai_epoch, src.excerpt_epoch,"
        " a.why AS ai_why, a.kind AS ai_kind"
        " FROM stories s JOIN sources src ON src.id = s.source_id"
        " LEFT JOIN story_ai a ON a.story_id = s.id AND a.outcome = 'written'"
        " WHERE src.state = 'approved' AND src.kind != ? AND (src.kind = ? OR src.ai_permitted = 1)"
        " AND replace(s.published_at, 'Z', '+00:00') >= ?"
        " AND replace(s.published_at, 'Z', '+00:00') < ?"
    )
    params: list[object] = [MARKET, FILING, start_utc.isoformat(), end_utc.isoformat()]
    if ctx.markets:
        sql += (
            " AND EXISTS (SELECT 1 FROM story_markets sm WHERE sm.story_id = s.id"
            " AND sm.market IN (SELECT value FROM json_each(?)))"
        )
        params.append(json.dumps(list(ctx.markets)))
    rows = db.execute(sql + " ORDER BY s.published_at DESC, s.id DESC", params).fetchall()
    entities, linked_ids = (
        _issuer_entities(db, ctx.issuers) if ctx.issuers is not None else ([], set())
    )
    corrs_by_id = _corroborators_map(db, [int(r["id"]) for r in rows])
    topic, out = str(ctx.briefing["topic_query"]), []
    for r in rows:
        cand = _build_candidate(r, corrs_by_id.get(int(r["id"]), ()))
        if not windows.in_window(cand.published_utc, ctx.window):
            continue
        if not _matches_topic(topic, cand.title, cand.prompt_summary, cand.prompt_why):
            continue
        if (
            ctx.issuers is not None
            and cand.story_id not in linked_ids
            and not grounding.match_entities(f"{cand.title}\n{cand.prompt_summary}", entities)
        ):
            continue
        out.append(cand)
    return out


def rank_candidates(
    candidates: Sequence[Candidate],
) -> tuple[list[Candidate], fusion.FusionOutcome]:
    """Score and MMR-rank archive candidates deterministically via Weighted RRF."""
    by_lane: dict[str, list[Candidate]] = {}
    for c in candidates:
        lane = c.admitted.source_kind if c.admitted.source_kind in fusion.LANE_WEIGHTS else "news"
        by_lane.setdefault(lane, []).append(c)
    ranks: dict[int, list[fusion.LaneHit]] = {}
    for lane, grp in by_lane.items():
        ordered = sorted(grp, key=lambda c: (-c.published_utc.timestamp(), f"story:{c.story_id}"))
        for idx, c in enumerate(ordered, start=1):
            ranks.setdefault(c.story_id, []).append(fusion.LaneHit(lane, idx))
    f_items = [
        fusion.FusionItem(
            f"story:{c.story_id}",
            c.title,
            c.event_category,
            c.publisher_family,
            c.published_utc,
            tuple(ranks[c.story_id]),
            c.corroborators,
        )
        for c in candidates
    ]
    outcome = fusion.fuse_items(f_items, apply_mmr=True, limit=MAX_ITEMS_IN_PROMPT)
    by_key = {f"story:{c.story_id}": c for c in candidates}
    return [by_key[s.item_key] for s in outcome.items], outcome


def admitted_sources(candidates: Sequence[Candidate]) -> tuple[ai_ledger.AdmittedSource, ...]:
    """Deduplicate admitted source entitlements per source_id, preserving any excerpt flag."""
    by_src: dict[int, ai_ledger.AdmittedSource] = {}
    for c in candidates:
        adm = c.admitted
        prev = by_src.get(adm.source_id)
        by_src[adm.source_id] = (
            adm
            if prev is None
            else ai_ledger.AdmittedSource(
                prev.source_id,
                prev.source_kind,
                prev.source_url,
                prev.used_excerpt or adm.used_excerpt,
                prev.ai_epoch,
                prev.excerpt_epoch,
            )
        )
    return tuple(by_src.values())


class PrivateNamesUnavailable(RuntimeError):
    """Raised when private watchlist or portfolio names cannot be loaded to screen outbound text."""


def _watchlist_names(
    caller: briefings.ScopePrincipal, scope_provider: briefings.ScopeProvider | None
) -> list[str]:
    wl_store = getattr(scope_provider, "_wl", None)
    if not (isinstance(wl_store, watchlists.WatchlistStore) and caller.account is not None):
        return []
    try:
        items = wl_store.list_for(caller.account)
    except (
        acct_store.StoreError,
        watchlists.WatchlistError,
        OSError,
        sqlite3.Error,
        ValueError,
    ) as err:
        log.warning("watchlist names unavailable for leak guard: %s", type(err).__name__)
        raise PrivateNamesUnavailable("watchlist names unavailable") from err
    return [str(item["name"]) for item in items if item.get("name")]


def _read_pf_names(
    pf_store: reference_portfolios.Store, *, skip_standing: bool = False
) -> list[str]:
    names: list[str] = []
    keys = pf_store.keys()
    for key in keys:
        if skip_standing and key in reference_portfolios.STANDING:
            continue
        if key != "custom":
            names.append(key)
        try:
            port = pf_store.load(key)
        except reference_portfolios.NotStored:
            continue
        if port.name:
            names.append(port.name)
    return names


def _portfolio_names(scope_provider: briefings.ScopeProvider | None) -> list[str]:
    pf_store = getattr(scope_provider, "_pf", None)
    if not isinstance(pf_store, reference_portfolios.Store):
        return []
    try:
        names = _read_pf_names(pf_store, skip_standing=True)
        runs_dir = pf_store.root / "runs"
        if runs_dir.is_dir(follow_symlinks=False):
            for entry in runs_dir.iterdir():
                if entry.is_dir(follow_symlinks=False):
                    names.extend(
                        _read_pf_names(reference_portfolios.Store(entry), skip_standing=False)
                    )
    except (reference_portfolios.StoreError, OSError, ValueError) as err:
        log.warning("portfolio names unavailable for leak guard: %s", type(err).__name__)
        raise PrivateNamesUnavailable("portfolio names unavailable") from err
    return names


def collect_private_names(
    db: sqlite3.Connection,
    ctx: BriefingContext,
    scope_provider: briefings.ScopeProvider | None,
) -> list[str]:
    """Collect private watchlist, portfolio, and private_fund names; fail closed if unreadable."""
    names: list[str] = []
    kind, ref = str(ctx.briefing["scope_kind"]), str(ctx.briefing["scope_ref"])
    if kind in ("private_watchlist", "private_fund", "shared_watchlist", "shared_portfolio"):
        if ref and not (kind == "shared_portfolio" and ref in reference_portfolios.STANDING):
            names.append(ref)
        if kind == "private_fund" and (pf := briefings.parse_private_fund_ref(ref)):
            names.extend(p for p in pf if p != "custom")
    pf_rows = db.execute(
        "SELECT DISTINCT scope_ref FROM briefings WHERE scope_kind = 'private_fund'"
        " AND scope_ref != ''"
    ).fetchall()
    for (pf_ref,) in pf_rows:
        raw_ref = str(pf_ref)
        names.append(raw_ref)
        if parsed := briefings.parse_private_fund_ref(raw_ref):
            names.extend(p for p in parsed if p != "custom")
    if scope_provider is not None:
        custom = getattr(scope_provider, "private_names", None)
        if callable(custom):
            names.extend(str(n) for n in custom(ctx.caller))
        names.extend(_watchlist_names(ctx.caller, scope_provider))
        names.extend(_portfolio_names(scope_provider))
    return list(dict.fromkeys(names))


def _vendor_protected_prose(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT s.title, s.summary FROM stories s JOIN sources src ON src.id = s.source_id"
        " WHERE src.kind = ?",
        (VENDOR_EMAIL,),
    ).fetchall()
    return [str(val) for r in rows for val in (r["title"], r["summary"]) if val]


def _grounded_issuers(db: sqlite3.Connection) -> dict[str, str]:
    grounded: dict[str, str] = {}
    for row in db.execute("SELECT name, aliases FROM issuers").fetchall():
        canonical = str(row["name"]).strip()
        if not canonical:
            continue
        grounded.setdefault(canonical.casefold(), canonical)
        for alias in json.loads(str(row["aliases"])):
            if isinstance(alias, str) and alias.strip():
                grounded.setdefault(alias.strip().casefold(), canonical)
    return grounded


def prompt_metadata(
    db: sqlite3.Connection,
    ctx: BriefingContext,
    scope_provider: briefings.ScopeProvider | None,
) -> dict[str, object]:
    """Return prompt scope metadata after screening private names and vendor prose."""
    scope_lbl = ctx.scope_label
    topic = (
        str(ctx.briefing["topic_query"]).strip()[:MAX_TOPIC_QUERY_CHARS]
        if str(ctx.briefing["mode"]) == "focused"
        else ""
    )
    is_pub = str(ctx.briefing["scope_kind"]) == "public_issuer"
    try:
        priv = collect_private_names(db, ctx, scope_provider)
    except PrivateNamesUnavailable:
        if is_pub:
            scope_lbl = "Public issuer (redacted)"
        topic = ""
    else:
        if is_pub and leak_guard.check_outbound_text(
            str(ctx.briefing["scope_ref"]), private_names=priv
        ):
            scope_lbl = "Public issuer (redacted)"
        if topic and leak_guard.check_outbound_text(
            topic, private_names=priv, protected_prose=_vendor_protected_prose(db)
        ):
            topic = ""
    meta: dict[str, object] = {
        "mode": str(ctx.briefing["mode"]),
        "scope": scope_lbl,
        "markets": list(ctx.markets),
        "window": ctx.window.label if ctx.window else "",
    }
    if topic:
        meta["topic_query"] = topic
    return meta


def _focused_query_and_terms(
    db: sqlite3.Connection, ctx: BriefingContext, window: windows.DateWindow
) -> tuple[str | None, tuple[str, ...]]:
    grounded = _grounded_issuers(db)
    kind, ref = str(ctx.briefing["scope_kind"]), str(ctx.briefing["scope_ref"])
    parts: list[str] = []
    raw_iss = (ref,) if kind == "public_issuer" and ref else tuple(ctx.issuers or ())
    matched_iss = tuple(
        dict.fromkeys(
            grounded[key] for item in raw_iss if (key := item.strip().casefold()) in grounded
        )
    )
    if kind == "public_issuer" and ref:
        parts.append(grounded.get(ref.strip().casefold(), ref))
    elif kind in ("private_watchlist", "shared_watchlist", "shared_portfolio", "private_fund"):
        if not matched_iss:
            return None, ()
        parts.extend(matched_iss[:3])
    else:
        parts.extend(matched_iss[:3])
    if ctx.markets:
        parts.extend(ctx.markets[:2])
    if topic := str(ctx.briefing["topic_query"]).strip()[:MAX_TOPIC_QUERY_CHARS]:
        parts.append(topic)
    parts.append(f"{window.from_date.isoformat()} {window.to_date.isoformat()}")
    allowed_markets = tuple(m for m in ctx.markets if m in briefings.MARKETS_SET)
    return " ".join(p for p in parts if p).strip(), allowed_markets + matched_iss


def _invoke_search(client: Any, query: str, window: windows.DateWindow) -> Any:
    search_fn = getattr(client, "search", None)
    if callable(search_fn):
        return search_fn(query, count=8, date_from=window.from_date, date_to=window.to_date)
    return client(query, date_from=window.from_date, date_to=window.to_date)


def _take_search_slot(db: sqlite3.Connection, claim: ai_ledger.BriefingClaim) -> bool:
    # Charge an attempt before dispatch so an interrupted request cannot reopen the budget.
    with store._write_transaction(db):
        row = db.execute(
            "SELECT COALESCE(b.attempts, 0) FROM briefing_runs r"
            " LEFT JOIN briefing_run_web_search_budget b ON b.run_id = r.id"
            " WHERE r.id = ? AND r.triggered_by = ? AND r.claimed_at = ?"
            " AND r.status = 'claimed' AND r.ai_usage_id IS NULL",
            (claim.run_id, claim.triggered_by, claim.claimed_at),
        ).fetchone()
        if row is None:
            raise ai_ledger.ClaimLost("the briefing claim was lost before web search")
        if row[0] >= MAX_BRIEFING_WEB_SEARCHES:
            return False
        db.execute(
            "INSERT INTO briefing_run_web_search_budget(run_id, attempts) VALUES(?, 1)"
            " ON CONFLICT(run_id) DO UPDATE SET attempts = attempts + 1",
            (claim.run_id,),
        )
    return True


def _is_public_web_hit(db: sqlite3.Connection, hit: websearch.SearchHit | WebItem) -> bool:
    text = f"{hit.url}\n{hit.snippet}\n{hit.title}\n{hit.source_host}"
    if leak_guard.contains_portal_host(text):
        return False
    return (
        db.execute(
            "SELECT 1 FROM stories WHERE display_only_url <> ''"
            " AND instr(:text, display_only_url) > 0"
            " UNION ALL SELECT 1 FROM sources"
            " WHERE url = :url AND kind <> :filing AND ai_permitted = 0"
            " UNION ALL SELECT 1 FROM stories s JOIN sources src ON src.id = s.source_id"
            " WHERE s.link_key = :link AND src.kind <> :filing AND src.ai_permitted = 0"
            " UNION ALL SELECT 1 FROM story_duplicates d"
            " JOIN sources src ON src.id = d.duplicate_source_id"
            " WHERE d.link_key = :link AND src.kind <> :filing AND src.ai_permitted = 0 LIMIT 1",
            {"text": text, "url": hit.url, "filing": FILING, "link": link_key(hit.url)},
        ).fetchone()
        is None
    )


def _web_date_in_window(published: str | None, window: windows.DateWindow) -> bool:
    if published is None:
        return True
    try:
        day = date.fromisoformat(published)
    except (TypeError, ValueError):
        return False
    return published == day.isoformat() and window.from_date <= day <= window.to_date


def _eligible_web_hit(
    db: sqlite3.Connection,
    hit: websearch.SearchHit | WebItem,
    window: windows.DateWindow | None,
) -> bool:
    return (
        window is not None
        and _web_date_in_window(hit.published_date, window)
        and _is_public_web_hit(db, hit)
    )


def verify_web_items(
    db: sqlite3.Connection, window: windows.DateWindow | None, items: Sequence[WebItem]
) -> None:
    """Recheck the prompt's web evidence against policy in the caller's transaction."""
    if any(not _eligible_web_hit(db, hit, window) for hit in items):
        raise ai_ledger.SourceRevoked("web evidence is no longer eligible")


def _saved_web_result(
    db: sqlite3.Connection, run_id: int, window: windows.DateWindow
) -> tuple[list[WebItem], str] | None:
    row = db.execute(
        "SELECT result_json FROM briefing_run_web_search_budget WHERE run_id = ?", (run_id,)
    ).fetchone()
    if row is None:
        return None
    if row[0] is None:  # A charged request was interrupted or predates evidence retention.
        return [], "truncated"
    items, lane = json.loads(row[0])
    decoded = (WebItem(**item) for item in items)
    hits = [hit for hit in decoded if _eligible_web_hit(db, hit, window)]
    return hits, "searched" if lane == "truncated" and hits else str(lane)


def _save_web_result(
    db: sqlite3.Connection, claim: ai_ledger.BriefingClaim, hits: list[WebItem], lane: str
) -> None:
    payload = json.dumps(([asdict(hit) for hit in hits], lane))
    with store._write_transaction(db):
        updated = db.execute(
            "UPDATE briefing_run_web_search_budget SET result_json = ? WHERE run_id = ?"
            " AND EXISTS (SELECT 1 FROM briefing_runs r WHERE r.id = ? AND r.triggered_by = ?"
            " AND r.claimed_at = ? AND r.status = 'claimed' AND r.ai_usage_id IS NULL)",
            (payload, claim.run_id, claim.run_id, claim.triggered_by, claim.claimed_at),
        )
        if updated.rowcount != 1:
            raise ai_ledger.ClaimLost("the briefing claim was lost during web search")


def _screen_web_hits(
    db: sqlite3.Connection,
    raw: Iterable[websearch.SearchHit],
    hits: list[WebItem],
    window: windows.DateWindow,
) -> None:
    for h in raw:
        if h.status != weblookup.STATUS_LATER and _eligible_web_hit(db, h, window):
            hits.append(
                WebItem(
                    f"web:{len(hits) + 1}",
                    h.title,
                    h.snippet[:SUMMARY_LIMIT],
                    h.published_date,
                    h.source_host,
                    h.url,
                )
            )


def _collect_web_hits(
    db: sqlite3.Connection,
    claim: ai_ledger.BriefingClaim,
    client: Any,
    queries: Sequence[str],
    window: windows.DateWindow,
) -> tuple[list[WebItem], str]:
    hits: list[WebItem] = []
    for attempt, query in enumerate(queries, start=1):
        if not _take_search_slot(db, claim):
            return hits, "truncated"
        res = _invoke_search(client, query, window)
        if isinstance(res, weblookup.Refused):
            lane = "unavailable" if "unconfigured" in str(res) else "refused"
            _save_web_result(db, claim, hits, lane)
            return hits, lane
        _screen_web_hits(
            db, res.hits if isinstance(res, websearch.SearchOutcome) else res, hits, window
        )
        _save_web_result(db, claim, hits, "searched" if attempt == len(queries) else "truncated")
    return hits, "searched"


def _screened_focused_query(
    db: sqlite3.Connection,
    ctx: BriefingContext,
    scope_provider: briefings.ScopeProvider | None,
    window: windows.DateWindow,
) -> str | None:
    try:
        priv = collect_private_names(db, ctx, scope_provider)
    except PrivateNamesUnavailable:
        return None
    query, allowed = _focused_query_and_terms(db, ctx, window)
    reason = (
        "ungrounded scope items"
        if query is None
        else leak_guard.check_outbound_text(
            query,
            private_names=priv,
            protected_prose=_vendor_protected_prose(db),
            allowed_terms=allowed,
        )
    )
    if reason is not None:
        log.info("Briefing %s web_search blocked: %s", ctx.briefing["id"], reason)
        return None
    return query


def run_web_search(
    db: sqlite3.Connection,
    ctx: BriefingContext,
    scope_provider: briefings.ScopeProvider | None,
    web_search: Any | None,
    now: datetime,
) -> tuple[list[WebItem], str]:
    """Run opt-in public web search and give empty focused outcomes one visible lane."""
    if not bool(ctx.briefing["allow_web_search"]):
        return [], "disabled"
    window = ctx.window
    if window is None:
        return [], "unavailable"
    saved = _saved_web_result(db, ctx.claim.run_id, window)
    if web_search is None and saved is None:
        return [], "unavailable"
    if (refusal := ai_ledger.briefing_quota_refusal(db, now, ctx.claim.triggered_by)) is not None:
        raise refusal
    is_pulse = str(ctx.briefing["mode"]) == "pulse"
    if is_pulse:
        labels = list(ctx.markets) if ctx.markets else list(email_parsers.MARKETS)
        queries = list(leak_guard.build_pulse_queries(labels[:MAX_BRIEFING_WEB_SEARCHES], window))
    else:
        query = _screened_focused_query(db, ctx, scope_provider, window)
        if query is None:
            return [], _NO_USABLE_WEB_RESULT
        queries = [query]
    hits, lane = (
        _collect_web_hits(db, ctx.claim, web_search, queries, window) if saved is None else saved
    )
    if not is_pulse and not hits:
        if lane != "searched":
            log.info("Briefing %s web_search ended with lane %s", ctx.briefing["id"], lane)
        lane = _NO_USABLE_WEB_RESULT
    return hits, lane
