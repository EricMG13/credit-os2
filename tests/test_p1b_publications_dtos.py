import ast
import json
import sys
from dataclasses import FrozenInstanceError, fields
from pathlib import Path

import pytest

from deploy_workflow.storage_core.publications import (
    SCHEMA_VERSION,
    Clearance,
    CoverageOwnerDto,
    DealEntitlementDto,
    DelivRevisionDto,
    MnpiLabel,
    NoteFileScanDto,
    NoteLinkDto,
    NotePublicationDto,
    NoteStatus,
    ResearchNoteDto,
    ScanStatus,
    UserFeatureGrantDto,
    can_read_private,
    can_write_private,
    derived_idea_state,
    is_note_web_locked,
)

_STAMP = "2026-12-23T09:30:00Z"
_DIGEST = "0123456789abcdef" * 4
_ISSUER = "example-issuer"
_RUN = "example-run"
_OWNER = 7
_ACTOR = 12

_ENTITLEMENT = DealEntitlementDto(_ISSUER, _ACTOR, "private_read", _OWNER, _STAMP)
_COVERAGE_OWNER = CoverageOwnerDto(_ISSUER, _OWNER, 21, _STAMP)
_FEATURE = UserFeatureGrantDto(_ACTOR, "iq_research_notes", False, 21, _STAMP)
_REVISION = DelivRevisionDto(
    id=31,
    issuer_id=_ISSUER,
    run_folder=_RUN,
    run_digest=_DIGEST,
    owner_id=_OWNER,
    mnpi_label="private",
    entitlement_scope="deal",
    state="published",
    base_version=1,
    version=2,
    supersedes_id=30,
    analyst_state_json='{"thesis": "Refinancing expected in FY27"}',
    html_sha256=_DIGEST,
    created_at=_STAMP,
)
_LINK = NoteLinkDto(41, 31, _DIGEST, _RUN, _DIGEST, _STAMP)
_PUBLICATION = NotePublicationDto(41, None, _OWNER, "private", "Refinancing", _DIGEST, _STAMP)
_NOTE = ResearchNoteDto(
    idea_id=41,
    note_kind="comparison",
    mnpi_label="private",
    owner_id=_OWNER,
    status="published",
    supersedes_id=None,
    cos_default=True,
    web_lock_reason=None,
    snapshot_revision_id=31,
    snapshot_html_sha256=_DIGEST,
    created_at=_STAMP,
    updated_at=_STAMP,
)


def _scan(status: ScanStatus, *, cleared: bool = False, file_id: int = 51) -> NoteFileScanDto:
    return NoteFileScanDto(
        file_id=file_id,
        idea_id=41,
        scan_status=status,
        matched_markers=("CONFIDENTIAL", "MNPI") if status == "marker_hit" else (),
        cleared_by=21 if cleared else None,
        cleared_reason="Admin reviewed the original" if cleared else None,
        scanned_at=_STAMP,
    )


_SCAN = _scan("marker_hit")
_Dto = (
    DealEntitlementDto
    | CoverageOwnerDto
    | UserFeatureGrantDto
    | DelivRevisionDto
    | NoteLinkDto
    | NotePublicationDto
    | ResearchNoteDto
    | NoteFileScanDto
)


@pytest.mark.parametrize(
    "dto", [_ENTITLEMENT, _COVERAGE_OWNER, _FEATURE, _REVISION, _LINK, _PUBLICATION, _NOTE, _SCAN]
)
def test_dto_wire_round_trip(dto: _Dto) -> None:
    assert SCHEMA_VERSION == "1"
    data = dto.to_dict()
    assert set(data) == {field.name for field in fields(dto)}
    assert type(dto).from_dict(data) == dto
    assert type(dto).from_dict(json.loads(json.dumps(data))) == dto
    assert not hasattr(dto, "__dict__")
    with pytest.raises(FrozenInstanceError):
        setattr(dto, fields(dto)[0].name, None)


def test_file_scan_wire_uses_json_array_and_keeps_an_immutable_tuple() -> None:
    payload = _SCAN.to_dict()
    markers = payload["matched_markers"]
    assert isinstance(markers, list)
    assert markers == ["CONFIDENTIAL", "MNPI"]
    dto = NoteFileScanDto.from_dict(payload)
    markers.clear()
    assert dto.matched_markers == ("CONFIDENTIAL", "MNPI")
    assert _SCAN.matched_markers == ("CONFIDENTIAL", "MNPI")


def test_from_dict_rejects_missing_and_unknown_fields() -> None:
    data = _ENTITLEMENT.to_dict()
    del data["clearance"]
    with pytest.raises(TypeError, match="clearance"):
        DealEntitlementDto.from_dict(data)
    with pytest.raises(TypeError, match="extra"):
        DealEntitlementDto.from_dict({**_ENTITLEMENT.to_dict(), "extra": "unused"})


@pytest.mark.parametrize(
    ("dto", "field", "value"),
    [
        (_ENTITLEMENT, "issuer_id", "  "),
        (_ENTITLEMENT, "user_id", True),
        (_ENTITLEMENT, "clearance", "admin"),
        (_ENTITLEMENT, "granted_by", 0),
        (_ENTITLEMENT, "updated_at", ""),
        (_COVERAGE_OWNER, "owner_user_id", -1),
        (_COVERAGE_OWNER, "assigned_by", "21"),
        (_FEATURE, "feature", ""),
        (_FEATURE, "enabled", 1),
        (_REVISION, "id", True),
        (_REVISION, "mnpi_label", "unknown"),
        (_REVISION, "state", "in_review"),
        (_REVISION, "base_version", -1),
        (_REVISION, "base_version", False),
        (_REVISION, "version", 0),
        (_REVISION, "version", 2.0),
        (_REVISION, "analyst_state_json", '{"value": NaN}'),
        (_REVISION, "analyst_state_json", "{"),
        (_REVISION, "html_sha256", ""),
        (_REVISION, "html_sha256", _DIGEST.upper()),
        (_REVISION, "html_sha256", _DIGEST + "\n"),
        (_LINK, "snapshot_revision_id", "31"),
        (_LINK, "html_sha256", "not-a-digest"),
        (_PUBLICATION, "content_sha256", _DIGEST[:-1]),
        (_NOTE, "note_kind", "letter"),
        (_NOTE, "status", "revoked"),
        (_NOTE, "cos_default", 0),
        (_NOTE, "snapshot_revision_id", None),
        (_NOTE, "snapshot_html_sha256", None),
        (_SCAN, "scan_status", "unknown"),
        (_SCAN, "matched_markers", "MNPI"),
        (_SCAN, "matched_markers", ["MNPI", 1]),
    ],
)
def test_dto_rejects_invalid_values(dto: _Dto, field: str, value: object) -> None:
    with pytest.raises(ValueError, match=field):
        type(dto).from_dict({**dto.to_dict(), field: value})


def test_draft_allows_absent_id_and_hash_with_zero_base_version() -> None:
    payload = {
        **_REVISION.to_dict(),
        "id": None,
        "state": "draft",
        "base_version": 0,
        "version": 1,
        "supersedes_id": None,
        "html_sha256": "",
    }
    assert DelivRevisionDto.from_dict(payload).to_dict() == payload
    with pytest.raises(ValueError, match="html_sha256"):
        DelivRevisionDto.from_dict({**payload, "html_sha256": " "})


@pytest.mark.parametrize("mnpi_label", ["public", "private"])
@pytest.mark.parametrize("actor_id", [_OWNER, _ACTOR])
@pytest.mark.parametrize(
    ("clearance", "matches_actor", "access"),
    [
        (None, False, (False, False)),
        ("private_read", False, (False, False)),
        ("private_write", False, (False, False)),
        ("owner", False, (False, False)),
        ("private_read", True, (True, False)),
        ("private_write", True, (True, True)),
        ("owner", True, (True, True)),
    ],
)
def test_entitlement_matrix(
    mnpi_label: MnpiLabel,
    actor_id: int,
    clearance: Clearance | None,
    matches_actor: bool,
    access: tuple[bool, bool],
) -> None:
    user_id = actor_id if matches_actor else 22
    entitlement = (
        None if clearance is None else DealEntitlementDto(_ISSUER, user_id, clearance, 21, _STAMP)
    )
    can_read = can_read_private(
        mnpi_label=mnpi_label, owner_id=_OWNER, actor_id=actor_id, entitlement=entitlement
    )
    can_write = can_write_private(
        mnpi_label=mnpi_label, owner_id=_OWNER, actor_id=actor_id, entitlement=entitlement
    )
    assert can_read == (mnpi_label == "public" or actor_id == _OWNER or access[0])
    assert can_write == (actor_id == _OWNER or access[1])


@pytest.mark.parametrize(("owner_id", "actor_id"), [(1, True), (True, 1), (0, 0), (-1, -1)])
def test_invalid_identities_cannot_grant_owner_access(owner_id: int, actor_id: int) -> None:
    assert not can_read_private(
        mnpi_label="private", owner_id=owner_id, actor_id=actor_id, entitlement=None
    )
    assert not can_write_private(
        mnpi_label="public", owner_id=owner_id, actor_id=actor_id, entitlement=None
    )


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("draft", "draft"),
        ("in_review", "draft"),
        ("published", "published"),
        ("superseded", "withdrawn"),
        ("withdrawn", "withdrawn"),
    ],
)
def test_derived_idea_state(status: NoteStatus, expected: str) -> None:
    assert derived_idea_state(status) == expected


@pytest.mark.parametrize(
    ("scans", "expected"),
    [
        ((), (False, None)),
        ((_scan("clean"),), (False, None)),
        ((_SCAN,), (True, "mnpi_marker_hit")),
        ((_scan("partial_ocr"),), (True, "file_scan_partial_ocr")),
        ((_scan("partial_ocr", cleared=True),), (False, None)),
        ((_scan("unreadable"),), (True, "file_scan_unreadable")),
        ((_scan("unreadable", cleared=True),), (False, None)),
        (
            (
                _scan("clean"),
                _scan("partial_ocr", cleared=True, file_id=52),
                _scan("unreadable", file_id=53),
            ),
            (True, "file_scan_unreadable"),
        ),
        ((_scan("partial_ocr", file_id=52), _SCAN), (True, "mnpi_marker_hit")),
        ((_SCAN, _scan("partial_ocr", file_id=52)), (True, "mnpi_marker_hit")),
    ],
)
def test_note_web_lock(
    scans: tuple[NoteFileScanDto, ...], expected: tuple[bool, str | None]
) -> None:
    assert is_note_web_locked(iter(scans)) == expected


@pytest.mark.parametrize(
    ("scan", "cleared_by", "cleared_reason", "error"),
    [
        (_scan("partial_ocr"), 21, None, "must be paired"),
        (_scan("partial_ocr"), None, "Reviewed", "must be paired"),
        (_scan("unreadable"), 21, "", "cleared_reason"),
        (_scan("unreadable"), 21, " \t", "cleared_reason"),
        (_scan("unreadable"), 0, "Reviewed", "cleared_by"),
        (_SCAN, 21, "Reviewed", "marker_hit scans cannot be cleared"),
    ],
)
def test_invalid_file_scan_clearance(
    scan: NoteFileScanDto, cleared_by: int | None, cleared_reason: str | None, error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        NoteFileScanDto.from_dict(
            {**scan.to_dict(), "cleared_by": cleared_by, "cleared_reason": cleared_reason}
        )


def test_publications_stays_in_layer_five() -> None:
    path = Path(__file__).resolve().parents[1] / "src/deploy_workflow/storage_core/publications.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                assert node.level == 1
            else:
                assert node.module is not None
                imports.add(node.module)
    assert all(
        name.split(".")[0] in sys.stdlib_module_names
        or name == "deploy_workflow.storage_core"
        or name.startswith("deploy_workflow.storage_core.")
        for name in imports
    )
