"""Host-side IQ selection identities, versions and operation receipts."""

import hashlib
import json
import secrets
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal, TypeGuard

from deploy_workflow.storage_core.external_authority import Authority, AuthorityUnavailableError
from deploy_workflow.storage_core.host_private import parse_iq_expiry, purge_iq_retention

EXPIRY_HOURS = 168
_REQUIRED_CONTEXT = ("metric", "periodKind", "cutOff")
_OPTIONAL_CONTEXT = ("basis", "periodEnd", "valuationDate", "unit", "currency", "termsDescription")
_SOURCE_KEYS = ("sourceKind", "sourceId", "sourceRevision")
Payload = dict[str, Any]
Choice = tuple[str, tuple[str, ...]]
Identifies = Callable[[str, tuple[str, ...]], Choice | None]
Reader = Callable[[int, str, tuple[str, ...]], str | None]
Action = Literal["create", "refresh"]
View = tuple[str, Payload | None]
ViewReader = Callable[[], View]
SourceReader = Callable[[], "SelectionSource"]
StoredReply = tuple[Payload, str]
Apply = Callable[[str], StoredReply]


class SelectionError(ValueError):
    """A reconciled selection error code for the authenticated HTTP layer."""


@dataclass(frozen=True)
class SelectionSource:
    """Host-checked source (kind, ID, revision) and confirmed origin (state, cause)."""

    view_revision: str
    context: Mapping[str, str]
    identify: Identifies
    source: tuple[Literal["view", "chooser"], str, str | None]
    confirmed_origin: tuple[Literal["neutral", "derived"], str] | None
    terms_version_id: str | None = None
    pinned_view_revision: str | None = None
    return_view: Payload | None = None


@dataclass(frozen=True)
class RefreshedView:
    """Revalidated state of a saved view during selection refresh."""

    revision: str
    projection: Payload | None
    origin: tuple[Literal["neutral", "derived"], str] | None = None
    source_revision: str | None = None
    members_present: bool = True


def new_selection_ref() -> str:
    return secrets.token_urlsafe(32)


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _contains_terms(value: object) -> bool:
    stack: list[object] = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if "termsVersionId" in current:
                return True
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return False


def _nonblank(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _neutral(value: Payload) -> bool:
    source = [value.get(key) for key in _SOURCE_KEYS]
    kind, source_id, revision = source
    binding = value.get("originBinding")
    return (
        _nonblank(source_id)
        and (kind == "view" and _nonblank(revision) or kind == "chooser" and revision is None)
        and isinstance(binding, dict)
        and binding.get("source") == source
        and binding.get("bindingState") == "confirmed"
        and binding.get("originState") == "neutral"
        and _nonblank(binding.get("originCause"))
    )


def _parse_choice(raw: object) -> Choice:
    if not isinstance(raw, dict) or set(raw) != {"issuerId", "instrumentIds"}:
        raise SelectionError("invalid_request")
    issuer, instruments = raw["issuerId"], raw["instrumentIds"]
    if not _nonblank(issuer) or not isinstance(instruments, list):
        raise SelectionError("invalid_request")
    if not all(_nonblank(item) for item in instruments):
        raise SelectionError("invalid_request")
    return issuer, tuple(instruments)


def _choices(body: Payload, host_limit: int) -> list[Choice]:
    raw = body.get("memberChoices")
    if not isinstance(raw, list) or len(raw) > min(25, host_limit):
        raise SelectionError("invalid_request")
    choices = [_parse_choice(item) for item in raw]
    subject = body.get("subjectIssuerId")
    if choices:
        complete = all(_nonblank(body.get(key)) for key in ("subjectIssuerId", *_REQUIRED_CONTEXT))
        if not complete or not any(subject == key for key, _ in choices):
            raise SelectionError("invalid_request")
    elif "subjectIssuerId" in body:
        raise SelectionError("invalid_request")
    return sorted(choices, key=lambda choice: choice[0] != subject)


class SelectionStore:
    """Construct per request with a fresh Authority snapshot."""

    def __init__(self, db: sqlite3.Connection, authority: Authority, name: Reader) -> None:
        self.db, self.auth, self.name = db, authority, name
        self._check_generation()

    def _check_generation(self) -> None:
        sql = "SELECT 1 FROM host_restore_state WHERE generation <> ?"
        if self.db.execute(sql, (self.auth.generation,)).fetchone() is not None:
            raise AuthorityUnavailableError("The library cannot be read right now.")

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._check_generation()
            sql = "UPDATE host_restore_state SET authority_revision=? WHERE authority_revision<>?"
            self.db.execute(sql, (self.auth.revision, self.auth.revision))
            yield

    def capability(self, actor: int, action: Action, target: str) -> str:
        with self._transaction():
            purge_iq_retention(self.db, self.auth.now)
            return self._issue_capability(actor, action, target)

    def capabilities(self, actor: int, action: Action, targets: Sequence[str]) -> dict[str, str]:
        if not targets:
            return {}
        with self._transaction():
            purge_iq_retention(self.db, self.auth.now)
            return {target: self._issue_capability(actor, action, target) for target in targets}

    def _issue_capability(self, actor: int, action: Action, target: str) -> str:
        operation = new_selection_ref()
        expiry = (self.auth.now + timedelta(hours=1)).isoformat()
        self.db.execute(
            "INSERT OR IGNORE INTO host_restore_state VALUES (1, ?, ?)",
            (self.auth.generation, self.auth.revision),
        )
        self.db.execute(
            "INSERT INTO iq_operation_capabilities VALUES (?, ?, ?, ?, ?, ?)",
            (operation, actor, action, target, self.auth.generation, expiry),
        )
        return operation

    def purge(self) -> None:
        with self._transaction():
            purge_iq_retention(self.db, self.auth.now)

    def _read(self, actor: int, ref: str, version: int | None = None) -> tuple[Payload, str]:
        row = self.db.execute(
            "SELECT v.payload,s.expires_at FROM iq_selections s JOIN iq_selection_versions v"
            " ON v.ref=s.ref AND v.version=COALESCE(?,s.version)"
            " WHERE s.actor=? AND s.ref=?",
            (version, actor, ref),
        ).fetchone()
        expiry = None if row is None else parse_iq_expiry(row[1])
        if row is None or expiry is None or self.auth.now >= expiry:
            raise SelectionError("not_found")
        return json.loads(row[0]), row[1]

    def _display(self, actor: int, members: list[Payload], error: str) -> list[Payload]:
        displayed = []
        for member in members:
            issuer, instruments = member["issuerId"], tuple(member["instrumentIds"])
            revoked = (actor, issuer.removeprefix("id:")) in self.auth.revoked_grants
            name = None if revoked else self.name(actor, issuer, instruments)
            if name is None:
                raise SelectionError(error)
            displayed.append({**member, "displayName": name})
        return displayed

    def _members(self, actor: int, choices: list[Choice], identify: Identifies) -> list[Payload]:
        picked = [identify(issuer, instruments) for issuer, instruments in choices]
        if any(item is None for item in picked):
            raise SelectionError("unknown_topic")
        canonical = [item for item in picked if item is not None]
        members: list[Payload] = [
            {"issuerId": issuer, "instrumentIds": sorted(instruments, key=str.encode)}
            for issuer, instruments in canonical
        ]
        self._display(actor, members, "unknown_topic")
        duplicate_issuer = len({issuer for issuer, _ in canonical}) != len(canonical)
        if duplicate_issuer or any(len(set(items)) != len(items) for _, items in canonical):
            raise SelectionError("invalid_request")
        return members[:1] + sorted(members[1:], key=lambda row: row["issuerId"].encode())

    def _reply(self, actor: int, value: Payload, outcome: str, view: str) -> Payload:
        reply = {key: value[key] for key in ("selectionRef", "selectionVersion")}
        members = self._display(actor, value["members"], "not_found")
        if not members or not _neutral(value) or outcome == "needsIndependentSelection":
            return dict(reply, outcome="needsIndependentSelection", pickerContext=value["context"])
        summary = dict(value["context"], subjectIssuerId=members[0]["issuerId"], members=members)
        reply.update(
            outcome=outcome,
            summary=summary,
            viewRevisionRef=view,
            canReturn=value.get("returnView") is not None,
        )
        if outcome == "changed":
            reply["offers"] = ["usePinned", "refresh", "return"]
        return reply

    def resolve(self, actor: int, ref: str, view: str) -> Payload:
        self.purge()
        with self._transaction():
            value, _ = self._read(actor, ref)
            outcome = "ready" if value["view"] == view else "changed"
            reply = self._reply(actor, value, outcome, view)
            if reply["outcome"] != "needsIndependentSelection":
                reply["refreshOperationId"] = self._issue_capability(actor, "refresh", ref)
            return reply

    def create(
        self,
        actor: int,
        body: Payload,
        host_limit: int,
        source: SourceReader,
        *,
        revalidate: Callable[[Payload], object] | None = None,
    ) -> Payload:
        choices = _choices(body, host_limit)
        return self._operate(
            actor, "create", body, lambda _: self._create(actor, source(), choices), revalidate
        )

    def refresh(
        self,
        actor: int,
        body: Payload,
        current_view: ViewReader | None = None,
        *,
        for_saved: Callable[[Payload], RefreshedView] | None = None,
    ) -> Payload:
        version, view = body.get("expectedSelectionVersion"), body.get("expectedViewRevision")
        if type(version) is not int or not isinstance(view, str):
            raise SelectionError("invalid_request")
        if (current_view is None) == (for_saved is None):
            raise SelectionError("invalid_request")
        if for_saved is not None:
            read = for_saved
        elif current_view is not None:

            def read(_saved: Payload) -> RefreshedView:
                rev, proj = current_view()
                return RefreshedView(rev, proj)

        else:
            raise SelectionError("invalid_request")
        return self._operate(
            actor,
            "refresh",
            body,
            lambda ref: self._refresh(actor, ref, body, read),
            read,
        )

    def _operate(
        self,
        actor: int,
        action: Action,
        body: Payload,
        apply: Apply,
        revalidate: Callable[[Payload], object] | None = None,
    ) -> Payload:
        target = body.get("sourceRef" if action == "create" else "selectionRef")
        op = body.get("operationId")
        if _contains_terms(body) or not _nonblank(target) or not _nonblank(op):
            raise SelectionError("invalid_request")
        self.purge()
        digest = hashlib.sha256(_json(body).encode()).hexdigest()
        with self._transaction():
            replay = self._replay(actor, action, op, digest, revalidate)
            if replay is not None:
                return replay
            capability = self.db.execute(
                "SELECT expires_at FROM iq_operation_capabilities WHERE operation_id=? AND actor=?"
                " AND action=? AND target=? AND generation=?",
                (op, actor, action, target, self.auth.generation),
            ).fetchone()
            expires = None if capability is None else parse_iq_expiry(capability[0])
            if expires is None or self.auth.now >= expires:
                raise SelectionError("not_found")
            reply, expiry = apply(target)
            result = (reply["selectionRef"], reply["selectionVersion"], reply["outcome"])
            view, committed = reply.get("viewRevisionRef"), self.auth.now.isoformat()
            self.db.execute(
                "INSERT INTO iq_selection_receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (actor, action, op, target, digest, *result, view, expiry, committed),
            )
            return reply

    def _replay(
        self,
        actor: int,
        action: Action,
        op: str,
        digest: str,
        revalidate: Callable[[Payload], object] | None,
    ) -> Payload | None:
        row = self.db.execute(
            "SELECT result_ref,version,body_digest,outcome,view_revision FROM iq_selection_receipts"
            " WHERE actor=? AND action=? AND operation_id=?",
            (actor, action, op),
        ).fetchone()
        if row is None:
            return None
        ref, version, previous_digest, outcome, view = row
        value, _ = self._read(actor, ref, version)
        if revalidate is not None:
            revalidate(value)
        reply = self._reply(actor, value, outcome, view)
        if previous_digest != digest:
            raise SelectionError("revision_conflict")
        if reply["outcome"] == "changed":
            reply["refreshOperationId"] = self._issue_capability(actor, "refresh", ref)
        return reply

    def _create(self, actor: int, source: SelectionSource, choices: list[Choice]) -> StoredReply:
        members = self._members(actor, choices, source.identify)
        keys = (*_REQUIRED_CONTEXT, *_OPTIONAL_CONTEXT)
        context = {key: source.context[key] for key in keys if _nonblank(source.context.get(key))}
        ref = new_selection_ref()
        expiry = (self.auth.now + timedelta(hours=EXPIRY_HOURS)).isoformat()
        pinned_view = source.pinned_view_revision or source.view_revision
        identity = list(source.source)
        origin = source.confirmed_origin
        value: Payload = dict(zip(_SOURCE_KEYS, identity, strict=True))
        value.update(selectionRef=ref, selectionVersion=1, context=context, view=pinned_view)
        value["returnView"] = source.return_view
        if origin is not None:
            state, cause = origin
            binding = {"source": identity, "originState": state, "originCause": cause}
            value["originBinding"] = dict(binding, bindingState="confirmed")
        eligible = bool(members) and _neutral(value)
        if eligible and not all(key in context for key in _REQUIRED_CONTEXT):
            raise SelectionError("invalid_request")
        value["members"] = members if eligible else []
        value["termsVersionId"] = source.terms_version_id if eligible else None
        outcome = "ready" if pinned_view == source.view_revision else "changed"
        reply = self._reply(actor, value, outcome, source.view_revision)
        if reply["outcome"] == "changed":
            reply["refreshOperationId"] = self._issue_capability(actor, "refresh", ref)
        self.db.execute("INSERT INTO iq_selections VALUES (?, ?, ?, ?)", (ref, actor, 1, expiry))
        self._save_version(value)
        return reply, expiry

    @staticmethod
    def _update_origin_binding(
        value: Payload,
        source_revision: str | None,
        origin: tuple[Literal["neutral", "derived"], str] | None,
    ) -> None:
        binding = value.get("originBinding")
        if not isinstance(binding, dict):
            if origin is None:
                return
            binding = {"bindingState": "confirmed"}
        identity = [value.get("sourceKind"), value.get("sourceId"), source_revision]
        updated = dict(binding, source=identity)
        if origin is not None:
            updated["originState"], updated["originCause"] = origin
        value["originBinding"] = updated

    def _save_refreshed(
        self, ref: str, value: Payload, refreshed: RefreshedView, *, degrade: bool
    ) -> int:
        version = int(value["selectionVersion"]) + 1
        value.update(
            selectionVersion=version, view=refreshed.revision, returnView=refreshed.projection
        )
        source_revision = value.get("sourceRevision")
        if value.get("sourceKind") == "view" and refreshed.source_revision is not None:
            source_revision = refreshed.source_revision
            value["sourceRevision"] = source_revision
        if degrade:
            value.update(members=[], termsVersionId=None)
            if refreshed.origin is not None:
                origin: tuple[Literal["neutral", "derived"], str] = (
                    "derived",
                    refreshed.origin[1],
                )
                self._update_origin_binding(value, source_revision, origin)
        elif value.get("sourceKind") == "view" and refreshed.source_revision is not None:
            self._update_origin_binding(value, source_revision, None)
        self.db.execute("UPDATE iq_selections SET version=? WHERE ref=?", (version, ref))
        self._save_version(value)
        return version

    def _refresh(
        self,
        actor: int,
        ref: str,
        body: Payload,
        read_view: Callable[[Payload], RefreshedView],
    ) -> StoredReply:
        value, expiry = self._read(actor, ref)
        self._display(actor, value["members"], "not_found")
        refreshed = read_view(value)
        version = value["selectionVersion"]
        expected = body.get("expectedSelectionVersion"), body.get("expectedViewRevision")
        if expected != (version, refreshed.revision):
            raise SelectionError("revision_conflict")
        reply = self._reply(actor, value, "ready", refreshed.revision)
        degraded = value.get("sourceKind") == "view" and (
            (refreshed.origin is not None and refreshed.origin[0] != "neutral")
            or not refreshed.members_present
        )
        if reply["outcome"] == "ready" and degraded:
            self._save_refreshed(ref, value, refreshed, degrade=True)
            replied = self._reply(actor, value, "needsIndependentSelection", refreshed.revision)
            return replied, expiry
        if reply["outcome"] == "ready" and refreshed.revision != value["view"]:
            reply["selectionVersion"] = self._save_refreshed(ref, value, refreshed, degrade=False)
        return reply, expiry

    def _save_version(self, value: Payload) -> None:
        sql = "INSERT INTO iq_selection_versions VALUES (?, ?, ?)"
        self.db.execute(sql, (value["selectionRef"], value["selectionVersion"], _json(value)))
