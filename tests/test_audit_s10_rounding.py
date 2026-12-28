"""S10.3: E-DL-04, migrated to the payload. The HTML report draws no Excel number, so the
workbook's 15-significant-digit rounding, its number formats, alignment and row heights have no
payload counterpart (reported in the slice report). What carries over: every figure, rounded in the
workbook or not, is held as the exact text the module wrote (a computed one is never rounded in
the payload), a computed figure is kind `computed` and a copied one `copied`, and the register
(`sources.register`) keeps the exact text. The hand-rounded 15-digit values stay as the answer
key: rounding the exact text half-even to 15 significant digits must give them, and the payload
text must differ from them where it is longer. Expected values are written by hand in this file
from the inputs, never from the delivery code."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import ROUND_HALF_EVEN, Decimal

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod

# (exact text written by the model, the hand-rounded 15 significant digits)
HISTORY = {
    "total_leverage": ("8.333333333333333333333333333333333333", 8.33333333333333),
    "net_leverage": ("0.1234567890123455", 0.123456789012346),  # a tie, the 15th digit odd: up
    "coverage": ("0.1234567890123445", 0.123456789012344),  # a tie, the 15th digit even: stays
    "closing_debt": ("487.5", 487.5),  # a number today: unchanged
}
# The ruling: a rounded cell takes the format with the most decimals among the same row's other
# number cells (written by hand from the earlier periods below); the Financials block brackets it.
EARLIER = {  # FY2023 and FY2024 values of each row, plain numbers whose formats the row offers
    "total_leverage": ("7.5", "7.25"),  # 0.0 and 0.00: the row takes 0.00
    "net_leverage": ("6.5", "6.5"),  # 0.0 only
    "coverage": ("2.125", "2"),  # 0.000 and 0: the row takes 0.000
    "closing_debt": ("480.25", "480.25"),
    "fcf_to_debt": ("0.24", "0.24"),
}
NEGATIVE_ZERO = "-0.0000000000000000"  # 16 decimals of zero: text, never a number
THOUSANDS = ("1,234,567,890,123,456.789", 1234567890123460)  # 19 digits, 15 kept
PERCENT = ("0.08333333333333333333333333333333333333", 0.0833333333333333)


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    built = cs.build_case(tmp_path_factory.mktemp("rounding"), cs.CASES["full"])
    shot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    values = {k: {"amount": text, "reason": None} for k, (text, _) in HISTORY.items()}
    values["fcf_to_debt"] = {"amount": PERCENT[0], "reason": None}
    values["interest"] = {"amount": NEGATIVE_ZERO, "reason": None}
    values["ebitda"] = {"amount": THOUSANDS[0], "reason": None}
    earlier = [
        {
            key: {"amount": pair[i], "reason": None}
            for key, pair in EARLIER.items()
            if key != "fcf_to_debt" or i == 0
        }
        for i in (0, 1)
    ]
    exact = json.dumps(
        {
            "schema_version": "cpos-forecast-exact/1",
            "consumed": {"CP-1.md": shot.handoff_sha256["CP-1"]},
            "scale": 1000,
            "units": "USD millions",
            "outputs": {},
        }
    ).encode()
    calculation = {
        "schema_version": "cpos-model/1",
        "forecast_exact_file": "forecast_exact.json",
        "forecast_exact_sha256": cs.sha256(exact),
        "history": {
            "schema_version": "cpos-history/1",
            "columns": [
                {
                    "id": f"FY{2023 + i}",
                    "label": f"FY{2023 + i}",
                    "kind": "FY",
                    "reason": None,
                    "start": f"{2023 + i}-01-01",
                    "end": f"{2023 + i}-12-31",
                    "values": earlier[i],
                }
                for i in (0, 1)
            ]
            + [
                {
                    "id": "FY2025",
                    "label": "FY2025",
                    "kind": "FY",
                    "reason": None,
                    "start": "2025-01-01",
                    "end": "2025-12-31",
                    "values": values,
                }
            ],
        },
    }
    files = {"forecast_exact.json": exact, "calculation.json": json.dumps(calculation).encode()}
    shot = replace(
        shot,
        model_files=files,
        source_sha256=shot.source_sha256 | {f"model:{n}": cs.sha256(r) for n, r in files.items()},
    )
    return payload_mod.build_payload(shot)


def _cells(payload, text):
    return [
        cell
        for section in payload["model"]["sections"]
        for row in section["rows"]
        for cell in row["cells"].values()
        if cell["value"] == text
    ]


def _register(payload, text):
    return [
        r
        for r in payload["sources"]["register"]
        if r["sheet"] == "Model" and r["section"] == "calculation.json" and r["written"] == text
    ]


def _at(payload, text):
    (row,) = _register(payload, text)
    (cell,) = _cells(payload, text)
    return row, cell, payload["sources"]["traceById"][cell["traceId"]]


def _round15(text):
    exact = Decimal(text.replace(",", ""))
    exponent = exact.adjusted() - 14
    return exact.quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_EVEN)


@pytest.mark.parametrize("key", ["total_leverage", "net_leverage", "coverage", "closing_debt"])
def test_a_computed_ratio_keeps_its_exact_text_and_rounds_to_the_hand_written_15_digits(case, key):
    text, wanted = HISTORY[key]
    row, cell, entry = _at(case, text)
    assert cell["display"] == text
    assert row["written"] == text  # the register keeps the exact text
    assert _round15(text) == Decimal(str(wanted))
    assert entry["kind"] == ("copied" if key == "closing_debt" else "computed")


@pytest.mark.parametrize("key", ["total_leverage", "net_leverage", "coverage"])
def test_a_rounded_cell_is_kind_computed_on_sources(case, key):
    row, _, _ = _at(case, HISTORY[key][0])
    assert row["kind"] == "computed"


def test_a_rounded_percentage_keeps_the_exact_text_and_is_computed(case):
    row, cell, entry = _at(case, PERCENT[0])
    assert row["kind"] == entry["kind"] == "computed"
    assert _round15(PERCENT[0]) == Decimal(str(PERCENT[1]))
    assert cell["display"] == PERCENT[0]


def test_a_copied_figure_beyond_15_digits_stays_exact_text(case):
    text = "298.12345678901234567"
    (row,) = [
        r for r in case["sources"]["register"] if r["written"] == text and r["sheet"] == "Model"
    ]
    (cell,) = _cells(case, text)
    assert (cell["display"], row["kind"]) == (text, "copied")
    assert case["sources"]["traceById"][cell["traceId"]]["kind"] == "copied"


def test_a_rounded_cell_with_no_other_number_in_its_row_keeps_the_written_thousands_text(case):
    row = _register(case, THOUSANDS[0])
    assert [r["kind"] for r in row] == ["computed"]
    assert _round15(THOUSANDS[0]) == Decimal(THOUSANDS[1])


def test_a_negative_zero_stays_exact_text(case):
    row, cell, entry = _at(case, NEGATIVE_ZERO)
    assert (cell["display"], row["kind"], entry["written"]) == (
        NEGATIVE_ZERO,
        "copied",
        NEGATIVE_ZERO,
    )
