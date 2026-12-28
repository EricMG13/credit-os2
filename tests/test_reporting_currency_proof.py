"""PR 2, task 6: a run in the currency its sources report in, through delivery and the library.

SYNTHETIC, DETERMINISTIC PROOF ON CANNED DATA. The fake provider of `test_cpos_launch` replays
hand-written module answers (the retained USD ones with only the currency, the units and the
amounts below changed) through the real launcher, delivery and library build, and the pages are read
in headless Chrome. No provider is called, no paid run is made, and no real non-USD issuer is read:
this proves the wiring for a reporting currency that is not USD, not any analysis.

Pathway: `deep_credit_assessment`, the one pathway that runs CP-1, CP-2D, CP-3C, CP-4C and CP-2G.
Every expected value is a literal worked by hand from the synthetic source text below; none is
computed by production code (docs/rulings/2026-11-16-reporting-currency-from-sources.md).
"""

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import threading
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import test_cpos_launch as launched
from browser_helper import chrome

from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs as inbox_runs
from react_frontend import admission, make_server, sources

provider = launched.provider  # the fake provider fixture, reused as it is
RUN = launched.RUN_ID
ROOT = launched.ROOT

# The synthetic filing text. The reporting rate is the one the sources state for the reporting.
FILING = (
    "Net sales were 100. The consolidated statements are presented in {code} millions. "
    "Dollar notes of 125 million are carried at {code} 100 million at the rate of 0.80 {code} "
    "per USD stated for the reporting (note 3, p.97)."
)
FILING_NO_RATE = (
    "Net sales were 100. The consolidated statements are presented in {code} millions. "
    "Dollar notes of 125 million are outstanding; the filing states no {code} amount for them."
)
# Where the rate is stated: the locator that must reach Evidence only (P4).
RATE_LOCATOR = "AR note 3, p.97"

T418_HEAD = (
    "| Instrument | Type | Asset type | Carrying Value | Principal | Drawn | Commitment "
    "| Security | Ranking | Currency | Reporting Currency Amount | FX Rate | Coupon or Margin "
    "| Rate Type | Reference Rate | Spread (bps) | Floor (bps) | Maturity | Annual Amortisation "
    "| Source |"
)
NA = "Not applicable"
# Three facilities of one issuer reporting in {code}: its own; a EUR one whose filing states the
# {code} amount (900 EUR = 600 {code}); a USD one converted at the stated rate (125 x 0.80 = 100).
OWN_ROW = (
    "| {code} term loan | Term loan | loan | 700 | 700 | 700 | 700 | Secured | Senior | {code} "
    f"| 700 | {NA} | 6.00% | Fixed | {NA} | {NA} | {NA} | 2030-06-30 | 0 | AR p.86 |"
)
EUR_ROW = (
    "| EUR notes | Notes | bond | 900 | 900 | 900 | 900 | Unsecured | Senior | EUR | 600 "
    f"| {NA} | 5.00% | Fixed | {NA} | {NA} | {NA} | 2031-06-30 | 0 "
    "| AR p.87; {code} amount AR p.88 |"
)
USD_ROW_RATE = (
    "| Dollar notes | Notes | bond | 125 | 125 | 125 | 125 | Unsecured | Senior | USD | 100 "
    f"| 0.80 {{code}}/USD | 7.00% | Fixed | {NA} | {NA} | {NA} | 2032-06-30 | 0 "
    f"| AR p.89; rate {RATE_LOCATOR} |"
)
NO_AMOUNT = "Not supplied: the filing states no {code} amount and the sources state no rate"
USD_ROW_NO_RATE = (
    "| Dollar notes | Notes | bond | 125 | 125 | 125 | 125 | Unsecured | Senior | USD "
    f"| {NO_AMOUNT} | Not supplied: no rate is stated | 7.00% | Fixed | {NA} | {NA} | {NA} "
    "| 2032-06-30 | 0 | AR p.89 |"
)
# The total that depends on the Dollar notes: contractual principal in the reporting currency
# (700 + 600 + 100 = 1,400 when the rate is stated; otherwise it cannot be calculated).
PRINCIPAL_ROW = "| FY2024 | 1400 | 0 | 1400 | {unit} | Synthetic. |"
PRINCIPAL_ROW_NO_RATE = (
    "| FY2024 | Not supplied: not calculable, the Dollar notes have neither a stated {code} amount "
    "nor a stated rate | Not supplied: synthetic | 1400 | {unit} | Synthetic. |"
)
FINANCIALS = (
    "### Financials and credit metrics\n\n| Metric | Unit | FY2023 | FY2024 |\n"
    "| --- | --- | --- | --- |\n"
    "| Total liquidity at period end | {unit} | 1100 | 1250 |\n"
    "| Free cash flow (operating cash flow less capex), twelve months | {unit} | 80 | 95.5 |\n"
    "| Net debt at period end | {unit} | 1200 | 1125 |\n"
)
STUB = "### Financials and credit metrics\n\n| Item | Value |\n| --- | --- |\n| Observed | 1 |\n"
# CP-2G's forecast: base debt 1,400 (the sum above); the {code} term loan alone is a facility, so
# the other 700 stays in the remainder at the `interest_rate` driver.
FACILITY = {
    "name": "{code} term loan",
    "balance": "700",
    "fixed_rate_pct": "6.00",
    "spread_pct": None,
    "floor_pct": None,
    "reference_rate": None,
    "annual_amortisation": None,
    "maturity": "2030-06-30",
    "treatment": "refinanced",
}


def in_currency(text: str, code: str) -> str:
    """The retained USD answer with only its currency and unit changed."""
    return (
        text.replace("US$m", f"{code}m")
        .replace("USD millions", f"{code} millions")
        .replace("| USD |", f"| {code} |")
        .replace("USD 1,250 million", f"{code} 1,250 million")
    )


def once(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def cp1_answer(text: str, code: str, *, rate_stated: bool) -> str:
    """CP-1's retained answer with the synthetic statements, instruments and totals added."""
    unit = f"{code}m"
    usd_row = USD_ROW_RATE if rate_stated else USD_ROW_NO_RATE
    rows = "\n".join(row.format(code=code) for row in (OWN_ROW, EUR_ROW, usd_row))
    t418 = f"### T4.18 Debt instruments\n\n{T418_HEAD}\n{'| --- ' * 20}|\n{rows}\n\n"
    text = once(text, STUB, FINANCIALS.format(unit=unit))
    text = once(text, "| debt | 600 |", "| debt | 1400 |")
    # The maturity schedule must add to the principal (the launcher's tie): 500 + 150 + 750 = 1,400.
    old = f"| FY2027 | Not supplied: the schedule stops here | {unit} | Synthetic. |"
    text = once(text, old, f"| FY2027 | 150 | {unit} | Synthetic. |")
    text = once(
        text, f"| FY2028 | 1,250 | {unit} | Synthetic. |", f"| FY2028 | 750 | {unit} | Synthetic. |"
    )
    principal = PRINCIPAL_ROW if rate_stated else PRINCIPAL_ROW_NO_RATE
    old = f"| FY2024 | {launched.GAP} | {launched.GAP} | 1400 | {unit} | Synthetic. |"
    text = once(text, old, principal.format(unit=unit, code=code))
    return once(text, "## Calculations", f"{t418}## Calculations")


def forecast_block(code: str) -> str:
    base = {
        k: {"amount": v, "reason": None, "row": k, "period": "FY2025"}
        for k, v in launched.BASE.items()
    }
    base["debt"] = {"amount": "1400", "reason": None, "row": "debt", "period": "FY2025"}
    facility = {k: v.format(code=code) if isinstance(v, str) else v for k, v in FACILITY.items()}
    # The dated term loan has no scheduled amortisation within the forecast.
    drivers = launched.case_drivers({**launched.PATHS, "debt_repayment": ("0",) * 3})
    return launched.forecast_block(
        currency=code,
        scale=1,
        base=base,
        years=launched.AFTER_FY2025,
        base_drivers=drivers,
        facilities=[facility],
    )


class Built:
    """One launched run: its folders, what the launcher printed and the pages read from the
    connected React report."""

    def __init__(self, out: Path, workspace: Path, printed: tuple[str, str]):
        self.out, self.workspace = out, workspace
        self.stdout, self.stderr = printed
        (receipt,) = (out / "deliveries").glob("*/delivery.json")
        self.delivery = receipt.parent
        self.pages: dict[str, str] = {}

    def delivered(self, name: str) -> str:
        return (self.delivery / name).read_text(encoding="utf-8")

    def data(self) -> dict:
        with closing(library_store.open_db(self.workspace / "library", immutable=True)) as db:
            return sources.db_publication(db, admission._EMPTY_ADMISSION)


def plain(dom: str) -> str:
    """A page's visible text."""
    stripped = re.sub(r"(?s)<(script|style)\b.*?</\1>|<[^>]+>", " ", dom)
    return " ".join(html.unescape(stripped).split())


def read_pages(
    base: str, routes: dict[str, str], ready: str, opens: dict[str, str] | None = None
) -> dict[str, str]:
    """Read every route with one Chrome process and wait for the run to render."""
    request = {
        "chrome": chrome(),
        "routes": {name: base + route for name, route in routes.items()},
        "ready": ready,
        "opens": opens or {},
    }
    captured = subprocess.run(
        ["node", str(ROOT / "web/scripts/reporting-currency-pages.mjs")],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=80,
        check=False,
    )
    assert captured.returncode == 0, captured.stderr
    return {name: plain(dom) for name, dom in json.loads(captured.stdout).items()}


def react_pages(workspace: Path, trace: str) -> dict[str, str]:
    """The report pages of the connected library, read from a read-only service over the run."""
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as name:  # a short root
        return _react_pages(workspace, Path(name), trace)


def _react_pages(workspace: Path, service: Path, trace: str) -> dict[str, str]:
    dist = ROOT / "web/dist"
    assert (dist / "connected.html").is_file(), "build the pages first: npm --prefix web run build"
    engine = service / "_engine"
    engine.mkdir()
    shutil.copytree(workspace / "runs", engine / "runs", symlinks=True)
    shutil.copytree(workspace / "library", engine / "library", symlinks=True)
    routes = {
        "Overview": "#overview",
        "Changes": "#changes",
        "Modules": "#modules",
        "Forecast": "#forecast",
        "Evidence": "#evidence",
        "Trace": f"#evidence/{trace}",
        **{code: f"#modules/{code}" for code in ("CP-1", "CP-2D", "CP-3C", "CP-4C", "CP-2G")},
        # The module's statements and registers sit behind its records disclosure; the address
        # opens it, so the debt-principal table is read where a reader finds it.
        "CP-1 records": "#modules/CP-1/records",
        "CP-1 principal": "#modules/CP-1/records/Debt%20principal%20to%20carrying%20value",
    }
    with make_server(service, web=dist, read_only=True) as server:
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            record = inbox_runs.Record(
                id=RUN,
                pathway="deep_credit_assessment",
                folder=RUN,
                status="finished",
                claimed_at="",
            )
            inbox_runs.save(server.scheduler.layout, record)
            base = f"http://127.0.0.1:{server.server_address[1]}/report/{RUN}"
            return read_pages(base, routes, "#report-title", {"CP-3C": "Show sources for FY2027"})
        finally:
            server.shutdown()
            worker.join()


_BUILT: dict[tuple[str, bool], Built] = {}


def build(code: str, rate_stated: bool, provider_fixture, tmp_path_factory, capsys) -> Built:
    """Launch the deep pathway on the canned answers in `code` once per variant; read its pages."""
    key = (code, rate_stated)
    if key in _BUILT:
        return _BUILT[key]
    tmp_path = tmp_path_factory.mktemp(f"{code}-{'rate' if rate_stated else 'norate'}")
    argv = launched.launch(
        tmp_path, "--live", "--ruling", str(launched.RULING), pathway="deep_credit_assessment"
    )
    argv[argv.index("--out") + 1] = str(tmp_path / "runs" / RUN)
    filing = (FILING if rate_stated else FILING_NO_RATE).format(code=code)
    (tmp_path / "issuer/annual.txt").write_text(filing, encoding="utf-8")
    routes = launched.prepare_routes(tmp_path, "sol-medium", None)
    block = forecast_block(code)

    def answer(context: dict) -> str:
        text = in_currency(launched.forecast_answer(context, routes, block), code)
        if context["module_id"] == "CP-1":
            text = cp1_answer(text, code, rate_stated=rate_stated)
        return text

    provider_fixture.answer = answer
    assert launched.main(argv) == 0
    seen = capsys.readouterr()
    built = Built(tmp_path / "runs" / RUN, tmp_path, (seen.out, seen.err))
    cp1 = built.delivery / "CP-1.md"
    lines = cp1.read_text(encoding="utf-8").splitlines()
    line = next(n for n, text in enumerate(lines, 1) if text.startswith("| Dollar notes |"))
    sha = hashlib.sha256(cp1.read_bytes()).hexdigest()
    trace = f"{RUN}%2Fdeliveries%2F{built.delivery.name}%2FCP-1.md~{sha}-{line}"
    built.pages = react_pages(tmp_path, trace)
    _BUILT[key] = built
    return built


@pytest.fixture
def gbp(provider, tmp_path_factory, capsys) -> Built:
    return build("GBP", True, provider, tmp_path_factory, capsys)


@pytest.fixture
def chf(provider, tmp_path_factory, capsys) -> Built:
    return build("CHF", True, provider, tmp_path_factory, capsys)


@pytest.fixture
def gbp_no_rate(provider, tmp_path_factory, capsys) -> Built:
    return build("GBP", False, provider, tmp_path_factory, capsys)


# What the pages must show, each worked by hand from the synthetic text above. Under
# `docs/rulings/2026-11-26-money-unit-symbols.md`, reader pages draw GBP as `£` (`£2,250m`, `£m`)
# and CHF (no single-character symbol) with its ISO code (`CHF 2,250m`, `CHFm`), while stored
# values (`forecast_exact.json` and the SQLite publication) keep `GBP millions`/`GBPm`; none may
# show a dollar sign.
SHOWN = {
    "GBP": {
        "overview": ("Liquidity £275m FY24 –8.3% YoY Undrawn facilities £400m FY24 –11.1% YoY",),
        "net debt": "Earnings against debt and leverage, £m, FY23 → FY24",
        "revenue": "Earnings against debt and leverage, £m, FY23 → FY24 Measure FY23 FY24 "
        "Change, FY23 → FY24 Revenue 2,100 2,250 +7.1%",
        "cash": "Cash £275m FY24 –8.3% YoY",
        "symbol": "£",
        "records": "Unit: £m Metric FY2023 FY2024 Sources "
        "Total liquidity at period end 1100 1250 "
        "Free cash flow (operating cash flow less capex), twelve months 80 95.5 "
        "Net debt at period end 1200 1125",
        "principal": "Reporting unit: £m Period Contractual principal Reconciling items "
        "Carrying value Basis and limitation Sources FY2024 1400 0 1400",
        "unit": "GBP millions",
        "drawn unit": "£m",
        "forecast unit": "£m",
    },
    "CHF": {
        "overview": (
            "Liquidity CHF 275m FY24 –8.3% YoY Undrawn facilities CHF 400m FY24 –11.1% YoY",
        ),
        "net debt": "Earnings against debt and leverage, CHFm, FY23 → FY24",
        "revenue": "Earnings against debt and leverage, CHFm, FY23 → FY24 Measure FY23 "
        "FY24 Change, FY23 → FY24 Revenue 2,100 2,250 +7.1%",
        "cash": "Cash CHF 275m FY24 –8.3% YoY",
        "symbol": "CHF ",
        "records": "Unit: CHFm Metric FY2023 FY2024 Sources "
        "Total liquidity at period end 1100 1250 "
        "Free cash flow (operating cash flow less capex), twelve months 80 95.5 "
        "Net debt at period end 1200 1125",
        "principal": "Reporting unit: CHFm Period Contractual principal Reconciling items "
        "Carrying value Basis and limitation Sources FY2024 1400 0 1400",
        "unit": "CHF millions",
        "drawn unit": "CHFm",
        "forecast unit": "CHFm",
    },
}
# The Financial foundation's debt figures in every currency. The one-line "Net 1,125 · cash 275 ·
# gross debt 1,400" figure is gone with the redesign: gross debt is its chart row (1,500 down to
# 1,400, -100 = -6.7%), cash is the Cash gauge and net debt 1,125 (= 1,400 - 275) is on the CP-1
# records page (SHOWN "records").
NET_DEBT = "Gross debt 1,500 1,400 –6.7%"
# The forecast the model's inputs state, worked by hand (LTM FY2025 base plus FY2026E–FY2028E:
# revenue 1,000 growing 5%, 4%, 3%; margin 30%, 31%, 32%; interest 700 x 6% on the term loan plus
# 700 x 6% on the remainder = 84 a year; taxes and working capital 10% and capex 4% of revenue;
# distributions 20; no scheduled repayment).
# The grid opens on LTM FY2025 plus FY2026E–FY2028E totals; interest is under All rows.
# The Forecast grid draws money compact (spec 2026-11-30-redo-redesign.md section 1.2, D-18), so
# each row is the figures in `{c}<n>m` (`{c}` is the currency mark); the figures are unchanged.
FORECAST_ROWS = (
    "Model cash from operations {c}234m {c}126m {c}145m {c}163m",
    "Cash proxy (not issuer free cash flow) {c}194m {c}84m {c}102m {c}118m",
    "Closing cash {c}100m {c}164m {c}246m {c}344m",
    "Closing debt {c}1,400m {c}1,400m {c}1,400m {c}1,400m",
    "Accessible liquidity {c}150m {c}214m {c}296m {c}394m",
)
OWNER_ROWS = {  # each module's money tables, as the canned answers write them
    "CP-2D.md": (
        "| Opening accessible liquidity | 900 | {unit} |",
        "| Closing accessible liquidity | 570 | {unit} |",
    ),
    "CP-3C.md": (
        "| FY2026 | 500 | 300 | {unit} |",
        "| FY2027 | 1,250 | Not supplied: no commitment",
    ),
    "CP-4C.md": (
        "| Enterprise value | 2,000 | {unit} |",
        "| Value not distributed | 700 | {unit} |",
    ),
}
OWNER_PAGES = {  # each lead's figure, as written; the unit is checked beside it
    "CP-2D": "Opening accessible liquidity 900 Free cash flow 120 Debt repayment -450 "
    "Closing accessible liquidity 570",
    # Redesign (spec 2026-11-30-redo-redesign.md): the chart draws money compact ({c} is the
    # currency mark) and the gap as the `–` mark; its reason sits in the trace drawer (checked
    # below as `CP-3C drawer`), not in page text.
    "CP-3C": "FY26 {c}500m {c}300m FY27 {c}1,250m FY27 Committed resources – Value not available",
    "CP-4C": "Enterprise value 2,000 Restructuring costs -100 Senior secured distribution -1,080 "
    "Unsecured distribution -120 Value not distributed 700",
}


def run_in(code: str, built: Built) -> None:
    """The synthetic run of `code` reaches delivery and both libraries in `code`."""
    unit, shown = f"{code}m", SHOWN[code]
    assert not any(word in built.stderr for word in ("urrency", "chart", "Library not updated"))
    data = built.data()
    assert data["activity"]["issues"] == [] and data["catalogue"]["issues"] == []
    (record,) = data["catalogue"]["real"]
    assert record["currency"] == code and record["metrics"]["cash"]["unit"] == unit
    completed = json.loads(next(built.out.glob("completed-*.json")).read_text())
    assert completed["cp_forecast_published"] is True and completed["forecast_failure"] is None
    for name, rows in OWNER_ROWS.items():  # CP-2D, CP-3C and CP-4C write their tables in `unit`
        text = built.delivered(name)
        assert all(row.format(unit=unit) in text for row in rows), name
        assert "US$m" not in text
    cp1 = built.delivered("CP-1.md")  # the filing's EUR facility and the converted USD one
    assert "| EUR | 600 | Not applicable |" in cp1
    assert f"| USD | 100 | 0.80 {code}/USD |" in cp1  # 125 x 0.80, the rate the filing states
    exact = json.loads(built.delivered("forecast_exact.json"))
    assert exact["units"] == shown["unit"]
    (loan,) = exact["facility_schedule"]  # the EUR and USD facilities are in the remainder
    assert loan["name"] == f"{code} term loan"
    assert Decimal(loan["years"][0]["interest"]) == Decimal(42)
    assert Decimal(exact["unallocated_debt"]["amount"]) == Decimal(700)
    years = {case: exact["outputs"][case]["years"] for case in ("REFERENCE", "DOWNSIDE")}
    assert [Decimal(y["interest"]["amount"]) for y in years["REFERENCE"]] == [Decimal(84)] * 3
    # The downside case is EBITDA x 0.8 and interest x 1.1 on the same paths: cash proxy
    # 252 - 92.4 - 105 - 42 = 12.6 in FY2026E, then 25.536 and 38.07216.
    assert [Decimal(y["fcf"]["amount"]) for y in years["DOWNSIDE"]] == [
        Decimal("12.6"),
        Decimal("25.536"),
        Decimal("38.07216"),
    ]
    pages = built.pages
    assert all(figure in pages["Overview"] for figure in shown["overview"])
    # The Overview's Revenue and Cash tiles gave way to the Credit gauges strip (spec §Overview):
    # Cash FY2024 275 is its Liquidity gauge (-8.3% = 275 / 300 - 1); Revenue 2,100 to 2,250 is
    # drawn on Modules and CP-1 in the run's unit.
    for name in ("Modules", "CP-1"):
        assert shown["revenue"] in pages[name], name
        assert shown["cash"] in pages[name], name
        assert shown["net debt"] in pages[name] and NET_DEBT in pages[name], name
    assert shown["records"] in pages["CP-1 records"]
    assert shown["principal"] in pages["CP-1 principal"]
    for module, text in OWNER_PAGES.items():
        assert text.format(c=shown["symbol"]) in pages[module], module
        assert shown["drawn unit"] in pages[module], module
    # The gap's reason and its period are in that row's trace drawer, opened by its control.
    assert "FY2027 · Committed resources Not supplied: no commitment is stated" in plain(
        pages["CP-3C drawer"]
    )
    assert f"Units {shown['drawn unit']}" in pages["Forecast"]
    assert all(row.format(c=shown["symbol"]) in pages["Forecast"] for row in FORECAST_ROWS)
    assert f"Cash proxy, Base case · {shown['forecast unit']} 118 FY2028E" in pages["Forecast"]
    # Net leverage at FY2028E as drawn: base (1,400 - 344) / 359.92 = 2.93x; downside, closing
    # cash 116.21 after three years of 20 distributions, (1,400 - 116.21) / 287.94 = 4.46x.
    assert "2.93x Base case" in pages["Forecast"] and "4.46x Downside shock" in pages["Forecast"]
    names = ("Overview", "Modules", "Forecast", "CP-1", "CP-1 records", "CP-1 principal")
    for name in (*names, "CP-2D", "CP-3C", "CP-4C"):
        assert "US$" not in pages[name] and "$" not in pages[name].replace("US$", ""), name


@pytest.mark.browser
def test_p1_a_gbp_run_is_delivered_and_shown_in_pounds(gbp):
    run_in("GBP", gbp)


@pytest.mark.browser
def test_p2_a_chf_run_is_delivered_and_shown_in_francs(chf):
    run_in("CHF", chf)


@pytest.mark.browser
def test_p3_delivery_and_the_library_carry_and_draw_the_not_calculable_total_the_fixture_writes(
    gbp_no_rate, gbp
):
    reason = (
        "Not supplied: not calculable, the Dollar notes have neither a stated GBP amount nor a "
        "stated rate"
    )
    cells = f"| FY2024 | {reason} | Not supplied: synthetic | 1400 | GBPm | Synthetic. |"
    row = (
        "| USD | Not supplied: the filing states no GBP amount and the sources state no rate "
        "| Not supplied: no rate is stated |"
    )
    delivered = gbp_no_rate.delivered("CP-1.md")
    assert cells in delivered and row in delivered
    page = gbp_no_rate.pages["CP-1 principal"]
    assert (
        f"Reporting unit: £m Period Contractual principal Reconciling items Carrying value "
        f"Basis and limitation Sources FY2024 {reason} Not supplied: synthetic 1400" in page
    )
    # Neither a zero nor a partial total (700 + 600 = 1,300, or 700 or 600 alone) stands in.
    # The Forecast model's LTM FY2025 base net debt is 1,400 debt - 100 cash = 1,300 (present in
    # both the rate and no-rate runs); no other delivered file or rendered page may contain 1,300.
    non_calc_files = [
        p.read_text(encoding="utf-8")
        for p in gbp_no_rate.delivery.glob("*")
        if p.is_file() and p.name != "calculation.json"
    ]
    assert not any(re.search(r"\b1,?300\b", text) for text in non_calc_files)
    calc_without_ltm_net_debt = re.sub(
        r'"net_debt":\s*\{\s*"amount":\s*"1300",\s*"reason":\s*null\s*\}',
        "",
        gbp_no_rate.delivered("calculation.json"),
    )
    assert not re.search(r"\b1,?300\b", calc_without_ltm_net_debt)
    partial = r"(?:£\s?|GBP )(?:0|1,300|700|600)m\b"
    # The Forecast and CP-2G pages draw money in compact form (docs/superpowers/specs/
    # 2026-11-30-redo-redesign.md section 1.2, D-18), so these labelled rows now match `partial`
    # though none is the contractual-principal total: Debt repayment and the change in closing
    # debt is `£0m` (FY2028E 1400 less FY2026E 1400), the LTM net debt is 1,400 less 100 cash =
    # 1,300, the cash bridge's Debt repayment is `£0m`, and the recorded-driver row `Debt repayment
    # (£m) £0m £0m £0m` is the stated debt repayment driver, 0 in every year, not a principal
    # total. Only these exact rows are exempt; every other text on every page is still scanned.
    compact_rows = (
        (
            "FY2028E 1400 less FY2026E 1400. £0m Net debt (all modelled cash deducted) "
            "£1,300m £1,236m £1,154m £1,056m"
        ),
        "Debt repayment £0m Closing cash £344m",
        "Debt repayment (£m) £0m £0m £0m",
    )

    def without_compact_rows(text):
        for compact_row in compact_rows:
            text = text.replace(compact_row, "")
        return text

    assert not any(re.search(partial, without_compact_rows(t)) for t in gbp_no_rate.pages.values())
    # Computed provenance is drawn in the trace drawer and Evidence only, never as a visible
    # label (docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md).
    assert not any("Computed ·" in t for t in gbp_no_rate.pages.values())
    # The pages print bare figures too; a bare 1,300 outside Forecast's LTM net-debt row would be
    # the partial contractual-principal total.
    for name, text in gbp_no_rate.pages.items():
        checked = without_compact_rows(text) if name == "Forecast" else text
        assert not re.search(r"\b1,?300\b", checked), name
    assert SHOWN["GBP"]["principal"] in gbp.pages["CP-1 principal"]  # with the rate: calculated


@pytest.mark.browser
def test_p4_the_rate_locator_is_drawn_only_on_evidence(gbp):
    assert RATE_LOCATOR in gbp.pages["Trace"] and "0.80 GBP/USD" in gbp.pages["Trace"]
    for name, text in gbp.pages.items():
        if name != "Trace":
            assert RATE_LOCATOR not in text and "p.97" not in text, name


# The only `US$` or `USD` a GBP or CHF run may carry (P6), each with its reason. The spend and the
# cap are the cost of the run, not the issuer's currency; the other two are the Dollar notes' own
# cells in T4.18 as the filing states them (its `Currency` and its `FX Rate`).
ALLOWED = (
    (r"Provider cap USD 15", "the cap text (the spend and the cap stay in USD)"),
    (r"0\.80 (?:GBP|CHF)/USD", "the Dollar notes' `FX Rate` cell"),
    (
        r"(?<=Ranking Senior Currency )USD(?= Reporting Currency Amount 100 FX Rate)",
        "its `Currency` cell as the library's Trace page draws it (flattened text, not a table)",
    ),
    (r"(?<=\| )USD(?= \| 100 \|)", "the Dollar notes' `Currency` cell (table text)"),
    (r'(?<=")USD(?=", "100", )', "its `Currency` cell (library data)"),
    (r"(?<=Senior )USD(?= 100 )", "the Dollar notes' `Currency` cell (page text)"),
    (
        r"(?<=Dollar notes 125 )USD(?= 7\.00% 2032-06-30 Senior)",
        "the Dollar notes' Debt stack row: 125 in its own currency, like `700 GBP`, `900 EUR`",
    ),
    (
        r"(?<=Currency — )USD(?= Reporting Currency Amount — 100)",
        "its `Currency` cell (the Evidence trace's field list)",
    ),
    (r'(?<="field": "c8",\n {10}"amount": null,\n {10}"text": ")USD', "its `Currency` cell (view)"),
    # `chart_unit` is the money class's tag in the delivery request (`HandoffRoute.chart_unit`,
    # "x" | "US$m" | "%"), the same for every run whatever its currency. It is a scale and
    # decimals class, not a unit: no displayed value reads it. Renaming it is parked (final review
    # of PR 2, 2026-11-16; the strict xfail that stood here could never pass).
    (r'(?<="chart_unit": ")US\$m(?=")', "the request's money class tag (scale and decimals)"),
)


def without_allowed(text: str) -> str:
    """The text with the allowed hits taken out."""
    for pattern, _ in ALLOWED:
        text = re.sub(pattern, "", text)
    return text


def us_dollar_hits(built: Built) -> list[str]:
    """Every delivered or library text of the run that still names `US$` or `USD` once the two
    allowed cells are out: the delivered files, the library's run data (not its design catalogue,
    `workspace.visuals`, which is the same for every run) and every page read."""
    texts = {f"delivered {p.name}": p.read_text("utf-8") for p in built.delivery.glob("*")}
    texts.update(
        {f"request {p.name}": p.read_text("utf-8") for p in built.out.glob("delivery-*.json")}
    )
    data = built.data()
    del data["workspace"]["visuals"]
    texts["library publication"] = json.dumps(data, ensure_ascii=False)
    texts.update({f"connected page {name}": text for name, text in built.pages.items()})
    return [
        f"{name}: ...{text[max(0, m.start() - 60) : m.end() + 40]}..."
        for name, raw in texts.items()
        for text in (without_allowed(raw),)
        for m in re.finditer(r"US\$|USD", text)
    ]


@pytest.mark.browser
def test_p6_the_gbp_and_chf_runs_show_no_us_dollar_beyond_the_allowed_cells(gbp, chf):
    assert us_dollar_hits(gbp) == []
    assert us_dollar_hits(chf) == []
    # The printed output keeps USD only for the run's cost: the cap and the charge.
    for built in (gbp, chf):
        spend = [line for line in built.stdout.splitlines() if "USD" in line or "US$" in line]
        assert [line.split(":")[0] for line in spend] == ["Cap", "Charged"]
