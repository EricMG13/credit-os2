"""Read-only signature counts for one QA run folder."""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

MODULE_NAMES = importlib.import_module("deploy_workflow.credit_os_chips").MODULE_NAMES

_REQUIRED_UPSTREAM = re.compile(r"Required upstream:\**\s*([^|*\n]+)", re.IGNORECASE)
_DEPENDENCIES = re.compile(
    r"\*\*Dependencies — (CP-[0-9A-Z]+)\.\*\* Requires a validated handoff from (.*?) before"
)
_NOT_SUPPLIED = re.compile(
    r"(?i)\b(?:not (?:found|disclosed|supplied|stated|provided|available|"
    r"established|located|identified|given|reported)"
    r"|no (?:disclosure|evidence|data|figure|information|hits?|such)"
    r"|does not (?:state|disclose|provide|give)|do not (?:state|disclose|provide|give)"
    r"|did not (?:state|disclose|provide)|absent|returned (?:nothing|no)"
    r"|could not (?:find|locate|be (?:found|located))|unavailable|"
    r"insufficient information)\b"
)
_COMPACTION_EVENTS = {
    "first_prompt_near_limit",
    "context_compaction_started",
    "context_compacted",
    "compaction_uncharged",
    "compact_prompt_estimated",
}


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def _attempt_files(module_dir: Path) -> list[Path]:
    return sorted(module_dir.glob("*/*.request.json"))


def _request_response(request_path: Path) -> tuple[dict[str, Any], str]:
    request = _load_json(request_path)
    if not isinstance(request, dict):
        request = {}
    response_path = request_path.with_name(
        request_path.name.replace(".request.json", ".response.md")
    )
    try:
        response = response_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        response = ""
    return request, response


def _required_upstreams(instructions: str, module: str) -> set[str]:
    required: set[str] = set()
    for match in _DEPENDENCIES.finditer(instructions):
        if match.group(1) == module:
            required.update(re.findall(r"CP-[0-9A-Z]+", match.group(2)))
    if not required:
        fallback_match = _REQUIRED_UPSTREAM.search(instructions)
        if fallback_match:
            required.update(re.findall(r"CP-[0-9A-Z]+", fallback_match.group(1)))
    return required


def _s2_counts(request: dict[str, Any], response: str, module: str) -> dict[str, int]:
    handoffs = request.get("handoffs")
    if not isinstance(handoffs, dict):
        return {}
    basis_lines = [
        line.strip() for line in response.splitlines() if line.lstrip().startswith("Basis: ")
    ]
    required = _required_upstreams(str(request.get("instructions", "")), module)
    names = dict(MODULE_NAMES)
    run_data = request.get("run", {})
    if isinstance(run_data, dict) and run_data.get("pathway") == "credit_screening":
        names["CP-L10"] = "Credit screening"
    missing: dict[str, int] = {}
    for upstream in required - {"CP-0"}:
        upstream_pattern = re.compile(
            rf"(?<![A-Z0-9-]){re.escape(upstream)}(?![A-Z0-9-])", re.IGNORECASE
        )
        upstream_name = names.get(upstream, upstream)
        cites = sum(
            1
            for line in basis_lines
            if upstream_pattern.search(line) or upstream_name.casefold() in line.casefold()
        )
        if cites == 0:
            missing[upstream] = 0
    return missing


def _s3_counts(attempt_dir: Path) -> dict[str, int]:
    candidates = sorted(attempt_dir.glob("*.method-checks.json"))
    if not candidates:
        return {
            "agreed_by_value": 0,
            "agreed_presence_only": 0,
            "not_calculable": 0,
            "not_checked": 0,
        }
    payload = _load_json(candidates[-1])
    checks = payload.get("checks", []) if isinstance(payload, dict) else []
    counts: Counter[str] = Counter()
    for check in checks:
        if not isinstance(check, dict):
            continue
        status = check.get("status")
        reason = str(check.get("reason") or "")
        if status == "agreed":
            if reason.startswith("every declared column is present"):
                counts["agreed_presence_only"] += 1
            elif check.get("recomputed") is not None or check.get("recomputed_label") is not None:
                counts["agreed_by_value"] += 1
            elif str(check.get("stated", "")).startswith(("Not calculable", "Not supplied")):
                counts["not_calculable"] += 1
        elif status == "not checked":
            counts["not_checked"] += 1
    return {
        key: counts[key]
        for key in ("agreed_by_value", "agreed_presence_only", "not_calculable", "not_checked")
    }


def _number(value: str) -> float | None:
    match = re.search(r"-?[\d,]+(?:\.\d+)?", value or "")
    return float(match.group(0).replace(",", "")) if match else None


def _markdown_tables(markdown: str) -> list[tuple[list[str], list[list[str]]]]:
    tables: list[tuple[list[str], list[list[str]]]] = []
    header: list[str] | None = None
    rows: list[list[str]] = []
    for line in markdown.splitlines() + [""]:
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if header is None:
                header, rows = cells, []
            elif set("".join(cells)) <= set("-: "):
                continue
            else:
                rows.append(cells)
        elif header is not None:
            tables.append((header, rows))
            header, rows = None, []
    return tables


def _forecast_inputs(delivery: Path) -> tuple[dict[str, Any], str] | None:
    exact = _load_json(delivery / "forecast_exact.json")
    handoff_path = delivery / "CP-2G.md"
    if not isinstance(exact, dict) or not handoff_path.is_file():
        return None
    try:
        markdown = handoff_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    outputs = exact.get("outputs", {})
    downside = outputs.get("DOWNSIDE", {}) if isinstance(outputs, dict) else {}
    years = downside.get("years", []) if isinstance(downside, dict) else []
    if not years or not isinstance(years[0], dict):
        return None
    return years[0], markdown


def _forecast_row_matches(row: list[str], year_label: str) -> bool:
    has_downside = any(cell == "Downside" or cell.startswith("Downside ") for cell in row)
    return has_downside and any(cell == year_label or cell.endswith(year_label) for cell in row)


def _forecast_kind(label: str) -> str | None:
    if "cover" in label or ("interest" in label and "/" in label):
        return "coverage"
    if "interest" in label:
        return "interest"
    is_fcf = label in {"fcf", "free cash flow"} or label.startswith(("free cash flow", "fcf"))
    return "fcf" if is_fcf and "to debt" not in label else None


def _stated_forecast_values(markdown: str, year_label: str) -> dict[str, float]:
    stated: dict[str, float] = {}
    for header, rows in _markdown_tables(markdown):
        lowered = [cell.lower() for cell in header]
        for row in rows:
            if len(row) != len(header) or not _forecast_row_matches(row, year_label):
                continue
            for index, label in enumerate(lowered):
                kind = _forecast_kind(label)
                value = _number(row[index])
                if kind and kind not in stated and value is not None:
                    stated[kind] = value
    return stated


def _forecast_mismatches(
    stated: dict[str, float], year: dict[str, Any]
) -> dict[str, dict[str, float]]:
    mismatches: dict[str, dict[str, float]] = {}
    for kind in ("interest", "coverage", "fcf"):
        operand = year.get(kind)
        if kind not in stated or not isinstance(operand, dict):
            continue
        if operand.get("amount") in (None, ""):
            continue
        try:
            python_value = float(operand["amount"])
        except (TypeError, ValueError):
            continue
        tolerance = 0.006 if abs(stated[kind]) < 20 else 0.6
        if abs(stated[kind] - python_value) > tolerance:
            mismatches[kind] = {"handoff": stated[kind], "python": python_value}
    return mismatches


def _s6_mismatches(delivery: Path) -> dict[str, dict[str, float]]:
    inputs = _forecast_inputs(delivery)
    if inputs is None:
        return {}
    year, markdown = inputs
    year_label = f"FY{year.get('year', 0)}"
    return _forecast_mismatches(_stated_forecast_values(markdown, year_label), year)


def _tool_no_hit_count(attempt_dir: Path) -> int:
    count = 0
    for path in attempt_dir.glob("*.tools.json"):
        data = _load_json(path)
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("name") == "search_source":
                    result = item.get("result", item.get("text", ""))
                    count += str(result).strip().lower() == "no hits"
    return count


def _not_supplied_count(response: str) -> int:
    sentences = (
        sentence
        for line in response.splitlines()
        for sentence in re.split(r"(?<=[.;])\s+", line)
        if sentence.strip()
    )
    return sum(bool(_NOT_SUPPLIED.search(sentence)) for sentence in sentences)


def _empty_module_counts() -> dict[str, Any]:
    return {
        "S1_search_no_hits_indicative": 0,
        "S2_required_upstreams_missing_from_basis": {},
        "S3_method_checks": {
            "agreed_by_value": 0,
            "agreed_presence_only": 0,
            "not_calculable": 0,
            "not_checked": 0,
        },
        "S4_compaction_or_near_limit_events": 0,
        "S5_not_supplied_indicative": 0,
        "S6_forecast_mismatches": {},
    }


def scan_run(run_folder: str | Path) -> dict[str, dict[str, Any]]:
    """Summarize the six signatures for a run folder without writing into it."""
    run = Path(run_folder)
    requests = run / "requests"
    if not requests.is_dir():
        raise ValueError(f"not a run folder (missing requests/): {run}")
    events: list[dict[str, Any]] = []
    events_path = run / "events.jsonl"
    if events_path.exists():
        for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("event") in _COMPACTION_EVENTS:
                events.append(event)
    result: dict[str, dict[str, Any]] = {}
    for module_dir in sorted(path for path in requests.iterdir() if path.is_dir()):
        module = module_dir.name
        attempts = _attempt_files(module_dir)
        if not attempts:
            continue
        response_pairs = [
            (
                request_path.with_name(request_path.name.replace(".request.json", ".response.md")),
                request_path,
            )
            for request_path in attempts
        ]
        existing_pairs = [
            (response_path, request_path)
            for response_path, request_path in response_pairs
            if response_path.is_file()
        ]
        request_path = (
            max(existing_pairs, key=lambda pair: pair[0].stat().st_mtime_ns)[1]
            if existing_pairs
            else attempts[-1]
        )
        request, response = _request_response(request_path)
        attempt_dir = request_path.parent
        compaction_files = list(attempt_dir.glob("*.compaction.json"))
        module_events = [
            event
            for event in events
            if event.get("module") == module
            and (
                event.get("event") in _COMPACTION_EVENTS
                or (
                    event.get("event") == "module_accepted"
                    and event.get("written_after_compaction")
                )
            )
        ]
        result[module] = {
            "S1_search_no_hits_indicative": _tool_no_hit_count(attempt_dir),
            "S2_required_upstreams_missing_from_basis": _s2_counts(request, response, module),
            "S3_method_checks": _s3_counts(attempt_dir),
            "S4_compaction_or_near_limit_events": len(module_events) + len(compaction_files),
            "S5_not_supplied_indicative": _not_supplied_count(response),
            "S6_forecast_mismatches": {},
        }
    for delivery in sorted((run / "deliveries").glob("*")) if (run / "deliveries").is_dir() else []:
        mismatches = _s6_mismatches(delivery)
        if mismatches:
            result.setdefault("CP-2G", _empty_module_counts())
            result["CP-2G"]["S6_forecast_mismatches"] = mismatches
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
