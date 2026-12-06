import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from test_coverage_statements_answer_key import _tdg_text
from test_live_builder import LOCAL

from deploy_workflow.inbox.layout import Layout
from react_frontend.coverage_engine import http_routes, live_builder, statements
from react_frontend.coverage_engine.authz import CoverageAuthorizer
from react_frontend.coverage_engine.service import CoverageService
from react_frontend.coverage_engine.snapshot_store import SnapshotKey, SnapshotRing

FY24, REV, FCF = "FY:2024-Q3", "revenue", "free_cash_flow"
LEV, MARGIN = "net_debt_to_ebitda", "ebitda_margin"


def _service(rows, store=None, **extra) -> CoverageService:
    return CoverageService(
        ring=SnapshotRing(),
        authorizer=CoverageAuthorizer(store),
        watchlist_store=store,
        key_builder=lambda _: SnapshotKey("lib", None, 0, 0, "", (), "", "", ""),
        universe_builder=lambda _: dict(universe=rows, **extra),
    )


def _points(periods, amounts, unit) -> list:
    return [{"period": p, "value": v, "unit": unit} for p, v in zip(periods, amounts, strict=True)]


@pytest.mark.parametrize("clip", ["clip", "clipOutliers"])
def test_clipping_separates_metrics_and_currencies(clip: str) -> None:
    years = [f"FY:{y}-Q4" for y in range(2023, 2027)]
    usd = {
        REV: _points(years, [1000, 1100, 1200, 1300], "USD millions"),
        MARGIN: _points(years, [20, None, None, None], "%"),
    }
    eur = {REV: _points(years[:1], [25], "EUR millions")}
    svc = _service([{"key": "a", "series": usd}, {"key": "b", "series": eur}])
    request = {"entities": ["a"], "periods": years, clip: True}
    both = svc.series(LOCAL, dict(request, metrics=[REV, MARGIN]))["data"]["series"]
    (alone,) = svc.series(LOCAL, dict(request, metrics=[MARGIN]))["data"]["series"]
    assert both[1]["displayValues"] == alone["displayValues"] == ["20", None, None, None]
    first, second = svc.series(LOCAL, dict(request, entities=["a", "b"], metrics=[REV]))["data"][
        "series"
    ]
    assert first["displayValues"] == ["1015", "1100", "1200", "1285"]
    assert second["displayValues"] == ["25", None, None, None]


def test_selected_issuers_keep_full_cohort_periods() -> None:
    recent = ["FY:2025-Q4", "FY:2026-Q4"]
    rows = [{"key": k, "series": {LEV: _points(recent, [3, 3], "x")}} for k in "abcde"]
    for row in rows[2:]:
        row["series"][LEV] += _points([FY24], [4], "x")
    svc = _service(rows)
    request = {"entities": ["a", "b"], "metrics": [LEV], "periodKind": "FY"}
    data = svc.series(LOCAL, request)["data"]
    assert data["periods"] == [FY24, *recent]
    assert svc.series(LOCAL, dict(request, periods=recent))["data"]["periods"] == recent


@pytest.fixture
def financials() -> dict:
    data = statements.extract_statements(
        issuer_key="tdg", run_folder="tdg-report", run_as_of="2024-09-30", markdown=_tdg_text()
    )
    return live_builder._financials(data)


def test_fcf_joins_comparable_money_cohort(financials: dict) -> None:
    svc = _service([{"key": k, "ratios": financials["ratios"]} for k in "abc"])
    stats = svc.query(LOCAL, {"periodKey": FY24, "cohortMetric": FCF})["data"]["cohortStats"]
    assert stats is not None and (stats["count"], stats["median"]) == (3, "1880")
    cells = financials["ratios"][FY24]
    assert cells[FCF]["cohort_key"] == cells[REV]["cohort_key"]


@pytest.mark.parametrize("mode", ["raw", "indexed_100"])
def test_series_trace_preserves_written_statement_and_source(financials: dict, mode: str) -> None:
    svc = _service([{"key": "tdg", "cp1": financials}])
    request = {"entities": ["tdg"], "metrics": [REV], "transform": mode, "periods": [FY24]}
    reply = svc.series(LOCAL, request)
    (line,) = reply["data"]["series"]
    assert line["rawValues"] == ["7940"]
    trace = svc.trace(LOCAL, line["traceId"], requested_revision=reply["snapshotRevision"])
    assert trace is not None
    operand = trace["data"]["operands"][0]
    expected = {
        "written_heading": "NET SALES",
        "statement_kind": "T4.4",
        "physical_line": 71,
        "source": "TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, page 121",
        "basis": "Reported; Tier 1",
    }
    assert {key: operand.get(key) for key in expected} == expected


def test_oversize_explicit_periods_rejected_before_filtering() -> None:
    svc = _service([])
    payload = {"periodKind": "FY", "periods": [f"FY:{y}-Q4" for y in range(1980, 2021)]}
    with pytest.raises(ValueError, match="at most 40 periods"):
        svc.series(LOCAL, payload)
    handler = SimpleNamespace(command="POST", sized_body=lambda _: json.dumps(payload).encode())
    response = http_routes.reply(handler, urlsplit(http_routes.SERIES_PATH), svc, LOCAL)
    assert response is not None and response.status == 400


@pytest.mark.parametrize("state", ["published", "withheld", "absent"])
def test_cp1_forecast_projects_published_measures(tmp_path: Path, state: str) -> None:
    layout = Layout(tmp_path)
    relative = "latest/deliveries/" + "0" * 64 + "/forecast_exact.json"
    run = {"folder": "latest", "evidence": {"downloads": [{"href": f"../runs/{relative}"}]}}
    if state != "absent":
        metrics = [REV, "fcf", "net_leverage", "ebitda", MARGIN]
        values = ["1050", "132", "4.125", "210", "20"]
        year = {k: {"amount": v} for k, v in zip(metrics, values, strict=True)}
        year["planning_end"] = "2027-09-30"
        model = {"scale": 1, "units": "USD millions", "outputs": {"REFERENCE": {"years": [year]}}}
        raw = json.dumps(model).encode()
        file = layout.runs / relative
        file.parent.mkdir(parents=True)
        file.write_bytes(raw)
        (file.parent / "delivery.json").write_text(
            json.dumps({"files": {file.name: sha256(raw).hexdigest()}})
        )
    if state == "withheld":
        run["forecastWithheld"] = "Forecast scale unavailable"
    model_entry = {"runFolder": "latest", "source": "CP-1"}
    eligible = statements.check_forecast_eligibility(run_record=run, models=[model_entry])
    row = {"key": "acme", "cp1": {"series": {}}, "completeness": {"forecast": eligible.eligible}}
    live_builder._forecast_series(layout, run, row)
    request = {"entities": ["acme"], "metrics": [REV, FCF, LEV, "ebitda", MARGIN]}
    lines = _service([row]).series(LOCAL, dict(request, includeForecast=True))["data"]["series"]
    expected = [["1050"], ["132"], ["4.125"], ["210"], ["20"]]
    assert [line["rawValues"] for line in lines] == (expected if state == "published" else [[]] * 5)
