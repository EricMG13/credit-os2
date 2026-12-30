"""CP-OS handoff orchestration.

``run_handoffs`` drives the checked public snapshot or explicitly mapped Markdown
report sections using the existing dependency planner and separate delivery adapter.
Explicit ``run_live_handoffs`` uses the adapted cp-os module loop with the existing
provider adapter and durable budget. Replay and host exchanges remain provider-free.
``run_comparison`` uses the same exchange for the current CP-8 definition:
compare complete prior/current delivery bundles, then publish its checked answer.
It does not invoke the imported investment-decision ledger owner.

The native report-navigation API that followed here (`navigation`, `verify_navigation`, its
`NavigationProof` over a verified owner run receipt) was removed: nothing called it.
"""

import argparse
import contextlib
import errno
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import sys
import threading
import warnings
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from concurrent.futures import FIRST_COMPLETED, Future, wait
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import partial
from pathlib import Path, PureWindowsPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

from pydantic import Field, TypeAdapter, ValidationInfo, model_validator

from deploy_vii.contracts import Contract, Hash, PathwayId, Run, View
from deploy_vii.execution import _read_existing_fd
from deploy_vii.registry import (
    HybridMode,
    dependencies,
    hybrid_dependencies,
    hybrid_order,
    plan,
)
from deploy_vii.render import render
from deploy_workflow import (
    method_scripts,
    method_scripts_completeness,
    platform_io,
    rv_history_pin,
)
from deploy_workflow.changes import (
    DELIVERED_WHOLE,
    PACK_NAME,
    PRIOR_PREFIX,
    PriorRun,
    prior_sources,
)
from deploy_workflow.handoff_contract import (
    HEADINGS,
    LEGACY_RESUME_ORIGINS_VARIABLE,
    SIGNAL_AUTHORITY_NOTE,
    AdmittedSignalSet,
    HandoffTask,
    LegacySignalOrigin,
    ReadinessBlockersAbsent,
    SignalAuthorityRevoked,
    SignalAuthorityVerifier,
    _checked_handoff,
    _proceed,
    _unheard,
    is_audit_task,
    parse_readiness_blockers,
    request_fingerprint,
    verify_admitted_signal,
)
from deploy_workflow.handoff_delivery import (
    DeliveryRequest,
    HandoffInput,
    MarkdownLayout,
    ModelDelivery,
    comparison_files,
    deliver,
    delivery_files,
    verify_delivery,
    verify_files,
    with_receipt,
)
from deploy_workflow.intel.leak_guard import contains_portal_host
from deploy_workflow.intel.news_pack import (
    NEWS_PACK_SEALED_NAME,
    NEWS_PACK_VIEW_NAME,
    NewsPackModelViewResult,
    build_news_pack_model_view,
    is_news_pack_reserved,
    module_sources,
)
from deploy_workflow.library_index import (
    Refused,
    completion_records,
    delivery_folder,
    displayed_execution,
    json_object,
    read_inside,
    read_pinned,
    withheld_model,
)
from deploy_workflow.method_scripts_cp1b import period_columns_pinned
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.model.budget import BudgetExhausted, OverrunStop, RunStopped
from deploy_workflow.model.configs import CONFIGS, ModelConfig
from deploy_workflow.model.pricing import ContextTooLong
from deploy_workflow.model.run_lock import RunDirBusy, _run_writer, _single_writer
from deploy_workflow.owners import cpos_cp5_audit, cpos_forecast, cpos_history, cpos_launch_methods
from deploy_workflow.owners.cpos_history import comparison_builder
from deploy_workflow.owners.cpos_launch_notice import request_notices
from deploy_workflow.owners.cpos_launch_tables import CASH_BRIDGE_PIN, cash_bridge_flags
from deploy_workflow.owners.cpos_retained_origin import (
    pin_location,
    refuse_self_sources,
    retained_compaction,
    verify_dispatch_sources,
    verify_origins,
)
from deploy_workflow.owners.cpos_writers import module_writers
from deploy_workflow.run_events import ResponseRefused, append_event, stop_fields
from deploy_workflow.run_scopes import PUBLIC_S1A_MODULES
from deploy_workflow.rv_history_pin import RvSnapshotPin
from deploy_workflow.storage_core.caps import admitted_run_ceiling
from deploy_workflow.workflow import WorkflowError, _put, _put_inside

if TYPE_CHECKING:
    from _thread import _ThreadHandle

    from deploy_workflow.model.adapter import LiveAdapter
    from deploy_workflow.model.copilot_adapter import CopilotAdapter
    from deploy_workflow.model.handoff import HandoffExecutor
    from deploy_workflow.model.run_lock import _RunWriter


log = logging.getLogger(__name__)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_HISTORICAL_HANDOFF_READ = object()

# Names moved to `handoff_contract` (Layer 5); callers and tests keep importing them from here.
__all__ = [
    "HEADINGS",
    "HandoffTask",
    "_checked_handoff",
    "_proceed",
    "_unheard",
    "request_fingerprint",
]

# What a run records when CP-8 was planned and not produced (owner, 2026-11-12): the completion
# record's `changes` line, the delivery manifest's `changes_note`, a run event and stderr.
NOT_PRODUCED = "changes: not produced \u2014 "


class RetainedHandoff(HandoffInput):
    """A prior checked answer and the exact source/upstream context it may be reused with."""

    source_hashes: dict[str, Hash]  # Legacy manifest field. Replay uses the pinned request.
    upstream: dict[str, Hash]
    origin_request: HandoffInput | None = Field(default=None, exclude_if=lambda v: v is None)
    compaction: HandoffInput | None = Field(default=None, exclude_if=lambda v: v is None)
    review: HandoffInput | None = Field(default=None, exclude_if=lambda v: v is None)
    signal_authority: HandoffInput | None = Field(default=None, exclude_if=lambda v: v is None)
    provenance_schema: str | None = Field(default=None, exclude_if=lambda v: v is None)
    legacy_origin_delivery: HandoffInput | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def provenance_shape(self) -> "RetainedHandoff":
        if self.provenance_schema not in (None, "signal_authority/1"):
            raise ValueError("cpos_retained_provenance: unsupported provenance_schema")
        if (self.review is None) != (self.signal_authority is None):
            raise ValueError("cpos_retained_provenance: review and signal_authority pair required")
        if self.provenance_schema == "signal_authority/1" and (
            self.review is None or self.signal_authority is None
        ):
            raise ValueError(
                "cpos_retained_provenance: provenance_schema requires review and signal_authority"
            )
        if self.legacy_origin_delivery is not None and (
            self.review is not None or self.provenance_schema is not None
        ):
            raise ValueError("cpos_retained_provenance: legacy_origin_delivery excludes sidecars")
        return self


class HandoffPlan(Contract):
    """Pinned inputs for the public snapshot or explicitly selected report sections."""

    run: Run
    sources: dict[str, HandoffInput] = Field(min_length=1)
    source_text_pins: dict[str, HandoffInput] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )
    valuation_market: HandoffInput | None = Field(default=None, exclude_if=lambda v: v is None)
    instructions: dict[str, HandoffInput]
    retained_handoffs: dict[str, RetainedHandoff] = Field(default_factory=dict)
    model: ModelDelivery | None = None
    publish_forecast: bool = Field(default=False, exclude_if=lambda v: not v)
    layout: MarkdownLayout | None = None
    # The earlier run CP-8 compares with (owner, 2026-11-11; `deploy_workflow.changes`). Its
    # delivered handoffs are the `prior/<module>.md` sources, given to CP-8 only. `changes_note` is
    # the line the launch recorded about the comparison, for the completion record.
    prior: PriorRun | None = Field(default=None, exclude_if=lambda v: v is None)
    prior_runs: tuple[cpos_history.HistoryPin, ...] = Field(
        default=(), max_length=25, exclude_if=lambda v: not v
    )
    rv_snapshot_pins: tuple[RvSnapshotPin, ...] = Field(default=(), exclude_if=lambda v: not v)
    overflow_count: int = Field(default=0, ge=0, exclude_if=lambda v: not v)
    changes_note: str | None = Field(default=None, exclude_if=lambda v: v is None)
    historical_signal_authority: dict[str, Any] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # How the run's modules were chosen: the pathway's preset or an explicit `--modules` list.
    # Only a preset run is a comparison base (`deploy_workflow.changes.find_prior`), except that a
    # custom run is the base of a custom run of the same completed modules. A custom run records
    # `explicit` unless it names no modules or exactly the pathway's preset ones, which record
    # `preset`; an older manifest records neither and is left unchanged.
    selection: Literal["preset", "explicit"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    direction_comparison: bool = Field(default=False, exclude_if=lambda v: not v)
    # CP-5 reads every audit in the pinned hybrid plan (D653).
    cp5_hybrid: bool = Field(default=False, exclude_if=lambda v: not v)
    cp5_hybrid_mode: HybridMode | None = Field(default=None, exclude_if=lambda v: v is None)
    # The launcher records the relevant revision of the default analytical scope at submission.
    preset_requested_modules: tuple[str, ...] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # Test-only changes to the instructions (`cpos_launch --test-assume-distress`); recorded so a
    # run that carries one is never mistaken for a delivery. Omitted when empty.
    test_adaptations: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)
    # The host session's declaration. Live writers come from the call log.
    writer: str | None = Field(default=None, exclude_if=lambda v: v is None)
    execution: Literal["host-session", "retained-response-replay", "synthetic", "live-provider"]
    max_attempts: int = Field(default=2, ge=1, le=3)
    provider_cap_usd: Decimal = Field(default=Decimal(0), ge=0, allow_inf_nan=False)

    @classmethod
    def validate_historical_json(cls, raw: bytes) -> "HandoffPlan":
        """Read a recorded plan with its original cap for resume or writer attribution."""
        return cls.model_validate_json(raw, context=_HISTORICAL_HANDOFF_READ)

    @model_validator(mode="after")
    def hybrid_mode_requires_flag(self) -> "HandoffPlan":
        if not self.cp5_hybrid and self.cp5_hybrid_mode is not None:
            raise ValueError("cp5_hybrid_mode requires cp5_hybrid")
        return self

    @model_validator(mode="after")
    def valuation_market_is_separate(self) -> "HandoffPlan":
        pin = self.valuation_market
        if pin is not None and (
            pin.path != f"inputs/{pin.sha256}"
            or any(source.sha256 == pin.sha256 for source in self.sources.values())
        ):
            raise ValueError("valuation_market must be a separate content-addressed input")
        return self

    @model_validator(mode="after")
    def prior_pins(self) -> "HandoffPlan":
        """CP-8 is requested exactly when an earlier run is pinned, and the `prior/` sources are
        exactly that run's handoffs."""
        if self.direction_comparison and self.prior is None:
            raise ValueError("cpos_prior: direction_comparison requires a prior")
        held = {name for name in self.sources if name.startswith(PRIOR_PREFIX)}
        wanted = set() if self.prior is None else set(prior_sources(self.prior))
        if held != wanted or ("CP-8" in self.run.requested_modules) != (self.prior is not None):
            raise ValueError(
                "cpos_prior: CP-8 and the prior/ sources go together with the prior run"
            )
        return self

    @model_validator(mode="after")
    def history_pins(self) -> "HandoffPlan":
        if not self.prior_runs:
            if self.overflow_count:
                raise ValueError("cpos_prior: overflow requires a frozen history")
            return self
        if (
            self.prior is None
            or self.prior_runs[-1].model_dump(exclude={"snapshot"}) != self.prior.model_dump()
        ):
            raise ValueError("cpos_prior: the frozen history must end with the immediate prior")
        if not all(pin.eligible_for(self.run) for pin in self.prior_runs):
            raise ValueError("cpos_prior: an earlier run is outside the requested comparison scope")
        ids = [pin.folder for pin in self.prior_runs]
        if len(set(ids)) != len(ids):
            raise ValueError("cpos_prior: repeated run folder in the frozen history")
        order = [(pin.as_of, pin.started_at or "", pin.folder) for pin in self.prior_runs]
        if order != sorted(order):
            raise ValueError("cpos_prior: frozen history is out of chronological order")
        for module, sha in self.prior.handoff_sha256.items():
            if self.sources[f"{PRIOR_PREFIX}{module}.md"].sha256 != sha:
                raise ValueError(
                    "cpos_prior: the immediate handoff differs from the frozen history"
                )
        return self

    def comparison_pack(self, sources: Mapping[str, bytes], supplied: Mapping[str, bytes]) -> bytes:
        return comparison_builder(
            self.prior,
            self.run,
            self.selection,
            (self.prior_runs, self.overflow_count),
            self.direction_comparison,
        )(sources, supplied)

    @model_validator(mode="after")
    def rv_pins_match_history(self) -> "HandoffPlan":
        if not self.rv_snapshot_pins:
            return self
        current = [pin for pin in self.rv_snapshot_pins if pin.role == "current"]
        cutoff = self.run.as_of.isoformat()
        if len(current) != 1 or current[0].requested_as_of != cutoff:
            raise ValueError("rv_snapshot: expected one current pin matching the run cutoff")
        priors = [pin for pin in self.rv_snapshot_pins if pin.role == "prior"]
        folders = {pin.folder for pin in priors}
        admitted = self.prior_runs or ((self.prior,) if self.prior is not None else ())
        allowed = {(prior.folder, prior.as_of) for prior in admitted}
        actual = {(pin.folder, pin.requested_as_of) for pin in priors}
        if len(priors) != len(admitted) or len(folders) != len(priors) or actual != allowed:
            raise ValueError("rv_snapshot: prior pins must cover every admitted prior and cutoff")
        return self

    @model_validator(mode="after")
    def execution_budget(self, info: ValidationInfo) -> "HandoffPlan":
        if self.execution == "live-provider":
            if info.context is not _HISTORICAL_HANDOFF_READ:
                _require_pathway_cap(self.run.pathway, self.provider_cap_usd)
            if self.provider_cap_usd <= 0 or self.max_attempts != 1:
                raise ValueError(
                    "Live mode needs a positive cap and one outer attempt; "
                    "repairs occur inside the loop"
                )
        elif self.provider_cap_usd != 0:
            raise ValueError("Non-live modes require a zero provider cap")
        return self


class ComparisonPlan(Contract):
    """CP-8 consumes complete prior/current delivery receipts, without decision records."""

    run: Run
    prior: HandoffInput
    current: HandoffInput
    instructions: HandoffInput
    execution: Literal["host-session", "retained-response-replay", "synthetic", "live-provider"]
    max_attempts: int = Field(default=2, ge=1, le=3)
    provider_cap_usd: Decimal = Field(default=Decimal(0), ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def execution_budget(self) -> "ComparisonPlan":
        if self.execution == "live-provider":
            _require_pathway_cap(self.run.pathway, self.provider_cap_usd)
            if self.provider_cap_usd <= 0 or self.max_attempts != 1:
                raise ValueError(
                    "Live mode needs a positive cap and one outer attempt; "
                    "repairs occur inside the loop"
                )
        elif self.provider_cap_usd != 0:
            raise ValueError("Non-live modes require a zero provider cap")
        return self


def _require_pathway_cap(pathway: PathwayId, cap: Decimal) -> None:
    ceiling = admitted_run_ceiling(cap, pathway)
    if cap > ceiling:
        raise ValueError(f"cpos_provider_cap: {pathway} has a ceiling of USD {ceiling}")


class ApprovedCapRefused(ValueError):
    """A supplied cap approval is contradicted or a required approval is missing."""


# How many modules CP-OS may have in flight at once (docs/rulings/2026-11-18-parallel-modules.md).
# Default is 1 (one module at a time) under the D1046 hold / REM-D4 (see docs/COPILOT.md and the
# 2026-12-15 amendment to docs/rulings/2026-12-14-start-when-ready.md) until a live paid Copilot
# trial runs; ``--parallel-modules N`` / ``CREDIT_OS_PARALLEL_MODULES`` (or ``None`` for no limit)
# opts into parallel execution. Each module in flight is one provider session, so width equals
# provider concurrency.
MODULE_WIDTH: int | None = 1
HOST_MODULE_WIDTH = 2
MAX_MODULE_WIDTH = 4


def effective_hybrid_mode(cp5_hybrid: bool, mode: HybridMode | None) -> HybridMode | None:
    """Older hybrid manifests omitted the mode and keep their per-module contract."""
    return (mode or "per_module") if cp5_hybrid else None


def effective_width(
    width: int | None, *, retained: bool, per_module_audits: bool, host: bool = False
) -> tuple[int | None, str]:
    """Return the scheduler width. For a hybrid host plan, pass ``host=True`` (P4a)."""
    if retained:
        return 1, "one module at a time: the plan has retained handoffs"
    if host:
        return 1, "one module at a time: the host plan includes CP-5 audits"
    if per_module_audits:
        return 1, "one module at a time: legacy per-module CP-5 audits run after each module"
    return width, ""


def _check_width(width: int | None) -> None:
    """``None`` is no limit; a number asks for fewer modules at once."""
    if width is not None and (
        isinstance(width, bool) or not isinstance(width, int) or not 1 <= width <= MAX_MODULE_WIDTH
    ):
        raise ValueError(
            f"cpos_width: no limit (None) or between 1 and {MAX_MODULE_WIDTH} modules at once"
        )


class ModuleHalted(RuntimeError):
    """A module in flight that the launch halts at its next call: the launch ended or was
    interrupted, an observer stopped the run, a budget stop or a Signal authority revocation was
    reported. A plain failure of another module halts nobody."""


class AnswerPending(Exception):
    """The host will answer the retained module request after this launch exits."""


class ModulesParked(Exception):
    """The parallel host launch is waiting for these modules' answers, in plan order."""

    def __init__(self, modules: tuple[str, ...]) -> None:
        super().__init__(", ".join(modules))
        self.modules = modules


def _pinned_inputs(base: Path, entries: Mapping[str, HandoffInput]) -> dict[str, bytes]:
    result = {}
    for name, spec in entries.items():
        raw = (base / spec.path).read_bytes()
        if _sha(raw) != spec.sha256:
            raise ValueError(f"cpos_input_changed: {name}")
        result[name] = raw
    return result


def _retain_request(path: Path, raw: bytes, module_id: str) -> bool:
    """Retain an attempt's request; whether it was already retained (dispatched earlier). A
    retained request differs only in its feedback, which the recheck of the attempt before it now
    gives differently, so that attempt's answer cannot stand for this one."""
    started = path.exists()
    if started and path.read_bytes() != raw:
        raise ValueError(
            f"cpos_feedback_changed: {module_id}: the retained {path.name} answered other feedback "
            "than the recheck of the attempt before it now gives"
        )
    _put(path, raw)
    return started


def _retain_review(path: Path, raw: bytes, run_dir: Path | None = None) -> None:
    """Retain a verdict. A recheck that differs from the retained one (a fixed or tightened
    checker) is kept beside it under its own hash and is the one acted on; earlier verdicts stay as
    evidence (S01-C05)."""
    if run_dir is not None:
        previous = _read_attempt_file(run_dir, path)
    else:
        previous = path.read_bytes() if path.exists() else None
    if previous is not None and previous != raw:
        path = path.with_name(f"{path.name.removesuffix('.json')}-{_sha(raw)}.json")
    if run_dir is None:
        _put(path, raw)
    else:
        _put_attempt_authority(run_dir, path, raw)


def _readiness_review(module_id: str, text: str) -> tuple[dict[str, object], tuple[str, ...]]:
    """Read optional Markdown front matter for validation and the retained attempt review."""
    if not text.lstrip("\ufeff").lstrip().startswith("---"):
        return {}, ()
    try:
        blockers = parse_readiness_blockers(text, required=True)
    except ReadinessBlockersAbsent:
        return {}, ()
    except (TypeError, ValueError, RecursionError) as error:
        return {}, (f"Fix `readiness_blockers` in the handoff front matter: {error}",)
    if any(blocker.module != module_id for blocker in blockers):
        return {}, (f"Every readiness blocker must name {module_id} in its `module` field.",)
    return {"readiness_blockers": [blocker.to_dict() for blocker in blockers]}, ()


def _attempt_review(
    module_id: str, response: bytes, issues: tuple[str, ...], auth_bytes: bytes | None
) -> tuple[tuple[str, ...], bytes]:
    review: dict[str, object] = {"response_sha256": _sha(response)}
    if not issues:
        metadata, issues = _readiness_review(module_id, response.decode("utf-8"))
        review.update(metadata)
    review["issues"] = issues
    if auth_bytes is not None:
        review["signal_authority_sha256"] = _sha(auth_bytes)
    return issues, json.dumps(review, sort_keys=True, indent=2).encode()


def _retain_method_checks(path: Path, task: HandoffTask, response: bytes) -> None:
    """Beside an attempt's review, every check the module's method scripts made on its response
    (agreed, disagreed or not checked, with the reason), for the library's Evidence page; nothing
    for a module without one. Kept like a review: a recheck that differs is kept beside it."""
    pinned = period_columns_pinned(task.instructions)
    with cpos_launch_methods.judging_scope(task.instructions):
        if task.module_id in task.run.phase_selection:
            record = method_scripts_completeness.scoped_record(
                task.module_id, response, task.handoffs, task.run.phase_selection, fy_pairs=pinned
            )
        else:
            record = method_scripts.record(
                task.module_id, response, task.handoffs, task.run.pathway, fy_pairs=pinned
            )
    if record is not None:
        task.retain(_retain_review, path, json.dumps(record, sort_keys=True, indent=2).encode())


def _checked_task(
    task: HandoffTask,
    response: bytes,
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
) -> tuple[str, ...]:
    """A module's response is checked as a handoff; a CP-5 audit (its instructions carry the
    marker, D-A11) only by the audit check, which has no six-heading handoff shape."""
    if cpos_cp5_audit.is_audit(task):
        return cpos_cp5_audit.judged(task, response)
    return _checked_handoff(task, response, check)


def _judge(
    task: HandoffTask,
    response: bytes,
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
    review: Path | Mapping[str, Any] | None,
) -> tuple[str, ...]:
    """The issues of `response`, rechecked as it was first judged where that review is retained.
    One sent back then and clean on that recheck would be newly accepted, so it is checked as
    never judged."""
    if review is None or (isinstance(review, Path) and not review.exists()):
        return _checked_task(task, response, check)
    previous: Mapping[str, Any] = (
        json.loads(review.read_bytes()) if isinstance(review, Path) else review
    )
    if previous["response_sha256"] != _sha(response):
        raise ValueError(f"cpos_response_changed: {task.module_id}")
    prior = tuple(previous["issues"])
    feedback = _checked_task(replace(task, prior_issues=prior), response, check)
    if prior and not feedback:
        return _checked_task(task, response, check)
    return feedback


def _is_plain_dir(path: Path) -> bool:
    return not path.is_symlink() and path.is_dir()


def _is_plain_file(path: Path) -> bool:
    return not path.is_symlink() and path.is_file()


def _is_confined_child(parent: Path, child: Path) -> bool:
    try:
        resolved_parent, resolved_child = parent.resolve(), child.resolve()
        return resolved_child != resolved_parent and resolved_child.is_relative_to(resolved_parent)
    except (OSError, RuntimeError):
        return False


def _check_base_parent_steps(base: Path) -> None:
    """Refuse parent steps that would collapse a symlink in the manifest base."""
    absolute = base.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        if part == "..":
            if current.is_symlink():
                raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
            current = current.parent
        elif part not in ("", "."):
            current /= part


def _read_verified_pin(
    base: Path, spec: HandoffInput, label: str, *, no_symlink_walk: bool = False
) -> bytes:
    path = base / spec.path
    if no_symlink_walk:
        _check_base_parent_steps(base)
        _check_no_symlink_walk(Path(os.path.abspath(base)), spec.path)
        path = pin_location(base, spec.path)
    if not _is_plain_file(path):
        raise ValueError(f"cpos_input_changed: {label}")
    raw = path.read_bytes()
    if _sha(raw) != spec.sha256:
        raise ValueError(f"cpos_input_changed: {label}")
    return raw


def _retained_origins(
    base: Path, request: HandoffPlan, directory: Path
) -> dict[str, dict[str, str]]:
    if not request.retained_handoffs or (
        directory.exists() and _recorded_delivery(directory) is not None
    ):
        return {}
    read_pin = partial(_read_verified_pin, no_symlink_walk=True)
    origins = verify_origins(base, request.sources, request.retained_handoffs, read_pin)
    for module_id, answer in request.retained_handoffs.items():
        retained_compaction(base, module_id, answer, read_pin)
    return origins


def _has_key_recursive(obj: object, key: str) -> bool:
    if isinstance(obj, Mapping):
        return key in obj or any(_has_key_recursive(v, key) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_key_recursive(v, key) for v in obj)
    return False


_LEGACY_DELIVERY_KINDS = frozenset(
    {
        "manual_handoff_delivery",
        "literal_handoff_delivery",
        "cpos-markdown-delivery/1",
        "cpos-handoff-snapshot/1",
    }
)


def _check_no_symlink_walk(base: Path, rel: str) -> Path:
    if base.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    cur = base
    for part in Path(rel).parts:
        if part in ("", "."):
            continue
        cur = cur.parent if part == ".." else cur / part
        if cur.is_symlink():
            raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    return cur


def _verify_legacy_origin_files(
    deliv_path: Path, hashes: Mapping[str, str], module_id: str, retained_sha: str
) -> None:
    if {p.name for p in deliv_path.parent.iterdir()} != set(hashes) | {deliv_path.name}:
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    files: dict[str, bytes] = {}
    for name, digest in hashes.items():
        fp = deliv_path.parent / name
        if not _is_plain_file(fp) or _sha(raw := fp.read_bytes()) != digest:
            raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
        files[name] = raw
    try:
        view = View.model_validate_json(files["view.json"])
    except ValueError as exc:
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid") from exc
    if any(m.module_id == "CP-NEWS" for m in view.modules) or not any(
        m.module_id == module_id and m.artifact_sha256 == retained_sha for m in view.modules
    ):
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")


def _verify_legacy_origin_delivery(
    base: Path, spec: HandoffInput, module_id: str, retained_sha: str
) -> None:
    deliv_path = _check_no_symlink_walk(base, spec.path)
    if deliv_path.parent.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    if deliv_path.parent.parent.name == "deliveries":
        if deliv_path.parent.parent.is_symlink():
            raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
        run_dir = deliv_path.parent.parent.parent
        if run_dir.is_symlink():
            raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
        try:
            has_sig = (
                cpos_history.requests_signal_authority(run_dir)[1]
                or _parent_run_signal_authority(run_dir)[1]
            )
        except (Refused, OSError) as exc:
            raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid") from exc
        if has_sig:
            raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    deliv_raw = _read_verified_pin(base, spec, f"{module_id} legacy_origin_delivery")
    try:
        deliv = json.loads(deliv_raw.decode("utf-8"))
        hashes = TypeAdapter(dict[str, Hash]).validate_python(deliv["files"])
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid") from exc
    if (
        not isinstance(deliv, dict)
        or deliv.get("kind") not in _LEGACY_DELIVERY_KINDS
        or "signal_authority_schema" in deliv
        or "signal_authority" in deliv
        or _has_key_recursive(deliv, "signal_authority_sha256")
        or "delivery.json" in hashes
        or "CP-NEWS.md" in hashes
        or "view.json" not in hashes
        or "report-view.json" not in hashes
        or any(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", n) is None for n in hashes)
        or hashes.get(f"{module_id}.md") != retained_sha
    ):
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    _verify_legacy_origin_files(deliv_path, hashes, module_id, retained_sha)


@dataclass(frozen=True)
class _AttemptCtx:
    retained: bytes | None = None
    fresh: bool = True
    verifier: SignalAuthorityVerifier | None = None
    upstream_admitted: AdmittedSignalSet = field(default_factory=AdmittedSignalSet)
    module_id: str = ""
    manifest_dir: Path | None = None
    execution: str = "synthetic"
    retained_spec: RetainedHandoff | None = None
    legacy_signal_origin: LegacySignalOrigin | None = None
    seeded_admitted: AdmittedSignalSet = field(default_factory=AdmittedSignalSet)
    retained_origin: Mapping[str, str] | None = None


def _resolve_retained_authority(
    ctx: _AttemptCtx, retained_sha: str
) -> tuple[AdmittedSignalSet, bytes]:
    spec = ctx.retained_spec
    if spec is not None and spec.review is not None:
        if ctx.manifest_dir is None or spec.signal_authority is None:
            raise SignalAuthorityRevoked("signal_authority_provenance_missing")
        rev_raw = _read_verified_pin(ctx.manifest_dir, spec.review, f"{ctx.module_id} review")
        auth_raw = _read_verified_pin(
            ctx.manifest_dir, spec.signal_authority, f"{ctx.module_id} signal_authority"
        )
        try:
            rev_obj = json.loads(rev_raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError(f"cpos_retained_provenance: {ctx.module_id} review invalid") from exc
        if (
            not isinstance(rev_obj, dict)
            or rev_obj.get("response_sha256") != retained_sha
            or rev_obj.get("signal_authority_sha256") != spec.signal_authority.sha256
        ):
            raise ValueError(
                f"cpos_retained_provenance: {ctx.module_id} common-origin review mismatch"
            )
        module_admitted = AdmittedSignalSet.from_bytes(auth_raw)
        verify_admitted_signal(ctx.upstream_admitted.union(module_admitted), ctx.verifier)
        return module_admitted, auth_raw
    if spec is not None and spec.legacy_origin_delivery is not None:
        if ctx.manifest_dir is None:
            raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
        _verify_legacy_origin_delivery(
            ctx.manifest_dir, spec.legacy_origin_delivery, ctx.module_id, retained_sha
        )
        verify_admitted_signal(ctx.upstream_admitted, ctx.verifier)
        empty = AdmittedSignalSet()
        return empty, empty.to_bytes()
    if ctx.execution == "live-provider" or ctx.verifier is not None or ctx.module_id == "CP-NEWS":
        raise SignalAuthorityRevoked("signal_authority_provenance_missing")
    verify_admitted_signal(ctx.upstream_admitted, ctx.verifier)
    empty = AdmittedSignalSet()
    return empty, empty.to_bytes()


def _read_attempt_file(run_dir: Path, path: Path) -> bytes | None:
    """Return None only for an absent artifact after checking the run-relative path."""
    try:
        return read_inside(run_dir, _check_attempt_ancestors(run_dir, path))
    except (Refused, OSError, ValueError) as exc:
        if str(exc).endswith(" is a link"):
            raise SignalAuthorityRevoked("signal_authority_symlink") from exc
        if isinstance(exc.__cause__, FileNotFoundError):
            return None
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc


def _check_attempt_ancestors(run_dir: Path, path: Path) -> str:
    if run_dir.is_symlink() or run_dir.is_junction():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    try:
        relative = path.relative_to(run_dir).as_posix()
    except ValueError as exc:
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
    parent = run_dir
    for part in relative.split("/"):
        parent /= part
        if parent.is_symlink() or parent.is_junction():
            raise SignalAuthorityRevoked("signal_authority_symlink")
    return relative


def _put_attempt_authority(run_dir: Path, authority_path: Path, raw: bytes) -> None:
    try:
        relative = _check_attempt_ancestors(run_dir, authority_path)
        _put_inside(run_dir, relative, raw)
    except WorkflowError as exc:
        raise SignalAuthorityRevoked("signal_authority_tampered") from exc
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise SignalAuthorityRevoked("signal_authority_symlink") from exc
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc


def _attempt_module_authority(auth_bytes: bytes | None, ctx: _AttemptCtx) -> AdmittedSignalSet:
    if auth_bytes is None:
        return AdmittedSignalSet()
    if ctx.retained is not None:
        return AdmittedSignalSet.from_bytes(auth_bytes)
    seeded = ctx.seeded_admitted
    if ctx.execution == "host-session" and auth_bytes != seeded.to_bytes():
        raise SignalAuthorityRevoked("signal_authority_tampered")
    module_admitted = AdmittedSignalSet.from_bytes(auth_bytes)
    if seeded.items and (
        module_admitted.signal_store_id != seeded.signal_store_id
        or not set(seeded.items).issubset(module_admitted.items)
    ):
        raise SignalAuthorityRevoked("signal_authority_tampered")
    return module_admitted


def _parse_attempt_review(raw: bytes, name: str) -> Mapping[str, Any]:
    try:
        return json_object(raw, name)
    except (ValueError, RecursionError) as exc:
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc


def _reviewed_attempt_authority(
    review: Mapping[str, Any], auth_bytes: bytes | None, ctx: _AttemptCtx, requires_authority: bool
) -> AdmittedSignalSet:
    if "signal_authority_sha256" in review:
        if auth_bytes is None:
            raise SignalAuthorityRevoked("signal_authority_missing")
        if _sha(auth_bytes) != review["signal_authority_sha256"]:
            raise SignalAuthorityRevoked("signal_authority_tampered")
    elif auth_bytes is not None:
        raise SignalAuthorityRevoked("signal_authority_spurious")
    elif ctx.retained is not None:
        module_admitted, _ = _resolve_retained_authority(ctx, _sha(ctx.retained))
        return module_admitted
    elif ctx.legacy_signal_origin is None and requires_authority:
        raise SignalAuthorityRevoked("signal_authority_missing")
    return _attempt_module_authority(auth_bytes, ctx)


def _existing_attempt_authority(
    authority_path: Path, review_path: Path, ctx: _AttemptCtx, current: HandoffTask
) -> tuple[AdmittedSignalSet, bytes | None, Mapping[str, Any] | None]:
    run_dir = authority_path.parents[3]
    review_raw = _read_attempt_file(run_dir, review_path)
    auth_bytes = _read_attempt_file(run_dir, authority_path)
    requires_authority = (
        ctx.execution == "live-provider" or ctx.verifier is not None or ctx.module_id == "CP-NEWS"
    )
    if review_raw is None and auth_bytes is None:
        if ctx.retained is not None:
            _, auth_bytes = _resolve_retained_authority(ctx, _sha(ctx.retained))
            current.retain(_put_attempt_authority, run_dir, authority_path, auth_bytes)
        elif requires_authority:
            raise SignalAuthorityRevoked("signal_authority_missing")
    previous = None if review_raw is None else _parse_attempt_review(review_raw, review_path.name)
    module_admitted = (
        _attempt_module_authority(auth_bytes, ctx)
        if previous is None
        else _reviewed_attempt_authority(previous, auth_bytes, ctx, requires_authority)
    )
    verify_admitted_signal(
        ctx.upstream_admitted.union(module_admitted).union(ctx.seeded_admitted), ctx.verifier
    )
    return module_admitted, auth_bytes, previous


def _executor_admitted_signal(execute: Callable[[HandoffTask], bytes]) -> AdmittedSignalSet:
    from deploy_workflow.model.handoff import HandoffExecutor

    return (
        execute.admitted_signal_set if isinstance(execute, HandoffExecutor) else AdmittedSignalSet()
    )


def _seal_host_attempt_authority(
    current: HandoffTask,
    request_path: Path,
    response_path: Path,
    authority_path: Path,
    ctx: _AttemptCtx,
) -> None:
    """Seal a fresh host attempt before its request can be handed to the host."""
    if ctx.execution != "host-session" or ctx.retained is not None:
        return
    run_dir = authority_path.parents[3]
    _check_attempt_ancestors(run_dir, authority_path)
    if os.path.lexists(request_path) or os.path.lexists(response_path):
        return
    verify_admitted_signal(ctx.upstream_admitted.union(ctx.seeded_admitted), ctx.verifier)
    current.retain(_put_attempt_authority, run_dir, authority_path, ctx.seeded_admitted.to_bytes())


def _prepare_attempt_response(
    current: HandoffTask,
    folder: Path,
    execute: Callable[[HandoffTask], bytes],
    ctx: _AttemptCtx,
    raw_request: bytes,
) -> tuple[bytes, AdmittedSignalSet, bytes | None, Mapping[str, Any] | None]:
    attempt = current.attempt
    request_path = folder / f"{attempt}.request.json"
    response_path = folder / f"{attempt}.response.md"
    review_path = folder / f"{attempt}.review.json"
    authority_path = folder / f"{attempt}{SIGNAL_AUTHORITY_NOTE}"
    compaction_path = folder / f"{attempt}{COMPACTION_NOTE}"
    response = ctx.retained
    replayed = None
    if response is not None:
        if ctx.retained_origin is None:
            raise ValueError(f"cpos_retained_origin: {current.module_id}")
        # A revoked signal can change the rebuilt News Pack view.
        module_admitted, auth_bytes = _resolve_retained_authority(ctx, _sha(response))
        verify_dispatch_sources(current.module_id, ctx.retained_origin, current.sources)
        if ctx.manifest_dir is not None and ctx.retained_spec is not None:
            replayed = retained_compaction(
                ctx.manifest_dir,
                current.module_id,
                ctx.retained_spec,
                partial(_read_verified_pin, no_symlink_walk=True),
            )
    if response is not None and response_path.exists():
        _verify_replayed_compaction(compaction_path, replayed, current.module_id)
    _seal_host_attempt_authority(current, request_path, response_path, authority_path, ctx)
    already_started = current.retain(_retain_request, request_path, raw_request, ctx.module_id)
    if already_started and not response_path.exists():
        raise ValueError(f"cpos_interrupted: response not retained for {ctx.module_id}")
    if origin := ctx.legacy_signal_origin:
        directory = folder.parents[2]
        cpos_history.verify_legacy_attempt(
            directory, current.module_id, response_path.relative_to(directory).as_posix(), origin
        )
    if response_path.exists():
        admitted, existing_auth, prev_review = _existing_attempt_authority(
            authority_path, review_path, ctx, current
        )
        if response is not None and existing_auth is not None and existing_auth != auth_bytes:
            raise SignalAuthorityRevoked("signal_authority_tampered")
        return response_path.read_bytes(), admitted, existing_auth, prev_review
    if response is None:
        verify_admitted_signal(ctx.upstream_admitted.union(ctx.seeded_admitted), ctx.verifier)
        response = execute(current)
        if not isinstance(response, bytes):
            raise ValueError("cpos_response: executor must return bytes")
        module_admitted = ctx.seeded_admitted.union(_executor_admitted_signal(execute))
        verify_admitted_signal(ctx.upstream_admitted.union(module_admitted), ctx.verifier)
        auth_bytes = module_admitted.to_bytes()
    # first: the retained response is what a resume trusts, so the note is already there
    current.retain(_retain_compaction, execute, ctx.retained, compaction_path, replayed)
    if ctx.retained is None and ctx.fresh:
        _retain_cash_bridge(current, response, folder / f"{attempt}{CASH_BRIDGE_NOTE}")
    current.retain(_put, authority_path, auth_bytes)
    current.retain(_put, response_path, response)
    return response, module_admitted, auth_bytes, None


def _handoff(  # noqa: PLR0913 - existing signature
    task: HandoffTask,
    directory: Path,
    execute: Callable[[HandoffTask], bytes],
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
    max_attempts: int,
    *,
    retained: bytes | None = None,
    fresh: bool = True,
    retained_spec: RetainedHandoff | None = None,
    retained_origin: Mapping[str, str] | None = None,
    manifest_dir: Path | None = None,
    signal_authority_verifier: SignalAuthorityVerifier | None = None,
    upstream_admitted: AdmittedSignalSet | None = None,
    seeded_admitted: AdmittedSignalSet | None = None,
    execution: str = "synthetic",
    on_admitted: Callable[[AdmittedSignalSet], None] | None = None,
    legacy_signal_origin: LegacySignalOrigin | None = None,
) -> tuple[bytes, str]:
    """Retain before checking; resume checked bytes, never a half-finished call. ``fresh`` is
    False where ``execute`` only hands back pinned answers (a ``--replay-responses`` run): such an
    answer is not a fresh execution, so the cash bridge record is not made for it."""
    upstream = AdmittedSignalSet() if upstream_admitted is None else upstream_admitted
    seeded = AdmittedSignalSet() if seeded_admitted is None else seeded_admitted
    inputs: dict[str, object] = {
        "run": task.run.model_dump(mode="json"),
        "module_id": task.module_id,
        "instructions": task.instructions.decode("utf-8"),
        "sources": {k: _sha(v) for k, v in task.sources.items()},
        "handoffs": {k: _sha(v) for k, v in task.handoffs.items()},
        "retained_response_sha256": None if retained is None else _sha(retained),
    }
    if task.draft is not None:
        inputs["repair_draft_sha256"] = _sha(task.draft)
    if task.source_text_pins:
        inputs["source_text_pins"] = dict(task.source_text_pins)
    fingerprint = request_fingerprint(inputs)
    folder = directory / "requests" / task.module_id / fingerprint
    notices = request_notices(task)
    feedback: tuple[str, ...] = ()
    for attempt in range(1, max_attempts + 1):
        current = replace(task, attempt=attempt, feedback=(*notices, *feedback))
        response_path = folder / f"{attempt}.response.md"
        review_path = folder / f"{attempt}.review.json"
        request = {**inputs, "attempt": attempt, "feedback": current.feedback}
        raw_request = json.dumps(request, sort_keys=True, indent=2).encode()
        response, module_admitted, auth_bytes, prev_review = _prepare_attempt_response(
            current,
            folder,
            execute,
            _AttemptCtx(
                retained,
                fresh,
                signal_authority_verifier,
                upstream,
                task.module_id,
                manifest_dir,
                execution,
                retained_spec,
                legacy_signal_origin,
                seeded,
                retained_origin=retained_origin,
            ),
            raw_request,
        )
        if module_admitted.items:  # an attempt that fails its checks is covered too
            task.on_admitted_signal(module_admitted)
        if retained is not None and response != retained:
            raise ValueError(f"cpos_response_changed: {task.module_id}")
        feedback, review_bytes = _attempt_review(
            current.module_id, response, _judge(current, response, check, prev_review), auth_bytes
        )
        current.retain(_retain_review, review_path, review_bytes, directory)
        _retain_method_checks(folder / f"{attempt}{method_scripts.RECORD_SUFFIX}", task, response)
        if not feedback:
            verify_admitted_signal(upstream.union(module_admitted), signal_authority_verifier)
            if on_admitted is not None:
                on_admitted(module_admitted)
            return response, response_path.relative_to(directory).as_posix()
        if retained is not None:
            message = f"cpos_retained_rejected: {task.module_id}: {'; '.join(feedback)}"
            raise ResponseRefused(message, feedback)
    message = f"cpos_module_failed: {task.module_id}: {'; '.join(feedback)}"
    raise ResponseRefused(message, feedback)


def _with_web_checks(
    execute: Callable[[HandoffTask], bytes],
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
) -> Callable[[HandoffTask, bytes], tuple[str, ...]]:
    """The check ``_handoff`` runs on every response it holds, a retained one on resume included:
    the launcher's checker, then the web checks of the run's lookup (``HandoffExecutor.web_issues``,
    none unless the module is offered lookup). The executor's own loop gives a live write the same
    web issues through ``ModuleTools`` and ``execute.check`` stays the bare checker, so a live
    write's feedback names each issue once: this wrapper runs only on the response the loop
    returned, which that loop accepted, and on the next attempt's feedback."""
    from deploy_workflow.model.handoff import HandoffExecutor

    if not isinstance(execute, HandoffExecutor):
        return check

    def checked(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        return (*check(task, raw), *execute.web_issues(task, raw))

    return checked


COMPACTION_NOTE = ".compaction.json"  # beside ``<attempt>.response.md``: the context was summarised


def _verify_replayed_compaction(note: Path, replayed: bytes | None, module_id: str) -> None:
    if replayed is None and not os.path.lexists(note):
        return
    if not _is_plain_file(note) or note.read_bytes() != replayed:
        raise ValueError(f"cpos_input_changed: {module_id} compaction")


def _retain_compaction(
    execute: Callable[[HandoffTask], bytes],
    retained: bytes | None,
    note: Path,
    replayed: bytes | None,
) -> None:
    """Keep the compaction note beside the response, including when it is replayed.

    A resume reads the persisted note so the flag survives across launches.
    """
    from deploy_workflow.model.handoff import HandoffExecutor

    if retained is not None:
        if replayed is not None:
            _put(note, replayed)
        return
    if not isinstance(execute, HandoffExecutor):
        return
    found = execute.written_after_compaction
    if found is None:
        return
    body = {
        "attempt_id": found.attempt_id,
        "tokens_before": found.tokens_before,
        "tokens_after": found.tokens_after,
        "token_limit": found.token_limit,
    }
    _put(note, json.dumps(body, sort_keys=True).encode())


CASH_BRIDGE_NOTE = ".cash-bridge.json"  # beside ``<attempt>.response.md``: a total off its steps


def _retain_cash_bridge(task: HandoffTask, response: bytes, note: Path) -> None:
    """Keep, beside a CP-1 response just produced under the G-29 cash conversion contract, each
    cash flow total that is not the sum of its written steps (``cash_bridge_flags``). Fail-open by
    the coordinator's interim rule (S7 brief T1): a flag is recorded and logged, never a
    rejection, and never enters feedback. A response read on resume, a retained replay and a CP-8
    prior do not come here."""
    pinned = (
        f"\n\n{CASH_BRIDGE_PIN}.".encode() in task.instructions.partition(METHOD_MARK.encode())[0]
    )
    if task.module_id != "CP-1" or not pinned:
        return
    try:
        text = response.decode("utf-8")
    except UnicodeDecodeError as error:
        log.warning("CP-1 cash bridge check skipped: the response is not UTF-8 text (%s)", error)
        return
    try:
        _write_cash_bridge_note(text, note, task)
    except ModuleHalted:
        raise
    except Exception:  # the S7 T1 documented fail-open, logged below
        # The one fail-open of this flag (coordinator's interim rule, S7 brief T1): the record is
        # an aid, so a fault in it must not lose the paid response that is put next. It is
        # logged with its traceback and the module goes on without a note.
        log.exception("CP-1 cash bridge check failed; no note is kept for this response")


def _write_cash_bridge_note(text: str, note: Path, task: HandoffTask) -> None:
    flags = cash_bridge_flags(text)
    if not flags:
        return
    for flag in flags:
        log.warning("CP-1 cash bridge flag: %s", flag.text)
    body = {
        "flags": [
            {
                "period": f.period,
                "total": f.total,
                "computed": f"{f.computed:f}",
                "written": f"{f.written:f}",
                "written_cell": f.written_cell,
                "unit": f.unit,
                "text": f.text,
            }
            for f in flags
        ]
    }
    task.retain(_put, note, json.dumps(body, sort_keys=True).encode())


def _cash_bridge_flag(response: Path) -> dict[str, list[str]]:
    """The ``module_accepted`` event field for a response with a cash bridge note: the flag texts.
    Absent note, no key. A note that cannot be read is logged and leaves no key."""
    note = response.with_name(response.name.removesuffix(".response.md") + CASH_BRIDGE_NOTE)
    if not note.is_file():
        return {}
    try:
        flags = json.loads(note.read_bytes())["flags"]
        texts = [f["text"] for f in flags]
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        log.warning("cash bridge note %s is unreadable (%s); the flag is not shown", note, error)
        return {}
    shown = [t for t in texts if isinstance(t, str)]
    if len(shown) != len(texts):
        log.warning("cash bridge note %s has a flag without text; that flag is not shown", note)
    return {"cash_bridge": shown} if shown else {}


def _compaction_flag(response: Path) -> dict[str, str | int | bool]:
    """The ``module_accepted`` event fields for a module whose retained response has a compaction
    note: ``written_after_compaction`` and the tokens before it where the runtime gave them. A note
    that cannot be read still flags the module: the flag is never dropped."""
    note = response.with_name(response.name.removesuffix(".response.md") + COMPACTION_NOTE)
    if not note.is_file():
        return {}
    try:
        before = json.loads(note.read_bytes()).get("tokens_before")
    except (OSError, ValueError, AttributeError, RecursionError) as error:
        log.warning(
            "compaction note %s is unreadable (%s); the module is still flagged", note, error
        )
        return {"written_after_compaction": True}
    if isinstance(before, int) and not isinstance(before, bool):
        return {"written_after_compaction": True, "compaction_tokens_before": before}
    return {"written_after_compaction": True}


def _delivery_compaction(
    directory: Path, selected: Mapping[str, str], modules: Sequence[str]
) -> dict[str, int | None]:
    records: dict[str, int | None] = {}
    for module in modules:
        flag = _compaction_flag(directory / selected[module])
        if flag:
            before = flag.get("compaction_tokens_before")
            records[module] = before if isinstance(before, int) else None
    return records


def review_line(module: str, tokens_before: int | None) -> str:
    """The plain line for a module written after GitHub Copilot summarised its context."""
    counted = "" if tokens_before is None else f" ({tokens_before:,} tokens before)"
    return (
        f"Review: {module} was written after GitHub Copilot summarised its context{counted}; "
        "check its figures against the earlier modules."
    )


def report_compaction(directory: Path, response_path: str, module: str) -> None:
    """Print the review line for ``module`` to stderr when its retained response has a
    compaction note (the route that has no run events, the CP-8 comparison, uses this)."""
    flag = _compaction_flag(directory / response_path)
    if flag:
        before = flag.get("compaction_tokens_before")
        print(review_line(module, before if isinstance(before, int) else None), file=sys.stderr)


class _Board:
    """What the modules in flight share: the handoffs accepted so far, the failures the module
    threads have reported, and the one reason, once there is one, the launch halts every module
    at its next call. One lock: a module thread's report and the scheduler's decision to start a
    module never interleave, so a start is either before a failure was known or does not happen.
    A plain failure sets no halt reason (``ModuleHalted``)."""

    def __init__(self, ordered: Sequence[str], handoffs: dict[str, bytes]) -> None:
        self._handoffs = handoffs
        self._changed = threading.Condition()  # re-entrant
        self._halt: str | None = None
        self.failed: dict[str, Exception] = {}  # reported by a module's thread as it fails

    def __enter__(self) -> None:
        self._changed.acquire()

    def __exit__(self, *exc: object) -> None:
        self._changed.release()

    def accept(self, module_id: str, raw: bytes) -> None:
        with self._changed:
            self._handoffs[module_id] = raw
            self._changed.notify_all()

    def report(self, module_id: str, error: Exception) -> None:
        """A module's thread says its run has failed, before it cleans up after itself. The
        scheduler, which reads the reports with the board held before each start, starts nothing;
        a revocation, or a call that stopped the ledger, also halts every module at its next
        call. A plain failure halts none (R5)."""
        with self._changed:
            seen = self.failed.get(module_id)
            # a graver failure replaces an earlier one of the module, never the reverse
            if seen is None or _failure_rank(error) > _failure_rank(seen):
                self.failed[module_id] = error
            if isinstance(error, SignalAuthorityRevoked):
                self.halt("a Signal authority revocation was reported")
            elif _failure_rank(error) == _RANK_STOP:
                self.halt("the run's budget was stopped")
            self._changed.notify_all()

    def halt(self, reason: str) -> None:
        """Every module in flight is refused its next call: the launch's end or an interrupt, an
        observer's stop, a budget stop or a revocation. The first reason is kept."""
        with self._changed:
            if self._halt is None:
                self._halt = reason
            self._changed.notify_all()

    def proceed(self, module_id: str) -> None:
        # No lock, on purpose (see ``HandoffExecutor._last_look``): one read of the reason.
        if (reason := self._halt) is not None:
            raise ModuleHalted(f"cpos_halted: {module_id}: {reason}")


class _PersistenceDrainTimeout(TimeoutError):
    """An admitted artifact write did not finish within the shutdown bound."""

    def __init__(self, modules: Collection[str] = ()) -> None:
        self.modules = frozenset(modules)
        names = ", ".join(sorted(self.modules))
        super().__init__(
            f"unpurged affected modules: {names}" if names else "artifact writes did not drain"
        )


class _Threads:
    """One daemon worker per module. The scheduler bounds unfinished module exchanges and
    joins the workers on shutdown. A second interrupt can end that join early."""

    def __init__(self) -> None:
        self._threads: list[threading.Thread] = []
        self._starting: threading.Thread | None = None
        self._settling = threading.Lock()
        self._unsettled: set[threading.Thread] = set()
        self._deferred: tuple[_RunWriter, Callable[[], None]] | None = None
        self._cleanup_done = threading.Event()

    def submit(
        self,
        work: Callable[[_Board, HandoffTask], tuple[bytes, str]],
        board: _Board,
        task: HandoffTask,
    ) -> Future[tuple[bytes, str]]:
        future: Future[tuple[bytes, str]] = Future()

        def fly() -> None:
            try:
                result = work(board, task)
            except BaseException as error:  # noqa: BLE001 -- handed to the scheduler
                try:
                    self._work_finished(thread, isinstance(error, SignalAuthorityRevoked))
                finally:
                    future.set_exception(error)
            else:
                try:
                    self._work_finished(thread, False)
                finally:
                    future.set_result(result)

        thread = threading.Thread(target=fly, name=f"cpos-module-{task.module_id}", daemon=True)
        self._starting = thread
        with self._settling:
            self._unsettled.add(thread)
        thread.start()
        self._threads.append(thread)
        self._starting = None
        return future

    def defer_cleanup(self, writer: "_RunWriter", cleanup: Callable[[], None]) -> None:
        """Hand the existing lock to outstanding workers when the scheduler stops joining."""
        with self._settling:
            if self._starting is not None and self._starting_handle() is None:
                self._unsettled.discard(self._starting)
            if self._unsettled:
                writer.retain()
                self._deferred = writer, cleanup

    def _work_finished(self, thread: threading.Thread, revoked: bool) -> None:
        with self._settling:
            self._unsettled.remove(thread)
            deferred = self._deferred
            last = not self._unsettled
            if last:
                self._deferred = None
        if deferred is None:
            return
        if last:
            writer, cleanup = deferred
            try:
                cleanup()
            finally:
                try:
                    writer.release()
                finally:
                    self._cleanup_done.set()
        elif revoked:
            # Completing a future wakes its waiters immediately. Keep late revocations pending
            # until all workers can stop writing and the last one has performed cleanup.
            self._cleanup_done.wait()

    def _starting_handle(self) -> "_ThreadHandle | None":
        if self._starting is None:
            return None
        # CPython 3.13 publishes the native handle's ident before Python thread bootstrap.
        # If start() was interrupted, Thread.join() can still refuse a launched worker.
        handle: _ThreadHandle = self._starting._handle  # type: ignore[attr-defined]
        return handle if handle.ident else None

    def join(self) -> None:
        """Wait for every module thread to end."""
        for thread in self._threads:
            thread.join()
        if self._starting not in self._threads and (handle := self._starting_handle()) is not None:
            handle.join()


def transitive_producers(producers: Mapping[str, AbstractSet[str]], module_id: str) -> set[str]:
    """Every module ``module_id`` reads from, and every module those read from, and so on."""
    seen: set[str] = set()
    stack = list(producers.get(module_id, ()))
    while stack:
        prod = stack.pop()
        if prod not in seen:
            seen.add(prod)
            stack.extend(producers.get(prod, ()))
    return seen


def check_reads(
    ordered: Sequence[str],
    producers: Mapping[str, AbstractSet[str]],
    handoffs: Mapping[str, bytes],
    module_id: str,
) -> Mapping[str, bytes]:
    """``HandoffTask.accepted`` of ``module_id`` (rule R3): a read-only snapshot of the handoffs of
    its upstream chain only, in plan order, at every width. A module outside the chain is not
    read, so a check never waits for one. Every chain member must already be accepted: a module
    starts only when its producers are, and they only when theirs are, so a missing one is a
    scheduler fault and raises ``KeyError`` rather than being skipped."""
    chain = transitive_producers(producers, module_id)
    return MappingProxyType({m: handoffs[m] for m in ordered if m in chain})


_Flights = dict[str, tuple[HandoffTask, "Future[tuple[bytes, str]]"]]


@dataclass
class _ModuleLoop:
    """The module loop of ``run_handoffs``: dispatch each module, retain and check its answer,
    accept it. ``run(1)`` is the serial loop. ``run(width)`` keeps up to ``width`` modules in
    flight (None: no limit), by one rule: a module starts when every module it reads from is
    accepted, plan order deciding among the ready ones, and is accepted the moment its own checks
    pass, whatever else is running. What a module is sent (its producers' handoffs) is therefore
    the serial loop's, and so are its request fingerprint, attempts, feedback and accepted bytes;
    the order of starts and acceptances in the event log is not. After a plain failure nothing
    new starts, and the modules already running finish and are accepted. An interrupt, an
    observer's stop, a budget stop and a Signal authority revocation halt everything in flight
    at its next call. What its check may read (rule R3, ``check_reads``) is the handoffs of its
    upstream chain alone, at every width; a check never waits. CP-8 reads every other module,
    so it still runs last and alone. The failure raised is a revocation, then the module whose
    own call stopped the ledger, then the earliest plain failure in plan order (``_cause``).
    In a parallel host launch a module waiting for an answer keeps its slot and blocks its own
    consumers. If there is no failure, the loop reports the waiting modules in plan order."""

    request: HandoffPlan
    directory: Path
    ordered: tuple[str, ...]
    producers: Mapping[str, set[str]]
    sources: Mapping[str, bytes]
    instructions: Mapping[str, bytes]
    retained: Mapping[str, bytes]
    execute: Callable[[HandoffTask], bytes]
    check: Callable[[HandoffTask, bytes], tuple[str, ...]]
    on_handoff: Callable[[HandoffTask, bytes], None] | None
    events: Path | None
    manifest_dir: Path | None = None
    retained_origins: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    signal_authority_verifier: SignalAuthorityVerifier | None = None
    legacy_signal_origins: Mapping[str, LegacySignalOrigin] = field(default_factory=dict)
    prior_workspace: Path | None = None
    signal_root: Path | None = None
    host_waiting: frozenset[str] = frozenset()
    host_answered: frozenset[str] = frozenset()
    handoffs: dict[str, bytes] = field(default_factory=dict)
    selected: dict[str, str] = field(default_factory=dict)
    admitted_by_module: dict[str, AdmittedSignalSet] = field(default_factory=dict)  # accepted only
    # what each module has admitted while it ran, accepted or not, only ever grown; filled one
    # admission at a time, and kept for the accepted modules as well
    in_flight_admitted: dict[str, AdmittedSignalSet] = field(default_factory=dict)
    # a leaf lock: nothing else is taken while it is held
    _admitted_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _persistence_changed: threading.Condition = field(default_factory=threading.Condition)
    _active_writers: int = 0
    _writers_by_module: dict[str, int] = field(default_factory=dict)
    _purging: bool = False
    changes: HandoffInput | None = None  # CP-8's comparison pack, once built
    not_produced: str | None = None  # why CP-8 was planned and not produced
    flights: _Flights = field(default_factory=dict)  # each module started beside others
    failures: dict[str, Exception] = field(default_factory=dict)  # and each one that failed
    parked: set[str] = field(default_factory=set)  # written with the board held
    observer_stopped: bool = False  # on_handoff raised: nothing more is announced
    shutdown_purge: tuple["_RunWriter", Callable[["_ModuleLoop"], None]] | None = None
    foreground_purge_done: threading.Event = field(default_factory=threading.Event)
    purged_modules: set[str] = field(default_factory=set)
    unpurged_modules: set[str] = field(default_factory=set)

    @contextlib.contextmanager
    def _persist(self, module_id: str) -> Iterator[None]:
        with self._persistence_changed:
            if self._purging:
                raise ModuleHalted("cpos_halted: revocation purge started")
            self._active_writers += 1
            self._writers_by_module[module_id] = self._writers_by_module.get(module_id, 0) + 1
        try:
            yield
        finally:
            with self._persistence_changed:
                self._active_writers -= 1
                if not (left := self._writers_by_module[module_id] - 1):
                    del self._writers_by_module[module_id]
                else:
                    self._writers_by_module[module_id] = left
                if not self._active_writers:
                    self._persistence_changed.notify_all()

    def stop_persistence(self) -> frozenset[str]:
        """Refuse new writes and wait for the open ones; return the modules still writing."""
        with self._persistence_changed:
            self._purging = True
            if self._persistence_changed.wait_for(lambda: self._active_writers == 0, 1.0):
                return frozenset()
            # _purging is set, so no module can join this set from here on
            return frozenset(self._writers_by_module)

    def _record_admitted(self, module_id: str, admitted: AdmittedSignalSet) -> None:
        with self._admitted_lock:
            self.admitted_by_module[module_id] = admitted

    def _record_in_flight(self, module_id: str, admitted: AdmittedSignalSet) -> None:
        with self._admitted_lock:
            self.in_flight_admitted[module_id] = self.in_flight_admitted.get(
                module_id, AdmittedSignalSet()
            ).union(admitted)

    def _admitted_while_running(self, module_id: str) -> AdmittedSignalSet:
        with self._admitted_lock:
            return self.in_flight_admitted.get(module_id, AdmittedSignalSet())

    def _transitive_producers(self, module_id: str) -> set[str]:
        return transitive_producers(self.producers, module_id)

    def _transitive_admitted(self, module_id: str) -> AdmittedSignalSet:
        with self._admitted_lock:
            snap = dict(self.admitted_by_module)
        acc = AdmittedSignalSet()
        for prod in self.ordered:
            if prod in self._transitive_producers(module_id) and prod in snap:
                acc = acc.union(snap[prod])
        return acc

    def _historical_admitted(self) -> AdmittedSignalSet:
        acc = AdmittedSignalSet()
        if (prior := self.request.prior) is not None:
            base = self.prior_workspace
            if base is None:
                base = next(
                    (
                        path
                        for path in (self.directory.parent, self.manifest_dir)
                        if path is not None
                        and _is_plain_dir(path)
                        and _is_plain_dir(path / prior.folder)
                    ),
                    None,
                )
            if base is not None:
                try:
                    if (
                        self.request.execution == "host-session"
                        and self.prior_workspace is None
                        and base == self.directory.parent
                        and base.name != "runs"
                    ):
                        acc = cpos_history.run_signal_authority(
                            base / prior.folder, prior.manifest_sha256
                        )
                    else:
                        acc = cpos_history.historical_signal_authority(
                            base, prior, self.request.prior_runs
                        )
                except (Refused, OSError) as exc:
                    raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
            elif (
                self.signal_authority_verifier is not None
                or self.request.execution == "live-provider"
            ):
                raise SignalAuthorityRevoked("signal_authority_prior_unverifiable")
        if self.request.historical_signal_authority is not None:
            acc = acc.union(AdmittedSignalSet.from_dict(self.request.historical_signal_authority))
        return acc

    def _cp8_upstream_admitted(self) -> AdmittedSignalSet:
        return self._transitive_admitted("CP-8").union(self._historical_admitted())

    def aggregate_admitted(self, modules: Sequence[str]) -> AdmittedSignalSet:
        with self._admitted_lock:
            snap = dict(self.admitted_by_module)
        acc = AdmittedSignalSet()
        for mod in modules:
            if mod in snap:
                acc = acc.union(snap[mod])
        if "CP-8" in modules and (
            self.request.prior is not None or self.request.historical_signal_authority is not None
        ):
            acc = acc.union(self._historical_admitted())
        return acc

    def _check_historical_revocation(self, direct: set[str]) -> None:
        if "CP-8" not in self.ordered or (
            self.request.prior is None and self.request.historical_signal_authority is None
        ):
            return
        try:
            hist = self._historical_admitted()
            if hist.items:
                verify_admitted_signal(hist, self.signal_authority_verifier)
        except (SignalAuthorityRevoked, Refused, OSError):
            direct.add("CP-8")

    def affected_modules_on_revocation(self) -> set[str]:
        with self._admitted_lock:
            snap = dict(self.admitted_by_module)
            running = dict(self.in_flight_admitted)
        direct = {m for m, e in self.failures.items() if isinstance(e, SignalAuthorityRevoked)}
        # what each accepted module recorded, what every started module was sent, and what each
        # admitted while it ran
        sent = [(m, task.admitted_signal) for m, (task, _) in self.flights.items()]
        for mod, admitted in [*snap.items(), *sent, *running.items()]:
            if admitted.items:
                try:
                    verify_admitted_signal(admitted, self.signal_authority_verifier)
                except SignalAuthorityRevoked:
                    direct.add(mod)
        self._check_historical_revocation(direct)
        if not direct:
            everything = [*snap.items(), *sent, *running.items()]
            direct = {mod for mod, admitted in everything if admitted.items}
        return {
            mod
            for mod in self.ordered
            if mod in direct or (self._transitive_producers(mod) & direct)
        }

    def run(self, width: int | None) -> None:
        from deploy_workflow.model.handoff import HandoffExecutor

        if "CP-8" in self.ordered and self.request.prior is not None:
            hist = self._historical_admitted()
            if hist.items:
                verify_admitted_signal(hist, self.signal_authority_verifier)
        if self.events is not None:
            # A launch boundary for the readers of the log (``run_events.progress``): what an
            # earlier, killed launch left running ended before this one started anything.
            at_once = len(self.ordered) if width is None else width
            append_event(self.events, "launch_started", modules_at_once=at_once)
        if width == 1:
            self._one_at_a_time()
        elif isinstance(self.execute, HandoffExecutor):
            with self.execute.shared_budget():
                self._in_flight(width)
        else:
            self._in_flight(width)

    def _one_at_a_time(self) -> None:
        for module_id in self.ordered:
            try:
                task = self._dispatch(
                    module_id,
                    check_reads(self.ordered, self.producers, self.handoffs, module_id),
                    _proceed,
                )
                if task is None:
                    break
                raw, path = self._work(task)
            except (ValueError, RuntimeError) as error:
                if isinstance(error, SignalAuthorityRevoked):
                    self.failures[module_id] = error
                if not self._unaccepted(module_id, error):
                    error.__dict__["causal_module"] = module_id
                    raise
                break
            self.handoffs[module_id] = raw
            self._accept(task, raw, path)

    def _prepare_cpnews_sources(
        self, non_prior: Mapping[str, bytes]
    ) -> tuple[dict[str, bytes], NewsPackModelViewResult | None]:
        sealed_raw = non_prior.get(NEWS_PACK_SEALED_NAME)
        if sealed_raw is None:
            return module_sources(non_prior, "CP-NEWS"), None
        view_res = build_news_pack_model_view(sealed_raw, signal_root=self.signal_root)
        verify_admitted_signal(view_res.admitted_signal, self.signal_authority_verifier)
        _write_atomic(self.directory / "inputs" / NEWS_PACK_VIEW_NAME, view_res.view_bytes)
        return module_sources(non_prior, "CP-NEWS", news_pack_view=view_res.view_bytes), view_res

    def _dispatch(
        self, module_id: str, accepted: Mapping[str, bytes], proceed: Callable[[], None]
    ) -> HandoffTask | None:
        """The task of a module whose producers are all accepted, its start recorded; None for a
        CP-8 whose comparison pack cannot be built (the reason is kept)."""
        request, handoffs = self.request, self.handoffs
        _refuse_pins_of_replayed(request.retained_handoffs, handoffs)
        spec = request.retained_handoffs.get(module_id)
        supplied = {m: handoffs[m] for m in self.ordered if m in self.producers[module_id]}
        if spec is not None and spec.upstream != {m: _sha(raw) for m, raw in supplied.items()}:
            raise ValueError(f"cpos_retained_stale: {module_id}")
        upstream_sig = (
            self._cp8_upstream_admitted()
            if module_id == "CP-8"
            else self._transitive_admitted(module_id)
        )
        verify_admitted_signal(upstream_sig, self.signal_authority_verifier)
        # The earlier run's handoffs are for CP-8 alone: every other module is sent the run's own
        # sources only, and News Pack artifacts stay isolated from all non-CP-NEWS modules.
        non_prior = {k: v for k, v in self.sources.items() if not k.startswith(PRIOR_PREFIX)}
        if module_id == "CP-NEWS":
            task_sources, view_res = self._prepare_cpnews_sources(non_prior)
        else:
            task_sources, view_res = module_sources(non_prior, module_id), None
        if module_id == "CP-8":
            if request.prior is None:
                raise ValueError("cpos_prior: CP-8 needs the pinned earlier run")
            # Computed by Python from the earlier run's pinned handoffs and this run's accepted
            # ones before CP-8 is called; it is also published as the delivery's changes.json.
            try:
                pack = request.comparison_pack(self.sources, supplied)
            except (ValueError, ArithmeticError) as error:
                # The one fail-open of CP-8 (see ``_unaccepted``): a handoff text the pack cannot
                # read.
                self.not_produced = f"the comparison pack could not be built ({error})"
                return None
            _put(self.directory / "inputs" / _sha(pack), pack)
            self.changes = HandoffInput(path="inputs/" + _sha(pack), sha256=_sha(pack))
            task_sources = {**module_sources(self.sources, module_id), PACK_NAME: pack}
        admitted = upstream_sig.union(view_res.admitted_signal) if view_res else upstream_sig

        def _checked_proceed() -> None:
            # the module's own admitted set first, what it admitted while running included: a
            # revoked module fails with the revocation, not with the halt it caused
            own = admitted.union(self._admitted_while_running(module_id))
            if own.items:
                verify_admitted_signal(own, self.signal_authority_verifier)
            proceed()

        task = HandoffTask(
            request.run,
            module_id,
            self.instructions[module_id],
            MappingProxyType(task_sources),
            MappingProxyType(supplied),
            1,
            (),
            accepted=accepted,
            proceed=_checked_proceed,
            persistence=partial(self._persist, module_id),
            on_admitted_signal=partial(self._record_in_flight, module_id),
            admitted_signal=admitted,
            signal_authority_verifier=self.signal_authority_verifier,
            protected_prose=view_res.protected_prose if view_res else (),
            run_local_filenames=view_res.run_local_filenames if view_res else (),
            withheld_vendor_prose=view_res.withheld_vendor_prose if view_res else (),
            first_turn_source=PACK_NAME if module_id == "CP-8" and request.prior_runs else None,
            source_text_pins=MappingProxyType(
                {k: pin.sha256 for k, pin in request.source_text_pins.items() if k in task_sources}
            ),
        )
        if self.events is not None:
            append_event(self.events, "module_started", module=module_id)
        return task

    def _work(self, task: HandoffTask) -> tuple[bytes, str]:
        """One module's exchange, on whichever thread runs it: it writes only under the module's
        own request folder."""
        upstream_sig = (
            self._cp8_upstream_admitted()
            if task.module_id == "CP-8"
            else self._transitive_admitted(task.module_id)
        )
        return _handoff(
            task,
            self.directory,
            self.execute,
            _with_web_checks(self.execute, self.check),
            self.request.max_attempts,
            retained=self.retained.get(task.module_id),
            fresh=self.request.execution != "retained-response-replay",
            retained_spec=self.request.retained_handoffs.get(task.module_id),
            retained_origin=self.retained_origins.get(task.module_id),
            manifest_dir=self.manifest_dir,
            signal_authority_verifier=self.signal_authority_verifier,
            upstream_admitted=upstream_sig,
            seeded_admitted=task.admitted_signal,
            execution=self.request.execution,
            on_admitted=lambda admitted: self._record_admitted(
                task.module_id,
                upstream_sig.union(admitted) if task.module_id == "CP-8" else admitted,
            ),
            legacy_signal_origin=self.legacy_signal_origins.get(task.module_id),
        )

    def _unaccepted(self, module_id: str, error: BaseException) -> bool:
        """Whether the run goes on to deliver without this module, the reason kept.

        Fail-open for non-host CP-8 (owner, 2026-11-12): the comparison is optional to completion,
        so a CP-8 that is not accepted within its bounds, or whose call does not fit
        the cap, does not stop the run's delivery of everything the other modules produced. Any
        other module's failure, and any other fault of CP-8's call (a provider stop, an overrun,
        an interrupted call), still propagates. The reason is logged, recorded in the completion
        record, the delivery manifest and a run event, and printed to stderr."""
        if (
            self.request.execution == "host-session"
            or module_id != "CP-8"
            or not _cp8_unaccepted(error)
        ):
            return False
        self.not_produced = with_notes(error)
        return True

    def _accept(self, task: HandoffTask, raw: bytes, path: str) -> None:
        self.selected[task.module_id] = path
        if self.events is not None:
            append_event(
                self.events,
                "module_accepted",
                module=task.module_id,
                **_compaction_flag(self.directory / path),
                **_cash_bridge_flag(self.directory / path),
            )
        if self.on_handoff is not None:
            self.on_handoff(task, raw)

    def _in_flight(self, width: int | None) -> None:
        """Up to ``width`` modules at once, None for no limit (the class's rule). Once a module
        in flight has failed, nothing more starts: its thread reports the failure as it happens
        (``HandoffTask.failed``), before it drains its session. Modules already in flight end on
        their own and are accepted, unless the failure is a revocation (``_Board.report``). A
        budget stop halts the modules in flight as the other stops do. Then one failure is
        raised (``_cause``).

        An interrupt stops new work and joins the workers. A second interrupt ends the join
        and propagates to the caller. A paid Copilot launch still runs bounded adapter cleanup.
        In a process that stays alive, outstanding workers can still settle and purge a late
        revocation under the same writer lock. A relaunch reads the durable markers, including
        any holds left open."""
        board = _Board(self.ordered, self.handoffs)
        pool = _Threads()
        try:
            while True:
                # Taken before landing: a module that finishes while ``_land`` runs, after
                # ``_land`` passed it, is still waited for: the wait returns at once and the
                # next round lands it. Read after, it would be missed and, with nothing else
                # in flight, the loop would end with that module unaccepted.
                flying = [future for _, future in self.flights.values() if not future.done()]
                self._land(board)
                started = set(self.flights)
                self._take_off(board, pool, width)
                flying += [self.flights[m][1] for m in self.flights.keys() - started]
                if not flying:
                    break
                wait(flying, return_when=FIRST_COMPLETED)
        finally:
            # Also on an interrupt of this thread: no module in flight makes another call.
            board.halt("the launch was stopped before its next call")
            self._shutdown(board, pool)
        if self.failures:
            raise self._cause()
        if self.parked:
            raise ModulesParked(tuple(m for m in self.ordered if m in self.parked))
        if self.not_produced is None and set(self.selected) != set(self.ordered):
            raise ValueError("cpos_plan: a module was left with a producer that is not before it")

    def _shutdown(self, board: _Board, pool: _Threads) -> None:
        interrupted: KeyboardInterrupt | None = None
        try:
            pool.join()
        except KeyboardInterrupt as error:
            interrupted = error
            error.add_note("module join incomplete: interrupted during shutdown")
            raise
        finally:
            # Snapshot revocation reports and retain the writer before the workers can settle.
            with board:
                self._record_revocations(board)
                if interrupted is not None and self.shutdown_purge is not None:
                    writer, purge = self.shutdown_purge
                    pool.defer_cleanup(
                        writer,
                        partial(
                            self._purge_late_revocation,
                            board,
                            interrupted,
                            purge,
                            self.reported_revocations(),
                        ),
                    )

    def _purge_late_revocation(
        self,
        board: _Board,
        interrupt: KeyboardInterrupt,
        purge: Callable[["_ModuleLoop"], None],
        known: set[str],
    ) -> None:
        self.foreground_purge_done.wait()
        self._record_revocations(board)
        with self._persistence_changed:
            unpurged = bool(self.unpurged_modules)
        if (self.reported_revocations() - known) or unpurged:
            _purge_after_stop(interrupt, partial(purge, self), deferred=True)

    def _record_revocations(self, board: _Board) -> None:
        with board:
            for module_id, reported in board.failed.items():
                if isinstance(reported, SignalAuthorityRevoked):
                    self.failures[module_id] = reported
        for module_id, (_, future) in self.flights.items():
            if future.done() and not future.cancelled():
                raised = future.exception()
                if isinstance(raised, SignalAuthorityRevoked):
                    self.failures[module_id] = raised

    def reported_revocations(self) -> set[str]:
        return {
            module
            for module, error in self.failures.items()
            if isinstance(error, SignalAuthorityRevoked)
        }

    def _cause(self) -> Exception:
        """The failure the launch raises, the others noted on it: a revocation; else the module
        whose own call stopped the ledger (``LedgerStop``, ``OverrunStop``), whose reason the
        run records as the stop itself, at any width; else the earliest failed module in the
        plan, as the serial loop would have met it first, leaving out a module the budget refused
        only because the run was already stopped by another's call. The earliest of each group."""
        for module_id, (_, future) in self.flights.items():
            # what the module's run raised in the end, not what it reported on the way: it
            # carries the notes of its teardown, and never makes the failure less grave. A
            # lower-ranked end stays out of the cause but is noted on the one kept.
            raised = future.exception() if future.done() else None
            if (
                module_id in self.failures
                and isinstance(raised, Exception)
                and not isinstance(raised, ModuleHalted)
                and not self._answer_pending(raised)
                and raised is not self.failures[module_id]
            ):
                if _failure_rank(raised) >= _failure_rank(self.failures[module_id]):
                    self.failures[module_id] = raised
                else:
                    self.failures[module_id].add_note(
                        f"{module_id} then ended: {with_notes(raised)}"
                    )
        failed = [m for m in self.ordered if m in self.failures]
        gravest = max((_failure_rank(self.failures[m]) for m in failed), default=0)
        causes = [m for m in failed if _failure_rank(self.failures[m]) == gravest]
        cause = self.failures[causes[0]]
        for module_id in failed:
            if module_id != causes[0]:
                cause.add_note(f"{module_id} also stopped: {with_notes(self.failures[module_id])}")
        for module_id, halt in self._noted_halts():
            cause.add_note(f"{module_id} halted: {with_notes(halt)}")
        cause.__dict__["causal_module"] = causes[0]
        return cause

    def _noted_halts(self) -> Iterator[tuple[str, ModuleHalted]]:
        """Each module that ended halted with a note on its halt (a hold whose release failed,
        ``HandoffExecutor._last_look``). A halt is not a failure and is never the cause, but its
        notes are part of the run's record: the cause carries them."""
        for module_id, (_, future) in self.flights.items():
            raised = future.exception() if future.done() else None
            if isinstance(raised, ModuleHalted) and getattr(raised, "__notes__", None):
                yield module_id, raised

    def _take_off(self, board: _Board, pool: _Threads, width: int | None) -> None:
        """Start the modules not yet started, in plan order, while a slot is free and the
        module's producers are all accepted; one whose producers are not is passed over. Nothing
        starts once a module has failed, or once CP-8 is known not to be produced. The board is
        held for the whole decision, the failures read again before each start: a failure a
        module's thread reports is either read here before the start, or reported after the
        module was started. A module refused before its call fails the run."""
        with board:
            self._start(board, pool, width)

    def _rechecks_left(self) -> bool:
        return any(
            module not in self.flights
            and self._transitive_producers(module).isdisjoint(
                self.parked | (self.host_waiting - self.flights.keys())
            )
            for module in self.host_answered
        )

    def _has_slot(self, width: int | None, module_id: str | None = None) -> bool:
        """Room for one more module with the board held. In host mode a successful check
        occupies its slot until landing makes its consumers ready. None means no limit.
        Start rechecks before requests that need answers, except rechecks blocked by a parked
        producer. Unstarted unanswered requests reserve slots against fresh requests.
        Each call reserves under the cost cap on its own."""
        if width is None:
            return True
        host = self.request.execution == "host-session"
        occupied = sum(
            started in self.parked
            or not future.done()
            or (host and started not in self.handoffs and started not in self.failures)
            for started, (_, future) in self.flights.items()
        )
        if occupied >= width:
            return False
        if not host or module_id is None or module_id in self.host_answered:
            return True
        if self._rechecks_left():
            return False
        waiting = self.host_waiting - self.flights.keys()
        return module_id in waiting or occupied + len(waiting) < width

    def _start(self, board: _Board, pool: _Threads, width: int | None) -> None:
        """``_take_off`` with the board held."""
        for module_id in self.ordered:
            if module_id in self.flights:
                continue
            self._note_failures(board)
            if self.failures or self.not_produced is not None:
                return
            if not self.producers[module_id] <= self.handoffs.keys():
                continue
            if not self._has_slot(width, module_id):
                if (self.host_waiting or self.host_answered) and self._has_slot(width):
                    continue  # A later recheck or outstanding request may use this slot.
                return
            try:
                task = self._dispatch(
                    module_id,
                    check_reads(self.ordered, self.producers, self.handoffs, module_id),
                    partial(board.proceed, module_id),
                )
            except Exception as error:  # noqa: BLE001 -- kept, and raised when the others end
                self.failures[module_id] = error
                if isinstance(error, SignalAuthorityRevoked):
                    board.halt("a Signal authority revocation was reported")
                return
            if task is None:
                return
            task = replace(task, failed=partial(self._report, board, module_id))
            self.flights[module_id] = task, pool.submit(self._flown, board, task)

    def _answer_pending(self, error: BaseException) -> bool:
        return self.request.execution == "host-session" and (
            isinstance(error, AnswerPending)
            or (isinstance(error, ValueError) and str(error).startswith("cpos_interrupted:"))
        )

    def _flown(self, board: _Board, task: HandoffTask) -> tuple[bytes, str]:
        """``_work`` on a module's thread, reporting failures and reserving parked slots."""
        try:
            return self._work(task)
        except Exception as error:
            if self._answer_pending(error):
                # Hold the slot before the future can finish, even if it finishes after _land.
                with board:
                    if task.module_id not in board.failed:
                        self.parked.add(task.module_id)
            else:
                self._report(board, task.module_id, error)
            raise

    @staticmethod
    def _report(board: _Board, module_id: str, error: Exception) -> None:
        """Tell the board, from the module's own thread, that its run has failed. A module that
        only halted has not failed, and a CP-8 the run goes on without has not either."""
        if not isinstance(error, ModuleHalted) and not (
            module_id == "CP-8" and _cp8_unaccepted(error)
        ):
            board.report(module_id, error)

    def _note_failures(self, board: _Board) -> None:
        """Keep the failure of every module that has reported one, or finished with one, wherever
        it is in the plan: a failure is acted on when it happens, not when the modules before it
        have been accepted, nor when the failed module's thread has finished cleaning up. A
        module that only halted has not failed, and a CP-8 the run goes on without has not either
        (``_unaccepted``)."""
        for module_id, (_, future) in self.flights.items():
            seen = self.failures.get(module_id)
            if module_id in self.handoffs:
                continue
            reported = [board.failed.get(module_id), self._failure(module_id, future)]
            found = [e for e in reported if e is not None]
            pick = max(found, key=_failure_rank, default=None)  # the first of the gravest
            if pick is not None and (seen is None or _failure_rank(pick) > _failure_rank(seen)):
                self.failures[module_id] = pick

    def _failure(self, module_id: str, future: Future[tuple[bytes, str]]) -> Exception | None:
        found = future.exception() if future.done() else None
        if found is None or isinstance(found, ModuleHalted) or self._answer_pending(found):
            return None
        if not isinstance(found, Exception):
            raise found  # an interrupt raised on a module's thread is this launch's interrupt
        return None if self._unaccepted(module_id, found) else found

    def _land(self, board: _Board) -> None:
        """Accept each finished module that returned an answer, in plan order among those
        finished: an unfinished earlier module does not hold it back, and one that ended with an
        error is not accepted and blocks nobody. The failures are read, and a revocation looked
        for among them, immediately before each acceptance: once there is one nothing more is
        accepted or announced.

        An observer that stops the run (``on_handoff`` raising: an evidence review) is a failure
        that leaves its module accepted. Nothing more starts, nothing more is announced, and
        every module in flight sends no new call, but is not cut off from the call it has out:
        when that call's answer comes, it is put on the board and retained, so the relaunch reuses
        it, as it resumes one at a time. A module that needed another call is halted, and waits
        for the relaunch."""
        with board:
            self._note_failures(board)
        for module_id in self.ordered:
            flight = self.flights.get(module_id)
            if module_id in self.handoffs or flight is None or not flight[1].done():
                continue
            task, future = flight
            if future.exception() is not None:
                continue
            raw, path = future.result()
            with board:  # no report between the look at the failures and the acceptance
                self._note_failures(board)
                if any(isinstance(e, SignalAuthorityRevoked) for e in self.failures.values()):
                    return
                board.accept(module_id, raw)
            if not self.observer_stopped:
                self._announced(board, task, raw, path)

    def _announced(self, board: _Board, task: HandoffTask, raw: bytes, path: str) -> None:
        """Record the acceptance and tell the observer. An observer that raises stops the run:
        the module stays accepted, the failure is kept and every module in flight is halted at
        its next call."""
        try:
            self._accept(task, raw, path)
        except Exception as error:  # noqa: BLE001 -- kept, and raised when the others end
            self.failures[task.module_id] = error
            self.observer_stopped = True
            board.halt("the run was stopped for review before its next call")


_RANK_REVOKED, _RANK_STOP = 3, 2


def _failure_rank(error: Exception) -> int:
    """How grave a module's failure is for the one the launch raises (R7): a revocation, then a
    call that stopped the ledger, then any other failure, then a refusal that only followed
    another module's stop."""
    from deploy_workflow.model.handoff import LedgerStop  # handoff imports this module

    if isinstance(error, SignalAuthorityRevoked):
        return _RANK_REVOKED
    if isinstance(error, (LedgerStop, OverrunStop)):
        return _RANK_STOP
    return 0 if _stopped_by_another(error) else 1


def _stopped_by_another(error: Exception) -> bool:
    """Whether a peer's sticky budget stop refused a new hold or an already-reserved dispatch.
    Both raise a plain ``RunStopped``. The call that caused the stop reports its own fault."""
    return isinstance(error, RunStopped) and not isinstance(error, OverrunStop)


def _refuse_decided_stale(
    ordered: Sequence[str],
    producers: Mapping[str, set[str]],
    specs: Mapping[str, RetainedHandoff],
) -> None:
    """Refuse, before any call, a retained module whose pinned upstream is not exactly the
    producers it is sent: the pins alone decide that, so no call may precede the refusal."""
    for module_id in ordered:
        spec = specs.get(module_id)
        if spec is not None and set(spec.upstream) != producers[module_id]:
            raise ValueError(f"cpos_retained_stale: {module_id}")


def _refuse_pins_of_replayed(
    specs: Mapping[str, RetainedHandoff], handoffs: Mapping[str, bytes]
) -> None:
    """Refuse a retained module whose pin of an already accepted module differs from those bytes.
    Run before each dispatch, so no call precedes a refusal the replayed modules already decide."""
    for module_id, spec in specs.items():
        if any(m in handoffs and sha != _sha(handoffs[m]) for m, sha in spec.upstream.items()):
            raise ValueError(f"cpos_retained_stale: {module_id}")


def _invocation_module_id(invocation_path: Path) -> str | None:
    try:
        msgs = json.loads(invocation_path.read_bytes().decode("utf-8")).get("messages")
        if not isinstance(msgs, list) or len(msgs) < 2 or not isinstance(msgs[1], dict):
            return None
        raw_payload = msgs[1].get("text")
        if not isinstance(raw_payload, str):
            raw_payload = msgs[1].get("content")
        if isinstance(raw_payload, str):
            mod = json.loads(raw_payload).get("module_id")
            return mod if isinstance(mod, str) else None
    except (OSError, ValueError, UnicodeDecodeError, TypeError, AttributeError):
        return None
    return None


def _is_revoked_marker(path: Path) -> bool:
    if not path.name.endswith(".response.json") or not _is_plain_file(path):
        return False
    try:
        obj = json.loads(path.read_bytes().decode("utf-8"))
        return isinstance(obj, dict) and obj.get("kind") == "revoked_after_dispatch"
    except (OSError, ValueError, UnicodeDecodeError):
        return False


def _call_digests(calls_path: Path, affected: Collection[str]) -> set[str]:
    try:
        lines = calls_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        log.warning(
            "calls.jsonl unreadable during Signal revocation purge in %s", calls_path.parent
        )
        return set()
    digests: set[str] = set()
    for line in lines:
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            log.warning("ignoring invalid calls.jsonl record during Signal revocation purge")
            continue
        if not isinstance(rec, dict) or not isinstance(rec.get("module_id"), str):
            continue
        if rec["module_id"] not in affected:
            continue
        dig = rec.get("invocation_digest")
        if isinstance(dig, str) and _SHA256_RE.fullmatch(dig):
            digests.add(dig)
        else:
            log.warning(
                "ignoring invalid invocation digest metadata during Signal revocation purge"
            )
    return digests


def _directory_digests(mods_dir: Path, affected: Collection[str]) -> set[str]:
    digests: set[str] = set()
    for entry in mods_dir.iterdir():
        if not _is_plain_dir(entry) or not _is_plain_file(inv := entry / "invocation.json"):
            continue
        if _invocation_module_id(inv) not in affected:
            continue
        if _SHA256_RE.fullmatch(entry.name):
            digests.add(entry.name)
        else:
            log.warning(
                "ignoring invalid invocation directory metadata during Signal revocation purge"
            )
    return digests


def _affected_digests(live_dir: Path, affected: Collection[str]) -> set[str]:
    calls_path, mods_dir = live_dir / "calls.jsonl", live_dir / "modules"
    digests = _call_digests(calls_path, affected) if _is_plain_file(calls_path) else set()
    if _is_plain_dir(mods_dir):
        digests.update(_directory_digests(mods_dir, affected))
    return digests


def _purge_live_mod_dir(mod_dir: Path) -> None:
    if not _is_plain_dir(mod_dir):
        return
    for entry in list(mod_dir.iterdir()):
        if not _is_confined_child(mod_dir, entry):
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        elif _is_plain_file(entry) and not _is_revoked_marker(entry):
            entry.unlink(missing_ok=True)
    if not any(mod_dir.iterdir()):
        mod_dir.rmdir()


def _purge_live_tree(directory: Path, affected: Collection[str]) -> None:
    live_dir = directory / "live"
    if not _is_plain_dir(live_dir):
        return
    digests = _affected_digests(live_dir, affected)
    if _is_plain_dir(mods_dir := live_dir / "modules"):
        for name in (*affected, *digests):
            child = mods_dir / name
            if _is_confined_child(mods_dir, child):
                _purge_live_mod_dir(child)
    if _is_plain_dir(raw_dir := live_dir / "raw"):
        for dig in digests:
            for raw_file in raw_dir.glob(f"{dig}-*.json"):
                if _is_confined_child(raw_dir, raw_file) and _is_plain_file(raw_file):
                    raw_file.unlink(missing_ok=True)


_PURGED_REQUEST_SUFFIXES = (
    ".request.json",
    ".response.md",
    ".review.json",
    SIGNAL_AUTHORITY_NOTE,
    COMPACTION_NOTE,
    method_scripts.RECORD_SUFFIX,
    CASH_BRIDGE_NOTE,
)


def _is_purged_request_file(name: str) -> bool:
    return (
        name.endswith(_PURGED_REQUEST_SUFFIXES) or ".review-" in name or ".method-checks-" in name
    )


def _purge_requests_modules(directory: Path, affected: Collection[str]) -> None:
    if not _is_plain_dir(req_root := directory / "requests"):
        return
    for mod in affected:
        if not _is_plain_dir(mod_dir := req_root / mod):
            continue
        for fp_dir in mod_dir.iterdir():
            if _is_plain_dir(fp_dir):
                for item in fp_dir.iterdir():
                    if _is_plain_file(item) and _is_purged_request_file(item.name):
                        item.unlink(missing_ok=True)


def _purge_inputs(
    directory: Path, remove_shas: Collection[str], preserved_shas: Collection[str]
) -> None:
    if not _is_plain_dir(inputs_dir := directory / "inputs"):
        return
    for sha in set(remove_shas) - set(preserved_shas):
        if _is_plain_file(target := inputs_dir / sha):
            target.unlink(missing_ok=True)


def _purge_staging(staging: Path | None, delivery_manifest: Path | None = None) -> None:
    if staging is not None and staging.exists() and not staging.is_symlink():
        shutil.rmtree(staging)
    if delivery_manifest is not None and _is_plain_file(delivery_manifest):
        delivery_manifest.unlink(missing_ok=True)


def _record_unpurged_held(modules: _ModuleLoop, unpurged_held: AbstractSet[str]) -> None:
    if unpurged_held:
        with modules._persistence_changed:
            modules.unpurged_modules.update(unpurged_held)


def _purge_unpublished_on_revocation(
    modules: _ModuleLoop,
    retained: Mapping[str, bytes],
    sources: Mapping[str, bytes],
    preserved_shas: Collection[str],
    pending: tuple[Path | None, Path | None] = (None, None),
) -> None:
    """Purge all unpublished revoked-module content across the 6 output trees."""
    # A module whose writer is still stalled keeps its files (the writer holds them): the rest
    # is purged, and the timeout is raised at the end so the incomplete note is recorded.
    held = modules.stop_persistence()
    directory = modules.directory
    with modules._persistence_changed:
        prior_unpurged = set(modules.unpurged_modules)
        purged_snapshot = set(modules.purged_modules)
    all_affected = modules.affected_modules_on_revocation() | purged_snapshot | prior_unpurged
    unpurged_held = held & (all_affected - purged_snapshot)
    affected = all_affected - purged_snapshot - held
    # Record held modules before deletion so a failing Purge 1 still triggers Purge 2 on drain.
    _record_unpurged_held(modules, unpurged_held)
    if affected or not purged_snapshot:
        staging, delivery_manifest = pending
        _purge_live_tree(directory, affected)
        _purge_requests_modules(directory, affected)
        extra = (
            ({_sha(raw) for k, raw in sources.items() if k.startswith(PRIOR_PREFIX)})
            | ({modules.changes.sha256} if modules.changes is not None else set())
            if "CP-8" in affected
            else set()
        )
        remove_shas = {_sha(retained[m]) for m in affected if m in retained} | extra
        keep_shas = set(preserved_shas) | {
            _sha(raw) for mod, raw in retained.items() if mod not in all_affected or mod in held
        }
        _purge_inputs(directory, remove_shas, keep_shas)
        if _is_plain_dir(inputs := directory / "inputs"):
            (inputs / NEWS_PACK_VIEW_NAME).unlink(missing_ok=True)
        _purge_staging(staging, delivery_manifest)
    with modules._persistence_changed:
        modules.purged_modules.update(affected)
        modules.unpurged_modules.difference_update(affected)
        modules.unpurged_modules.update(unpurged_held)
    if unpurged_held:
        raise _PersistenceDrainTimeout(unpurged_held)


def _purge_after_stop(
    error: BaseException, purge: Callable[[], None], *, deferred: bool = False
) -> None:
    """Preserve the launch's stop if cleanup fails. A deferred failure is also logged."""
    try:
        purge()
    except _PersistenceDrainTimeout as incomplete:
        note = "revocation purge incomplete: artifact writes did not drain"
        if incomplete.modules:
            log.warning(
                "revocation purge incomplete; unpurged affected modules: %s",
                ", ".join(sorted(incomplete.modules)),
            )
    except (Exception, KeyboardInterrupt) as failed:  # noqa: BLE001 -- preserve the stop
        note = f"revocation purge failed: {type(failed).__name__}"
    else:
        return
    error.add_note(note)
    if deferred:
        log.warning("%s", note)


def _purge_comparison_on_revocation(
    directory: Path,
    sources: Mapping[str, bytes],
    instructions: bytes,
    staging: Path | None = None,
) -> None:
    _purge_live_tree(directory, ("CP-8",))
    _purge_requests_modules(directory, ("CP-8",))
    remove_shas = {_sha(raw) for raw in (*sources.values(), instructions)}
    _purge_inputs(directory, remove_shas, ())
    _purge_staging(staging, None)


def _verify_delivered_attempt_seal(
    directory: Path, entry: HandoffInput, aggregate_admitted: AdmittedSignalSet
) -> None:
    response = directory / entry.path
    attempt = response.name.removesuffix(".response.md")
    review_path = response.with_name(f"{attempt}.review.json")
    review_raw = _read_attempt_file(directory, review_path)
    auth_path = response.with_name(f"{attempt}{SIGNAL_AUTHORITY_NOTE}")
    auth_raw = _read_attempt_file(directory, auth_path)
    if review_raw is None:
        raise SignalAuthorityRevoked("signal_authority_missing")
    review = _parse_attempt_review(review_raw, review_path.name)
    if "signal_authority_sha256" not in review and auth_raw is not None:
        raise SignalAuthorityRevoked("signal_authority_spurious")
    if auth_raw is None:
        raise SignalAuthorityRevoked("signal_authority_missing")
    if _sha(auth_raw) != review["signal_authority_sha256"]:
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
    if review.get("response_sha256") != entry.sha256:
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
    module_admitted = AdmittedSignalSet.from_bytes(auth_raw)
    bad_store = module_admitted.signal_store_id not in (None, aggregate_admitted.signal_store_id)
    if bad_store or not set(module_admitted.items).issubset(aggregate_admitted.items):
        raise SignalAuthorityRevoked("signal_authority_tampered")


def _verify_delivery_signal_seals(
    directory: Path,
    request: DeliveryRequest,
    aggregate_admitted: AdmittedSignalSet,
    execution: str = "host-session",
) -> None:
    if directory.is_symlink() or directory.is_junction():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    for module, entry in request.handoffs.items():
        if origin := request.legacy_signal_origins.get(module):
            if entry.sha256 != origin.response_sha256:
                raise SignalAuthorityRevoked("signal_authority_tampered")
            cpos_history.verify_legacy_attempt(
                directory, module, Path(entry.path).as_posix(), origin
            )
        else:
            _verify_delivered_attempt_seal(directory, entry, aggregate_admitted)
    if execution == "host-session":
        try:
            cpos_history.requests_signal_authority(directory)
        except (Refused, OSError, ValueError) as exc:
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc


def run_handoffs(  # noqa: C901, PLR0912, PLR0913, PLR0915 -- legacy orchestrator; events is one more observer
    manifest: Path,
    directory: Path,
    *,
    execute: Callable[[HandoffTask], bytes],
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
    on_handoff: Callable[[HandoffTask, bytes], None] | None = None,
    events: Path | None = None,
    width: int | None = 1,
    host_waiting: Iterable[str] = (),
    host_answered: Iterable[str] = (),
    signal_authority_verifier: SignalAuthorityVerifier | None = None,
    signal_root: Path | None = None,
    _writer: "_RunWriter | None" = None,
    legacy_signal_origins: dict[str, LegacySignalOrigin] | None = None,
    prior_workspace: Path | None = None,
) -> Path:
    """CP-OS exchange: plan, retain, check, pass current handoffs, deliver.

    Paid execution must use the explicit bounded live executor. The required
    checker compares output with instructions/evidence;
    Markdown shape alone is never analytical approval. Reusing this directory
    rechecks retained answers. Changed instructions/sources invalidate the affected
    requests and their actual consumers. All revisions remain retained. A crash
    after dispatch without retained output refuses automatic repeat. Explicitly
    retained handoffs are checked without executor calls, only when their pinned
    source and upstream context still match; completion records each module's origin.
    An optional observer runs after each checked response is durable and before
    the next module. It may stop for evidence review; resume rechecks the bytes.
    The start observer runs before each module is dispatched.
    With ``events`` (a live run's directory) each module, the delivery and its
    completion are appended to ``events.jsonl`` there; otherwise nothing is written.
    Their declared consumed inputs bound reuse planning; a checked published case
    does not trigger a new analytical build merely to satisfy a native producer.
    ``width`` is how many modules may be in flight at once (``_ModuleLoop``): one is the
    serial loop, None no limit; more needs an ``execute`` that may be called from several threads.
    In parallel host mode, ``host_waiting`` and then ``host_answered`` are read under the run
    lock. Outstanding requests reserve slots against fresh ones, and answered modules that can
    still be rechecked start before any further requests. Waiting takes precedence when a module
    appears in both sets.
    """
    _check_width(width)
    workflow_raw = manifest.read_bytes()
    request = HandoffPlan.model_validate_json(workflow_raw)
    if request.rv_snapshot_pins:
        rv_history_pin.verify_pinned_rv_snapshots(manifest.parent, request.rv_snapshot_pins)
    live = _live_binding(request, execute, directory, check)
    from deploy_workflow.model.handoff import HandoffExecutor

    verifier = (
        signal_authority_verifier
        if signal_authority_verifier is not None
        else (
            execute.signal_authority_verifier
            if isinstance(execute, HandoffExecutor)
            else make_signal_authority_verifier(signal_root)
        )
    )
    effective_signal_root = (
        signal_root
        if signal_root is not None
        else (verifier.signal_root if isinstance(verifier, _BoundSignalVerifier) else None)
    )
    if request.execution == "live-provider" and request.layout is None:
        raise ValueError("cpos_layout: a live-provider run needs a delivery layout")
    if request.layout is None and (
        request.run.pathway != "credit_snapshot"
        or request.run.case_kind != "public"
        or request.run.requested_modules != PUBLIC_S1A_MODULES
    ):
        raise ValueError("cpos_scope: only the public five-section handoff snapshot is supported")
    planned = plan(
        request.run.requested_modules,
        retained={m: tuple(spec.upstream) for m, spec in request.retained_handoffs.items()},
    )
    if request.layout is not None:
        from deploy_vii.report_view import pathways

        selected_modules = set(planned)
        # CP-8 is allowed here: in a run it compares with the pinned earlier run. The comparison
        # of two delivered bundles (`run_comparison`) is a different route.
        if selected_modules & {"CP-MODEL", "CP-MEMO", "CP-OS"}:
            raise ValueError(
                "cpos_scope: select analytical Markdown modules; the Model uses its existing route"
            )
        preset = next(p for p in pathways() if p.id == request.run.pathway)
        if (
            len(set(request.layout.blocks)) != len(request.layout.blocks)
            or not set(request.layout.blocks) <= set(preset.blocks)
            or {r.block_id for r in request.layout.routes} != set(request.layout.blocks)
            or any(
                r.module_id not in selected_modules
                and not (r.module_id == "CP-MODEL" and request.model is not None)
                for r in request.layout.routes
            )
            or any(r.module_id not in selected_modules for r in request.layout.front)
        ):
            raise ValueError(
                "cpos_layout: route selected modules to unique blocks of the requested pathway"
            )
    analysts = tuple(m for m in planned if m != "CP-MODEL")
    hybrid_mode = effective_hybrid_mode(request.cp5_hybrid, request.cp5_hybrid_mode)
    ordered = hybrid_order(analysts, mode=hybrid_mode) if hybrid_mode is not None else analysts
    audits = frozenset(ordered).difference(analysts)
    legacy_origins = legacy_signal_origins or {}
    if legacy_origins.keys() - set(analysts) or "CP-NEWS" in legacy_origins:
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    if request.publish_forecast and (request.layout is None or "CP-1" not in ordered):
        raise ValueError("cpos_forecast: a forecast needs a layout and the CP-1 module")
    if set(request.instructions) != set(ordered):
        raise ValueError("cpos_instructions: exactly one pinned instruction per analytical module")
    if set(request.retained_handoffs) - set(ordered):
        raise ValueError("cpos_retained_inputs: handoff names must be selected analytical modules")
    retained_origins = _retained_origins(manifest.parent, request, directory)
    sources = _pinned_inputs(manifest.parent, request.sources)
    instructions = _pinned_inputs(manifest.parent, request.instructions)
    retained = _pinned_inputs(manifest.parent, request.retained_handoffs)
    # Each module is sent only its declared producers' handoffs (CP-5 every analyst before it).
    # Run tdg-all-001 (2026-11-10) sent every earlier handoff: CP-5's first request was 1 MB.
    producers = dependencies(analysts)
    if hybrid_mode is not None:
        producers = hybrid_dependencies(producers, mode=hybrid_mode)
    _refuse_decided_stale(ordered, producers, request.retained_handoffs)
    for module_id, raw in instructions.items():
        raw.decode("utf-8")
        if module_id in audits and not is_audit_task(module_id, raw):
            raise ValueError(f"cpos_instructions: {module_id} needs its versioned audit marker")
    model_inputs = {} if request.model is None else dict(request.model.extra_handoffs)
    if request.model is not None and request.model.forecast_exact is not None:
        model_inputs["forecast_exact"] = request.model.forecast_exact
    model_raws = _pinned_inputs(manifest.parent, model_inputs)
    identity = request.model_dump(
        mode="json",
        exclude={
            "sources",
            "instructions",
            "retained_handoffs",
            "model",
            "layout",
            "publish_forecast",
        },
    )
    directory.mkdir(parents=True, exist_ok=True)
    writer_scope = _run_writer(directory) if _writer is None else contextlib.nullcontext(_writer)
    with writer_scope as writer:
        # A finished host folder is answered, and a replay or synthetic run refused, before
        # anything is written: neither may put an identity.json back (host-mode-port, F7).
        if (
            request.execution != "live-provider"
            and (delivered := _recorded_delivery(directory)) is not None
        ):
            if request.execution == "host-session":
                return _host_delivered(directory, workflow_raw, delivered)
            # A replay checks bytes by delivering them; a finished folder cannot take it.
            raise ValueError(
                "cpos_delivered: the folder already holds its delivery; replay into a new "
                "folder to check the bytes"
            )
        _put(directory / "identity.json", json.dumps(identity, sort_keys=True).encode())
        delivered = _recorded_delivery(directory)  # after the identity: same request, or refused
        if delivered is not None:
            print(
                f"Delivered: {delivered.relative_to(directory)} (recorded by the earlier launch of "
                "this run; no new call, the delivery is left as it is)",
                file=sys.stderr,
            )
            _report_withheld_model(directory, delivered)
            return delivered
        if (directory / "inputs").is_symlink():
            raise SignalAuthorityRevoked("signal_authority_symlink")
        for raw in (
            *sources.values(),
            *instructions.values(),
            *retained.values(),
            *model_raws.values(),
        ):
            _put(directory / "inputs" / _sha(raw), raw)
        if NEWS_PACK_SEALED_NAME in sources:
            pack_path = directory / "inputs" / NEWS_PACK_SEALED_NAME
            if pack_path.is_symlink():
                raise SignalAuthorityRevoked("signal_authority_symlink")
            _put(pack_path, sources[NEWS_PACK_SEALED_NAME])
        waiting = frozenset(host_waiting) if request.execution == "host-session" else frozenset()
        answered = (
            (frozenset(host_answered) & frozenset(ordered)) - waiting
            if request.execution == "host-session"
            else frozenset()
        )
        modules = _ModuleLoop(
            request,
            directory,
            ordered,
            producers,
            sources,
            instructions,
            retained,
            execute,
            check,
            on_handoff,
            events,
            manifest_dir=manifest.parent,
            retained_origins=retained_origins,
            signal_authority_verifier=verifier,
            legacy_signal_origins=legacy_origins,
            prior_workspace=prior_workspace,
            signal_root=effective_signal_root,
            host_waiting=waiting,
            host_answered=answered,
        )
        preserved_shas = {
            _sha(raw) for k, raw in sources.items() if not k.startswith(PRIOR_PREFIX)
        } | {_sha(raw) for raw in (*instructions.values(), *model_raws.values())}

        def purge(loop: _ModuleLoop) -> None:
            _purge_unpublished_on_revocation(loop, retained, sources, preserved_shas)

        modules.shutdown_purge = writer, purge
        try:
            at_once, _ = effective_width(
                width,
                retained=bool(request.retained_handoffs),
                per_module_audits=hybrid_mode == "per_module",
                host=request.execution == "host-session" and hybrid_mode is not None,
            )
            modules.run(at_once)
        except BaseException as error:
            try:
                if isinstance(error, SignalAuthorityRevoked) or modules.reported_revocations():
                    _purge_after_stop(error, partial(purge, modules))
            finally:
                modules.foreground_purge_done.set()
            raise
        # Audits are the run's own checks: the delivery is built from the modules alone.
        ordered = tuple(m for m in ordered if m not in audits)
        handoffs = modules.handoffs
        selected = {m: path for m, path in modules.selected.items() if m not in audits}
        changes, not_produced = modules.changes, modules.not_produced
        layout = request.layout
        if "CP-8" in ordered and "CP-8" not in handoffs:
            ordered = tuple(m for m in ordered if m != "CP-8")
            changes = None
            print(f"{NOT_PRODUCED}{not_produced}", file=sys.stderr)
            log.warning("CP-8 was not produced; the run delivers without it: %s", not_produced)
            if events is not None:
                append_event(events, "changes_not_produced", reason=str(not_produced))
        changes_note = request.changes_note
        if not_produced is not None:
            changes_note = f"{NOT_PRODUCED}{not_produced}"
            if layout is not None:
                scope = layout.scope.replace(DELIVERED_WHOLE, "")
                scope += f" Changes since the last run (CP-8): {changes_note}."
                layout = layout.model_copy(update={"scope": scope})
        forecast, failure = request.publish_forecast, None
        if forecast:
            try:
                source = "CP-2G" if "CP-2G" in handoffs else "CP-1"
                if source == "CP-2G":
                    cpos_forecast.require_stated_scale(handoffs["CP-1"], handoffs[source])
                cpos_forecast.model_files(handoffs["CP-1"], handoffs[source], source, history=True)
                if source == "CP-1":
                    cpos_forecast.require_layer1_scale(handoffs["CP-1"])
            except ValueError as error:
                # Fail-open, by design and only for ValueError (the inputs block is missing or
                # invalid): the report is complete without the forecast, so the run still
                # delivers, and the reason is logged here, in the completion record and on stderr.
                # With CP-2G absent the block is CP-1's layer-1 block, which is never a blocking
                # check on CP-1 (owner, 2026-11-11): its fault only withholds the model.
                forecast, failure = False, str(error)
                print(f"Model not published: {failure}", file=sys.stderr)
                if events is not None:
                    append_event(events, "model_not_published", reason=failure)
        if events is not None:
            append_event(events, "delivery_started")
        aggregate_admitted = modules.aggregate_admitted(ordered)
        delivered_modules = ordered if layout is not None else ("CP-1", "CP-1A", "CP-2")
        delivered_execution = _delivered_execution(
            directory, request, _module_execution(delivered_modules, retained, request)
        )
        delivered_handoffs = {
            m: HandoffInput(path=selected[m], sha256=_sha(handoffs[m])) for m in delivered_modules
        }
        delivery_request = DeliveryRequest(
            run=request.run,
            handoffs=delivered_handoffs,
            module_compaction=_delivery_compaction(directory, selected, delivered_modules),
            module_writer=module_writers(
                (manifest.parent, request),
                directory,
                delivered_handoffs,
                delivered_execution,
                partial(_read_verified_pin, no_symlink_walk=True),
            ),
            layout=layout,
            forecast=forecast,
            history=forecast,  # a new run publishes the history record with its forecast
            changes=changes,
            changes_note=changes_note if not_produced is not None else None,
            module_execution=delivered_execution if request.layout is not None else None,
            signal_authority_schema="signal_authority/1",
            signal_authority=aggregate_admitted.to_dict(),
            legacy_signal_origins={
                m: origin for m, origin in legacy_origins.items() if m in handoffs
            },
            model=None
            if request.model is None
            else request.model.model_copy(
                update={
                    "extra_handoffs": {
                        k: HandoffInput(path="inputs/" + spec.sha256, sha256=spec.sha256)
                        for k, spec in request.model.extra_handoffs.items()
                    },
                    "forecast_exact": None
                    if request.model.forecast_exact is None
                    else HandoffInput(
                        path="inputs/" + request.model.forecast_exact.sha256,
                        sha256=request.model.forecast_exact.sha256,
                    ),
                }
            ),
        )
        delivery_raw = delivery_request.model_dump_json(indent=2).encode()
        manifest_id = _sha(delivery_raw)
        delivery_manifest = directory / f"delivery-{manifest_id}.json"
        staging: Path | None = None
        written_manifest: Path | None = None
        try:
            _verify_delivery_signal_seals(
                directory, delivery_request, aggregate_admitted, request.execution
            )
            _put(delivery_manifest, delivery_raw)
            written_manifest = delivery_manifest
            publication = delivery_files(delivery_manifest)
            hashes = {name: _sha(raw) for name, raw in publication.items()}
            delivery_id = _sha(json.dumps(hashes, sort_keys=True).encode())
            destination = directory / "deliveries" / delivery_id
            verify_admitted_signal(aggregate_admitted, verifier)
            if not destination.exists():
                staging = directory / "pending-deliveries" / uuid4().hex
                deliver(delivery_manifest, staging)
                verify_delivery(delivery_manifest, staging)
                verify_admitted_signal(aggregate_admitted, verifier)
            _verify_delivery_signal_seals(
                directory, delivery_request, aggregate_admitted, request.execution
            )
            if staging is not None:
                destination.parent.mkdir(parents=True, exist_ok=True)
                platform_io.replace(staging, destination)
        except SignalAuthorityRevoked:
            _purge_unpublished_on_revocation(
                modules, retained, sources, preserved_shas, (staging, written_manifest)
            )
            raise
        receipt = verify_delivery(delivery_manifest, destination)
        completion = {
            "kind": "cpos-handoff-snapshot/1"
            if request.layout is None
            else "cpos-markdown-delivery/1",
            "execution": request.execution,
            "scope": layout.scope
            if layout is not None
            else "public five-section snapshot"
            + (
                " plus deterministic HTML Model/charts/calculation JSON"
                if request.model is not None
                else "; Model publication not requested"
            )
            + "; not full pathway/native acceptance",
            "provider_cap_usd": str(request.provider_cap_usd) if live else 0,
            "modules": {m: selected[m] for m in ordered if m in selected},
            "module_execution": _module_execution(ordered, retained, request),
            "cp_model_published": request.model is not None,
            "cp_forecast_published": forecast,
            "forecast_failure": failure,
            **({} if changes_note is None else {"changes": changes_note}),
            "delivery_manifest_sha256": manifest_id,
            "delivery_sha256": _sha(receipt.read_bytes()),
            "workflow_sha256": _sha(workflow_raw),
            **({"published_at": datetime.now(UTC).isoformat()} if live else {}),
        }
        completion_raw = json.dumps(completion, indent=2).encode()
        _put(directory / f"completed-{_sha(completion_raw)}.json", completion_raw)
        if events is not None:
            append_event(events, "delivered")
        return receipt


def _cp8_unaccepted(error: BaseException) -> bool:
    """Whether a failure of CP-8's loop is "not accepted within its bounds", "its hold does not fit
    the cap" or "its request is over the model's context" (`ContextTooLong`, raised before the call
    is sent): the three refusals the run survives. A provider stop, an overrun, an interrupted or
    already started call is not one of them."""
    return isinstance(error, (BudgetExhausted, ContextTooLong)) or str(error).startswith(
        ("cpos_live_not_accepted: CP-8", "cpos_module_failed: CP-8")
    )


def _recorded_delivery(directory: Path) -> Path | None:
    """The receipt of the delivery an earlier launch of this run folder completed, or None. A
    delivered run is finished: its relaunch makes no call and keeps every decision it recorded
    (CP-8 not produced, the forecast withheld). Delivering again would add a second completion
    record whenever the bytes differ (changed rendering, or a forecast that now passes), and the
    library lists a run with two as ambiguous, so neither delivery would be shown."""
    try:  # a record that names no receipt matches no folder
        records = completion_records(directory)
        if not records:
            return None
        if len(records) > 1:
            raise ValueError(
                "cpos_delivered: the folder holds more than one completion record; start a new run"
            )
        [(_, record)] = records
        folder, _ = delivery_folder(
            directory, str(record.get("delivery_sha256")), receipt_hash=True
        )
    except (Refused, OSError) as error:
        why = error if isinstance(error, Refused) else type(error).__name__
        raise ValueError(
            f"cpos_delivered: {why}; the folder is finished, start a new run"
        ) from error
    return directory / folder / "delivery.json"


_HOST_MANIFEST_SHA = re.compile(r"^[0-9a-f]{64}$")
_HOST_RESPONSE_PATH = re.compile(
    r"^requests/([A-Z0-9-]+)/([0-9a-f]{64})/([1-9][0-9]*)\.response\.md$"
)


def _verify_host_completion(
    directory: Path, record: Mapping[str, Any], delivery_manifest: Mapping[str, Any]
) -> None:
    handoffs = delivery_manifest.get("handoffs")
    modules = record.get("modules")
    module_execution = record.get("module_execution")
    if (
        not isinstance(handoffs, dict)
        or not isinstance(modules, dict)
        or not isinstance(module_execution, dict)
        or set(modules) != set(handoffs)
        or set(module_execution) != set(handoffs)
    ):
        raise ValueError("the completion record's modules do not match the delivery manifest")
    for module, rec_path in modules.items():
        spec = handoffs[module]
        if (
            not isinstance(module, str)
            or not isinstance(rec_path, str)
            or not isinstance(spec, dict)
            or spec.get("path") != rec_path
            or module_execution.get(module) not in ("host-session", "retained-response-replay")
        ):
            raise ValueError(f"the completion record's entry for {module} is invalid")
        posix_path = PureWindowsPath(rec_path).as_posix()
        if posix_path.startswith("/") or ".." in PureWindowsPath(rec_path).parts:
            raise ValueError(f"the completion record's path for {module} escapes the run")
        match = _HOST_RESPONSE_PATH.fullmatch(posix_path)
        if not match or match[1] != module:
            raise ValueError(f"the completion record's path for {module} is not a response path")
        read_pinned(directory, posix_path, spec.get("sha256"))


def _host_delivered(directory: Path, workflow_raw: bytes, delivered: Path) -> Path:
    """The delivery of a finished host-session folder, returned only when it is still this run's:
    the folder's one completion record is host-session, names the manifest read
    (``workflow_sha256``), names a valid pinned delivery manifest, matches ``modules`` and
    ``module_execution`` to that manifest's confined response paths, and rebuilds byte for byte from
    the retained answers (``verify_delivery``). Otherwise ``cpos_delivered`` with the reason.
    Writes nothing. A replay or synthetic run is never admitted to a finished folder
    (`run_handoffs`)."""
    try:
        [(_, record)] = completion_records(directory)  # `_recorded_delivery` found exactly one
        if record.get("workflow_sha256") != _sha(workflow_raw):
            raise ValueError("the manifest is not the one the delivery was made from")
        if record.get("execution") != "host-session":
            raise ValueError("the completion record is not a host-session run")
        manifest_sha = record.get("delivery_manifest_sha256")
        if not isinstance(manifest_sha, str) or not _HOST_MANIFEST_SHA.fullmatch(manifest_sha):
            raise ValueError("the completion record does not name a valid delivery manifest sha256")
        manifest_name = f"delivery-{manifest_sha}.json"
        delivery_manifest = json_object(
            read_pinned(directory, manifest_name, manifest_sha), manifest_name
        )
        _verify_host_completion(directory, record, delivery_manifest)
        verify_delivery(directory / manifest_name, delivered.parent)
    except (ValueError, OSError, KeyError, RecursionError, MemoryError) as error:
        why = type(error).__name__ if isinstance(error, OSError) else error
        raise ValueError(
            f"cpos_delivered: {why}; the folder is finished, start a new run"
        ) from error
    _report_withheld_model(directory, delivered)
    return delivered


def _report_withheld_model(directory: Path, receipt: Path) -> None:
    """Say on stderr that a finished run's delivery holds a forecast model the library no longer
    publishes (D256); the library record and log carry the same reason."""
    folder = receipt.parent.relative_to(directory).as_posix()
    try:
        files = json.loads(receipt.read_bytes())["files"]
        reason = withheld_model(directory, folder, files)
    except (Refused, OSError) as error:
        why = error if isinstance(error, Refused) else type(error).__name__
        raise ValueError(
            f"cpos_delivered: {why}; the folder is finished, start a new run"
        ) from error
    if reason is not None:
        print(f"Forecast model withheld from the library: {reason}", file=sys.stderr)


def _module_execution(
    ordered: tuple[str, ...], retained: Mapping[str, object], request: HandoffPlan
) -> dict[str, Literal["host-session", "retained-response-replay", "synthetic", "live-provider"]]:
    """How each module was produced: a retained handoff is a replay whatever the run's mode."""
    return {m: "retained-response-replay" if m in retained else request.execution for m in ordered}


def _delivered_execution(
    directory: Path, request: HandoffPlan, execution: Mapping[str, str]
) -> dict[str, Any]:
    """The words a delivered module carries: a run whose call log shows adapter calls only reads
    ``synthetic`` where it recorded ``live-provider``, by the one rule the app, the Library and the
    workbook share (E-DL-08b). A run resumed from another run, with no call log of its own, reads
    the kind its resume chain shows (E-DL-08c, `library_index.chain_execution`). The completion
    record keeps the recorded value."""
    workflow = {"run": request.run.model_dump(mode="json"), "instructions": request.instructions}
    return displayed_execution(directory, workflow, execution)


def _require_live_route(config: str) -> None:
    if CONFIGS[config].provider != "copilot":
        raise ValueError("live CP-OS runs require a Copilot configuration")


def _live_binding(
    request: "HandoffPlan | ComparisonPlan",
    execute: Callable[[HandoffTask], bytes],
    directory: Path,
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
) -> bool:
    """Whether this run is live; refuse a live manifest or executor that is not the bounded
    live executor sharing this run's cap, state folder and checker."""
    from deploy_workflow.model.adapter import LiveAdapter
    from deploy_workflow.model.copilot_adapter import CopilotAdapter
    from deploy_workflow.model.handoff import HandoffExecutor

    if request.execution == "live-provider":
        _require_pathway_cap(request.run.pathway, request.provider_cap_usd)
    live = isinstance(execute, HandoffExecutor) and isinstance(
        execute.adapter, LiveAdapter | CopilotAdapter
    )
    if (request.execution == "live-provider") != live:
        raise ValueError("cpos_execution_mode: live mode requires the bounded live executor")
    if live and isinstance(execute, HandoffExecutor):
        _require_live_route(execute.adapter.config_id)
    if (
        live
        and isinstance(execute, HandoffExecutor)
        and (
            execute.budget.cap_usd != request.provider_cap_usd
            or execute.directory.resolve() != (directory / "live").resolve()
            or execute.check is not check
            or (
                isinstance(request, HandoffPlan)
                and request.cp5_hybrid
                and execute.audit_check is not cpos_cp5_audit.judged
            )
        )
    ):
        raise ValueError("cpos_live_binding: executor must share this run's cap, state and checker")
    return live


def live_adapter_for(
    selected: "ModelConfig", ruling: Path, environ: Mapping[str, str], rulings_root: Path | None
) -> "LiveAdapter | CopilotAdapter":
    """Build the sole live adapter. Its caller closes the runtime and its sessions."""
    _require_live_route(selected.config_id)
    from deploy_workflow.model.copilot_adapter import CopilotAdapter
    from deploy_workflow.model.turn import ModelSpec

    spec = ModelSpec(selected.config_id, selected.provider, selected.model, selected.effort)
    # a run opens its sessions on the long-context tier where the price covers it; Signal
    # builds its adapter without it and stays on the default tier
    return CopilotAdapter(
        spec, ruling, environ=environ, rulings_root=rulings_root, long_context=True
    )


def with_notes(error: BaseException) -> str:
    """``str(error)`` followed by its notes (a release failure is recorded as one), joined by "; "."""
    text = str(error)
    notes = "; ".join(n for n in getattr(error, "__notes__", ()) if n not in text)
    return f"{text}; {notes}" if notes else text


def _release(
    adapter: "LiveAdapter | CopilotAdapter", executor: "HandoffExecutor | None" = None
) -> None:
    """Close the Copilot adapter (it holds a runtime process); HTTP adapters hold nothing. Before
    it closes, the executor drains each module's session once more for a context summary still
    running when its module ended (the launcher totals the run's events after the close)."""
    from deploy_workflow.model.copilot_adapter import CopilotAdapter

    if isinstance(adapter, CopilotAdapter):
        try:
            if executor is not None:
                executor.drain_late()
        finally:
            adapter.close()


# The token a ruling's ``configs:`` line carries to let the research module search the web (owner,
# 2026-11-10: "Cp-dr supplies the peers"). Without it CP-DR reads only the run's files.
WEB_SEARCH_GRANT = "web-search"


def grant_ruled(grant: str, ruling: Path | None, rulings_root: Path | None = None) -> bool:
    """Whether ``ruling`` lists ``grant`` among its configs."""
    from deploy_workflow.model.adapter import LivePauseInForce, check_ruling

    if ruling is None:
        return False
    try:
        check_ruling(grant, ruling, rulings_root=rulings_root)
    except LivePauseInForce:
        return False
    return True


def web_search_ruled(ruling: Path | None, rulings_root: Path | None = None) -> bool:
    """Whether ``ruling`` lists ``web-search`` among its configs."""
    return grant_ruled(WEB_SEARCH_GRANT, ruling, rulings_root)


# The token that lets a hand-run launch assume CP-4C's distress trigger, for a screen test only
# (owner, 2026-11-25; `cpos_launch --test-assume-distress`).
TEST_DISTRESS_GRANT = "test-assume-distress"


def web_search_run(config: str, ruling: Path | None, rulings_root: Path | None = None) -> bool:
    """Whether a run of ``config`` searches the web: the ruling lists it and the provider is OpenAI.

    Search is OpenAI's hosted tool (``HandoffExecutor`` refuses it elsewhere), so a Claude run under
    the same ruling runs with search off rather than stopping."""
    return CONFIGS[config].provider == "openai" and web_search_ruled(ruling, rulings_root)


def host_web_search_run(config: str) -> bool:
    """Whether ``config`` uses CP-DR's host-controlled Python search path (Copilot configs)."""
    return CONFIGS[config].provider == "copilot"


_SIGNAL_TOKEN_RE = re.compile(r"[A-Za-z0-9]{2,}")
_V12_COLS = frozenset(
    (
        "kind",
        "state",
        "url",
        "ai_permitted",
        "shared_excerpt_permitted",
        "ai_epoch",
        "excerpt_epoch",
    )
)
_V12_EX = (
    "LOWER(TRIM(src.kind))!='filing' AND "
    "(LOWER(TRIM(src.kind))!='vendor_email' OR src.shared_excerpt_permitted=1)"
)
_V12_WHERE = (
    "LOWER(TRIM(src.state))='approved' AND LOWER(TRIM(src.kind))!='market' AND "
    "(LOWER(TRIM(src.kind))='filing' OR src.ai_permitted=1)"
)
_ORDER_LIMIT = "ORDER BY datetime(s.published_at) DESC, s.id DESC LIMIT ?"


def _table_cols(conn: sqlite3.Connection, table: str) -> frozenset[str]:
    return frozenset(str(r[1]).lower() for r in conn.execute(f"PRAGMA table_info({table})"))


def _run_signal_query(
    conn: sqlite3.Connection, where: str, params: Sequence[Any], *, v12: bool, fts: bool = False
) -> list[tuple[Any, ...]]:
    sc, stc = _table_cols(conn, "sources"), _table_cols(conn, "stories")
    hp = ["LOWER(TRIM(src.kind))='vendor_email'"] if "kind" in sc else []
    hp += ["COALESCE(s.fetch_eligible,0)=0"] if "fetch_eligible" in stc else []
    hp += ["s.display_only_url IS NOT NULL"] if "display_only_url" in stc else []
    hid = " OR ".join(hp)
    lk = f"CASE WHEN ({hid}) THEN '' ELSE s.link END" if hid else "s.link"
    if not v12:
        src = "stories_fts f JOIN stories s ON s.id=f.rowid" if fts else "stories s"
        sm = "CASE WHEN LOWER(TRIM(src.kind))='filing' THEN '' ELSE s.summary END"
        w = [where] + (["LOWER(TRIM(src.state))='approved'"] if "state" in sc else [])
        w += ["LOWER(TRIM(src.kind))!='market'"] if "kind" in sc else []
        if "ai_permitted" in sc:
            ex = "(LOWER(TRIM(src.kind))='filing' OR src.ai_permitted=1)"
            w.append(ex if "kind" in sc else "src.ai_permitted=1")
        sel = f"SELECT s.title,src.name,s.published_at,{lk},{sm if 'kind' in sc else 's.summary'}"
        sql = f"{sel} FROM {src} JOIN sources src ON src.id=s.source_id WHERE {' AND '.join(w)}"
        return conn.execute(f"{sql} {_ORDER_LIMIT}", params).fetchall()
    sm = f"CASE WHEN {_V12_EX} THEN substr(s.summary, 1, 300) ELSE '' END"
    c = "src.id,src.kind,src.url,src.shared_excerpt_permitted,src.ai_epoch,src.excerpt_epoch"
    q = f"SELECT s.title,src.name,s.published_at,{lk},{sm},CASE WHEN ({hid}) THEN 0 ELSE 1 END,{c}"
    q += f" FROM stories s JOIN sources src ON src.id=s.source_id WHERE {_V12_WHERE} AND {where}"
    return conn.execute(f"{q} {_ORDER_LIMIT}", params).fetchall()


def _query_signal_fts(
    c: sqlite3.Connection, toks: Sequence[str], cut: str, n: int, *, v12: bool = True
) -> list[tuple[Any, ...]]:
    m = " ".join(f'"{tok}"' for tok in toks)
    src_cols = _table_cols(c, "sources")
    sub = "s.id IN (SELECT rowid FROM stories_fts WHERE stories_fts MATCH ?)"
    if not v12 and "kind" not in src_cols:
        w = "stories_fts MATCH ? AND date(s.published_at) <= ?"
        return _run_signal_query(c, w, (m, cut, n), v12=False, fts=True)
    ex = _V12_EX if v12 else "LOWER(TRIM(src.kind))!='filing'"
    w = f"date(s.published_at)<=? AND (({ex} AND {sub}) OR ((NOT ({ex})) AND {sub}))"
    return _run_signal_query(c, w, (cut, m, f"{{title}} : ({m})", n), v12=v12)


def _query_signal_like(
    c: sqlite3.Connection, toks: Sequence[str], cut: str, n: int, *, v12: bool = True
) -> list[tuple[Any, ...]]:
    ex = _V12_EX if v12 else "LOWER(TRIM(src.kind))!='filing'"
    use_ex = v12 or "kind" in _table_cols(c, "sources")
    s_expr = f"(CASE WHEN {ex} THEN s.summary ELSE '' END)" if use_ex else "s.summary"
    clauses = " AND ".join(f"(s.title LIKE ? OR {s_expr} LIKE ?)" for _ in toks)
    params: list[Any] = [cut, *(f"%{tok}%" for tok in toks for _ in (0, 1)), n]
    return _run_signal_query(c, f"date(s.published_at) <= ? AND {clauses}", params, v12=v12)


def _query_signal_rows(
    conn: sqlite3.Connection, tokens: Sequence[str], cutoff: str, limit: int, *, v12: bool
) -> list[tuple[Any, ...]]:
    fts_q = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stories_fts'"
    if conn.execute(fts_q).fetchone() is None:
        return _query_signal_like(conn, tokens, cutoff, limit, v12=v12)
    try:
        return _query_signal_fts(conn, tokens, cutoff, limit, v12=v12)
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc).lower():
            raise
        return _query_signal_like(conn, tokens, cutoff, limit, v12=v12)


def _signal_store_id(conn: sqlite3.Connection) -> str | None:
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'"
    ).fetchone():
        return None
    row = conn.execute("SELECT value FROM meta WHERE key = 'store_id'").fetchone()
    val = str(row[0]).strip() if row and row[0] is not None else ""
    return val or None


_K5 = ("title", "source", "published_at", "link", "summary")
_K9 = ("fetch_eligible", "source_id", "source_kind", "source_url", "shared_excerpt_permitted")
_ROW_KEYS = (*_K5, *_K9, "used_excerpt", "ai_epoch", "excerpt_epoch", "signal_store_id")


def _signal_row_dict(row: tuple[Any, ...], store_id: str | None) -> dict[str, Any]:
    if len(row) == 5:
        return dict(zip(_ROW_KEYS[:5], row, strict=True))
    t, src, pub, lk, sm, el, sid, kd, su, ex, ae, ee = row
    kd_s, ex_ok = str(kd).strip().lower(), ex == 1
    sum_txt = str(sm or "") if (kd_s != "filing" and (kd_s != "vendor_email" or ex_ok)) else ""
    ve = kd_s == "vendor_email"
    vals: tuple[Any, ...] = (t, src, pub, "" if ve else lk, sum_txt, 0 if ve else int(el))
    vals += (int(sid), kd_s, str(su), ex_ok, bool(sum_txt), int(ae), int(ee), store_id)
    return dict(zip(_ROW_KEYS, vals, strict=True))


def _signal_rows_from_db(
    db_path: Path, query: str, cutoff: date, limit: int, *, require_authority: bool = False
) -> list[dict[str, Any]]:
    from deploy_workflow.research.weblookup import SignalArchiveUnavailable

    if not db_path.is_file():
        if require_authority:
            raise SignalArchiveUnavailable("local Signal database is unavailable")
        # Documented fail-open, as for a bad database below: the research loop goes on without the
        # archive, and the log names the path, so a mistyped --signal-root is not read as no news.
        log.warning("signal_search found no Signal database at %s; returning no stories", db_path)
        return []
    tokens = _SIGNAL_TOKEN_RE.findall(query)[:6]
    if not tokens:
        return []
    bounded, cutoff_iso, conn = min(max(1, limit), 50), cutoff.isoformat(), None
    try:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
        conn.execute("PRAGMA query_only = ON")
        if require_authority:
            # Keep schema, store identity, and returned rows on one read-only snapshot.
            conn.execute("BEGIN DEFERRED")
            conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        cols = _table_cols(conn, "sources")
        v12 = _V12_COLS <= cols
        if require_authority and not v12:
            raise SignalArchiveUnavailable(
                "local Signal schema cannot provide verifiable source records"
            )
        ve_q = "SELECT 1 FROM sources WHERE LOWER(TRIM(kind))='vendor_email' LIMIT 1"
        if not v12 and "kind" in cols and conn.execute(ve_q).fetchone():
            log.warning("signal_search refused legacy schema for vendor_email on %s", db_path.name)
            return []
        store_id = _signal_store_id(conn) if v12 else None
        if v12 and not store_id:
            if require_authority:
                raise SignalArchiveUnavailable("local Signal store identity is unavailable")
            log.warning("signal_search refused v12 DB missing meta.store_id on %s", db_path.name)
            return []
        rows = _query_signal_rows(conn, tokens, cutoff_iso, bounded, v12=v12)
        return [_signal_row_dict(row, store_id) for row in rows]
    except sqlite3.Error as exc:
        if require_authority:
            log.warning("signal_search could not verify the local archive: %s", type(exc).__name__)
            raise SignalArchiveUnavailable("local Signal archive cannot be read") from exc
        # Documented fail-open: local Signal archive is auxiliary; a busy/corrupt DB must not
        # crash CP-DR's research loop, so we log a warning and return an empty hit list.
        log.warning("signal_search read failed on %s: %s", db_path.name, exc)
        return []
    finally:
        if conn is not None:
            conn.close()


def make_signal_story_search(
    signal_root: Path | None,
    *,
    require_authority: bool = False,
) -> Callable[[str, date, int], list[dict[str, Any]]] | None:
    """Return a read-only story callback; optionally require the modern authority schema."""
    if signal_root is None:
        return None
    db = signal_root / "signal" / "signal.db"
    return lambda q, c, lim: _signal_rows_from_db(
        db, q, c, lim, require_authority=require_authority
    )


def _col_int(val: Any, reason: str) -> int:
    try:
        if val is not None and not isinstance(val, bool) and isinstance(val, int | str):
            return int(val)
    except ValueError as exc:
        raise SignalAuthorityRevoked(reason) from exc
    raise SignalAuthorityRevoked(reason)


def _verify_admitted_row(item: Any, row: tuple[Any, ...] | None) -> None:
    if row is None:
        raise SignalAuthorityRevoked("signal_source_missing")
    _, st, kd, url, ai_p, ex_p, ai_ep, ex_ep = row
    st_s, kd_s = str(st or "").strip().lower(), str(kd or "").strip().lower()
    if st_s != "approved" or kd_s != item.source_kind or url != item.source_url or kd_s == "market":
        raise SignalAuthorityRevoked("signal_source_revoked")
    if kd_s == "filing":
        if item.used_excerpt:
            raise SignalAuthorityRevoked("signal_filing_excerpt_disallowed")
        return
    r_ai, r_ex = "signal_ai_revoked", "signal_excerpt_revoked"
    if _col_int(ai_p, r_ai) != 1 or _col_int(ai_ep, r_ai) != item.ai_epoch:
        raise SignalAuthorityRevoked(r_ai)
    if (
        kd_s == "vendor_email"
        and item.used_excerpt
        and (_col_int(ex_p, r_ex) != 1 or _col_int(ex_ep, r_ex) != item.excerpt_epoch)
    ):
        raise SignalAuthorityRevoked(r_ex)


def verify_signal_authority(db_path: Path, admitted: AdmittedSignalSet) -> None:
    """Verify every admitted Signal source against a live read-only WAL snapshot."""
    if not admitted.items:
        return
    if not (admitted.signal_store_id and admitted.signal_store_id.strip()):
        raise SignalAuthorityRevoked("signal_store_id_missing")
    if not db_path.is_file():
        raise SignalAuthorityRevoked("signal_db_unavailable")
    uri = db_path.resolve().as_uri() + "?mode=ro"
    try:
        with contextlib.closing(
            sqlite3.connect(uri, uri=True, timeout=5.0, isolation_level=None)
        ) as conn:
            conn.execute("PRAGMA query_only = ON")
            conn.execute("BEGIN DEFERRED")
            try:
                if _signal_store_id(conn) != admitted.signal_store_id:
                    raise SignalAuthorityRevoked("signal_store_mismatch")
                ids = sorted({item.source_id for item in admitted.items})
                rows = conn.execute(
                    "SELECT id,state,kind,url,ai_permitted,shared_excerpt_permitted,ai_epoch,"
                    "excerpt_epoch FROM sources WHERE id IN (SELECT value FROM json_each(?))",
                    (json.dumps(ids),),
                ).fetchall()
            finally:
                if conn.in_transaction:
                    conn.execute("COMMIT")
    except SignalAuthorityRevoked:
        raise
    except (sqlite3.Error, OSError) as exc:
        raise SignalAuthorityRevoked("signal_db_unavailable") from exc
    by_id = {int(r[0]): r for r in rows}
    for item in admitted.items:
        _verify_admitted_row(item, by_id.get(item.source_id))


def _write_atomic(path: Path, raw: bytes) -> None:
    # The run and its inputs directory already exist when CP-NEWS is dispatched.
    run_dir, parent = path.parent.parent, path.parent
    if any(part.is_symlink() for part in (run_dir, parent, path)):
        raise SignalAuthorityRevoked("signal_authority_symlink")
    flags = platform_io.flags("O_RDONLY", "O_DIRECTORY", "O_NOFOLLOW")
    with contextlib.ExitStack() as stack:
        directory_fd = None
        if os.open in os.supports_dir_fd:
            run_fd = os.open(run_dir, flags)
            stack.callback(os.close, run_fd)
            directory_fd = os.open(parent.name, flags, dir_fd=run_fd)
            stack.callback(os.close, directory_fd)
        _replace_view(path, raw, directory_fd)


def _read_regular_existing(path: Path) -> bytes:
    fd = platform_io.regular_open(path, os.O_RDONLY | platform_io.flags("O_NONBLOCK"))
    try:
        with os.fdopen(fd, "rb", closefd=False) as stream:
            return stream.read()
    finally:
        os.close(fd)


def _link_once(temp: Path, target: Path, raw: bytes, directory_fd: int | None) -> None:
    try:
        if directory_fd is None:
            os.link(temp, target)
        else:
            os.link(
                temp,
                target,
                src_dir_fd=directory_fd,
                dst_dir_fd=directory_fd,
                follow_symlinks=False,
            )
    except FileExistsError:
        existing = (
            _read_regular_existing(target)
            if directory_fd is None
            else _read_existing_fd(directory_fd, target.name)
        )
        if existing != raw:
            raise WorkflowError("identity_mismatch") from None


def _replace_view(
    path: Path, raw: bytes, directory_fd: int | None, *, replace: bool = True
) -> None:
    target = path if directory_fd is None else Path(path.name)
    temp = target.with_name(f".pending-{uuid4().hex}")
    flags = platform_io.flags("O_CREAT", "O_EXCL", "O_WRONLY", "O_NOFOLLOW", "O_BINARY")
    fd = os.open(temp, flags, 0o600, dir_fd=directory_fd)
    try:
        try:
            with os.fdopen(fd, "wb", closefd=False) as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            os.close(fd)
        if not replace:
            _link_once(temp, target, raw, directory_fd)
        elif directory_fd is None:
            platform_io.replace(temp, target)
        else:
            os.replace(temp, target, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp, dir_fd=directory_fd)


class _BoundSignalVerifier:
    def __init__(self, signal_root: Path) -> None:
        self.signal_root = signal_root
        self._db_path = signal_root / "signal" / "signal.db"

    def __call__(self, admitted: AdmittedSignalSet) -> None:
        if admitted.items and (self._db_path.parent.is_symlink() or self._db_path.is_symlink()):
            raise SignalAuthorityRevoked("signal_authority_symlink")
        verify_signal_authority(self._db_path, admitted)


def make_signal_authority_verifier(signal_root: Path | None) -> SignalAuthorityVerifier | None:
    """Return a live read-only Signal authority verifier for ``signal_root/signal/signal.db``."""
    return None if signal_root is None else _BoundSignalVerifier(signal_root)


def run_live_handoffs(  # noqa: PLR0913 -- the explicit paid entry point takes every run option
    manifest: Path,
    directory: Path,
    *,
    ruling: Path,
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
    environ: Mapping[str, str] | None = None,
    max_turns: int = 24,
    max_output_tokens: int = 16000,
    on_handoff: Callable[[HandoffTask, bytes], None] | None = None,
    config: str = "sol-medium",
    rulings_root: Path | None = None,
    effort_by_module: Mapping[str, str] | None = None,
    web_lookup: str = "default",
    web_hosts: Sequence[str] = (),
    lookup_cutoff: date | None = None,
    module_width: int | None = 1,
    signal_root: Path | None = None,
    prior_workspace: Path | None = None,
    approved_cap_usd: Decimal | None = None,
) -> Path:
    """Explicit paid entry point; callers supply an evidence/instruction checker.

    Launchers supply ``approved_cap_usd`` from the approved plan for comparison on any pathway.
    Direct Custom calls require that approval.

    ``module_width`` is how many independent modules may be in flight at once, each one provider
    session (``run_handoffs``); 1, the default here and in the launcher, runs one module at a time,
    2 to ``MAX_MODULE_WIDTH`` opts into bounded parallelism, and None is no limit (every module
    starts once the modules it reads from are accepted).

    ``web_lookup`` (``default``, ``on`` or ``off``), ``web_hosts`` (the case's own
    investor-relations hosts) and ``lookup_cutoff`` (the run's research cutoff; the as-of date
    when None) set the research module's page and SEC EDGAR lookups. ``default`` is settled
    here, against the plan's modules and case kind, so the executor and ``loop.json`` hold the
    answer; a run folder started earlier keeps the setting its ``live/loop.json`` recorded, and a
    contradicting setting is refused (``ValueError``).

    When preparation selected a prior from an explicit workspace, pass that same
    workspace here for the historical Signal check.

    No provider execution occurs during build, import, replay or normal delivery.
    Credentials come from the launching environment, never a file in this API.
    """
    import os

    from deploy_workflow.model.handoff import (
        HandoffExecutor,
        recorded_web_lookup,
        settled_web_lookup,
    )
    from deploy_workflow.model.redact import Redactor
    from deploy_workflow.research.weblookup import Runtime

    request = HandoffPlan.model_validate_json(manifest.read_bytes())
    if request.execution != "live-provider":
        raise ValueError("cpos_live_mode: manifest must explicitly declare live-provider")
    _require_pathway_cap(request.run.pathway, request.provider_cap_usd)
    if request.provider_cap_usd != approved_cap_usd and (
        approved_cap_usd is not None or request.run.pathway == "custom"
    ):
        raise ApprovedCapRefused(
            "cpos_provider_cap: execution must match its independently approved cap"
        )
    # A live executor writes state during construction, before run_handoffs takes over.
    _retained_origins(manifest.parent, request, directory)
    environment = dict(os.environ if environ is None else environ)
    raw_legacy_origins = environment.pop(LEGACY_RESUME_ORIGINS_VARIABLE, "{}")
    legacy_origins = TypeAdapter(dict[str, LegacySignalOrigin]).validate_json(raw_legacy_origins)
    directory.mkdir(parents=True, exist_ok=True)
    with _run_writer(directory) as writer:
        _check_width(module_width)
        lookup = settled_web_lookup(
            web_lookup,
            list(request.instructions),
            request.run.case_kind,
            recorded_web_lookup(directory / "live" / "loop.json"),
        )
        adapter = live_adapter_for(CONFIGS[config], ruling, environment, rulings_root)
        executor: HandoffExecutor | None = None
        try:
            executor = HandoffExecutor(
                directory / "live",
                adapter=adapter,
                cap_usd=request.provider_cap_usd,
                check=check,
                redactor=Redactor.from_environ(environment),
                max_turns=max_turns,
                max_output_tokens=max_output_tokens,
                events=directory,
                web_search=web_search_run(config, ruling, rulings_root),
                host_web_search=host_web_search_run(config) and lookup == "on",
                effort_by_module=effort_by_module,
                web_lookup=lookup,
                web_hosts=web_hosts,
                lookup_cutoff=lookup_cutoff,
                lookup_runtime=Runtime(
                    env=environment,
                    signal_search=make_signal_story_search(signal_root, require_authority=True),
                ),
                signal_authority_verifier=make_signal_authority_verifier(signal_root),
                planned_modules=tuple(request.instructions),
                audit_check=cpos_cp5_audit.judged,
            )
            result = run_handoffs(
                manifest,
                directory,
                execute=executor,
                check=check,
                on_handoff=on_handoff,
                events=directory,
                width=module_width,
                signal_root=signal_root,
                _writer=writer,
                legacy_signal_origins=legacy_origins,
                prior_workspace=prior_workspace,
            )
        except BaseException as stop:
            # Documented fail-open: a release failure must not mask the stop it follows; it is
            # recorded as a note on the propagating exception.
            if (
                isinstance(stop, Exception)
                and executor is not None
                and not isinstance(stop, RunDirBusy)
            ):
                # Only emitted while holding the run's writer lock after HandoffExecutor
                # succeeded (excluding RunDirBusy if live/ was independently locked); a refused
                # second launch never writes "stopped" into the active run's log.
                append_event(directory, "stopped", **stop_fields(stop))
            try:
                _release(adapter, executor)
            except Exception as failure:  # noqa: BLE001 -- noted on the propagating stop
                note = f"adapter release also failed: {failure}"
                stop.add_note(note)
                if (
                    isinstance(stop, Exception)
                    and len(stop.args) == 1
                    and isinstance(stop.args[0], str)
                ):
                    stop.args = (f"{stop.args[0]}; {note}",)  # callers that print str(stop) show it
            raise
        try:
            _release(adapter, executor)
        except Exception as failure:  # noqa: BLE001 -- the finished run's result outranks the release
            warnings.warn(f"adapter release failed: {failure}", RuntimeWarning, stacklevel=2)
        return result


def replay_handoffs(
    manifest: Path, directory: Path, responses_manifest: Path | None = None
) -> Path:
    """Drive CP-OS with pinned prior answers; byte parity is not fresh analytical review."""
    request = HandoffPlan.model_validate_json(manifest.read_bytes())
    if request.execution != "retained-response-replay":
        raise ValueError("cpos_replay_mode: the manifest must declare retained-response-replay")
    entries: Mapping[str, HandoffInput]
    if responses_manifest is None:
        entries = request.retained_handoffs
        base = manifest.parent
    else:
        entries = TypeAdapter(dict[str, HandoffInput]).validate_json(
            responses_manifest.read_bytes()
        )
        refuse_self_sources(request.sources, entries)
        base = responses_manifest.parent
    if set(entries) != set(request.instructions):
        raise ValueError("cpos_replay_inputs: responses must match selected analytical modules")
    responses = _pinned_inputs(base, entries)
    return run_handoffs(
        manifest,
        directory,
        execute=lambda task: responses[task.module_id],
        check=lambda task, raw: (
            () if raw == responses[task.module_id] else ("Replay bytes differ.",)
        ),
    )


_COMPARISON_FILE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*|_news_pack\.json|inputs/(?:_news_pack|news_pack_sealed|news_pack_view)\.json"
)
_COMPARISON_DIRECTORY_FLAGS = os.O_RDONLY | platform_io.flags("O_DIRECTORY", "O_NOFOLLOW")
_COMPARISON_OPEN_FLAGS = os.O_RDONLY | platform_io.flags("O_NOFOLLOW", "O_NONBLOCK", "O_BINARY")


def _read_comparison_file(path: Path, directory_fd: int | None) -> bytes:
    if directory_fd is None:
        if os.name != "nt":
            raise ValueError("cp8_bundle_files: descriptor-relative file access is required")
        if not _is_plain_file(path):
            raise ValueError("cp8_bundle_files: nonregular publication file")
        fd = platform_io.regular_open(path, _COMPARISON_OPEN_FLAGS)
    else:
        fd = os.open(path.name, _COMPARISON_OPEN_FLAGS, dir_fd=directory_fd)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("cp8_bundle_files: nonregular publication file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            return stream.read()
    finally:
        os.close(fd)


def _comparison_directory(
    base: Path, path: Path, stack: contextlib.ExitStack, parent: int | None = None
) -> tuple[int | None, set[str]]:
    if os.name == "nt":
        cur = Path(path.anchor) if path.anchor else base
        parts = path.parts[1:] if path.anchor else path.parts
        for part in ("", *parts):
            cur /= part
            if not _is_plain_dir(cur) or cur.is_junction():
                raise ValueError("cp8_bundle_files: nonregular publication directory")
        return None, set(os.listdir(cur))
    if (
        os.open not in os.supports_dir_fd
        or os.listdir not in os.supports_fd
        or not (platform_io.flags("O_DIRECTORY") and platform_io.flags("O_NOFOLLOW"))
    ):
        raise ValueError("cp8_bundle_files: descriptor-relative directory access is unavailable")
    anchor = Path(path.anchor) if path.anchor else base
    flags = _COMPARISON_DIRECTORY_FLAGS
    fd = os.open(anchor.resolve(strict=True), flags) if parent is None else parent
    for part in path.parts[int(path.is_absolute()) :]:
        try:
            child = os.open(part, flags, dir_fd=fd)
        finally:
            if fd != parent:
                os.close(fd)
        fd = child
    if fd != parent:
        stack.callback(os.close, fd)
    return fd, set(os.listdir(fd))


def _read_comparison_bundle(
    base: Path, spec: HandoffInput
) -> tuple[bytes, dict[str, Any], dict[str, Hash], dict[str, bytes]]:
    receipt_path = _check_no_symlink_walk(base, spec.path)
    root = receipt_path.parent
    with contextlib.ExitStack() as stack:
        root_fd, names = _comparison_directory(base, Path(spec.path).parent, stack)
        receipt_raw = _read_comparison_file(receipt_path, root_fd)
        if _sha(receipt_raw) != spec.sha256:
            raise ValueError("cp8_bundle_changed: delivery receipt")
        receipt = _comparison_json(receipt_raw)
        hashes = TypeAdapter(dict[str, Hash]).validate_python(receipt["files"])
        if (
            not {"view.json", "report-view.json"} <= hashes.keys()
            or "delivery.json" in hashes
            or any(_COMPARISON_FILE.fullmatch(name) is None for name in hashes)
        ):
            raise ValueError("cp8_bundle_files: unsafe or incomplete delivery file set")
        inputs_fd = None
        if "inputs" in names - {receipt_path.name} and "inputs" not in hashes:
            inputs_fd, nested = _comparison_directory(root, Path("inputs"), stack, root_fd)
            if nested:
                names.remove("inputs")
                names.update(f"inputs/{name}" for name in nested)
        if names != hashes.keys() | {receipt_path.name}:
            raise ValueError("cp8_bundle_files: unlisted or missing publication files")
        files = {
            name: _read_comparison_file(root / name, inputs_fd if "/" in name else root_fd)
            for name in hashes
        }
    return receipt_raw, receipt, hashes, files


def _comparison_bundle(base: Path, spec: HandoffInput) -> tuple[View, dict[str, bytes]]:
    """Check complete frozen bundle bytes and their embedded report/view consistency."""
    try:
        receipt_raw, receipt, hashes, files = _read_comparison_bundle(base, spec)
    except OSError as exc:
        raise ValueError("cp8_bundle_files: cannot open publication file or directory") from exc
    if any(_sha(files[name]) != digest for name, digest in hashes.items()):
        raise ValueError("cp8_bundle_changed: publication bytes")
    if receipt.get("cp_model_published") is True and "model.html" not in files:
        raise ValueError("cp8_bundle_files: declared Model HTML is missing")
    view = _comparison_model(View, files["view.json"])
    from deploy_vii.report_view import ReportView

    report = _comparison_model(ReportView, files["report-view.json"])
    # Earlier bundles also carry the rendered report page: it must still match the retained
    # views. Later bundles carry none and are bound by the receipt and file hashes checked above.
    if "report.html" in files and (
        files["report.html"].decode().count(OPEN_TAG) != 1
        or _extract(files["report.html"]) != _extract(render(view, report).encode())
    ):
        raise ValueError("cp8_bundle_binding: HTML differs from retained View/ReportView")
    if "model.html" in files:
        if not {"model-view.json", "model-report-view.json", "calculation.json"} <= set(files):
            raise ValueError("cp8_bundle_files: incomplete Model publication")
        model_view = _comparison_model(View, files["model-view.json"])
        model_report = _comparison_model(ReportView, files["model-report-view.json"])
        if (
            (
                model_view.run.run_id,
                model_view.run.issuer_id,
                model_view.run.issuer_name,
                model_view.run.as_of,
            )
            != (view.run.run_id, view.run.issuer_id, view.run.issuer_name, view.run.as_of)
            or len(model_view.modules) != 1
            or model_view.modules != tuple(m for m in view.modules if m.module_id == "CP-MODEL")
            or model_view.modules[0].artifact_sha256 != _sha(files["calculation.json"])
        ):
            raise ValueError(
                "cp8_bundle_binding: Model identity/content differs from the current bundle"
            )
        if files["model.html"].decode().count(OPEN_TAG) != 1 or _extract(
            files["model.html"]
        ) != _extract(render(model_view, model_report).encode()):
            raise ValueError("cp8_bundle_binding: Model HTML differs from retained views")
    return view, {**files, "delivery.json": receipt_raw}


def _check_comparison_pair(request: ComparisonPlan, prior: View, current: View) -> None:
    """Both deliveries are the selected issuer's, the current one has the selected date, and they
    are a prior delivery and a later-or-same-dated current one: CP-8 compares a prior run's
    deliverables with the current run's (AGENTS.md), never a delivery with itself."""
    for view in (prior, current):
        if (view.run.issuer_id, view.run.issuer_name) != (
            request.run.issuer_id,
            request.run.issuer_name,
        ):
            raise ValueError("cp8_issuer: both deliveries must identify the selected issuer")
    if current.run.as_of != request.run.as_of:
        raise ValueError(
            "cp8_as_of: comparison uses the selected current delivery's financial date"
        )
    if request.prior.sha256 == request.current.sha256:
        raise ValueError("cp8_same_delivery: prior and current pin the same delivery receipt")
    if (
        prior.run.case_kind != request.run.case_kind
        or current.run.case_kind != request.run.case_kind
    ):
        raise ValueError("cp8_case_kind: both deliveries must match the comparison case_kind")
    if prior.run.as_of > current.run.as_of:
        raise ValueError(
            "cp8_order: the prior delivery's financial date is after the current delivery's"
        )


_PORTAL_URL_KEYS = frozenset({"display_only_url", "displayonlyurl"})
_COMPARISON_RECEIPT_FIELDS = {
    "kind": str,
    "scope": str,
    "analytical_runtime_executed": bool,
    "cp_model_published": bool,
    "cp_forecast_published": bool,
    "excel_output": bool,
    "signal_authority_schema": str,
}


def _strip_display_only_url(value: object) -> object:
    if isinstance(value, Mapping):
        return {
            k: _strip_display_only_url(v)
            for k, v in value.items()
            if k.casefold() not in _PORTAL_URL_KEYS
        }
    if isinstance(value, list):
        return [_strip_display_only_url(v) for v in value]
    return value


def _is_private_comparison_object(obj: Mapping[str, object]) -> bool:
    schemas = (
        "news_pack/1",
        "news_pack_sealed",
        "news_pack_sealed/1",
        "news_pack_model_view",
        "news_pack_model_view/1",
        "import_envelope/1",
        "run_local_email",
        "run_local_email/1",
        "run_local_attachments",
        "run_local_attachments/1",
    )
    return (
        obj.get("schema") in schemas
        or obj.get("item_kind") == "run_local_email"
        or "run_local_attachments" in obj
    )


def _is_portal_comparison_file(obj: object) -> bool:
    return (
        isinstance(obj, Mapping)
        and not _PORTAL_URL_KEYS.isdisjoint(keys := {key.casefold() for key in obj})
        and keys
        <= {
            *_PORTAL_URL_KEYS,
            "source_id",
            "news_pack_id",
            "portal",
            "story_id",
        }
    )


def _comparison_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate comparison JSON key")
    return obj


def _comparison_json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_comparison_json_object)
    except (ValueError, RecursionError) as exc:
        raise Refused("cp8_comparison_json_invalid: comparison JSON is unreadable") from exc


def _comparison_model[T: Contract](model: type[T], raw: bytes) -> T:
    _comparison_json(raw)
    return model.model_validate_json(raw)


def _is_excluded_comparison_json(obj: object) -> bool:
    if isinstance(obj, Mapping):
        return _is_private_comparison_object(obj) or any(
            _is_excluded_comparison_json(value) for value in obj.values()
        )
    return isinstance(obj, list) and any(_is_excluded_comparison_json(value) for value in obj)


_PRIVATE_COMPARISON_MARKERS = (
    b"display_only_url",
    b"displayonlyurl",
    b"news_pack/1",
    b"news_pack_sealed",
    b"run_local_email",
    b"run_local_attachments",
)


def _sanitize_comparison_file(name: str, raw: bytes) -> bytes | None:
    if is_news_pack_reserved(name) or name.casefold().endswith(".eml"):
        return None
    if name.casefold().endswith(".json"):
        return _sanitize_comparison_json(_comparison_json(raw), raw)
    try:
        text = raw.decode("utf-8-sig")
        if text.lstrip().startswith(("{", "[")):
            obj = json.loads(text, object_pairs_hook=_comparison_json_object)
            return _sanitize_comparison_json(obj, raw)
    except UnicodeDecodeError:
        text = raw.decode("utf-8", errors="replace")
    except json.JSONDecodeError:
        pass  # A text file can begin with a bracket without being JSON.
    except (ValueError, RecursionError):
        log.warning("Unsafe or unreadable JSON excluded from comparison file %s", name)
        return None
    if contains_portal_host(text):
        return None
    publication = name in {"report.html", "model.html"} or re.fullmatch(r"CP-[^/\\]+\.md", name)
    folded = raw.lower()
    return (
        None
        if not publication and any(marker in folded for marker in _PRIVATE_COMPARISON_MARKERS)
        else raw
    )


def _sanitize_comparison_json(obj: object, raw: bytes) -> bytes | None:
    try:
        if _is_portal_comparison_file(obj) or _is_excluded_comparison_json(obj):
            return None
        stripped = _strip_display_only_url(obj)
        text = json.dumps(stripped, ensure_ascii=False, sort_keys=True, indent=2)
    except RecursionError as exc:
        raise Refused("cp8_comparison_json_invalid: comparison JSON is unreadable") from exc
    if contains_portal_host(text):
        return None
    return raw if stripped == obj else (text + "\n").encode()


def _sanitize_comparison_files(files: Mapping[str, bytes]) -> dict[str, bytes]:
    cleaned = {
        name: safe
        for name, raw in files.items()
        if name != "delivery.json" and (safe := _sanitize_comparison_file(name, raw)) is not None
    }
    if "delivery.json" not in files:
        return cleaned
    receipt = _comparison_json(files["delivery.json"])
    safe_receipt = {
        key: receipt[key]
        for key, kind in _COMPARISON_RECEIPT_FIELDS.items()
        if isinstance(receipt.get(key), kind)
        and (kind is not str or not contains_portal_host(receipt[key]))
    }
    if isinstance(scope := receipt.get("scope"), list) and all(
        isinstance(s, str) and not contains_portal_host(s) for s in scope
    ):
        safe_receipt["scope"] = scope
    if "signal_authority" in receipt:
        safe_receipt["signal_authority"] = cpos_history._receipt_signal_authority(
            receipt, "delivery.json"
        ).to_dict()
    return with_receipt(cleaned, safe_receipt)


def _parent_run_signal_authority(run_parent: Path) -> tuple[AdmittedSignalSet, bool]:
    if not _is_plain_dir(run_parent):
        return AdmittedSignalSet(), False
    try:
        records = completion_records(run_parent)
        if any(rec.get("kind") == "cpos-markdown-delivery/1" for _, rec in records):
            acc = cpos_history.run_signal_authority(run_parent)
            return acc, bool(acc.items) or cpos_history.requests_signal_authority(run_parent)[1]
        snap_shas = [
            sha
            for _, rec in records
            if rec.get("kind") == "cpos-handoff-snapshot/1"
            and isinstance(sha := rec.get("delivery_manifest_sha256"), str)
            and sha
            and _is_plain_file(run_parent / f"delivery-{sha}.json")
        ]
        if snap_shas:
            acc = AdmittedSignalSet()
            for sha in snap_shas:
                acc = acc.union(cpos_history.run_signal_authority(run_parent, manifest_sha=sha))
            return acc, bool(acc.items) or cpos_history.requests_signal_authority(run_parent)[1]
        return cpos_history.requests_signal_authority(run_parent)
    except (Refused, OSError) as exc:
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc


def _bundle_signal_authority(
    base: Path, spec: HandoffInput, view: View, files: Mapping[str, bytes]
) -> tuple[AdmittedSignalSet, bool]:
    receipt = json.loads(files["delivery.json"].decode("utf-8"))
    deliv_sig = cpos_history._receipt_signal_authority(receipt, "delivery.json")
    has_sig = "signal_authority" in receipt or "signal_authority_schema" in receipt
    has_news = (
        "CP-NEWS.md" in files
        or any(m.module_id == "CP-NEWS" for m in view.modules)
        or any(is_news_pack_reserved(name) for name in files)
    )
    deliv_path = _check_no_symlink_walk(base, spec.path)
    run_parent = (
        deliv_path.parent.parent.parent if deliv_path.parent.parent.name == "deliveries" else None
    )
    if run_parent is not None and run_parent.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    run_acc, parent_sealed = (
        _parent_run_signal_authority(run_parent)
        if run_parent is not None
        else (AdmittedSignalSet(), False)
    )
    if has_sig:
        if parent_sealed and not set(run_acc.items).issubset(set(deliv_sig.items)):
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
        return deliv_sig.union(run_acc), True
    if has_news or parent_sealed:
        raise SignalAuthorityRevoked("signal_authority_missing")
    return AdmittedSignalSet(), False


def _comparison_verifier(
    execute: Callable[[HandoffTask], bytes],
    signal_authority_verifier: SignalAuthorityVerifier | None,
) -> SignalAuthorityVerifier | None:
    if signal_authority_verifier is not None:
        return signal_authority_verifier
    from deploy_workflow.model.handoff import HandoffExecutor

    return execute.signal_authority_verifier if isinstance(execute, HandoffExecutor) else None


def _verify_comparison_bundles_authority(
    base: Path,
    request: ComparisonPlan,
    bundles: tuple[tuple[View, dict[str, bytes]], tuple[View, dict[str, bytes]]],
    verifier: SignalAuthorityVerifier | None,
) -> tuple[AdmittedSignalSet, bool]:
    (prior_view, prior_files), (curr_view, curr_files) = bundles
    prior_sig, prior_sealed = _bundle_signal_authority(base, request.prior, prior_view, prior_files)
    curr_sig, curr_sealed = _bundle_signal_authority(base, request.current, curr_view, curr_files)
    union_sig = prior_sig.union(curr_sig)
    sealed = prior_sealed or curr_sealed or bool(union_sig.items)
    if request.execution == "retained-response-replay":
        return union_sig, sealed
    live = request.execution == "live-provider"
    if live and verifier is None:
        raise SignalAuthorityRevoked("signal_authority_verifier_missing")
    verify_admitted_signal(union_sig, verifier)
    return union_sig, live or sealed or verifier is not None


def _stage_comparison_sources(
    manifest_dir: Path,
    request: ComparisonPlan,
    prior: Mapping[str, bytes],
    current: Mapping[str, bytes],
    live: bool,
) -> tuple[bytes, dict[str, bytes], dict[str, str], dict[str, Any]]:
    instructions = _pinned_inputs(manifest_dir, {"CP-8": request.instructions})["CP-8"]
    context = f"{request.run.issuer_id}\n{request.run.issuer_name}\n{instructions.decode('utf-8')}"
    if contains_portal_host(context):
        raise Refused("cp8_comparison_input: vendor portal reference in comparison context")
    sources = {
        **{"prior/" + k: v for k, v in _sanitize_comparison_files(prior).items()},
        **{"current/" + k: v for k, v in _sanitize_comparison_files(current).items()},
    }
    source_hashes = {name: _sha(raw) for name, raw in sources.items()}
    identity = request.model_dump(mode="json", exclude={"prior", "current", "instructions"})
    if not live:
        identity["provider_cap_usd"] = 0  # Preserve identities of existing provider-free runs.
    return instructions, sources, source_hashes, identity


def _checked_comparison_response(
    task: HandoffTask,
    raw: bytes,
    source_hashes: dict[str, str],
    sig_kw: Mapping[str, Any],
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
) -> tuple[str, ...]:
    try:
        comparison_files(task.run, raw, source_hashes, **sig_kw)
    except ValueError as error:
        if str(error).startswith("cp8_dimensions:"):
            return (str(error),)
        raise
    return check(task, raw)


def _comparison_inputs(task: HandoffTask) -> dict[str, Any]:
    return {
        "run": task.run.model_dump(mode="json"),
        "module_id": task.module_id,
        "instructions": task.instructions.decode("utf-8"),
        "sources": {key: _sha(raw) for key, raw in task.sources.items()},
        "handoffs": {key: _sha(raw) for key, raw in task.handoffs.items()},
        "retained_response_sha256": None,
    }


def _check_saved_comparison_request(
    saved_request: Mapping[str, Any], inputs: Mapping[str, Any], attempt: int
) -> tuple[str, ...]:
    feedback = saved_request.get("feedback")
    if (
        set(saved_request) != set(inputs) | {"attempt", "feedback"}
        or any(saved_request.get(key) != value for key, value in inputs.items())
        or saved_request.get("attempt") != attempt
        or not isinstance(feedback, list)
    ):
        raise ValueError("cpos_comparison_completed: retained request differs")
    checked = [item for item in feedback if isinstance(item, str)]
    if len(checked) != len(feedback):
        raise ValueError("cpos_comparison_completed: retained request differs")
    return tuple(checked)


def _recorded_comparison(
    directory: Path,
    request: ComparisonPlan,
    identity_raw: bytes,
    task: HandoffTask,
    checked_response: Callable[[HandoffTask, bytes], tuple[str, ...]],
) -> Path | None:
    """Verify a completed CP-8 request and return its pinned receipt without writing."""
    try:
        records = completion_records(directory)
        if not records:
            return None
        if len(records) != 1:
            raise ValueError("cpos_comparison_completed: completion is ambiguous")
        _, record = records[0]
        if record.get("kind") != "cpos-deliverable-comparison/1":
            raise ValueError("cpos_comparison_completed: invalid completion record")
        source_hashes = {name: _sha(raw) for name, raw in task.sources.items()}
        if (
            record.get("execution") != request.execution
            or record.get("input_files") != source_hashes
        ):
            raise ValueError("cpos_comparison_completed: request inputs differ")
        read_pinned(directory, "identity.json", _sha(identity_raw))

        inputs = _comparison_inputs(task)
        fingerprint = request_fingerprint(inputs)
        response_rel = record.get("response")
        response_path = (
            PureWindowsPath(response_rel).as_posix() if isinstance(response_rel, str) else ""
        )
        match = _HOST_RESPONSE_PATH.fullmatch(response_path)
        if (
            match is None
            or match[1] != "CP-8"
            or match[2] != fingerprint
            or int(match[3]) > request.max_attempts
        ):
            raise ValueError("cpos_comparison_completed: response path is not this request")
        attempt = int(match[3])
        response = read_pinned(directory, response_path, record.get("response_sha256"))
        request_rel = f"requests/CP-8/{fingerprint}/{attempt}.request.json"
        saved_request = json_object(read_inside(directory, request_rel), request_rel)
        feedback = _check_saved_comparison_request(saved_request, inputs, attempt)
        delivery_sha = record.get("delivery_sha256")
        if not isinstance(delivery_sha, str):
            raise TypeError("cpos_comparison_completed: receipt hash is missing")
        delivery_rel, _ = delivery_folder(directory, delivery_sha, receipt_hash=True)
        delivery_id = record.get("delivery_id")
        if not isinstance(delivery_id, str) or delivery_rel != f"deliveries/{delivery_id}":
            raise ValueError("cpos_comparison_completed: receipt path differs")

        if request.execution == "retained-response-replay":
            replay_task = replace(task, attempt=attempt, feedback=feedback)
            issues = checked_response(replay_task, response)
            if issues:
                raise ResponseRefused(f"cpos_retained_rejected: CP-8: {'; '.join(issues)}", issues)
        return directory / delivery_rel / "delivery.json"
    except (Refused, OSError) as error:
        why = error if isinstance(error, Refused) else type(error).__name__
        raise ValueError(f"cpos_comparison_completed: {why}") from error


def run_comparison(
    manifest: Path,
    directory: Path,
    *,
    execute: Callable[[HandoffTask], bytes],
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
    signal_authority_verifier: SignalAuthorityVerifier | None = None,
) -> Path:
    """CP-OS: verify both deliveries, request/check CP-8, publish its actual handoff."""
    request = ComparisonPlan.model_validate_json(manifest.read_bytes())
    live = _live_binding(request, execute, directory, check)
    if request.run.requested_modules != ("CP-8",) or request.run.pathway != "credit_snapshot":
        raise ValueError("cp8_scope: select CP-8 deliverable comparison on the snapshot shell")
    prior_view, prior = _comparison_bundle(manifest.parent, request.prior)
    current_view, current = _comparison_bundle(manifest.parent, request.current)
    _check_comparison_pair(request, prior_view, current_view)
    verifier = _comparison_verifier(execute, signal_authority_verifier)
    union_sig, seal_sig = _verify_comparison_bundles_authority(
        manifest.parent, request, ((prior_view, prior), (current_view, current)), verifier
    )
    instructions, sources, source_hashes, identity = _stage_comparison_sources(
        manifest.parent, request, prior, current, live
    )
    identity_raw = json.dumps(identity, sort_keys=True).encode()
    task = HandoffTask(
        request.run,
        "CP-8",
        instructions,
        MappingProxyType(sources),
        MappingProxyType({}),
        1,
        (),
        admitted_signal=union_sig,
        signal_authority_verifier=verifier,
    )
    sig_kw: dict[str, Any] = (
        {"signal_authority_schema": "signal_authority/1", "signal_authority": union_sig.to_dict()}
        if seal_sig
        else {}
    )
    checked_response = partial(
        _checked_comparison_response,
        source_hashes=source_hashes,
        sig_kw=sig_kw,
        check=check,
    )

    directory.mkdir(parents=True, exist_ok=True)
    with _single_writer(directory):
        if (
            receipt := _recorded_comparison(
                directory,
                request,
                identity_raw,
                task,
                checked_response,
            )
        ) is not None:
            if request.execution != "retained-response-replay":
                verify_admitted_signal(union_sig, verifier)
            return receipt

        _put(directory / "identity.json", identity_raw)
        for raw in (*sources.values(), instructions):
            _put(directory / "inputs" / _sha(raw), raw)

        staging: Path | None = None
        try:
            response, response_path = _handoff(
                task,
                directory,
                execute,
                checked_response,
                request.max_attempts,
                signal_authority_verifier=None
                if request.execution == "retained-response-replay"
                else verifier,
                upstream_admitted=AdmittedSignalSet()
                if request.execution == "retained-response-replay"
                else union_sig,
                execution=request.execution,
            )
            report_compaction(directory, response_path, "CP-8")
            files = comparison_files(request.run, response, source_hashes, **sig_kw)
            delivery_id = _sha(
                json.dumps(
                    {name: _sha(raw) for name, raw in files.items()}, sort_keys=True
                ).encode()
            )
            destination = directory / "deliveries" / delivery_id
            if request.execution != "retained-response-replay":
                verify_admitted_signal(union_sig, verifier)
            if not destination.exists():
                staging = directory / "pending-deliveries" / uuid4().hex
                for name, raw in files.items():
                    _put(staging / name, raw)
                verify_files(staging, files)
                if request.execution != "retained-response-replay":
                    verify_admitted_signal(union_sig, verifier)
                destination.parent.mkdir(parents=True, exist_ok=True)
                platform_io.replace(staging, destination)
        except SignalAuthorityRevoked:
            _purge_comparison_on_revocation(directory, sources, instructions, staging)
            raise
        receipt = verify_files(destination, files)
        completion: dict[str, object] = {
            "kind": "cpos-deliverable-comparison/1",
            "execution": request.execution,
            "scope": "Checked CP-8 comparison of selected delivery bundles; "
            "not decision calibration or full pathway acceptance",
            "provider_cap_usd": str(request.provider_cap_usd) if live else 0,
            "response": response_path,
            "response_sha256": _sha(response),
            "input_files": source_hashes,
            "delivery_id": delivery_id,
            "delivery_sha256": _sha(receipt.read_bytes()),
        }
        bundle_names = {f"prior/{name}" for name in prior} | {f"current/{name}" for name in current}
        withheld_input_files = sorted(bundle_names - sources.keys())
        if withheld_input_files:
            completion["withheld_input_files"] = withheld_input_files
        raw_completion = json.dumps(completion, indent=2).encode()
        _put(directory / f"completed-{_sha(raw_completion)}.json", raw_completion)
        return receipt


def main() -> None:
    parser = argparse.ArgumentParser(
        description="CP-OS retained-handoff replay and deliverable comparison; no providers"
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument(
        "--compare", action="store_true", help="Replay CP-8 over prior/current delivery bundles"
    )
    parser.add_argument(
        "--replay-responses",
        type=Path,
        help="Optional when every analytical handoff is pinned in retained_handoffs",
    )
    args = parser.parse_args()
    if args.compare:
        request = ComparisonPlan.model_validate_json(args.manifest.read_bytes())
        if request.execution != "retained-response-replay" or args.replay_responses is None:
            raise ValueError(
                "cp8_replay: declare retained-response-replay and pin the CP-8 response map"
            )
        entries = TypeAdapter(dict[str, HandoffInput]).validate_json(
            args.replay_responses.read_bytes()
        )
        if set(entries) != {"CP-8"}:
            raise ValueError("cp8_replay: response map must contain only CP-8")
        response = _pinned_inputs(args.replay_responses.parent, entries)["CP-8"]
        print(
            run_comparison(
                args.manifest,
                args.state,
                execute=lambda task: response,
                check=lambda task, raw: () if raw == response else ("Replay bytes differ.",),
            )
        )
    else:
        print(replay_handoffs(args.manifest, args.state, args.replay_responses))


OPEN_TAG = '<script id="report-data" type="application/json">'
CLOSE_TAG = "</script>"


def _refuse(prefix: str, detail: str) -> ValueError:
    return ValueError(f"{prefix}: {detail}")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _extract(page: bytes) -> dict[str, Any]:
    """The `report-data` JSON of a page. The first closing script tag ends it (render.py escapes
    every `<` in DATA), so the text between is exact. Anything else is `cpos_target_missing`."""
    try:
        text = page.decode()
    except UnicodeDecodeError:
        raise _refuse("cpos_target_missing", "page is not UTF-8") from None
    start = text.find(OPEN_TAG)
    if start < 0:
        raise _refuse("cpos_target_missing", "no report-data tag")
    start += len(OPEN_TAG)
    end = text.find(CLOSE_TAG, start)
    if end < 0:
        raise _refuse("cpos_target_missing", "report-data tag is not closed")
    try:
        data = json.loads(text[start:end])
    except ValueError:
        raise _refuse("cpos_target_missing", "report-data is not JSON") from None
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("modules"), list)
        or not isinstance(data.get("nav"), list)
        or not isinstance(data.get("report"), dict)
        or not isinstance(data["report"].get("blocks"), list)
    ):
        raise _refuse("cpos_target_missing", "report-data lacks modules, nav or report blocks")
    result: dict[str, Any] = data
    return result


if __name__ == "__main__":
    main()
