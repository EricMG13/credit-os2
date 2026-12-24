"""Publish one synthetic, disk-backed Forecast and Credit Snapshot fixture over loopback."""

from __future__ import annotations

import argparse
import json
import os
import signal
from contextlib import closing, suppress
from dataclasses import replace
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, localcontext
from itertools import combinations
from pathlib import Path
from types import FrameType

from deploy_workflow import handoff_contract, library_index, method_specs, update_library
from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.owners import cp2g, cpos_forecast
from deploy_workflow.valuation_engine.dtos import ForecastRunwayDto
from react_frontend import make_server
from tests import credit_snapshot_case as snapshot_case
from tests import library_fixtures as fixtures
from tests.test_ae7_forecast_trough_bigint_answer_key import STRESSED_CAPEX, _dated_runway

D = Decimal
YEARS = (2027, 2028, 2029)
BASE = {
    "revenue": ("Revenue", "100.0001"),
    "ebitda": ("EBITDA (Reported)", "20"),
    "interest": ("Cash Interest Paid", "5"),
    "taxes": ("Income taxes paid", "6"),
    "wc": ("Change in working capital", "4"),
    "capex": ("Capital expenditures", "10"),
    "fcf": ("Free cash flow", "-5"),
    "debt": ("Total Debt", "100"),
    "cash": ("Closing Cash", "120"),
    "undrawn": ("Undrawn revolver", "50"),
}
DRIVERS = {
    "revenue_growth": "0.1001",
    "ebitda_margin": "0.20",
    "capex_pct_revenue": "0.10",
    "tax_wc_pct_revenue": "0.10",
    "interest_rate": "0.05",
    "dividends": "0",
    "debt_repayment": "0",
}
PERTURBATION = {"revenue_growth": "0.02", "ebitda_margin": "-0.01", "capex_pct_revenue": "0.01"}
LABELS = ("Revenue", "EBITDA", "Cash taxes and working capital", "Capex", "Cash proxy")
MATURITY = "2027-09-15"


def _prepare(paths: tuple[Path, ...]) -> None:
    for left, right in combinations(paths, 2):
        if left.is_relative_to(right) or right.is_relative_to(left):
            raise ValueError("Forecast proof requires four separate directories")
    for folder in paths:
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            raise ValueError("Forecast proof requires empty directories")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)


def _table(keys: tuple[str, ...]) -> str:
    header = "| Line item | FY2026 | Unit | Basis | Source |\n| --- | --- | --- | --- | --- |"
    rows = []
    for key in keys:
        label, value = BASE[key]
        written = f"-{value}" if key == "wc" else value
        rows.append(f"| {label} | {written} | USD millions | Synthetic | Forecast proof |")
    return "\n".join((header, *rows))


def _cp1(block: str) -> bytes:
    return (
        "## Request\n\nSynthetic Northbridge Holdings plc FY2026 in USD millions.\n\n"
        "## Findings\n\n"
        f"### T4.4 Income statement\n\n{_table(('revenue', 'ebitda'))}\n\n"
        f"### T4.5 Cash flow statement\n\n"
        f"{_table(('interest', 'taxes', 'wc', 'capex', 'fcf', 'cash'))}\n\n"
        f"### T4.6 Balance sheet\n\n{_table(('debt', 'undrawn'))}\n\n"
        "### Period dates\n\n| Period | Start | End |\n| --- | --- | --- |\n"
        "| FY2026 | 2026-01-01 | 2026-12-31 |\n\n"
        f"{block}\n## Sources\n\n- Synthetic Forecast proof.\n"
    ).encode()


def _forecast_block() -> str:
    inputs = {
        "schema_version": "cpos-forecast-inputs/1",
        "currency": "USD",
        "scale": 1,
        "base": {
            key: {"row": row, "period": "FY2026", "amount": amount, "reason": None}
            for key, (row, amount) in BASE.items()
        },
        "base_drivers": {
            key: {
                "values": [value] * len(YEARS),
                "category": "Analyst Interpretation",
                "rationale": "Constant synthetic forecast assumptions.",
                "limitation": None,
            }
            for key, value in DRIVERS.items()
        },
        "downside_shock": None,
        "years": [
            {"year": year, "start": f"{year}-01-01", "end": f"{year}-12-31"} for year in YEARS
        ],
        "scope_limits": [],
    }
    return f"### Forecast inputs (machine-readable)\n\n```json\n{json.dumps(inputs)}\n```\n"


def _receipt_files(cp1: bytes, cp2g_bytes: bytes) -> tuple[dict[str, bytes], list[str]]:
    files = cpos_forecast.model_files(cp1, cp2g_bytes, history=True)
    forecast = json.loads(files["forecast_exact.json"])
    calculation = json.loads(files["calculation.json"])
    # The synthetic comparison has an empty grid limits list. Retain the engine's notices
    # in the sealed receipt scope and update the linked digest without altering computed cells.
    qualifications = [*forecast["scope_limits"], *calculation["history"]["limits"]]
    forecast["scope_limits"] = []
    calculation["history"]["limits"] = []
    exact = json.dumps(forecast).encode()
    calculation["forecast_exact_sha256"] = fixtures.sha(exact)
    files["forecast_exact.json"] = exact
    files["calculation.json"] = json.dumps(calculation).encode()
    return files, qualifications


def _reseal(run: Path, prefix: str, changes: dict[str, object]) -> str:
    (old,) = run.glob(f"{prefix}-*.json")
    record = library_index.json_object(old.read_bytes(), old.name)
    raw = json.dumps({**record, **changes}).encode()
    digest = fixtures.sha(raw)
    old.unlink()
    fixtures.put(run / f"{prefix}-{digest}.json", raw)
    return digest


def _pin_requests(run: Path, handoffs: dict[str, str]) -> dict[str, object]:
    """The Library requires fingerprinted requests beside each Snapshot fixture response."""
    _, workflow, identity = library_index.workflow_run(run)
    pins = {}
    instructions = {}
    for module, answer in handoffs.items():
        method = method_specs.method_text(module, identity["pathway"], reduced=True)
        sent = f"{method_specs.METHOD_MARK}{method}\n"
        inputs = {"run": identity, "module_id": module, "instructions": sent}
        prefix = f"requests/{module}/{handoff_contract.request_fingerprint(inputs)}/1"
        path = f"{prefix}.response.md"
        pins[module] = {"path": path, "sha256": fixtures.put(run / path, answer.encode())}
        request = {**inputs, "attempt": 1, "feedback": []}
        fixtures.put(run / f"{prefix}.request.json", json.dumps(request).encode())
        relative = f"instructions/{module}.md"
        digest = fixtures.put(run / relative, sent.encode())
        instructions[module] = {"path": relative, "sha256": digest}
    workflow["instructions"] = instructions
    workflow_sha = fixtures.put(run / "workflow.json", json.dumps(workflow).encode())
    return {
        "delivery_manifest_sha256": _reseal(run, "delivery", {"handoffs": pins}),
        "modules": {module: pin["path"] for module, pin in pins.items()},
        "workflow_sha256": workflow_sha,
    }


def _seed_run(layout: Layout) -> str:
    block = _forecast_block()
    cp1 = _cp1(block)
    handoff = f"## Findings\n\n{block}\n## Sources\n\n- CP-1 synthetic FY2026.\n".encode()
    full = snapshot_case.CASES["full"]
    handoffs = full.handoffs.copy()
    for module, raw in (("CP-1", cp1), ("CP-2G", handoff)):
        handoffs[module] = layout.root / "forecast-fixture" / f"{module}.md"
        fixtures.put(handoffs[module], raw)
    case = replace(full, as_of="2026-12-31", handoffs=handoffs)
    built = snapshot_case.build_case(layout.engine, case)
    run = built.folder
    completion = _pin_requests(run, built.handoff_text)
    (delivery,) = (run / "deliveries").iterdir()
    receipt_path = delivery / "delivery.json"
    receipt = library_index.json_object(receipt_path.read_bytes(), "delivery.json")
    generated, qualifications = _receipt_files(cp1, handoff)
    receipt["files"].update(
        {name: fixtures.put(delivery / name, raw) for name, raw in generated.items()}
    )
    receipt.update(
        cp_forecast_published=True,
        scope="Synthetic Forecast browser proof. " + " ".join(qualifications),
        sources={
            "forecast": {
                "path": f"runs/{run.name}/deliveries/{delivery.name}/CP-2G.md",
                "sha256": fixtures.sha(handoff),
            }
        },
    )
    digest = fixtures.put(receipt_path, json.dumps(receipt).encode())
    _reseal(run, "completed", {**completion, "delivery_sha256": digest})
    publication = update_library.update_library(layout.engine)
    if publication.excluded or [item["id"] for item in publication.runs] != [run.name]:
        raise ValueError(f"Forecast fixture publication excluded: {publication.excluded}")
    return run.name


def _display(amount: Decimal, places: int) -> str:
    rounded = amount.quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)
    text = f"{abs(rounded):,.{places}f}"
    return f"({text})" if rounded < 0 else text


def _figures(year_steps: dict[str, str]) -> list[dict[str, object]]:
    """Independent closed-form reference for the constant-rate, fixed-interest fixture."""
    keys = ("revenue_growth", "ebitda_margin", "capex_pct_revenue", "tax_wc_pct_revenue")
    with localcontext(prec=38, rounding=ROUND_HALF_EVEN):
        growth, margin, capex, tax = (D(DRIVERS[k]) + D(year_steps.get(k, "0")) for k in keys)
        interest = D(BASE["debt"][1]) * D(DRIVERS["interest_rate"])
        places = 1 if year_steps else 0
        result: list[dict[str, object]] = []
        for index, year in enumerate(YEARS, 1):
            revenue = D(BASE["revenue"][1]) * (1 + growth) ** index
            ebitda, capex_amount, tax_amount = (revenue * share for share in (margin, capex, tax))
            cash_proxy = ebitda - interest - tax_amount - capex_amount
            values = (revenue, ebitda, tax_amount, capex_amount, cash_proxy)
            result.append(
                {
                    "period": f"FY{year % 100}E",
                    "values": {
                        label: {"exact": format(value, "f"), "display": _display(value, places)}
                        for label, value in zip(LABELS, values, strict=True)
                    },
                }
            )
        return result


def _maturity(runway: ForecastRunwayDto) -> tuple[str | None, str, str, bool]:
    (event,) = (row for row in runway.intraperiod_events if row.event_date == MATURITY)
    return (
        runway.first_breach_date,
        f"{event.draw_amount:.4f}",
        f"{event.projected_available_liquidity:.4f}",
        event.breaches_minimum,
    )


def _python_oracle() -> dict[str, str]:
    written = D("1.2344501")
    independent = written.quantize(D("0.0001"), rounding=ROUND_HALF_EVEN)
    with localcontext(prec=6, rounding=ROUND_HALF_UP):
        actual = cp2g.quantize_4dp(written)
    if actual != independent or str(actual) != "1.2345":
        raise ValueError(f"AE-7 single half-even rounding failed: {actual}")
    baseline = _maturity(_dated_runway("Baseline"))
    stressed = _maturity(_dated_runway("Stressed", STRESSED_CAPEX))
    if baseline != (None, "35.0000", "15.0000", False):
        raise ValueError(f"AE-7 baseline maturity failed: {baseline}")
    if stressed != (MATURITY, "55.0000", "-5.0000", True):
        raise ValueError(f"AE-7 stressed maturity failed: {stressed}")
    return {
        "scope": "python_oracle_only",
        "maturityDate": MATURITY,
        "baselineDraw": baseline[1],
        "stressedDraw": stressed[1],
        "stressedBreach": stressed[2].removeprefix("-"),
        "roundingInput": str(written),
        "rounded4dp": str(actual),
    }


def _tokens(accounts: Path) -> dict[str, str]:
    now = datetime.now(UTC)
    people = {"admin": "Example Admin", "analyst": "Analyst A"}
    with closing(store.open_db(accounts)) as db:
        tokens = {}
        for role, name in people.items():
            account, _ = invites.create_account(
                db, name=name, email=f"{role}@example.org", profile_type=role, now=now
            )
            tokens[role] = sessions.mint_session(db, account.id, now=now)
    return tokens


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def main() -> None:
    """Serve the sealed fixture without starting the scheduler or Signal fetch loops."""
    parser = argparse.ArgumentParser(description=__doc__)
    flags = ("--root", "--accounts-dir", "--host-private-dir", "--shared-catalog-dir")
    for flag in flags:
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    paths = (args.root, args.accounts_dir, args.host_private_dir, args.shared_catalog_dir)
    root, accounts, private, catalog = (p.resolve() for p in paths)
    _prepare((root, accounts, private, catalog))
    for provider in ("OPENAI", "ANTHROPIC", "OPENROUTER", "GEMINI", "GOOGLE", "TAVILY"):
        os.environ.pop(f"{provider}_API_KEY", None)
    for key in ("COPILOT_GITHUB_TOKEN", "COPILOT_USE_GH_LOGIN", "GH_TOKEN", "GITHUB_TOKEN"):
        os.environ.pop(key, None)
    report = {
        "folder": _seed_run(Layout(root)),
        "expectedBaseline": _figures({}),
        "expectedStressed": _figures(PERTURBATION),
        "expectedSnapshot": _figures({"revenue_growth": PERTURBATION["revenue_growth"]}),
        "pythonOracleParity": _python_oracle(),
        "tokens": _tokens(accounts),
    }
    with (
        make_server(
            root,
            web=args.web,
            port=args.port,
            environ={},
            sign_in=True,
            accounts_dir=accounts,
            host_private_dir=private,
            shared_catalog_dir=catalog,
        ) as server,
        suppress(KeyboardInterrupt),
    ):
        signal.signal(signal.SIGTERM, _interrupt)
        endpoint = f"http://127.0.0.1:{server.server_address[1]}/"
        print(json.dumps({"endpoint": endpoint, **report}), flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
