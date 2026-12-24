"""One projection of a verified delivery for the Issuer Library and Credit Snapshot."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from deploy_vii.context import RunContext
from deploy_workflow import library_index, projection_market, projection_trust
from deploy_workflow.credit_os.handoff_fields import report_fields
from deploy_workflow.credit_os.source import parse_source

_LOG = logging.getLogger(__name__)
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


class _Sources(Mapping[str, bytes]):
    """Read only requested operands, with no lookup outside the sealed run."""

    def __init__(self, folder: Path, workflow: Mapping[str, Any]) -> None:
        self.folder = folder
        self.pins = _pin_dict(workflow.get("sources"))
        self.text_pins = _pin_dict(workflow.get("source_text_pins"))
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
        text = _pin_dict(self.text_pins.get(key))
        if text:
            return _source_pages(_read_pin(self.folder, text))
        relative, digest = original.get("path"), original.get("sha256")
        if isinstance(relative, str) and relative.startswith("source-text/"):
            return _source_pages(_read_pin(self.folder, original))
        if not isinstance(digest, str) or key.startswith("prior/"):
            return None
        return _read_pin(self.folder, {"path": f"inputs/{digest}", "sha256": digest})


def _source_pages(raw: bytes | None) -> bytes | None:
    if raw is None:
        return None
    try:
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        if any(
            not isinstance(row, dict) or not isinstance(row.get("text"), str) for row in rows
        ):
            return None
        return "\f".join(row["text"] for row in rows).encode()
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

    def qa_modules(self) -> frozenset[str]:
        pins = self.delivery["handoffs"]
        if "CP-5" not in pins:
            return frozenset()
        try:
            request = library_index.sent_request(
                self.folder,
                "CP-5",
                pins["CP-5"]["path"],
                library_index.run_identity(self.delivery["manifest"]["run"]),
            )
        except (OSError, library_index.Refused) as error:
            _LOG.warning("Run projection QA request unavailable (%s)", type(error).__name__)
            return frozenset()
        instructions = request.get("instructions")
        if not isinstance(instructions, str) or "grounding_review" not in instructions:
            return frozenset()
        answered = _pin_dict(request.get("handoffs"))
        return frozenset(
            module
            for module, pin in pins.items()
            if module != "CP-5" and answered.get(module) == pin["sha256"]
        )


def project_analysis(inputs: SealedInputs, handoffs: Mapping[str, bytes]) -> dict[str, object]:
    """Produce display fields from trusted inputs. An incomplete projection withholds its claims."""
    result: dict[str, object] = {}
    qa = inputs.qa_modules() if b"grounding_review:" in handoffs.get("CP-5", b"") else ()
    if trust := projection_trust.trust_projection(
        inputs.context, handoffs, _Sources(inputs.folder, inputs.workflow), qa
    ):
        result["trust_strip"] = trust.to_dict()
    raw = _read_pin(inputs.folder, inputs.workflow.get("valuation_market"))
    if raw is None or _cp3_held(handoffs.get("CP-3")):
        return result
    proposals = projection_market.valuation_projection(inputs.context, handoffs, raw)
    if proposals is not None:
        result["tranche_proposals"] = [proposal.to_dict() for proposal in proposals]
    return result


def _cp3_held(raw: bytes | None) -> bool:
    if raw is None:
        return False
    parsed = report_fields(parse_source(raw.decode("utf-8")), None)
    return owner_hold(parsed["state"]["declared"]) is not None
