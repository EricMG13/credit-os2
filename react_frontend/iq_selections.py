"""Authenticated host projections and capabilities for IQ selections."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import timedelta

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.store import StoreError as AccountsError
from deploy_workflow.iq import chat, holds, turn_prepare
from deploy_workflow.iq.selections import (
    Payload,
    SelectionError,
    SelectionStore,
    new_selection_ref,
)
from deploy_workflow.storage_core.external_authority import (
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

ROUTES = (
    "/workspace-flags",
    "/starters",
    "/starters/activate",
    "/starters/discard",
    "/selections/resolve",
    "/selections/refresh",
)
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
    if not isinstance(value, str) or not value or "\0" in value:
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


def _flags(db: sqlite3.Connection, actor: int) -> Payload:
    preview, send, writes = iq_workspace_flags(db, actor)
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


class Projection:
    def __init__(self, db: sqlite3.Connection, deps: iq_chat.Deps, account: Account) -> None:
        self.deps, self.account = deps, account
        self.actor = account.id
        self.auth = read_authority(outside=(deps.tools.accounts, deps.tools.layout.root))
        lib = iq._library(deps.tools.layout)
        if lib.status != "ready":
            raise AuthorityUnavailableError("The library cannot be read right now.")
        self.runs = lib.runs
        self.issuers = iq_topics.entitled_issuers(self.runs, self.actor, self.auth)
        self.store = SelectionStore(db, self.auth, self.name)
        self.instruments: dict[str, dict[str, str]] = {}
        if deps.shared_catalog_dir is not None:
            with closing(open_shared_catalog(deps.shared_catalog_dir, read_only=True)) as catalog:
                for issuer, figi, name in catalog.execute(
                    "SELECT issuer_id, figi, coalesce(isin, ticker, figi) FROM instrument_figi_map"
                ):
                    self.instruments.setdefault(f"id:{issuer}", {})[figi] = name

    def name(self, _actor: int, key: str, instruments: tuple[str, ...]) -> str | None:
        issuer = self.issuers.get(key)
        if issuer and all(i in self.instruments.get(key, {}) for i in instruments):
            return issuer.name
        return None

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


def _selection(p: Projection, action: str, body: Payload) -> Payload:
    ref = _ref(body.get("selectionRef"))
    saved, _ = p.store._read(p.actor, ref)
    if saved["sourceKind"] != "chooser":
        raise SelectionError("not_found")
    if action == "resolve":
        return p.store.resolve(p.actor, ref, saved["view"])
    if not iq_workspace_flags(p.store.db, p.actor)[2]:
        raise _error("library_unavailable")
    return p.store.refresh(p.actor, body, lambda: (saved["view"], saved["returnView"]))


def _lists(p: Projection) -> list[Payload]:
    return iq_topics.neutral_watchlists(p.deps.tools.watchlists, p.account, p.runs, p.auth)


def _starters(p: Projection) -> Payload:
    with p.deps.store.read() as db:
        sessions = chat.sessions_of(db, p.actor)[:10]
        recent = [
            pin
            for session in sessions
            for pin in p.deps.runner.readable_pins(db, session)
            if pin.sourceKind in ("issuer", "selection") and pin.key in p.issuers
        ]
    picks: list[tuple[str, str, Payload | None]] = [
        ("What changed?", pin.key, None) for pin in sorted(recent, key=lambda pin: pin.key)[:1]
    ]
    with p.store._transaction():
        starters = []
        for text, key, watch in picks:
            basis = "list" if watch else "independent"
            rev = p.issuers[key].runs[0].digest
            handle = p.issue(
                {
                    "kind": "starter",
                    "key": key,
                    "revision": rev,
                    "listId": watch["id"] if watch else None,
                    "listRevision": watch["revisionToken"] if watch else None,
                }
            )
            topic = {"issuerId": key, "displayName": p.issuers[key].name}
            starters.append(
                {"text": text, "topic": topic, "basisKind": basis, "starterHandle": handle}
            )
        return {"starters": starters}


def _starter_key(p: Projection, handle: object) -> str:
    try:
        data, _ = p.handle(handle, "starter")
        issuer = p.issuers.get(data["key"])
        if issuer is None or issuer.runs[0].digest != data["revision"]:
            raise SelectionError("not_found")
        if data["listId"] and not any(
            w["id"] == data["listId"] and w["revisionToken"] == data["listRevision"]
            for w in _lists(p)
        ):
            raise SelectionError("not_found")
        return issuer.key
    except SelectionError:
        raise _error("invalid_request", LOST_STARTER) from None


def _activate(p: Projection, action: str, body: Payload) -> Payload:
    sid = _string(body, "sessionId")
    with p.deps.store.write() as db:
        iq_chat._access(db, p.account, sid, "write")
        key = f"chat_pending_starter:{sid}"
        if action == "discard":
            db.execute("DELETE FROM meta WHERE key = ?", (key,))
            return {"discarded": True}
        handle = body.get("starterHandle")
        _starter_key(p, handle)
        db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, handle))
        return {"starterHandle": handle}


def reply(deps: iq_chat.Deps, account: Account, path: str, body: Payload) -> http_base.Reply:
    if not iq_chat.may_open_iq(account):
        raise _error("forbidden")
    try:
        with _host(deps) as db:
            if path == "/workspace-flags":
                return http_base.Reply(200, _flags(db, account.id))
            p = Projection(db, deps, account)
            action = path.rsplit("/", 1)[1]
            if path.startswith("/selections/"):
                out = _selection(p, action, body)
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


def _bound_pins(
    p: Projection, binding: turn_prepare.SelectionBinding, *, admission: bool
) -> tuple[chat.Pin, ...]:
    ref, version, starter = binding
    keys = [_starter_key(p, starter)] if starter is not None else []
    if ref is not None:
        value, _ = p.store._read(p.actor, _ref(ref), None if admission else version)
        if admission and value["selectionVersion"] != version:
            raise SelectionError("revision_conflict")
        if value["sourceKind"] != "chooser":
            raise SelectionError("not_found")
        resolved = p.store._reply(p.actor, value, "ready", value["view"])
        if resolved["outcome"] == "needsIndependentSelection":
            raise http_base.Reply(200, resolved)
        keys.extend(member["issuerId"] for member in value["members"])
    return tuple(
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


def valid_turn(deps: iq_chat.Deps, db: sqlite3.Connection, mid: int) -> bool:
    binding = turn_prepare.turn_binding(db, mid)
    pins = tuple(pin for pin in chat.turn_pins(db, mid) if pin.sourceKind == "watchlist")
    if not any(binding) and not pins:
        return True
    actor = db.execute(
        "SELECT s.owner_id FROM sessions s JOIN messages m ON m.session_id = s.id WHERE m.id = ?",
        (mid,),
    ).fetchone()[0]
    try:
        if pins != iq_tools.eligible_pins(deps.tools, actor, pins):
            return False
        if any(binding):
            owner = iq_tools._read_active_account(deps.tools.accounts, actor)
            if owner is None or not iq_chat.may_open_iq(owner):
                return False
            with _host(deps) as host:
                _bound_pins(Projection(host, deps, owner), binding, admission=False)
        return True
    except (SelectionError, http_base.Reply, *_UNAVAILABLE):
        return False
