"""Check Workbench results against the physical RV and publication inputs."""

import csv
import io
import json
from contextlib import closing
from datetime import date
from hashlib import sha256
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from openpyxl import Workbook
from test_live_builder import LOCAL, NOW, _publish

from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox.layout import Layout
from react_frontend.coverage_engine import http_routes
from react_frontend.coverage_engine.live_builder import LiveDeps, make_coverage_service
from react_frontend.market import Desk, Options


def _publish_issuers(layout, count, cp1=None):
    snapshot = json.loads(_publish(layout).decode().removeprefix("window.CREDIT_OS_DATA=")[:-2])
    catalogue, workspace = snapshot["catalogue"], snapshot["workspace"]
    catalogue["real"], workspace["runs"], workspace["outputs"] = [], {}, {}
    digest = sha256(cp1.encode()).hexdigest() if cp1 else None
    if cp1:
        workspace["handoffs"][digest] = sections_of(cp1)
    for i in range(count):
        key = f"desk-{i:03}"
        catalogue["real"].append({"id": key, "name": f"Desk Issuer {i:03}", "date": "2026-09-30"})
        run = {
            "folder": key,
            "issuerKey": key,
            "currency": "EUR",
            "publicationVerified": True,
            "assessmentScope": "standard",
        }
        if digest:
            workspace["outputs"][key] = {"id": key, "module": "CP-1", "run": key, "sha256": digest}
            run["modules"] = {"CP-1": {"default": key, "outputs": [key]}}
        workspace["runs"][key] = run
    (layout.engine / "library/data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(snapshot)};\n"
    )


def test_large_workbench_page_keeps_revision_order_and_total(tmp_path):
    periods = [f"FY{year}" for year in range(2019, 2026)]
    cp1 = "## Tables\n### Period table\n| Period | Start | End |\n| --- | --- | --- |\n"
    for label in periods:
        year = label[2:]
        cp1 += f"| {label} | {year}-01-01 | {year}-12-31 |\n"
    cp1 += "\n### T4.4 Income statement\n| Line item | " + " | ".join(periods) + " | Unit |\n"
    cp1 += "| " + " | ".join(["---"] * 9) + " |\n"
    for line, value in (("Revenue", "100"), ("EBITDA (Reported)", "20"), ("Gross profit", "40")):
        cp1 += f"| {line} | " + " | ".join([value] * 7) + " | EUR millions |\n"
    layout = Layout(tmp_path)
    _publish_issuers(layout, 150, cp1)
    svc, reader = make_coverage_service(LiveDeps(layout, clock=lambda: NOW))
    with closing(reader):
        revision = svc.meta(LOCAL)["snapshotRevision"]
        keys = []
        for _ in range(150):
            request = {"snapshotRevision": revision, "page": {"offset": len(keys), "limit": 200}}
            raw = json.dumps(request).encode()
            handler = SimpleNamespace(command="POST", sized_body=lambda _limit, body=raw: body)
            reply = http_routes.reply(handler, urlsplit(http_routes.QUERY_PATH), svc, LOCAL)
            assert reply.status == 200, reply.body
            assert len(reply.body) <= 4 * 1024 * 1024
            payload = json.loads(reply.body)
            assert payload["snapshotRevision"] == revision
            assert payload["data"]["totalCount"] == 150
            rows = payload["data"]["rows"]
            assert rows and len(rows[0]["ratios"]) == 7
            keys.extend(row["key"] for row in rows)
            if len(keys) >= 150:
                break
        assert keys == [f"desk-{i:03}" for i in range(150)]


@pytest.fixture
def workbench(tmp_path, request):
    layout = Layout(tmp_path)
    _publish_issuers(layout, 2)
    path = tmp_path / "desk.xlsx"
    book = Workbook()
    universe = book.active
    universe.title = "Loans"
    universe.append(["Date", "2026-12-05"])
    universe.append(
        [
            "Company",
            "Borrower Name",
            "Ranking",
            "Rating",
            "Maturity",
            "Bid",
            "Asset Class",
            "Currency",
            getattr(request, "param", "Size"),
            "Bloomberg",
            "FIGI",
        ]
    )
    for company, rank, rating, kind, currency, size, code in (
        ("Desk Issuer 000", "Senior Secured", "B2 / B *-", "Bond", "USD", 250000000, "A30"),
        ("Desk Issuer 000", "Senior Unsecured", "B2 / B", "Loan", "GBP", 100000000, "A31"),
        ("Desk Issuer 001", "Senior Unsecured", "B2 / B", None, None, 0, "B30"),
    ):
        universe.append(
            [company, company, rank, rating, date(2030, 1, 1), 98, kind, currency, size, code, None]
        )
    index = book.create_sheet("Index & Sector RV")
    index.append(["Index", "Index ID", "Currency", "YTM", "3Y DM"])
    index.append(["US HY", "USHY", "USD", 6.5, 310])
    book.save(path)
    with closing(Desk(tmp_path, lambda: NOW)) as desk:
        desk.configure(Options(str(path), enabled=True))
        desk.refresh_due()
        desk.set_aliases([])
        svc, reader = make_coverage_service(LiveDeps(layout, desk, clock=lambda: NOW))
        with closing(reader):
            yield svc


def _instrument_csv(svc, *columns):
    raw, _ = svc.export_csv(LOCAL, {"mode": "instruments", "columns": ["rv.Bloomberg", *columns]})
    return {
        name: cells for name, *cells in list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))[1:]
    }


def test_instrument_export_uses_tranche_currency_and_asset_class(workbench):
    assert _instrument_csv(workbench, "currency", "asset_class") == {
        "A30": ["USD", "Bond"],
        "A31": ["GBP", "Loan"],
        # V9: a blank Loans Currency is read as USD.
        "B30": ["USD", ""],
    }
    rows = workbench.query(LOCAL, {})["data"]["rows"]
    assert {row["currency"] for row in rows} == {"EUR"}


def test_currency_facets_match_the_workbench_query_grain(workbench):
    reply = http_routes.reply(
        SimpleNamespace(command="GET", headers={}),
        urlsplit("/connected/coverage/meta"),
        workbench,
        LOCAL,
    )
    assert reply.status == 200, reply.body
    meta = json.loads(reply.body)
    assert meta["data"]["currencies"] == ["EUR"]
    assert meta["data"].get("instrumentCurrencies") == ["GBP", "USD"]
    for currency, bloomberg in (("GBP", ["A31"]), ("USD", ["A30", "B30"])):
        query = {
            "snapshotRevision": meta["snapshotRevision"],
            "mode": "instruments",
            "filter": {"field": "currency", "op": "eq", "value": currency},
        }
        rows = workbench.query(LOCAL, query)["data"]["rows"]
        assert [row["rv"]["Bloomberg"] for row in rows] == bloomberg


def test_instrument_size_under_plain_header_has_no_million_scale(workbench):
    assert _instrument_csv(workbench, "rv.Size") == {
        "A30": ["250000000"],
        "A31": ["100000000"],
        "B30": ["0"],
    }


@pytest.mark.parametrize("workbench", ["Size ($Mn)"], indirect=True)
def test_instrument_size_under_million_header_keeps_the_written_unit(workbench):
    assert _instrument_csv(workbench, "rv.Size") == {
        "A30": ["250000000 USD millions"],
        "A31": ["100000000 USD millions"],
        "B30": ["0 USD millions"],
    }


def test_unwatched_sibling_does_not_match_representative_watch(workbench):
    watch = {"field": "rating.outlook_watch", "op": "in", "values": ["Watch negative"]}
    result = workbench.query(LOCAL, {"mode": "instruments", "filter": watch})
    assert [row["rv"]["Bloomberg"] for row in result["data"]["rows"]] == ["A30"]
    assert [row["key"] for row in workbench.query(LOCAL, {"filter": watch})["data"]["rows"]] == [
        "desk-000"
    ]


def test_monitor_reads_index_names_currency_and_written_measures(workbench):
    monitor = workbench.query(LOCAL, {})["data"]["monitor"]
    assert monitor["rvLoaded"]
    assert monitor["indexStatistics"] == [
        {"indexName": "US HY", "indexId": "USHY", "currency": "USD", "ytm": "6.5", "dm3y": "310"}
    ]


def test_issuer_key_filter_selects_only_the_linked_issuers_instruments(workbench):
    link = {"field": "issuer.key", "op": "eq", "value": "desk-000"}
    result = workbench.query(LOCAL, {"mode": "instruments", "filter": link})
    rows = result["data"]["rows"]
    assert {row["rv"]["Bloomberg"] for row in rows} == {"A30", "A31"}
    assert len({row["key"] for row in rows}) == 2
    assert {row["issuerKey"] for row in rows} == {"desk-000"}


def test_selected_tranche_export_keeps_the_linked_issuer_constraint(workbench):
    link = {"field": "issuer.key", "op": "eq", "value": "desk-000"}
    spec = {"mode": "instruments", "filter": link}
    rows = workbench.query(LOCAL, spec)["data"]["rows"]
    senior = next(row for row in rows if row["rv"]["Bloomberg"] == "A30")
    selection = {"field": "tranche.key", "op": "in", "values": [senior["key"]]}
    export, _ = workbench.export_csv(
        LOCAL,
        dict(
            spec,
            filter={"op": "and", "children": [link, selection]},
            columns=["rv.Bloomberg"],
        ),
    )
    assert list(csv.reader(io.StringIO(export.decode("utf-8-sig")))) == [["rv.Bloomberg"], ["A30"]]
