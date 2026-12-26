"""Host-side IQ selection identities, versions and operation receipts."""

import base64
import hashlib
import json
import secrets
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from deploy_workflow.storage_core.external_authority import Authority, AuthorityUnavailableError
from deploy_workflow.storage_core.host_private import purge_iq_retention

EXPIRY_HOURS = 168
_OFFERS = ("usePinned", "refresh", "return")
_CONTEXT_KEYS = frozenset(
    (
        "metric",
        "basis",
        "periodKind",
        "periodEnd",
        "valuationDate",
        "cutOff",
        "unit",
        "currency",
        "termsDescription",
    )
)
Payload = dict[str, Any]
Choice = tuple[str, tuple[str, ...]]
Identifies = Callable[[str, tuple[str, ...]], Choice | None]
Reader = Callable[[int, str, tuple[str, ...]], str | None]
Action = Literal["create", "refresh"]
View = tuple[str, Payload | None]


class SelectionError(ValueError):
    """A reconciled selection error code for the authenticated HTTP layer."""


@dataclass(frozen=True)
class SelectionSource:
    """Revision and context obtained by the host from the offered view or chooser."""

    view_revision: str
    context: Mapping[str, str]
    identify: Identifies
    neutral: bool
    terms_version_id: str | None = None
    pinned_view_revision: str | None = None
    return_view: Payload | None = None


def new_selection_ref() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _contains_terms(value: object) -> bool:
    if isinstance(value, dict):
        return "termsVersionId" in value or any(_contains_terms(v) for v in value.values())
    return isinstance(value, list) and any(_contains_terms(v) for v in value)


def _parse_choice(raw: object) -> Choice:
    if not isinstance(raw, dict) or set(raw) != {"issuerId", "instrumentIds"}:
        raise SelectionError("invalid_request")
    issuer, instruments = raw["issuerId"], raw["instrumentIds"]
    if not isinstance(issuer, str) or not isinstance(instruments, list):
        raise SelectionError("invalid_request")
    if not issuer or any(not isinstance(item, str) or not item for item in instruments):
        raise SelectionError("invalid_request")
    return issuer, tuple(instruments)


def _choices(body: Payload, host_limit: int) -> list[Choice]:
    raw = body.get("memberChoices")
    if not isinstance(raw, list) or len(raw) > min(25, host_limit):
        raise SelectionError("invalid_request")
    choices = [_parse_choice(item) for item in raw]
    subject = body.get("subjectIssuerId")
    if choices and (not isinstance(subject, str) or not any(subject == key for key, _ in choices)):
        raise SelectionError("invalid_request")
    if not choices and "subjectIssuerId" in body:
        raise SelectionError("invalid_request")
    return choices


class SelectionStore:
    """Offline persistence for the host's checked source and current entitlement readers."""

    def __init__(self, db: sqlite3.Connection, authority: Authority, name: Reader) -> None:
        self.db, self.auth, self.name = db, authority, name
        self._check_generation()

    def _check_generation(self) -> None:
        restore = self.db.execute("SELECT generation FROM host_restore_state").fetchone()
        if restore is not None and restore[0] != self.auth.generation:
            raise AuthorityUnavailableError("The library cannot be read right now.")

    def capability(self, actor: int, action: Action, target: str) -> str:
        operation = new_selection_ref()
        expiry = (self.auth.now + timedelta(hours=1)).isoformat()
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO host_restore_state VALUES (1, ?, ?)",
                (self.auth.generation, self.auth.revision),
            )
            self._check_generation()
            self.db.execute(
                "INSERT INTO iq_operation_capabilities VALUES (?, ?, ?, ?, ?, ?)",
                (operation, actor, action, target, self.auth.generation, expiry),
            )
        return operation

    def purge(self) -> None:
        with self.db:
            purge_iq_retention(self.db, self.auth.now)

    def _read(self, actor: int, ref: str, version: int | None = None) -> tuple[Payload, str]:
        row = self.db.execute(
            "SELECT v.payload,s.expires_at FROM iq_selections s JOIN iq_selection_versions v"
            " ON v.ref=s.ref AND v.version=COALESCE(?,s.version)"
            " WHERE s.actor=? AND s.ref=? AND s.expires_at>?",
            (version, actor, ref, self.auth.now.isoformat()),
        ).fetchone()
        if row is None:
            raise SelectionError("not_found")
        return json.loads(row[0]), row[1]

    def _display(self, actor: int, members: list[Payload], error: str) -> list[Payload]:
        displayed = []
        for member in members:
            issuer, instruments = member["issuerId"], tuple(member["instrumentIds"])
            if (actor, issuer) in self.auth.revoked_grants:
                raise SelectionError(error)
            name = self.name(actor, issuer, instruments)
            if name is None:
                raise SelectionError(error)
            displayed.append({**member, "displayName": name})
        return displayed

    def _members(
        self,
        actor: int,
        choices: list[Choice],
        identify: Identifies,
        subject: object,
    ) -> list[Payload]:
        picked = [identify(issuer, instruments) for issuer, instruments in choices]
        if any(item is None for item in picked):
            raise SelectionError("unknown_topic")
        canonical = [item for item in picked if item is not None]
        members = [
            {"issuerId": issuer, "instrumentIds": sorted(instruments, key=str.encode)}
            for issuer, instruments in canonical
        ]
        self._display(actor, members, "unknown_topic")
        if len({issuer for issuer, _ in canonical}) != len(canonical):
            raise SelectionError("invalid_request")
        if any(len(set(instruments)) != len(instruments) for _, instruments in canonical):
            raise SelectionError("invalid_request")
        subject_id = next(
            (
                member[0]
                for choice, member in zip(choices, canonical, strict=True)
                if choice[0] == subject
            ),
            None,
        )
        return sorted(
            members,
            key=lambda row: (
                row["issuerId"] != subject_id,
                row["issuerId"].encode(),
            ),
        )

    def _reply(self, actor: int, value: Payload, outcome: str, view: str) -> Payload:
        reply = {key: value[key] for key in ("selectionRef", "selectionVersion")}
        reply["outcome"] = outcome
        if outcome == "needsIndependentSelection":
            return {**reply, "pickerContext": value["context"]}
        members = self._display(actor, value["members"], "not_found")
        reply["summary"] = {
            **value["context"],
            "subjectIssuerId": members[0]["issuerId"],
            "members": members,
        }
        reply["viewRevisionRef"] = view
        if outcome == "changed":
            reply["offers"] = list(_OFFERS)
        return reply

    def resolve(self, actor: int, ref: str, view: str) -> Payload:
        self.purge()
        value, _ = self._read(actor, ref)
        if not value["members"]:
            return self._reply(actor, value, "needsIndependentSelection", view)
        outcome = "ready" if value["view"] == view else "changed"
        reply = self._reply(actor, value, outcome, view)
        return {**reply, "refreshOperationId": self.capability(actor, "refresh", ref)}

    def create(
        self,
        actor: int,
        body: Payload,
        host_limit: int,
        source: Callable[[], SelectionSource],
    ) -> Payload:
        choices = _choices(body, host_limit)
        return self._operate(
            actor,
            "create",
            body,
            lambda _: self._create(actor, source(), body, choices),
        )

    def refresh(self, actor: int, body: Payload, current_view: Callable[[], View]) -> Payload:
        if type(body.get("expectedSelectionVersion")) is not int or not isinstance(
            body.get("expectedViewRevision"), str
        ):
            raise SelectionError("invalid_request")
        return self._operate(
            actor,
            "refresh",
            body,
            lambda ref: self._refresh(
                actor,
                ref,
                body,
                current_view,
            ),
        )

    def _operate(
        self,
        actor: int,
        action: Action,
        body: Payload,
        apply: Callable[[str], tuple[Payload, str]],
    ) -> Payload:
        target = body.get("sourceRef" if action == "create" else "selectionRef")
        op = body.get("operationId")
        if _contains_terms(body) or not isinstance(target, str) or not isinstance(op, str):
            raise SelectionError("invalid_request")
        self.purge()
        digest = hashlib.sha256(_json(body).encode()).hexdigest()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            replay = self._replay(actor, action, op, digest)
            if replay is not None:
                return replay
            self._require_capability(actor, action, target, op)
            reply, expiry = apply(target)
            self.db.execute(
                "INSERT INTO iq_selection_receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    actor,
                    action,
                    op,
                    target,
                    digest,
                    reply["selectionRef"],
                    reply["selectionVersion"],
                    reply["outcome"],
                    reply.get("viewRevisionRef"),
                    expiry,
                    self.auth.now.isoformat(),
                ),
            )
            return reply

    def _require_capability(self, actor: int, action: Action, target: str, op: str) -> None:
        found = self.db.execute(
            "SELECT 1 FROM iq_operation_capabilities WHERE operation_id=? AND actor=? AND action=?"
            " AND target=? AND generation=? AND expires_at>?",
            (op, actor, action, target, self.auth.generation, self.auth.now.isoformat()),
        ).fetchone()
        if found is None:
            raise SelectionError("not_found")

    def _replay(self, actor: int, action: Action, op: str, digest: str) -> Payload | None:
        row = self.db.execute(
            "SELECT result_ref,version,body_digest,outcome,view_revision FROM iq_selection_receipts"
            " WHERE actor=? AND action=? AND operation_id=?",
            (actor, action, op),
        ).fetchone()
        if row is None:
            return None
        ref, version, previous_digest, outcome, view = row
        value, _ = self._read(actor, ref, version)
        reply = self._reply(actor, value, outcome, view)
        if previous_digest != digest:
            raise SelectionError("revision_conflict")
        return reply

    def _create(
        self,
        actor: int,
        source: SelectionSource,
        body: Payload,
        choices: list[Choice],
    ) -> tuple[Payload, str]:
        members = self._members(actor, choices, source.identify, body.get("subjectIssuerId"))
        context = {key: value for key, value in source.context.items() if key in _CONTEXT_KEYS}
        ref = new_selection_ref()
        expiry = (self.auth.now + timedelta(hours=EXPIRY_HOURS)).isoformat()
        pinned_view = source.pinned_view_revision or source.view_revision
        value = {
            "selectionRef": ref,
            "selectionVersion": 1,
            "context": context,
            "view": pinned_view,
            "members": members if source.neutral else [],
            "returnView": source.return_view,
            "termsVersionId": source.terms_version_id if source.neutral and members else None,
        }
        outcome = "ready" if pinned_view == source.view_revision else "changed"
        if not value["members"]:
            outcome = "needsIndependentSelection"
        self.db.execute("INSERT INTO iq_selections VALUES (?, ?, ?, ?)", (ref, actor, 1, expiry))
        self._save_version(ref, 1, value)
        return self._reply(actor, value, outcome, source.view_revision), expiry

    def _refresh(
        self,
        actor: int,
        ref: str,
        body: Payload,
        current_view: Callable[[], View],
    ) -> tuple[Payload, str]:
        value, expiry = self._read(actor, ref)
        if not value["members"]:
            raise SelectionError("not_found")
        self._display(actor, value["members"], "not_found")
        view, projection = current_view()
        version = value["selectionVersion"]
        if (
            body.get("expectedSelectionVersion") != version
            or body.get("expectedViewRevision") != view
        ):
            raise SelectionError("revision_conflict")
        if view != value["view"]:
            version += 1
            value.update(selectionVersion=version, view=view, returnView=projection)
            self.db.execute("UPDATE iq_selections SET version=? WHERE ref=?", (version, ref))
            self._save_version(ref, version, value)
        return self._reply(actor, value, "ready", view), expiry

    def _save_version(self, ref: str, version: int, value: Payload) -> None:
        self.db.execute(
            "INSERT INTO iq_selection_versions VALUES (?, ?, ?)",
            (ref, version, _json(value)),
        )
