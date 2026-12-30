"""One projection of a verified delivery for the Issuer Library and Credit Snapshot."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from deploy_vii.context import CONTEXT_SOURCE_ID, RunContext
from deploy_vii.preparation import OCR_MISSING
from deploy_workflow import library_index, method_scripts, projection_market, projection_trust
from deploy_workflow.changes import PRIOR_PREFIX
from deploy_workflow.credit_os.handoff_fields import report_fields
from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.intel.news_pack import is_news_pack_reserved
from deploy_workflow.model.handoff import _PART_ERRORS, pages_with_status

_LOG = logging.getLogger(__name__)
ANALYSIS_APPLICABLE = "_analysis_applicable"
_SHA256 = re.compile(r"[0-9a-f]{64}")
_OWNER_HOLD = {
    "blocked": "The owner marked this output blocked.",
    "draft only": "The owner limited this output to draft use.",
    "insufficient information": "The owner reported insufficient information for a decision.",
    "prohibited": "The owner prohibited decision use of this output.",
    "requires more work": "The owner recorded that more work is required for a decision.",
    "restricted": "The owner restricted this output and field-specific clearance is unavailable.",
}


def owner_hold(declared: object) -> str | None:
    """The treatment for an explicit handoff restriction."""
    return _OWNER_HOLD.get(declared.strip().casefold()) if isinstance(declared, str) else None


def _pin_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _read_pin(folder: Path, pin: object) -> bytes | None:
    record = _pin_dict(pin)
    relative = record.get("path")
    if not isinstance(relative, str) or not relative:
        return None
    try:
        return library_index.read_pinned(folder, relative, record.get("sha256"))
    except (OSError, library_index.Refused) as error:
        _LOG.warning("Run projection source unavailable (%s)", type(error).__name__)
        return None


def _read_input(folder: Path, digest: object) -> bytes | None:
    if not isinstance(digest, str) or _SHA256.fullmatch(digest) is None:
        return None
    return _read_pin(folder, {"path": f"inputs/{digest}", "sha256": digest})


def _request_allows(request: Mapping[str, Any], name: str, source: object, text: object) -> bool:
    if _pin_dict(request.get("sources")).get(name) != _pin_dict(source).get("sha256"):
        return False
    pins = _pin_dict(request.get("source_text_pins"))
    if text is None:
        return name not in pins
    digest = _pin_dict(text).get("sha256")
    return (
        isinstance(digest, str)
        and _SHA256.fullmatch(digest) is not None
        and pins.get(name) == digest
    )


class _Sources(Mapping[str, bytes]):
    """Read only requested operands, with no lookup outside the sealed run."""

    def __init__(
        self, folder: Path, workflow: Mapping[str, Any], requests: tuple[Mapping[str, Any], ...]
    ) -> None:
        self.folder = folder
        self.text_pins = _pin_dict(workflow.get("source_text_pins"))
        self.pins = {
            name: pin
            for name, pin in _pin_dict(workflow.get("sources")).items()
            if requests and _issuer_source(name, pin, self.text_pins.get(name), requests)
        }
        self.read: dict[str, bytes | None] = {}

    def __getitem__(self, key: str) -> bytes:
        if key not in self.read:
            self.read[key] = self._source(key)
        raw = self.read[key]
        if raw is None:
            raise KeyError(key)
        return raw

    def __iter__(self) -> Iterator[str]:
        return iter(self.pins)

    def __len__(self) -> int:
        return len(self.pins)

    def _source(self, key: str) -> bytes | None:
        original = _pin_dict(self.pins[key])
        relative = f"source-text/{key}"
        path = original["path"]
        if path.startswith("source-text/"):
            if path != relative or key in self.text_pins:
                return None
            return _converted_source(key, _read_pin(self.folder, original))
        raw = _read_input(self.folder, original.get("sha256"))
        if raw is None:
            return None
        if key in self.text_pins:
            text = _pin_dict(self.text_pins[key])
            if text.get("path") != relative:
                return None
            return _source_pages(_read_pin(self.folder, text))
        return _unconverted_source(key, raw)


def _unconverted_source(key: str, raw: bytes) -> bytes | None:
    if raw.startswith(b"%PDF"):
        return None  # No reviewed extract. Reading a report cannot trigger new OCR.
    # The model reader bounds workbook parsing and retains exact stored cells and formula caches.
    try:
        pages, incomplete = pages_with_status(key, raw)
    except _PART_ERRORS as error:
        _LOG.warning("Run projection source conversion unavailable (%s)", type(error).__name__)
        return None
    return None if incomplete else "\n\f\n".join(pages).encode()


def _issuer_source(
    name: str, pin: object, text: object, requests: tuple[Mapping[str, Any], ...]
) -> bool:
    record = _pin_dict(pin)
    path, digest = record.get("path"), record.get("sha256")
    return (
        name != CONTEXT_SOURCE_ID
        and not name.startswith(PRIOR_PREFIX)
        and not is_news_pack_reserved(name)
        and isinstance(path, str)
        and not path.startswith(PRIOR_PREFIX)
        and not is_news_pack_reserved(path)
        and isinstance(digest, str)
        and _SHA256.fullmatch(digest) is not None
        and all(_request_allows(request, name, pin, text) for request in requests)
    )


def _converted_source(key: str, raw: bytes | None) -> bytes | None:
    """For a converter output named directly by the request, use its verified source text."""
    text = _source_pages(raw)
    if text is None or not key.endswith(".jsonl"):
        return None
    name = re.escape(key.removesuffix(".jsonl").encode())
    match = re.fullmatch(
        rb"(?:Visible text|Text) of " + name + rb", sha256 ([0-9a-f]{64})\.",
        text.split(b"\n", 1)[0],
    )
    return text if match is not None else None


def _source_pages(raw: bytes | None) -> bytes | None:
    if raw is None:
        return None
    try:
        rows = (json.loads(line) for line in BytesIO(raw) if line.strip())
        pages = []
        for number, row in enumerate(rows, 1):
            if (
                not isinstance(row, dict)
                or type(row.get("page")) is not int
                or row["page"] != number
            ):
                raise ValueError("Invalid source page number")
            if (
                not isinstance(body := row.get("text"), str)
                or "OCR failed:" in body
                or OCR_MISSING in body
            ):
                raise ValueError("Invalid source page text")
            pages.append(body)
        return "\n\f\n".join(pages).encode() if pages else None
    except (ValueError, RecursionError):
        _LOG.warning("Run projection source text could not be decoded")
        return None


@dataclass(frozen=True)
class SealedInputs:
    folder: Path
    workflow: Mapping[str, Any]
    delivery: Mapping[str, Any]
    context: RunContext

    def handoffs(self) -> dict[str, bytes]:
        return {
            module: library_index.read_pinned(self.folder, pin["path"], pin["sha256"])
            for module, pin in self.delivery["handoffs"].items()
        }

    def attestation_request(self, module: str, field: str) -> dict[str, Any]:
        pin = self.delivery["handoffs"].get(module)
        if pin is None:
            return {}
        try:
            request = library_index.sent_request(
                self.folder,
                module,
                pin["path"],
                library_index.run_identity(self.delivery["manifest"]["run"]),
            )
        except (OSError, library_index.Refused, RecursionError) as error:
            _LOG.warning("Run projection %s request unavailable (%s)", module, type(error).__name__)
            return {}
        instructions = request.get("instructions")
        if (
            not isinstance(instructions, str)
            or field not in instructions
            or not isinstance(request.get("sources"), dict)
            or not isinstance(request.get("source_text_pins", {}), dict)
        ):
            return {}
        return request

    def qa_modules(self, request: Mapping[str, Any]) -> frozenset[str]:
        answered = _pin_dict(request.get("handoffs"))
        return frozenset(
            module
            for module, pin in self.delivery["handoffs"].items()
            if module != "CP-5" and answered.get(module) == pin["sha256"]
        )


def _trust_sources(
    inputs: SealedInputs, handoffs: Mapping[str, bytes]
) -> tuple[_Sources, frozenset[str]]:
    """Intersect source grants for the active attestations; leave unrelated blockers intact."""
    requests = []
    if b"document_coverage" in handoffs.get("CP-0", b""):
        requests.append(inputs.attestation_request("CP-0", "document_coverage"))
    qa_request = (
        inputs.attestation_request("CP-5", "grounding_review")
        if b"grounding_review" in handoffs.get("CP-5", b"")
        else {}
    )
    qa = inputs.qa_modules(qa_request)
    if qa:
        requests.append(qa_request)
    return _Sources(inputs.folder, inputs.workflow, tuple(requests)), qa


RELEASE_PRIMARY_DEALS = False
UNVERIFIED_DEAL = "The sealed run could not be verified."
NEW_ISSUE_HOLD = "Deal fields for new-issue runs are not released yet."


def new_issue_hold(run_type: object, case_kind: object) -> str | None:
    """Why a run's deal fields are withheld, or None. Reads the release decision at call time."""
    released = RELEASE_PRIMARY_DEALS and case_kind == "synthetic"
    return NEW_ISSUE_HOLD if run_type == "primary" and not released else None


def published_run_hold(run: Mapping[str, Any]) -> str | None:
    """The hold for a published run record, from facts the publisher took from its context.

    A pre-migration record without a non-blank run type preserves any stored deal_hold."""
    if run.get("contextUnverified") is True:
        return UNVERIFIED_DEAL
    run_type, case_kind = run.get("run_type"), run.get("case_kind")
    if isinstance(run_type, str) and run_type.strip():
        return new_issue_hold(run_type, case_kind)
    if isinstance(stored := run.get("deal_hold"), str) and stored.strip():
        return stored
    analysis = run.get("analysis")
    if (
        isinstance(analysis, Mapping)
        and isinstance(nested := analysis.get("deal_hold"), str)
        and nested.strip()
    ):
        return nested
    return None


def project_analysis(inputs: SealedInputs, handoffs: Mapping[str, bytes]) -> dict[str, object]:
    """Produce display fields from trusted inputs. An incomplete projection withholds its claims."""
    run = inputs.context.run
    if hold := new_issue_hold(run.run_type, run.case_kind):
        return {"deal_hold": hold}
    if inputs.delivery.get("report_sha256"):
        return {}
    market = inputs.workflow.get("valuation_market")
    raw = _read_pin(inputs.folder, market)
    if run.run_type == "primary" and market is not None and raw is None:
        return {"deal_hold": UNVERIFIED_DEAL}
    result: dict[str, object] = {}
    sources, qa = _trust_sources(inputs, handoffs)
    if trust := projection_trust.trust_projection(inputs.context, handoffs, sources, qa):
        result["trust_strip"] = trust.to_dict()
    if run.run_type == "primary" and "CP-2" not in handoffs:
        result["deal_hold"] = "This run has no credit scorecard, so no score or call is given."
        return result
    if reason := _cp3_reason(handoffs.get("CP-3")):
        if run.run_type == "primary":
            result["deal_hold"] = reason
        return result
    proposals = projection_market.valuation_projection(inputs.context, handoffs, raw)
    if proposals is not None:
        result["tranche_proposals"] = [proposal.to_dict() for proposal in proposals]
    elif run.run_type == "primary" and "trust_strip" in result:
        result["deal_hold"] = (
            "The credit scorecard or the market prices for this run are missing or could "
            "not be used, so no score or call is given."
        )
    return result


def _cp3_reason(raw: bytes | None) -> str | None:
    if raw is None:
        return None
    try:
        text = raw.decode("utf-8-sig")
        if method_scripts.blocked(text):
            return "The instrument assessment was stopped before completion."
        parsed = report_fields(parse_source(text), None)
    except ValueError:
        _LOG.warning("Run projection withheld for an unreadable CP-3 handoff")
        return "The instrument assessment could not be read."
    return owner_hold(parsed["state"]["declared"])
