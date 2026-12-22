"""Published CP-8 run-changes feed, portfolio filters, and covenant flags for Signal."""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import SplitResult, parse_qsl, quote

from deploy_vii.report_view import pathways
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts.watchlists import Missing, WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.http_base import Handler, Reply
from deploy_workflow.inbox.layout import Layout
from react_frontend import admission, market, sources
from react_frontend.coverage_engine import live_builder, live_market, profiles, risk_extractors
from react_frontend.coverage_engine import service_projections as sp
from react_frontend.coverage_engine.authz import AuthzDenied, CoverageAuthorizer, Principal

type Row = dict[str, Any]
PREFIX, RUN_CHANGES_PATH = "/connected/signal", "/connected/signal/run-changes"
_PF_KEYS = ("portfolioScope", "portfolioKey", "runFolder")
_PARAMS = {"issuerKey", "covenantFlagged", "watchlistId", *_PF_KEYS}
_BAD_ESC = re.compile(r"%(?![0-9A-Fa-f]{2})")
_CP_PAREN = re.compile(r"(?<=\w)\s*\((CP-[A-Z0-9]+)\)")
_CP_CODE = re.compile(r"(?<![\w-])CP-[A-Z0-9]+(?![\w-])")
_MD_EMPH = re.compile(r"[*`]+|(?<!\w)_+|_+(?!\w)")
_SOURCE_OPEN = re.compile(r"(?i)\s*\(\s*Sources?\s*:")
_PARA_BREAK = re.compile(r"\r?\n[ \t]*\r?\n")
_ABBREVIATIONS = (
    *("pp", "approx", "est", "ca", "no", "nos", "inc", "corp", "co", "ltd", "vs", "st", "mr"),
    *("mrs", "ms", "dr", "vol", "sec", "ex", "art", "ch", "fig", "pg", "ref"),
    *("jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"),
)
_SENTENCE_BREAK = re.compile(
    r"(?<=[.!?])(?<!\b[A-Za-z]\.[A-Za-z]\.)(?<![\s(\[,;:/\"'—–][cpv]\.)(?<!^[cpv]\.)"
    + "".join(rf"(?<!(?i:\b{word})\.)" for word in _ABBREVIATIONS)
    + r"[ \t]+(?=[A-Z])"
)
_REF_RE = re.compile(
    r"(?i)(?:^|\n|;\s*)\s*Basis\s*:[^\n]*|\b(?:sha256\s*:\s*)?"
    r"(?=[0-9a-f]*[a-f])[0-9a-f]{32,}\b|\b[\w-]+(?:\.[\w-]+)*\."
    r"(?:jsonl?|x?html?|xml|pdf|docx?|xlsx?|xlsm|csv|tsv|pptx?|txt|md|zip)\b"
)
_EXTRA_RAW = (
    "CP-1E:Adjusted debt|CP-2B:Event and catalyst risk|CP-2C:Sponsor and governance|"
    "CP-2F:Environmental, social and governance risks|CP-3B:Portfolio fit|CP-6A:Portfolio posture|"
    "CP-3A:Instrument priority and recovery|CP-5A:Cross-module audit|CP-MODEL:Cash flow model"
)
_EXTRA = dict(re.findall(r"(CP-[^:]+):([^|]+)", _EXTRA_RAW))
_UNNAMED = frozenset({"CP-MEMO", "CP-OS", "CP-PARSE", "CP-L20", "CP-L23", "CP-L30", "CP-L40"})
_NUM = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_TRAJ = re.compile(r"(?i)^Basis:\s*Cross-run trajectory \(([^,]+),\s*([^)]+)\)")
_CAUSES = frozenset({"method change", "correction", "presentation", "unresolved"})
_ISSUER_CAUSES = _CAUSES - {"presentation"}
_BENIGN_WAIVER = re.compile(
    r"(?i)^(?:[-—–]|n/?a|nil|none(?:\s+(?:active|needed|required))?|not\s+(?:applicable|"
    r"needed|required)|no(?:\s+(?:active\s+)?(?:waiver|amendment)(?:\s+(?:needed|required))?)?)?$"
)
_PATHWAYS = {p.id: p.title for p in pathways()} | {"short_snapshot": "Short credit snapshot"}
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class CompanionDeps:
    layout: Layout
    watchlists: WatchlistStore | None = None
    market_desk: market.Desk | None = None


def is_signal_companion_path(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def _err(st: int, code: str, msg: str, hdrs: dict[str, str] | None = None) -> Reply:
    return Reply(st, {"error": code, "message": msg}, {"Cache-Control": "no-store", **(hdrs or {})})


def _handoffs(ws: Row, rec: Row, run_key: str) -> Mapping[str, Any]:
    ok = rec.get("publicationVerified") is True and rec.get("assessmentScope") != "unverified"
    return live_builder._handoffs(ws, rec, run_key)[0] if ok else {}


def _prefix_tail(out: Sequence[str], segment: str) -> str:
    """Last non-whitespace char in ``out`` + ``segment``, or ``""``."""
    for chunk in (segment, *reversed(out)):
        for ch in reversed(chunk):
            if not ch.isspace():
                return ch
    return ""


def _unclosed_source_end(
    text: str, start: int, out: Sequence[str], segment: str
) -> tuple[int, str]:
    """Where an unclosed ``(Source: ...`` span starting at ``start`` ends on its opening line,
    and any period needed to preserve sentence separation before following prose."""
    line_end = text.find("\n", start)
    limit = len(text) if line_end < 0 else line_end
    if limit > start and text[limit - 1] == "\r":
        limit -= 1
    if (br := _SENTENCE_BREAK.search(text, start, limit)) is not None:
        last_char = _prefix_tail(out, segment)
        if not last_char:
            return br.end(), ""
        if last_char in ".!?":
            return br.start(), ""
        return br.start(), "."
    return limit, ""


def _paragraph_end(text: str, pos: int) -> int:
    match = _PARA_BREAK.search(text, pos)
    return len(text) if match is None else match.start()


def _paren_closes(text: str, start: int, end: int) -> dict[int, int]:
    """Map each balanced ``(`` in ``text[start:end]`` to the index after its ``)``."""
    stack: list[int] = []
    closes: dict[int, int] = {}
    for idx in range(start, end):
        ch = text[idx]
        if ch == "(":
            stack.append(idx)
        elif ch == ")" and stack:
            closes[stack.pop()] = idx + 1
    return closes


def _strip_sources(text: str) -> str:
    """`text` without its "(Source: ...)" spans; a span ends at its balanced ")" (nested
    parentheses included, across single newlines within a paragraph), or at the sentence break /
    end of the opening line when unbalanced."""
    out: list[str] = []
    pos = 0
    para_end = -1
    closes: dict[int, int] = {}
    while (found := _SOURCE_OPEN.search(text, pos)) is not None:
        if found.end() > para_end:
            para_end = _paragraph_end(text, found.end())
            closes = _paren_closes(text, found.start(), para_end)
        segment = text[pos : found.start()]
        end = closes.get(text.find("(", found.start(), found.end()))
        suffix = ""
        if end is None:
            end, suffix = _unclosed_source_end(text, found.end(), out, segment)
        if segment:
            out.append(segment)
        if suffix:
            out.append(suffix)
        pos = end
    return "".join(out) + text[pos:]


def _clean(text: str, pw: str | None = None) -> str:
    names, known = (n := module_names(pw) | _EXTRA), n.keys() | _UNNAMED
    s = _CP_PAREN.sub(
        lambda m: "" if m[1] in known else m[0], _REF_RE.sub("", _strip_sources(text))
    )
    t = _CP_CODE.sub(lambda m: names.get(m[0], "Unnamed module") if m[0] in known else m[0], s)
    return re.sub(r" {2,}", " ", t).strip()


def _pw_label(pw: object) -> str:
    if not isinstance(pw, str) or not pw.strip():
        return "Pathway not recorded"
    return _PATHWAYS.get(pw.strip()) or pw.strip().replace("_", " ").capitalize()


def _scope_from_params(params: Mapping[str, str]) -> Row:
    if "covenantFlagged" in params and params["covenantFlagged"] not in {"true", "false"}:
        raise ValueError("covenantFlagged must be 'true' or 'false'.")
    has_wl, has_pf = "watchlistId" in params, any(k in params for k in _PF_KEYS)
    if has_wl and has_pf:
        raise ValueError("Cannot combine watchlistId with portfolio parameters.")
    if has_wl:
        return {"kind": "watchlist", "watchlistId": params["watchlistId"]}
    if not has_pf:
        return {"kind": "all"}
    ps, pk, rf = params.get("portfolioScope"), params.get("portfolioKey"), params.get("runFolder")
    if ps not in {"standing", "run"} or not pk or (ps == "standing") == (rf is not None):
        raise ValueError("Invalid portfolio scope parameters.")
    extra = {"runFolder": rf} if rf else {}
    return {"kind": "portfolio", "portfolioScope": ps, "key": pk} | extra


def _pack_quals(pack: Mapping[str, Any], pw: str | None) -> list[str]:
    quals: list[str] = []
    prior = pack["prior"] if isinstance(pack.get("prior"), Mapping) else {}
    cur = pack["current"] if isinstance(pack.get("current"), Mapping) else {}
    pp, cp = prior.get("pathway"), cur.get("pathway")
    if isinstance(pp, str) and isinstance(cp, str) and pp and cp and pp != cp:
        pa, ca = prior.get("as_of") or "unknown", cur.get("as_of") or "unknown"
        quals.append(f"Cross-pathway comparison: {_pw_label(pp)} ({pa}) vs {_pw_label(cp)} ({ca})")
    if "explicit" in (prior.get("selection"), cur.get("selection")):
        quals.append("Explicit module subset selection")
    if prior.get("format") == "earlier":
        quals.append("Earlier run in earlier format")
    ms = prior.get("methods_changed") or ()
    quals.extend(_clean(m.strip(), pw) for m in ms if isinstance(m, str) and m.strip())
    if type(ov := pack.get("overflow_count")) is int and ov > 0:
        noun = "run is" if ov == 1 else "runs are"
        quals.append(f"{ov} older eligible {noun} outside the 25-run comparison window")
    for m in (x for x in pack.get("measures") or () if isinstance(x, Mapping)):
        lbl = _clean(str(m.get("label") or m.get("key") or ""), pw)
        pfx = f"{lbl}: " if lbl else ""
        if m.get("comparable") == "no":
            rsn = _clean(str(m.get("reason") or "Not comparable"), pw)
            tag = "" if rsn.casefold().startswith("not comparable") else "Not comparable — "
            quals.append(f"{pfx}{tag}{rsn}")
        if m.get("same_period") is True:
            d = str(m.get("difference") or "").strip().replace("\u2212", "-").replace(",", "")
            if _NUM.fullmatch(d) and Decimal(d) != 0:
                quals.append(f"{pfx}Same-period analysis change")
    return quals


def _section_quals(sections: Sequence[Mapping[str, Any]], pw: str | None) -> list[str]:
    quals: list[str] = []
    for sec in profiles._findings(None, sections):
        hd = sec["heading"].casefold()
        if hd in {"what changed: the issuer", "what changed: the analysis"}:
            for r in profiles._table_rows(sec):
                c = {k.strip("*_` ").casefold(): _MD_EMPH.sub("", v).strip() for k, v in r.items()}
                cause = _clean(c.get("cause", ""), pw)
                if hd == "what changed: the issuer":
                    eff = _clean(c.get("effect on the credit view", ""), pw)
                    hit = eff.casefold().startswith(("not comparable", "same definition"))
                    if hit or cause.casefold() in _ISSUER_CAUSES:
                        m = _clean(c.get("measure or fact") or c.get("measure", ""), pw)
                        quals.append(f"{m}: {eff or cause}" if m else (eff or cause))
                elif cause.casefold() in _CAUSES:
                    mod, st = _clean(c.get("module", ""), pw), _clean(c.get("status", ""), pw)
                    head = f"{mod} ({st})" if mod and st else (mod or st)
                    text = f"{head}: {cause}" if head else cause
                    quals.append(f"{text} — {w}" if (w := _clean(c.get("why", ""), pw)) else text)
    return quals


def _trajectory(pack: Mapping[str, Any], secs: Sequence[Row], pw: str | None) -> list[Row]:
    def _row(rf: object, ao: object, sl: object, bl: str | None, mc: list[str]) -> Row:
        row: Row = {"runFolder": rf, "asOf": ao, "pathway": sl}
        return row | {"pathwayLabel": _pw_label(sl), "bottomLine": bl, "methodsChanged": mc}

    if isinstance(hist := pack.get("run_history"), Sequence):
        rows: list[Row] = []
        for r in (x for x in hist if isinstance(x, Mapping)):
            r_pw = rp_s if isinstance(rp_s := r.get("pathway"), str) and rp_s.strip() else pw
            bl = _clean(r["bottom_line"], r_pw) if isinstance(r.get("bottom_line"), str) else None
            ms = r.get("methods_changed") or ()
            mc = [x for m in ms if isinstance(m, str) and (x := _clean(m, r_pw))]
            rows.append(_row(r.get("run"), r.get("as_of"), r.get("pathway"), bl, mc))
        return rows
    out: list[Row] = []
    for sec in profiles._findings(None, secs):
        if sec["heading"].casefold() == "cross-run trajectory & summary":
            for blk in (b for b in sec.get("blocks", ()) if b.get("type") == "text"):
                lines = [ln.strip() for ln in blk["text"].splitlines() if ln.strip()]
                basis = next((m for ln in lines if (m := _TRAJ.match(ln))), None)
                body = " ".join(ln for ln in lines if not _TRAJ.match(ln))
                if basis and body:
                    out.append(
                        _row(None, basis[1].strip(), s := basis[2].strip(), _clean(body, s), [])
                    )
    return out


def _covenant_flags(pub: Row, names: Mapping[str, str], amber: Decimal) -> dict[str, Row]:
    ws, flagged = pub["workspace"], {}
    for key, (run_key, run, entry) in live_builder._latest(pub).items():
        handoffs = _handoffs(ws, run, run_key)
        cov = "CP-4A" if "CP-4A" in handoffs else ("CP-4" if "CP-4" in handoffs else None)
        tests_out, flags = [], set()
        for t in risk_extractors.extract_covenants(sections=handoffs[cov]).tests if cov else ():
            f: list[str] = []
            if t.applies is True and (h := t.headroom) is not None:
                unit = {"×": "x", "pp": "%"}.get(u := t.unit.strip().casefold(), u)
                if h <= 0 or (unit == "%" and h < amber) or (unit == "x" and h <= Decimal("0.5")):
                    f.append("breached" if h <= 0 else "tight_headroom")
            wv = (t.waiver_status or "").strip(" .\t")
            if t.applies is not False and not _BENIGN_WAIVER.match(wv):
                f.append("waiver")
            if f:
                flags.update(f)
                hd = None if t.headroom is None else str(t.headroom)
                tr: Row = {"name": t.name, "headroom": hd, "unit": t.unit, "flags": f}
                tests_out.append(tr | {"waiverStatus": t.waiver_status})
        if flags:
            fr: Row = {"issuerKey": key, "issuerName": names.get(key, key)}
            fr["runAsOf"], fr["runFolder"] = entry.get("date") or run.get("asOf"), run["folder"]
            fr["flags"], fr["tests"] = sorted(flags), tests_out
            flagged[key] = fr
    return flagged


def _run_changes_items(
    cat: Mapping[str, Row], cp8: list[tuple[Row, Any, Row]], names: Mapping[str, str], flagged: Row
) -> list[Row]:
    items: list[Row] = []
    for rec, secs, pack in cp8:
        pw, folder = rec.get("pathway"), rec["folder"]
        prior = pr if isinstance(pr := pack.get("prior"), Mapping) else {}
        proj = profiles.extract_reader_projection(module_code="CP-8", sections=secs)
        raw_q = [*(_pack_quals(pack, pw) if pack else ()), *_section_quals(secs, pw)]
        ik, pp = rec.get("issuerKey") or folder, prior.get("pathway")
        ov = ov_raw if type(ov_raw := pack.get("overflow_count")) is int and ov_raw > 0 else 0
        it: Row = {"runFolder": folder, "issuerKey": ik, "issuerName": names.get(ik) or ik}
        it["runAsOf"], it["pathway"] = cat.get(folder, {}).get("date") or rec.get("asOf"), pw
        it["pathwayLabel"], it["priorRunFolder"] = _pw_label(pw), prior.get("run")
        it["priorAsOf"], it["priorPathway"] = prior.get("as_of"), pp
        it["priorPathwayLabel"] = _pw_label(pp) if pp else None
        it["bottomLine"] = _clean(proj.bottom_line, pw) if proj.bottom_line else None
        it["keyFindings"] = [_clean(p, pw) for p in proj.key_findings]
        it["contraryEvidence"] = [_clean(p, pw) for p in proj.contrary_evidence]
        it["limitations"] = [_clean(p, pw) for p in proj.limitations]
        it["qualifiers"] = list(dict.fromkeys(q for q in raw_q if q))
        it["overflowCount"], it["trajectory"] = ov, _trajectory(pack, secs, pw)
        it["covenantFlagged"], it["reportHref"] = ik in flagged, f"/report/{quote(folder, safe='')}"
        items.append(it)
    items.sort(key=lambda item: (item["issuerName"].casefold(), item["runFolder"]))
    items.sort(key=lambda item: item["runAsOf"] or "", reverse=True)
    return items


def _scope_issuers(
    scope: Row, principal: Principal, deps: CompanionDeps, portfolios: Sequence[Row], m_rows: Row
) -> set[str] | None:
    if scope["kind"] == "all":
        return None
    if scope["kind"] == "watchlist":
        if deps.watchlists is None or principal.account is None:
            raise AuthzDenied(404, "Watchlist not found.")
        try:
            wl = deps.watchlists.get(principal.account, scope["watchlistId"])
        except Missing:
            raise AuthzDenied(404, "Watchlist not found.") from None
        if wl["kind"] != "instruments":
            return set(wl["items"])
        w_rows = [v | {"key": k} for k, v in m_rows.items()]
        return {r["key"] for r in sp.watchlist_rows(w_rows, wl)}
    tgt = (scope.get("portfolioScope"), scope.get("key"), scope.get("runFolder"))
    by_id = {(p["portfolioScope"], p["key"], p["runFolder"]): p["issuerKeys"] for p in portfolios}
    if (tgt[0] == "standing" and tgt[1] not in rp.STANDING) or tgt not in by_id:
        raise AuthzDenied(404, "Portfolio not found.")
    return set(by_id[tgt])


def _publication(layout: Layout) -> Row:
    if not admission.has_library_db(layout):
        return live_builder._publication(layout)
    flt = admission.admitted_filter(layout)
    if flt.state_blocked:
        return {
            "catalogue": {"real": []},
            "workspace": {"runs": {}, "outputs": {}, "handoffs": {}},
            "publicationLoaded": False,
        }
    with closing(admission.open_library_ro(layout)) as db:
        db.execute("BEGIN")
        pub = sources.db_publication(db, flt)
    return {**pub, "publicationLoaded": True}


def build_signal_companions(
    principal: Principal, deps: CompanionDeps, *, params: dict[str, str] | None = None
) -> Row:
    query = params or {}
    scope = _scope_from_params(query)
    auth = CoverageAuthorizer(deps.watchlists, admission.run_owner_lookup(deps.layout))
    auth.authorize_scope(principal, scope)
    pub = _publication(deps.layout)
    ws, newest = pub["workspace"], live_builder._latest(pub)
    raw = {k: e.get("name") or r.get("issuerName") or k for k, (_, r, e) in newest.items()}
    cat = {e["id"]: e for e in pub["catalogue"].get("real", []) if "id" in e}
    cp8: list[tuple[Row, Any, Row]] = []
    for rk, rec in ws.get("runs", {}).items():
        c, secs = rec.get("changes"), _handoffs(ws, rec, rk).get("CP-8")
        if secs and not (isinstance(c, Mapping) and c.get("problem")):
            raw_p = c.get("pack") if isinstance(c, Mapping) else {}
            cp8.append((rec, secs, dict(raw_p) if isinstance(raw_p, Mapping) else {}))
            ik = rec.get("issuerKey") or rec["folder"]
            fb = cat.get(rec["folder"], {}).get("name") or rec.get("issuerName") or ik
            raw.setdefault(ik, fb)
    drawn = profiles.drawn_display_names(list(raw.values())) if raw else {}
    names = {k: drawn[v] for k, v in raw.items()}
    m_rows, amber = {}, Decimal(15)
    if (desk := deps.market_desk) is not None:
        try:
            snap = desk.snapshot()
            amber = Decimal(str(desk.bands().get("covenant_headroom", (15.0, 5.0))[0]))
            pins = desk.pinned_signal_identities(deadline_s=0.15)
            m_rows = live_market.market_fields(pub, snap, pins)[0] if snap is not None else {}
        except (OSError, sqlite3.Error, market.MarketStoreCorrupt) as error:
            _LOG.warning("Signal companions market snapshot unavailable: %s", type(error).__name__)
    flagged = _covenant_flags(pub, names, amber)
    rows = [{"key": k, "tranches": m_rows.get(k, {}).get("tranches", [])} for k in newest]
    pdata = live_builder.read_portfolio_data(deps.layout, ws, rows, newest)
    members = pdata.get("portfolioMembers", {})
    portfolios: list[Row] = []
    for p in sp.metadata(pdata, principal, auth)["portfolios"]:
        ik = members.get((p["portfolioScope"], p.get("runFolder") or "", p["key"]), [])
        ao = str(p["as_of"]) if p.get("as_of") else None
        pf: Row = {"key": p["key"], "name": p["name"], "kind": p["kind"], "issuerKeys": ik}
        pf["portfolioScope"], pf["runFolder"] = p["portfolioScope"], p.get("runFolder")
        pf["asOf"], pf["stored"] = ao, p.get("positions") is not None
        portfolios.append(pf | ({"error": p["error"]} if p.get("error") else {}))
    allowed = _scope_issuers(scope, principal, deps, portfolios, m_rows)
    items = _run_changes_items(cat, cp8, names, flagged)
    ik_q, cf = query.get("issuerKey"), query.get("covenantFlagged")
    items = [i for i in items if allowed is None or i["issuerKey"] in allowed]
    items = [i for i in items if not ik_q or i["issuerKey"] == ik_q]
    items = [i for i in items if cf is None or i["covenantFlagged"] is (cf == "true")]
    fk = sorted(flagged)
    f_defs = (("breached", "Breached / zero headroom"), ("tight_headroom", "Tight headroom"))
    filters = [{"id": "all_flagged", "label": "Covenant-flagged", "issuerKeys": fk}]
    for fid, lbl in (*f_defs, ("waiver", "Waiver / amendment")):
        ks = sorted(k for k, v in flagged.items() if fid in v["flags"])
        filters.append({"id": fid, "label": lbl, "issuerKeys": ks})
    out: Row = {"runChanges": items, "portfolios": portfolios, "covenantFlaggedIssuers": fk}
    return out | {
        "covenantFlagsByIssuer": flagged,
        "covenantQuickFilters": filters,
        "scope": scope,
        "scopeIssuerKeys": sorted(allowed) if allowed is not None else None,
    }


def reply(h: Handler, url: SplitResult, principal: Principal, deps: CompanionDeps) -> Reply | None:
    if not is_signal_companion_path(url.path):
        return None
    if url.path != RUN_CHANGES_PATH:
        return _err(404, "not_found", "Unknown Signal companion route.")
    if h.command != "GET":
        return _err(405, "method_not_allowed", "Method not allowed.", {"Allow": "GET"})
    try:
        cl = h.headers.get_all("Content-Length")
        if url.fragment or _BAD_ESC.search(url.query):
            raise ValueError("Invalid URL or query encoding.")
        if cl is not None and h.content_length() > 0:
            raise ValueError("This request takes no body.")
        pairs = parse_qsl(url.query, True, True, errors="strict", max_num_fields=10)
        params = dict(pairs)
        bad = any(not v.strip() or not v.isprintable() for v in params.values())
        if len(params) != len(pairs) or params.keys() - _PARAMS or bad:
            raise ValueError("Unknown, repeated, or invalid query parameter.")
        payload = build_signal_companions(principal, deps, params=params)
    except AuthzDenied as e:
        return _err(e.status, "forbidden" if e.status == 403 else "not_found", e.message)
    except library_store.LibraryStoreError:
        raise
    except (UnicodeDecodeError, ValueError) as e:
        return _err(400, "invalid_request", str(e))
    return Reply(200, payload, {"Cache-Control": "no-store"})
