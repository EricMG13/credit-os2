"""Publication contracts shared by the host and IQ repository adapters.

Adapters map C4's text revision and link keys to the integer DTO IDs, and
decode matched_markers_json as a tuple. NotePublicationDto carries the note
metadata alongside the immutable receipt's note_id and published_at.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Final, Literal, Never, Protocol, Self, get_args

SCHEMA_VERSION: Final = "1"

MnpiLabel = Literal["public", "private"]
Clearance = Literal["private_read", "private_write", "owner"]
RevisionState = Literal["draft", "published", "superseded", "withdrawn"]
NoteKind = Literal["note", "brief", "comparison", "committee_memo"]
NoteStatus = Literal["draft", "in_review", "published", "superseded", "withdrawn"]
ScanStatus = Literal["clean", "partial_ocr", "unreadable", "marker_hit"]
FeatureGrantKey = Literal["iq_research_notes", "deliverables_publish"]

_SHA256 = re.compile(r"[0-9a-f]{64}")
_WRITE_CLEARANCES = ("private_write", "owner")
_IDEA_STATES: dict[NoteStatus, Literal["draft", "published", "withdrawn"]] = {
    "draft": "draft",
    "in_review": "draft",
    "published": "published",
    "superseded": "withdrawn",
    "withdrawn": "withdrawn",
}


def _text(name: str, value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-blank string")


def _integer(name: str, value: object, *, minimum: int = 1) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer greater than or equal to {minimum}")


def _choice(name: str, value: object, choices: tuple[str, ...]) -> None:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{name} must be one of {', '.join(choices)}")


def _boolean(name: str, value: object) -> None:
    if type(value) is not bool:
        raise ValueError(f"{name} must be a boolean")


def _sha256(name: str, value: object) -> None:
    if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
        raise ValueError(f"{name} must be a 64-character lowercase hexadecimal digest")


def _reject_json_constant(constant: str) -> Never:
    raise ValueError(f"{constant} is not a JSON constant")


def _validate_analyst_state(value: str) -> None:
    _text("analyst_state_json", value)
    try:
        json.loads(value, parse_int=str, parse_float=str, parse_constant=_reject_json_constant)
    except ValueError as exc:
        raise ValueError("analyst_state_json must contain valid JSON") from exc


def _construct[Dto](constructor: Callable[..., Dto], data: Mapping[str, object]) -> Dto:
    # The concrete constructor validates keys, then __post_init__ validates values.
    return constructor(**data)


@dataclass(frozen=True, slots=True)
class _PublicationDto:
    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> Self:
        return _construct(cls, data)


@dataclass(frozen=True, slots=True)
class DealEntitlementDto(_PublicationDto):
    issuer_id: str
    user_id: int
    clearance: Clearance
    granted_by: int
    updated_at: str

    def __post_init__(self) -> None:
        _text("issuer_id", self.issuer_id)
        _integer("user_id", self.user_id)
        _choice("clearance", self.clearance, get_args(Clearance))
        _integer("granted_by", self.granted_by)
        _text("updated_at", self.updated_at)


@dataclass(frozen=True, slots=True)
class CoverageOwnerDto(_PublicationDto):
    issuer_id: str
    owner_user_id: int
    assigned_by: int
    updated_at: str

    def __post_init__(self) -> None:
        _text("issuer_id", self.issuer_id)
        _integer("owner_user_id", self.owner_user_id)
        _integer("assigned_by", self.assigned_by)
        _text("updated_at", self.updated_at)


@dataclass(frozen=True, slots=True)
class UserFeatureGrantDto(_PublicationDto):
    user_id: int
    feature: str
    enabled: bool
    granted_by: int
    updated_at: str

    def __post_init__(self) -> None:
        _integer("user_id", self.user_id)
        _text("feature", self.feature)
        _boolean("enabled", self.enabled)
        _integer("granted_by", self.granted_by)
        _text("updated_at", self.updated_at)


@dataclass(frozen=True, slots=True)
class DelivRevisionDto(_PublicationDto):
    id: int | None
    issuer_id: str
    run_folder: str
    run_digest: str
    owner_id: int
    mnpi_label: MnpiLabel
    entitlement_scope: str
    state: RevisionState
    base_version: int
    version: int
    supersedes_id: int | None
    analyst_state_json: str
    html_sha256: str
    created_at: str

    def __post_init__(self) -> None:
        if self.id is not None:
            _integer("id", self.id)
        _text("issuer_id", self.issuer_id)
        _text("run_folder", self.run_folder)
        _text("run_digest", self.run_digest)
        _integer("owner_id", self.owner_id)
        _choice("mnpi_label", self.mnpi_label, get_args(MnpiLabel))
        _text("entitlement_scope", self.entitlement_scope)
        _choice("state", self.state, get_args(RevisionState))
        _integer("base_version", self.base_version, minimum=0)
        _integer("version", self.version)
        if self.supersedes_id is not None:
            _integer("supersedes_id", self.supersedes_id)
        _validate_analyst_state(self.analyst_state_json)
        if self.state == "published" or self.html_sha256 != "":
            _sha256("html_sha256", self.html_sha256)
        _text("created_at", self.created_at)


@dataclass(frozen=True, slots=True)
class NoteLinkDto(_PublicationDto):
    note_id: int
    snapshot_revision_id: int
    html_sha256: str
    run_folder: str
    run_digest: str
    created_at: str

    def __post_init__(self) -> None:
        _integer("note_id", self.note_id)
        _integer("snapshot_revision_id", self.snapshot_revision_id)
        _sha256("html_sha256", self.html_sha256)
        _text("run_folder", self.run_folder)
        _text("run_digest", self.run_digest)
        _text("created_at", self.created_at)


@dataclass(frozen=True, slots=True)
class NotePublicationDto(_PublicationDto):
    note_id: int
    issuer_id: str | None
    owner_id: int
    mnpi_label: MnpiLabel
    title: str
    content_sha256: str
    published_at: str

    def __post_init__(self) -> None:
        _integer("note_id", self.note_id)
        if self.issuer_id is not None:
            _text("issuer_id", self.issuer_id)
        _integer("owner_id", self.owner_id)
        _choice("mnpi_label", self.mnpi_label, get_args(MnpiLabel))
        _text("title", self.title)
        _sha256("content_sha256", self.content_sha256)
        _text("published_at", self.published_at)


@dataclass(frozen=True, slots=True)
class ResearchNoteDto(_PublicationDto):
    idea_id: int
    note_kind: NoteKind
    mnpi_label: MnpiLabel
    owner_id: int
    status: NoteStatus
    supersedes_id: int | None
    cos_default: bool
    web_lock_reason: str | None
    snapshot_revision_id: int | None
    snapshot_html_sha256: str | None
    created_at: str
    updated_at: str

    def __post_init__(self) -> None:
        _integer("idea_id", self.idea_id)
        _choice("note_kind", self.note_kind, get_args(NoteKind))
        _choice("mnpi_label", self.mnpi_label, get_args(MnpiLabel))
        _integer("owner_id", self.owner_id)
        _choice("status", self.status, get_args(NoteStatus))
        if self.supersedes_id is not None:
            _integer("supersedes_id", self.supersedes_id)
        _boolean("cos_default", self.cos_default)
        if self.web_lock_reason is not None:
            _text("web_lock_reason", self.web_lock_reason)
        if (self.snapshot_revision_id is None) != (self.snapshot_html_sha256 is None):
            raise ValueError("snapshot_revision_id and snapshot_html_sha256 must be paired")
        if self.snapshot_revision_id is not None:
            _integer("snapshot_revision_id", self.snapshot_revision_id)
            _sha256("snapshot_html_sha256", self.snapshot_html_sha256)
        _text("created_at", self.created_at)
        _text("updated_at", self.updated_at)


@dataclass(frozen=True, slots=True)
class NoteFileScanDto(_PublicationDto):
    file_id: int
    idea_id: int
    scan_status: ScanStatus
    matched_markers: tuple[str, ...]
    cleared_by: int | None
    cleared_reason: str | None
    scanned_at: str

    def __post_init__(self) -> None:
        _integer("file_id", self.file_id)
        _integer("idea_id", self.idea_id)
        _choice("scan_status", self.scan_status, get_args(ScanStatus))
        if not isinstance(self.matched_markers, tuple):
            raise ValueError("matched_markers must be a tuple of strings")
        for marker in self.matched_markers:
            _text("matched_markers", marker)
        if (self.cleared_by is None) != (self.cleared_reason is None):
            raise ValueError("cleared_by and cleared_reason must be paired")
        if self.cleared_by is not None:
            if self.scan_status == "marker_hit":
                raise ValueError("marker_hit scans cannot be cleared")
            _integer("cleared_by", self.cleared_by)
            _text("cleared_reason", self.cleared_reason)
        _text("scanned_at", self.scanned_at)

    def to_dict(self) -> dict[str, object]:
        return {**_PublicationDto.to_dict(self), "matched_markers": list(self.matched_markers)}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> Self:
        markers = data.get("matched_markers")
        if isinstance(markers, list):
            data = {**data, "matched_markers": tuple(markers)}
        return _construct(cls, data)


def _has_clearance(
    owner_id: int,
    actor_id: int,
    entitlement: DealEntitlementDto | None,
    clearances: tuple[str, ...],
) -> bool:
    if type(owner_id) is not int or type(actor_id) is not int or min(owner_id, actor_id) < 1:
        return False
    return actor_id == owner_id or (
        entitlement is not None
        and entitlement.user_id == actor_id
        and entitlement.clearance in clearances
    )


def can_read_private(
    *, mnpi_label: MnpiLabel, owner_id: int, actor_id: int, entitlement: DealEntitlementDto | None
) -> bool:
    """Check visibility using an entitlement resolved for the requested issuer."""
    return mnpi_label == "public" or (
        mnpi_label == "private"
        and _has_clearance(owner_id, actor_id, entitlement, get_args(Clearance))
    )


def can_write_private(
    *, mnpi_label: MnpiLabel, owner_id: int, actor_id: int, entitlement: DealEntitlementDto | None
) -> bool:
    """Check edit rights for either visibility using an issuer-scoped entitlement."""
    return mnpi_label in get_args(MnpiLabel) and _has_clearance(
        owner_id, actor_id, entitlement, _WRITE_CLEARANCES
    )


def derived_idea_state(note_status: NoteStatus) -> Literal["draft", "published", "withdrawn"]:
    return _IDEA_STATES[note_status]


def is_note_web_locked(scans: Iterable[NoteFileScanDto]) -> tuple[bool, str | None]:
    """Inspect this note's scans, giving marker hits priority over incomplete scans."""
    reason = None
    for scan in scans:
        if scan.scan_status == "marker_hit":
            return True, "mnpi_marker_hit"
        if (
            reason is None
            and scan.scan_status in ("partial_ocr", "unreadable")
            and scan.cleared_by is None
        ):
            reason = f"file_scan_{scan.scan_status}"
    return reason is not None, reason


class DelivRevisionRepository(Protocol):
    def get_revision(self, revision_id: int) -> DelivRevisionDto | None: ...
    def latest_for_run(self, issuer_id: str, run_folder: str) -> DelivRevisionDto | None: ...
    def save_draft(self, revision: DelivRevisionDto) -> DelivRevisionDto:
        """Save a draft only if its base_version still matches."""
        ...

    def publish_revision(
        self, revision_id: int, *, base_version: int, html_sha256: str
    ) -> DelivRevisionDto:
        """Publish an immutable edition only if the draft version still matches."""
        ...


class EntitlementRepository(Protocol):
    def get_entitlement(self, issuer_id: str, user_id: int) -> DealEntitlementDto | None: ...
    def list_for_issuer(self, issuer_id: str) -> tuple[DealEntitlementDto, ...]: ...
    def grant(self, entitlement: DealEntitlementDto) -> None: ...
    def revoke(self, issuer_id: str, user_id: int) -> None: ...


class NotePublicationRepository(Protocol):
    def get_note(self, idea_id: int) -> ResearchNoteDto | None: ...
    def list_links(self, note_id: int) -> tuple[NoteLinkDto, ...]: ...
    def record_publication(self, publication: NotePublicationDto) -> None:
        """Append a receipt for a publication committed in the note authority."""
        ...
