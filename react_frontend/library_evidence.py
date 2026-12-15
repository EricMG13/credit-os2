"""Cross-issuer Evidence Hub reply builder (strict Evidence-only surface)."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from contextlib import closing
from datetime import date
from typing import Any, TypeGuard
from urllib.parse import SplitResult, parse_qsl, quote

from deploy_workflow import credit_os_chips as native
from deploy_workflow import http_base
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.evidence import file_type
from deploy_workflow.inbox.layout import Layout

from . import admission
from .coverage_engine.authz import Principal
from .library import catalogue_by_folder, check_principal

EVIDENCE_PATH = "/connected/library/evidence"
_NO_STORE = {"Cache-Control": "no-store"}
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_REPORT_FOLDER = re.compile(r"[\w. -]+")
_PARAM_KEYS = {"q", "issuer", "issuerKey", "documentType", "source", "runFolder", "limit", "offset"}
_PARAMS = frozenset(_PARAM_KEYS)


def _valid_folder(folder: object) -> TypeGuard[str]:
    if not isinstance(folder, str) or folder in {".", ".."}:
        return False
    return _REPORT_FOLDER.fullmatch(folder) is not None


def _bounded_int(raw: str | None, default: int, lo: int, hi: int, label: str) -> int:
    if raw is None:
        return default
    if not raw.isascii() or not raw.isdecimal() or not lo <= (val := int(raw)) <= hi:
        raise ValueError(f"Invalid {label} parameter.")
    return val


def _parse_evidence_params(url: SplitResult) -> dict[str, Any]:
    if url.fragment or _BAD_ESCAPE.search(url.query):
        raise ValueError("Invalid evidence query parameters.")
    try:
        pairs = parse_qsl(url.query, True, True, errors="strict", max_num_fields=len(_PARAMS))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("Malformed evidence query parameters.") from None
    params = dict(pairs)
    bad = len(params) != len(pairs) or (params.keys() - _PARAMS)
    if bad or any(not v.isprintable() for v in params.values()):
        raise ValueError("Invalid evidence query parameter.")
    if len(params.get("q", "")) > 200:
        raise ValueError("Search query exceeds maximum length.")
    if (fld := params.get("runFolder")) and not _valid_folder(fld):
        raise ValueError("Invalid runFolder parameter.")
    lim = _bounded_int(params.get("limit"), 200, 1, 500, "limit")
    off = _bounded_int(params.get("offset"), 0, 0, 100_000, "offset")
    return {**params, "limit": lim, "offset": off}


def _doc_row(
    item: Mapping[str, Any], group: str, info: tuple[str, str, Any, str, str]
) -> dict[str, Any] | None:
    ikey, iname, as_of, fld, url = info
    name = item.get("name")
    if not isinstance(name, str) or name in {".", ".."} or not native.is_file_name(name):
        return None
    origin = item.get("origin")
    prov = origin.get("provider") if isinstance(origin, Mapping) else None
    raw_dt, sha = item.get("documentDate"), item.get("sha256")
    dt = raw_dt.strip() if isinstance(raw_dt, str) and raw_dt.strip() else None
    src = prov.strip() if isinstance(prov, str) and prov.strip() else "Uploaded"
    dtype = str(item.get("type") or file_type(name) or "unknown")
    read_by = [m for m in (item.get("readBy") or ()) if isinstance(m, str)]
    row: dict[str, Any] = {"date": dt, "documentName": name, "issuerKey": ikey, "issuerName": iname}
    row |= {"documentType": dtype, "runAsOf": as_of, "runFolder": fld, "source": src}
    row |= {"usage": "used" if group == "sources" else group, "readBy": read_by, "evidenceUrl": url}
    return {**row, "sha256": sha} if isinstance(sha, str) and len(sha) == 64 else row


def _sort_key(r: Mapping[str, Any]) -> tuple[int, str, str, str]:
    s = str(r["runAsOf"] or "")
    try:
        parsed = date.fromisoformat(s)
    except ValueError:
        dt = 0
    else:
        dt = -int(s.replace("-", "")) if parsed.isoformat() == s else 0
    return (dt, r["issuerName"].casefold(), r["documentName"].casefold(), r["runFolder"])


def _collect_documents(visible: Mapping[str, Any]) -> list[dict[str, Any]]:
    by_fld, seen, rows = catalogue_by_folder(visible), set(), []
    runs = visible.get("workspace", {}).get("runs", {})
    for rec in reversed(list(runs.values())):
        fld, ev = rec.get("folder"), rec.get("evidence")
        if not _valid_folder(fld) or fld in seen or not isinstance(ev, Mapping):
            continue
        seen.add(fld)
        ent, ikey = by_fld.get(fld, {}), str(rec.get("issuerKey") or fld)
        iname = str(ent.get("name") or rec.get("issuerName") or rec.get("issuer") or ikey)
        url = f"/report/{quote(fld, safe='')}#evidence"
        info = (ikey, iname, ent.get("date") or rec.get("asOf") or None, fld, url)
        for grp in ("sources", "unused", "unrecorded"):
            for item in ev.get(grp) or ():
                if isinstance(item, Mapping) and (row := _doc_row(item, grp, info)):
                    rows.append(row)
    rows.sort(key=_sort_key)
    return rows


def _matches_evidence(row: Mapping[str, Any], params: Mapping[str, Any]) -> bool:
    iss = params.get("issuer", "").strip()
    if iss and row["issuerKey"] != iss and row["issuerName"].casefold() != iss.casefold():
        return False
    for k in ("issuerKey", "runFolder"):
        if (v := params.get(k, "").strip()) and row[k] != v:
            return False
    for k in ("documentType", "source"):
        if (v := params.get(k, "").strip().casefold()) and row[k].casefold() != v:
            return False
    q = params.get("q", "").strip().casefold()
    fields = ("documentName", "issuerName", "issuerKey", "documentType", "source", "runFolder")
    return not q or any(q in str(row[f]).casefold() for f in fields)


def _legacy_evidence(
    visible: Mapping[str, Any] | None, params: Mapping[str, Any]
) -> dict[str, Any]:
    docs = [] if visible is None else _collect_documents(visible)
    pairs = sorted(
        {(d["issuerKey"], d["issuerName"]) for d in docs}, key=lambda p: (p[1].casefold(), *p)
    )
    facets = {
        "documentTypes": sorted({d["documentType"] for d in docs}),
        "sources": sorted({d["source"] for d in docs}),
        "issuers": [{"issuerKey": k, "issuerName": n} for k, n in pairs],
    }
    filtered = [doc for doc in docs if _matches_evidence(doc, params)]
    off, lim = params["offset"], params["limit"]
    return {"documents": filtered[off : off + lim], "totalCount": len(filtered), "facets": facets}


def _evidence_response(
    url: SplitResult, principal: Principal, query: Callable[[dict[str, Any]], dict[str, Any]]
) -> http_base.Reply:
    check_principal(principal)
    try:
        params = _parse_evidence_params(url)
    except ValueError as err:
        return http_base.Reply(400, {"error": "invalid_request", "message": str(err)}, _NO_STORE)
    return http_base.Reply(200, query(params), _NO_STORE)


def evidence_reply(
    visible: Mapping[str, Any] | None, url: SplitResult, principal: Principal
) -> http_base.Reply:
    """Serve the cross-issuer Evidence Hub listing from an admitted snapshot."""
    return _evidence_response(url, principal, lambda params: _legacy_evidence(visible, params))


def _layout_evidence(layout: Layout, params: dict[str, Any]) -> dict[str, Any]:
    if not admission.has_library_db(layout):
        snapshot = admission.published(layout)
        visible = None if snapshot is None else admission.admitted(snapshot, layout)
        return _legacy_evidence(visible, params)
    flt = admission.admitted_filter(layout)
    if flt.state_blocked:
        return _legacy_evidence(None, params)
    with closing(admission.open_library_ro(layout)) as db:
        return library_store.query_evidence(
            db,
            q=params.get("q", ""),
            issuer=params.get("issuer", ""),
            issuer_key=params.get("issuerKey", ""),
            document_type=params.get("documentType", ""),
            source=params.get("source", ""),
            run_folder=params.get("runFolder", ""),
            limit=params["limit"],
            offset=params["offset"],
            exclude_folders=flt.unfinished,
            exclude_unreadable_stems=flt.unreadable_stems,
        )


def evidence_reply_for_layout(
    layout: Layout, url: SplitResult, principal: Principal
) -> http_base.Reply:
    """Query admitted Evidence Hub documents in the local publication."""
    return _evidence_response(url, principal, lambda params: _layout_evidence(layout, params))
