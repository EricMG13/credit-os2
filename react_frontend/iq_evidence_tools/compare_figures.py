"""Compare exact figures and report definition mismatches without changing row order."""

import json
from collections.abc import Callable, Container, Mapping, Sequence
from decimal import MAX_EMAX, MIN_EMIN, Context, Decimal, InvalidOperation, localcontext
from typing import Any

from deploy_workflow.iq import cohort_compare, runner, signal_carry
from deploy_workflow.iq.chat import Labelled

from .registry import EvidenceToolDeps

type Figures = Sequence[Mapping[str, Any]]
type ReadRvFigures = Callable[[], tuple[Figures, tuple[signal_carry.Carried, ...]]]
_DESK_COLUMNS: tuple[str, ...] = ("Peer 3Y DM", "Peer Basis", "DM vs Peer", "RV Signal")


def _exact(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
        raise TypeError("Comparison figures require exact decimals.")
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("Invalid comparison figure.") from error
    if not number.is_finite():
        raise ValueError("Comparison figures must be finite.")
    return number


def _median(values: list[Decimal]) -> Decimal | None:
    if not values:
        return None
    values.sort()
    mid = len(values) // 2
    if len(values) % 2:
        return values[mid]
    low, high = values[mid - 1 : mid + 1]
    scale = min(int(low.as_tuple().exponent), int(high.as_tuple().exponent))
    precision = max(low.adjusted(), high.adjusted()) - scale + 3
    with localcontext(Context(prec=precision, Emax=MAX_EMAX, Emin=MIN_EMIN)):
        return (low + high) / Decimal(2)


def _normalize(metric: str) -> str:
    return " ".join(metric.casefold().split())


def compare_figures(metric: str, figures: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    target = _normalize(metric)
    rows: list[dict[str, Any]] = []
    comparable: list[Decimal] = []
    for figure in figures:
        issuer, value = figure["issuer"], figure["value"]
        if value is None:
            rows.append({"issuer": issuer, "value": None, "display": "Not recorded", "flag": None})
            continue
        exact = _exact(value)
        flag: str | None = None
        if _normalize(figure["metric"]) == target:
            comparable.append(exact)
        else:
            flag = "Definition mismatch"
        rows.append(
            {"issuer": issuer, "value": exact, "display": f"{exact}{figure['unit']}", "flag": flag}
        )
    return {"rows": rows, "median": _median(comparable)}


def compare_cohort_observations(
    target: cohort_compare.CohortTarget,
    observations: Sequence[cohort_compare.CohortObservation],
    *,
    entitled_issuers: Container[str],
    raw_fields: Mapping[str, Any] | None = None,
) -> cohort_compare.CohortComparisonResult:
    return cohort_compare.build_cohort_comparison(
        target, observations, entitled_issuers=entitled_issuers, raw_fields=raw_fields
    )


def compare_rv_figures(
    deps: EvidenceToolDeps, metric: str, read_rows: ReadRvFigures
) -> signal_carry.ToolResult:
    """Read gated RV data via a trusted adapter and preserve sources for release_result."""
    excluded = {_normalize(name) for name in _DESK_COLUMNS}
    if not signal_carry.SG3_WITNESSED or _normalize(metric) in excluded:
        raise signal_carry.NoLongerPermitted(confirmed=False)
    figures, sources = read_rows()
    allowed = [row for row in figures if _normalize(row["metric"]) not in excluded]
    signal_carry.before_send(deps.layout.root, sources)
    text = json.dumps(compare_figures(metric, allowed), default=str)
    return signal_carry.ToolResult("private", text, sources, "host")


_TEXT_FIELDS = ("issuer", "metric", "period", "unit")
_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "metric": {"type": "string"},
        "figures": {
            "type": "array",
            "maxItems": 200,
            "items": {
                "type": "object",
                "properties": {
                    **{field: {"type": "string", "maxLength": 200} for field in _TEXT_FIELDS},
                    "value": {"type": ["string", "null"], "maxLength": 100},
                },
                "required": [*_TEXT_FIELDS, "value"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["metric", "figures"],
    "additionalProperties": False,
}


def _bounded_figure(row: object) -> bool:
    if not isinstance(row, Mapping) or row.keys() != {*_TEXT_FIELDS, "value"}:
        return False
    if not all(isinstance(row[k], str) and len(row[k]) <= 200 for k in _TEXT_FIELDS):
        return False
    if (value := row["value"]) is None:
        return True
    return isinstance(value, str) and len(value) <= 100 and "e" not in value.lower()


def _run(args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
    metric, figures = args.get("metric"), args.get("figures")
    if (
        not isinstance(metric, str)
        or not 0 < len(metric) <= 200
        or not isinstance(figures, list)
        or len(figures) > 200
        or not all(map(_bounded_figure, figures))
    ):
        return Labelled("Invalid comparison arguments.", "public")
    try:
        body = compare_figures(metric, figures)
    except (TypeError, ValueError):
        return Labelled("Invalid comparison arguments.", "public")
    return Labelled(json.dumps(body, default=str), ctx.label)


def build_tool(deps: EvidenceToolDeps) -> runner.Tool:
    """Register comparison of supplied figures in the current text-only runner."""
    return runner.Tool(
        "compare_figures", "Compare exact supplied figures.", _PARAMETERS, True, _run
    )
