"""HTTP routes for IQ Slice 2 skills, topics, evidence, chains, and run handoffs."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
from collections import Counter
from collections.abc import Callable, Container, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any, Literal, TypedDict, cast
from urllib.parse import SplitResult, parse_qs, quote
from uuid import uuid4

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account, utc_text
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    calc_table,
    chains,
    chat,
    cohort_compare,
    event_serializer,
    evidence,
    forks,
    gates,
    holds,
    inputs,
    install,
    note_assembly,
    outbound,
    outbound_policy,
    plugins,
    queue,
    readiness,
    runner,
    sec_fetch,
    skill_gate,
    skill_verifications,
    spend,
    topic_keys,
    typed_results,
    view_first,
    web_search,
)
from deploy_workflow.iq import chains_plan as cp
from deploy_workflow.iq import run_handoff as rh
from deploy_workflow.iq import skills_catalog as sc
from deploy_workflow.iq.method_skills import Verification
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.workbench_schema import has_table, has_typed_result_tables
from deploy_workflow.research import weblookup
from deploy_workflow.run_start import public_sources
from deploy_workflow.storage_core import host_private
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.protocols import StoreError

from . import admission, iq, iq_chat, iq_evidence_tools, iq_tools, iq_tools_s2, iq_topics
from .iq_evidence_tools.compare_figures import compare_cohort_observations

_STATIC = frozenset({"/skills", "/topics"})
_SID_RX, _CAMEL_RX = re.compile(r"[0-9a-f]{32}"), re.compile(r"_([a-z])")
_LEAF_RX = re.compile(
    r"/sessions/([^/]+)/(evidence-check|view-first|chains(?:/plan)?|run-drafts|compare)"
)
_RESULT_RX = re.compile(r"/sessions/([^/]+)/results(?:/([^/]+)(/export)?)?")
_CONT_RX = re.compile(r"/sessions/([^/]+)/chains/([^/]+)/continue")
_ATTACH_RX = re.compile(r"/sessions/([^/]+)/run-drafts/([^/]+)/attach")
_DRAFT_GET_RX = re.compile(r"/run-drafts/([^/]+)")
_r, _e, _j = http_base.Reply, iq_chat._error, iq_chat._parse_json_object
Deps = iq_chat.Deps
_LOG = logging.getLogger(__name__)
_WEB_PART = "web_search"
_SANDBOX_PART = "sandbox"
_SEC_TOOL = "sec_fetch"
_UNAVAILABLE = chat.Labelled("This tool is unavailable for this turn.", "public")


@dataclass(frozen=True)
class _ActiveToolTurn:
    message_id: int
    cos_enabled: bool
    web_enabled: bool


def _active_tool_turn(db: sqlite3.Connection, ctx: runner.ToolContext) -> _ActiveToolTurn | None:
    row = db.execute(
        """SELECT answer.id, options.value
           FROM messages AS answer
           JOIN sessions AS s ON s.id = answer.session_id
           LEFT JOIN meta AS options ON options.key = 'chat_turn_tools:' || answer.id
           WHERE s.id = ? AND s.owner_id = ? AND answer.role = 'assistant'
                AND answer.state IN ('sending', 'streaming') AND answer.stop_requested = 0""",
        (ctx.session_id, ctx.account_id),
    ).fetchone()
    if row is None:
        return None
    if row[1] is None:
        return _ActiveToolTurn(row[0], cos_enabled=True, web_enabled=False)
    options = json.loads(row[1])
    match options:
        case [bool() as cos, bool() as web]:
            return _ActiveToolTurn(row[0], cos, web)
        case _:
            raise ValueError("Invalid persisted IQ turn tool settings.")


@dataclass(frozen=True)
class _CosTool(runner.Tool):
    requires_cos: bool = field(default=True, init=False)


def _cos_tool(tool: runner.Tool, iq_db_path: Path | None) -> runner.Tool:
    def run(args: Mapping[str, Any], ctx: runner.ToolContext) -> chat.Labelled:
        if iq_db_path is None:
            return _UNAVAILABLE
        with install.connect(iq_db_path, "ro") as db:
            turn = _active_tool_turn(db, ctx)
        if turn is None or not turn.cos_enabled:
            return _UNAVAILABLE
        return tool.run(args, ctx)

    return _CosTool(tool.name, tool.description, tool.parameters, tool.inbound, run)


def capability_status(
    part: str, layout: Layout, folder: Path | None
) -> Literal["enabled", "disabled", "unreadable"]:
    """Check settings readability before applying the capability gate."""
    toggle = False
    if folder is not None:
        try:
            with closing(
                host_private.open_host_private(folder, shared_root=layout.root, read_only=True)
            ) as db:
                row = db.execute(
                    "SELECT value_json FROM adm_settings WHERE key = ?", (f"iq.capability.{part}",)
                ).fetchone()
            toggle = row is not None and json.loads(row[0]) is True
        except (StoreError, OSError, sqlite3.Error, ValueError, TypeError, RecursionError) as error:
            _LOG.warning(
                "IQ capability setting unreadable for %s (%s).", part, type(error).__name__
            )
            return "unreadable"
    return "enabled" if gates.enabled(part) and toggle else "disabled"


def _capability_enabled(part: str, layout: Layout, folder: Path | None) -> bool:
    return capability_status(part, layout, folder) == "enabled"


def web_search_enabled(layout: Layout, settings: Path | None) -> bool:
    return capability_status(_WEB_PART, layout, settings) == "enabled"


def _calculation_tool(layout: Layout, settings: Path | None) -> runner.Tool:
    decimal_input = {"anyOf": [{"type": "integer"}, {"type": "string", "maxLength": 128}]}
    schema = iq_tools._obj_schema(
        {
            "operation": {"type": "string", "enum": list(calc_table._SHAPES)},
            "rows": {
                "type": "array",
                "maxItems": calc_table.MAX_ROWS,
                "items": {
                    "type": "array",
                    "maxItems": calc_table.MAX_COLS,
                    "items": decimal_input,
                },
            },
            "cagr_exponent": decimal_input,
        },
        "operation",
        "rows",
    )

    def run(args: Mapping[str, Any], _ctx: runner.ToolContext) -> chat.Labelled:
        if not _capability_enabled(_SANDBOX_PART, layout, settings):
            return _UNAVAILABLE
        operation, rows = args.get("operation"), args.get("rows")
        if not isinstance(operation, str) or not isinstance(rows, list):
            return chat.Labelled("Invalid calculation arguments.", "public")
        try:
            result = calc_table.calculate_table(
                operation, rows, cagr_exponent=args.get("cagr_exponent")
            )
        except ValueError:
            return chat.Labelled("Invalid or undefined calculation.", "public")
        return chat.Labelled(json.dumps({"value": str(result)}), "public")

    return runner.Tool(
        "calculate_table", "Calculate a registered Decimal operation.", schema, True, run
    )


@dataclass(frozen=True)
class _OutboundTools:
    layout: Layout
    settings: Path
    iq_db_path: Path
    sec_desk: public_sources.Desk

    def _consent(self, db: sqlite3.Connection, ctx: runner.ToolContext) -> _ActiveToolTurn:
        if not _capability_enabled(_WEB_PART, self.layout, self.settings):
            raise outbound.OutboundRefused("capability_disabled")
        current = _active_tool_turn(db, ctx)
        if current is None or not current.web_enabled:
            raise outbound.OutboundRefused("web_disabled")
        reason = iq_chat.web_lock_reason(db, ctx.session_id)
        if reason is not None:
            raise outbound.OutboundRefused(reason)
        return current

    def _notify(self, ctx: runner.ToolContext) -> outbound.Notify:
        def record(db: sqlite3.Connection, turn: outbound.Turn, sentence: str) -> None:
            # Recheck live consent and the active turn in the same transaction as the audit.
            if self._consent(db, ctx).message_id != turn.message_id:
                raise outbound.OutboundRefused("stale_turn")
            db.execute(
                """INSERT INTO outbound_notice (outbound_log_id, session_id, sentence, at)
                   SELECT id, session_id, ?, at FROM outbound_log WHERE call_key = ?""",
                (sentence, turn.call_key),
            )

        return record

    def _run(self, args: Mapping[str, Any], ctx: runner.ToolContext, name: str) -> chat.Labelled:
        now = iq_chat._now()
        with install.connect(self.iq_db_path) as db:
            try:
                current = self._consent(db, ctx)
                turn = outbound.Turn(ctx.session_id, current.message_id, uuid4().hex)
                policy = replace(
                    outbound_policy.policy_for(db, ctx.session_id), notify=self._notify(ctx)
                )
                arguments = dict(args)
                if name == _WEB_PART:
                    search = web_search.Search(
                        web_search.engine(weblookup.Runtime(), now.date()), policy
                    )
                    result = web_search.handle(search, db, turn, arguments, now=now)
                    return chat.Labelled(result.text, result.label)
                folder = self.iq_db_path.parent / "sec_filings" / turn.session_id
                into = sec_fetch.Into(db, folder, turn, policy)
                filing = sec_fetch.handle(self.sec_desk, into, arguments, now=now)
            except (
                outbound.OutboundRefused,
                web_search.SearchRefused,
                sec_fetch.SecRefused,
                sec_fetch.NameTaken,
            ) as error:
                code = "name_taken" if isinstance(error, sec_fetch.NameTaken) else error.code
                _LOG.warning("IQ outbound tool refused (%s).", code)
                return _UNAVAILABLE
        return chat.Labelled(json.dumps({"filing": filing.origin.as_json()}), filing.label)

    def tools(self) -> tuple[runner.Tool, ...]:
        web_schema = iq_tools._obj_schema(
            {"query": {"type": "string", "maxLength": outbound.MAX_SEARCH_CHARS}}, "query"
        )
        sec_fields = {
            "cik": {"type": "string", "pattern": "^[0-9]{1,10}$"},
            "accession": {"type": "string", "pattern": "^[0-9]{10}-[0-9]{2}-[0-9]{6}$"},
            "document": {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$"},
        }
        return (
            runner.Tool(
                _WEB_PART,
                "Search public web sources.",
                web_schema,
                False,
                lambda args, ctx: self._run(args, ctx, _WEB_PART),
            ),
            runner.Tool(
                _SEC_TOOL,
                "Fetch an exact public SEC filing document.",
                iq_tools._obj_schema(sec_fields, *sec_fields),
                False,
                lambda args, ctx: self._run(args, ctx, _SEC_TOOL),
            ),
        )


def build_p4_extra_tools(  # noqa: PLR0913 - signature fixed for RUN-10b
    *,
    layout: Layout,
    open_library_ro: Callable[[Layout], sqlite3.Connection],
    admitted_filter: Callable[[Layout], admission.AdmissionFilter],
    shared_catalog_dir: Path | None,
    host_private_dir: Path | None,
    iq_db_path: Path | None = None,
    authority_outside: tuple[Path, ...] | None = None,
) -> tuple[runner.Tool, ...]:
    """Build COS evidence tools and the independently gated sandbox and outbound tools."""
    deps = iq_evidence_tools.EvidenceToolDeps(
        layout,
        open_library_ro,
        admitted_filter,
        shared_catalog_dir,
        host_private_dir,
        authority_outside=authority_outside,
    )
    tools = [_cos_tool(tool, iq_db_path) for tool in iq_evidence_tools.build_registry(deps).tools()]
    if _capability_enabled(_SANDBOX_PART, layout, host_private_dir):
        tools.append(_calculation_tool(layout, host_private_dir))
    if (
        iq_db_path is not None
        and host_private_dir is not None
        and _capability_enabled(_WEB_PART, layout, host_private_dir)
    ):
        outbound_tools = _OutboundTools(
            layout, host_private_dir, iq_db_path, public_sources.Desk(layout.root)
        )
        tools.extend(outbound_tools.tools())
    return tuple(tools)


def _is_draft_path(sub: str) -> bool:
    return sub == "/run-drafts" or sub.startswith("/run-drafts/")


def is_v2_path(path: str) -> bool:
    """Return whether ``path`` belongs to an IQ Slice 2 HTTP endpoint."""
    s = path.removeprefix(iq.PREFIX)
    ok = (
        s in _STATIC
        or _LEAF_RX.fullmatch(s)
        or _CONT_RX.fullmatch(s)
        or _RESULT_RX.fullmatch(s)
        or _ATTACH_RX.fullmatch(s)
        or _is_draft_path(s)
    )
    return path.startswith(iq.PREFIX) and bool(ok)


def build_deep_link(issuer_key: str, draft_id: str, purpose: str) -> str:
    """Build ``/start`` handoff URL cleanly outside ``deploy_workflow/iq``."""
    ik, di = quote(issuer_key, safe=""), quote(draft_id, safe="")
    return f"/start?issuer={ik}&draft={di}&purpose={quote(purpose, safe='')}"


def _camel(r: Mapping[str, Any], s: Any = _CAMEL_RX.sub) -> dict[str, Any]:
    return {s(lambda m: m[1].upper(), k): [*v] if isinstance(v, tuple) else v for k, v in r.items()}


def _send_error_code(err: Exception) -> str:
    for cls, code in iq_chat._SEND_ERRORS.items():
        if isinstance(err, cls):
            return code
    return "invalid_request"


@contextmanager
def _iq_errors(*, bound_409: bool = False) -> Iterator[None]:
    try:
        yield
    except cp.ChainRevisionConflict:
        raise
    except LookupError:
        raise _e("not_found") from None
    except (chat.Closed, chat.Running, spend.LabelWouldRise, holds.ModelUnavailable) as err:
        raise _e(_send_error_code(err)) from None
    except (ValueError, TypeError) as err:
        if bound_409 and isinstance(err, ValueError) and "already" in str(err):
            raise _r(409, {"error": "draft_already_bound", "message": "Draft bound."}) from None
        raise _e("invalid_request") from None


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
    bad = not isinstance(v, list) or len(v) > 50
    if bad or not all(isinstance(x, str) and x.strip() for x in cast("list[Any]", v)):
        raise _e("invalid_request")
    return [x.strip() for x in cast("list[str]", v)]


def _method_item(
    plugin: plugins.Plugin, skill: plugins.MethodSkill, records: Sequence[Verification]
) -> dict[str, Any]:
    skill_id = f"{plugin.id}/{skill.name}"
    activation = skill_gate.activation_for(skill_id, records)
    return {
        "id": skill_id,
        "pluginId": plugin.id,
        "pluginName": plugin.name,
        "name": skill.name,
        "method": skill.method,
        "callable": activation.allowed,
        "verificationStatus": "withheld" if activation.withheld is not None else activation.status,
        "label": activation.label,
        "withheldReason": activation.withheld,
    }


def _get_skills(url: SplitResult, deps: Deps) -> http_base.Reply:
    qs = parse_qs(url.query, keep_blank_values=True)
    rs = qs.get("stage", [""])[0].strip()
    if rs and (not rs.isascii() or not rs.isdigit() or not 0 <= int(rs) <= 6):
        raise _e("invalid_request")
    items = sc.filter_skills(stage=int(rs) if rs else None, query=qs.get("q", [""])[0].strip())
    with deps.store.read() as db:
        records = skill_verifications.records(db) if has_table(db, "skill_verifications") else ()
    methods = [_method_item(p, s, records) for p in plugins.PLUGINS for s in p.skills]
    skills = [
        _camel(s._asdict()) | {"catalogKind": "callable" if s.available else "catalog_only"}
        for s in items
    ]
    return _r(200, {"skills": skills, "verifiedMethods": methods})


def _irow(k: str, nm: str, r: Any | None, sig: Any, fb: str | None = None) -> dict[str, Any]:
    d: dict[str, Any] = {"key": k, "name": nm, "asOf": r.as_of if r else None}
    d |= {"hasRun": r is not None, "runLabel": r.label if r else None, "aliases": list(sig[1])}
    d |= {"ticker": (sig[0] or fb) or None, "publicKey": None}
    return d | ({} if r is not None else {"badge": "No run"})


def _qhit(q: str, *vals: object) -> bool:
    return not q or any(q in str(v).casefold() for v in vals if v)


def _topic_sources(
    deps: Deps, acct: Account, runs: Any, pub: iq_topics.Publication
) -> tuple[dict[str, inputs.Issuer], list[dict[str, Any]], iq_topics.Membership | None]:
    if AUTHORITY_ENV in os.environ:
        try:
            auth = read_authority(outside=iq_tools.authority_outside(deps.tools))
            groups = iq_topics.entitled_issuers(runs, acct.id, auth)
            lists = iq_tools.neutral_lists(deps.tools, acct.id, runs)
        except AuthorityUnavailableError:
            raise _e("library_unavailable") from None
        return groups, lists, None
    groups = inputs.issuers(runs)
    mem = iq_topics.members(groups, deps.desk, pub, deps.signal_root)
    return groups, iq_tools._active_watchlists(deps.tools, acct.id) or [], mem


def _taxonomy_sections(q: str, mem: iq_topics.Membership | None) -> dict[str, Any]:
    if mem is None:
        return {k: {"status": "unavailable", "items": []} for k in ("sectors", "industries")}
    cat = mem.catalogue
    sections: dict[str, Any] = {}
    groups_by_kind = (
        ("sectors", "sector", cat.sectors),
        ("industries", "industry", cat.industries),
    )
    for ok, kd, ns in groups_by_kind:
        its = [
            {
                "key": k,
                "name": n,
                "count": len(mem.by_topic.get(k, ())),
                "memberKeys": list(mem.by_topic.get(k, ())),
            }
            for n in sorted(ns, key=str.casefold)
            if _qhit(q, n) and (k := topic_keys.key_for(kd, n))
        ]
        sections[ok] = {"status": mem.status, "items": its}
    return sections


def _public_keys_by_folder(refs: tuple[inputs.RunRef, ...]) -> dict[str, str]:
    visible = iq_tools._visible_issuers(refs, include_private=False)
    counts = Counter(issuer.key for issuer, _ in visible)
    return {ref.folder: issuer.key for issuer, ref in visible if counts[issuer.key] == 1}


def _watchlist_members(
    watchlist: Mapping[str, Any], index: Mapping[str, list[tuple[inputs.Issuer, inputs.RunRef]]]
) -> list[str]:
    if "issuerKeys" in watchlist:
        return list(dict.fromkeys(cast("Sequence[str]", watchlist["issuerKeys"])))
    return list(
        dict.fromkeys(
            hits[0][0].key for item in watchlist["items"] if len(hits := index.get(item, [])) == 1
        )
    )


def _get_topics(url: SplitResult, deps: Deps, acct: Account) -> http_base.Reply:
    if (lib := iq._library(deps.tools.layout)).status != "ready":
        raise _e("library_unavailable")
    pub = cast("iq_topics.Publication", iq_chat.read_publication(deps.tools.layout))
    groups, lists, mem = _topic_sources(deps, acct, lib.runs, pub)
    latest = inputs.latest_runs(lib.runs)
    q = parse_qs(url.query, keep_blank_values=True).get("q", [""])[0].strip().casefold()
    bf = {r.folder: r for r in lib.runs}
    tk = {e["id"]: e.get("ticker") for e in pub["catalogue"]["real"]}
    pmap, unlinked = iq_topics.read_signal_issuers(deps.signal_root, inputs.issuers(lib.runs))
    pub_by_folder = _public_keys_by_folder(lib.runs)
    rows = [
        _irow(k, i.name, bf[latest[k]], pmap.get(k, (None, ())), tk.get(latest[k]))
        | {"publicKey": pub_by_folder.get(latest[k])}
        for k, i in sorted(groups.items(), key=lambda x: (x[1].name.casefold(), x[0]))
    ] + [_irow(f"name:{i.name}", i.name, None, (None, i.aliases)) for i in unlinked]
    iss = [x for x in rows if _qhit(q, x["name"], x["key"], x["ticker"], *x["aliases"])]
    watchlist_index, _ = iq_tools._watchlist_index(lib.runs, include_private=True)
    wl = [
        {
            "key": f"watchlist:{w['id']}",
            "name": w["name"],
            "kind": w["kind"],
            "count": len(w["items"]),
            "memberKeys": _watchlist_members(w, watchlist_index),
        }
        for w in lists
        if _qhit(q, w["name"])
    ]
    mk = {"available": False, "reason": "market_topics_disabled", "items": []}
    return _r(200, {"issuers": iss, "watchlists": wl, "markets": mk, **_taxonomy_sections(q, mem)})


def _query_value(b: Mapping[str, Any], key: str) -> str | None:
    alias = readiness.QUERY_FIELDS[key]
    source = key if b.get(key) is not None else alias
    raw = b.get(source)
    if key == "termsVersion" and isinstance(raw, str) and not raw.strip():
        return None
    return _str(b, source, req=False)


def _readiness_stale() -> http_base.Reply:
    return _r(
        409,
        {"error": "readiness_stale", "message": "The retained run changed. Check evidence again."},
    )


def _pinned_ref(
    refs: tuple[inputs.RunRef, ...], key: str, folder: str, *, private: bool
) -> inputs.RunRef | None:
    if private:
        issuer = inputs.issuers(refs).get(key)
    else:
        matches = [
            i for i, _ in iq_tools._visible_issuers(refs, include_private=False) if i.key == key
        ]
        issuer = matches[0] if len(matches) == 1 else None
    if issuer is not None:
        for ref in issuer.runs:
            if ref.folder == folder:
                return ref
    return None


def _evidence_deps(d: Deps) -> iq_tools_s2.Slice2ToolDeps:
    return iq_tools_s2.Slice2ToolDeps(
        d.tools.layout, d.store, d.clock, iq_tools.authority_outside(d.tools)
    )


def _evidence_snapshot[T](
    d: Deps,
    session: chat.Session,
    read: Callable[[sqlite3.Connection, tuple[inputs.RunRef, ...]], T],
) -> T:
    if (result := iq_tools_s2.evidence_snapshot(_evidence_deps(d), session, read)) is None:
        raise _e("library_unavailable")
    return result


def _readiness_error(err: readiness.Refused) -> http_base.Reply:
    return _r(409, {"error": err.code, "message": str(err)})


def _post_ev(d: Deps, a: Account, sid: str, raw: bytes | None) -> http_base.Reply:
    b = _j(raw)
    key = cast("str", _str(b, "issuerKey"))
    query = {"issuerKey": key} | {k: _query_value(b, k) for k in readiness.QUERY_FIELDS}
    with d.store.write() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, sid, a.id, "write")
        try:
            issued = iq_tools_s2.issue_evidence(_evidence_deps(d), db, chat.session(db, sid), query)
        except readiness.Refused as err:
            raise _readiness_error(err) from None
        if issued is None:
            raise _e("library_unavailable")
    result, rid = issued
    return _r(200, _camel(asdict(result)) | {"readinessReceiptId": rid, "query": query})


def _save_vf(db: sqlite3.Connection, meta: tuple[int, str, datetime], vfm: Any, **kw: Any) -> int:
    oid, sid, now = meta
    last = 0
    for pt, tx in vfm.items():
        p, t = pt.strip() if isinstance(pt, str) else "", tx.strip() if isinstance(tx, str) else ""
        if not p or not t or len(t) > iq_chat.MAX_TEXT:
            raise _e("invalid_request")
        last = view_first.record(db, owner_id=oid, point=p, text=t, now=now, session_id=sid, **kw)
    return last


def _post_view_first(d: Deps, a: Account, sid: str, raw: bytes | None) -> http_base.Reply:
    b = _j(raw)
    cid = _str(b, "chainId", req=False, lim=64)
    with d.store.write() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, sid, a.id, "write")
        if cid is not None:
            _load_action_chain(db, d, a, sid, cid)
        pt = cast("str", _str(b, "point", lim=64))
        kw = {
            "chain_id": cid,
            "thesis_version_id": _int(b, "thesisVersionId", req=False),
            "subject_key": _str(b, "subjectKey", req=False),
        }
        rid = _save_vf(db, (a.id, sid, d.clock()), {pt: b.get("text")}, **kw)
    return _r(201, {"id": rid, "point": pt})


class _RunBinding(TypedDict):
    folder: str | None
    digest: str | None
    issuerKey: str


type ReadinessPins = dict[str, _RunBinding]
type TopicMembers = dict[str, list[str]]
type ReceiptIds = dict[str, str]
type ChainBinding = tuple[ReadinessPins, TopicMembers | None, ReceiptIds | None]
type TopicPick = tuple[tuple[str, ...], tuple[chat.Pin, ...], bool]
_BINDING_KEYS = ("chain_readiness_pins", "chain_topic_members", "chain_readiness_receipts")


def _cohort_unavailable() -> http_base.Reply:
    return _r(404, {"error": "unavailable", "message": "Unavailable."})


def _issuer_aliases(
    groups: Mapping[str, inputs.Issuer],
    name: str,
    signal_root: Path | None,
    entitled: Container[str] | None,
) -> list[str]:
    normalized = name.casefold()
    identities, _ = iq_topics.read_signal_issuers(signal_root, groups)
    return [
        key
        for key, group in groups.items()
        if key.startswith("id:")
        and (entitled is None or key in entitled)
        and (
            group.name.casefold() == normalized
            or any(run.name and run.name.casefold() == normalized for run in group.runs)
            or any(alias.casefold() == normalized for alias in identities.get(key, (None, ()))[1])
        )
    ]


def _cohort_topic(
    topic: str,
    groups: Mapping[str, inputs.Issuer],
    entitled: Container[str] | None,
    signal_root: Path | None,
) -> str:
    kind, sep, value = topic.partition(":")
    if kind in {"watchlist", "sector", "industry", "market", "run"} and sep:
        raise _e("invalid_request")
    if kind == "name" and sep:
        matches = _issuer_aliases(groups, value, signal_root, entitled)
        if len(matches) != 1:
            raise _cohort_unavailable()
        key = matches[0]
    else:
        key = topic if sep else f"id:{topic}"
    if (
        not key.startswith("id:")
        or key not in groups
        or (entitled is not None and key not in entitled)
    ):
        raise _cohort_unavailable()
    if cohort_compare.contains_desk_text(key):
        raise _e("invalid_request")
    return key


def _cohort_groups(d: Deps) -> dict[str, inputs.Issuer]:
    library = iq._library(d.tools.layout)
    if library.status != "ready":
        raise _cohort_unavailable()
    return inputs.issuers(library.runs)


def _chain_has_cohort(ch: cp.Chain) -> bool:
    return bool(ch.steps) and ch.steps[-1].skill_id == cohort_compare.JOINT_SKILL


def _cohort_chain_visible(
    db: sqlite3.Connection,
    ch: cp.Chain,
    entitled: Container[str] | None,
    admitted: Container[str] | None,
) -> bool:
    members = typed_results.chain_cohort_members(db, ch.id)
    return typed_results.cohort_members_visible(members, entitled, admitted)


def _load_action_chain(db: sqlite3.Connection, d: Deps, a: Account, sid: str, cid: str) -> cp.Chain:
    iq_chat._require_connector_access(db, d, sid, a.id)
    try:
        ch = chains._load_chain(db, cid)
    except LookupError:
        raise _cohort_unavailable() from None
    if (ch.owner_id, ch.session_id) != (a.id, sid):
        raise _cohort_unavailable()
    if _chain_has_cohort(ch) and not _chain_visible(
        db, ch, iq_chat._read_entitled_issuers(d, a.id), iq_chat._admitted_issuers(d)
    ):
        raise _cohort_unavailable()
    return ch


def _topic_picks(d: Deps, a: Account, topics: Sequence[str]) -> dict[str, TopicPick]:
    """Resolve topics individually so overlapping membership changes stay visible."""
    ctx = (d.tools, a, d.desk, d.signal_root)
    return {topic: iq_chat.resolve_topic_picks(*ctx, (topic,)) for topic in dict.fromkeys(topics)}


def _cohort_picks(d: Deps, a: Account, topics: Sequence[str]) -> dict[str, TopicPick]:
    try:
        return _topic_picks(d, a, topics)
    except http_base.Reply as error:
        if error.body.get("error") in {"unknown_topic", "library_unavailable"}:
            raise _cohort_unavailable() from None
        raise


def _members(picks: Mapping[str, TopicPick]) -> TopicMembers:
    return {topic: sorted(pick[0]) for topic, pick in picks.items()}


def _chain_evidence(
    db: sqlite3.Connection,
    d: Deps,
    session: chat.Session,
    b: dict[str, Any],
    issuers: Sequence[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, evidence.EvidenceRun | None]]:
    pinned = chat.pins(db, session.id)
    private = session.label == "private"

    def read(
        library: sqlite3.Connection, refs: tuple[inputs.RunRef, ...]
    ) -> tuple[dict[str, dict[str, Any]], dict[str, evidence.EvidenceRun | None]]:
        public = {} if private else _public_keys_by_folder(refs)
        groups = inputs.issuers(refs)
        aliases = {
            key: alias
            for key in issuers
            if key in groups and (alias := public.get(groups[key].runs[0].folder))
        }
        receipts = readiness.bound_receipts(db, session, issuers, b, aliases)
        runs = {
            key: iq_tools_s2._latest_run(
                library, refs, receipt["issuerKey"], pins=pinned, include_private=private
            )
            for key, receipt in receipts.items()
        }
        return receipts, runs

    return _evidence_snapshot(d, session, read)


def _chain_outcome(
    db: sqlite3.Connection,
    d: Deps,
    session: chat.Session,
    b: dict[str, Any],
    issuers: Sequence[str],
) -> tuple[evidence.EvidenceOutcome | None, ReadinessPins | None, ReceiptIds | None]:
    skills, cohort = cp.cohort_skills(
        tuple(_slist(b, "skills")), _slist(b, "topics"), b.get("includeCohortStep", False)
    )
    watch = (*readiness.QUERY_FIELDS.values(), "readinessReceiptId", "readinessReceiptIds")
    watch += (*readiness.CHAIN_FIELDS, "requireReadiness")
    if not (
        cohort
        or any(cp._require_skill(s).requires_evidence_check for s in skills)
        or any(b.get(k) is not None for k in watch)
    ):
        return None, None, None
    query = {k: _query_value(b, k) for k in readiness.CHAIN_FIELDS}
    terms = "covenants" in skills or any(
        b.get(k) is not None for k in ("termsVersion", "terms_version")
    )
    try:
        receipts, runs = _chain_evidence(db, d, session, b, issuers)
        outcome = readiness.verify(
            receipts, runs, query, readiness.session_files(db, session.id), terms_required=terms
        )
        pins: ReadinessPins = {
            key: {
                "folder": run.folder if run is not None else None,
                "digest": run.digest if run is not None else None,
                "issuerKey": receipts[key]["issuerKey"],
            }
            for key, run in runs.items()
        }
        return outcome, pins, {key: receipt["receiptId"] for key, receipt in receipts.items()}
    except readiness.Refused as err:
        raise _readiness_error(err) from None


def _spec(
    db: sqlite3.Connection,
    d: Deps,
    session: chat.Session,
    b: dict[str, Any],
    oc: evidence.EvidenceOutcome | None,
) -> cp.ChainSpec:
    mod, aid = session.model, session.owner_id
    iq_chat._require_model(d, mod)
    if (md := _str(b, "mode", lim=20)) not in {"auto", "guided", "grill"}:
        raise _e("invalid_request")
    m, sp = spend.month_of(d.clock()), d.spend
    step, brow = Decimal(str(sp.hold_amount(db, mod))), sp.budget(db, aid, m)
    rem = max(Decimal("0.00"), brow[0] - sp.month_total(db, aid, m)) if brow else None
    if oc is None:
        ev_k = "evidence" if b.get("evidence") is not None else "evidenceOutcome"
        oc = cast("evidence.EvidenceOutcome", _str(b, ev_k, req=False, lim=40) or "use_run")
    tv = _int(b, "thesisVersionId", req=False)
    args = (_slist(b, "skills"), _slist(b, "topics"), cast("Any", md), step, rem, tv)
    return cp.ChainSpec(*args, oc, include_cohort_step=b.get("includeCohortStep", False))


def _chain_visible(
    db: sqlite3.Connection,
    ch: cp.Chain,
    entitled: Container[str] | None,
    admitted: Container[str] | None = None,
) -> bool:
    if _chain_has_cohort(ch):
        if not _cohort_chain_visible(db, ch, entitled, admitted):
            return False
    elif entitled is None:
        return True
    return _chain_sources_visible(db, ch, entitled) and _chain_results_visible(
        db, ch, entitled, admitted
    )


def _chain_sources_visible(
    db: sqlite3.Connection, ch: cp.Chain, entitled: Container[str] | None
) -> bool:
    if entitled is None:
        return True
    keys = {
        s.topic_key
        for s in ch.steps
        if s.topic_key
        and (s.topic_key[:3].casefold() == "id:" or s.topic_key[:5].casefold() == "name:")
    }
    bound = event_serializer.chain_binding_issuers(db, ch.id)
    if bound is None:
        return False
    return all(key in entitled for key in keys | bound)


def _chain_results_visible(
    db: sqlite3.Connection,
    ch: cp.Chain,
    entitled: Container[str] | None,
    admitted: Container[str] | None,
) -> bool:
    view = event_serializer.session_entitlement_view(
        db,
        ch.session_id,
        entitled_issuers=entitled,
        include_results=False,
        admitted_issuers=admitted,
    )
    if any(step.message_id in view.withheld_message_ids for step in ch.steps):
        return False
    if not view.withheld_result_ids:
        return True
    return (
        db.execute(
            """SELECT 1 FROM typed_results WHERE chain_id = ? AND session_id = ?
           AND id IN (SELECT value FROM json_each(?)) LIMIT 1""",
            (ch.id, ch.session_id, json.dumps(view.withheld_result_ids)),
        ).fetchone()
        is None
    )


@dataclass(frozen=True)
class _ChainTopics:
    entitled: Container[str] | None
    names: dict[str, str]
    admitted: frozenset[str] = frozenset()


def _chain_topics(d: Deps, a: Account) -> _ChainTopics:
    entitled = iq_chat._read_entitled_issuers(d, a.id)
    library = iq._library(d.tools.layout)
    if library.status != "ready":
        return _ChainTopics(entitled, {})
    groups = inputs.issuers(library.runs)
    _, unlinked = iq_topics.read_signal_issuers(d.signal_root, groups)
    names = {key: issuer.name for key, issuer in groups.items()}
    names.update((f"name:{issuer.name}", issuer.name) for issuer in unlinked)
    return _ChainTopics(
        entitled,
        {key: name for key, name in names.items() if entitled is None or key in entitled},
        frozenset(key for key in groups if key.startswith("id:")),
    )


def _label_chain_steps(payload: dict[str, Any], topics: _ChainTopics) -> dict[str, Any]:
    for step in payload["steps"]:
        if name := topics.names.get(step["topicKey"]):
            step["topicLabel"] = name
    return payload


def _ch_d(db: sqlite3.Connection, ch: cp.Chain, topics: _ChainTopics) -> dict[str, Any]:
    if not _chain_visible(db, ch, topics.entitled, topics.admitted):
        raise _cohort_unavailable() if _chain_has_cohort(ch) else iq_chat._revoked_issuer()
    return _label_chain_steps(cp.chain_to_dict(ch, drift=chains.thesis_status(db, ch)), topics)


def _load_chain_binding(db: sqlite3.Connection, cid: str) -> ChainBinding | None:
    pins, members, receipts = (
        db.execute("SELECT value FROM meta WHERE key = ?", (f"{kind}:{cid}",)).fetchone()
        for kind in _BINDING_KEYS
    )
    if pins is None:
        return None
    decoded = cast("TopicMembers", json.loads(members[0])) if members is not None else None
    ids = cast("ReceiptIds", json.loads(receipts[0])) if receipts is not None else None
    return cast("ReadinessPins", json.loads(pins[0])), decoded, ids


def _binding_sources(db: sqlite3.Connection, bound: ChainBinding | None) -> tuple[object, ...]:
    if bound is None:
        return ()
    return bound[0], bound[1], _binding_snapshots(db, bound)


def _binding_snapshots(
    db: sqlite3.Connection, bound: ChainBinding | None
) -> dict[str, dict[str, Any] | None]:
    ids = bound[2] if bound is not None else None
    return {key: readiness.load_snapshot(db, rid) for key, rid in (ids or {}).items()}


def _active_variants(db: sqlite3.Connection, sid: str, plan: cp.PlannedChain) -> Iterator[cp.Chain]:
    for outcome in readiness._OUTCOMES:
        key = cp._plan_key(plan.steps, plan.mode, plan.thesis_version_id, outcome)
        if (active := chains._find_active(db, sid, key)) is not None:
            yield active


def _retire_drifted_variants(
    db: sqlite3.Connection, sid: str, plan: cp.PlannedChain, bound: ChainBinding, now: datetime
) -> set[str]:
    current = _binding_sources(db, bound)
    current_dims = chains._readiness_dimensions(db, bound[2] or {})
    affected: set[str] = set()
    for active in _active_variants(db, sid, plan):
        existing = _load_chain_binding(db, active.id)
        if (
            existing is not None
            and _binding_sources(db, existing) == current
            and (
                active.plan_key != plan.plan_key
                or chains._readiness_dimensions(db, existing[2] or {}) == current_dims
            )
        ):
            continue
        if any(step.state == "running" for step in active.steps):
            raise _readiness_stale()
        affected.update(_replacement_drift(db, sid, existing, bound).propagate(db, now))
        db.execute(chains._UP_CH, ("failed", active.rev + 1, utc_text(now), active.id))
        chains._clear_step_prompt(db, active.id)
        _clear_staged(db, active)
    return affected


def _start_bound_chain(
    db: sqlite3.Connection,
    session: chat.Session,
    plan: cp.PlannedChain,
    bound: ChainBinding | None,
    now: datetime,
) -> tuple[chains.StartResult, set[str]]:
    affected = (
        _retire_drifted_variants(db, session.id, plan, bound, now) if bound is not None else set()
    )
    result = chains.start_chain(
        db,
        session_id=session.id,
        owner_id=session.owner_id,
        plan=plan,
        now=now,
    )
    if (
        bound is None
        and not result.created
        and _load_chain_binding(db, result.chain.id) is not None
    ):
        raise _readiness_stale()
    if bound is not None:
        if not any(step.state == "running" for step in result.chain.steps) and any(
            step.state == "running"
            for active in _active_variants(db, session.id, plan)
            if active.id != result.chain.id
            for step in active.steps
        ):
            raise _readiness_stale()
        if result.created:
            for kind, value in zip(_BINDING_KEYS, bound, strict=True):
                row = (f"{kind}:{result.chain.id}", json.dumps(value))
                db.execute("INSERT INTO meta (key, value) VALUES (?, ?)", row)
    return result, affected


def _list_chains(d: Deps, a: Account, sid: str) -> http_base.Reply:
    with d.store.read() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, sid, a.id)
        if not has_table(db, "iq_chains"):
            return _r(200, {"chains": []})
        query = "SELECT id FROM iq_chains WHERE session_id = ? ORDER BY created_at, id"
        chs = [chains._load_chain(db, str(row[0])) for row in db.execute(query, (sid,))]
        if not chs:
            return _r(200, {"chains": []})
        topics = _chain_topics(d, a)
        return _r(
            200,
            {
                "chains": [
                    _label_chain_steps(
                        cp.chain_to_dict(ch, drift=chains.thesis_status(db, ch)), topics
                    )
                    for ch in chs
                    if _chain_visible(db, ch, topics.entitled, topics.admitted)
                ]
            },
        )


def _chain_picks(d: Deps, a: Account, b: dict[str, Any]) -> dict[str, TopicPick]:
    topics = _slist(b, "topics")
    _, cohort = cp.cohort_skills(
        tuple(_slist(b, "skills")), topics, b.get("includeCohortStep", False)
    )
    if not cohort:
        return _topic_picks(d, a, topics)
    groups = _cohort_groups(d)
    entitled = iq_chat._read_entitled_issuers(d, a.id)
    canonical = sorted(_cohort_topic(topic, groups, entitled, d.signal_root) for topic in topics)
    if len(set(canonical)) != len(canonical):
        raise _e("invalid_request")
    b["topics"] = canonical
    return _cohort_picks(d, a, canonical)


def _chains_ep(d: Deps, a: Account, sid: str, raw: bytes | None, mode: str) -> http_base.Reply:
    if mode == "GET":
        return _list_chains(d, a, sid)
    b = _j(raw)
    planning = mode == "PLAN"
    ap = b.get("acceptPrivate", False)
    if not planning and not isinstance(ap, bool):
        raise _e("invalid_request")
    with _iq_errors():
        picks = _chain_picks(d, a, b)
    issuers = tuple(dict.fromkeys(key for pick in picks.values() for key in pick[0]))
    priv = any(pp or any(p.label != "public" for p in ps) for _, ps, pp in picks.values())
    with d.store.read() if planning else d.store.write() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, sid, a.id, "model_processing")
        found = chat.session(db, sid)
        if not planning and priv and found.label == "public" and not ap:
            raise _e("label_would_rise")
        outcome, pins, receipts = _chain_outcome(db, d, found, b, issuers)
        plan = cp.plan_chain(_spec(db, d, found, b, outcome))
        if planning:
            return _r(200, _label_chain_steps(cp.plan_to_dict(plan), _chain_topics(d, a)))
        bound = None if pins is None else (pins, _members(picks), receipts)
        res, affected = _start_bound_chain(db, found, plan, bound, d.clock())
        reply = _r(201 if res.created else 200, _ch_d(db, res.chain, _chain_topics(d, a)))
    for affected_sid in affected:
        d.waiters.bump(affected_sid)
    return reply


def _cont_reply(d: Deps, a: Account, r: cp.AdvanceResult, ch_d: dict[str, Any]) -> http_base.Reply:
    s = r.chain.session_id
    if r.status == "needs_you" and r.cause == "view_first":
        vf_b: dict[str, Any] = {"error": "view_first_required", "message": "View-first needed."}
        return _r(
            409,
            vf_b
            | {"missingPoints": list(r.missing_points), "chain": ch_d}
            | _vf_topic(d, a, r.chain),
        )
    if r.status == "refused":
        d.waiters.bump(s)
        if r.cause == spend.TOO_LONG:
            msg = iq_chat.CODES["will_not_fit"][1]
            return _r(413, {"error": "will_not_fit", "message": msg, "chain": ch_d})
        msg = iq_chat.CODES["stopped"][1]
        return _r(402, {"error": "stopped", "cause": r.cause, "message": msg, "chain": ch_d})
    if r.status == "running" and r.message_id is not None:
        d.waiters.bump(s)
        d.runner.start(s, r.message_id)
    return _r(200, cp.advance_to_dict(r) | {"chain": ch_d})


def _runnable_step(ch: cp.Chain) -> cp.ChainStep | None:
    if ch.state in chains._TERMINAL or any(s.state == "running" for s in ch.steps):
        return None
    return chains._next_runnable(ch.steps)


def _topic_label(d: Deps, account: Account, chain: cp.Chain) -> str | None:
    step = _runnable_step(chain)
    if step is None or not (key := step.topic_key):
        return None
    kind, _, name = key.partition(":")
    if kind in ("name", "industry", "sector"):
        return name
    if kind == "watchlist":
        if AUTHORITY_ENV in os.environ:
            return "Selected watchlist"
        lists = iq_tools._active_watchlists(d.tools, account.id) or ()
        return next((str(w["name"]) for w in lists if w["id"] == name), "Selected watchlist")
    group = inputs.issuers(iq._library(d.tools.layout).runs).get(key)
    return group.name if group else "Selected issuer"


def _vf_topic(d: Deps, a: Account, ch: cp.Chain) -> dict[str, str | None]:
    if (step := _runnable_step(ch)) is not None and (key := chains._step_subject_key(ch, step)):
        return {"topicKey": key, "topicLabel": _topic_label(d, a, ch)}
    return {}


def _vfm_keys(vfm: Mapping[str, Any] | None) -> set[str]:
    if not vfm:
        return set()
    pts = view_first.POINTS
    return {
        k.strip()
        for k, v in vfm.items()
        if isinstance(k, str) and isinstance(v, str) and k.strip() in pts and v.strip()
    }


def _is_paused(
    db: sqlite3.Connection, ch: cp.Chain, step: cp.ChainStep, vfm: Any, ci: int | None
) -> bool:
    missing = view_first.missing_points(
        db,
        owner_id=ch.owner_id,
        required=step.required_points,
        session_id=ch.session_id,
        chain_id=ch.id,
        thesis_version_id=ch.thesis_version_id,
        subject_key=chains._step_subject_key(ch, step),
    )
    return bool(set(missing) - _vfm_keys(vfm)) or (ch.mode == "grill" and ci != step.idx)


@dataclass
class _SourceDrift:
    versions: dict[tuple[typed_results.SourceKind, str], str] = field(default_factory=dict)

    def propagate(self, db: sqlite3.Connection, now: datetime) -> set[str]:
        results = {
            rid
            for (kind, key), version in self.versions.items()
            for rid in typed_results.propagate_source_change(
                db, source_kind=kind, source_key=key, new_version=version, now=now
            ).advanced_results
        }
        if not results:
            return set()
        return {
            row[0]
            for row in db.execute(
                "SELECT DISTINCT session_id FROM typed_results "
                "WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(results)),),
            )
        }


def _live_chain_run(
    source: tuple[sqlite3.Connection, tuple[inputs.RunRef, ...]],
    pick: tuple[str, _RunBinding],
    *,
    allow_private: bool,
    public_session: bool,
) -> tuple[inputs.RunRef | None, evidence.EvidenceRun | None, bool]:
    library, refs = source
    key, binding = pick
    issuer, folder = binding["issuerKey"], binding["folder"]
    if folder is None:
        run = iq_tools_s2._latest_run(
            library, refs, key if allow_private else issuer, include_private=allow_private
        )
        return None, run, run is None
    ref = _pinned_ref(refs, key, folder, private=True)
    visible = (issuer == key and not public_session) or (
        _pinned_ref(refs, issuer, folder, private=False) is not None
    )
    return ref, iq_tools_s2._run_evidence(library, ref) if ref else None, visible


def _collect_drift(
    drift: _SourceDrift,
    binding: tuple[str, str | None, str],
    issued: dict[str, Any],
    live: dict[str, Any],
) -> None:
    issuer, folder, sid = binding
    run_fp = typed_results.run_snapshot_fingerprint(live)
    if folder is not None and run_fp != typed_results.run_snapshot_fingerprint(issued):
        drift.versions["run", f"run:{issuer}:{folder}"] = run_fp
    files_fp = typed_results.files_snapshot_fingerprint(live["files"])
    if files_fp != typed_results.files_snapshot_fingerprint(issued["files"]):
        drift.versions["file", f"session_files:{sid}"] = files_fp


def _replacement_drift(
    db: sqlite3.Connection, sid: str, existing: ChainBinding | None, bound: ChainBinding
) -> _SourceDrift:
    drift = _SourceDrift()
    previous = _binding_snapshots(db, existing)
    for issuer, snapshot in _binding_snapshots(db, bound).items():
        if snapshot is None or (issued := previous.get(issuer)) is None:
            continue
        # A selection change does not change the shared metadata of the formerly selected run.
        folder = issued["folder"] if issued["folder"] == snapshot["folder"] else None
        _collect_drift(drift, (issuer, folder, sid), issued, snapshot)
    return drift


def _chain_source_versions(
    db: sqlite3.Connection, ch: cp.Chain
) -> dict[tuple[typed_results.SourceKind, str], str]:
    versions: dict[tuple[typed_results.SourceKind, str], str] = {}
    for issuer, snapshot in _binding_snapshots(db, _load_chain_binding(db, ch.id)).items():
        if snapshot is None:
            continue
        versions["file", f"session_files:{ch.session_id}"] = (
            typed_results.files_snapshot_fingerprint(snapshot["files"])
        )
        if (folder := snapshot["folder"]) is not None:
            versions["run", f"run:{issuer}:{folder}"] = typed_results.run_snapshot_fingerprint(
                snapshot
            )
    return versions


def _verified_drift(db: sqlite3.Connection, ch: cp.Chain) -> _SourceDrift:
    """Collect sources whose preflight-verified version replaces the last one observed."""
    return _SourceDrift(
        {
            (kind, key): version
            for (kind, key), version in _chain_source_versions(db, ch).items()
            if typed_results.observation_moved(db, kind, key, version)
        }
    )


def _chain_current_runs(
    db: sqlite3.Connection,
    d: Deps,
    found: chat.Session,
    bound: ChainBinding,
    *,
    allow_private: bool,
) -> dict[str, inputs.RunRef] | _SourceDrift:
    pins, _, ids = bound
    if not ids or ids.keys() != pins.keys():
        raise _readiness_stale()
    aliases = {key: binding["issuerKey"] for key, binding in pins.items()}
    try:
        receipts = readiness.bound_receipts(
            db, found, tuple(pins), {"readinessReceiptIds": ids}, aliases
        )
    except readiness.Refused as err:
        raise _readiness_error(err) from None
    attached = readiness.session_files(db, found.id) if receipts else []

    def read(
        library: sqlite3.Connection, refs: tuple[inputs.RunRef, ...]
    ) -> dict[str, inputs.RunRef] | _SourceDrift:
        live: dict[str, inputs.RunRef] = {}
        drift = _SourceDrift()
        stale = False
        for key, binding in pins.items():
            ref, run, visible = _live_chain_run(
                (library, refs),
                (key, binding),
                allow_private=allow_private,
                public_session=found.label == "public",
            )
            folder = binding["folder"]
            live_pin = (None, None) if run is None else (run.folder, run.digest)
            stale |= not visible or (folder, binding["digest"]) != live_pin
            if ref is not None:
                live[key] = ref
            if receipt := receipts.get(key):
                try:
                    readiness.verify_source(receipt, run, attached)
                except readiness.Refused as err:
                    if err.code != "readiness_stale":
                        raise
                    stale = True
                    if (issued := receipt.get("snapshot")) is not None:
                        _collect_drift(
                            drift,
                            (key, folder, found.id),
                            issued,
                            readiness._snapshot(run, attached),
                        )
        return drift if stale else live

    try:
        return _evidence_snapshot(d, found, read)
    except readiness.Refused as err:
        raise _readiness_error(err) from None


def _continuation_picks(
    d: Deps, a: Account, ch: cp.Chain, tkeys: tuple[str, ...], bound: ChainBinding | None
) -> TopicPick:
    others = () if bound is None else tuple(s.topic_key for s in ch.steps if s.topic_key)
    try:
        resolve = _cohort_picks if _chain_has_cohort(ch) else _topic_picks
        picks = resolve(d, a, (*tkeys, *others))
    except http_base.Reply as error:
        if bound is not None and error.status == 400 and error.body.get("error") == "unknown_topic":
            raise _readiness_stale() from None
        raise
    if bound is not None and _members(picks) != bound[1]:
        raise _readiness_stale()
    return (
        tuple(dict.fromkeys(key for topic in tkeys for key in picks[topic][0])),
        tuple(dict.fromkeys(pin for topic in tkeys for pin in picks[topic][1])),
        any(picks[topic][2] for topic in tkeys),
    )


type ParentVersions = tuple[tuple[str, int], ...]
type ContinueInput = tuple[Any, bool, int | None, str | None, bool, ParentVersions | None]


@dataclass(frozen=True)
class _PreparedStep:
    pins: tuple[chat.Pin, ...]
    private: bool
    decision_keys: tuple[str, ...]
    paused: bool = False


@dataclass(frozen=True)
class _DeferredRefusal:
    reply: http_base.Reply
    affected: set[str]


def _fresh_decisions(
    db: sqlite3.Connection,
    ch: cp.Chain,
    issuers: Sequence[str],
    bound: ChainBinding | None,
) -> tuple[typed_results.FreshDecision, ...]:
    snapshots = _binding_snapshots(db, bound)
    pending: list[typed_results.FreshDecision] = []
    for issuer in issuers:
        snapshot = snapshots.get(issuer)
        folder = snapshot.get("folder") if snapshot is not None else None
        fingerprints = (
            {"run": "unbound"}
            if snapshot is None
            else {
                "run": typed_results.run_snapshot_fingerprint(snapshot),
                "file": typed_results.files_snapshot_fingerprint(snapshot["files"]),
            }
        )
        pending.extend(
            typed_results.fresh_decisions(
                db,
                ch.session_id,
                issuer,
                fingerprints=fingerprints,
                run_key=f"run:{issuer}:{folder}" if folder is not None else None,
            )
        )
    return tuple(pending)


def _fresh_decision_reply(
    db: sqlite3.Connection,
    d: Deps,
    a: Account,
    ch: cp.Chain,
    step: cp.ChainStep,
) -> http_base.Reply:
    return _r(
        409,
        {
            "error": "view_first_required",
            "message": "Fresh human decision required after source change.",
            "missingPoints": list(step.required_points),
            "chain": _ch_d(db, ch, _chain_topics(d, a)),
        }
        | _vf_topic(d, a, ch),
    )


def _staged_key(ch: cp.Chain, idx: int | str) -> str:
    return f"grill_vf_staged:{ch.id}:{idx}"


def _staged_value(
    db: sqlite3.Connection,
    ch: cp.Chain,
    step: cp.ChainStep,
    pending: tuple[typed_results.FreshDecision, ...],
) -> str:
    versions = {
        (
            decision.issuer,
            typed_results._pending_source(row),
            str(row["value"] or ""),
            decision.fingerprint,
        )
        for decision in pending
        for row, kind in typed_results._pending_decisions(db, ch.session_id, decision.issuer)
        if kind in decision.kinds
    }
    sources = set(_chain_source_versions(db, ch))
    generation_keys = {typed_results._generation_key(kind, key) for kind, key in sources}
    generation_keys.update(typed_results._generation_key(*source) for _, source, _, _ in versions)
    generation_keys.add("source_generation")
    generations = dict(
        db.execute(
            "SELECT key, value FROM meta WHERE key IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(generation_keys)),),
        )
    )
    return json.dumps(
        {
            "topicKey": chains._step_subject_key(ch, step),
            "versions": sorted(versions),
            "sourceGeneration": generations.pop("source_generation", None),
            "sourceGenerations": generations,
        },
        sort_keys=True,
    )


def _clear_staged(db: sqlite3.Connection, ch: cp.Chain) -> bool:
    return db.execute("DELETE FROM meta WHERE key GLOB ?", (_staged_key(ch, "*"),)).rowcount > 0


def _require_fresh_decision(
    db: sqlite3.Connection,
    ch: cp.Chain,
    step: cp.ChainStep | None,
    pending: tuple[typed_results.FreshDecision, ...],
    meta: ContinueInput,
) -> bool:
    vfm, _, confirm, _, _, _ = meta
    if _vfm_keys(vfm):
        return True
    if ch.mode == "grill" and confirm is not None:
        row = db.execute(
            "SELECT key, value FROM meta WHERE key GLOB ?", (_staged_key(ch, "*"),)
        ).fetchone()
        if row is not None:
            if (
                step is not None
                and confirm == step.idx
                and (row["key"], row["value"])
                == (_staged_key(ch, step.idx), _staged_value(db, ch, step, pending))
            ):
                return True
            _clear_staged(db, ch)
            return False
    return not pending


def _require_current_parents(db: sqlite3.Connection, ch: cp.Chain, step: cp.ChainStep) -> None:
    parents = [row["id"] for row in chains.step_parent_results(db, ch, step)]
    try:
        typed_results.assert_inputs_current(db, parents)
    except typed_results.StaleInputError:
        raise _readiness_stale() from None


def _prepare_continue(
    db: sqlite3.Connection, d: Deps, a: Account, ch: cp.Chain, meta: ContinueInput
) -> _PreparedStep | _SourceDrift:
    _, ap, _, _, _, _ = meta
    entitled = iq_chat._read_entitled_issuers(d, a.id)
    admitted = iq_chat._admitted_issuers(d) if _chain_has_cohort(ch) else None
    if not _chain_visible(db, ch, entitled, admitted):
        raise _cohort_unavailable() if _chain_has_cohort(ch) else iq_chat._revoked_issuer()
    found = chat.session(db, ch.session_id)
    bound = _load_chain_binding(db, ch.id)
    verified = (
        None
        if bound is None
        else _chain_current_runs(db, d, found, bound, allow_private=found.label == "private" or ap)
    )
    if isinstance(verified, _SourceDrift):
        return verified
    if (n := _runnable_step(ch)) is None:
        return _PreparedStep((), False, ())
    tkeys = (
        (n.topic_key,)
        if n.topic_key is not None
        else tuple(sorted(typed_results.chain_cohort_members(db, ch.id)))
    )
    issuers, pins, priv_pick = _continuation_picks(d, a, ch, tkeys, bound)
    decision_keys = issuers or tkeys
    if verified is not None:
        pins = tuple(
            replace(pin, run=ref.folder, digest=ref.digest, label=ref.label)
            if ref is not None
            else pin
            for pin in pins
            if (ref := verified.get(pin.key)) is not None
            or n.skill_id == cohort_compare.JOINT_SKILL
        )
    return _PreparedStep(pins, priv_pick, decision_keys)


def _preflight_continue(
    db: sqlite3.Connection, d: Deps, a: Account, ch: cp.Chain, meta: ContinueInput
) -> _PreparedStep | _SourceDrift:
    prepared = _prepare_continue(db, d, a, ch, meta)
    if isinstance(prepared, _SourceDrift) or (step := _runnable_step(ch)) is None:
        return prepared
    paused, _ = _step_warning(db, d, ch, step, (prepared, meta))
    return replace(prepared, paused=paused)


def _step_warning(
    db: sqlite3.Connection,
    d: Deps,
    ch: cp.Chain,
    step: cp.ChainStep,
    request: tuple[_PreparedStep, ContinueInput],
) -> tuple[bool, tuple[str, ...]]:
    prepared, meta = request
    vfm, ap, ci, sp, ack_warn, _ = meta
    if chat.session(db, ch.session_id).label != "public":
        return False, ()
    if _is_paused(db, ch, step, vfm, ci):
        return True, ()
    if prepared.private or any(p.label != "public" for p in prepared.pins):
        if not ap:
            raise _e("label_would_rise")
        return False, ()
    return False, iq_chat._scan_private_warning(db, d, ch.owner_id, sp, ack_warn) if sp else ()


def _save_step_decision(
    db: sqlite3.Connection,
    res: cp.AdvanceResult,
    meta: ContinueInput,
    pending: tuple[typed_results.FreshDecision, ...],
    now: datetime,
) -> None:
    ch, step = res.chain, res.step
    vfm, _, ci, sp, _, _ = meta
    if res.status == "running" and res.message_id is not None:
        for decision in pending:
            typed_results.accept_dispatched_decision(db, ch.session_id, decision, now)
        if ch.mode == "grill":
            _clear_staged(db, ch)
        if ch.mode == "auto" and sp:
            db.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                (f"chain_step_prompt:{ch.id}", sp),
            )
    elif (
        step is not None
        and ch.mode == "grill"
        and res.cause == "confirm"
        and (pending and _vfm_keys(vfm) and ci is None)
    ):
        _clear_staged(db, ch)
        db.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            (_staged_key(ch, step.idx), _staged_value(db, ch, step, pending)),
        )


def _dispatch_chain_step(
    db: sqlite3.Connection,
    d: Deps,
    a: Account,
    ch: cp.Chain,
    request: tuple[ContinueInput, _PreparedStep, int | None, datetime, tuple[str, ...]],
) -> tuple[cp.AdvanceResult, dict[str, Any]]:
    meta, prepared, seat, now, flags = request
    vfm, ap, ci, sp, _, parents = meta
    sid, cid = ch.session_id, ch.id
    if vfm and (step := _runnable_step(ch)) is not None:
        _save_vf(
            db,
            (a.id, sid, now),
            vfm,
            chain_id=cid,
            thesis_version_id=ch.thesis_version_id,
            subject_key=chains._step_subject_key(ch, step),
        )
    req = cp.AdvanceRequest(
        cid, a.id, ch.rev, prepared.pins, prepared.private, ap, seat, ci, sp, flags
    )
    req = replace(
        req,
        system=d.runner.system,
        base_bytes=d.runner.base_bytes,
        topic_label=_topic_label(d, a, ch),
        memory_allowed=lambda source: d.runner.memory_allowed(db, source),
        expected_parents=parents,
    )
    res = chains.advance_next_step(db, d.spend, req, now=now)
    return res, _ch_d(db, res.chain, _chain_topics(d, a))


type _ContinueOutcome = tuple[cp.AdvanceResult, dict[str, Any], set[str]] | _DeferredRefusal


def _advance_locked(
    db: sqlite3.Connection,
    d: Deps,
    a: Account,
    ch: cp.Chain,
    request: tuple[ContinueInput, int | None, _PreparedStep | _SourceDrift | None],
) -> _ContinueOutcome:
    meta, seat, initial = request
    try:
        prepared = _prepare_continue(db, d, a, ch, meta)
    except http_base.Reply as reply:
        return _DeferredRefusal(reply, set())
    now = d.clock()
    if isinstance(prepared, _SourceDrift) or isinstance(initial, _SourceDrift):
        affected = prepared.propagate(db, now) if isinstance(prepared, _SourceDrift) else set()
        if _clear_staged(db, ch):
            affected.add(ch.session_id)
        return _DeferredRefusal(_readiness_stale(), affected)
    step = _runnable_step(ch)
    vfm, _, ci, sp, _, _ = meta
    if (
        initial is not None
        and initial.paused
        and sp is not None
        and step is not None
        and not _is_paused(db, ch, step, vfm, ci)
    ):
        raise cp.ChainRevisionConflict(ch.rev)
    drift = _verified_drift(db, ch)
    affected = drift.propagate(db, now)
    pending = _fresh_decisions(db, ch, prepared.decision_keys, _load_chain_binding(db, ch.id))
    flags: tuple[str, ...] = ()
    accepted = step is None or _require_fresh_decision(db, ch, step, pending, meta)
    if drift.versions and _clear_staged(db, ch):
        affected.add(ch.session_id)
    if step is not None and not accepted:
        affected.add(ch.session_id)
        return _DeferredRefusal(_fresh_decision_reply(db, d, a, ch, step), affected)
    try:
        if step is not None:
            _require_current_parents(db, ch, step)
            _, flags = _step_warning(db, d, ch, step, (prepared, meta))
        iq_chat._require_model(d, chat.session(db, ch.session_id).model)
        with chat._savepoint(db):
            res, ch_d = _dispatch_chain_step(db, d, a, ch, (meta, prepared, seat, now, flags))
            _save_step_decision(db, res, meta, pending, now)
    except typed_results.StaleInputError:
        refusal = _readiness_stale()
    except cohort_compare.CohortOrderingError:
        refusal = _e("invalid_request")
    except http_base.Reply as error:
        refusal = error
    else:
        return res, ch_d, affected
    return _DeferredRefusal(refusal, affected)


def _lock_continue(
    d: Deps,
    a: Account,
    ch: cp.Chain,
    meta: ContinueInput,
    preflight: tuple[_PreparedStep | _SourceDrift, int | None],
) -> _ContinueOutcome:
    initial, seat = preflight
    sid = ch.session_id
    with d.runner.locks.hold(sid), d.store.write() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, sid, a.id, "model_processing")
        cur = _load_action_chain(db, d, a, sid, ch.id)
        if cur.rev != ch.rev:
            raise cp.ChainRevisionConflict(cur.rev)
        return _advance_locked(db, d, a, cur, (meta, seat, initial))


def _expected_parents(value: object) -> ParentVersions | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise _e("invalid_request")
    pairs = []
    for entry in value:
        if not isinstance(entry, dict):
            raise _e("invalid_request")
        rid, version = _str(entry, "resultId"), _int(entry, "resultVersion")
        if rid is None or version is None:
            raise _e("invalid_request")
        pairs.append((rid, version))
    return tuple(pairs)


def _post_continue(
    h: http_base.Handler, d: Deps, a: Account, ids: tuple[str, str], raw: bytes | None
) -> http_base.Reply:
    sid, cid = ids
    with d.store.read() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, sid, a.id, "model_processing")
        _load_action_chain(db, d, a, sid, cid)
        found = chat.session(db, sid)
    b = _j(raw)
    rev, ap = cast("int", _int(b, "rev", lo=1)), b.get("acceptPrivate", False)
    vfm, ack_warn = b.get("viewFirst"), b.get("acknowledgePrivateWarning", False)
    bad_vfm = vfm is not None and not isinstance(vfm, Mapping)
    if not isinstance(ap, bool) or not isinstance(ack_warn, bool) or bad_vfm:
        raise _e("invalid_request")
    ci = _int(b, "confirmStepIdx", req=False, lo=0)
    sp = _str(b, "stepPrompt", req=False, lim=iq_chat.MAX_TEXT)
    if sp is not None:
        with _iq_errors():
            view_first._vtext(sp, field="step_prompt")
    try:
        meta = (vfm, ap, ci, sp, ack_warn, _expected_parents(b.get("expectedParents")))
        with d.store.read() as db:
            iq_chat._require_connector_access(db, d, sid, a.id, "model_processing")
            ch = _load_action_chain(db, d, a, sid, cid)
            if ch.rev != rev:
                raise cp.ChainRevisionConflict(ch.rev)
            initial = _preflight_continue(db, d, a, ch, meta)
        seat = (
            None if isinstance(initial, _SourceDrift) else iq_chat._check_seat(d, a.id, found.model)
        )
        a = iq_chat._live_account(h, d, a)
        if not iq_chat.may_open_iq(a):
            raise _e("forbidden")
        outcome = _lock_continue(d, a, ch, meta, (initial, seat))
        if isinstance(outcome, _DeferredRefusal):
            for affected_sid in outcome.affected:
                d.waiters.bump(affected_sid)
            return outcome.reply
        res, ch_d, affected = outcome
        for affected_sid in affected:
            d.waiters.bump(affected_sid)
    except cp.ChainRevisionConflict:
        with d.store.read() as db:
            ch_d = _ch_d(db, _load_action_chain(db, d, a, sid, cid), _chain_topics(d, a))
        return _r(409, {"error": "revision_conflict", "message": "Chain changed.", "chain": ch_d})
    return _cont_reply(d, a, res, ch_d)


def _auto_owns_step(ch: cp.Chain, sid: str, idx: int, mid: int) -> bool:
    step = ch.steps[idx]
    return (
        ch.session_id == sid
        and ch.mode == "auto"
        and ch.state == "queued"
        and step.message_id == mid
        and step.state == "ready"
        and not any(s.idx > idx and s.message_id is not None for s in ch.steps)
    )


def _auto_target(d: Deps, sid: str, mid: int) -> tuple[cp.Chain, int, str | None] | None:
    with d.store.read() as db:
        if not has_table(db, "iq_chain_steps"):
            return None
        row = db.execute(
            "SELECT chain_id, idx FROM iq_chain_steps WHERE message_id = ?", (mid,)
        ).fetchone()
        if row is not None:
            cid, idx = row
            ch = chains._load_chain(db, cid)
            if _auto_owns_step(ch, sid, idx, mid):
                model = chat.session(db, sid).model if _auto_connector_permits(db, d, ch) else None
                return ch, idx, model
    return None


def _auto_connector_permits(db: sqlite3.Connection, d: Deps, ch: cp.Chain) -> bool:
    rights = iq_chat._connector_rights(db, d, ch.session_id, ch.owner_id)
    return rights.display and rights.retention and rights.model_processing


def _auto_in_tx(
    db: sqlite3.Connection,
    d: Deps,
    ch: cp.Chain,
    seat: int | None | http_base.Reply,
) -> _ContinueOutcome | None:
    sid = ch.session_id
    found = chat.session(db, sid)
    pause = queue.paused(db, sid)
    running = db.execute(
        "SELECT 1 FROM messages WHERE session_id = ? AND state IN (?, ?, ?)",
        (sid, *chat.RUNNING),
    ).fetchone()
    if running or found.state != "open" or (pause and pause[0] == "stopped"):
        return None
    owner = next((a for a in iq_chat._accounts_ro(d.tools.accounts) if a.id == ch.owner_id), None)
    if (
        owner is None
        or owner.disabled
        or not iq_chat.may_open_iq(owner)
        or not forks.is_offered(db, sid)
    ):
        return None
    if isinstance(seat, http_base.Reply):
        return _DeferredRefusal(seat, {sid})
    prompt = db.execute(
        "SELECT value FROM meta WHERE key = ?", (f"chain_step_prompt:{ch.id}",)
    ).fetchone()
    meta: ContinueInput = (None, False, None, prompt[0] if prompt else None, False, None)
    return _advance_locked(db, d, owner, ch, (meta, seat, None))


def _auto_write(
    d: Deps,
    expected: cp.Chain,
    completed: tuple[int, int],
    seat: int | None | http_base.Reply,
) -> _ContinueOutcome | None:
    idx, mid = completed
    sid = expected.session_id
    with d.runner.locks.hold(sid), d.store.write() as db, _iq_errors():
        cur = chains._load_chain(db, expected.id)
        if cur.rev != expected.rev or not _auto_owns_step(cur, sid, idx, mid):
            return None
        claimed = db.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)",
            (f"{chains.AUTO_CONSUMED}{cur.id}:{mid}", utc_text(d.clock())),
        )
        permitted = claimed.rowcount == 1 and _auto_connector_permits(db, d, cur)
        return _auto_in_tx(db, d, cur, seat) if permitted else None


def _check_auto_seat(d: Deps, owner_id: int, model: str) -> int | None:
    try:
        return iq_chat._check_seat(d, owner_id, model)
    except http_base.Reply:
        raise
    except Exception as error:
        error_frames(_LOG, "IQ Auto seat check failed", error)
        raise _e("runtime_unavailable") from error


def _recover_auto_target(d: Deps, sid: str, mid: int) -> None:
    """Retry the lookup only to consume the completion and release queue admission."""
    try:
        if (target := _auto_target(d, sid, mid)) is None:
            return
        ch, idx, _ = target
        outcome = _auto_write(d, ch, (idx, mid), _e("runtime_unavailable"))
    except sqlite3.Error as error:
        error_frames(_LOG, "IQ Auto target recovery failed", error)
        return
    if isinstance(outcome, _DeferredRefusal):
        for affected_sid in outcome.affected:
            d.waiters.bump(affected_sid)


async def _auto_write_safe(
    d: Deps,
    ch: cp.Chain,
    completed: tuple[int, int],
    seat: int | None | http_base.Reply,
) -> _ContinueOutcome | None:
    try:
        return await asyncio.to_thread(_auto_write, d, ch, completed, seat)
    except sqlite3.Error as error:
        error_frames(_LOG, "IQ Auto advancement write failed", error)
        try:
            return await asyncio.to_thread(_auto_write, d, ch, completed, _e("runtime_unavailable"))
        except sqlite3.Error as fallback_error:
            error_frames(_LOG, "IQ Auto advancement fallback write failed", fallback_error)
            return None


async def auto_advance_after_step(d: Deps, sid: str, completed_message_id: int) -> int | None:
    """Continue only the Auto chain that owns the just-completed turn."""
    try:
        target = await asyncio.to_thread(_auto_target, d, sid, completed_message_id)
    except sqlite3.Error as error:
        error_frames(_LOG, "IQ Auto target lookup failed", error)
        await asyncio.to_thread(_recover_auto_target, d, sid, completed_message_id)
        return None
    if target is None:
        return None
    ch, idx, model = target
    seat: int | None | http_base.Reply = _e("not_found")
    try:
        if model is not None:
            seat = await asyncio.to_thread(_check_auto_seat, d, ch.owner_id, model)
    except http_base.Reply as reply:
        seat = reply
    outcome = await _auto_write_safe(d, ch, (idx, completed_message_id), seat)
    if outcome is None:
        return None
    if isinstance(outcome, _DeferredRefusal):
        for affected_sid in outcome.affected:
            d.waiters.bump(affected_sid)
        return None
    res, _, affected = outcome
    for affected_sid in affected | {sid}:
        d.waiters.bump(affected_sid)
    if res.status == "running" and res.message_id is not None:
        d.runner.start(sid, res.message_id)
        return res.message_id
    return None


def _draft_dict(d: rh.RunDraft) -> dict[str, Any]:
    dl = build_deep_link(d.issuer_key, d.id, d.purpose)
    return {k: v for k, v in _camel(d._asdict()).items() if k != "ownerId"} | {"deepLink": dl}


def _draft_issuer(d: Deps, ik: str) -> tuple[str, str | None]:
    if (lib := iq._library(d.tools.layout)).status != "ready":
        raise _e("library_unavailable")
    groups = inputs.issuers(lib.runs)
    if g := groups.get(ik):
        return g.name, "private" if any(r.label != "public" for r in g.runs) else "public"
    unlinked = iq_topics.read_signal_issuers(d.signal_root, groups)[1]
    if inm := next((i.name for i in unlinked if f"name:{i.name}" == ik), ""):
        return inm, None
    raise _e("unknown_topic")


def _read_draft_runs(
    db: sqlite3.Connection, refs: tuple[inputs.RunRef, ...], admitted: admission.AdmissionFilter
) -> tuple[tuple[inputs.RunRef, ...], list[dict[str, Any]]]:
    rows = library_store.list_runs(
        db,
        exclude_folders=admitted.unfinished,
        exclude_unreadable_stems=admitted.unreadable_stems,
    )
    return refs, rows


def _unlinked_issuer_matches(
    draft: rh.RunDraft, groups: Mapping[str, inputs.Issuer], issuer: inputs.Issuer
) -> bool:
    if draft.issuer_key in groups or not draft.issuer_key.startswith("name:"):
        return False
    expected_name = draft.issuer_key.removeprefix("name:")
    name_groups = [g for g in groups.values() if g.name == expected_name]
    return len(name_groups) == 1 and name_groups[0].key == issuer.key


def _matched_draft_run(
    refs: tuple[inputs.RunRef, ...], rows: list[dict[str, Any]], rid: str, dig: str
) -> inputs.RunRef:
    matches = [row for row in rows if row["folder"] == rid or row.get("run_id") == rid]
    if len(matches) != 1:
        raise ValueError("Unknown run or digest mismatch.")
    by_folder = {r.folder: r for r in refs}
    matched = by_folder.get(str(matches[0]["folder"]))
    if matched is None or matched.digest != dig:
        raise ValueError("Unknown run or digest mismatch.")
    return matched


def _verify_draft_run(d: Deps, draft: rh.RunDraft, rid: str, dig: str) -> None:
    snap = iq_tools._read_snapshot_admitted(d.tools.layout, _read_draft_runs)
    if snap is None:
        raise _e("library_unavailable")
    refs, rows = snap
    matched = _matched_draft_run(refs, rows, rid, dig)
    groups = inputs.issuers(refs)
    issuer = next(
        (g for g in groups.values() if any(r.folder == matched.folder for r in g.runs)), None
    )
    if issuer is None:
        raise ValueError("Run has no issuer.")
    if issuer.key != draft.issuer_key and not _unlinked_issuer_matches(draft, groups, issuer):
        raise ValueError("Run belongs to a different issuer.")
    if matched.label != "public" and draft.label == "public":
        raise ValueError("Private run cannot bind to a public draft.")


def _list_run_drafts(d: Deps, a: Account, sid: str) -> http_base.Reply:
    with d.store.read() as db:
        iq_chat._require_connector_access(db, d, sid, a.id)
        rows = db.execute(
            "SELECT * FROM iq_run_drafts WHERE session_id=? ORDER BY created_at, id", (sid,)
        ).fetchall()
        entitled = iq_chat._read_entitled_issuers(d, a.id) if rows else None
        return _r(
            200,
            {
                "drafts": [
                    _draft_dict(rh._draft(row))
                    for row in rows
                    if entitled is None or row["issuer_key"] in entitled
                ]
            },
        )


def _drafts_ep(d: Deps, a: Account, s: str, raw: bytes | None, did: str | None) -> http_base.Reply:
    if did == "":
        return _list_run_drafts(d, a, s)
    b = _j(raw)
    if did is not None:
        rid, dig = cast("str", _str(b, "runId", lim=160)), b.get("deliveryDigest")
        if not isinstance(dig, str) or len(dig) != 64:
            raise _e("invalid_request")
        with d.store.write() as db, _iq_errors(bound_409=True):
            iq_chat._require_connector_access(db, d, s, a.id, "write")
            row = db.execute(
                "SELECT issuer_key FROM iq_run_drafts WHERE id = ? AND session_id = ?", (did, s)
            ).fetchone()
            entitled = iq_chat._read_entitled_issuers(d, a.id) if row is not None else None
            if row is None or (entitled is not None and row["issuer_key"] not in entitled):
                raise LookupError("Run draft not found.")
            res = rh.record_draft_result(
                db,
                rh.DraftBindRequest(did, s, rid, dig),
                now=d.clock(),
                verify=lambda dr, r, g: _verify_draft_run(d, dr, r, g),
            )
        return _r(200, _draft_dict(res))
    ik, p = cast("str", _str(b, "issuerKey")), cast("str", _str(b, "purpose", lim=80))
    fids, qr = b.get("fileIds", []), _str(b, "queueReason", req=False, lim=400)
    if not isinstance(fids, list) or len(fids) > 50:
        raise _e("invalid_request")
    if not all(type(x) is int and 1 <= x < 2**63 for x in fids):
        raise _e("invalid_request")
    inm, ilbl = _draft_issuer(d, ik)
    with d.store.write() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, s, a.id, "write")
        entitled = iq_chat._read_entitled_issuers(d, a.id)
        if entitled is not None and ik not in entitled:
            raise iq_chat._revoked_issuer()
        req = rh.DraftRequest(s, a.id, ik, inm, p, fids, ilbl, qr)
        out = rh.create_or_reopen_draft(db, req, now=d.clock())
    return _r(201 if out.created else 200, _draft_dict(out.draft))


def _comparison_request(
    raw: bytes | None,
) -> tuple[cohort_compare.CohortTarget, tuple[cohort_compare.CohortObservation, ...]]:
    if raw is None:
        raise _e("invalid_request")
    try:
        data = json.loads(raw, parse_float=Decimal, parse_constant=Decimal)
        if not isinstance(data, dict):
            raise TypeError
        target, observations = data.get("target"), data.get("observations")
        if (
            not isinstance(target, dict)
            or not isinstance(observations, list)
            or not all(isinstance(row, dict) for row in observations)
        ):
            raise TypeError
        return cohort_compare.target_from_mapping(target), tuple(
            cohort_compare.observation_from_mapping(row) for row in observations
        )
    except (ValueError, TypeError, RecursionError, DecimalException) as error:
        raise _e("invalid_request") from error


def _canonical_comparison(
    d: Deps, a: Account, raw: bytes | None
) -> tuple[dict[str, Any], dict[str, TopicPick]]:
    target, observations = _comparison_request(raw)
    groups = _cohort_groups(d)
    entitled = iq_chat._read_entitled_issuers(d, a.id)
    topics = tuple(dict.fromkeys(row.issuer_id for row in observations))
    keys = {topic: _cohort_topic(topic, groups, entitled, d.signal_root) for topic in topics}
    members = frozenset(keys.values())
    if len(members) != len(keys) or len(members) < 2:
        raise _e("invalid_request")
    instruments = {
        _cohort_topic(key, groups, entitled, d.signal_root): value
        for key, value in target.expected_instruments.items()
    }
    if not instruments.keys() <= members or len(instruments) != len(target.expected_instruments):
        raise _e("invalid_request")
    target = replace(
        target,
        subject_issuer_id=_cohort_topic(target.subject_issuer_id, groups, entitled, d.signal_root),
        expected_instruments=instruments,
    )
    rows = []
    for row in observations:
        key = keys[row.issuer_id]
        rows.append(replace(row, issuer_id=key, issuer_name=groups[key].name or row.issuer_name))
    comparison = compare_cohort_observations(target, rows, entitled_issuers=members)
    return comparison.to_payload() | {"cohortMembers": sorted(members)}, _cohort_picks(
        d, a, sorted(members)
    )


def _comparison_run_sources(
    d: Deps, session: chat.Session, pins: Mapping[str, chat.Pin]
) -> dict[str, dict[str, Any]]:
    """Use the same run metadata as readiness for shared drift tracking."""

    def read(
        library: sqlite3.Connection, refs: tuple[inputs.RunRef, ...]
    ) -> dict[str, dict[str, Any]]:
        sources = {}
        for key, pin in pins.items():
            ref = _pinned_ref(refs, key, pin.run, private=True)
            if ref is None or (ref.digest, ref.label) != (pin.digest, pin.label):
                raise _cohort_unavailable()
            snapshot = readiness._snapshot(iq_tools_s2._run_evidence(library, ref), ())
            del snapshot["files"]
            sources[key] = snapshot
        return sources

    sources = iq_tools_s2.evidence_snapshot(_evidence_deps(d), session, read)
    if sources is None:
        raise _cohort_unavailable()
    return sources


def _post_compare(d: Deps, a: Account, sid: str, raw: bytes | None) -> http_base.Reply:
    with d.store.write() as db, _iq_errors():
        iq_chat._require_connector_access(db, d, sid, a.id, "write")
        session = chat.session(db, sid)
        payload, picks = _canonical_comparison(d, a, raw)
        refs = {pin.key: pin for _, pins, _ in picks.values() for pin in pins}
        sources = {
            key: {"folder": pin.run, "digest": pin.digest, "label": pin.label}
            for key, pin in refs.items()
        }
        source_pins = [
            {"issuerKey": key, **sources.get(key, {})} for key in payload["cohortMembers"]
        ]
        label: chat.Label = session.label
        if label == "public" and any(
            private or any(pin.label != "public" for pin in pins)
            for _, pins, private in picks.values()
        ):
            raise _e("label_would_rise")
        if cohort_compare.contains_desk_fields(source_pins):
            raise _e("invalid_request")
        run_sources = _comparison_run_sources(d, session, refs)
        rid = typed_results.record_result(
            db,
            typed_results.ResultInput(sid, "comparison", payload, source_pins, label=label),
            edges=chains._source_edges(sid, "comparison", run_sources),
            now=d.clock(),
        )
    d.waiters.bump(sid)
    return _r(201, {"resultId": rid, "resultVersion": 1, "comparison": payload})


def comparison_access(d: Deps, actor_id: int) -> note_assembly.ComparisonAccess:
    return note_assembly.ComparisonAccess(
        iq_chat._read_entitled_issuers(d, actor_id), iq_chat._admitted_issuers(d)
    )


def _result_rows(db: sqlite3.Connection, sid: str, rid: str | None) -> list[sqlite3.Row]:
    if not has_typed_result_tables(db):
        return []
    if rid is not None:
        return db.execute(
            "SELECT * FROM typed_results WHERE session_id=? AND id=?", (sid, rid)
        ).fetchall()
    return db.execute(
        "SELECT * FROM typed_results WHERE session_id=? AND kind='comparison' "
        "ORDER BY created_at, id",
        (sid,),
    ).fetchall()


def _get_results(
    d: Deps, a: Account, sid: str, rid: str | None, *, export: bool = False
) -> http_base.Reply:
    completed_only = export or rid is None
    access = comparison_access(d, a.id)
    results = []
    with d.store.read() as db:
        iq_chat._require_connector_access(db, d, sid, a.id, "export" if export else "read")
        rows = _result_rows(db, sid, rid)
        if rows and (access.entitled is not None or not completed_only):
            view = access.view(db, sid)
            for row in rows:
                result = access.project(db, row, view)
                completed = note_assembly.is_completed_comparison(result)
                if completed and cohort_compare.contains_desk_fields(
                    (result["payload"], result["sourcePins"])
                ):
                    continue
                if result and (completed or not completed_only):
                    results.append(result)
    if rid is None:
        return _r(200, {"results": results})
    return _r(200, results[0]) if results else _cohort_unavailable()


def _route(method: str, sub: str) -> tuple[str, Any]:
    if method == "GET" and (m := _RESULT_RX.fullmatch(sub)):
        rid, export = m[2], bool(m[3])
        return m[1], lambda _h, d, a, s, _r: _get_results(d, a, s, rid, export=export)
    if method == "POST" and (m := _CONT_RX.fullmatch(sub)):
        return m[1], lambda h, d, a, s, r, cid=m[2]: _post_continue(h, d, a, (s, cid), r)
    if method == "POST" and (m := _ATTACH_RX.fullmatch(sub)):
        return m[1], lambda _h, d, a, s, r, did=m[2]: _drafts_ep(d, a, s, r, did)
    if m := _LEAF_RX.fullmatch(sub):
        table: dict[tuple[str, str], Any] = {
            ("POST", "compare"): lambda _h, d, a, s, r: _post_compare(d, a, s, r),
            ("POST", "evidence-check"): lambda _h, d, a, s, r: _post_ev(d, a, s, r),
            ("POST", "view-first"): lambda _h, d, a, s, r: _post_view_first(d, a, s, r),
            ("POST", "chains/plan"): lambda _h, d, a, s, r: _chains_ep(d, a, s, r, "PLAN"),
            ("GET", "chains"): lambda _h, d, a, s, _r: _chains_ep(d, a, s, None, "GET"),
            ("POST", "chains"): lambda _h, d, a, s, r: _chains_ep(d, a, s, r, "POST"),
            ("GET", "run-drafts"): lambda _h, d, a, s, _r: _drafts_ep(d, a, s, None, ""),
            ("POST", "run-drafts"): lambda _h, d, a, s, r: _drafts_ep(d, a, s, r, None),
        }
        if (fn := table.get((method, m[2]))) is not None:
            return m[1], fn
    raise _e("not_found")


def _require_owned_session(deps: Deps, acct: Account, sid: str) -> None:
    if not _SID_RX.fullmatch(sid) or not iq_chat.may_open_iq(acct):
        raise _e("not_found")
    with deps.store.read() as db, _iq_errors():
        if chat.session(db, sid).owner_id != acct.id or not forks.is_offered(db, sid):
            raise LookupError


def _get_draft(deps: Deps, acct: Account, sub: str, method: str) -> http_base.Reply:
    if not iq_chat.may_open_iq(acct):
        raise _e("forbidden")
    if method != "GET":
        raise iq._method_not_allowed("GET")
    draft = _DRAFT_GET_RX.fullmatch(sub)
    if draft is None or not _SID_RX.fullmatch(draft[1]):
        raise _e("not_found")
    query = (
        "SELECT d.id, d.session_id, d.issuer_key, d.issuer_name, d.purpose, d.label, d.state, "
        "s.label AS session_label "
        "FROM iq_run_drafts d JOIN sessions s ON s.id = d.session_id "
        "WHERE d.id = ? AND d.owner_id = ? AND s.owner_id = ? AND s.state = 'open' "
        "AND d.state IN ('draft', 'queued')"
    )
    with deps.store.read() as db:
        row = db.execute(query, (draft[1], acct.id, acct.id)).fetchone()
        if row is None or not forks.is_offered(db, row["session_id"]):
            raise _e("not_found")
        iq_chat._require_connector_access(db, deps, row["session_id"], acct.id)
        entitled = iq_chat._read_entitled_issuers(deps, acct.id)
        if entitled is not None and row["issuer_key"] not in entitled:
            raise _e("not_found")
        return _r(
            200,
            {
                "id": row["id"],
                "issuerKey": row["issuer_key"],
                "issuerName": row["issuer_name"],
                "purpose": row["purpose"],
                "label": (
                    "private"
                    if row["session_label"] != "public" or row["label"] != "public"
                    else "public"
                ),
                "state": row["state"],
            },
        )


def reply(
    h: http_base.Handler, url: SplitResult, deps: Deps | iq.Off | None, acct: Account | None
) -> http_base.Reply | None:
    """Route IQ Slice 2 requests; return ``None`` outside Slice 2 paths."""
    if deps is None or not is_v2_path(url.path):
        return None
    if acct is None or acct.disabled:
        raise _e("unauthorized")
    if isinstance(deps, iq.Off):
        b = iq._refusal("iq_unavailable")
        return _r(409, b | {"reason": deps.reason} if acct.profile_type == "admin" else b)
    sub, method = url.path.removeprefix(iq.PREFIX), h.command
    if _is_draft_path(sub):
        return _get_draft(deps, acct, sub, method)
    if (method, sub) in {("GET", "/skills"), ("GET", "/topics")}:
        if not iq_chat.may_open_iq(acct):
            raise _e("forbidden")
        return _get_skills(url, deps) if sub == "/skills" else _get_topics(url, deps, acct)
    sid, fn = _route(method, sub)
    try:
        _require_owned_session(deps, acct, sid)
        return cast("http_base.Reply", fn(h, deps, acct, sid, iq_chat._read_write_body(h)))
    except http_base.Reply as error:
        if error.status == 404 and (_RESULT_RX.fullmatch(sub) or sub.endswith("/compare")):
            raise _cohort_unavailable() from None
        raise
