"""Scenario checkpoint validation, calculation, and persistence."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from deploy_vii.live.schema import exact_json
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.scenario_transfers import (
    LiveBaseline,
    ScenarioError,
    _baseline_of,
    _BaselineRef,
    _Digest,
    _Document,
    _Edition,
    _json,
    _Operation,
    _stamp,
    _Text,
    reconcile_pending_transfers,
    resolve_live_baseline,
    transfer_checkpoint,
    writable_snapshot,
)
from deploy_workflow.owners import cp2g
from deploy_workflow.owners.cpos_facilities import (
    DatedLiquidityResult,
    DatedShortfallEvent,
    UndatedReceipt,
    evaluate_dated_liquidity,
)

__all__ = [
    "COMBINED_LABEL",
    "CheckpointRequest",
    "LiquiditySchedule",
    "LiveBaseline",
    "MissingDriverUnitError",
    "ScenarioError",
    "ScenarioStores",
    "TransferRequest",
    "get_checkpoint",
    "list_checkpoints",
    "reconcile_pending_transfers",
    "resolve_live_baseline",
    "save_checkpoint",
    "transfer_checkpoint",
    "writable_snapshot",
]

COMBINED_LABEL = "Cash taxes and working capital, combined"
_TaxMode = Literal["separate", "combined"]


def _bounded_decimal(value: Decimal) -> Decimal:
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or abs(exponent) > 38:
        raise ValueError("amount scale exceeds 38 places")
    return value


_Exact = Annotated[
    Decimal, Field(allow_inf_nan=False, max_digits=38), AfterValidator(_bounded_decimal)
]
_TAX_VALUE: TypeAdapter[Decimal] = TypeAdapter(_Exact)


class MissingDriverUnitError(ScenarioError):
    def __init__(self, name: str) -> None:
        super().__init__(400, "missing_unit", driver=name, message=f"Missing unit for {name}.")


def _iso_date(value: object) -> date:
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    raise ValueError("an ISO calendar date is required")


_ISODate = Annotated[date, BeforeValidator(_iso_date)]


class _Quarter(_Document):
    date: _ISODate
    amount: _Exact


class _Maturity(_Document):
    date: _ISODate | None
    label: _Text
    amount: Annotated[_Exact, Field(ge=0)]


class _Capex(_Document):
    date: _ISODate | None
    amount: _Exact
    unit: _Text


class _CapexDelta(_Capex):
    date: _ISODate


class _Receipt(_Document):
    label: _Text
    amount: Annotated[_Exact, Field(ge=0)]


class LiquiditySchedule(_Document):
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    unit: _Text
    opening_cash: _Exact
    revolver_available: Annotated[_Exact, Field(ge=0)] | None
    revolver_rate: Annotated[_Exact, Field(ge=0)]
    minimum_cash: Annotated[_Exact, Field(ge=0)]
    quarterly_fcf: Annotated[list[_Quarter], Field(min_length=1)]
    maturities: list[_Maturity]
    dated_capex: list[_Capex]
    undated_receipts: list[_Receipt]

    @model_validator(mode="after")
    def check_schedule(self) -> LiquiditySchedule:
        if len({item.date for item in self.quarterly_fcf}) != len(self.quarterly_fcf):
            raise ValueError("quarterly_fcf must have distinct quarter ends")
        _check_capex_units(self, self.dated_capex)
        return self


class _Driver(_Document):
    driver: _Text
    amount: _Exact
    unit: _Text


class _Assumptions(_Document):
    driver_deltas: list[_Driver] = Field(default_factory=list)
    dated_capex: list[_CapexDelta] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def require_units(cls, value: object) -> object:
        if not isinstance(value, Mapping):
            return value
        drivers = value.get("driver_deltas")
        if isinstance(drivers, list):
            for index, driver in enumerate(drivers, start=1):
                name = driver.get("driver") if isinstance(driver, dict) else None
                _require_unit(name if isinstance(name, str) else f"driver {index}", driver)
        capex = value.get("dated_capex")
        if isinstance(capex, list):
            for index, item in enumerate(capex, start=1):
                _require_unit(f"dated capex {index}", item)
        return value


class CheckpointRequest(_BaselineRef, _Assumptions):
    operation_id: _Operation
    session_id: _Operation | None = None
    title: Annotated[_Text, Field(max_length=160)] = "Forecast scenario"
    tax_wc_mode: _TaxMode
    outputs: dict[str, Any]
    # The browser may include its projection. The server recomputes from the sealed schedule.
    dated_liquidity: dict[str, Any] | None = None

    @property
    def baseline(self) -> _BaselineRef:
        return _BaselineRef(
            run_folder=self.run_folder, edition=self.edition, run_digest=self.run_digest
        )

    @property
    def assumptions(self) -> _Assumptions:
        return _Assumptions.model_construct(
            driver_deltas=self.driver_deltas, dated_capex=self.dated_capex
        )


class TransferRequest(_Document):
    operation_id: _Operation
    source_snapshot_revision_id: _Operation
    expected_snapshot_version: _Edition
    accepted_rebase_edition: _Edition | None = None
    accepted_rebase_digest: _Digest | None = None

    @model_validator(mode="before")
    @classmethod
    def wire_snapshot_id(cls, value: object) -> object:
        if isinstance(value, dict) and type(value.get("source_snapshot_revision_id")) is int:
            return {
                **value,
                "source_snapshot_revision_id": str(value["source_snapshot_revision_id"]),
            }
        return value


def _require_unit(name: str, value: object) -> None:
    unit = value.get("unit") if isinstance(value, dict) else None
    if not isinstance(unit, str) or not unit.strip():
        raise MissingDriverUnitError(name)


def _check_capex_units(schedule: LiquiditySchedule, items: Sequence[_Capex]) -> None:
    allowed = {schedule.unit, f"{schedule.currency} {schedule.unit}"}
    for item in items:
        if item.unit not in allowed:
            raise ValueError(f"Dated capex unit must match {schedule.currency} {schedule.unit}.")


def _amount(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _event(event: DatedShortfallEvent) -> dict[str, object]:
    return {
        "eventDate": event.event_date,
        "cashBeforeDraw": _amount(event.cash_before_draw),
        "drawAmount": _amount(event.draw_amount),
        "projectedAvailableLiquidity": _amount(event.projected_available_liquidity),
        "shortfallAmount": _amount(event.shortfall_amount),
        "breachesMinimum": event.breaches_minimum,
    }


def _wire_liquidity(result: DatedLiquidityResult) -> dict[str, Any]:
    minimum = result.dated_minimum
    return {
        "currency": result.currency,
        "unit": result.unit,
        "periods": [
            {"periodEndDate": period.period_end_date, "endingCash": _amount(period.ending_cash)}
            for period in result.periods
        ],
        "events": [_event(event) for event in result.events],
        "undatedReceipts": [
            {"label": item.label, "amount": _amount(item.amount), "date": None, "dated": False}
            for item in result.undated_receipts
        ],
        "timingStatus": result.timing_status,
        "revolverAvailabilityStatus": result.revolver_availability_status,
        "disclosures": list(result.disclosures),
        "firstBreachDate": result.first_breach_date,
        "shortfallAmount": _amount(result.shortfall_amount),
        "datedMinimum": None if minimum is None else _event(minimum),
    }


def _evaluate(schedule: LiquiditySchedule, deltas: list[_CapexDelta]) -> DatedLiquidityResult:
    receipts = [UndatedReceipt(item.label, item.amount) for item in schedule.undated_receipts]
    return evaluate_dated_liquidity(
        currency=schedule.currency,
        unit=schedule.unit,
        opening_cash=schedule.opening_cash,
        revolver_available=schedule.revolver_available,
        revolver_rate=schedule.revolver_rate,
        minimum_cash=schedule.minimum_cash,
        quarterly_fcf=[(item.date, item.amount) for item in schedule.quarterly_fcf],
        maturities=[(item.date, item.amount) for item in schedule.maturities],
        dated_capex=[(item.date, item.amount) for item in [*schedule.dated_capex, *deltas]],
        undated_receipts=receipts,
    )


def _comparison(
    baseline: LiveBaseline, assumptions: _Assumptions
) -> tuple[dict[str, Any] | None, list[dict[str, object]]]:
    schedule = baseline.schedule
    if schedule is None:
        if assumptions.dated_capex:
            raise ScenarioError(409, "dated_liquidity_unavailable")
        return None, []
    try:
        _check_capex_units(schedule, assumptions.dated_capex)
    except ValueError as error:
        raise ScenarioError(400, "invalid_unit", message=str(error)) from error
    base = _evaluate(schedule, [])
    scenario = _evaluate(schedule, assumptions.dated_capex)
    rows: list[dict[str, object]]
    with localcontext(cp2g._RATIO) as context:
        context.prec = 80
        rows = [
            {
                "periodEndDate": left.period_end_date,
                "baseline": _amount(left.ending_cash),
                "scenario": _amount(right.ending_cash),
                "difference": _amount(right.ending_cash - left.ending_cash),
            }
            for left, right in zip(base.periods, scenario.periods, strict=True)
        ]
    return _wire_liquidity(scenario), rows


def _checkpoint_outputs(mode: _TaxMode, outputs: dict[str, Any]) -> dict[str, Any]:
    separate = {"cash_tax", "working_capital"}
    required, excluded = (separate, {"tax_wc"}) if mode == "separate" else ({"tax_wc"}, separate)
    if excluded & outputs.keys() or not required <= outputs.keys():
        raise ScenarioError(400, "invalid_tax_wc")
    result: dict[str, Any] = json.loads(exact_json(outputs), parse_float=str)
    for key in required:
        try:
            result[key] = (
                None if outputs[key] is None else _amount(_TAX_VALUE.validate_python(outputs[key]))
            )
        except ValidationError as error:
            raise ScenarioError(400, "invalid_tax_wc", field=key) from error
    if mode == "combined":
        result["taxWcDisclosure"] = COMBINED_LABEL
    return result


def _request_outputs(request: CheckpointRequest) -> dict[str, Any]:
    if {"datedCashComparison", "taxWcDisclosure"} & request.outputs.keys():
        raise ScenarioError(400, "invalid_outputs")
    return _checkpoint_outputs(request.tax_wc_mode, request.outputs)


@dataclass(frozen=True)
class ScenarioStores:
    iq: ChatStore
    actor: int
    layout: Layout
    allowed: Callable[[str, str], bool]
    host_db: sqlite3.Connection | None
    # The HTTP layer can authorize reads without permitting Snapshot writes in a preview.
    writable: bool = True
    issuer_names: Mapping[str, str] | None = None

    @property
    def host(self) -> sqlite3.Connection:
        if self.host_db is None:
            raise ScenarioError(503, "snapshot_store_unavailable")
        return self.host_db

    def check_run(self, folder: str, issuer: str) -> None:
        if not self.allowed(folder, issuer):
            raise ScenarioError(404, "not_found")


def _checkpoint_payload(stores: ScenarioStores, row: sqlite3.Row) -> dict[str, Any]:
    assumptions = json.loads(row["assumptions_json"])
    return {
        "id": row["id"],
        "revision": row["revision"],
        "title": row["title"],
        "createdAt": row["created_at"],
        "sessionId": row["session_id"],
        "issuerId": row["issuer_id"],
        "issuerName": (stores.issuer_names or {}).get(row["baseline_run_folder"]),
        "baseline": _baseline_of(row).wire(),
        "taxWcMode": row["tax_wc_mode"],
        "assumptions": assumptions,
        "datedLiquidity": json.loads(row["dated_liquidity_json"]),
        "outputs": json.loads(row["outputs_json"]),
    }


def save_checkpoint(
    stores: ScenarioStores, request: CheckpointRequest, baseline: LiveBaseline
) -> dict[str, Any]:
    stores.check_run(baseline.ref.run_folder, baseline.issuer_id)
    with stores.iq.read() as db:
        existing = _by_operation(db, stores.actor, request.operation_id)
    if existing is not None:
        return _replay_checkpoint(stores, request, existing)
    if baseline.ref != request.baseline:
        raise ScenarioError(409, "baseline_changed", currentBaseline=baseline.ref.wire())
    dated, rows = _comparison(baseline, request.assumptions)
    outputs = _request_outputs(request)
    packed = (
        _json(request.assumptions.model_dump(mode="json")),
        _json(dated),
        _json({**outputs, "datedCashComparison": rows}),
    )
    with stores.iq.write() as db:
        if (
            request.session_id is not None
            and not db.execute(
                "SELECT 1 FROM sessions WHERE id = ? AND owner_id = ?",
                (request.session_id, stores.actor),
            ).fetchone()
        ):
            raise ScenarioError(404, "not_found")
        db.execute(
            """INSERT INTO scenario_checkpoints
               (id, actor_id, operation_id, issuer_id, session_id, baseline_run_folder,
                baseline_edition, baseline_digest, title, tax_wc_mode, assumptions_json,
                dated_liquidity_json, outputs_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(actor_id, operation_id) DO NOTHING""",
            (
                uuid4().hex,
                stores.actor,
                request.operation_id,
                baseline.issuer_id,
                request.session_id,
                baseline.ref.run_folder,
                baseline.ref.edition,
                baseline.ref.run_digest,
                request.title,
                request.tax_wc_mode,
                *packed,
                _stamp(),
            ),
        )
        row = _by_operation(db, stores.actor, request.operation_id)
    if row is None:
        raise RuntimeError("The saved scenario checkpoint could not be read back.")
    return _replay_checkpoint(stores, request, row)


def _by_operation(db: sqlite3.Connection, actor: int, operation_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = db.execute(
        "SELECT * FROM scenario_checkpoints WHERE actor_id = ? AND operation_id = ?",
        (actor, operation_id),
    ).fetchone()
    return row


def _replay_checkpoint(
    stores: ScenarioStores, request: CheckpointRequest, row: sqlite3.Row
) -> dict[str, Any]:
    stores.check_run(row["baseline_run_folder"], row["issuer_id"])
    saved = _checkpoint_payload(stores, row)
    try:
        outputs = _request_outputs(request)
    except ScenarioError as error:
        raise ScenarioError(409, "operation_conflict") from error
    saved_outputs = {
        key: value for key, value in saved["outputs"].items() if key != "datedCashComparison"
    }
    if (
        request.baseline.wire() != saved["baseline"]
        or request.title != saved["title"]
        or request.session_id != saved["sessionId"]
        or request.tax_wc_mode != saved["taxWcMode"]
        or _json(request.assumptions.model_dump(mode="json")) != row["assumptions_json"]
        or _json(outputs) != _json(saved_outputs)
    ):
        raise ScenarioError(409, "operation_conflict")
    return saved


def _owned_checkpoint(stores: ScenarioStores, checkpoint_id: str) -> sqlite3.Row:
    with stores.iq.read() as db:
        row: sqlite3.Row | None = db.execute(
            "SELECT * FROM scenario_checkpoints WHERE id = ? AND actor_id = ?",
            (checkpoint_id, stores.actor),
        ).fetchone()
    if row is None:
        raise ScenarioError(404, "not_found")
    stores.check_run(row["baseline_run_folder"], row["issuer_id"])
    return row


def _with_transfers(stores: ScenarioStores, checkpoint: sqlite3.Row) -> dict[str, Any]:
    return _checkpoint_payload(stores, checkpoint) | {
        "transfers": reconcile_pending_transfers(stores, checkpoint)
    }


def get_checkpoint(stores: ScenarioStores, checkpoint_id: str) -> dict[str, Any]:
    return _with_transfers(stores, _owned_checkpoint(stores, checkpoint_id))


def list_checkpoints(
    stores: ScenarioStores, *, run_folder: str | None = None
) -> list[dict[str, Any]]:
    with stores.iq.read() as db:
        rows = db.execute(
            """SELECT * FROM scenario_checkpoints WHERE actor_id = ?
               AND (? IS NULL OR baseline_run_folder = ?)
               ORDER BY created_at DESC, id""",
            (stores.actor, run_folder, run_folder),
        ).fetchall()
    return [
        _with_transfers(stores, row)
        for row in rows
        if stores.allowed(row["baseline_run_folder"], row["issuer_id"])
    ]
