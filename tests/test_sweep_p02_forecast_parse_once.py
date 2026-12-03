"""O-01 (sweep P02): `model_files` parses CP-1's tables once, not once per base operand."""

import json

import test_cpos_periods as tp

from deploy_workflow.owners import cpos_forecast

CP1 = ("## Findings\n\n" + tp.CP1).encode()
HAND = tp.named_block(
    years=[
        {"year": 2025 + i, "start": f"{2025 + i}-01-01", "end": f"{2025 + i}-12-31"}
        for i in range(3)
    ]
).encode()


def test_model_files_parses_cp1_tables_a_bounded_number_of_times(monkeypatch):
    calls = []
    real = cpos_forecast._tables

    def counting(text):
        calls.append(len(text))
        return real(text)

    passes = []
    real_passages = cpos_forecast.reader_passages

    def counting_passages(text, *args, **kwargs):
        passes.append(text)
        return real_passages(text, *args, **kwargs)

    monkeypatch.setattr(cpos_forecast, "_tables", counting)
    monkeypatch.setattr(cpos_forecast, "reader_passages", counting_passages)
    files = cpos_forecast.model_files(CP1, HAND, history=True)
    # Hand count of the parses the path owes: one, in `model_files`, shared by `parse`'s base check
    # (every operand's layer-1 and unit check) and the history. This fixture has no T4.18 and a
    # block that states no facilities, so `_t418_rows` is not on the path. Before the fix: one per
    # named operand per helper (10 `_tables` calls), plus one more for the history.
    assert len(calls) <= 1, calls
    assert len(passes) <= 1  # `reader_passages` runs once per `_tables` parse, whoever calls it
    # Behaviour kept: the base amounts are the FY2024 cells of the fixture's CP-1 tables
    # (Net sales 1,000; Adjusted EBITDA 300; interest (36); capex (40); working capital (10)).
    base = json.loads(files["forecast_exact.json"])["base"]
    assert {k: base[k]["amount"] for k in ("revenue", "ebitda", "interest", "capex")} == {
        "revenue": "1000",
        "ebitda": "300",
        "interest": "36",
        "capex": "40",
    }


def test_public_parse_takes_no_shared_tables_argument():
    import inspect

    # L1: the parse-once entry is private; the public `parse` keeps its parent signature, so a
    # caller cannot hand it tables read from another text than the one the other checks read.
    assert "tables" not in inspect.signature(cpos_forecast.parse).parameters


def test_model_files_history_publishes_the_cp1_cells():
    history = json.loads(cpos_forecast.model_files(CP1, HAND, history=True)["calculation.json"])[
        "history"
    ]
    by_id = {c["id"]: c["values"] for c in history["columns"]}
    # Hand-read from the fixture's CP-1 tables: FY2024 Net sales 1,000, Adjusted EBITDA 300,
    # debt 600 less cash 100 = net debt 500, cash 100 + undrawn 50 = liquidity 150;
    # 9M 2025 Net sales 780; FY2023 Adjusted EBITDA 276.
    assert by_id["FY2024"]["revenue"]["amount"] == "1000"
    assert by_id["FY2024"]["ebitda"]["amount"] == "300"
    assert by_id["FY2024"]["net_debt"]["amount"] == "500"
    assert by_id["FY2024"]["liquidity"]["amount"] == "150"
    assert by_id["YTD"]["revenue"]["amount"] == "780"
    assert by_id["FY2023"]["ebitda"]["amount"] == "276"
