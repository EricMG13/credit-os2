"""Read-only signature counts for one QA run folder."""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from collections import Counter
from math import isfinite
from pathlib import Path
from typing import Any

from deploy_vii.registry import modules

MODULE_NAMES = importlib.import_module("deploy_workflow.credit_os_chips").MODULE_NAMES
_REGISTRY_REQUIRED = {module.module_id: module.required for module in modules()}

_REQUIRED_UPSTREAM = re.compile(r"Required upstream:\**\s*([^|*\n]+)")
_DEPENDENCIES = re.compile(
    r"\*\*Dependencies — (CP-[0-9A-Z]+)\.\*\* Requires a validated handoff from (.*?) before"
)
_SUPPLY_NEG = re.compile(
    r"\b(no|none|not|without|absent|blank|lack|lacks|unavailable|missing)\b.{0,80}"
    r"\b(supplied|provided|available|given|included|attached|in the (sources|documents|pack|run)"
    r"|blank)\b|\b(not supplied|not provided|were not|was not|none (was|were) supplied"
    r"|left blank|leave .{0,40} blank)\b",
    re.IGNORECASE,
)
_SUPPLY_TOPICS = {
    "ratings": (r"\bratings?\b|\bmoody|\bs&p\b|\bfitch\b", r"rating|moody|fitch|s&p|market quotes"),
    "prices": (
        r"\b(bond|loan|market|trading|secondary)?\s*(prices?|quotes?|quotations|spreads?|yields?)\b",
        r"quote|price|market|bloomberg|rv",
    ),
    "peers": (r"\bpeers?\b|\bcomparables?\b|\bcomps\b", r"peer|comps|comparable"),
    "legal": (
        (
            r"\b(indentures?|credit agreements?|legal documents?|loan agreements?"
            r"|executed (documents|agreements))\b"
        ),
        r"indenture|credit[ _-]agreement|legal|loan[ _-]agreement|dex4\d*\.|dex10\d*\.",
    ),
}
_METRIC_EXCLUSIONS = re.compile(r"%|\b(change|delta|yoy|bps|growth|margin|yield|to\s+debt)\b")
_AMOUNT_EXCLUSIONS = re.compile(r"/|\b(ratio|conversion)\b")
_COVERAGE_LABEL = re.compile(r"\bcover(?:age)?\b")
_INTEREST_COVERAGE_RATIO = re.compile(r"\b(?:ebitda|ebit|ffo)\b[^/]*/[^/]*\binterest\b")
_STATED_VALUE = re.compile(r"(?P<number>-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?P<suffix>x?)")
_MODULE_ID = re.compile(r"\bCP-[0-9A-Z]+\b")
_RESPONSE_FILE = re.compile(r"([0-9]+)\.response\.md")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_TURN_FILE = re.compile(r"([0-9]+)\.(?:response|tools)\.json")
_COMPACTION_EVENTS = {
    "first_prompt_near_limit",
    "context_compaction_started",
    "context_compacted",
    "compaction_uncharged",
    "compact_prompt_estimated",
}


class _RunReader:
    def __init__(self, run: Path) -> None:
        self.run = run
        self.errors: list[dict[str, str]] = []

    def error(self, path: Path, reason: str | Exception) -> None:
        self.errors.append({"path": str(path), "reason": str(reason)})

    def text(self, path: Path, *, optional: bool = False) -> str | None:
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            if not optional:
                self.error(path, exc.strerror or str(exc))
        except (OSError, UnicodeError) as exc:
            self.error(path, str(exc))
        return None

    def load_json[T](self, path: Path, expected: type[T], *, optional: bool = False) -> T | None:
        raw = self.text(path, optional=optional)
        if raw is None:
            return None
        try:
            payload: object = json.loads(raw)
        except json.JSONDecodeError as exc:
            self.error(path, exc)
            return None
        if not isinstance(payload, expected):
            self.error(path, f"expected JSON {expected.__name__}")
            return None
        return payload

    def field[T](
        self, path: Path, mapping: dict[str, Any], key: str, expected: type[T], default: T
    ) -> T:
        value: object = mapping.get(key)
        if isinstance(value, expected):
            return value
        if value is not None:
            self.error(path, f"expected {key} to be JSON {expected.__name__}")
        return default

    def entries(self, directory: Path) -> list[Path]:
        try:
            return sorted(directory.iterdir())
        except FileNotFoundError:
            return []
        except OSError as exc:
            self.error(directory, exc)
            return []

    def mtime(self, path: Path, *, fallback: Path | None = None) -> int:
        try:
            return path.stat().st_mtime_ns
        except OSError as exc:
            if isinstance(exc, FileNotFoundError) and fallback is not None:
                return self.mtime(fallback)
            self.error(path, exc)
            return -1


def _attempt_paths(reader: _RunReader, module_dir: Path) -> list[Path]:
    return [
        path
        for attempt in reader.entries(module_dir)
        if attempt.is_dir()
        for path in reader.entries(attempt)
    ]


def _response_for(request_path: Path) -> Path:
    return request_path.with_name(request_path.name.removesuffix(".request.json") + ".response.md")


def _response_order(folder_mtimes: dict[Path, int], path: Path) -> tuple[int, Path, int]:
    match = _RESPONSE_FILE.fullmatch(path.name)
    # ponytail: request folders record no creation order, so response mtime is the ceiling.
    return folder_mtimes[path.parent], path.parent, int(match[1]) if match else -1


def _required_upstreams(instructions: str, module: str) -> set[str]:
    required: set[str] = set()
    for match in _DEPENDENCIES.finditer(instructions):
        if match.group(1) == module:
            required.update(re.findall(r"CP-[0-9A-Z]+", match.group(2)))
    if not required:
        fallback_match = _REQUIRED_UPSTREAM.search(instructions)
        if fallback_match:
            required.update(re.findall(r"CP-[0-9A-Z]+", fallback_match.group(1)))
    return required.union(_REGISTRY_REQUIRED.get(module, ()))


def _cites_upstream(lines: list[str], upstream: str, name: str | None) -> bool:
    token = re.compile(rf"(?<![0-9A-Za-z-]){re.escape(upstream)}(?![0-9A-Za-z-])")
    return any(token.search(line) or (name is not None and name in line) for line in lines)


def _s2_counts(request: dict[str, Any], response: str, module: str) -> dict[str, int] | None:
    handoffs = request.get("handoffs")
    basis_lines = [
        line.strip() for line in response.splitlines() if line.lstrip().startswith("Basis: ")
    ]
    if not isinstance(handoffs, dict) or not handoffs or not basis_lines:
        return None
    required = _required_upstreams(str(request.get("instructions", "")), module)
    compared = required.intersection(handoffs) - {"CP-0"}
    if not compared:
        return None
    names = dict(MODULE_NAMES)
    run_data = request.get("run", {})
    if isinstance(run_data, dict) and run_data.get("pathway") == "credit_screening":
        names["CP-L10"] = "Credit screening"
    return {
        upstream: 0
        for upstream in sorted(compared)
        if not _cites_upstream(basis_lines, upstream, names.get(upstream))
    }


def _s3_counts(reader: _RunReader, candidates: list[Path]) -> dict[str, int]:
    checks: list[Any] = []
    if candidates:
        path = candidates[-1]
        payload = reader.load_json(path, dict) or {}
        checks = reader.field(path, payload, "checks", list, [])
    counts: Counter[str] = Counter()
    for check in checks:
        if not isinstance(check, dict):
            continue
        status = check.get("status")
        reason = str(check.get("reason") or "")
        if status == "agreed":
            recomputed, label = check.get("recomputed"), check.get("recomputed_label")
            if reason.startswith("every declared column is present"):
                counts["agreed_presence_only"] += 1
            elif str(label).lower().startswith("not calculable") or (
                recomputed is None
                and str(check.get("stated", "")).startswith(("Not calculable", "Not supplied"))
            ):
                counts["not_calculable"] += 1
            elif recomputed is not None or label is not None:
                counts["agreed_by_value"] += 1
        elif status == "not checked":
            counts["not_checked"] += 1
    return {
        key: counts[key]
        for key in ("agreed_by_value", "agreed_presence_only", "not_calculable", "not_checked")
    }


def _number(cell: str, kind: str) -> tuple[float, int] | None:
    match = _STATED_VALUE.fullmatch(cell.translate(_MARKUP).strip().lower())
    if match is None or (
        match["suffix"] and kind not in {"coverage", "total_leverage", "net_leverage"}
    ):
        return None
    written = match["number"]
    return float(written.replace(",", "")), len(written.partition(".")[2])


_MARKUP = str.maketrans("_", " ", "*`")


def _clean(text: str) -> str:
    return " ".join(text.translate(_MARKUP).lower().split())


_YEAR = re.compile(r"(?<![0-9a-z.,$])(?:fy\s*)?(\d{4})e?(?![0-9a-z.])", re.IGNORECASE)
_METRICS = (
    "closing_debt",
    "closing_cash",
    "ebitda",
    "interest",
    "fcf",
    "total_leverage",
    "net_leverage",
    "coverage",
)
_CASES = {
    "REFERENCE": re.compile(r"\b(?:base|reference|ref)\b"),
    "DOWNSIDE_DRIVERS": re.compile(r"\bdownside[\s-]*(?:\(cp-2g\s+)?drivers?\b"),
    "DOWNSIDE": re.compile(r"\bdownside\b"),
}


def _case(label: str) -> str:
    if _CASES["DOWNSIDE"].search(label) or _CASES["DOWNSIDE_DRIVERS"].search(label):
        label = re.sub(r"\((?:vs|from|(?:shock )?on) base(?: drivers)?\)", "", label)
        if _CASES["REFERENCE"].search(label):
            return ""
    return next((case for case, pattern in _CASES.items() if pattern.search(label)), "")


def _markdown_tables(markdown: str) -> list[tuple[str, list[str], list[list[str]]]]:
    tables: list[tuple[str, list[str], list[list[str]]]] = []
    heading: str | None = ""
    header: list[str] | None = None
    rows: list[list[str]] = []
    for line in markdown.splitlines() + [""]:
        line = line.strip()
        if line.startswith("|") and heading is not None:
            cells = [cell.strip() for cell in line[1:].removesuffix("|").split("|")]
            if header is None:
                header, rows = cells, []
            elif set("".join(cells)) <= set("-: "):
                continue
            else:
                rows.append(cells)
        elif header is not None and heading is not None:
            tables.append((heading, header, rows))
            header, rows = None, []
        if line.startswith("#"):
            label = _clean(line)
            heading = None if _NONANNUAL.search(label) else _case(label)
    return tables


def _amount_kind(label: str) -> str | None:
    for kind, pattern in _AMOUNT_LABELS.items():
        if not pattern.search(label):
            continue
        if kind == "fcf" and _NON_LEVERED_FCF.search(label):
            continue
        if kind == "interest" and _NON_INTEREST_AMOUNT.search(label):
            continue
        return kind
    return None


def _forecast_kind(label: str) -> str | None:
    label = _clean(label)
    if "+" in label or _METRIC_EXCLUSIONS.search(label):
        return None
    if re.search(r"\bnet\s+(?:leverage|debt\s*(?:/|to)\s*ebitda)\b", label):
        return "net_leverage"
    if re.search(r"\bleverage\b|\bdebt\s*(?:/|to)\s*ebitda\b", label):
        return "total_leverage"
    if _COVERAGE_LABEL.search(label) or _INTEREST_COVERAGE_RATIO.search(label):
        return "coverage"
    if _AMOUNT_EXCLUSIONS.search(label):
        return None
    return _amount_kind(label)


_NON_LEVERED_FCF = re.compile(
    r"\b(?:pre[-\s]+interest|before\s+interest|ex[-\s]+interest|unlevered)\b"
)
_NON_INTEREST_AMOUNT = re.compile(
    r"\b(?:post|pre|ex|non)[-\s]+interest\b|\b(?:after|before)\s+interest\b"
)
_AMOUNT_LABELS = {
    "fcf": re.compile(r"\b(?:free\s+cash\s+flow|fcf)\b"),
    "interest": re.compile("interest"),
    "closing_debt": re.compile(r"\b(?:closing|ending|total|gross)\s+debt\b|^debt(?:\s*\(.*\))?$"),
    "closing_cash": re.compile(
        r"\b(?:closing|ending|total)\s+cash(?!\s+flows?\b)\b|^cash(?:\s*&\s*equivalents)?(?:\s*\(.*\))?$"
    ),
    "ebitda": re.compile(r"\bebitda\b"),
}


_PERIOD_COLUMNS = {
    "year",
    "fy",
    "period",
    "fiscal year",
    "forecast year",
    "forecast period",
}
_CASE_COLUMNS = {
    "case",
    "scenario",
    "forecast",
    "forecast case",
    "model case",
    "case/year",
    "case/period",
    "case/fy",
    "scenario/year",
    "scenario/period",
    "scenario/fy",
}
_PAIRS = {
    "debt/cash": ("closing_debt", "closing_cash"),
    "closing debt/cash": ("closing_debt", "closing_cash"),
    "gross/net leverage": ("total_leverage", "net_leverage"),
    "total/net leverage": ("total_leverage", "net_leverage"),
}


def _column_kinds(label: str) -> tuple[str, ...]:
    pair = _PAIRS.get(label.partition("(")[0].strip())
    if pair:
        return () if _METRIC_EXCLUSIONS.search(label) else pair
    kind = _forecast_kind(label)
    return (kind,) if kind else ()


def _identifier_fields(
    header: list[str], kinds: list[tuple[str, ...]], row: list[str], heading: str
) -> tuple[list[str], str, str]:
    periods: list[str] = []
    case_cells: list[str] = []
    for label, column, cell in zip(header, kinds, row, strict=True):
        if column:
            continue
        base = re.sub(r"\s*\+\s*", "/", label.partition("(")[0].strip())
        if base in _PERIOD_COLUMNS:
            periods.append(_clean(cell))
        elif base in _CASE_COLUMNS:
            case_cells.append(_clean(cell))
    scenarios = " ".join(" ".join(case_cells).split())
    if not scenarios and not header[0]:
        scenarios = _clean(row[0])
        heading = heading if periods else ""
    return periods, scenarios, heading


_NONANNUAL = re.compile(
    r"\b(?:q\s*[1-4]|[1-4]\s*q|quarter(?:ly)?|h\s*[12]|[12]\s*h|(?:3|6|9)\s*m|ytd|ttm|ltm|n/a)\b"
)


def _row_identifier(
    header: list[str], kinds: list[tuple[str, ...]], row: list[str], heading: str
) -> tuple[str, str] | None:
    periods, scenarios, heading = _identifier_fields(header, kinds, row, heading)
    if len(periods) > 1 or _NONANNUAL.search(scenarios):
        return None
    text = periods[0] if periods else scenarios
    match = _YEAR.fullmatch(text) if periods else _YEAR.search(text)
    if not match or len(re.findall(r"\d{4}", text)) != 1:
        return None
    if periods and set(re.findall(r"\d{4}", scenarios)) - {match[1]}:
        return None
    case = _case(scenarios)
    if not case and (not scenarios or _YEAR.fullmatch(scenarios)):
        case = heading
    return (case, match[1]) if case else None


type _Observations = dict[tuple[str, str], dict[str, list[tuple[float, int]]]]


def _paired_parts(cell: str) -> list[str]:
    parts = re.split(r"\s+/\s+", cell.strip())
    if len(parts) == 2:
        return parts
    parts = cell.split("/")
    if len(parts) == 2:
        return parts
    if len(parts) == 3:
        if "/".join(parts[:2]).casefold() == "n/a":
            return ["N/A", parts[2]]
        if "/".join(parts[1:]).casefold() == "n/a":
            return [parts[0], "N/A"]
    if cell.casefold() == "n/a/n/a":
        return ["N/A", "N/A"]
    return []


def _record_row(
    stated: _Observations, identifier: tuple[str, str], kinds: list[tuple[str, ...]], row: list[str]
) -> None:
    for column, cell in zip(kinds, row, strict=True):
        parts = _paired_parts(cell) if len(column) == 2 else [cell]
        if len(parts) != len(column):
            continue
        for kind, part in zip(column, parts, strict=True):
            value = _number(part, kind)
            if value is not None and isfinite(value[0]):
                stated.setdefault(identifier, {}).setdefault(kind, []).append(value)


def _stated_forecast_values(markdown: str) -> _Observations:
    stated: _Observations = {}
    for heading, labels, rows in _markdown_tables(markdown):
        header = [re.sub(r"\s*/\s*", "/", _clean(label)) for label in labels]
        kinds = [_column_kinds(label) for label in header]
        if not any(kinds):
            continue
        for row in rows:
            if len(row) != len(header):
                continue
            identifier = _row_identifier(header, kinds, row, heading)
            if identifier:
                _record_row(stated, identifier, kinds, row)
    return stated


def _forecast_years(outputs: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    cases = {}
    for case in ("REFERENCE", "DOWNSIDE", "DOWNSIDE_DRIVERS"):
        if case == "DOWNSIDE_DRIVERS" and "DOWNSIDE" in cases:
            break
        output = outputs.get(case)
        years = output.get("years") if isinstance(output, dict) else None
        if isinstance(years, list):
            valid = [
                year
                for year in years
                if isinstance(year, dict) and re.fullmatch(r"\d{4}", str(year.get("year")))
            ]
            if valid:
                cases[case] = valid
    return cases


def _amount(operand: Any) -> float | None:
    # Retained forecasts also store decimal amounts as strings.
    amount = operand.get("amount") if isinstance(operand, dict) else None
    if isinstance(amount, bool) or not isinstance(amount, (int, float, str)):
        return None
    try:
        value = float(amount)
    except (ValueError, OverflowError):
        return None
    return value if isfinite(value) else None


def _expected_cells(
    cases: dict[str, list[dict[str, Any]]],
) -> dict[tuple[str, str, str], tuple[int, float]]:
    expected: dict[tuple[str, str, str], tuple[int, float]] = {}
    for case, years in cases.items():
        for index, year in enumerate(years):
            for kind in _METRICS:
                amount = _amount(year.get(kind))
                if amount is not None:
                    expected.setdefault((case, str(year["year"]), kind), (index, amount))
    return expected


def _discrepancy(
    observations: list[tuple[float, int]], python_value: float
) -> dict[str, float] | None:
    for handoff, decimals in observations:
        if abs(handoff - python_value) > 10.0**-decimals + 1e-9:
            return {"handoff": handoff, "python": python_value}
    return None


_CASE_FALLBACK = {"DOWNSIDE": "DOWNSIDE_DRIVERS", "DOWNSIDE_DRIVERS": "DOWNSIDE"}


def _observations(
    stated: _Observations, case: str, year: str, kind: str
) -> list[tuple[float, int]]:
    if values := stated.get((case, year), {}).get(kind):
        return values
    fallback = _CASE_FALLBACK.get(case)
    return stated.get((fallback, year), {}).get(kind, []) if fallback else []


def _mismatch_key(downside_only: bool, case: str, kind: str, year: str, index: int) -> str:
    if not downside_only:
        return f"{case} {kind} FY{year}"
    return f"{kind} FY{year}" if index else kind


def _compare_forecast_years(outputs: dict[str, Any], markdown: str) -> dict[str, Any]:
    cases = _forecast_years(outputs)
    expected = _expected_cells(cases)
    stated = _stated_forecast_values(markdown)
    downside_only = cases.keys() == {"DOWNSIDE"}
    missing: list[str] = []
    years: dict[str, bool] = {}
    mismatches: dict[str, dict[str, float]] = {}
    for (case, year, kind), (index, python_value) in expected.items():
        label = f"{case} FY{year}"
        years.setdefault(label, False)
        values = _observations(stated, case, year, kind)
        if not values:
            missing.append(f"{label} {kind}")
            continue
        years[label] = True
        if (mismatch := _discrepancy(values, python_value)) is not None:
            mismatches[_mismatch_key(downside_only, case, kind, year, index)] = mismatch
    compared = len(expected) - len(missing)
    return {
        "S6_expected_cells": len(expected),
        "S6_rows_compared": compared,
        "S6_testable": compared > 0,
        "S6_complete": bool(expected) and not missing,
        "S6_missing_cells": missing,
        "S6_missing_years": [label for label, matched in years.items() if not matched],
        "S6_forecast_mismatches": mismatches,
    }


def _cp2g_excluded_by_manifest(reader: _RunReader) -> bool:
    workflow = reader.load_json(reader.run / "workflow.json", dict, optional=True)
    if not isinstance(workflow, dict):
        return False
    instructions = workflow.get("instructions")
    return isinstance(instructions, dict) and bool(instructions) and "CP-2G" not in instructions


def _s6_mismatches(reader: _RunReader, *, cp2g_excluded: bool = False) -> dict[str, Any] | None:
    # ponytail: retained runs record no delivery order, so mtime is the ceiling.
    deliveries = sorted(
        (path for path in reader.entries(reader.run / "deliveries") if path.is_dir()),
        key=lambda path: reader.mtime(path / "delivery.json", fallback=path),
        reverse=True,
    )
    if cp2g_excluded and not any(
        (d / "CP-2G.md").exists() or (d / "CP-2G.md").is_symlink() for d in deliveries
    ):
        return None
    for delivery in deliveries:
        path = delivery / "forecast_exact.json"
        if not path.exists() and not path.is_symlink():
            continue
        exact = reader.load_json(path, dict) or {}
        outputs = exact.get("outputs")
        markdown = reader.text(delivery / "CP-2G.md", optional=True) or ""
        return _compare_forecast_years(outputs if isinstance(outputs, dict) else {}, markdown)
    return _compare_forecast_years({}, "") if deliveries else None


def _turn_no_hits(reader: _RunReader, path: Path, call_ids: list[str], results: list[Any]) -> int:
    result_by_call = {
        result["call_id"]: result.get("text")
        for result in results
        if isinstance(result, dict) and isinstance(result.get("call_id"), str)
    }
    count = 0
    for call_id in call_ids:
        if call_id not in result_by_call:
            reader.error(path, f"missing search_source result for {call_id}")
        elif str(result_by_call[call_id]).strip() == "no hits":
            count += 1
    return count


def _turn_search_calls(reader: _RunReader, path: Path) -> list[str]:
    response = reader.load_json(path, dict) or {}
    turn = response.get("turn")
    if turn is None:
        # A provider failure or revocation records no turn.
        return []
    if not isinstance(turn, dict):
        reader.error(path, "expected a JSON object for turn")
        return []
    calls = turn.get("tool_calls", [])
    if not isinstance(calls, list):
        reader.error(path, "expected a JSON array for turn.tool_calls")
        return []
    return [
        call["call_id"]
        for call in calls
        if isinstance(call, dict)
        and call.get("name") == "search_source"
        and isinstance(call.get("call_id"), str)
    ]


def _tool_no_hit_count(reader: _RunReader, invocation_dir: Path, files: set[str]) -> int:
    count = 0
    turn = 0
    while f"{turn}.response.json" in files:
        call_ids = _turn_search_calls(reader, invocation_dir / f"{turn}.response.json")
        path = invocation_dir / f"{turn}.tools.json"
        results = reader.load_json(path, list, optional=not call_ids)
        if results is not None:
            count += _turn_no_hits(reader, path, call_ids, results)
        turn += 1
    if any(int(match[1]) >= turn for name in files if (match := _TURN_FILE.fullmatch(name))):
        reader.error(invocation_dir / f"{turn}.response.json", "No such file (missing live turn)")
    return count


def _invocation_module(
    reader: _RunReader, path: Path, instruction_modules: dict[str, set[str]]
) -> str | None:
    invocation = reader.load_json(path, dict) or {}
    messages = invocation.get("messages", [])
    if not isinstance(messages, list) or (messages and not isinstance(messages[0], dict)):
        reader.error(path, "expected messages to be a JSON array of objects")
        return None
    system = messages[0].get("text", "") if messages else ""
    if not isinstance(system, str):
        reader.error(path, "expected system message text to be a string")
        return None
    matches = instruction_modules.get(system[:400], set())
    if matches:
        return min(matches)
    # The audit falls back to the first module id for traces with no matching request.
    match = _MODULE_ID.search(system[:300])
    return match.group(0) if match else None


def _live_search_counts(
    reader: _RunReader, instruction_modules: dict[str, set[str]]
) -> Counter[str]:
    counts: Counter[str] = Counter()
    for directory in reader.entries(reader.run / "live/modules"):
        if not directory.is_dir():
            continue
        files = {path.name for path in reader.entries(directory)}
        seed = "invocation.json" if "invocation.json" in files else "0.request.json"
        module = _invocation_module(reader, directory / seed, instruction_modules)
        if module is not None:
            counts[module] += _tool_no_hit_count(reader, directory, files)
    return counts


def _context(reader: _RunReader, digest: Any) -> tuple[Path, dict[str, Any]] | None:
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        return None
    prior_errors = len(reader.errors)
    for folder in (reader.run, *reader.run.resolve().parents[:3]):
        path = folder / "inputs" / digest
        context = reader.load_json(path, dict, optional=True)
        if context is not None:
            return path, context
    if len(reader.errors) == prior_errors:
        reader.error(reader.run / "inputs" / digest, "No such file (missing context)")
    return None


def _supply_holdings(reader: _RunReader, path: Path, request: dict[str, Any]) -> set[str]:
    sources = reader.field(path, request, "sources", dict, {})
    loaded = _context(reader, sources.get("context"))
    context_path, context = loaded if loaded is not None else (path, {})
    valuation = reader.field(context_path, context, "valuation", dict, {})
    held = {
        topic
        for topic, value in (
            ("ratings", context.get("ratings")),
            ("prices", context.get("quotes")),
            ("peers", valuation.get("peers")),
        )
        if value
    }
    # An attachment flag says nothing about whether the document was supplied.
    held.update(
        topic
        for topic, (_, source_pattern) in _SUPPLY_TOPICS.items()
        if any(
            name != "context" and re.search(source_pattern, name, re.IGNORECASE) for name in sources
        )
    )
    return held


def _supply_claims(response: str) -> Counter[str]:
    return Counter(
        topic
        for line in response.splitlines()
        for sentence in re.split(r"(?<=[.;])\s+", line)
        if _SUPPLY_NEG.search(sentence)
        for topic, (pattern, _) in _SUPPLY_TOPICS.items()
        if re.search(pattern, sentence, re.IGNORECASE)
    )


def _empty_module_counts() -> dict[str, Any]:
    return {
        "S1_search_no_hits_indicative": 0,
        "S2_required_upstreams_missing_from_basis": {},
        "S2_testable": False,
        "S3_method_checks": {
            "agreed_by_value": 0,
            "agreed_presence_only": 0,
            "not_calculable": 0,
            "not_checked": 0,
        },
        "S4_compaction_or_near_limit_events": 0,
        "S5_not_supplied_indicative": 0,
        "S5_not_supplied_with_input_indicative": 0,
        "S6_forecast_mismatches": {},
    }


def _compaction_events(reader: _RunReader) -> Counter[str]:
    events: Counter[str] = Counter()
    path = reader.run / "events.jsonl"
    raw = reader.text(path, optional=True) or ""
    for number, line in enumerate(raw.splitlines(), 1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            reader.error(path, f"line {number}: {exc.msg}")
            continue
        if not isinstance(event, dict) or not isinstance(event.get("event"), str):
            reader.error(path, f"line {number}: expected JSON object with an event name")
            continue
        module = event.get("module")
        if event["event"] in _COMPACTION_EVENTS and isinstance(module, str):
            events[module] += 1
    return events


def _request_for_response(
    reader: _RunReader, response_path: Path, attempts: dict[Path, dict[str, Any]]
) -> tuple[Path, dict[str, Any]]:
    expected = response_path.with_name(response_path.name.split(".")[0] + ".request.json")
    if expected in attempts:
        return expected, attempts[expected]
    # Some older responses use a different filename prefix than their request.
    for path, request in attempts.items():
        if path.parent == expected.parent:
            return path, request
    reader.error(expected, "No such file (missing handoff request)")
    return expected, {}


def _module_counts(
    reader: _RunReader,
    module: str,
    attempts: dict[Path, dict[str, Any]],
    response_paths: list[Path],
    event_count: int,
) -> dict[str, Any]:
    counts = _empty_module_counts()
    counts["S4_compaction_or_near_limit_events"] = event_count
    folder_mtimes: dict[Path, int] = {}
    for path in response_paths:
        folder = path.parent
        mtime = reader.mtime(path)
        folder_mtimes[folder] = max(folder_mtimes.get(folder, mtime), mtime)
    response_path = max(
        response_paths, key=lambda path: _response_order(folder_mtimes, path), default=None
    )
    if response_path is None:
        if attempts:
            missing = _response_for(next(reversed(attempts)))
            reader.error(missing, "No such file (missing module response)")
        return counts

    response = reader.text(response_path) or ""
    request_path, request = _request_for_response(reader, response_path, attempts)
    carry = _s2_counts(request, response, module)
    counts["S2_required_upstreams_missing_from_basis"] = carry or {}
    counts["S2_testable"] = carry is not None
    paths = reader.entries(response_path.parent)
    own_checks = response_path.with_name(response_path.name.split(".")[0] + ".method-checks.json")
    counts["S3_method_checks"] = _s3_counts(reader, [path for path in paths if path == own_checks])
    counts["S4_compaction_or_near_limit_events"] += sum(
        path.name.endswith(".compaction.json") for path in paths
    )
    claims = _supply_claims(response)
    counts["S5_not_supplied_indicative"] = sum(claims.values())
    holdings = _supply_holdings(reader, request_path, request)
    counts["S5_not_supplied_with_input_indicative"] = sum(claims[topic] for topic in holdings)
    return counts


def _scan_request_modules(
    reader: _RunReader, requests: Path, event_counts: Counter[str]
) -> tuple[dict[str, Any], dict[str, set[str]]]:
    result: dict[str, Any] = {}
    instruction_modules: dict[str, set[str]] = {}
    for module_dir in reader.entries(requests):
        if not module_dir.is_dir():
            continue
        module = module_dir.name
        if not _MODULE_ID.fullmatch(module):
            reader.error(module_dir, "not a module folder")
            continue
        paths = _attempt_paths(reader, module_dir)
        attempts = {
            path: reader.load_json(path, dict) or {}
            for path in paths
            if path.name.endswith(".request.json")
        }
        for request in attempts.values():
            instructions = request.get("instructions")
            if isinstance(instructions, str) and instructions:
                instruction_modules.setdefault(instructions[:400], set()).add(module)
        responses = [path for path in paths if path.name.endswith(".response.md")]
        result[module] = _module_counts(reader, module, attempts, responses, event_counts[module])
    return result, instruction_modules


def scan_run(run_folder: str | Path) -> dict[str, Any]:
    """Summarize the six signatures for a run folder without writing into it."""
    reader = _RunReader(Path(run_folder))
    requests = reader.run / "requests"
    if not requests.is_dir():
        raise ValueError(f"not a run folder (missing requests/): {reader.run}")
    event_counts = _compaction_events(reader)
    result, instruction_modules = _scan_request_modules(reader, requests, event_counts)
    for module, count in event_counts.items():
        if module not in result and _MODULE_ID.fullmatch(module):
            counts = result.setdefault(module, _empty_module_counts())
            counts["S4_compaction_or_near_limit_events"] += count
    for module, count in _live_search_counts(reader, instruction_modules).items():
        result.setdefault(module, _empty_module_counts())["S1_search_no_hits_indicative"] = count
    cp2g_excluded = "CP-2G" not in result and _cp2g_excluded_by_manifest(reader)
    comparison = _s6_mismatches(reader, cp2g_excluded=cp2g_excluded)
    if "CP-2G" in result or comparison is not None:
        forecast = result.pop("CP-2G", _empty_module_counts())
        forecast.update(comparison or _compare_forecast_years({}, ""))
        result = {"CP-2G": forecast, **result}
    if reader.errors:
        result["read_errors"] = reader.errors
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_folder", type=Path)
    parser.add_argument("--json", type=Path, help="also write the JSON report to this path")
    args = parser.parse_args(argv)
    try:
        report = scan_run(args.run_folder)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    errors = report.get("read_errors", [])
    for error in errors:
        print(f"{error['path']}: {error['reason']}", file=sys.stderr)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    print(rendered)
    if args.json:
        run_path = args.run_folder.resolve()
        output_path = args.json.resolve()
        if output_path == run_path or run_path in output_path.parents:
            print("--json output must be outside the run folder", file=sys.stderr)
            return 2
        try:
            args.json.write_text(rendered + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"cannot write JSON report: {exc}", file=sys.stderr)
            return 2
    return 3 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
