"""Authenticated host projections and capabilities for IQ selections."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import timedelta
from functools import cached_property
from hashlib import sha256
from typing import Literal, NamedTuple

from deploy_workflow import http_base
from deploy_workflow.accounts import screens
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.store import StoreError as AccountsError
from deploy_workflow.accounts.watchlists import desk_fields, origin_cause, revision_token
from deploy_workflow.iq import chat, holds, turn_prepare
from deploy_workflow.iq.selections import (
    _OPTIONAL_CONTEXT,
    _REQUIRED_CONTEXT,
    Choice,
    Payload,
    RefreshedView,
    SelectionError,
    SelectionSource,
    SelectionStore,
    new_selection_ref,
)
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.host_private import (
    iq_workspace_flags,
    open_host_private,
    parse_iq_expiry,
)
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog

from . import iq, iq_chat, iq_tools, iq_topics
from .coverage_engine.authz import AuthzDenied, Principal
from .coverage_engine.query_engine import MAX_PAGE_LIMIT, QueryError, _field
from .coverage_engine.service import CoverageService
from .coverage_engine.snapshot_store import SnapshotExpired

ROUTES = (
    "/workspace-flags",
    "/starters",
    "/starters/activate",
    "/starters/discard",
    "/selections/resolve",
    "/selections/refresh",
    "/selections/create",
    "/selections/chooser",
    "/selections/return",
)
_LIMIT = 25
_SCREEN_ID = re.compile(r"[a-f0-9]{32}", re.ASCII)
_CONTEXT = set(_REQUIRED_CONTEXT + _OPTIONAL_CONTEXT) - {"termsDescription"}
_SOURCE_FIELDS = {"operationId", "sourceRef", "memberChoices", "expectedSourceRevision"}
_CREATE_FIELDS = _SOURCE_FIELDS | {"subjectIssuerId", "returnContext", "continuesRef"} | _CONTEXT
LOST_STARTER = "Choose a different starting point"
_REF = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
_DESK = re.compile(
    r"\b(?:peer[ _]+3y[ _]+dm|peer[ _]+basis|dm[ _]+vs[ _]+peer|rv[ _]+signal)\b", re.IGNORECASE
)
_UNAVAILABLE = (StoreError, OSError, sqlite3.Error, AccountsError)


def _error(code: str, message: str | None = None) -> http_base.Reply:
    reply = iq_chat._error(code)
    if message is not None:
        reply.body["message"] = message
    return reply


def _string(body: Payload, key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise SelectionError("invalid_request")
    return value


def _ref(value: object) -> str:
    if not isinstance(value, str) or not _REF.fullmatch(value):
        raise SelectionError("not_found")
    return value


@contextmanager
def _host(deps: iq_chat.Deps) -> Iterator[sqlite3.Connection]:
    if deps.host_private_dir is None:
        raise AuthorityUnavailableError("The library cannot be read right now.")
    with closing(
        open_host_private(deps.host_private_dir, shared_root=deps.tools.layout.root)
    ) as db:
        yield db


def _flags_payload(preview: bool, send: bool, writes: bool) -> Payload:
    return {
        "workspacePreview": preview,
        "previewSendEnabled": send,
        "selectionWritesEnabled": writes,
        "activeModel": {
            "id": holds.DEFAULT_MODEL,
            "label": "Luna · Extra high",
            "vendor": "OpenAI",
            "family": "GPT-6 Luna",
            "route": "via Copilot",
            "thinking": "Extra high",
        },
        "catalogAlternatives": [
            {
                "id": model,
                "label": model.removeprefix("copilot-").replace("-", " ").title(),
                "vendor": "OpenAI" if "-sol-" in model else "Anthropic",
                "route": "via Copilot",
                "disabledReason": "Admin approval required",
            }
            for model in holds.MODELS
            if model != holds.DEFAULT_MODEL
        ],
    }


def _flags(db: sqlite3.Connection, actor: int) -> Payload:
    return _flags_payload(*iq_workspace_flags(db, actor))


class Projection:
    def __init__(self, db: sqlite3.Connection, deps: iq_chat.Deps, account: Account) -> None:
        self.deps, self.account = deps, account
        self.actor = account.id
        self.auth = read_authority(outside=iq_tools.authority_outside(deps.tools))
        lib = iq._library(deps.tools.layout)
        if lib.status != "ready":
            raise AuthorityUnavailableError("The library cannot be read right now.")
        self.runs = lib.runs
        self.issuers = iq_topics.entitled_issuers(self.runs, self.actor, self.auth)
        self.store = SelectionStore(db, self.auth, self.name)

    @cached_property
    def instruments(self) -> dict[str, dict[str, str]]:
        found: dict[str, dict[str, str]] = {}
        if self.deps.shared_catalog_dir is not None:
            with closing(
                open_shared_catalog(self.deps.shared_catalog_dir, read_only=True)
            ) as catalog:
                for issuer, figi, name in catalog.execute(
                    "SELECT issuer_id, figi, coalesce(isin, ticker, figi) FROM instrument_figi_map"
                ):
                    found.setdefault(f"id:{issuer}", {})[figi] = name
        return found

    def name(self, _actor: int, key: str, instruments: tuple[str, ...]) -> str | None:
        key = self.key(key)
        issuer = self.issuers.get(key)
        if not key.startswith("id:") or issuer is None:
            return None
        if not instruments:
            return issuer.name
        known = self.instruments.get(key, {})
        return issuer.name if all(i in known for i in instruments) else None

    def key(self, issuer: str) -> str:
        return issuer if issuer in self.issuers else f"id:{issuer}"

    def handle(self, ref: object, kind: str) -> tuple[Payload, str]:
        row = self.store.db.execute(
            "SELECT payload, expires_at FROM iq_starter_handles"
            " WHERE handle = ? AND actor = ? AND generation = ?",
            (_ref(ref), self.actor, self.auth.generation),
        ).fetchone()
        expiry = parse_iq_expiry(row[1]) if row else None
        if expiry is None or self.auth.now >= expiry:
            raise SelectionError("not_found")
        data: Payload = json.loads(row[0])
        if data["kind"] != kind:
            raise SelectionError("not_found")
        return data, row[1]

    def issue(self, data: Payload) -> str:
        ref = new_selection_ref()
        expiry = (self.auth.now + timedelta(hours=1)).isoformat()
        self.store.db.execute(
            "INSERT INTO iq_starter_handles VALUES (?, ?, ?, ?, ?)",
            (ref, self.actor, self.auth.generation, expiry, json.dumps(data)),
        )
        return ref


def _search_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _chooser_entries(p: Projection, query: str) -> tuple[list[Payload], bool]:
    names = {key: _search_text(i.name) for key, i in p.issuers.items() if key.startswith("id:")}
    counts = Counter(names.values())
    matches = [
        key
        for key in sorted(names, key=lambda issuer: issuer.removeprefix("id:").encode())
        if names[key].startswith(query) or _search_text(key.removeprefix("id:")).startswith(query)
    ]
    entries = []
    for key in matches[:_LIMIT]:
        wire_id = key.removeprefix("id:")
        instruments = p.instruments.get(key, {})
        entry = {
            "issuerId": wire_id,
            "displayName": p.issuers[key].name,
            "instruments": [
                {"instrumentId": item, "displayName": instruments[item]}
                for item in sorted(instruments, key=str.encode)
            ],
        }
        if counts[names[key]] > 1:
            entry["distinguisher"] = wire_id
        entries.append(entry)
    return entries, len(matches) > _LIMIT


def _chooser(p: Projection, body: Payload) -> Payload:
    query = body.get("query")
    if body.keys() - {"query", "chooserRef"} or not isinstance(query, str):
        raise SelectionError("invalid_request")
    if len(query) > 200 or "\0" in query:
        raise SelectionError("invalid_request")
    entries, more = _chooser_entries(p, _search_text(query))
    p.store.purge()
    with p.store._transaction():
        if "chooserRef" in body:
            ref = _ref(body["chooserRef"])
            data, expires = p.handle(ref, "chooser")
        else:
            ref = p.issue({"kind": "chooser"})
            _, expires = p.handle(ref, "chooser")
            operation = p.store._issue_capability(p.actor, "create", ref)
            data = {"kind": "chooser", "operationId": operation, "offered": {}}
        for entry in entries:
            ids = [instrument["instrumentId"] for instrument in entry["instruments"]]
            prior = data["offered"].get(entry["issuerId"], [])
            data["offered"][entry["issuerId"]] = sorted(set(prior).union(ids))
        p.store.db.execute(
            "UPDATE iq_starter_handles SET payload = ? WHERE handle = ?", (json.dumps(data), ref)
        )
    return {
        "chooserRef": ref,
        "expiresAt": expires,
        "operationId": data["operationId"],
        "entries": entries,
        "more": more,
    }


class CoverageViews(NamedTuple):
    screens: screens.Store | None
    coverage: CoverageService | None
    principal: Principal


def _view_rows(service: CoverageService, principal: Principal, spec: Payload) -> Iterator[Payload]:
    request = spec | {"page": {"offset": 0, "limit": MAX_PAGE_LIMIT}}
    while True:
        result = service.query(principal, request)
        page = result["data"]["rows"]
        yield from page
        request["page"]["offset"] += len(page)
        if not page or request["page"]["offset"] >= result["data"]["totalCount"]:
            return
        request["snapshotRevision"] = result["snapshotRevision"]


def _saved_view(p: Projection, views: CoverageViews, source: str) -> tuple[Payload, str]:
    store, service = views.screens, views.coverage
    if store is None or service is None:
        raise SelectionError("library_unavailable")
    try:
        with store._db() as db:
            row = store._visible(db, p.actor, source)
            if not store._may_see(row, p.actor):
                raise SelectionError("not_found")
            screen = screens._public(row, p.actor, schema=2)
            token = revision_token(row, p.auth.generation)
            origin = origin_cause(row, desk=desk_fields(screen))
        return _project_view(p, views.principal, service, screen, (token, origin))
    except (screens.Missing, screens.Forbidden, AuthzDenied):
        raise SelectionError("not_found") from None
    except (screens.AccessUnavailable, screens.ScreenError, QueryError, SnapshotExpired):
        raise SelectionError("library_unavailable") from None


def _project_view(
    p: Projection,
    principal: Principal,
    service: CoverageService,
    screen: Payload,
    identity: tuple[str, str],
) -> tuple[Payload, str]:
    token, origin = identity
    scope = screen["scope"]
    filters = screen["filter"]
    spec = {key: screen[key] for key in ("scope", "recommendationReference", "sort", "filter")}
    if screen["period"]["mode"] == "group":
        spec["periodKey"] = screen["period"]["groupId"]
    if screen["subView"] == "instruments":
        spec["mode"] = "instruments"
    view = {
        "originatingRoute": "/coverage",
        "screenId": screen["id"],
        "screenRevision": token,
        "viewLabel": screen["name"],
        "filters": filters.get("children", []) if filters["op"] == "and" else [filters],
        "labels": [],
        "sort": screen["sort"],
        "columns": screen["columns"],
    }
    if scope["kind"] == "watchlist":
        list_id = scope["watchlistId"]
        own_list, list_origin = _view_list(p, list_id)
        view.update(listId=list_id, listRevision=own_list)
        if list_origin != "independent":
            origin = list_origin
    revisions = {}
    for row in _view_rows(service, principal, spec):
        key = row.get("issuerKey") or row["key"]
        if (p.actor, key.removeprefix("id:")) not in p.auth.revoked_grants:
            instrument = row.get("figi") if spec.get("mode") == "instruments" else None
            cells = [_field(row, field, spec.get("periodKey")) for field in screen["columns"]]
            revisions[row["key"]] = [key, instrument, _view_revision([row.get("runFolder"), cells])]
    view.update(rowOrder=list(revisions), rowRevisions=revisions)
    return view, origin


def _view_list(p: Projection, list_id: str) -> tuple[str, str]:
    with p.deps.tools.watchlists._db() as db:
        row = db.execute(
            "SELECT * FROM watchlists WHERE id = ? AND (owner = ? OR shared = 1)",
            (list_id, p.actor),
        ).fetchone()
        if row is None:
            raise SelectionError("not_found")
        return revision_token(row, p.auth.generation), origin_cause(row, desk=False)


def _view_revision(view: object) -> str:
    return sha256(json.dumps(view, sort_keys=True, default=str).encode()).hexdigest()


def _available_instruments(view: Payload) -> dict[str, set[str]]:
    available: dict[str, set[str]] = {}
    for key, instrument, _ in view["rowRevisions"].values():
        instruments = available.setdefault(key, set())
        if instrument:
            instruments.add(instrument)
    return available


def _member_available(
    p: Projection, available: dict[str, set[str]], issuer: str, instruments: tuple[str, ...]
) -> Choice | None:
    key = p.key(issuer)
    if (
        not key.startswith("id:")
        or key not in available
        or (available[key] and not set(instruments) <= available[key])
    ):
        return None
    return key.removeprefix("id:"), instruments


def _current_view(p: Projection, views: CoverageViews, saved: Payload) -> RefreshedView:
    original = saved["returnView"]
    if original is None:
        return RefreshedView(saved["view"], None)
    if "listId" in original:
        _view_list(p, original["listId"])
    current, cause = _saved_view(p, views, original["screenId"])
    origin_state: Literal["neutral", "derived"] = "neutral" if cause == "independent" else "derived"
    available = _available_instruments(current)
    members_present = all(
        _member_available(p, available, member["issuerId"], tuple(member["instrumentIds"]))
        is not None
        for member in saved["members"]
    )
    prior = {
        key: row
        for key, row in original["rowRevisions"].items()
        if (p.actor, row[0].removeprefix("id:")) not in p.auth.revoked_grants
    }
    old_rows = [row for row in original["rowOrder"] if row in prior]
    fields = ("screenRevision", "listRevision")
    is_view = saved.get("sourceKind") == "view"
    neutral_view = is_view and (saved.get("originBinding") or {}).get("originState") == "neutral"
    same = (
        (not neutral_view or (origin_state == "neutral" and members_present))
        and all(original.get(key) == current.get(key) for key in fields)
        and old_rows == current["rowOrder"]
        and prior == current["rowRevisions"]
    )
    origin: tuple[Literal["neutral", "derived"], str] | None = None
    source_rev: str | None = None
    present = True
    if is_view:
        origin = (origin_state, cause)
        source_rev = current["screenRevision"]
        present = members_present
    return RefreshedView(
        saved["view"] if same else _view_revision(current),
        original if same else current,
        origin=origin,
        source_revision=source_rev,
        members_present=present,
    )


def _return_context(body: Payload) -> Payload:
    context = body.get("returnContext")
    routes = ("/coverage", "/coverage/")
    fields = {"originatingRoute", "focusColumn", "focusTarget", "scrollPosition"}
    if (
        not isinstance(context, dict)
        or context.keys() - fields
        or context.get("originatingRoute") not in routes
    ):
        raise SelectionError("invalid_request")
    scroll = context.get("scrollPosition", {"anchorRowKey": None, "anchorOffsetPx": 0})
    if not isinstance(scroll, dict) or set(scroll) != {"anchorRowKey", "anchorOffsetPx"}:
        raise SelectionError("invalid_request")
    row, offset = scroll["anchorRowKey"], scroll["anchorOffsetPx"]
    if (row is not None and not isinstance(row, str)) or (
        type(offset) not in (int, float) or not -(2**53) <= offset <= 2**53
    ):
        raise SelectionError("invalid_request")
    focus = context.get("focusTarget")
    clean_focus = None
    if "focusTarget" in context:
        if not isinstance(focus, dict) or focus.keys() != {"role", "rowId"}:
            raise SelectionError("invalid_request")
        clean_focus = {key: _string(focus, key) for key in ("role", "rowId")}
    position: Payload = {
        "focusTarget": clean_focus,
        "scrollPosition": {"anchorRowKey": row, "anchorOffsetPx": offset},
    }
    if "focusColumn" in context:
        position["focusColumn"] = _string(context, "focusColumn")
    return position


def _next_row(order: list[str], kept: set[str], row: str | None) -> str | None:
    start = order.index(row) if row is not None and row in order else 0
    return next(
        (key for key in order[start:] if key in kept),
        next((key for key in order if key in kept), None),
    )


def _return_projection(view: Payload, rows: list[str]) -> Payload:
    order, kept = view["rowOrder"], set(rows)
    scroll = view.get("scrollPosition", {})
    anchor = scroll.get("anchorRowKey")
    chosen = _next_row(order, kept, anchor)
    focus = view.get("focusTarget")
    focused = _next_row(order, kept, focus["rowId"]) if focus else None
    host_fields = {"screenRevision", "listRevision", "rowRevisions", "viewLabel"}
    return {key: val for key, val in view.items() if key not in host_fields} | {
        "rowOrder": rows,
        "rankByRow": {key: i for i, key in enumerate(rows, 1)},
        "selectedRows": [key for key in view.get("selectedRows", ()) if key in kept],
        "focusTarget": {**focus, "rowId": focused} if focus and focused else None,
        "scrollPosition": {
            "anchorRowKey": chosen,
            "anchorOffsetPx": (
                scroll.get("anchorOffsetPx", 0) if chosen is not None and chosen == anchor else 0
            ),
        },
    }


def _chooser_source(
    p: Projection, views: CoverageViews, body: Payload, context: dict[str, str], source: str
) -> SelectionSource:
    if not body.get("memberChoices") or {"returnContext", "expectedSourceRevision"} & body.keys():
        raise SelectionError("invalid_request")
    offered = p.handle(source, "chooser")[0]["offered"]
    original, pinned, view = None, None, source
    if "continuesRef" in body:
        saved, _ = p.store._read(p.actor, _ref(body["continuesRef"]))
        p.store._display(p.actor, saved["members"], "not_found")
        original, pinned = saved["returnView"], saved["view"]
        view = _current_view(p, views, saved).revision

    def identify(issuer: str, instruments: tuple[str, ...]) -> Choice | None:
        key = p.key(issuer)
        wire_id = key.removeprefix("id:")
        if (
            key.startswith("id:")
            and wire_id in offered
            and set(instruments) <= set(offered[wire_id])
        ):
            return wire_id, instruments
        return None

    return SelectionSource(
        view,
        context,
        identify,
        ("chooser", source, None),
        ("neutral", "independent"),
        return_view=original,
        pinned_view_revision=pinned,
    )


def _screen_source(
    p: Projection, views: CoverageViews, body: Payload, context: dict[str, str], source: str
) -> SelectionSource:
    view, cause = _saved_view(p, views, source)
    expected = _string(body, "expectedSourceRevision")
    if expected != view["screenRevision"]:
        raise SelectionError("revision_conflict")
    available = _available_instruments(view)

    def identify(issuer: str, instruments: tuple[str, ...]) -> Choice | None:
        return _member_available(p, available, issuer, instruments)

    selected = {
        p.key(choice["issuerId"]): choice["instrumentIds"] for choice in body["memberChoices"]
    }
    view["selectedRows"] = [
        row
        for row, (key, instrument, _) in view["rowRevisions"].items()
        if key in selected and (instrument is None or instrument in selected[key])
    ]
    view.update(_return_context(body))
    if not context and body.get("metric"):
        cause = "displayed_desk_field"
    origin: Literal["neutral", "derived"] = "neutral" if cause == "independent" else "derived"
    return SelectionSource(
        _view_revision(view),
        context,
        identify,
        ("view", source, expected),
        (origin, cause),
        return_view=view,
    )


def _create(p: Projection, views: CoverageViews, body: Payload) -> Payload:
    if body.keys() - _CREATE_FIELDS:
        raise SelectionError("invalid_request")
    source = _string(body, "sourceRef")
    context = {key: _string(body, key) for key in _CONTEXT if key in body}
    desk = desk_fields({"field": context.get("metric")})
    is_screen = _SCREEN_ID.fullmatch(source) is not None
    if is_screen and "continuesRef" in body or desk and not is_screen:
        raise SelectionError("invalid_request")

    def read_source() -> SelectionSource:
        if is_screen:
            return _screen_source(p, views, body, {} if desk else context, source)
        return _chooser_source(p, views, body, context, source)

    return p.store.create(
        p.actor, body, _LIMIT, read_source, revalidate=lambda saved: _current_view(p, views, saved)
    )


def _selection(p: Projection, views: CoverageViews, action: str, body: Payload) -> Payload:
    if action in ("create", "refresh") and not iq_workspace_flags(p.store.db, p.actor)[2]:
        raise SelectionError("library_unavailable")
    if action == "chooser":
        return _chooser(p, body)
    if action == "create":
        return _create(p, views, body)
    fields = {"selectionRef"}
    if action == "refresh":
        fields |= {"operationId", "expectedSelectionVersion", "expectedViewRevision"}
    if body.keys() - fields:
        raise SelectionError("invalid_request")
    p.store.purge()
    ref = _ref(body.get("selectionRef"))
    saved, _ = p.store._read(p.actor, ref)
    if action == "refresh":
        return p.store.refresh(
            p.actor, body, for_saved=lambda fresh: _current_view(p, views, fresh)
        )
    p.store._display(p.actor, saved["members"], "not_found")
    refreshed = _current_view(p, views, saved)
    revision, view = refreshed.revision, refreshed.projection
    if action == "resolve":
        return p.store.resolve(p.actor, ref, revision)
    if view is None:
        raise SelectionError("not_found")
    rows = [
        key
        for key in view["rowOrder"]
        if (p.actor, view["rowRevisions"][key][0].removeprefix("id:")) not in p.auth.revoked_grants
    ]
    return {
        "returnView": _return_projection(view, rows),
        "viewLabel": view["viewLabel"],
        "viewChanged": revision != saved["view"],
    }


def _lists(p: Projection) -> list[Payload]:
    return iq_topics.neutral_watchlists(p.deps.tools.watchlists, p.account, p.runs, p.auth)


def _starters(p: Projection) -> Payload:
    known = {(r.folder, r.digest) for r in p.runs}
    with p.deps.store.read() as db:
        sessions = chat.sessions_of(db, p.actor)[:10]
        recent = [
            pin
            for session in sessions
            for pin in chat.pins(db, session.id)
            if pin.sourceKind in ("issuer", "selection")
            and pin.key in p.issuers
            and (pin.run, pin.digest) in known
        ]
        explicit = next(
            (keys for s in sessions if len(keys := _comparison_scope(p, db, s, known)) > 1), ()
        )
    picks: dict[str, tuple[tuple[str, ...], Payload | None]] = {}
    if explicit:
        picks["Compare the selected peers"] = (explicit, None)
    for key in sorted({pin.key for pin in recent}, key=str.encode):
        picks.setdefault(_recent_action(p, key), ((key,), None))
    for watch in _lists(p):
        for key in sorted(watch["issuerKeys"], key=str.encode):
            picks.setdefault(_recent_action(p, key), ((key,), watch))
    with p.store._transaction():
        starters = []
        for text, (keys, basis) in picks.items():
            revisions = {key: p.issuers[key].runs[0].digest for key in keys}
            origin = [basis["id"], basis["revisionToken"]] if basis else None
            handle = p.issue({"kind": "starter", "revisions": revisions, "listBasis": origin})
            starter: Payload = {
                "text": text,
                "basisKind": "list" if basis else "independent",
                "starterHandle": handle,
            }
            if len(keys) == 1:
                issuer = p.issuers[keys[0]]
                starter["topic"] = {"issuerId": issuer.key, "displayName": issuer.name}
            starters.append(starter)
        return {"starters": starters}


def _recent_action(p: Projection, key: str) -> str:
    return "What changed?" if len(p.issuers[key].runs) > 1 else "Which evidence is missing?"


def _comparison_scope(
    p: Projection, db: sqlite3.Connection, sess: chat.Session, known: set[tuple[str, str]]
) -> tuple[str, ...]:
    for message in reversed(chat.transcript(db, sess.id)):
        pins = message.pins
        if pins and all(
            pin.sourceKind == "selection"
            and pin.key in p.issuers
            and (pin.run, pin.digest) in known
            for pin in pins
        ):
            return tuple(dict.fromkeys(pin.key for pin in pins))
    return ()


def _starter_pins(p: Projection, handle: object) -> tuple[chat.Pin, ...]:
    try:
        data, _ = p.handle(handle, "starter")
        revisions = data.get("revisions")
        if not revisions or any(
            key not in p.issuers or p.issuers[key].runs[0].digest != rev
            for key, rev in revisions.items()
        ):
            raise SelectionError("not_found")
        origin = data.get("listBasis")
        if origin and not any(
            [w["id"], w["revisionToken"]] == origin and revisions.keys() <= set(w["issuerKeys"])
            for w in _lists(p)
        ):
            raise SelectionError("not_found")
        return tuple(
            chat.Pin(
                key,
                run.folder,
                run.digest,
                run.label,
                "watchlist" if origin else "issuer",
                origin[0] if origin else key,
                origin[1] if origin else None,
            )
            for key in revisions
            for run in (p.issuers[key].runs[0],)
        )
    except SelectionError:
        raise _error("invalid_request", LOST_STARTER) from None


def _activate(p: Projection, action: str, body: Payload) -> Payload:
    fields = {"sessionId", "starterHandle"} if action == "activate" else {"sessionId"}
    if body.keys() - fields:
        raise SelectionError("invalid_request")
    sid = _string(body, "sessionId")
    with p.deps.store.write() as db:
        iq_chat._access(db, p.account, sid, "write")
        key = f"chat_pending_starter:{sid}"
        if action == "discard":
            db.execute("DELETE FROM meta WHERE key = ?", (key,))
            return {"discarded": True}
        handle = body.get("starterHandle")
        _starter_pins(p, handle)
        db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, handle))
        return {"starterHandle": handle}


def reply(
    handler: http_base.Handler, deps: iq_chat.Deps, account: Account, path: str, body: Payload
) -> http_base.Reply:
    if not iq_chat.may_open_iq(account):
        raise _error("forbidden")
    if path == "/workspace-flags" and deps.host_private_dir is None:
        return http_base.Reply(200, _flags_payload(False, False, False))
    if path == "/starters" and deps.host_private_dir is None and AUTHORITY_ENV not in os.environ:
        return http_base.Reply(200, {"starters": []})
    try:
        with _host(deps) as db:
            if path == "/workspace-flags":
                return http_base.Reply(200, _flags(db, account.id))
            p = Projection(db, deps, account)
            action = path.rsplit("/", 1)[1]
            if path.startswith("/selections/"):
                routes = getattr(handler, "_routes", None)
                local = getattr(handler, "local_user_id", None) is not None
                principal = Principal(account, "local_user" if local else "account")
                views = CoverageViews(
                    getattr(routes, "screens", None),
                    getattr(routes, "coverage_v2", None),
                    principal,
                )
                out = _selection(p, views, action, body)
            elif action in ("activate", "discard"):
                out = _activate(p, action, body)
            else:
                out = _starters(p)
            return http_base.Reply(200, out)
    except SelectionError as error:
        code = str(error)
        copy = {
            "invalid_request": "Check the selection",
            "unknown_topic": "Choose an available issuer",
        }
        raise _error(code, copy.get(code)) from None
    except _UNAVAILABLE:
        raise _error("library_unavailable") from None


def allow_send(deps: iq_chat.Deps, actor: int) -> None:
    if deps.host_private_dir is not None:
        try:
            with _host(deps) as db:
                preview, send, _ = iq_workspace_flags(db, actor)
        except _UNAVAILABLE:
            raise _error("library_unavailable") from None
        if preview and not send:
            raise _error("model_unavailable")


def wire(body: Payload) -> turn_prepare.SelectionBinding:
    ref, version, starter = (
        body.get(k) for k in ("selectionRef", "selectionVersion", "starterHandle")
    )
    if ("selectionRef" in body) != ("selectionVersion" in body) or (
        "selectionRef" in body
        and (not isinstance(ref, str) or type(version) is not int or version < 1)
    ):
        raise _error("invalid_request", "Check the selection")
    if "starterHandle" in body and not isinstance(starter, str):
        raise _error("invalid_request", LOST_STARTER)
    return turn_prepare.SelectionBinding(ref, version, starter)


def _check_bound_view(p: Projection, source_id: str) -> None:
    store = p.deps.screens
    if store is None:
        raise SelectionError("library_unavailable")
    try:
        with store._db() as db:
            row = store._visible(db, p.actor, source_id)
        if not store._may_see(row, p.actor):
            raise SelectionError("not_found")
        scope, _ = screens._selectors(json.loads(row["record"]))
        if scope.get("kind") == "watchlist":
            _view_list(p, scope["watchlistId"])
    except (screens.Missing, screens.Forbidden):
        raise SelectionError("not_found") from None
    except (screens.AccessUnavailable, screens.ScreenError):
        raise SelectionError("library_unavailable") from None


def _bound_pins(
    p: Projection, binding: turn_prepare.SelectionBinding, *, admission: bool
) -> tuple[chat.Pin, ...]:
    ref, version, starter = binding
    pins = _starter_pins(p, starter) if starter is not None else ()
    keys: list[str] = []
    if ref is not None:
        value, _ = p.store._read(p.actor, _ref(ref), None if admission else version)
        if admission and value["selectionVersion"] != version:
            raise SelectionError("revision_conflict")
        original = value["returnView"]
        if original and "listId" in original:
            _view_list(p, original["listId"])
        if value["sourceKind"] == "view":
            _check_bound_view(p, value["sourceId"])
        resolved = p.store._reply(p.actor, value, "ready", value["view"])
        if resolved["outcome"] == "needsIndependentSelection":
            raise http_base.Reply(409, resolved)
        keys.extend(p.key(member["issuerId"]) for member in value["members"])
    return tuple(pin for pin in pins if pin.key not in keys) + tuple(
        chat.Pin(
            key,
            (run := p.issuers[key].runs[0]).folder,
            run.digest,
            run.label,
            "selection" if ref else "issuer",
            ref or key,
            str(version) if ref else None,
        )
        for key in dict.fromkeys(keys)
    )


def admit(
    db: sqlite3.Connection,
    deps: iq_chat.Deps,
    sess: chat.Session,
    request: tuple[turn_prepare.SelectionBinding, str],
    *,
    queued: bool,
) -> tuple[chat.Pin, ...]:
    binding, text = request
    pending = db.execute(
        "SELECT value FROM meta WHERE key = ?", (f"chat_pending_starter:{sess.id}",)
    ).fetchone()
    if not queued and binding.starter_handle != (pending[0] if pending else None):
        raise _error("invalid_request", LOST_STARTER)
    try:
        allow_send(deps, sess.owner_id)
        pins: tuple[chat.Pin, ...] = ()
        if any(binding):
            owner = iq_tools._read_active_account(deps.tools.accounts, sess.owner_id)
            if owner is None or not iq_chat.may_open_iq(owner):
                raise SelectionError("not_found")
            with _host(deps) as host:
                pins = _bound_pins(Projection(host, deps, owner), binding, admission=True)
    except SelectionError as error:
        raise _error(str(error)) from None
    except _UNAVAILABLE:
        raise _error("library_unavailable") from None
    if _DESK.search(text):
        raise _error("invalid_request", "Desk measures stay in Coverage")
    return pins


def valid_turn(deps: iq_chat.Deps, db: sqlite3.Connection, mid: int) -> bool | None:
    binding = turn_prepare.turn_binding(db, mid)
    pins = tuple(
        pin
        for pin in chat.turn_pins(db, mid)
        if pin.sourceKind in ("issuer", "watchlist", "selection")
    )
    if not any(binding) and not pins:
        return True
    actor = db.execute(
        "SELECT s.owner_id FROM sessions s JOIN messages m ON m.session_id = s.id WHERE m.id = ?",
        (mid,),
    ).fetchone()[0]
    try:
        if pins != iq_tools.eligible_pins(deps.tools, actor, pins, strict=True):
            return False
        if any(binding):
            owner = iq_tools._read_active_account(deps.tools.accounts, actor)
            if owner is None or not iq_chat.may_open_iq(owner):
                return False
            with _host(deps) as host:
                _bound_pins(Projection(host, deps, owner), binding, admission=False)
        return True
    except (SelectionError, http_base.Reply) as error:
        code = error.body.get("error") if isinstance(error, http_base.Reply) else str(error)
        return None if code == "library_unavailable" else False
    except _UNAVAILABLE:
        return None
