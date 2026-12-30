"""Evaluate a read-only three-document trial over supplied clause evidence."""

import hmac
import re
from hashlib import sha256
from sqlite3 import Connection
from typing import NotRequired, TypedDict, TypeGuard, Unpack, cast

from deploy_workflow.iq import app_store, app_validator, connectors
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.values import InvalidValue, aware_utc
from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError

TRIAL_LIMIT = 3
TRIAL_REQUEST_LIMIT = 65536
_EVIDENCE_LIMIT = 24_576
_HEX = re.compile(r"[0-9a-f]{64}")
_RESULT_ID = re.compile(r"res-[0-9a-f]{16}")
_GRID_KINDS = {"metric", "cited_table", "comparison", "evidence_link"}
type _PriorCell = dict[str, object]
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
    prior_cells: NotRequired[dict[str, dict[str, _PriorCell]] | None]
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
    bad_id = any(not _text(raw[k]) or not raw[k].strip() for k in ("docId", "revision"))
    label, digest = raw["label"], raw["contentSha256"]
    if bad_id or not isinstance(label, str) or "\x00" in label:
        raise app_store.AppRefused("invalid_request")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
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
    if _wire_size(documents) > _EVIDENCE_LIMIT:
        raise app_store.AppRefused("trial_evidence_too_large")
    return documents


def _wire_size(value: object) -> int:
    # Count spaced ASCII JSON, which also bounds the browser's compact UTF-8 JSON.
    return len(app_store._json(value, compact=False).encode("utf-8"))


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


def _status(doc: _Document, block: str) -> str:
    if doc["access"] == "denied":
        return "refused"
    if doc["readability"] == "unreadable":
        return "unreadable_evidence"
    if block not in doc["clauses"]:
        return "not_attempted"
    return "absent_full_search" if doc["clauses"][block] is None else "found"


def _valid_prior_row(row: object) -> bool:
    return isinstance(row, dict) and all(
        _text(block)
        and block.strip()
        and isinstance(cell, dict)
        and cell.keys() <= _Cell.__annotations__.keys()
        and ("reused" not in cell or isinstance(cell["reused"], bool))
        and (
            "replacedPriorResultId" not in cell
            or (
                isinstance(replaced := cell["replacedPriorResultId"], str)
                and _RESULT_ID.fullmatch(replaced) is not None
            )
        )
        and all(value is None or isinstance(value, bool) or _text(value) for value in cell.values())
        for block, cell in row.items()
    )


def _prior_hash(prior: _PriorCell) -> str | None:
    digest, status = prior.get("depHash"), prior.get("status")
    if not isinstance(digest, str) or not _HEX.fullmatch(digest):
        return None
    if not isinstance(status, str) or status not in _LABELS or status == "not_attempted":
        return None
    return digest if prior.get("resultId") == f"res-{digest[:16]}" else None


def _cell(
    doc: _Document, block: str, block_hash: str | None, prior: _PriorCell, labels: dict[str, str]
) -> _Cell:
    status = "not_attempted" if block_hash is None else _status(doc, block)
    if status == "not_attempted":
        clause, digest, prior_hash = None, None, None
    else:
        clause = doc["clauses"].get(block)
        content = {
            "docId": doc["docId"],
            "revision": doc["revision"],
            "contentSha256": doc["contentSha256"],
            "access": doc["access"],
            "readability": doc["readability"],
            "clauseValue": clause,
            "blockDepHash": block_hash,
        }
        digest, prior_hash = _digest(content), _prior_hash(prior)
    cell = _Cell(
        blockId=block,
        status=status,
        statusLabel=labels[status],
        depHash=digest,
        resultId=f"res-{digest[:16]}" if digest is not None else None,
        valueText=clause if status == "found" else None,
        reused=digest is not None and prior_hash == digest,
    )
    if prior_hash is not None and prior_hash != digest:
        cell["replacedPriorResultId"] = f"res-{prior_hash[:16]}"
    return cell


def _digest(value: object) -> str:
    return sha256(app_store._json(value).encode()).hexdigest()


def _matches(cell: _Cell, prior: _PriorCell) -> bool:
    replaced = prior.get("replacedPriorResultId")
    return (
        (cell["reused"] or _matches_unattempted(cell, prior))
        and isinstance(prior.get("reused"), bool)
        and (replaced is None or (prior["reused"] is False and replaced != cell["resultId"]))
        and prior.get("status") == cell["status"]
        and prior.get("statusLabel") == cell["statusLabel"]
        and prior.get("blockId") == cell["blockId"]
        and "valueText" in prior
        and prior["valueText"] == cell["valueText"]
    )


def _matches_unattempted(cell: _Cell, prior: _PriorCell) -> bool:
    return (
        cell["status"] == "not_attempted"
        and prior.get("reused") is False
        and "replacedPriorResultId" not in prior
        and all(field in prior and prior[field] is None for field in ("depHash", "resultId"))
    )


def _receipt(request: _Request, payload: object) -> str:
    return hmac.digest(request["hmac_key"], app_store._json(payload).encode(), "sha256").hex()


def _offered(request: _Request, remaining: int, payload: object) -> bool:
    submitted = request.get("trial_receipt")
    return (
        request.get("trial_confirmed") is True
        and remaining > 0
        and isinstance(submitted, str)
        and submitted.isascii()
        and hmac.compare_digest(submitted, _receipt(request, payload))
    )


def _grid(
    definition: dict[str, object],
    validation: app_validator.ValidationResult,
    docs: list[_Document],
    request: _Request,
) -> TrialGrid:
    blocks = cast("list[dict[str, str]]", definition["blocks"])
    kinds = {block["blockId"]: block["kind"] for block in blocks}
    eligible = [block for block in validation.execution_order if kinds[block] != "context_selector"]
    columns = [block for block in eligible if kinds[block] in _GRID_KINDS] or eligible
    if not columns:
        raise app_store.AppRefused("invalid_request")
    taxonomy = cast("dict[str, str]", definition.get("statusTaxonomy", {}))
    labels = {status: taxonomy.get(key, default) for status, (key, default) in _LABELS.items()}
    count = min(len(docs), TRIAL_LIMIT)
    previous = request.get("prior_cells") or {}
    rows: list[_Row] = []
    entries = []
    prior_entries = []
    matching = True
    for i, doc in enumerate(docs):
        doc_id = doc["docId"]
        prior_row = previous.get(doc_id, {})
        evaluated = i < count
        cells = []
        for block in columns:
            old = prior_row.get(block, {})
            block_hash = validation.dependency_hashes[block] if evaluated else None
            cell = _cell(doc, block, block_hash, old, labels)
            if evaluated:
                matching = matching and _matches(cell, old)
                entry = (doc_id, block, cell["depHash"], cell["resultId"], cell["status"])
                entries.append((*entry, cell["reused"], cell.get("replacedPriorResultId")))
                prior_entries.append((*entry, old.get("reused"), old.get("replacedPriorResultId")))
            cells.append(cell)
        row_status = "evaluated" if evaluated else "queued_for_bulk"
        rows.append(_Row(docId=doc_id, label=doc["label"], rowStatus=row_status, cells=cells))
    # Confirm the metadata previously issued, which can differ from this response's reuse flags.
    context = ("iq.app_trial.v3", request["actor"].id, _digest(definition), _digest(docs))
    remaining = len(rows) - count
    return TrialGrid(
        columns=columns,
        rows=rows,
        trialLimit=TRIAL_LIMIT,
        trialCount=count,
        remainingCount=remaining,
        recheckedCount=sum(any("replacedPriorResultId" in c for c in row["cells"]) for row in rows),
        trialReceipt=_receipt(request, (*context, entries)),
        bulkOfferAllowed=matching and _offered(request, remaining, (*context, prior_entries)),
        modelCalls=0,
    )


def _check_confirmation_size(
    definition: dict[str, object], docs: list[_Document], grid: TrialGrid
) -> None:
    prior = {
        row["docId"]: {cell["blockId"]: cell for cell in row["cells"]}
        for row in grid["rows"][:TRIAL_LIMIT]
    }
    confirmation = {
        "definition": definition,
        "documents": docs,
        "priorCells": prior,
        "trialConfirmed": True,
        "trialReceipt": grid["trialReceipt"],
    }
    if _wire_size(confirmation) > TRIAL_REQUEST_LIMIT:
        raise app_store.AppRefused("trial_evidence_too_large")


def evaluate_trial_grid(
    db: Connection, *, definition: object, documents: object, **request: Unpack[_Request]
) -> TrialGrid:
    """Evaluate supplied evidence. Prior cells are keyed by docId, then blockId."""
    actor = request["actor"]
    scope = app_store._Scope(actor=actor, authority=request["authority"], now=request["now"])
    app_store._resolve_authority(scope)
    if not connectors._enabled(actor):
        raise app_store.AppForbidden()
    if not isinstance(request["hmac_key"], bytes) or not request["hmac_key"]:
        raise app_store.AppUnavailable()
    validation = _validated_app(db, definition, scope)
    prior, receipt = request.get("prior_cells"), request.get("trial_receipt")
    if not isinstance(request.get("trial_confirmed", False), bool) or (
        receipt is not None and not isinstance(receipt, str)
    ):
        raise app_store.AppRefused("invalid_request")
    if prior is not None and (
        type(prior) is not dict
        or not all(_text(k) and k.strip() and _valid_prior_row(row) for k, row in prior.items())
    ):
        raise app_store.AppRefused("invalid_request")
    app = cast("dict[str, object]", definition)
    docs = _documents(documents)
    grid = _grid(app, validation, docs, request)
    _check_confirmation_size(app, docs, grid)
    return grid
