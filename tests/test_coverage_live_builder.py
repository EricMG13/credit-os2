import json
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from test_coverage_statements_answer_key import _tdg_text
from test_live_builder import LOCAL

from deploy_workflow.inbox.layout import Layout
from react_frontend import market
from react_frontend.coverage_engine import http_routes, live_builder, statements
from react_frontend.coverage_engine.authz import CoverageAuthorizer, Principal
from react_frontend.coverage_engine.service import CoverageService
from react_frontend.coverage_engine.snapshot_store import SnapshotKey, SnapshotRing

FY24, REV, FCF = "FY:2024-Q3", "revenue", "free_cash_flow"
LEV, MARGIN = "net_debt_to_ebitda", "ebitda_margin"


def test_admin_bands_are_pinned_to_the_workbench_revision(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    with closing(market.Desk(tmp_path)) as desk:
        desk.configure(market.Options(bands={**market.DEFAULT_BANDS, "leverage": (3.0, 4.0)}))
        svc, reader = live_builder.make_coverage_service(
            live_builder.LiveDeps(layout, desk, clock=lambda: datetime(2026, 6, 30, tzinfo=UTC))
        )
        with closing(reader):
            first = svc.meta(LOCAL)
            old = first["snapshotRevision"]
            assert first["data"]["creditBands"]["leverage"] == [3.0, 4.0]
            assert (
                svc.query(LOCAL, {"snapshotRevision": old})["data"]["creditBands"]
                == first["data"]["creditBands"]
            )
            preview = Principal(None, "preview")
            assert svc.meta(preview)["data"]["creditBands"] is None
            assert svc.query(preview, {})["data"]["creditBands"] is None

            desk.configure(market.Options(bands={**market.DEFAULT_BANDS, "leverage": (5.5, 7.0)}))
            second = svc.meta(LOCAL)
            new = second["snapshotRevision"]
            assert new != old
            assert second["data"]["creditBands"]["leverage"] == [5.5, 7.0]
            for revision, expected in [(old, [3.0, 4.0]), (new, [5.5, 7.0])]:
                query = svc.query(LOCAL, {"snapshotRevision": revision})
                assert query["data"]["creditBands"]["leverage"] == expected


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
def statement_series() -> tuple[dict, dict]:
    data = statements.extract_statements(
        issuer_key="tdg", run_folder="tdg-report", run_as_of="2024-09-30", markdown=_tdg_text()
    )
    metadata: dict = {}
    return live_builder._financials(data, metadata), metadata


def test_fcf_joins_comparable_money_cohort(statement_series: tuple[dict, dict]) -> None:
    financials, _ = statement_series
    svc = _service([{"key": k, "ratios": financials["ratios"]} for k in "abc"])
    stats = svc.query(LOCAL, {"periodKey": FY24, "cohortMetric": FCF})["data"]["cohortStats"]
    assert stats is not None and (stats["count"], stats["median"]) == (3, "1880")
    cells = financials["ratios"][FY24]
    assert cells[FCF]["cohort_key"] == cells[REV]["cohort_key"]


@pytest.mark.parametrize("mode", ["raw", "indexed_100"])
def test_series_trace_preserves_written_statement_and_source(
    statement_series: tuple[dict, dict], mode: str
) -> None:
    financials, metadata = statement_series
    svc = _service([{"key": "tdg", "cp1": financials}], _trace_meta={"tdg": metadata})
    _assert_revenue_trace(svc, "tdg", mode)


def _assert_revenue_trace(svc: CoverageService, entity: str, mode: str = "raw") -> None:
    reply = svc.series(
        LOCAL, {"entities": [entity], "metrics": [REV], "transform": mode, "periods": [FY24]}
    )
    assert reply["data"]["series"][0]["rawValues"] == ["7940"]
    operand = _series_operand(svc, reply)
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
    outputs = _reference(
        revenue="1050", fcf="132", net_leverage="4.125", ebitda="210", ebitda_margin="20"
    )
    row = _published_forecast(tmp_path, "acme", "USD", outputs=outputs, state=state)
    request = {"entities": ["acme"], "metrics": [REV, FCF, LEV, "ebitda", MARGIN]}
    lines = _service([row]).series(LOCAL, dict(request, includeForecast=True))["data"]["series"]
    expected = [["1050"], ["132"], ["4.125"], ["210"], ["20"]]
    assert [line["rawValues"] for line in lines] == (expected if state == "published" else [[]] * 5)


def test_clipping_separates_explicit_scales() -> None:
    points = [
        {"period": FY24, "value": amount, "unit": "USD", "scale": scale}
        for amount, scale in [(1000, "millions"), (10, "thousands")]
    ]
    rows = [{"key": k, "series": {REV: [point]}} for k, point in zip("ab", points, strict=True)]
    request = {"entities": ["a", "b"], "metrics": [REV], "clip": True}
    lines = _service(rows).series(LOCAL, request)["data"]["series"]
    assert [line["displayValues"] for line in lines] == [["1000"], ["10"]]


def test_inferred_forecasts_anchor_on_earliest_period() -> None:
    years = ["FY:2026-Q4E", "FY:2027-Q4E"]
    rows = [
        {"key": "a", "series": {REV: _points(years[1:], [14], "USD millions")}},
        {"key": "b", "series": {REV: _points(years, [7, 14], "USD millions")}},
    ]
    request = {
        "entities": ["b"],
        "metrics": [REV],
        "includeForecast": True,
        "transform": "indexed_100",
    }
    data = _service(rows).series(LOCAL, request)["data"]
    assert (data["periods"], data["series"][0]["transformedValues"]) == (
        years,
        ["100.00", "200.00"],
    )


def _published_forecast(
    tmp_path: Path,
    key: str,
    currency: str,
    trace_meta: dict | None = None,
    *,
    state: str = "published",
    **details: object,
) -> dict:
    layout = Layout(tmp_path)
    relative = f"{key}/deliveries/" + "0" * 64 + "/forecast_exact.json"
    file = layout.runs / relative
    raw = json.dumps({"units": f"{currency} millions", **details}).encode()
    if state != "absent":
        file.parent.mkdir(parents=True)
        file.write_bytes(raw)
        (file.parent / "delivery.json").write_text(
            json.dumps({"files": {file.name: sha256(raw).hexdigest()}})
        )
    run = {"folder": key, "evidence": {"downloads": [{"href": f"../runs/{relative}"}]}}
    if state == "withheld":
        run["forecastWithheld"] = "Forecast scale unavailable"
    eligibility = statements.check_forecast_eligibility(
        run_record=run, models=[{"runFolder": key, "source": "CP-1"}]
    )
    row = {"key": key, "cp1": {"series": {}}, "completeness": {"forecast": eligibility.eligible}}
    live_builder._forecast_series(layout, run, row, {} if trace_meta is None else trace_meta)
    return row


def _reference(**metrics: str) -> dict:
    cells = {key: {"amount": value} for key, value in metrics.items()}
    year = dict(cells, year=2027, planning_end="2027-09-30")
    return {"REFERENCE": {"years": [year]}}


def test_forecast_ratio_clipping_isolates_reporting_currency(tmp_path: Path) -> None:
    rows = [
        _published_forecast(tmp_path, key, ccy, outputs=_reference(net_leverage=value))
        for key, ccy, value in [("a", "USD", "4"), ("b", "GBP", "20")]
    ]
    request = {"entities": ["a", "b"], "metrics": [LEV], "clip": True, "includeForecast": True}
    lines = _service(rows).series(LOCAL, request)["data"]["series"]
    assert [line["displayValues"] for line in lines] == [["4"], ["20"]]


def test_forecast_fractional_fcf_to_debt_is_published_as_percent(tmp_path: Path) -> None:
    outputs = _reference(fcf="132", closing_debt="550", fcf_to_debt="0.24")
    row = _published_forecast(tmp_path, "a", "USD", outputs=outputs)
    request = {"entities": ["a"], "metrics": ["fcf_to_debt"], "includeForecast": True}
    (line,) = _service([row]).series(LOCAL, request)["data"]["series"]
    assert line["rawValues"] in (["24"], ["24.00"])
    assert line["units"] == ["%"]


def test_forecast_written_fcf_and_gross_profit_take_priority(tmp_path: Path) -> None:
    lines = {
        "fcf": {"amount": "0.0000", "basis": "Written FCF after commitments"},
        "gross_profit": {"amount": "420", "basis": "Written gross profit"},
    }
    year = {"case": "REFERENCE", "year": 2027, "lines": lines, "business_units": {}}
    written = {"unit": "USD thousands", "years": [year]}
    metadata: dict = {}
    row = _published_forecast(
        tmp_path, "a", "USD", metadata, outputs=_reference(fcf="132"), written_forecast=written
    )
    svc = _service([row], _trace_meta={"a": metadata})
    request = {"entities": ["a"], "metrics": [FCF, "gross_profit"], "includeForecast": True}
    reply = svc.series(LOCAL, request)
    fcf, gross = reply["data"]["series"]
    assert (fcf["rawValues"], gross["rawValues"]) == (["0.0000"], ["420"])
    assert _series_operand(svc, reply)["basis"] == "Written FCF after commitments"
    assert fcf["units"] == gross["units"] == ["USD thousands"]


def test_query_50_issuers_keeps_statement_metadata_in_trace(
    statement_series: tuple[dict, dict],
) -> None:
    financials, metadata = statement_series
    ratios = financials["ratios"]
    for year, period in zip((2021, 2022), sorted(ratios), strict=True):
        new_period = f"FY:{year}-Q3"
        ratios[new_period] = ratios[period]
        for points in financials["series"].values():
            points.extend(dict(p, period=new_period) for p in list(points) if p["period"] == period)
    rows = [{"key": str(i), "cp1": financials, "ratios": ratios} for i in range(50)]
    svc = _service(rows, _trace_meta={row["key"]: metadata for row in rows})
    handler = SimpleNamespace(command="POST", sized_body=lambda _: b"{}")
    response = http_routes.reply(handler, urlsplit(http_routes.QUERY_PATH), svc, LOCAL)
    assert response is not None and response.status == 200
    assert len(response.body) <= 2_400_000
    assert len(json.loads(response.body)["data"]["rows"]) == 50
    assert b'"physical_line"' not in response.body
    _assert_revenue_trace(svc, "0")


def test_stated_gross_margin_trace_has_physical_locator(
    statement_series: tuple[dict, dict],
) -> None:
    financials, metadata = statement_series
    svc = _service([{"key": "tdg", "cp1": financials}], _trace_meta={"tdg": metadata})
    request = {"entities": ["tdg"], "metrics": ["gross_margin"], "periods": [FY24]}
    reply = svc.series(LOCAL, request)
    operand = _series_operand(svc, reply)
    assert (operand.get("written_heading"), operand.get("statement_kind")) == (
        "Gross margin fraction",
        "T4.9",
    )
    assert operand["physical_line"] == 281
    assert "Annual income p121" in operand["source"]


def _series_operand(svc: CoverageService, reply: dict) -> dict:
    trace_id = reply["data"]["series"][0]["traceId"]
    trace = svc.trace(LOCAL, trace_id, requested_revision=reply["snapshotRevision"])
    assert trace is not None
    return trace["data"]["operands"][0]
