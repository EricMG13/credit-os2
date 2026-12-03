"""A repeated JSON key in the forecast inputs block is refused with or without forecast_lines."""

import json

import pytest

from deploy_workflow.owners.cpos_forecast import coverage_periods, model_files

BASE = {
    "revenue": "1000", "ebitda": "300", "interest": "36", "taxes": "20", "wc": "10",
    "capex": "40", "fcf": "194", "debt": "600", "cash": "100", "undrawn": "50",
}  # fmt: skip
PATHS = {
    "revenue_growth": ["0.05", "0.04", "0.03"],
    "ebitda_margin": ["0.30", "0.31", "0.32"],
    "capex_pct_revenue": ["0.04"] * 3,
    "tax_wc_pct_revenue": ["0.10"] * 3,
    "interest_rate": ["0.06"] * 3,
    "dividends": ["20"] * 3,
    "debt_repayment": ["50"] * 3,
}
CP1 = (" ".join(BASE.values()) + " 0.20 0.50 0.10").encode()


def _block(shock_text: str) -> bytes:
    inputs = {
        "schema_version": "cpos-forecast-inputs/1",
        "base": {k: {"amount": v, "reason": None} for k, v in BASE.items()},
        "base_drivers": {
            n: {
                "values": v,
                "category": "Analyst Interpretation",
                "rationale": "S.",
                "limitation": None,
            }
            for n, v in PATHS.items()
        },
        "downside_shock": "SHOCK",
        "years": [
            {"year": 2025 + i, "start": f"{2025 + i}-04-01", "end": f"{2026 + i}-03-31"}
            for i in range(3)
        ],
        "scope_limits": ["Synthetic."],
    }
    text = json.dumps(inputs).replace('"SHOCK"', shock_text)
    return f"### Forecast inputs (machine-readable)\n\n```json\n{text}\n```\n".encode()


@pytest.mark.parametrize("first, second", [("0.20", "0.50"), ("0.50", "0.20")])
def test_repeated_key_without_forecast_lines_is_refused(first: str, second: str) -> None:
    shock = f'{{"ebitda_decline":"{first}","ebitda_decline":"{second}","rate_increase":"0.10"}}'
    with pytest.raises(ValueError, match="must not repeat a JSON key"):
        model_files(CP1, _block(shock))


def test_same_block_without_the_repeat_is_accepted() -> None:
    shock = '{"ebitda_decline":"0.20","rate_increase":"0.10"}'
    files = model_files(CP1, _block(shock))
    assert "forecast_exact.json" in files


def _years_block(years_text: str) -> str:
    return f"### Forecast inputs (machine-readable)\n\n```json\n{years_text}\n```\n"


def test_coverage_periods_repeated_key_is_unreadable() -> None:
    text = _years_block(
        '{"years":[{"year":2025},{"year":2026}],"years":[{"year":2030},{"year":2031}]}'
    )
    assert coverage_periods(text) == ()


def test_coverage_periods_clean_block_reads_the_stated_years() -> None:
    text = _years_block('{"years":[{"year":2025},{"year":2026}]}')
    assert coverage_periods(text) == ("FY2025E", "FY2026E")
