"""Evaluate a read-only three-document trial over supplied clause evidence."""

import hmac
import re
from collections.abc import Mapping
from datetime import datetime
from hashlib import sha256
from sqlite3 import Connection
from typing import NotRequired, TypedDict, TypeGuard, Unpack, cast

from deploy_workflow.iq import app_store, app_validator, connectors
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.values import InvalidValue, aware_utc
from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError

TRIAL_LIMIT = 3
_HEX = re.compile(r"[0-9a-f]{64}")
_GRID_KINDS = {"metric", "cited_table", "comparison", "evidence_link"}
_LABELS = {
    "not_attempted": ("notAttempted", "Not attempted"),
    "refused": ("refused", "Refused"),
    "unreadable_evidence": ("unreadableEvidence", "Unreadable evidence"),
    "absent_full_search": ("absentFullSearch", "Absent in fully searched document"),
    "found": ("found", "Found"),
}


class _Document(TypedDict):
    docId: str
    revision: str
    label: str
    contentSha256: str
    access: str
    readability: str
    clauses: dict[str, str | None]


class _Request(app_store._Scope):
    hmac_key: bytes
    prior_cells: NotRequired[Mapping[str, object] | None]
    trial_confirmed: NotRequired[bool]
    trial_receipt: NotRequired[str | None]


class _Cell(TypedDict):
    blockId: str
    status: str
    statusLabel: str
    valueText: str | None
    depHash: str | None
    resultId: str | None
    reused: bool
    replacedPriorResultId: NotRequired[str]


class _Row(TypedDict):
    docId: str
    label: str
    rowStatus: str
    cells: list[_Cell]


class TrialGrid(TypedDict):
    columns: list[str]
    rows: list[_Row]
    trialLimit: int
    trialCount: int
    remainingCount: int
    recheckedCount: int
    trialReceipt: str
    bulkOfferAllowed: bool
    modelCalls: int


def _text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and app_validator._BAD_TEXT.search(value) is None


def _document(raw: object) -> _Document:
    if not isinstance(raw, dict) or raw.keys() != _Document.__required_keys__:
        raise app_store.AppRefused("invalid_request")
    if any(not _text(raw[key]) or not raw[key].strip() for key in ("docId", "revision", "label")):
        raise app_store.AppRefused("invalid_request")
    digest = raw["contentSha256"]
    if not isinstance(digest, str) or not _HEX.fullmatch(digest):
        raise app_store.AppRefused("invalid_request")
    access, readability = raw["access"], raw["readability"]
    if access not in ("permitted", "denied") or readability not in ("readable", "unreadable"):
        raise app_store.AppRefused("invalid_request")
    clauses = raw["clauses"]
    if not isinstance(clauses, dict) or any(
        not _text(key) or (value is not None and not _text(value)) for key, value in clauses.items()
    ):
        raise app_store.AppRefused("invalid_request")
    return cast("_Document", raw)


def _documents(raw: object) -> list[_Document]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        raise app_store.AppRefused("invalid_request")
    documents = [_document(item) for item in raw]
    if len({doc["docId"] for doc in documents}) != len(documents):
        raise app_store.AppRefused("invalid_request")
    return documents


def _validated_app(
    db: Connection, definition: object, scope: app_store._Scope
) -> app_validator.ValidationResult:
    try:
        scope["now"] = aware_utc(scope["now"], "now")
        catalogue = load_app_catalogue(db, **scope)
        result = app_validator.validate_app_definition(definition, catalogue)
    except InvalidValue as error:
        raise app_store.AppRefused("invalid_request") from error
    except AuthorityUnavailableError as error:
        raise app_store.AppUnavailable() from error
    except app_validator.InvalidAppJsonError as error:
        raise app_store.AppRefused("invalid_json") from error
    if not result.valid:
        raise app_store.AppRefused(result.refusals[0].code, result)
    return result


def _status(doc: _Document, clause: str | None) -> str:
    if doc["access"] == "denied":
        return "refused"
    if doc["readability"] == "unreadable":
        return "unreadable_evidence"
    return "absent_full_search" if clause is None else "found"


def _prior_hash(prior: object) -> str | None:
    if not isinstance(prior, Mapping):
        return None
    digest = prior.get("depHash")
    status = prior.get("status")
    if not isinstance(digest, str) or not _HEX.fullmatch(digest):
        return None
    if not isinstance(status, str) or status not in _LABELS or status == "not_attempted":
        return None
    return digest if prior.get("resultId") == f"res-{digest[:16]}" else None


def _cell(
    doc: _Document, block: str, block_hash: str, prior: object, labels: Mapping[str, str]
) -> _Cell:
    clause = doc["clauses"].get(block)
    keys = ("docId", "revision", "contentSha256", "access", "readability")
    content = {key: doc[key] for key in keys}
    digest = _digest(dict(content, clauseValue=clause, blockDepHash=block_hash))
    status = _status(doc, clause)
    prior_hash = _prior_hash(prior)
    cell = _Cell(
        blockId=block,
        status=status,
        statusLabel=labels[status],
        depHash=digest,
        resultId=f"res-{digest[:16]}",
        valueText=clause if status == "found" else None,
        reused=prior_hash == digest,
    )
    if prior_hash is not None and prior_hash != digest:
        cell["replacedPriorResultId"] = f"res-{prior_hash[:16]}"
    return cell


def _queued(block: str, labels: Mapping[str, str]) -> _Cell:
    return _Cell(
        blockId=block,
        status="not_attempted",
        statusLabel=labels["not_attempted"],
        valueText=None,
        depHash=None,
        resultId=None,
        reused=False,
    )


def _digest(value: object) -> str:
    return sha256(app_store._json(value).encode()).hexdigest()


def _matches(cell: _Cell, prior: object) -> bool:
    return (
        cell["reused"]
        and isinstance(prior, Mapping)
        and prior.get("status") == cell["status"]
        and prior.get("valueText", cell["valueText"]) == cell["valueText"]
    )


def _offered(request: _Request, remaining: int, receipt: str, matching: bool) -> bool:
    submitted = request.get("trial_receipt")
    return (
        request.get("trial_confirmed") is True
        and remaining > 0
        and matching
        and isinstance(submitted, str)
        and submitted.isascii()
        and hmac.compare_digest(submitted, receipt)
    )


def _grid(
    definition: dict[str, object],
    validation: app_validator.ValidationResult,
    docs: list[_Document],
    request: _Request,
) -> TrialGrid:
    blocks = cast("list[dict[str, str]]", definition["blocks"])
    kinds = {block["blockId"]: block["kind"] for block in blocks}
    order = validation.execution_order
    columns = [block for block in order if kinds[block] in _GRID_KINDS] or [
        block for block in order if kinds[block] != "context_selector"
    ]
    taxonomy = cast("dict[str, str]", definition.get("statusTaxonomy", {}))
    labels = {status: taxonomy.get(key, default) for status, (key, default) in _LABELS.items()}
    count = min(len(docs), TRIAL_LIMIT)
    previous = request.get("prior_cells") or {}
    rows: list[_Row] = []
    receipt_cells = []
    matching = bool(columns)
    for i, doc in enumerate(docs):
        doc_id = doc["docId"]
        prior_row = previous.get(doc_id)
        prior_row = prior_row if isinstance(prior_row, Mapping) else {}
        evaluated = i < count
        cells = []
        for block in columns:
            if evaluated:
                old = prior_row.get(block)
                cell = _cell(doc, block, validation.dependency_hashes[block], old, labels)
                matching = matching and _matches(cell, old)
                receipt_cells.append(
                    (doc_id, block, cell["depHash"], cell["resultId"], cell["status"])
                )
            else:
                cell = _queued(block, labels)
            cells.append(cell)
        row_status = "evaluated" if evaluated else "queued_for_bulk"
        rows.append(_Row(docId=doc_id, label=doc["label"], rowStatus=row_status, cells=cells))
    message = app_store._json((request["actor"].id, _digest(definition), receipt_cells)).encode()
    receipt = hmac.digest(request["hmac_key"], message, "sha256").hex()
    remaining = len(rows) - count
    return TrialGrid(
        columns=columns,
        rows=rows,
        trialLimit=TRIAL_LIMIT,
        trialCount=count,
        remainingCount=remaining,
        recheckedCount=sum(any("replacedPriorResultId" in c for c in row["cells"]) for row in rows),
        trialReceipt=receipt,
        bulkOfferAllowed=_offered(request, remaining, receipt, matching),
        modelCalls=0,
    )


def evaluate_trial_grid(
    db: Connection, *, definition: object, documents: object, **request: Unpack[_Request]
) -> TrialGrid:
    """Evaluate supplied evidence. Prior cells are keyed by docId, then blockId."""
    actor = request["actor"]
    if not connectors._enabled(actor):
        raise app_store.AppForbidden()
    scope = app_store._Scope(actor=actor, authority=request["authority"], now=request["now"])
    app_store._resolve_authority(scope)
    if not isinstance(request["hmac_key"], bytes) or not request["hmac_key"]:
        raise app_store.AppUnavailable()
    validation = _validated_app(db, definition, scope)
    prior, receipt = request.get("prior_cells"), request.get("trial_receipt")
    if (
        not isinstance(request.get("trial_confirmed", False), bool)
        or (receipt is not None and not isinstance(receipt, str))
        or (prior is not None and not isinstance(prior, Mapping))
    ):
        raise app_store.AppRefused("invalid_request")
    return _grid(cast("dict[str, object]", definition), validation, _documents(documents), request)
