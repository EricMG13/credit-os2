"""HTTP routes for IQ Slice 2 skills, topics, evidence, chains, and run handoffs."""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from urllib.parse import SplitResult, parse_qs, quote

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import chains, chat, evidence, files, inputs, spend, topic_keys, view_first
from deploy_workflow.iq import chains_plan as cp
from deploy_workflow.iq import run_handoff as rh
from deploy_workflow.iq import skills_catalog as sc
from deploy_workflow.signal import issuers as si
from deploy_workflow.signal import store as sig_store

from . import iq, iq_chat, iq_tools, iq_tools_s2, iq_topics

_LOG, _STATIC = logging.getLogger(__name__), frozenset({"/skills", "/topics"})
_SID_RX, _CAMEL_RX = re.compile(r"[0-9a-f]{32}"), re.compile(r"_([a-z])")
_LEAF_RX = re.compile(r"/sessions/([^/]+)/(evidence-check|view-first|chains(?:/plan)?|run-drafts)")
_CONT_RX = re.compile(r"/sessions/([^/]+)/chains/([^/]+)/continue")
_ATTACH_RX = re.compile(r"/sessions/([^/]+)/run-drafts/([^/]+)/attach")
_r, _e, _j = http_base.Reply, iq_chat._error, iq_chat._parse_json_object
Deps = iq_chat.Deps


def is_v2_path(path: str) -> bool:
    """Return whether ``path`` belongs to an IQ Slice 2 HTTP endpoint."""
    s = path.removeprefix(iq.PREFIX)
    ok = s in _STATIC or _LEAF_RX.fullmatch(s) or _CONT_RX.fullmatch(s) or _ATTACH_RX.fullmatch(s)
    return path.startswith(iq.PREFIX) and bool(ok)


def build_deep_link(issuer_key: str, draft_id: str, purpose: str) -> str:
    """Build ``/start`` handoff URL cleanly outside ``deploy_workflow/iq``."""
    ik, di = quote(issuer_key, safe=""), quote(draft_id, safe="")
    return f"/start?issuer={ik}&draft={di}&purpose={quote(purpose, safe='')}"


def _camel(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        _CAMEL_RX.sub(lambda m: m[1].upper(), k): (list(v) if isinstance(v, tuple) else v)
        for k, v in row.items()
    }


@contextmanager
def _iq_errors(*, bound_409: bool = False) -> Iterator[None]:
    try:
        yield
    except LookupError:
        raise _e("not_found") from None
    except spend.LabelWouldRise:
        raise _e("label_would_rise") from None
    except (ValueError, TypeError) as err:
        if bound_409 and isinstance(err, ValueError) and "already" in str(err):
            raise _r(409, {"error": "draft_already_bound", "message": "Draft bound."}) from None
        raise _e("invalid_request") from None


def _own(db: sqlite3.Connection, acct: Account, sid: str) -> chat.Session:
    if not _SID_RX.fullmatch(sid) or not iq_chat.may_open_iq(acct):
        raise _e("not_found")
    try:
        found = chat.session(db, sid)
    except chat.Missing:
        raise _e("not_found") from None
    if found.owner_id != acct.id:
        raise _e("not_found")
    return found


def _str(b: Mapping[str, Any], k: str, *, req: bool = True, lim: int = 200) -> str | None:
    if (v := b.get(k)) is None and not req:
        return None
    if not isinstance(v, str) or not (s := v.strip()) or len(s) > lim:
        raise _e("invalid_request")
    return s


def _int(b: Mapping[str, Any], k: str, *, req: bool = True, lo: int = 1) -> int | None:
    if (v := b.get(k)) is None and not req:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < lo:
        raise _e("invalid_request")
    return v


def _slist(b: Mapping[str, Any], k: str) -> list[str]:
    v = b.get(k)
    if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
        raise _e("invalid_request")
    return [x.strip() for x in v]


def _get_skills(url: SplitResult) -> http_base.Reply:
    qs = parse_qs(url.query, keep_blank_values=True)
    if (rs := qs.get("stage", [""])[0].strip()) and (not rs.isdigit() or not 0 <= int(rs) <= 6):
        raise _e("invalid_request")
    items = sc.filter_skills(stage=int(rs) if rs else None, query=qs.get("q", [""])[0].strip())
    return _r(200, {"skills": [_camel(s._asdict()) for s in items]})


_Sig = tuple[dict[str, tuple[str | None, tuple[str, ...]]], list[si.Issuer]]


def _read_signal(sr: Path | None, groups: Mapping[str, Any]) -> _Sig:
    if sr is None or not (sr / "signal" / "signal.db").is_file():
        return {}, []
    try:
        pins = iq_topics._pinned_signal_identities(sr)
        pmap = {p.key: (p.ticker or None, p.aliases) for p in pins}
        with closing(sig_store.open_db(sr, read_only=True)) as sdb:
            r = sdb.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            old = r is not None and int(r[0]) < iq_topics._ISSUERS_SCHEMA_VERSION
            s_all = [] if old else list(si.every(sdb))
        seen, unlinked = {g.name.casefold() for g in groups.values()}, []
        for i in sorted(s_all, key=lambda x: x.name.casefold()):
            if not ((i.library_key and i.library_key in groups) or i.name.casefold() in seen):
                seen.add(i.name.casefold())
                unlinked.append(i)
        return pmap, unlinked
    except (sqlite3.Error, OSError, sig_store.StoreError) as err:
        _LOG.warning("Signal identities unavailable (%s).", type(err).__name__)
        return {}, []


def _irow(k: str, nm: str, r: Any | None, t: str | None, a: list[str]) -> dict[str, Any]:
    d: dict[str, Any] = {"key": k, "name": nm, "asOf": r.as_of if r else None}
    d |= {"hasRun": r is not None, "runLabel": r.label if r else None, "ticker": t, "aliases": a}
    return d if r is not None else d | {"badge": "No run"}


def _topic_issuers(
    d: Deps, pub: iq_topics.Publication, groups: Mapping[str, Any], runs: tuple[Any, ...]
) -> list[dict[str, Any]]:
    latest, bf = inputs.latest_runs(runs), {r.folder: r for r in runs}
    tk = {e["id"]: e.get("ticker") for e in pub["catalogue"]["real"]}
    pmap, unlinked = _read_signal(d.signal_root, groups)
    return [
        _irow(k, i.name, bf[latest[k]], (p := pmap.get(k, (None, ())))[0] or tk.get(k), list(p[1]))
        for k, i in sorted(groups.items(), key=lambda p: (p[1].name.casefold(), p[0]))
    ] + [_irow(f"name:{i.name}", i.name, None, None, list(i.aliases)) for i in unlinked]


def _qhit(q: str, *vals: object) -> bool:
    return not q or any(q in str(v).casefold() for v in vals)


def _get_topics(url: SplitResult, deps: Deps, acct: Account) -> http_base.Reply:
    if (lib := iq._library(deps.tools.layout)).status != "ready":
        raise _e("library_unavailable")
    pub = cast("iq_topics.Publication", iq_chat.read_publication(deps.tools.layout))
    groups = inputs.issuers(lib.runs)
    mem = iq_topics.members(groups, deps.desk, pub, deps.signal_root)
    q = parse_qs(url.query, keep_blank_values=True).get("q", [""])[0].strip().casefold()
    iss = [
        x
        for x in _topic_issuers(deps, pub, groups, lib.runs)
        if _qhit(q, x["name"], x["key"], x.get("ticker") or "", *x["aliases"])
    ]
    wl = [
        {"key": f"watchlist:{w['id']}", "name": w["name"], "kind": w["kind"], "memberCount": c}
        for w in (iq_tools._active_watchlists(deps.tools, acct.id) or ())
        if _qhit(q, w["name"]) and (c := len(w["items"])) >= 0
    ]
    out: dict[str, Any] = {"issuers": iss, "watchlists": wl}
    for ok, kind, names in (
        ("sectors", "sector", mem.catalogue.sectors),
        ("industries", "industry", mem.catalogue.industries),
    ):
        out[ok] = [
            {"key": k, "name": n, "memberCount": len(mem.by_topic.get(k, ()))}
            for n in sorted(names, key=str.casefold)
            if _qhit(q, n) and (k := topic_keys.key_for(kind, n))
        ]
    out["markets"] = {"available": False, "reason": "market_topics_disabled", "items": []}
    return _r(200, out)


def _post_ev(d: Deps, a: Account, sid: str, raw: bytes | None) -> http_base.Reply:
    b, ef = _j(raw), evidence.EvidenceFile
    ikey = cast("str", _str(b, "issuerKey"))
    opts = [_str(b, k, req=False) for k in ("event", "period", "instrument", "termsVersion")]
    ev_d = _str(b, "eventDate", req=False)
    q = evidence.EvidenceQuery(opts[0] or "", opts[1], opts[2], opts[3], ev_d)
    with d.store.read() as db:
        _own(db, a, sid)
        sfs = [ef(f.id, f.name, f.mark, f.state, f.sha256) for f in files.files_of(db, sid)]
    run = iq_tools._read_snapshot_admitted(
        d.tools.layout, lambda db, refs, _a: (True, iq_tools_s2._latest_run(db, refs, ikey))
    )
    return _r(200, _camel(asdict(evidence.check_evidence(q, run[1] if run else None, sfs))))


def _save_vf(db: sqlite3.Connection, meta: tuple[int, str, datetime], vfm: Any, **kw: Any) -> int:
    oid, sid, now = meta
    last = 0
    for pt, txt in vfm.items():
        p = pt.strip() if isinstance(pt, str) else ""
        t = txt.strip() if isinstance(txt, str) else ""
        if not p or not t or len(t) > iq_chat.MAX_TEXT:
            raise _e("invalid_request")
        last = view_first.record(db, owner_id=oid, point=p, text=t, now=now, session_id=sid, **kw)
    return last


def _post_view_first(d: Deps, a: Account, sid: str, raw: bytes | None) -> http_base.Reply:
    b = _j(raw)
    pt = cast("str", _str(b, "point", lim=64))
    cid, tv = _str(b, "chainId", req=False, lim=64), _int(b, "thesisVersionId", req=False)
    sk = _str(b, "subjectKey", req=False)
    with d.store.write() as db, _iq_errors():
        _own(db, a, sid)
        kw: dict[str, Any] = {"chain_id": cid, "thesis_version_id": tv, "subject_key": sk}
        rid = _save_vf(db, (a.id, sid, d.clock()), {pt: b.get("text")}, **kw)
    return _r(201, {"id": rid, "point": pt})


def _spec(
    db: sqlite3.Connection, d: Deps, a: Account, f: chat.Session, b: Mapping[str, Any]
) -> cp.ChainSpec:
    if (md := _str(b, "mode", lim=20)) not in {"auto", "guided", "grill"}:
        raise _e("invalid_request")
    m, sp = spend.month_of(d.clock()), d.spend
    step, brow = Decimal(str(sp.hold_amount(db, f.model))), sp.budget(db, a.id, m)
    rem = max(Decimal("0.00"), brow[0] - sp.month_total(db, a.id, m)) if brow else None
    tv = _int(b, "thesisVersionId", req=False)
    oc = _str(b, "evidenceOutcome", req=False, lim=40) or "use_run"
    args = (_slist(b, "skills"), _slist(b, "topics"), cast("Any", md), step, rem, tv)
    return cp.ChainSpec(*args, cast("Any", oc))


def _ch_d(db: sqlite3.Connection, ch: Any) -> dict[str, Any]:
    return cp.chain_to_dict(ch, drift=chains.thesis_status(db, ch))


def _chains_ep(d: Deps, a: Account, sid: str, raw: bytes | None, mode: str) -> http_base.Reply:
    if mode == "GET":
        with d.store.read() as db:
            _own(db, a, sid)
            q = "SELECT id FROM iq_chains WHERE session_id = ? ORDER BY created_at, id"
            chs = [chains._load_chain(db, str(r[0])) for r in db.execute(q, (sid,)).fetchall()]
            return _r(200, {"chains": [_ch_d(db, c) for c in chs]})
    b = _j(raw)
    if mode == "PLAN":
        with d.store.read() as db, _iq_errors():
            return _r(200, cp.plan_to_dict(cp.plan_chain(_spec(db, d, a, _own(db, a, sid), b))))
    if not isinstance((ap := b.get("acceptPrivate", False)), bool):
        raise _e("invalid_request")
    _, pins, priv_pick = iq_chat.resolve_topic_picks(
        d.tools, a, d.desk, d.signal_root, _slist(b, "topics")
    )
    priv = priv_pick or any(p.label != "public" for p in pins)
    with d.store.write() as db, _iq_errors():
        found = _own(db, a, sid)
        if priv and found.label == "public" and not ap:
            raise _e("label_would_rise")
        plan = cp.plan_chain(_spec(db, d, a, found, b))
        res = chains.start_chain(db, session_id=sid, owner_id=a.id, plan=plan, now=d.clock())
        return _r(201 if res.created else 200, _ch_d(db, res.chain))


def _cont_reply(
    d: Deps, sid: str, res: cp.AdvanceResult, drift: cp.ThesisDrift | None
) -> http_base.Reply:
    ch_d = cp.chain_to_dict(res.chain, drift=drift)
    if res.status == "needs_you" and res.cause == "view_first":
        msg = "View-first notes required."
        vf_b: dict[str, Any] = {"error": "view_first_required", "message": msg}
        return _r(409, vf_b | {"missingPoints": list(res.missing_points), "chain": ch_d})
    if res.status == "refused":
        if res.cause == spend.TOO_LONG:
            raise _e("will_not_fit")
        msg = iq_chat.CODES["stopped"][1]
        return _r(402, {"error": "stopped", "cause": res.cause, "message": msg, "chain": ch_d})
    if res.status == "running" and res.message_id is not None:
        d.waiters.bump(sid)
        d.runner.start(sid, res.message_id)
    return _r(200, cp.advance_to_dict(res) | {"chain": ch_d})


def _post_continue(d: Deps, a: Account, sid: str, cid: str, raw: bytes | None) -> http_base.Reply:
    b = _j(raw)
    rev = cast("int", _int(b, "rev", lo=1))
    ap, vfm = b.get("acceptPrivate", False), b.get("viewFirst")
    if not isinstance(ap, bool) or (vfm is not None and not isinstance(vfm, Mapping)):
        raise _e("invalid_request")
    with d.store.read() as db, _iq_errors():
        found = _own(db, a, sid)
        if (ch := chains._load_chain(db, cid)).session_id != sid:
            raise _e("not_found")
        nxt, model, tv_id = chains._next_runnable(ch.steps), found.model, ch.thesis_version_id
        tkeys = (nxt.topic_key,) if nxt and nxt.topic_key else ()
    _, pins, priv_pick = iq_chat.resolve_topic_picks(d.tools, a, d.desk, d.signal_root, tkeys)
    seat, now = iq_chat._check_seat(d, a.id, model), d.clock()
    ci = _int(b, "confirmStepIdx", req=False, lo=0)
    sp = _str(b, "stepPrompt", req=False, lim=iq_chat.MAX_TEXT)
    with d.store.write() as db, _iq_errors():
        _own(db, a, sid)
        if vfm:
            _save_vf(db, (a.id, sid, now), vfm, chain_id=cid, thesis_version_id=tv_id)
        req = cp.AdvanceRequest(cid, a.id, rev, pins, priv_pick, ap, seat, ci, sp)
        try:
            res = chains.advance_next_step(db, d.spend, req, now=now)
        except cp.ChainRevisionConflict:
            ch_d = _ch_d(db, chains._load_chain(db, cid))
            body: dict[str, Any] = {"error": "revision_conflict", "message": "Chain changed."}
            return _r(409, body | {"chain": ch_d})
        drift = chains.thesis_status(db, res.chain)
    return _cont_reply(d, sid, res, drift)


def _draft_dict(d: rh.RunDraft) -> dict[str, Any]:
    out = _camel(d._asdict()) | {"deepLink": build_deep_link(d.issuer_key, d.id, d.purpose)}
    out.pop("ownerId", None)
    return out


def _resolve_draft_issuer(deps: Deps, ikey: str) -> tuple[str, str | None]:
    if (lib := iq._library(deps.tools.layout)).status != "ready":
        raise _e("unknown_topic")
    groups = inputs.issuers(lib.runs)
    if ikey in groups:
        lbl = "private" if any(r.label != "public" for r in groups[ikey].runs) else "public"
        return groups[ikey].name, lbl
    for i in _read_signal(deps.signal_root, groups)[1]:
        if f"name:{i.name}" == ikey:
            return i.name, None
    raise _e("unknown_topic")


def _drafts_ep(
    d: Deps, a: Account, sid: str, raw: bytes | None, target: tuple[str, str | None]
) -> http_base.Reply:
    kind, did = target
    if kind == "GET":
        with d.store.read() as db:
            _own(db, a, sid)
            q = "SELECT * FROM iq_run_drafts WHERE session_id=? ORDER BY created_at, id"
            drafts = [_draft_dict(rh._draft(r)) for r in db.execute(q, (sid,)).fetchall()]
            return _r(200, {"drafts": drafts})
    b = _j(raw)
    if did is not None:
        rid = cast("str", _str(b, "runId", lim=160))
        dig = cast("str", _str(b, "deliveryDigest", lim=64))
        with d.store.write() as db, _iq_errors(bound_409=True):
            _own(db, a, sid)
            bind_req = rh.DraftBindRequest(did, sid, rid, dig)
            return _r(200, _draft_dict(rh.record_draft_result(db, bind_req, now=d.clock())))
    ik, p = cast("str", _str(b, "issuerKey")), cast("str", _str(b, "purpose", lim=80))
    fids = b.get("fileIds", [])
    if not isinstance(fids, list) or len(fids) > 50:
        raise _e("invalid_request")
    if any(isinstance(x, bool) or not isinstance(x, int) or not 1 <= x < 2**63 for x in fids):
        raise _e("invalid_request")
    iname, ilabel = _resolve_draft_issuer(d, ik)
    qr = _str(b, "queueReason", req=False, lim=400)
    with d.store.write() as db, _iq_errors():
        _own(db, a, sid)
        draft_req = rh.DraftRequest(sid, a.id, ik, iname, p, fids, ilabel, qr)
        res = rh.create_or_reopen_draft(db, draft_req, now=d.clock())
    return _r(201 if res.created else 200, _draft_dict(res.draft))


def reply(
    h: http_base.Handler, url: SplitResult, deps: Deps | iq.Off | None, acct: Account | None
) -> http_base.Reply | None:
    """Route IQ Slice 2 requests; return ``None`` outside Slice 2 paths."""
    if deps is None or not is_v2_path(url.path):
        return None
    if acct is None or acct.disabled:
        raise _e("unauthorized")
    if isinstance(deps, iq.Off):
        body = iq._refusal("iq_unavailable")
        if acct.profile_type == "admin":
            body["reason"] = deps.reason
        return _r(409, body)
    sub, method = url.path.removeprefix(iq.PREFIX), h.command
    if (method, sub) in {("GET", "/skills"), ("GET", "/topics")}:
        if not iq_chat.may_open_iq(acct):
            raise _e("forbidden")
        return _get_skills(url) if sub == "/skills" else _get_topics(url, deps, acct)
    raw = iq_chat._read_write_body(h)
    if method == "POST" and (m := _CONT_RX.fullmatch(sub)):
        return _post_continue(deps, acct, m[1], m[2], raw)
    if method == "POST" and (m := _ATTACH_RX.fullmatch(sub)):
        return _drafts_ep(deps, acct, m[1], raw, ("ATTACH", m[2]))
    if m := _LEAF_RX.fullmatch(sub):
        sid, leaf = m[1], m[2]
        table: dict[tuple[str, str], Callable[[], http_base.Reply]] = {
            ("POST", "evidence-check"): lambda: _post_ev(deps, acct, sid, raw),
            ("POST", "view-first"): lambda: _post_view_first(deps, acct, sid, raw),
            ("POST", "chains/plan"): lambda: _chains_ep(deps, acct, sid, raw, "PLAN"),
            ("GET", "chains"): lambda: _chains_ep(deps, acct, sid, None, "GET"),
            ("POST", "chains"): lambda: _chains_ep(deps, acct, sid, raw, "POST"),
            ("GET", "run-drafts"): lambda: _drafts_ep(deps, acct, sid, None, ("GET", None)),
            ("POST", "run-drafts"): lambda: _drafts_ep(deps, acct, sid, raw, ("POST", None)),
        }
        if (fn := table.get((method, leaf))) is not None:
            return fn()
    raise _e("not_found")
