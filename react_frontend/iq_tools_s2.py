"""IQ Slice 2 inbound tools: deterministic evidence check and A5 run draft hand-off."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from deploy_workflow.accounts import store as account_store
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, chat_store, evidence, files, inputs, run_handoff, runner
from deploy_workflow.iq.chat import Label, Labelled

from . import iq_tools

SLICE2_ALLOWED: Final[tuple[str, ...]] = ("check_evidence", "propose_run_draft")
_LOG = logging.getLogger(__name__)
_STR = {"type": "string"}


@dataclass(frozen=True)
class Slice2ToolDeps:
    """Dependencies handed to IQ Slice 2 tools."""

    layout: Layout
    chats: chat_store.ChatStore
    clock: Callable[[], datetime]


def _s(args: Mapping[str, Any], key: str, limit: int = 200) -> str | None:
    if (raw := args.get(key)) is None:
        return None
    if type(raw) is not str or len(raw) > limit or "\x00" in raw:
        raise ValueError(f"Invalid {key}.")
    return raw.strip() or None


def _req(args: Mapping[str, Any], key: str, limit: int = 200) -> str:
    if (val := _s(args, key, limit)) is None:
        raise ValueError(f"Missing {key}.")
    return val


def _fids(args: Mapping[str, Any]) -> tuple[int, ...]:
    if (raw := args.get("file_ids")) is None:
        return ()
    if not isinstance(raw, list) or len(raw) > 50:
        raise ValueError("Invalid file_ids.")
    if any(type(x) is not int or not 1 <= x < 2**63 for x in raw):
        raise ValueError("Invalid file_ids.")
    return tuple(raw)


def _txt(val: object) -> str | None:
    return val if isinstance(val, str) and val.strip() else None


def _resolve_ref(
    refs: tuple[inputs.RunRef, ...], issuer_key: str, *, include_private: bool
) -> inputs.RunRef | None:
    if include_private:
        issuer = inputs.issuers(refs).get(issuer_key)
        return None if issuer is None else issuer.runs[0]
    matches = [
        ref
        for issuer, ref in iq_tools._visible_issuers(refs, include_private=False)
        if issuer.key == issuer_key
    ]
    return matches[0] if len(matches) == 1 else None


def _latest_run(
    db: sqlite3.Connection,
    refs: tuple[inputs.RunRef, ...],
    issuer_key: str,
    *,
    include_private: bool = True,
) -> evidence.EvidenceRun | None:
    if (ref := _resolve_ref(refs, issuer_key, include_private=include_private)) is None:
        return None
    payload = library_store.get_run_payload(db, ref.folder)
    raw_rec = payload.get("run") if isinstance(payload, Mapping) else None
    rec: Mapping[str, Any] = raw_rec if isinstance(raw_rec, Mapping) else {}
    ri, inst = rec.get("instruments"), None
    if isinstance(ri, Sequence) and not isinstance(ri, (str, bytes)):
        inst = tuple(x for x in ri if _txt(x)) or None
    tv = _txt(rec.get("terms_version")) or _txt(rec.get("termsVersion"))
    return evidence.EvidenceRun(
        ref.folder, ref.digest, ref.as_of or "", _txt(rec.get("period")), inst, tv, ref.label
    )


def _check_ev(deps: Slice2ToolDeps, args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
    if not isinstance(args, Mapping):
        return Labelled("Invalid arguments.", "public")
    try:
        key = _req(args, "issuer_key")
        q_a = (_s(args, "event") or "", _s(args, "period"), _s(args, "instrument"))
        q = evidence.EvidenceQuery(*q_a, _s(args, "terms_version"), _s(args, "event_date"))
    except ValueError:
        return Labelled("Invalid arguments.", "public")
    try:
        with deps.chats.read() as db:
            sess = chat.session(db, ctx.session_id)
            stored = files.files_of(db, ctx.session_id)
    except (account_store.StoreError, sqlite3.Error, OSError, chat.Missing) as err:
        _LOG.warning("IQ attached files unavailable (%s).", type(err).__name__)
        return Labelled(iq_tools._FILES_UNAVAILABLE, "public")
    ev_f = tuple(evidence.EvidenceFile(f.id, f.name, f.mark, f.state, f.sha256) for f in stored)
    inc_priv = sess.label == "private"
    run = iq_tools._read_snapshot_admitted(
        deps.layout,
        lambda db, refs, _a: (True, _latest_run(db, refs, key, include_private=inc_priv)),
    )
    if run is None:
        return Labelled(iq_tools._LIBRARY_UNAVAILABLE, "public")
    res = evidence.check_evidence(q, run[1], ev_f)
    gaps = [{"field": g.field, "reason": g.reason} for g in res.gaps]
    body: dict[str, Any] = {"outcome": res.outcome, "label": res.label, "offers": list(res.offers)}
    body |= {"gaps": gaps, "runFolder": res.run_folder, "runDigest": res.run_digest}
    body["privateInput"] = res.private_input
    lbl: Label = "private" if res.private_input else "public"
    return Labelled(json.dumps(body, ensure_ascii=True), lbl)


def _issuer_run_label(
    refs: tuple[inputs.RunRef, ...],
    issuer_key: str,
    issuer_name: str,
    *,
    include_private: bool,
) -> tuple[str | None, bool]:
    folded = issuer_name.casefold()
    if issuer_key.startswith("name:") and not include_private:
        vis = iq_tools._visible_issuers(refs, include_private=False)
        if sum(1 for pub, _ in vis if pub.key == issuer_key) == 1:
            return "public", False
        return None, any(pub.name.casefold() == folded for pub, _ in vis)
    groups = inputs.issuers(refs)
    if (issuer := groups.get(issuer_key)) is not None:
        lbl = "private" if any(r.label != "public" for r in issuer.runs) else "public"
        return lbl, False
    if issuer_key.startswith("name:"):
        return None, any(g.name.casefold() == folded for g in groups.values())
    return None, False


def _draft_args(args: Mapping[str, Any]) -> tuple[str, str, str, tuple[int, ...], str | None]:
    if not isinstance(args, Mapping):
        raise TypeError("Invalid arguments.")
    key, name = _req(args, "issuer_key"), _req(args, "issuer_name")
    purpose, fids = _req(args, "purpose", 80), _fids(args)
    reason = _s(args, "queue_reason", 400)
    if purpose not in run_handoff.ACTIVE_PURPOSES:
        raise ValueError("Invalid purpose.")
    if key.startswith("name:") and (not (canon := key.removeprefix("name:")) or name != canon):
        raise ValueError("Mismatched issuer_name.")
    return key, name, purpose, fids, reason


def _propose_draft(
    deps: Slice2ToolDeps, args: Mapping[str, Any], ctx: runner.ToolContext
) -> Labelled:
    try:
        key, name, purpose, fids, reason = _draft_args(args)
    except (TypeError, ValueError):
        return Labelled("Invalid arguments.", "public")
    refs = iq_tools._read_snapshot_admitted(deps.layout, lambda _db, admitted, _adm: admitted)
    if refs is None:
        return Labelled(iq_tools._LIBRARY_UNAVAILABLE, "public")
    run_lbl, collides = _issuer_run_label(refs, key, name, include_private=ctx.label == "private")
    req = run_handoff.DraftRequest(
        ctx.session_id, ctx.account_id, key, name, purpose, fids, run_lbl, reason
    )
    priv_q = (
        "SELECT 1 FROM files WHERE id=? AND session_id=? AND state='attached' AND mark!='public'"
    )
    try:
        if collides:
            raise ValueError("Colliding issuer name.")
        with deps.chats.write() as db:
            sess = chat.session(db, ctx.session_id)
            if sess.owner_id != ctx.account_id:
                raise LookupError("Not found.")
            has_p = any(db.execute(priv_q, (fid, ctx.session_id)).fetchone() for fid in fids)
            if sess.label == "public" and (run_lbl not in (None, "public") or has_p):
                return Labelled("Reading this would turn the chat private.", "private")
            res = run_handoff.create_or_reopen_draft(db, req, now=deps.clock())
    except (LookupError, TypeError, ValueError) as err:
        _LOG.warning("IQ run draft request rejected (%s).", type(err).__name__)
        return Labelled("Invalid run draft request.", "public")
    except (account_store.StoreError, sqlite3.Error, OSError) as err:
        _LOG.warning("IQ run draft storage unavailable (%s).", type(err).__name__)
        return Labelled("Chat storage cannot be accessed right now.", "public")
    d = res.draft
    marks = {str(k): v for k, v in d.file_marks.items()}
    body: dict[str, Any] = {"draftId": d.id, "created": res.created, "issuerKey": d.issuer_key}
    body |= {"issuerName": d.issuer_name, "purpose": d.purpose, "label": d.label, "state": d.state}
    body |= {"fileIds": list(d.file_ids), "fileMarks": marks, "rev": d.rev}
    return Labelled(json.dumps(body, ensure_ascii=True), d.label)


def _tool(name: str, desc: str, schema: dict[str, Any], fn: Any) -> runner.Tool:
    return runner.Tool(name, desc, schema, True, fn)


def tools(deps: Slice2ToolDeps) -> tuple[runner.Tool, ...]:
    """Return the Slice 2 inbound IQ tools in SLICE2_ALLOWED order."""
    ev_k = ("issuer_key", "event", "period", "instrument", "terms_version", "event_date")
    dr_p = dict.fromkeys(("issuer_key", "issuer_name", "queue_reason"), _STR) | {
        "purpose": {"type": "string", "enum": sorted(run_handoff.ACTIVE_PURPOSES)},
        "file_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}},
    }
    ev_s = iq_tools._obj_schema(dict.fromkeys(ev_k, _STR), "issuer_key")
    dr_s = iq_tools._obj_schema(dr_p, "issuer_key", "issuer_name", "purpose")
    return (
        _tool("check_evidence", "Check evidence.", ev_s, lambda a, c: _check_ev(deps, a, c)),
        _tool("propose_run_draft", "Draft A5 run.", dr_s, lambda a, c: _propose_draft(deps, a, c)),
    )
