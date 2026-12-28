"""F-ORC-034, the unit of a forecast block. T-ORC-034-E08 (D-ORC-016): the synthetic CP-1
answer shrunk tenfold, its statements in USD thousands, with a layer-1 block over those cells,
run through the real acceptance checker and the real delivery."""

import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest
from test_cpos_launch import answer, context_file, issuer_folder, legacy_forecast_block

from deploy_workflow import library_index, update_library
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import HandoffTask, run_handoffs

# The helper's rows -> the same issuer a tenth the size (`old>new`, one a line, `~` a new row);
# each must be found exactly once.
_SWAPS = """
| FY2026 | 500 |>| FY2026 | 50 |
| FY2028 | 1,250 |>| FY2028 | 125 |
| FY2023 | 300 | 450 |>| FY2023 | 30 | 45 |
| FY2024 | 275 | 400 |>| FY2024 | 27.5 | 40 |
| FY2023 | 1500 | 300 | 1200 |>| FY2023 | 150 | 30 | 120 |
| FY2024 | 1400 | 275 | 1125 |>| FY2024 | 140 | 27.5 | 112.5 |
| EBITDA (Reported) | 400 | 500 | USD millions |>\
| Revenue | 210000 | 225000 | USD thousands | Synthetic. | annual.txt |~\
| EBITDA (Reported) | 40000 | 50000 | USD thousands |
| Cash Interest Paid | 125 | 125 | USD millions |>\
| Cash Taxes Paid | 4500 | 6000 | USD thousands | Synthetic. | annual.txt |~\
| Change in Working Capital | 2000 | (4000) | USD thousands | Synthetic. | annual.txt |~\
| Capital Expenditures | (8000) | (9000) | USD thousands | Synthetic. | annual.txt |~\
| Cash Interest Paid | 12500 | 12500 | USD thousands |
| Total Debt | 1500 | 1400 | USD millions |>| Total Debt | 150000 | 140000 | USD thousands |
| Cash & Equivalents | 300 | 275 | USD millions |>\
| Cash & Equivalents | 30000 | 27500 | USD thousands |
| Total debt / EBITDA | n / d | 1500 | annual.txt | 400 |>\
| Total debt / EBITDA | n / d | 150 | annual.txt | 40 |
| Total debt / EBITDA | n / d | 1400 | annual.txt | 500 |>\
| Total debt / EBITDA | n / d | 140 | annual.txt | 50 |
| Net debt / EBITDA | n / d | 1200 | annual.txt | 400 |>\
| Net debt / EBITDA | n / d | 120 | annual.txt | 40 |
| Net debt / EBITDA | n / d | 1125 | annual.txt | 500 |>\
| Net debt / EBITDA | n / d | 112.5 | annual.txt | 50 |
| EBITDA / cash interest | n / d | 400 | annual.txt | 125 |>\
| EBITDA / cash interest | n / d | 40 | annual.txt | 12.5 |
| EBITDA / cash interest | n / d | 500 | annual.txt | 125 |>\
| EBITDA / cash interest | n / d | 50 | annual.txt | 12.5 |
| FY2024 | Not supplied: synthetic | Not supplied: synthetic | 1400 |>\
| FY2024 | Not supplied: synthetic | Not supplied: synthetic | 140 |
| FY2023 | 2,100 | 410 |>| FY2023 | 210 | 41 |
| FY2024 | 2,250 | Not supplied>| FY2024 | 225 | Not supplied
| Senior secured term loan | 1 | Yes | 1,200 |>| Senior secured term loan | 1 | Yes | 120 |
| Senior notes | 2 | No | 800 |>| Senior notes | 2 | No | 80 |
| Reported EBITDA | 410 |>| Reported EBITDA | 41 |
| Restructuring add-back | 30 |>| Restructuring add-back | 3 |
| Disposal | -10 |>| Disposal | -1 |
| Issuer-adjusted EBITDA | 430 |>| Issuer-adjusted EBITDA | 43 |
"""
# Coverage rows, "metric period amount" (spaces in a metric written as `_`).
_COVERAGE = """revenue FY2023 210;EBITDA_reported FY2023 40;EBITDA_adjusted FY2023 41;
capex FY2023 8;FCF FY2023 17;working_capital FY2023 2;total_debt FY2023 150;
net_debt FY2023 120;cash FY2023 30;undrawn_committed_facilities FY2023 45;
revenue FY2024 225;EBITDA_reported FY2024 50;capex FY2024 9;FCF FY2024 18.5;
working_capital FY2024 -4;total_debt FY2024 140;net_debt FY2024 112.5;cash FY2024 27.5;
undrawn_committed_facilities FY2024 40"""
_OPERANDS = {
    "revenue": ("225000", "Revenue"),
    "ebitda": ("50000", "EBITDA (Reported)"),
    "interest": ("12500", "Cash Interest Paid"),
    "taxes": ("6000", "Cash Taxes Paid"),
    "wc": ("4000", "Change in Working Capital"),
    "capex": ("9000", "Capital Expenditures"),
    "debt": ("140000", "Total Debt"),
    "cash": ("27500", "Cash & Equivalents"),
}
_RATIOS = {
    "revenue_growth": "0.0714",
    "ebitda_margin": "0.2222",
    "capex_pct_revenue": "0.04",
    "tax_wc_pct_revenue": "0.0444",
    "interest_rate": "0.0893",
    "dividends": "0",
    "debt_repayment": "0",
}


def _thousands_cp1(context: dict, routes: list, unit: dict) -> str:
    text = answer(context, routes)
    for line in _SWAPS.strip().splitlines():
        old, new = line.replace("~", "\n").split(">")
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    amounts = {}
    for entry in _COVERAGE.replace("\n", "").split(";"):
        metric, period, amount = entry.split()
        amounts[metric.replace("_", " "), period] = amount
    lines = text.split("\n")
    for at, line in enumerate(lines):
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[3] == "US$m" and (cells[0], cells[1]) in amounts:
            cells[2] = amounts.pop((cells[0], cells[1]))
            lines[at] = "| " + " | ".join(cells) + " |"
    assert not amounts, amounts
    base = {
        key: {"amount": amount, "reason": None, "row": row, "period": "FY2024"}
        for key, (amount, row) in _OPERANDS.items()
    }
    base |= {key: {"amount": None, "reason": "Not stated."} for key in ("fcf", "undrawn")}
    drivers = {
        name: {
            "values": [value] * 3,
            "category": "Analyst Interpretation",
            "rationale": "Synthetic.",
            "limitation": None,
        }
        for name, value in _RATIOS.items()
    }
    years = [
        {"year": y, "start": f"{y - 1}-10-01", "end": f"{y}-09-30"} for y in (2025, 2026, 2027)
    ]
    block = legacy_forecast_block(
        base=base, base_drivers=drivers, downside_shock=None, years=years, **unit
    )
    return "\n".join(lines).replace("## Calculations", f"{block}\n## Calculations", 1)


def _delivered(
    tmp_path: Path, unit: dict, monkeypatch: pytest.MonkeyPatch, run: Path | None = None
) -> tuple[Path, dict]:
    """``run``: one folder both prepared and delivered into, as the service's runs are."""
    if not unit:
        pin = f"{cpos_launch.LAYER1_FORECAST_CHECK_PIN}. "
        legacy_block = cpos_launch.LAYER1_FORECAST_BLOCK.removeprefix(pin)
        monkeypatch.setattr(cpos_launch, "LAYER1_FORECAST_BLOCK", legacy_block)
    prepared = cpos_launch.prepare(
        context_file(tmp_path, "covenant_refinancing"),
        issuer_folder(tmp_path),
        run or tmp_path / "prepared",
        config="sol-medium",
        cap="15",
        modules=("CP-1", "CP-MODEL"),
        prior="none",
    )
    plan = json.loads(prepared.manifest.read_text())
    plan.update(execution="synthetic", provider_cap_usd="0")
    manifest = prepared.directory / "synthetic.json"
    manifest.write_text(json.dumps(plan))
    routes = list(prepared.layout.routes)

    def execute(task: HandoffTask) -> bytes:
        context = {
            "module_id": task.module_id,
            "sources": {k: hashlib.sha256(v).hexdigest() for k, v in task.sources.items()},
            "handoffs": {
                k: {"sha256": hashlib.sha256(v).hexdigest()} for k, v in task.handoffs.items()
            },
        }
        if task.module_id != "CP-1":
            return answer(context, routes).encode()
        assert cpos_launch.LAYER1_FORECAST_BLOCK.encode() in task.instructions
        return _thousands_cp1(context, routes, unit).encode()

    out = run or tmp_path / "out"
    delivery = run_handoffs(
        manifest, out, execute=execute, check=cpos_launch.checker(prepared.layout), events=out
    )
    (completed,) = out.glob("completed-*.json")
    return delivery.parent, json.loads(completed.read_text())


def _assert_published_in_millions(folder: Path) -> None:
    exact = json.loads((folder / "forecast_exact.json").read_text())
    base = exact["base"]["revenue"]["amount"]
    first = exact["outputs"]["REFERENCE"]["years"][0]["revenue"]["amount"]
    assert (exact.get("units"), base) == ("USD millions", "225"), (exact.get("units"), base, first)
    assert Decimal(first) == Decimal("241.065")


def test_defect_a_layer1_block_without_scale_over_thousands_is_not_published_unscaled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, completion = _delivered(tmp_path, {}, monkeypatch)
    if completion["cp_forecast_published"]:
        _assert_published_in_millions(folder)
        return
    assert "scale" in completion["forecast_failure"]
    assert not (folder / "forecast_exact.json").exists()


def test_the_same_block_with_its_scale_is_published_in_millions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, completion = _delivered(tmp_path, {"scale": 1000, "currency": "USD"}, monkeypatch)
    assert completion["cp_forecast_published"] is True, completion["forecast_failure"]
    _assert_published_in_millions(folder)


@pytest.mark.parametrize("unit", [{}, {"scale": 1000, "currency": "USD"}], ids=["none", "stated"])
def test_the_library_run_states_why_its_model_was_withheld(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unit: dict
) -> None:
    """D-ORC-016: the Forecast page can name the missing scale only if the published run carries
    the reason the completion record states; a run whose model was published carries none."""
    monkeypatch.setattr(library_index, "ANSWERED", library_index.ANSWERED | {"synthetic"})
    engine = tmp_path / "engine"
    (engine / "runs").mkdir(parents=True)
    _, completion = _delivered(tmp_path, unit, monkeypatch, engine / "runs" / "20250401-090000-01")
    assert update_library.update_library(engine, write_legacy_data_js=True).excluded == []
    data = (engine / "library" / "data.js").read_text(encoding="utf-8")
    payload = data.removeprefix("window.CREDIT_OS_DATA=").rstrip().removesuffix(";")
    (run,) = json.loads(payload)["workspace"]["runs"].values()
    if unit:
        assert "forecastWithheld" not in run
    else:
        assert "scale" in completion["forecast_failure"]
        assert run["forecastWithheld"] == completion["forecast_failure"]
