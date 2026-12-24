"""Free pre-submit News Pack builder and live-store authority filter."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import re
import sqlite3
import stat
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet
from deploy_workflow.intel import sanitize as _san
from deploy_workflow.intel.grounding import IssuerEntity, match_entities
from deploy_workflow.intel.leak_guard import _nfkc, contains_portal_host
from deploy_workflow.intel.windows import DateWindow, in_window, resolve_window

log = logging.getLogger(__name__)
NEWS_PACK_FILENAME, NEWS_PACK_SCHEMA = "_news_pack.json", "news_pack/1"
NEWS_PACK_SEALED_NAME, NEWS_PACK_VIEW_NAME = "news_pack_sealed.json", "news_pack_view.json"
NEWS_PACK_RESERVED_NAMES = frozenset(
    {NEWS_PACK_FILENAME, NEWS_PACK_SEALED_NAME, NEWS_PACK_VIEW_NAME}
)
_RESERVED_FOLDED = frozenset(name.casefold() for name in NEWS_PACK_RESERVED_NAMES)
NEWS_PACK_VIEW_SCHEMA, DEFAULT_LOOKBACK_PRESET = "news_pack_model_view/1", "1Y"
LOOKBACK_PRESETS = ("3M", "6M", "1Y", "2Y", "since_prior_run")
MAX_RUN_LOCAL_EMAIL_BYTES = _san.MAX_RAW_EML_BYTES
MAX_RUN_LOCAL_ENVELOPE_BYTES = _san.IMPORT_MAX_BODY
SIGNAL_DB_UNAVAILABLE_WARNING = (
    "Local Signal archive is unavailable; run-local emails and public search remain available."
)
_V_COLS = frozenset(["id", "state", "kind", "url", "ai_epoch", "excerpt_epoch"]) | {
    "ai_permitted",
    "shared_excerpt_permitted",
}
_P_ST_COLS = frozenset(["id", "source_id", "title", "summary", "published_at", "display_only_url"])
_PREVIEW_SQL = (
    "SELECT s.id, s.source_id, src.name, LOWER(TRIM(src.kind)), src.url, s.published_at, "
    "s.title, s.summary, src.ai_permitted, src.shared_excerpt_permitted, src.ai_epoch, "
    "src.excerpt_epoch, s.display_only_url FROM stories s JOIN sources src ON src.id=s.source_id "
    "WHERE LOWER(TRIM(src.state))='approved' AND LOWER(TRIM(src.kind))!='market' "
    "AND (LOWER(TRIM(src.kind)) IN ('filing', 'vendor_email') OR src.ai_permitted=1) "
    "ORDER BY s.published_at DESC, s.id DESC"
)
_SOURCE_SQL = (
    "SELECT id, state, kind, url, ai_permitted, shared_excerpt_permitted, "
    "ai_epoch, excerpt_epoch FROM sources WHERE id = ?"
)
_STORY_SQL = "SELECT id, source_id, title, summary FROM stories WHERE id = ?"
_URL_TAIL = r"[^\s<>\"')\]]+"
_COMMON_TLDS = (
    "agency|app|bank|biz|blog|cloud|club|com|dev|digital|edu|finance|financial|gov|info|insure|"
    "int|link|london|markets|media|mil|net|news|nyc|onion|online|org|press|shop|site|tech|"
    "ventures|xyz"
)
# Lowercase-only 3+ letter TLDs whose words also appear in title-case/uppercase credit prose
# (e.g. Acme.Inc/Sub, HY.CREDIT/IG, Q3.Report/2025, Co.LTD:1234).
_LOWER_LONG_TLDS = (
    "advisors|asset|bond|capital|company|consulting|corp|credit|data|docs|email|equity|exchange|"
    "fund|funds|global|group|holdings|inc|internal|investments|law|legal|live|llc|loan|loans|"
    "local|ltd|money|network|page|partners|pro|pub|report|securities|services|solutions|store|"
    "systems|tax|wealth|wiki"
)
# A scheme-less host ends in any lowercase two-letter label (every ccTLD; uppercase two-letter
# suffixes like SAP.DE/ADS.DE are exchange/entity prose), a lowercase prose-adjacent gTLD
# (_LOWER_LONG_TLDS), or an unambiguous listed 3+ letter gTLD matched case-insensitively
# (_COMMON_TLDS); unlisted labels like "net.debt/EBITDA" stay prose.
_LOWER_TLDS = r"[a-z]{2}"
_A_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOST_END = r"\.?(?=/[^\s/]|[?#][^\s]|:\d{1,5}(?!\d))"
_BARE_TAIL = r"[A-Za-z0-9\-._~:/?#\[\]@!$&*+,;=%]*"
_ANY_URL_RE = re.compile(
    rf"(?i)(?:https?:[\\/]{{2}}|(?<![a-z0-9+.-])[a-z][a-z0-9+.-]{{0,31}}:[\\/]{{2}}|www\."
    rf"|(?<![\w@.:/\\-])//(?=[a-z0-9-]+\.))"
    rf"{_URL_TAIL}"
)
_BARE_HOST_RE = re.compile(
    rf"(?<![A-Za-z0-9@.:/\\_-])(?:"
    # IPv4 host followed by a port or a path
    rf"(?:\d{{1,3}}\.){{3}}\d{{1,3}}(?=:\d{{1,5}}(?!\d)|/[A-Za-z_~%])"
    # lowercase 2-letter or prose-adjacent TLD, punycode, any-case unambiguous TLD, CO.UK style
    rf"|(?:{_A_LABEL}\.)+(?:{_LOWER_TLDS}|{_LOWER_LONG_TLDS}|(?i:xn--[a-z0-9-]+)"
    rf"|(?i:{_COMMON_TLDS})|(?i:co|com|org|ac|gov|net|edu)\.(?i:[a-z]{{2}})){_HOST_END}"
    # any-case 2-letter TLD only with a port (RIC suffixes are upper-case)
    rf"|(?:{_A_LABEL}\.)+(?i:[a-z]{{2}})\.?(?=:\d{{2,5}}(?!\d))"
    rf"){_BARE_TAIL}"
)
_PORTAL_HOSTS = "|".join(
    re.escape(h) for h in sorted(_san.APPROVED_PORTAL_HOSTS, key=len, reverse=True)
)
_PORTAL_HOST_RE = re.compile(
    rf"(?i)(?<![A-Za-z0-9.-])(?:{_PORTAL_HOSTS})(?::\d+)?(?:/[^\s<>\"')\]]*)?"
)
_RFC_TOP_HDR_RE = re.compile(rb"\A[A-Za-z0-9-]+:[ \t]*")
_RFC_HDR_N = (
    b"From|Subject|Date|MIME-Version|Content-Type|Message-ID|To|Sender|Return-Path|Reply-To"
)
_RFC_REQ_HDR_RE = re.compile(rb"(?im)^(?:" + _RFC_HDR_N + rb"):[ \t]*")
_BAD_EML_MAGIC = (b"%PDF-", b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


@dataclass(frozen=True)
class SignalPreviewItem:
    """One deterministic candidate Signal item matched for pre-submit News Pack preview."""

    id: str
    item_kind: str
    story_id: int
    source_id: int
    source_name: str
    source_kind: str
    source_url: str
    published_at: str
    title: str
    summary: str
    used_excerpt: bool
    ai_epoch: int
    excerpt_epoch: int
    display_only_url: str | None
    matched_fields: tuple[str, ...]
    ai_permitted: bool = True
    shared_excerpt_permitted: bool = False


@dataclass(frozen=True)
class NewsPackPreview:
    """Free pre-submit News Pack preview payload over Signal archive + DateWindow."""

    issuer_id: str
    issuer_name: str
    as_of: date
    lookback_preset: str
    window: DateWindow
    signal_db_available: bool
    warning: str | None
    signal_store_id: str | None
    items: tuple[SignalPreviewItem, ...]
    entity: IssuerEntity | None = None


@dataclass(frozen=True)
class RunLocalEmailItem:
    """Sanitized private analyst-attached run-local email item (never written to Signal)."""

    id: str
    sha256: str
    filename: str
    date_utc: str
    subject: str
    summary: str
    protected_prose: str
    item_kind: str = "run_local_email"
    sender_domain: str = ""


@dataclass(frozen=True)
class NewsPackModelViewResult:
    """Store-verified CP-NEWS model view bytes plus provenance and leak-guard sets."""

    view_bytes: bytes
    view: dict[str, Any]
    admitted_signal: AdmittedSignalSet
    protected_prose: tuple[str, ...]
    omitted_counts: dict[str, int]
    redacted_excerpt_counts: dict[str, int]
    revocation_events: tuple[dict[str, Any], ...]
    run_local_filenames: tuple[str, ...] = ()
    withheld_vendor_prose: tuple[str, ...] = ()


@dataclass
class _Acc:
    view_items: list[dict[str, Any]] = field(default_factory=list)
    admitted: list[AdmittedSignalItem] = field(default_factory=list)
    prose: list[str] = field(default_factory=list)
    withheld_vendor_prose: list[str] = field(default_factory=list)
    omitted: dict[str, int] = field(default_factory=dict)
    redacted: dict[str, int] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)


def _parse_utc(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def run_local_exclusion(date_utc: object, as_of: date) -> str | None:
    published = _parse_utc(date_utc)
    if published is None:
        return "run_local_undated"
    return "run_local_after_as_of" if published.date() > as_of else None


def _seal_local_attachments(
    attachments: Iterable[RunLocalEmailItem], as_of: date
) -> list[dict[str, Any]]:
    dedup: dict[tuple[str, str], RunLocalEmailItem] = {}
    for item in sorted(attachments, key=lambda it: (it.filename, repr(asdict(it)))):
        dedup.setdefault((item.id, item.sha256), item)
    sealed = []
    for _, item in sorted(dedup.items()):
        record = asdict(item)
        if reason := run_local_exclusion(item.date_utc, as_of):
            record["excluded_reason"] = reason
        sealed.append(record)
    return sealed


def _cjson(payload: Mapping[str, Any]) -> bytes:
    txt = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return txt.encode() + b"\n"


def _int_val(val: object, field_name: str) -> int:
    if not isinstance(val, bool) and isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip():
        return int(val.strip())
    raise ValueError(f"Invalid integer field: {field_name}")


def _cols(conn: sqlite3.Connection, table: str) -> frozenset[str]:
    q = "PRAGMA table_info(sources)" if table == "sources" else "PRAGMA table_info(stories)"
    return frozenset(str(r[1]).lower() for r in conn.execute(q))


def _store_id(conn: sqlite3.Connection) -> str | None:
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'"
    ).fetchone():
        return None
    row = conn.execute("SELECT value FROM meta WHERE key='store_id'").fetchone()
    return str(row[0]).strip() or None if row and row[0] is not None else None


def _drop_bare_hosts(text: str) -> str:
    """Remove scheme-less hosts (lowercase 2-letter or prose-adjacent TLD, any-case unambiguous
    listed or CO.UK TLD, host:port, IPv4, punycode).

    Fullwidth and ideographic dots are read as ASCII through leak_guard's normaliser, one
    character at a time so spans stay aligned with the original text. Labels and tails are
    ASCII only, so CJK or Cyrillic prose around a dot or slash is never taken for a host. A
    native-script IDN host with no scheme and no ``www.`` (e.g. ``пример.рф/путь``) cannot be
    told from such prose and is not scrubbed; punycode ``xn--``, fullwidth dots, and scheme or
    ``www.`` URLs still are.
    """
    view = "".join(c if c.isascii() or len(n := _nfkc(c)) != 1 else n for c in text)
    parts: list[str] = []
    last = 0
    for m in _BARE_HOST_RE.finditer(view):
        end = m.end()
        while end > m.start() and not text[end - 1].isascii() and not view[end - 1].isalnum():
            end -= 1
        parts.append(text[last : m.start()])
        last = end
    parts.append(text[last:])
    return "".join(parts)


def _scrub_urls(text: str, extra_urls: Iterable[str] = ()) -> str:
    out = text
    for raw_u in extra_urls:
        if u := raw_u.strip():
            out = out.replace(u, "")
            if clean := _san.unwrap_and_validate_portal_url(u):
                out = out.replace(clean, "")
    out = _PORTAL_HOST_RE.sub("", _ANY_URL_RE.sub("", out))
    out = _drop_bare_hosts(out)
    return "" if contains_portal_host(out) else re.sub(r"[ \t]{2,}", " ", out).strip()


def _validate_local_filename(filename: object, *, allow_msg: bool = False) -> str:
    if not isinstance(filename, str) or not filename or filename != filename.strip():
        raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE")
    if (
        any(c in filename for c in ("/", "\\", ":", "\x00"))
        or any(ord(c) < 0x20 or ord(c) == 0x7F for c in filename)
        or filename in (".", "..")
    ):
        raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE")
    low = filename.lower()
    if low.endswith(".msg"):
        raise _san.QuarantineError(
            "REJECT_BINARY_MSG" if allow_msg else "REJECT_MALFORMED_ENVELOPE"
        )
    if not low.endswith((".eml", ".json")):
        raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE")
    suf = Path(filename).suffix
    stem = filename[: -len(suf)] if suf else ""
    if not stem or stem in (".", ".."):
        raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE")
    return filename


def _ro_db[T](signal_root: Path | None, reader: Callable[[sqlite3.Connection], T]) -> T | None:
    if (
        signal_root is None
        or (sig_dir := signal_root / "signal").is_symlink()
        or not sig_dir.is_dir()
    ):
        return None
    db = sig_dir / "signal.db"
    try:
        if db.is_symlink() or not stat.S_ISREG(db.lstat().st_mode):
            log.warning("Refusing symlinked or non-regular signal database: %s", db.name)
            return None
        uri = db.resolve(strict=True).as_uri() + "?mode=ro"
        with contextlib.closing(
            sqlite3.connect(uri, uri=True, timeout=5.0, isolation_level=None)
        ) as c:
            c.execute("PRAGMA query_only = ON")
            c.execute("BEGIN DEFERRED")
            try:
                return reader(c)
            finally:
                if c.in_transaction:
                    c.execute("COMMIT")
    except FileNotFoundError:
        return None
    except (sqlite3.Error, OSError) as exc:
        log.warning("news_pack read failed on %s: %s", db.name, exc)
        return None


def _build_preview_item(
    row: tuple[Any, ...], entity: IssuerEntity, window: DateWindow
) -> tuple[datetime, SignalPreviewItem] | None:
    st_id, sr_id, sr_nm, kd_r, url_r, pub_r, tit_r, sum_r, ai_p, ex_p, ae, ee, dp_r = row
    if (pub_dt := _parse_utc(pub_r)) is None or not in_window(pub_dt, window):
        return None
    try:
        sid_i, src_i = _int_val(st_id, "stories.id"), _int_val(sr_id, "sources.id")
        ai_i, ex_i = _int_val(ai_p, "ai_permitted"), _int_val(ex_p, "shared_excerpt_permitted")
        ae_i, ee_i = _int_val(ae, "ai_epoch"), _int_val(ee, "excerpt_epoch")
    except ValueError:
        return None
    sk, tt = str(kd_r or "").strip().lower(), str(tit_r or "").strip()
    is_v = sk == "vendor_email"
    if min(sid_i, src_i) <= 0 or min(ae_i, ee_i) < 1 or (sk != "filing" and not is_v and ai_i != 1):
        return None
    ex_ok = sk != "filing" and (not is_v or (ai_i == 1 and ex_i == 1))
    sm = str(sum_r or "").strip()[: _san.SUMMARY_LIMIT] if ex_ok else ""
    m_txt = tt if not ex_ok else (f"{tt}\n{sm}" if sm else tt)
    if not (matches := match_entities(m_txt, (entity,))):
        return None
    dig = hashlib.sha256(f"signal:{src_i}:{sid_i}".encode()).hexdigest()[:12]
    dp = str(dp_r).strip() or None if is_v and isinstance(dp_r, str) else None
    ik = "signal_vendor_email" if is_v else "signal_public"
    sn, su, pb = str(sr_nm or "").strip(), str(url_r or "").strip(), str(pub_r).strip()
    ux, mf = (bool(sm) if is_v else False), tuple(dict.fromkeys(m.matched_field for m in matches))
    it = SignalPreviewItem(
        f"np-{dig}",
        ik,
        sid_i,
        src_i,
        sn,
        sk,
        su,
        pb,
        tt,
        sm,
        ux,
        ae_i,
        ee_i,
        dp,
        mf,
        ai_i == 1,
        ex_i == 1,
    )
    return pub_dt, it


def preview_news_pack(
    signal_root: Path | None,
    entity: IssuerEntity,
    as_of: date,
    lookback_preset: str = DEFAULT_LOOKBACK_PRESET,
    prior_as_of: date | None = None,
) -> NewsPackPreview:
    """Query local Signal archive read-only for deterministic entity-matched preview items."""
    if lookback_preset not in LOOKBACK_PRESETS:
        raise ValueError(f"Unsupported lookback preset: {lookback_preset}")
    win = resolve_window(lookback_preset, as_of, prior_as_of=prior_as_of)
    return preview_news_pack_in_window(signal_root, entity, as_of, lookback_preset, win)


def preview_news_pack_in_window(
    signal_root: Path | None,
    entity: IssuerEntity,
    as_of: date,
    lookback_preset: str,
    window: DateWindow,
) -> NewsPackPreview:
    """Query Signal using a date window already resolved by the caller."""
    if lookback_preset not in LOOKBACK_PRESETS:
        raise ValueError(f"Unsupported lookback preset: {lookback_preset}")

    def _read(c: sqlite3.Connection) -> tuple[str, list[tuple[Any, ...]]] | None:
        ok = (_V_COLS | {"name"}) <= _cols(c, "sources") and _P_ST_COLS <= _cols(c, "stories")
        return (s, c.execute(_PREVIEW_SQL).fetchall()) if ok and (s := _store_id(c)) else None

    eid, ename = entity.issuer_id, entity.canonical_name
    loaded = _ro_db(signal_root, _read)
    if loaded is None:
        w = SIGNAL_DB_UNAVAILABLE_WARNING
        return NewsPackPreview(
            eid, ename, as_of, lookback_preset, window, False, w, None, (), entity
        )
    sid, rows = loaded
    pairs = sorted(
        (b for r in rows if (b := _build_preview_item(r, entity, window)) is not None),
        key=lambda p: (p[0], p[1].id),
        reverse=True,
    )
    items = tuple(it for _, it in pairs)
    return NewsPackPreview(
        eid, ename, as_of, lookback_preset, window, True, None, sid, items, entity
    )


def parse_run_local_email(raw: bytes, *, filename: str) -> RunLocalEmailItem:
    """Sanitize a private run-local .eml or import_envelope/1 .json without Signal writes."""
    if not isinstance(raw, bytes):
        raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE")
    fn = _validate_local_filename(filename, allow_msg=True)
    if raw.startswith(_san.OLE2_MAGIC):
        raise _san.QuarantineError("REJECT_BINARY_MSG")
    try:
        if fn.lower().endswith(".json"):
            san = _san.parse_import_envelope(raw, filename=fn)
        else:
            hdr_b = re.split(rb"\r?\n\r?\n", raw, maxsplit=1)[0]
            bad_h = not _RFC_TOP_HDR_RE.match(hdr_b) or not _RFC_REQ_HDR_RE.search(hdr_b)
            if (
                not raw.strip()
                or b"\x00" in raw
                or raw.lstrip().startswith(_BAD_EML_MAGIC)
                or bad_h
            ):
                raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE")
            san = _san.sanitize_eml_bytes(raw, run_local=True)
    except RecursionError as exc:
        raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE") from exc
    subj, body_c = _scrub_urls(san.subject), _scrub_urls(san.body_text)
    if not subj and not body_c:
        raise _san.QuarantineError("REJECT_MALFORMED_ENVELOPE")
    sha = hashlib.sha256(raw).hexdigest()
    prose = "\n".join(p for p in (subj, san.body_text) if p)
    sm = _scrub_urls(san.summary)[: _san.SUMMARY_LIMIT]
    return RunLocalEmailItem(
        f"rl-{sha[:12]}", sha, fn, san.date_utc, subj, sm, prose, sender_domain=san.sender_domain
    )


def is_news_pack_reserved(name: str) -> bool:
    """Return True when any path component is reserved for the News Pack."""
    return any(
        part.casefold() in _RESERVED_FOLDED for part in PurePosixPath(name.replace("\\", "/")).parts
    )


def module_sources[T](
    sources: Mapping[str, T],
    module_id: str,
    *,
    news_pack_view: T | None = None,
) -> dict[str, T]:
    """Filter ``sources`` by module boundary, isolating News Pack artifacts to CP-NEWS."""
    out = {k: v for k, v in sources.items() if not is_news_pack_reserved(k)}
    if module_id == "CP-NEWS" and news_pack_view is not None:
        out[NEWS_PACK_VIEW_NAME] = news_pack_view
    return out


def update_sealed_run_local_attachments(
    sealed_raw: bytes, attachments: Iterable[RunLocalEmailItem]
) -> bytes:
    """Replace ``run_local_attachments`` on an existing sealed pack without re-querying Signal."""
    sealed = load_sealed_news_pack(sealed_raw)
    loc_d = _seal_local_attachments(attachments, date.fromisoformat(sealed["as_of"]))
    updated = _cjson({**sealed, "run_local_attachments": loc_d})
    load_sealed_news_pack(updated)
    return updated


def build_sealed_news_pack(
    preview: NewsPackPreview,
    *,
    deselected_item_ids: Iterable[str] = (),
    run_local_attachments: Iterable[RunLocalEmailItem] = (),
) -> bytes:
    """Serialize canonical sorted-key UTF-8 news_pack/1 JSON bytes."""
    desel = {str(x).strip() for x in deselected_item_ids if str(x).strip()}
    excluded_counts: dict[str, int] = {}
    for item in preview.items:
        if not item.ai_permitted and item.source_kind != "filing":
            desel.add(item.id)
            reason = (
                "vendor_ai_disabled" if item.source_kind == "vendor_email" else "signal_ai_disabled"
            )
            excluded_counts[reason] = excluded_counts.get(reason, 0) + 1
    sel = sorted(
        (it for it in preview.items if it.id not in desel),
        key=lambda it: (_parse_utc(it.published_at) or datetime.min.replace(tzinfo=UTC), it.id),
        reverse=True,
    )
    sid = preview.signal_store_id.strip() if sel and preview.signal_store_id else None
    if sel and not sid:
        raise ValueError("signal_store_id is required when Signal items are selected")
    win = preview.window
    sel_d = [{**asdict(it), "matched_fields": list(it.matched_fields)} for it in sel]
    loc_d = _seal_local_attachments(run_local_attachments, preview.as_of)
    return _cjson(
        {
            "as_of": preview.as_of.isoformat(),
            "deselected_item_ids": sorted(desel),
            "excluded_counts": excluded_counts,
            "issuer_id": preview.issuer_id,
            "issuer_name": preview.issuer_name,
            **({"issuer_entity": asdict(preview.entity)} if preview.entity is not None else {}),
            "lookback_preset": preview.lookback_preset,
            "run_local_attachments": loc_d,
            "schema": NEWS_PACK_SCHEMA,
            "selected_items": sel_d,
            "signal_store_id": sid,
            "window_disclosure": win.disclosure,
            "window_from": win.from_date.isoformat(),
            "window_label": win.label,
            "window_to": win.to_date.isoformat(),
        }
    )


_TOP_K = ("issuer_id", "issuer_name", "window_label", "lookback_preset") + (
    "as_of",
    "window_from",
    "window_to",
)
_S_OPT = ("source_name", "published_at", "title", "summary")
_S_INT = ("ai_epoch", "excerpt_epoch", "story_id", "source_id")
_L_OPT = ("date_utc", "subject", "summary", "protected_prose")


def _chk(
    obj: Mapping[str, Any], ne_k: tuple[str, ...], opt_k: tuple[str, ...], ints: tuple[str, ...]
) -> None:
    for k in ne_k + opt_k:
        if not isinstance(v := obj.get(k), str):
            raise TypeError(f"{k} must be str")
        if k in ne_k and not v.strip():
            raise ValueError(f"{k} empty")
    for k in ints:
        if isinstance(v := obj.get(k), bool) or not isinstance(v, int):
            raise TypeError(f"{k} must be int")


def _val_item(raw: object, *, local: bool) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise TypeError("item must be dict")
    if local:
        if raw.get("item_kind") != "run_local_email":
            raise ValueError("invalid run_local item_kind")
        _chk(raw, ("id", "filename", "sha256"), _L_OPT, ())
        if str(raw["id"]).strip().startswith("news_pack:"):
            raise ValueError("invalid run_local id prefix")
        _validate_local_filename(raw["filename"])
        sha = str(raw["sha256"]).lower()
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("invalid run_local sha256")
        return dict(raw)
    if raw.get("item_kind") not in ("signal_vendor_email", "signal_public"):
        raise ValueError("invalid selected item_kind")
    _chk(raw, ("id", "source_kind", "source_url"), _S_OPT, _S_INT)
    sk = str(raw["source_kind"]).strip().lower()
    if sk == "market" or (raw["item_kind"] == "signal_vendor_email") != (sk == "vendor_email"):
        raise ValueError("invalid or mismatched source_kind")
    if str(raw["id"]).strip().startswith("news_pack:"):
        raise ValueError("invalid selected id prefix")
    disp, mf, ai_p = (
        raw.get("display_only_url"),
        raw.get("matched_fields"),
        raw.get("ai_permitted", True),
    )
    ok_n = (
        min(raw["ai_epoch"], raw["excerpt_epoch"]) >= 1
        and min(raw["story_id"], raw["source_id"]) > 0
    )
    ok_d = (
        (disp is None or isinstance(disp, str))
        and isinstance(mf, list)
        and all(isinstance(m, str) for m in mf)
    )
    if not (ok_n and isinstance(raw.get("used_excerpt"), bool) and isinstance(ai_p, bool) and ok_d):
        raise ValueError("invalid selected item fields")
    return dict(raw)


def load_sealed_news_pack(raw: bytes) -> dict[str, Any]:
    """Parse and fail-closed validate canonical news_pack/1 JSON bytes."""
    if not isinstance(raw, bytes):
        raise TypeError("Sealed news pack must be bytes")
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Malformed sealed news pack JSON") from exc
    if not isinstance(obj, dict) or obj.get("schema") != NEWS_PACK_SCHEMA:
        raise ValueError("Unsupported or missing news_pack schema")
    excluded_counts = obj.get("excluded_counts", {})
    if not isinstance(excluded_counts, dict) or not all(
        isinstance(reason, str) and type(count) is int and count >= 0
        for reason, count in excluded_counts.items()
    ):
        raise ValueError("excluded_counts must map strings to non-negative integers")
    _chk(obj, _TOP_K, (), ())
    if obj["lookback_preset"] not in LOOKBACK_PRESETS:
        raise ValueError("Invalid lookback_preset")
    for dk in ("as_of", "window_from", "window_to"):
        date.fromisoformat(obj[dk])
    disc, sid = obj.get("window_disclosure"), obj.get("signal_store_id")
    bad_sid = sid is not None and (not isinstance(sid, str) or not sid.strip())
    if (disc is not None and not isinstance(disc, str)) or bad_sid:
        raise ValueError("Invalid window_disclosure or signal_store_id")
    des = obj.get("deselected_item_ids")
    sr, lr = obj.get("selected_items"), obj.get("run_local_attachments")
    if not isinstance(des, list) or not isinstance(sr, list) or not isinstance(lr, list):
        raise TypeError("List fields in sealed news pack must be lists")
    if not all(isinstance(x, str) and x.strip() for x in des):
        raise ValueError("Invalid deselected_item_ids in sealed news pack")
    selected = [_val_item(it, local=False) for it in sr]
    local_atts = [_val_item(a, local=True) for a in lr]
    seen_ids = {str(it["id"]).strip() for it in selected + local_atts}
    if len(seen_ids) != len(selected) + len(local_atts):
        raise ValueError("Duplicate item id in sealed news pack")
    if (selected and sid is None) or ({x.strip() for x in des} & seen_ids):
        raise ValueError("Invalid signal_store_id or overlapping deselected_item_ids")
    return {
        **obj,
        "excluded_counts": excluded_counts,
        "selected_items": selected,
        "run_local_attachments": local_atts,
    }


def _is_vendor(item: Mapping[str, Any]) -> bool:
    return (
        item["item_kind"] == "signal_vendor_email"
        or str(item.get("source_kind", "")).strip().lower() == "vendor_email"
    )


def _vr(i: str, p: object, s: object, t: object, m: str) -> dict[str, Any]:
    vid = i if i.startswith("news_pack:") else f"news_pack:{i}"
    return {"id": vid, "published_at": p, "source": s, "title": t, "summary": m}


def _record_ev(acc: _Acc, item: Mapping[str, Any], reason: str, *, redacted: bool = False) -> None:
    if _is_vendor(item):
        keys = ("summary",) if redacted else ("title", "summary")
        acc.withheld_vendor_prose.extend(item[key] for key in keys if item[key])
    ev_name = "news_pack_excerpt_redacted" if redacted else "news_pack_item_revoked"
    acc.events.append(
        {"event": ev_name, "item_id": item["id"], "item_kind": item["item_kind"], "reason": reason}
    )
    bucket, emit = (acc.redacted, log.info) if redacted else (acc.omitted, log.warning)
    bucket[reason] = bucket.get(reason, 0) + 1
    emit("%s id=%s reason=%s", ev_name, item["id"], reason)


def _eval_story_summary(
    item: Mapping[str, Any],
    st_row: tuple[Any, ...] | None,
    ex_live: tuple[str, int, int],
    acc: _Acc,
) -> tuple[str, bool] | None:
    kd_s, l_ex, l_ex_ep = ex_live
    vendor = _is_vendor(item)
    pfx = "vendor" if vendor else "signal"
    if st_row is None:
        _record_ev(acc, item, f"{pfx}_source_revoked")
        return None
    try:
        st_src_i = _int_val(st_row[1], "stories.source_id")
    except ValueError:
        st_src_i = -1
    if (
        st_src_i != int(item["source_id"])
        or str(st_row[2] or "").strip() != str(item["title"]).strip()
    ):
        _record_ev(acc, item, f"{pfx}_source_revoked")
        return None
    if kd_s == "filing" or (vendor and not item["used_excerpt"]):
        return "", False
    if vendor and (l_ex != 1 or l_ex_ep != item["excerpt_epoch"]):
        _record_ev(acc, item, "vendor_excerpt_disabled", redacted=True)
        return "", False
    sealed_sum = str(item["summary"]).strip()[: _san.SUMMARY_LIMIT]
    live_sum = str(st_row[3] or "").strip()[: _san.SUMMARY_LIMIT]
    if live_sum != sealed_sum:
        _record_ev(acc, item, f"{pfx}_source_revoked")
        return None
    return sealed_sum, vendor and bool(sealed_sum)


def _eval_and_admit(
    item: Mapping[str, Any],
    src_row: tuple[Any, ...] | None,
    st_row: tuple[Any, ...] | None,
    acc: _Acc,
) -> None:
    vendor = _is_vendor(item)
    pfx = "vendor" if vendor else "signal"
    if src_row is None:
        return _record_ev(acc, item, f"{pfx}_source_revoked")
    _, state, kind, url, ai_p, ex_p, ai_ep, ex_ep = src_row
    st_s, kd_s = str(state or "").strip().lower(), str(kind or "").strip().lower()
    exp_k, s_url = str(item["source_kind"]).strip().lower(), str(url or "").strip()
    if (
        st_s != "approved"
        or kd_s != exp_k
        or s_url != str(item["source_url"]).strip()
        or kd_s == "market"
    ):
        return _record_ev(acc, item, f"{pfx}_source_revoked")
    try:
        l_ai, l_ai_ep = _int_val(ai_p, "ai_permitted"), _int_val(ai_ep, "ai_epoch")
        l_ex, l_ex_ep = _int_val(ex_p, "shared_excerpt_permitted"), _int_val(ex_ep, "excerpt_epoch")
    except ValueError:
        return _record_ev(acc, item, f"{pfx}_ai_disabled")
    if kd_s != "filing" and (
        item.get("ai_permitted") is not True or l_ai != 1 or l_ai_ep != item["ai_epoch"]
    ):
        return _record_ev(acc, item, f"{pfx}_ai_disabled")
    if (res := _eval_story_summary(item, st_row, (kd_s, l_ex, l_ex_ep), acc)) is None:
        return None
    sm, used_ex = res
    dp = item.get("display_only_url")
    extra = [dp] if isinstance(dp, str) and dp.strip() else ()
    sid, iid = int(item["source_id"]), str(item["id"])
    v_sn = _scrub_urls(str(item["source_name"]), extra)
    v_tt, v_sm = _scrub_urls(str(item["title"]), extra), _scrub_urls(sm, extra)
    acc.view_items.append(_vr(iid, item["published_at"], v_sn, v_tt, v_sm))
    acc.admitted.append(AdmittedSignalItem(sid, kd_s, s_url, used_ex, l_ai_ep, l_ex_ep))
    return None


def _add_local_evidence(acc: _Acc, attachments: Iterable[Mapping[str, Any]], as_of: date) -> None:
    for att in attachments:
        summary = str(att["summary"])
        subject = str(att["subject"])
        acc.prose.extend(x for x in (subject, summary, str(att["protected_prose"])) if x.strip())
        if reason := run_local_exclusion(att["date_utc"], as_of):
            _record_ev(acc, att, reason)
            continue
        label = _scrub_urls(f"Run-local email ({att['filename']})")
        acc.view_items.append(
            _vr(
                str(att["id"]),
                att["date_utc"],
                label,
                _scrub_urls(subject),
                _scrub_urls(summary)[: _san.SUMMARY_LIMIT],
            )
        )


def build_news_pack_model_view(
    sealed_raw: bytes, *, signal_root: Path | None
) -> NewsPackModelViewResult:
    """Build store-verified news_pack_view.json, AdmittedSignalSet, and protected prose."""
    sealed = load_sealed_news_pack(sealed_raw)
    selected, sealed_sid = sealed["selected_items"], sealed["signal_store_id"]
    acc = _Acc(omitted=dict(sealed.get("excluded_counts", {})))
    acc.prose.extend(
        item[key]
        for item in selected
        if _is_vendor(item)
        for key in ("title", "summary")
        if item[key]
    )
    if contains_portal_host(sealed["issuer_name"]):
        raise ValueError("News Pack issuer name contains a vendor portal reference")
    if selected:
        src_ids = sorted({int(i["source_id"]) for i in selected})
        st_ids = sorted({int(i["story_id"]) for i in selected})

        def _rl(
            c: sqlite3.Connection,
        ) -> tuple[str | None, dict[int, tuple[Any, ...]], dict[int, tuple[Any, ...]]] | None:
            if not (_V_COLS <= _cols(c, "sources") and _P_ST_COLS <= _cols(c, "stories")):
                return None
            srcs = {s: r for s in src_ids if (r := c.execute(_SOURCE_SQL, (s,)).fetchone())}
            sts = {s: r for s in st_ids if (r := c.execute(_STORY_SQL, (s,)).fetchone())}
            return _store_id(c), srcs, sts

        live = _ro_db(signal_root, _rl)
        if live is None or not live[0] or live[0] != sealed_sid:
            tag = "db_unavailable" if live is None else "store_mismatch"
            for it in selected:
                _record_ev(acc, it, f"{'vendor' if _is_vendor(it) else 'signal'}_{tag}")
        else:
            for it in selected:
                _eval_and_admit(
                    it, live[1].get(int(it["source_id"])), live[2].get(int(it["story_id"])), acc
                )
    _add_local_evidence(acc, sealed["run_local_attachments"], date.fromisoformat(sealed["as_of"]))
    _min_dt = datetime.min.replace(tzinfo=UTC)
    acc.view_items.sort(
        key=lambda r: (_parse_utc(r["published_at"]) or _min_dt, str(r["id"])), reverse=True
    )
    om_c, red_c = dict(sorted(acc.omitted.items())), dict(sorted(acc.redacted.items()))
    view_d: dict[str, Any] = {
        "as_of": sealed["as_of"],
        "issuer": sealed["issuer_name"],
        "items": acc.view_items,
        "omitted_counts": om_c,
        "redacted_excerpt_counts": red_c,
        "schema": NEWS_PACK_VIEW_SCHEMA,
        "window_from": sealed["window_from"],
        "window_label": sealed["window_label"],
        "window_to": sealed["window_to"],
    }
    adm = (
        AdmittedSignalSet(sealed_sid).with_items(acc.admitted, signal_store_id=sealed_sid)
        if acc.admitted
        else AdmittedSignalSet()
    )
    pr, ev = tuple(dict.fromkeys(acc.prose)), tuple(acc.events)
    rl_fns = tuple(dict.fromkeys(str(att["filename"]) for att in sealed["run_local_attachments"]))
    return NewsPackModelViewResult(
        _cjson(view_d),
        view_d,
        adm,
        pr,
        om_c,
        red_c,
        ev,
        rl_fns,
        tuple(dict.fromkeys(acc.withheld_vendor_prose)),
    )


def resolve_delivery_display_url(sealed_raw: bytes, citation_id: str) -> str | None:
    """Resolve an opaque news_pack:<id> citation to its validated https display_only_url."""
    sealed = load_sealed_news_pack(sealed_raw)
    if not isinstance(citation_id, str) or not citation_id.startswith("news_pack:"):
        return None
    if not (target_id := citation_id.removeprefix("news_pack:").strip()):
        return None
    for item in sealed["selected_items"]:
        if (
            item["id"] == target_id
            and item["item_kind"] == "signal_vendor_email"
            and str(item.get("source_kind", "")).strip().lower() == "vendor_email"
        ):
            raw_u = item.get("display_only_url")
            if isinstance(raw_u, str) and raw_u.strip():
                return _san.unwrap_and_validate_portal_url(raw_u)
            return None
    return None
