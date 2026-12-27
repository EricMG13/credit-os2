"""Evaluate, commit, and reconcile immutable IQ note editions."""

import hashlib
import hmac
import json
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import Any, NamedTuple, cast

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import (
    claims,
    claims_policy,
    evidence_resolver,
    file_classifier,
    files,
    note_assembly,
    notes,
    theme_claims,
    thesis,
    workbench_schema,
)
from deploy_workflow.iq import publication_authority as authority
from deploy_workflow.storage_core.external_authority import issuer_grant_key
from deploy_workflow.storage_core.publications import ResearchNoteDto

_OMIT = "Omitted from eligible-rows-only publication (median is outside v2 policy)"
_OPERATIONS = claims_policy.SHIPPED_V2.operations
_GROUPS = ("subjectIncluded", "peersOnly")
_OUTSIDE_POLICY = {
    "fittedLine": "fitted_line",
    "fitted_line": "fitted_line",
    "scenario": "scenario",
}
_DIGEST = re.compile(r"[0-9a-f]{64}")
_OPERATION_ID = re.compile(r"[!-~]{1,160}")


class Refused(ValueError):
    def __init__(self, status: int, code: str, **extra: object) -> None:
        self.status = status
        self.body = {"error": code, **extra}
        super().__init__(code)


class Edition(NamedTuple):
    note: ResearchNoteDto
    idea: thesis.Idea
    version: thesis.ThesisVersion


@dataclass(frozen=True)
class Venue:
    config: authority.PublicationConfig
    evidence: evidence_resolver.EvidenceConfig
    label_accounts: Callable[[Sequence[int]], list[dict[str, object]]]
    clock: Callable[[], datetime]
    attachment_access: Callable[[int], bool]


@dataclass(frozen=True)
class Request:
    rev: int
    audience: tuple[int, ...] | None
    eligible_only: bool
    operation_id: str | None
    preview_digest: str | None

    @classmethod
    def parse(cls, payload: Mapping[str, object], rev: int) -> "Request":
        eligible = payload.get("eligible_rows_only", False)
        operation, digest = payload.get("operation_id"), payload.get("preview_digest")
        if not isinstance(eligible, bool) or not _valid_token(operation, _OPERATION_ID):
            raise Refused(400, "invalid_request")
        if not _valid_token(digest, _DIGEST):
            raise Refused(400, "invalid_request")
        try:
            intended = (
                authority.audience_ids(payload["intended_audience"])
                if "intended_audience" in payload
                else None
            )
        except authority.ActivationRefused:
            raise Refused(422, "audience_not_in_grant") from None
        return cls(rev, intended, eligible, cast(str | None, operation), cast(str | None, digest))

    def key(self, edition: Edition) -> str:
        implicit = _digest([edition.note.idea_id, edition.note.owner_id, self.rev])
        return self.operation_id or f"legacy:{implicit}"


def _valid_token(value: object, pattern: re.Pattern[str]) -> bool:
    return value is None or isinstance(value, str) and pattern.fullmatch(value) is not None


def _digest(value: object) -> str:
    return hashlib.sha256(authority.canonical_json(value).encode("ascii")).hexdigest()


def _entry_rows(db: sqlite3.Connection, edition: Edition) -> list[dict[str, Any]]:
    if not workbench_schema.has_table(db, "note_entries"):
        return []
    return note_assembly.read_entries(db, edition.note.idea_id, retained_text=edition.version.text)


def _operation(item_id: str, name: str, label: str) -> dict[str, str]:
    return {"id": item_id, "operation": name, "label": label}


def _derived_operations(saved: Sequence[claims.Claim]) -> list[dict[str, str]]:
    omitted: dict[str, dict[str, str]] = {}
    derived = [item for item in saved if isinstance(item, claims.Derived)]
    for item in derived:
        if item.operation not in _OPERATIONS:
            omitted[item.id] = _operation(item.id, item.operation, item.metric)
    while True:
        dependants = {
            item.id: _operation(item.id, item.operation, item.metric)
            for item in derived
            if item.id not in omitted and any(operand in omitted for operand in item.operands)
        }
        if not dependants:
            return list(omitted.values())
        omitted.update(dependants)


def _without_medians(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: _without_medians(item)
            for key, item in value.items()
            if "median" not in key.casefold()
        }
    if isinstance(value, list):
        return [_without_medians(item) for item in value]
    return value


def _matrix(typed: dict[str, Any]) -> dict[str, Any]:
    structured = cast(dict[str, Any], typed["structured"])
    if typed.get("variant") == "joint":
        return cast(dict[str, Any], structured.get("comparison") or {})
    return structured


def _present_operations(value: object) -> set[str]:
    found: set[str] = set()
    if isinstance(value, list):
        for element in value:
            found.update(_present_operations(element))
    if isinstance(value, dict):
        for key, item in value.items():
            if item is not None and key in _OUTSIDE_POLICY:
                found.add(_OUTSIDE_POLICY[key])
            if item is not None and "median" in key.casefold():
                found.add("median")
            if key in ("kind", "operation", "variant") and item in ("fitted_line", "scenario"):
                found.add(item)
            found.update(_present_operations(item))
    return found


def _entry_operations(entry: dict[str, Any]) -> list[str]:
    return sorted(_present_operations(entry.get("typed_result")))


def _outside_policy(value: object) -> bool:
    return isinstance(value, dict) and any(
        value.get(key) in ("fitted_line", "scenario") for key in ("kind", "operation", "variant")
    )


def _without_calculated_blocks(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: _without_calculated_blocks(item)
            for key, item in value.items()
            if key not in _OUTSIDE_POLICY and not _outside_policy(item)
        }
    if isinstance(value, list):
        return [_without_calculated_blocks(item) for item in value if not _outside_policy(item)]
    return value


def _project_entry(entry: dict[str, Any], omitted: list[str]) -> dict[str, Any] | None:
    if not omitted:
        return entry
    original = entry["typed_result"]
    if _outside_policy(original) or _outside_policy(original["structured"]):
        return None
    typed = cast(dict[str, Any], _without_calculated_blocks(original))
    if "median" in omitted:
        typed["structured"] = _without_medians(typed["structured"])
        matrix = _matrix(typed)
        projected = matrix | {
            group: matrix[group] | {"median": None, "withheld": True, "withheldReason": _OMIT}
            for group in _GROUPS
            if isinstance(matrix.get(group), dict)
        }
        structured = typed["structured"]
        typed["structured"] = (
            structured | {"comparison": projected} if typed["variant"] == "joint" else projected
        )
    binding = cast(dict[str, object], _without_medians(typed["claimBinding"]))
    return entry | {
        "typed_result": typed
        | {
            "claimBinding": {**binding, "omittedOperations": omitted},
        }
    }


@dataclass(frozen=True)
class Candidate:
    saved: tuple[claims.Claim, ...]
    entries: list[dict[str, Any]]
    omissions: list[dict[str, str]]
    projection: dict[str, object]
    text: str


def _candidate(db: sqlite3.Connection, edition: Edition, eligible_only: bool) -> Candidate:
    saved = tuple(row.claim for row in theme_claims.read(db, edition.version.id))
    omitted = _derived_operations(saved)
    entries = _entry_rows(db, edition)
    projected = []
    text = edition.version.text
    removed = {item["id"] for item in omitted}
    for entry in entries:
        names = _entry_operations(entry)
        omitted.extend(_operation(str(entry["id"]), name, entry["body"]) for name in names)
        if (kept := _project_entry(entry, names) if eligible_only else entry) is not None:
            projected.append(kept)
        else:
            text = text.replace(entry["body"], "", 1)
    if eligible_only:
        saved = tuple(item for item in saved if item.id not in removed)
    projection: dict[str, object] = (
        {
            "entries": projected,
            "claims": [claims._claim_body_v2(item) for item in saved],
            "text": text,
        }
        if eligible_only
        else {}
    )
    return Candidate(saved, entries, omitted, projection, text)


def _attachment_pins(
    entries: list[dict[str, Any]],
    resolver: evidence_resolver.Resolver,
) -> list[claims.PinnedRun]:
    resolved = []
    for entry in entries:
        if (typed := entry.get("typed_result")) is None:
            continue
        for pin in typed["sourcePins"]:
            issuer, folder, digest = pin.get("issuerKey"), pin.get("folder"), pin.get("digest")
            private = entry["source_label"] == "private" or pin.get("label") == "private"
            if not isinstance(issuer, str):
                resolver.issues["attachment"] = "provenance_mismatch"
            elif isinstance(folder, str) and isinstance(digest, str) and folder and digest:
                if verified := resolver.attachment(folder, digest, issuer, private=private):
                    resolved.append(verified)
            elif folder or digest:
                resolver.issues["attachment"] = "provenance_mismatch"
            else:
                resolver.attachment_scope(issuer, None, private=private)
    return resolved


def _check_evidence(
    edition: Edition,
    candidate: Candidate,
    resolver: evidence_resolver.Resolver,
) -> claims.Sheet:
    sourced = [item.run for item in candidate.saved if isinstance(item, claims.Sourced)]
    resolver.read_authority()
    resolver.scope(edition.version.issuers)
    pinned = list(dict.fromkeys(sourced + _attachment_pins(candidate.entries, resolver)))
    snapshot = resolver.snapshot()
    if snapshot is not None and snapshot not in pinned:
        pinned.append(snapshot)
    canonical = tuple(
        replace(item, issuer=issuer_grant_key(item.issuer))
        if isinstance(item, claims.Sourced | claims.Derived)
        else item
        for item in candidate.saved
    )
    return claims.Sheet(
        None,
        (edition.idea.title, candidate.text),
        canonical,
        "",
        pinned_runs=tuple(pinned),
    )


def _mnpi(db: sqlite3.Connection, edition: Edition, entries: list[dict[str, Any]]) -> bool:
    if edition.note.mnpi_label == "private":
        return False
    body = f"{edition.idea.title}\n{edition.version.text}".encode()
    return (
        any(entry["source_label"] == "private" for entry in entries)
        or files._note_scan_lock(db, edition.note.idea_id) is not None
        or file_classifier.classify_bytes("note.txt", body)[0] == "marker_hit"
    )


def _audience(
    grant: authority.Grant | None,
    edition: Edition,
    request: Request,
) -> tuple[tuple[int, ...], bool]:
    owner = edition.note.owner_id
    if grant is None or owner not in grant.allowed_authors:
        return (owner,), False
    if request.audience is not None:
        if not set(request.audience).issubset(grant.allowed_audience):
            raise Refused(422, "audience_not_in_grant")
        intended = request.audience
    else:
        intended = grant.allowed_audience if edition.note.mnpi_label == "public" else (owner,)
    return intended, authority.permits(grant, owner, intended)


def _issue(code: str, subject: str = "") -> dict[str, str]:
    messages = {
        authority.HELD: "Publication is held pending owner authority.",
        "mnpi_breach": "The intended audience cannot read all of this evidence.",
        "resolver_unavailable": "The publication evidence store is unavailable.",
        "unsupported_operation": "This calculation is outside the publication policy.",
        "unverified_snapshot": "The linked Snapshot could not be verified.",
        "ambiguous_source": "More than one published fact matches the source.",
        "provenance_mismatch": "The claim does not match the sealed evidence.",
    }
    return {
        "code": code,
        "subject": subject,
        "message": messages.get(code, "Publication check failed."),
    }


def _claim_display(item: claims.Evaluated) -> dict[str, object]:
    claim = item.claim
    kind = (
        "Cited"
        if isinstance(claim, claims.Sourced)
        else ("Derived" if isinstance(claim, claims.Derived) else "Analyst")
    )
    status = "mismatch" if item.reason else "unchecked" if kind == "Analyst" else "verified"
    return {
        "id": claim.id,
        "kind": kind,
        "label": claim.id,
        "status": status,
        "detail": _issue(claims.PROVENANCE_MISMATCH)["message"] if item.reason else "",
    }


@dataclass(frozen=True)
class Preview:
    body: dict[str, Any]
    candidate: Candidate
    audience: tuple[int, ...]
    available: tuple[int, ...]
    expires_at: datetime | None


@dataclass(frozen=True)
class Evaluation:
    inventory: tuple[claims.Evaluated, ...]
    blockers: list[dict[str, str]]
    pins: list[dict[str, str]]
    digest: str | None
    advisories: list[dict[str, str]]
    resolver_status: str


def _evaluate(
    db: sqlite3.Connection,
    edition: Edition,
    candidate: Candidate,
    policy: claims_policy.PolicyV2,
    resolver: evidence_resolver.Resolver,
) -> Evaluation:
    sheet = _check_evidence(edition, candidate, resolver)
    inventory = claims.evaluate_v2(sheet, policy.operations, edition.note.owner_id, resolver)
    blockers = [_issue(code, subject) for subject, code in resolver.issues.items()]
    if _mnpi(db, edition, candidate.entries):
        blockers.insert(0, _issue("mnpi_breach"))
    if resolver.unavailable:
        blockers.insert(0, _issue("resolver_unavailable"))
    blockers.extend(
        _issue(code, subject) for code, subject in claims_policy._publish_reasons(inventory)
    )
    digest = claims.content_digest_v2(
        sheet,
        inventory,
        policy_digest=policy.policy_digest,
        signer_id=edition.note.owner_id,
    )
    _, advisories = claims_policy._prose_passages(sheet, policy.unchecked_prose_label)
    advisories.extend(
        ("analyst_override", item.claim.id)
        for item in inventory
        if isinstance(item.claim, claims.Accepted)
    )
    status = "unavailable" if resolver.unavailable else "ready" if sheet.pinned_runs else "empty"
    return Evaluation(
        inventory,
        blockers,
        [asdict(pin) for pin in sheet.pinned_runs],
        digest,
        [{"code": code, "subject": subject} for code, subject in advisories],
        status,
    )


def preview(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    edition: Edition,
    request: Request,
    venue: Venue,
) -> Preview:
    if request.rev != edition.idea.rev or edition.note.status not in ("draft", "in_review"):
        raise Refused(409, "revision_conflict")
    grant = authority.active_grant(host, config=venue.config, now=venue.clock())
    intended, active = _audience(grant, edition, request)
    try:
        candidate = _candidate(iq, edition, request.eligible_only)
    except (ValueError, TypeError, KeyError):
        raise Refused(422, "provenance_mismatch") from None
    result = Evaluation((), [_issue(authority.HELD)], [], None, [], "empty")
    if active and grant is not None:
        with evidence_resolver.resolve(venue.evidence, host, edition.note, intended) as resolver:
            result = _evaluate(iq, edition, candidate, grant.policy, resolver)
    return _preview_body(
        result, (edition, request), candidate, venue.config, (grant, intended, active)
    )


def _bound_digest(
    edition: Edition,
    candidate: Candidate,
    result: Evaluation,
    audience: Sequence[int],
) -> str:
    projection = candidate.projection
    return _digest(
        {
            "claims": result.digest,
            "entries": [] if projection else candidate.entries,
            "savedClaims": []
            if projection
            else [claims._claim_body_v2(item) for item in candidate.saved],
            "projection": projection,
            "omissions": candidate.omissions if projection else [],
            "audience": audience,
            "snapshot": [edition.note.snapshot_revision_id, edition.note.snapshot_html_sha256],
        }
    )


def _preview_body(
    result: Evaluation,
    draft: tuple[Edition, Request],
    candidate: Candidate,
    config: authority.PublicationConfig,
    scope: tuple[authority.Grant | None, tuple[int, ...], bool],
) -> Preview:
    edition, request = draft
    grant, intended, active = scope
    blockers = result.blockers.copy()
    if candidate.omissions and not request.eligible_only:
        index = next(
            (i for i, item in enumerate(blockers) if item["code"] == "provenance_mismatch"),
            len(blockers),
        )
        blockers.insert(index, _issue("unsupported_operation"))
    omitted = candidate.omissions if request.eligible_only else []
    content = (
        None
        if result.digest is None or blockers
        else _bound_digest(edition, candidate, result, intended)
    )
    policy = claims_policy.SHIPPED_V2.policy_digest
    available = (
        grant.allowed_audience
        if grant is not None and edition.note.owner_id in grant.allowed_authors
        else (edition.note.owner_id,)
    )
    body = {
        "authorityState": authority.CONTROLLED_PROOF if active else "held",
        "authorityReasons": [] if active else [authority.HELD],
        "resolverStatus": result.resolver_status,
        "eligible": not blockers,
        "blockingReasons": blockers,
        "claims": [_claim_display(item) for item in result.inventory],
        "unsupportedOperations": [
            item | {"reason": "unsupported_operation"} for item in candidate.omissions
        ],
        "omittedOperations": omitted,
        "canPreviewEligibleRowsOnly": bool(candidate.omissions),
        "advisories": result.advisories,
        "uncheckedProse": bool(result.advisories),
        "intendedAudience": list(intended),
        "previewDigest": _digest(
            [
                edition.note.idea_id,
                request.rev,
                policy,
                content,
                intended,
                request.eligible_only,
                blockers,
                asdict(config),
            ]
        ),
        "trace": {
            "policyDigest": policy,
            "contentDigest": content,
            "buildSha": config.build_sha,
            "venue": config.venue,
            "pins": result.pins,
        },
    }
    return Preview(body, candidate, intended, available, grant.expires_at if grant else None)


def _set_operation_status(db: sqlite3.Connection, key: str, status: str, stamp: str) -> None:
    db.execute(
        "UPDATE pub_operations SET status = ?, updated_at = ? "
        "WHERE operation_id = ? AND status = 'committed_iq'",
        (status, stamp, key),
    )


def _project_text(edition: Edition, projection: Mapping[str, Any]) -> thesis.ThesisVersion:
    return replace(edition.version, text=projection.get("text", edition.version.text))


def _write_edition(
    iq: sqlite3.Connection,
    edition: Edition,
    request: Request,
    check: Preview,
    stamp: str,
) -> None:
    if not check.body["eligible"]:
        code = check.body["blockingReasons"][0]["code"]
        extra = (
            {
                "unsupportedOperations": check.body["unsupportedOperations"],
                "canPreviewEligibleRowsOnly": True,
            }
            if code == "unsupported_operation"
            else {}
        )
        raise Refused(422, code, **extra)
    if request.preview_digest is not None and not hmac.compare_digest(
        check.body["previewDigest"],
        request.preview_digest,
    ):
        raise Refused(409, "preview_conflict")
    trace = check.body["trace"]
    notes._supersede(iq, edition.note, stamp)
    notes._set_status(iq, edition.note.idea_id, "published", stamp)
    iq.execute(
        """INSERT INTO pub_operations (operation_id, note_id, actor_id, expected_rev,
           audience_json, eligible_rows_only, policy_digest, content_digest, payload_digest,
           omissions_json, projection_json, pins_json, status, published_at, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'committed_iq', ?, ?, ?)""",
        (
            request.key(edition),
            edition.note.idea_id,
            edition.note.owner_id,
            request.rev,
            authority.canonical_json(check.audience),
            int(request.eligible_only),
            trace["policyDigest"],
            trace["contentDigest"],
            _digest(asdict(request)),
            authority.canonical_json(check.body["omittedOperations"]),
            authority.canonical_json(check.candidate.projection),
            authority.canonical_json(trace["pins"]),
            stamp,
            stamp,
            stamp,
        ),
    )


def _recoverable(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    edition: Edition,
    operation: sqlite3.Row,
    venue: Venue,
) -> bool:
    audience = json.loads(operation["audience_json"])
    candidate = _candidate(iq, edition, bool(operation["eligible_rows_only"]))
    with evidence_resolver.resolve(venue.evidence, host, edition.note, audience) as resolver:
        evaluated = _evaluate(iq, edition, candidate, claims_policy.SHIPPED_V2, resolver)
    # The recorded grant authorised the committed edition. Live source and reader
    # rights control whether its still-missing receipt may be delivered.
    if evaluated.resolver_status == "unavailable":
        raise Refused(422, "resolver_unavailable")
    return (
        not evaluated.blockers
        and venue.attachment_access(edition.note.idea_id)
        and _bound_digest(edition, candidate, evaluated, audience) == operation["content_digest"]
    )


def _recover(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    edition: Edition,
    operation: sqlite3.Row,
    venue: Venue,
    stamp: str,
) -> bool:
    iq, host = stores
    status, key = operation["status"], operation["operation_id"]
    if status != "committed_iq":
        return False
    if edition.note.status != "published":
        _set_operation_status(iq, key, "delivery_withheld", stamp)
        return True
    if notes.has_publication_receipt(host, edition.note.idea_id):
        return False
    if not _recoverable(iq, host, edition, operation, venue):
        _set_operation_status(iq, key, "delivery_withheld", stamp)
        return False
    version = _project_text(edition, json.loads(operation["projection_json"]))
    notes._record_publication(host, edition.note, edition.idea, version, operation["published_at"])
    # Leave status committed_iq until the host transaction is durable.
    return False


def publish(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    request: Request,
    venue: Venue,
    load: Callable[[], Edition],
) -> bool:
    """Commit IQ authority while holding the host's activation lock, then deliver."""
    with ExitStack() as host_lock:
        with write_transaction(iq):
            edition = load()
            key = request.key(edition)
            existing = notes.publication_operation(iq, operation_id=key)
            if existing is not None and (
                existing["note_id"] != edition.note.idea_id
                or existing["payload_digest"] != _digest(asdict(request))
            ):
                raise Refused(409, "operation_conflict")
            host_lock.enter_context(write_transaction(host))
            stamp = utc_text(venue.clock())
            version = edition.version
            if existing is None:
                if not venue.attachment_access(edition.note.idea_id):
                    raise Refused(404, "not_found")
                check = preview(iq, host, edition, request, venue)
                now = venue.clock()
                if (
                    check.body["eligible"]
                    and check.expires_at is not None
                    and now >= check.expires_at
                ):
                    raise Refused(422, authority.HELD)
                stamp = utc_text(now)
                _write_edition(iq, edition, request, check, stamp)
                version = _project_text(edition, check.candidate.projection)
                conflict = False
            else:
                conflict = _recover((iq, host), edition, existing, venue, stamp)
        if existing is None:
            notes._record_publication(host, edition.note, edition.idea, version, stamp)
    if conflict:
        raise Refused(409, "revision_conflict")
    if notes.has_publication_receipt(host, edition.note.idea_id):
        with write_transaction(iq):
            _set_operation_status(iq, key, "receipt_recorded", stamp)
    return existing is not None


def progress(
    host: sqlite3.Connection,
    edition: Edition,
    operation: sqlite3.Row,
) -> dict[str, object]:
    status = notes.publication_delivery(host, edition.note.idea_id, operation)
    pending = status == "publication_recorded_delivery_pending"
    return {
        "publicationStatus": status,
        "pendingOperationId": operation["operation_id"] if pending else None,
        "publicationReceipt": None
        if pending
        else {
            "authorId": operation["actor_id"],
            "publishedAt": operation["published_at"],
            "eligibleRowsOnly": bool(operation["eligible_rows_only"]),
            "omittedOperations": json.loads(operation["omissions_json"]),
            "intendedAudience": json.loads(operation["audience_json"]),
            "trace": {
                "operationId": operation["operation_id"],
                "policyDigest": operation["policy_digest"],
                "contentDigest": operation["content_digest"],
                "pins": json.loads(operation["pins_json"]),
            },
        },
    }
