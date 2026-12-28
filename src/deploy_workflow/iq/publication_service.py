"""Evaluate, commit, and reconcile immutable IQ note editions."""

import hashlib
import hmac
import json
import re
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, NamedTuple, cast

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import (
    claims,
    claims_policy,
    cohort_compare,
    evidence_resolver,
    file_classifier,
    files,
    note_assembly,
    notes,
    theme_claims,
    thesis,
    workbench_schema,
)
from deploy_workflow.iq import monitoring_lineage as lineage
from deploy_workflow.iq import publication_authority as authority
from deploy_workflow.iq.monitoring_schema import has_monitoring_tables
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import (
    AuthorityUnavailableError,
    issuer_grant_key,
)
from deploy_workflow.storage_core.publications import ResearchNoteDto

if TYPE_CHECKING:
    from deploy_workflow.iq.review_queue import ProjectedOverlay

_OMIT = "Omitted from eligible-rows-only publication (median is outside v2 policy)"
_OMIT_SYNTHESIS = (
    "Synthesis text omitted from eligible-rows-only publication "
    "(cohort medians are outside v2 policy)."
)
_OPERATIONS = claims_policy.SHIPPED_V2.operations
_GROUPS = ("subjectIncluded", "peersOnly")
_OUTSIDE_POLICY = {
    "fittedLine": "fitted_line",
    "fitted_line": "fitted_line",
    "scenario": "scenario",
}
_DIGEST = re.compile(r"[0-9a-f]{64}")
_OPERATION_ID = re.compile(r"[!-~]{1,160}")
_LEGACY_PREFIX = "legacy:"
_KEY_SEPARATOR = "\x1f"  # Outside the client token alphabet, including on older operation rows.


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
    recovery_attachment_access: Callable[[int], bool]
    initial_attachment_access: Callable[[int], bool]


def account_labels(venue: Venue, ids: Sequence[int]) -> dict[int, str]:
    labels: dict[int, str] = {}
    for account in venue.label_accounts(ids):
        account_id, label = account.get("id"), account.get("label")
        if (
            isinstance(account_id, int)
            and isinstance(label, str)
            and label.strip()
            and not re.search(r"[@/\\]|host_private|accounts\.db", label, re.IGNORECASE)
        ):
            labels[account_id] = label
    return labels


def account_label(venue: Venue, account_id: int, *, default: str = "Named reader") -> str:
    return account_labels(venue, (account_id,)).get(account_id, default)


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
        if isinstance(operation, str) and operation.startswith(_LEGACY_PREFIX):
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

    def client_id(self, edition: Edition) -> str:
        if self.operation_id is not None:
            return self.operation_id
        implicit = _digest([edition.note.idea_id, edition.note.owner_id, self.rev])
        return _LEGACY_PREFIX + implicit

    def key(self, edition: Edition) -> str:
        return f"{edition.note.owner_id}{_KEY_SEPARATOR}{self.client_id(edition)}"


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


def _answer_fields(value: object) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if "answer" in value:
            yield value
        for item in value.values():
            yield from _answer_fields(item)
    elif isinstance(value, list):
        for item in value:
            yield from _answer_fields(item)


def _linked_joint_operations(
    db: sqlite3.Connection, note_id: int
) -> dict[tuple[str, int], set[str]]:
    result: dict[tuple[str, int], set[str]] = {}
    for row in note_assembly._linked_results(db, note_id):
        if (
            row["kind"] != "comparison"
            or row["session_id"] != row["kept_session"]
            or row["message_id"] != row["kept_message"]
            or row["step_id"] != cohort_compare.JOINT_STEP
        ):
            continue
        payload = json.loads(row["payload_json"])
        if not isinstance(payload, dict):
            raise TypeError("Invalid linked comparison payload.")
        if payload.get("state") == "pending":
            continue
        key = (row["session_id"], row["message_id"])
        result.setdefault(key, set()).update(_present_operations(payload) | {"joint_synthesis"})
    return result


def _entry_operations(
    entry: dict[str, Any],
    *,
    eligible_only: bool,
    linked_joint: Mapping[tuple[str, int], set[str]],
) -> list[str]:
    typed = entry.get("typed_result")
    if typed is None:
        key = (entry["source_session_id"], entry["source_message_id"])
        return sorted(linked_joint.get(key, ()))
    operations = _present_operations(typed)
    if typed.get("variant") == "joint" and (
        eligible_only or any(item["answer"] for item in _answer_fields(typed))
    ):
        operations.add("joint_synthesis")
    return sorted(operations)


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


def _omit_joint_answers(structured: dict[str, Any], binding: dict[str, Any]) -> None:
    structured["answer"] = _OMIT_SYNTHESIS
    for parent in structured.get("parentResults", ()):
        parent["answer"] = _OMIT_SYNTHESIS
    for container in _answer_fields([structured, binding]):
        container["answer"] = _OMIT_SYNTHESIS


def _project_entry(entry: dict[str, Any], omitted: list[str]) -> dict[str, Any] | None:
    if not omitted:
        return entry
    if "typed_result" not in entry:
        if "fitted_line" in omitted or "scenario" in omitted:
            return None
        return entry | {"body": _OMIT_SYNTHESIS}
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
        if typed["variant"] == "joint":
            if matrix:
                typed["structured"]["comparison"] = projected
        else:
            typed["structured"] = projected
    binding = cast(dict[str, Any], _without_medians(typed["claimBinding"]))
    if "joint_synthesis" in omitted:
        _omit_joint_answers(typed["structured"], binding)
    return entry | {
        "typed_result": typed
        | {
            "claimBinding": {**binding, "omittedOperations": omitted},
        }
    }


type _Span = tuple[int, int, str]


def _overlaps(start: int, end: int, spans: Sequence[_Span]) -> bool:
    return any(start < right and left < end for left, right, _ in spans)


def _greedy_spans(text: str, groups: Mapping[str, list[str]]) -> list[_Span] | None:
    spans: list[_Span] = []
    for body, replacements in groups.items():
        assigned: list[_Span] = []
        cursor = 0
        for replacement in replacements:
            while (start := text.find(body, cursor)) != -1:
                end = start + len(body)
                if not _overlaps(start, end, spans):
                    assigned.append((start, end, replacement))
                    cursor = end
                    break
                cursor = start + 1
            else:
                return None
        spans.extend(assigned)
    return spans


def _find_spans(text: str, body: str, replacement: str, offset: int) -> Iterator[_Span]:
    while (start := text.find(body, offset)) != -1:
        yield start, start + len(body), replacement
        offset = start + 1


def _search_spans(text: str, groups: Mapping[str, list[str]]) -> list[_Span] | None:
    # Identical bodies are interchangeable. Try their occurrences in order to
    # avoid exploring permutations of the same assignment.
    ordered = [(body, value) for body, values in groups.items() for value in values]
    choices = [_find_spans(text, *ordered[0], 0)]
    spans: list[_Span] = []
    for _ in range(1000):
        if not choices:
            break
        if (span := next(choices[-1], None)) is None:
            choices.pop()
            if spans:
                spans.pop()
            continue
        if _overlaps(span[0], span[1], spans):
            continue
        spans.append(span)
        position = len(spans)
        if position == len(ordered):
            return spans
        body, value = ordered[position]
        offset = span[1] if body == ordered[position - 1][0] else 0
        choices.append(_find_spans(text, body, value, offset))
    return None


def _replace_spans(text: str, replacements: Sequence[tuple[str, str]]) -> str:
    """Assign every kept passage a disjoint span in the original edition text."""
    if not replacements:
        return text
    groups: dict[str, list[str]] = {}
    for body, replacement in replacements:
        if not body:
            raise ValueError("Kept passage could not be matched cleanly for redaction.")
        groups.setdefault(body, []).append(replacement)
    groups = dict(sorted(groups.items(), key=lambda item: (text.count(item[0]), -len(item[0]))))
    spans = _greedy_spans(text, groups)
    if spans is None and len(groups) > 1:
        spans = _search_spans(text, groups)
    if spans is None:
        raise ValueError("Kept passage could not be matched cleanly for redaction.")

    parts: list[str] = []
    cursor = 0
    for start, end, replacement in sorted(spans):
        parts.extend((text[cursor:start], replacement))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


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
    linked_joint = (
        _linked_joint_operations(db, edition.note.idea_id)
        if any("typed_result" not in entry for entry in entries)
        else {}
    )
    projected = []
    replacements: list[tuple[str, str]] = []
    removed = {item["id"] for item in omitted}
    for entry in entries:
        names = _entry_operations(entry, eligible_only=eligible_only, linked_joint=linked_joint)
        body = entry["body"]
        label = (
            "Kept joint cohort synthesis."
            if "typed_result" not in entry and "joint_synthesis" in names
            else body
        )
        omitted.extend(_operation(str(entry["id"]), name, label) for name in names)
        if not eligible_only:
            continue
        kept = _project_entry(entry, names)
        if kept is None:
            replacements.append((body, ""))
            continue
        projected.append(kept)
        if kept["body"] != body:
            replacements.append((body, kept["body"]))
    text = _replace_spans(edition.version.text, replacements)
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
    resolved: list[claims.PinnedRun] = []
    for entry in entries:
        if (typed := entry.get("typed_result")) is None:
            continue
        pins = _comparison_pins(typed["sourcePins"], entry["source_label"], resolver)
        if typed["kind"] == "comparison":
            _check_comparison(_matrix(typed), typed["claimBinding"], pins, resolver)
        resolved.extend(pins.values())
    return resolved


def _comparison_pins(
    source_pins: list[dict[str, Any]],
    label: str,
    resolver: evidence_resolver.Resolver,
) -> dict[str, claims.PinnedRun]:
    resolved: dict[str, claims.PinnedRun] = {}
    for pin in source_pins:
        issuer, folder, digest = pin.get("issuerKey"), pin.get("folder"), pin.get("digest")
        private = label == "private" or pin.get("label") == "private"
        if not isinstance(issuer, str):
            resolver.issues.setdefault("attachment", "provenance_mismatch")
        elif isinstance(folder, str) and isinstance(digest, str) and folder and digest:
            if verified := resolver.attachment(folder, digest, issuer, private=private):
                key = issuer_grant_key(issuer)
                if key in resolved:
                    resolver.issues.setdefault("attachment", "provenance_mismatch")
                resolved[key] = verified
        elif folder or digest:
            resolver.issues.setdefault("attachment", "provenance_mismatch")
        else:
            resolver.attachment_scope(issuer, None, private=private)
    return resolved


def _check_comparison(
    matrix: Mapping[str, Any],
    binding: Mapping[str, Any],
    pins: Mapping[str, claims.PinnedRun],
    resolver: evidence_resolver.Resolver,
) -> None:
    if not matrix:  # A joint synthesis may have no numerical comparison.
        return
    rows, basis, bound = matrix.get("rows"), matrix.get("basis"), binding.get("claims")
    if (
        not isinstance(rows, list)
        or not isinstance(basis, dict)
        or not isinstance(bound, list)
        or any(not isinstance(row, dict) for row in rows + bound)
    ):
        resolver.issues.setdefault("attachment", "provenance_mismatch")
        return
    fields = ("issuerId", "sourceRef", "value", "display", "eligible")
    if binding.get("basis") != basis or [tuple(row.get(key) for key in fields) for row in rows] != [
        tuple(row.get(key) for key in fields) for row in bound
    ]:
        resolver.issues.setdefault("attachment", "provenance_mismatch")
    for row in rows:
        if row.get("value") is not None:
            issuer = row.get("issuerId")
            pin = pins.get(issuer_grant_key(issuer)) if isinstance(issuer, str) else None
            resolver.comparison_row(pin, row, basis)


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
        "source_access_revoked": "Access to a required source has been revoked.",
        "unsupported_operation": "This calculation is outside the publication policy.",
        "unverified_snapshot": "The linked Snapshot could not be verified.",
        "ambiguous_source": "More than one published fact matches the source.",
        "provenance_mismatch": "The claim does not match the sealed evidence.",
        "unresolved_recipient": (
            "Every intended recipient must resolve to an identifiable account before publication."
        ),
    }
    return {
        "code": code,
        "subject": subject,
        "message": messages.get(code, "Publication check failed."),
    }


def _claim_display(item: claims.Evaluated) -> dict[str, object]:
    claim = item.claim
    if isinstance(claim, claims.Sourced):
        kind, label = "Cited", claim.display_text or f"{claim.metric}: {claim.value}"
    elif isinstance(claim, claims.Derived):
        kind, label = "Derived", claim.display_text or f"{claim.metric}: {claim.result}"
    else:
        kind, label = "Analyst", claim.statement
    status = "mismatch" if item.reason else "unchecked" if kind == "Analyst" else "verified"
    return {
        "id": claim.id,
        "kind": kind,
        "label": label,
        "status": status,
        "detail": _issue(claims.PROVENANCE_MISMATCH)["message"] if item.reason else "",
    }


@dataclass(frozen=True)
class Preview:
    body: dict[str, Any]
    candidate: Candidate
    audience: tuple[int, ...]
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
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    edition: Edition,
    request: Request,
    venue: Venue,
    *,
    evidence_unavailable: bool = False,
) -> Preview:
    iq, host = stores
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
        if evidence_unavailable:
            result = Evaluation(
                (), [_issue("resolver_unavailable", "evidence")], [], None, [], "unavailable"
            )
        else:
            with evidence_resolver.resolve(
                venue.evidence, host, edition.note, intended
            ) as resolver:
                result = _evaluate_preview(iq, edition, candidate, grant.policy, resolver)
    return _preview_body(
        result,
        (edition, request, evidence_unavailable),
        candidate,
        venue,
        (grant, intended, active),
    )


def _evaluate_preview(
    iq: sqlite3.Connection,
    edition: Edition,
    candidate: Candidate,
    policy: claims_policy.PolicyV2,
    resolver: evidence_resolver.Resolver,
) -> Evaluation:
    from deploy_workflow.iq import edition_rights

    result = _evaluate(iq, edition, candidate, policy, resolver)
    entries = cast(list[dict[str, Any]], candidate.projection.get("entries", candidate.entries))
    folders = {pin["run_id"] for pin in result.pins} | {pin.run_id for pin in resolver.runs}
    try:
        revoked = not resolver.unavailable and edition_rights.author_source_revoked(
            edition, candidate.projection, resolver
        )
    except AuthorityUnavailableError as error:
        resolver._fault(error)
        result.blockers.insert(0, _issue("resolver_unavailable"))
        return replace(result, resolver_status="unavailable")
    if revoked or not edition_rights.publication_sources_available(
        (iq, resolver.host, resolver.config),
        edition.note.idea_id,
        entries,
        folders,
    ):
        result.blockers.insert(0, _issue("source_access_revoked"))
    elif any(run is None for run in resolver.runs.values()):
        # Keep the resolver's existing publish refusal code for an unverifiable pin.
        result.blockers.append(_issue("source_access_revoked"))
    return result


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
    draft: tuple[Edition, Request, bool],
    candidate: Candidate,
    venue: Venue,
    scope: tuple[authority.Grant | None, tuple[int, ...], bool],
) -> Preview:
    edition, request, evidence_unavailable = draft
    grant, intended, active = scope
    config = venue.config
    blockers = result.blockers.copy()
    available = (
        grant.allowed_audience
        if grant is not None and edition.note.owner_id in grant.allowed_authors
        else (edition.note.owner_id,)
    )
    names = venue.label_accounts(tuple(sorted(set(available) | set(intended))))
    if set(intended).difference(account["id"] for account in names):
        blockers.insert(0, _issue("unresolved_recipient", "audience"))
    if candidate.omissions and not request.eligible_only:
        index = next(
            (i for i, item in enumerate(blockers) if item["code"] == "provenance_mismatch"),
            len(blockers),
        )
        blockers.insert(index, _issue("unsupported_operation"))
    # Report operation kinds without disclosing kept passages before attachment access is known.
    unsupported = [
        item
        | {
            "reason": "unsupported_operation",
            "label": item["operation"] if evidence_unavailable else item["label"],
        }
        for item in candidate.omissions
    ]
    omitted = candidate.omissions if request.eligible_only and not evidence_unavailable else []
    content = (
        None
        if result.digest is None or blockers
        else _bound_digest(edition, candidate, result, intended)
    )
    policy = claims_policy.SHIPPED_V2.policy_digest
    body = {
        "authorityState": authority.CONTROLLED_PROOF if active else "held",
        "authorityReasons": [] if active else [authority.HELD],
        "resolverStatus": result.resolver_status,
        "eligible": not blockers,
        "blockingReasons": blockers,
        "claims": [_claim_display(item) for item in result.inventory],
        "unsupportedOperations": unsupported,
        "omittedOperations": omitted,
        "canPreviewEligibleRowsOnly": bool(candidate.omissions),
        "advisories": result.advisories,
        "uncheckedProse": bool(result.advisories),
        "intendedAudience": list(intended),
        "availableAudience": [account for account in names if account["id"] in available],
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
    return Preview(body, candidate, intended, grant.expires_at if grant else None)


def _set_operation_status(db: sqlite3.Connection, key: str, status: str, stamp: str) -> None:
    db.execute(
        "UPDATE pub_operations SET status = ?, updated_at = ? "
        "WHERE operation_id = ? AND status = 'committed_iq'",
        (status, stamp, key),
    )


def _project_text(edition: Edition, projection: Mapping[str, Any]) -> thesis.ThesisVersion:
    return replace(edition.version, text=projection.get("text", edition.version.text))


type _DB = sqlite3.Connection
type _Fields = dict[str, Any]
type _Order = tuple[int, int, str, str, str, str]
type _Overlay = dict[str, tuple[_Fields, list[_Fields]]]
type _Step = tuple[_Order, int | None, dict[str, _Fields]]


def _proof(iq: _DB, note: int, raw: str) -> dict[str, _Fields]:
    sql = "SELECT addressed_event_ids_json FROM monitoring_publish_ops WHERE note_id = ?"
    bindings = json.loads(next(iq.execute(sql, (note,)), ("[]",))[0])
    verdicts = json.loads(raw)
    if not isinstance(verdicts, list) or not isinstance(bindings, list):
        raise ValueError("Malformed receipt verdicts")
    result: dict[str, _Fields] = {}
    keys = ("event_id", "expected_rev", "evidence_digest", "pin_digest")
    for binding, verdict in zip(bindings, verdicts, strict=True):
        allowed = verdict["authorized_at_receipt"]
        expected = {k: binding[k] for k in keys} | {"authorized_at_receipt": allowed}
        if type(allowed) is not bool or verdict != expected:
            raise ValueError("Mismatched receipt verdict")
        result[binding["event_id"]] = binding | verdict
    return result


def _steps(iq: _DB, host: _DB, root: int) -> Iterator[_Step]:
    sql = """SELECT seq, note_id, kind, operation_id, recorded_at, event_verdicts_json
             FROM note_lineage_order WHERE lineage_root_id=? ORDER BY seq"""
    orders = cast("list[_Order]", list(map(tuple, host.execute(sql, (root,)))))
    editions = {e.note_id: e.status for e in lineage._receipted_editions(iq, host, root)}
    unordered = editions.keys() - {n for _, n, kind, *_ in orders if kind == "receipt"}
    withdrawn = {n for _, n, kind, *_ in orders if kind == "withdrawal"}
    if len(unordered) > 1 or withdrawn != {n for n, s in editions.items() if s == "withdrawn"}:
        raise ValueError("Unproven lineage order")
    tip = next(iter(unordered), None)
    for order in orders:
        _, note, kind, _, _, raw = order
        if kind == "withdrawal":
            yield order, note, {}
            tip = None if tip == note else tip
        elif note in editions and (tip is None or lineage.is_ancestor(iq, tip, note)):
            op = notes.publication_operation(iq, note)
            if op is not None and op["operation_id"] != order[3]:
                raise ValueError("Mismatched receipt operation")
            yield order, tip, _proof(iq, note, raw)
            tip = note
        else:
            raise ValueError("Unproven publication order")


def _event_projection(iq: _DB, identity: str, steps: list[_Step]) -> tuple[_Fields, list[_Fields]]:
    sql = """SELECT *, json_extract(detail_json,'$.host_seq') AS seq,
                    json_extract(detail_json,'$.new_rev') AS rev,
                    json_extract(detail_json,'$.transition_key') AS step
             FROM review_event_history WHERE event_id=? ORDER BY seq,id"""
    facts = list(map(dict, iq.execute(sql, (identity,))))
    if not facts or any(type(h["seq"]) is not int or type(h["rev"]) is not int for h in facts):
        raise ValueError("Unordered review history")
    latest, applied = facts[-1]["rev"], {row["step"] for row in facts}
    patch, extra = {}, []
    for (seq, note, kind, key, stamp, _), predecessor, proofs in steps:
        step = f"{kind}:{seq}:{note}"
        if step in applied:
            continue
        prior = max((h for h in facts if h["seq"] < seq), key=lambda h: h["rev"], default=None)
        proof = proofs.get(identity, {})
        if prior is None:
            if proof:
                raise ValueError("Missing pre-receipt history")
            continue
        status, rev = prior["to_status"], prior["rev"]
        moved = status == "open" and prior["note_id"] == predecessor
        if not moved and not proof:
            continue
        revised = moved and _matches(proof, predecessor, rev)
        target = "withdrawn" if kind == "withdrawal" else "revised" if revised else status
        outcome = "skipped_mismatch" if proof and not revised else "carried"
        detail = {
            "transition_key": step, "host_seq": seq, "operation_id": key,
            "outcome": target if target != status else outcome, "prev_rev": rev,
            "observed_rev_at_receipt": rev, "new_rev": rev + int(moved),
            "expected_rev": proof.get("expected_rev"),
            "authorized_at_receipt": proof.get("authorized_at_receipt"),
        }
        row = {
            "from_status": status, "to_status": target, "note_id": note, "recorded_at": stamp,
            "detail_json": authority.canonical_json(detail),
        }
        extra.append(row)
        if moved:
            facts.append(row | {"seq": seq, "rev": rev + 1})
            if rev >= latest:
                patch = {
                    "status": target, "current_note_id": note, "event_rev": rev + 1,
                    "updated_at": stamp, "closed_at": None if target == "open" else stamp,
                    "disposition_note_id": None if target == "open" else note,
                }
    return patch, extra


def _matches(proof: _Fields, predecessor: int | None, rev: int) -> bool:
    return (proof.get("authorized_at_receipt") is True and proof.get("expected_rev") == rev
            and proof.get("predecessor_id") == predecessor)


def _project(iq: _DB, root: int, steps: list[_Step]) -> _Overlay:
    sql = "SELECT event_id FROM review_events WHERE lineage_root_id=?"
    return {eid: _event_projection(iq, eid, steps) for (eid,) in iq.execute(sql, (root,))}


def project_lineage_chronology(iq: _DB, host: _DB, root_id: int) -> "ProjectedOverlay":
    with read_transaction(iq), read_transaction(host):
        if has_monitoring_tables(iq):
            return _project(iq, root_id, list(_steps(iq, host, root_id)))
    return {}


def reconcile_lineage_chronology(iq: _DB, host: _DB, root_id: int, now: datetime) -> bool:
    from deploy_workflow.iq import monitoring_job

    if not has_monitoring_tables(iq) or not lineage.monitoring_writes_enabled(host):
        return True
    try:
        steps = list(_steps(iq, host, root_id))
        overlay = _project(iq, root_id, steps)
    except (KeyError, TypeError, ValueError):
        return False
    for (_, note, kind, key, stamp, _), _, _ in steps:
        if kind == "receipt":
            _set_operation_status(iq, key, "receipt_recorded", stamp)
            sql = "UPDATE monitoring_publish_ops SET handover_completed=1 WHERE note_id=?"
            iq.execute(sql, (note,))
    for event, (patch, extra) in overlay.items():
        if patch:
            sql = """UPDATE review_events SET status=:status, current_note_id=:current_note_id,
                     event_rev=:event_rev, updated_at=:updated_at, closed_at=:closed_at,
                     disposition_note_id=:disposition_note_id WHERE event_id=:event"""
            iq.execute(sql, patch | {"event": event})
        sql = """INSERT INTO review_event_history
                 (event_id, from_status, to_status, note_id, detail_json, recorded_at)
                 VALUES (:event, :from_status, :to_status, :note_id, :detail_json, :recorded_at)"""
        iq.executemany(sql, (row | {"event": event} for row in extra))
    monitoring_job.evaluate_executed_terms_in_tx(iq, host, root_id=root_id, now=now)
    return True


def record_withdrawal_order(host: sqlite3.Connection, root: int, note: int, stamp: str) -> None:
    sql = """INSERT INTO note_lineage_order (lineage_root_id, note_id, kind, operation_id,
             recorded_at) VALUES (?, ?, 'withdrawal', ?, ?)"""
    host.execute(sql, (root, note, f"withdraw:{note}:{stamp}", stamp))


def is_withdrawal_successor(iq: sqlite3.Connection, note: int, successor: int) -> bool:
    try:
        return lineage.is_ancestor(iq, note, successor)
    except ValueError:
        return False


def repair_withdrawal_order(iq: sqlite3.Connection, host: sqlite3.Connection, root: int) -> bool:
    """Complete an already-committed 40B withdrawal while both writer locks are held."""
    if not workbench_schema.has_table(iq, "pub_withdrawals"):
        return True
    sql = "SELECT seq, note_id, kind FROM note_lineage_order WHERE lineage_root_id = ?"
    ordered = {(note, kind): seq for seq, note, kind in host.execute(sql, (root,))}
    latest = max(ordered.values(), default=0)
    pending: list[tuple[int, str]] = []
    for note, _, _, status, _ in lineage._lineage(iq, root, descendants=True):
        if status != "withdrawn" or (note, "withdrawal") in ordered:
            continue
        sql = "SELECT withdrawn_at FROM pub_withdrawals WHERE note_id = ?"
        if (row := iq.execute(sql, (note,)).fetchone()) is None:
            continue
        if ordered.get((note, "receipt")) != latest or pending:
            return False
        pending.append((note, row[0]))
    for note, stamp in pending:
        record_withdrawal_order(host, root, note, stamp)
    return True


def publication_pins(
    iq: sqlite3.Connection, host: sqlite3.Connection, note_id: int
) -> list[dict[str, Any]]:
    if not workbench_schema.has_table(iq, "note_doc_pins"):
        return []
    sql = """SELECT doc_id, issuer_id, instrument_id, role, claim_id FROM note_doc_pins
             WHERE note_id = ? ORDER BY issuer_id, instrument_id, role, doc_id"""
    cursor = iq.cursor()
    cursor.row_factory = sqlite3.Row
    pins = [dict(row) for row in cursor.execute(sql, (note_id,))]
    if pins and not lineage.monitoring_writes_enabled(host):
        raise Refused(503, "monitoring_writes_disabled")
    return pins


def _freeze_doc_pins(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    edition: Edition,
    check: Preview,
    venue: Venue,
    publication: tuple[list[dict[str, Any]], str, str],
) -> None:
    from deploy_workflow.iq import edition_rights

    pins, key, stamp = publication
    if not pins:
        return
    iq, host = stores
    note = edition.note
    if check.candidate.projection:
        kept = {item.id for item in check.candidate.saved} | {None}
        pins = [pin for pin in pins if pin["claim_id"] in kept]
    frozen = authority.canonical_json(pins)
    # A draft can have a staged pin snapshot before its first publication operation.
    sql = """INSERT INTO monitoring_publish_ops VALUES (?, ?, '[]', ?, 0, ?, ?)
             ON CONFLICT(note_id) DO UPDATE SET operation_id = excluded.operation_id,
                 doc_pins_json = excluded.doc_pins_json, updated_at = excluded.updated_at
             WHERE monitoring_publish_ops.handover_completed = 0
               AND monitoring_publish_ops.addressed_event_ids_json = '[]'
               AND NOT EXISTS (SELECT 1 FROM pub_operations WHERE note_id = excluded.note_id)"""
    if iq.execute(sql, (note.idea_id, key, frozen, stamp, stamp)).rowcount != 1:
        raise Refused(409, "lineage_reconciliation_required")
    ok, docs = edition_rights._load_frozen_doc_pins(iq, note.idea_id)
    readers = (note.owner_id, *check.audience)
    rights = edition_rights._doc_components((host, venue.evidence), docs, readers)
    if not ok or not all(component["display"] for component in rights):
        raise Refused(422, "source_access_revoked")


def _write_edition(
    iq: sqlite3.Connection,
    edition: Edition,
    request: Request,
    check: Preview,
    metadata: tuple[str, str],
) -> None:
    stamp, author_label = metadata
    trace = check.body["trace"]
    notes._supersede(iq, edition.note, stamp)
    notes._set_status(iq, edition.note.idea_id, "published", stamp)
    iq.execute(
        "INSERT INTO pub_edition_meta (note_id, author_label, created_at, build_sha, venue) "
        "VALUES (?, ?, ?, ?, ?)",
        (edition.note.idea_id, author_label, stamp, trace["buildSha"], trace["venue"]),
    )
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
    from deploy_workflow.iq import edition_rights

    validate_linked_payloads(iq, edition.note.idea_id)
    if not edition_rights.committed_sources_available(
        iq, host, edition, operation, evidence=venue.evidence
    ):
        return False
    audience = json.loads(operation["audience_json"])
    try:
        candidate = _candidate(iq, edition, bool(operation["eligible_rows_only"]))
    except (ValueError, TypeError, KeyError):
        raise Refused(422, "provenance_mismatch") from None
    with evidence_resolver.resolve(venue.evidence, host, edition.note, audience) as resolver:
        evaluated = _evaluate(iq, edition, candidate, claims_policy.SHIPPED_V2, resolver)
    # The recorded grant authorised the committed edition. Live source and reader
    # rights control whether its still-missing receipt may be delivered.
    if evaluated.resolver_status == "unavailable":
        raise Refused(422, "resolver_unavailable")
    if resolver.snapshot_access_lost or any(
        item["code"] == "mnpi_breach" for item in evaluated.blockers
    ):
        return False
    if evaluated.blockers:
        raise Refused(422, evaluated.blockers[0]["code"])
    # Message-only keeps can still resolve to legacy comparisons at the attachment gate.
    access = venue.recovery_attachment_access if candidate.entries else venue.attachment_access
    if not access(edition.note.idea_id):
        return False
    if _bound_digest(edition, candidate, evaluated, audience) != operation["content_digest"]:
        raise Refused(422, "provenance_mismatch")
    return True


def _recover(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    edition: Edition,
    operation: sqlite3.Row,
    venue: Venue,
    stamp: str,
) -> tuple[bool, notes.PublicationReceiptInput | None]:
    iq, host = stores
    status, key = operation["status"], operation["operation_id"]
    if status != "committed_iq" or notes.has_publication_receipt(host, edition.note.idea_id):
        return False, None
    if edition.note.status != "published":
        _set_operation_status(iq, key, "delivery_withheld", stamp)
        return True, None
    publication_pins(iq, host, edition.note.idea_id)
    if not _recoverable(iq, host, edition, operation, venue):
        _set_operation_status(iq, key, "delivery_withheld", stamp)
        return False, None
    version = _project_text(edition, json.loads(operation["projection_json"]))
    root = lineage.lineage_root(iq, edition.note.idea_id)
    return False, notes.PublicationReceiptInput(
        edition.note, edition.idea, version, operation["published_at"], root, key
    )


def _existing_operation(
    iq: sqlite3.Connection, edition: Edition, request: Request
) -> sqlite3.Row | None:
    current = notes.publication_operation(iq, operation_id=request.key(edition))
    if current is None:
        # Before namespacing, clients' printable tokens were stored verbatim.
        current = notes.publication_operation(iq, operation_id=request.client_id(edition))
    if current is not None and current["actor_id"] == edition.note.owner_id:
        return current
    return None


def _commit_new(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    edition: Edition,
    request: Request,
    venue: Venue,
) -> tuple[str, thesis.ThesisVersion]:
    pins = publication_pins(iq, host, edition.note.idea_id)
    check = preview((iq, host), edition, request, venue)
    if not check.body["eligible"]:
        code = check.body["blockingReasons"][0]["code"]
        if code == "unsupported_operation":
            raise Refused(
                422,
                code,
                unsupportedOperations=check.body["unsupportedOperations"],
                canPreviewEligibleRowsOnly=True,
            )
        raise Refused(422, code)
    now = venue.clock()
    if check.expires_at is not None and now >= check.expires_at:
        raise Refused(422, authority.HELD)
    if request.preview_digest is not None and not hmac.compare_digest(
        check.body["previewDigest"], request.preview_digest
    ):
        raise Refused(409, "preview_conflict")
    stamp = utc_text(now)
    label = account_label(venue, edition.note.owner_id, default="Author")
    _freeze_doc_pins((iq, host), edition, check, venue, (pins, request.key(edition), stamp))
    _write_edition(iq, edition, request, check, (stamp, label))
    return stamp, _project_text(edition, check.candidate.projection)


def validate_linked_payloads(db: sqlite3.Connection, note_id: int) -> None:
    for row in note_assembly._linked_results(db, note_id):
        raw = row["payload_json"]
        if raw is None:
            continue
        try:
            payload = json.loads(raw)
        except (ValueError, TypeError):
            raise Refused(422, "provenance_mismatch") from None
        if not isinstance(payload, dict):
            raise Refused(422, "provenance_mismatch") from None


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
            existing = _existing_operation(iq, edition, request)
            matches = existing is not None and (
                existing["note_id"] == edition.note.idea_id
                and existing["payload_digest"] == _digest(asdict(request))
            )
            host_lock.enter_context(write_transaction(host))
            if not matches:
                validate_linked_payloads(iq, edition.note.idea_id)
                if not venue.initial_attachment_access(edition.note.idea_id):
                    raise Refused(404, "not_found")
            if existing is not None and not matches:
                raise Refused(409, "operation_conflict")
            root = lineage.lineage_root(iq, edition.note.idea_id)
            if not repair_withdrawal_order(iq, host, root):
                raise Refused(409, "lineage_reconciliation_required")
            note_id = edition.note.idea_id
            if not notes.has_publication_receipt(host, note_id) and notes._has_withdrawal_order(
                host, note_id
            ):
                raise Refused(409, "revision_conflict")
            if existing is None:
                key = request.key(edition)
                stamp, version = _commit_new(iq, host, edition, request, venue)
                receipt = notes.PublicationReceiptInput(
                    edition.note, edition.idea, version, stamp, root, key
                )
                conflict = False
            else:
                key = existing["operation_id"]
                stamp = utc_text(venue.clock())
                conflict, receipt = _recover((iq, host), edition, existing, venue, stamp)
        if receipt is not None:
            notes.record_publication_receipt(host, receipt)
    if conflict:
        raise Refused(409, "revision_conflict")
    if notes.has_publication_receipt(host, edition.note.idea_id):
        with write_transaction(iq):
            _set_operation_status(iq, key, "receipt_recorded", stamp)
            with read_transaction(host):
                reconcile_lineage_chronology(iq, host, root, venue.clock())
    return existing is not None


def progress(
    host: sqlite3.Connection,
    edition: Edition,
    operation: sqlite3.Row,
    *,
    provenance: Mapping[str, str],
    audience_labels: list[dict[str, object]] | None,
) -> dict[str, object]:
    status = notes.publication_delivery(host, edition.note.idea_id, operation)
    pending = status == "publication_recorded_delivery_pending"
    _, _, client_id = operation["operation_id"].rpartition(_KEY_SEPARATOR)
    return {
        "publicationStatus": status,
        "pendingOperationId": client_id if pending else None,
        "publicationReceipt": None
        if pending
        else {
            "authorId": operation["actor_id"],
            "publishedAt": operation["published_at"],
            "eligibleRowsOnly": bool(operation["eligible_rows_only"]),
            "omittedOperations": json.loads(operation["omissions_json"]),
            "intendedAudience": json.loads(operation["audience_json"]),
            **({"audienceLabels": audience_labels} if audience_labels is not None else {}),
            "trace": {
                "operationId": client_id,
                "policyDigest": operation["policy_digest"],
                "contentDigest": operation["content_digest"],
                "pins": json.loads(operation["pins_json"]),
                **provenance,
            },
        },
    }
