"""Frozen independent answer key for PR 1A-1: RV Book v2, legacy peer tabs, atomic cutover,
alias-normalized duplicate-header refusal, and durable tranche identity.

Derived from `docs/superpowers/specs/2026-12-05-coverage-workbench.md` (§3.1, §7 #5) and
`docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` (§3.1, §3.2). Independent of
production code. Production modules are imported inside tests. Implementer MUST NOT edit."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from rv_book_workbook import build_rv_book, csv_table

START = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)
UNIVERSE_HEADERS = [
    *("Company", "Borrower Name", "Industry", "Sector", "Desk Group", "Bloomberg", "FIGI"),
    *("Asset Class", "Loan Type", "Ranking", "Rating", "Currency", "Size ($Mn)", "Margin"),
    *("Coupon", "Maturity", "Next Call Date", "Bid", "Ask", "Δ 1M", "Mid YTM", "YTW"),
    *("Mid 3Y DM", "OAS", "Z-Spread"),
]
INDEX_V2_HEADERS = ["Index", "Currency", "Avg Price", "YTM", "3Y DM", "OAS", "Z-Spread"]
INDEX_V2_ROWS: list[list[Any]] = [
    ["US Loan Ba", "USD", Decimal("99.20"), Decimal("6.00"), 238, 240, 232],
    ["US Loan B", "USD", Decimal("96.10"), Decimal("8.05"), 462, 470, 458],
    ["US HY Ba", "USD", Decimal("98.50"), Decimal("6.25"), 260, 265, 255],
    ["US HY B", "USD", Decimal("95.40"), Decimal("8.40"), 490, 505, 488],
]


def _write_xlsx(path: Path, sheets: Sequence[tuple[str, Sequence[Sequence[Any]]]]) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r_idx, row in enumerate(rows, 1):
            for c_idx, value in enumerate(row, 1):
                if value is not None:
                    cell = ws.cell(row=r_idx, column=c_idx, value=value)
                    if isinstance(value, date):
                        cell.number_format = "yyyy-mm-dd"
    wb.save(str(path))
    return path


def _universe_rows(count: int, *, prefix: str = "Issuer") -> list[list[Any]]:
    fixed = ("Technology", "Software", "Enterprise SaaS")
    mid = ("Loan", "TLB", "1L Sr. Secd", "B2 / B", "USD")
    terms = (350, Decimal("7.25"), date(2030, 6, 15), date(2027, 6, 15))
    px = (Decimal("99.25"), Decimal("99.75"), Decimal("-0.375"), Decimal("7.10"), Decimal("6.85"))
    return [
        [
            f"{prefix} {i}",
            f"{prefix} {i} Holdco LLC",
            *fixed,
            f"SYNBBG{i:04d}",
            f"SYNFIGI{i:05d}",
            *mid,
            500 + i,
            *terms,
            *px,
            375 + i,
            425 + i,
            410 + i,
        ]
        for i in range(count)
    ]


def _legacy_software_sheet() -> tuple[str, list[list[Any]]]:
    table = csv_table("software")
    mat_idx = table[0].index("Maturity")
    rows: list[list[Any]] = [table[0]]
    for raw in table[1:]:
        parsed: list[Any] = list(raw)
        if parsed[mat_idx] and "-" in parsed[mat_idx]:
            parsed[mat_idx] = datetime.strptime(parsed[mat_idx], "%d-%b-%y").date()
        rows.append(parsed)
    return ("software", rows)


def _assert_step_a_legacy(desk: Any) -> None:
    from deploy_workflow.rv_book import RvValue

    book = desk.snapshot().book
    assert book is not None and book.schema_version == "legacy_multitab_v1"
    assert len(book.rows()) == 267 and book.tab("chemicals").tab_kind == "legacy_peer"
    groups = {t: book.tab(t).rows[0].values["Group"] for t in ("chemicals", "healthcare", "power")}
    assert groups == {
        "chemicals": RvValue("Specialty"),
        "healthcare": RvValue("Hospitals"),
        "power": RvValue("Power"),
    }


def _assert_step_b_mixed(desk: Any) -> None:
    book = desk.snapshot().book
    assert book is not None and book.schema_version == "two_tab_v2"
    assert [t.tab for t in book.tabs] == ["Universe"]
    assert (book.tab("Universe").tab_kind, len(book.rows()), book.header_changes()) == (
        "universe",
        50,
        (),
    )
    assert any("software" in note.casefold() for note in book.notices)


def _assert_step_c_v2(desk: Any, root: Path, clock: Any) -> Any:
    from deploy_workflow.rv_book import RvValue
    from react_frontend.market import RvDesk

    snap = desk.snapshot()
    book = snap.book
    assert book is not None
    assert (book.schema_version, book.workbook_as_of_date, book.date_source, len(book.rows())) == (
        "two_tab_v2",
        date(2026, 12, 5),
        "header",
        55,
    )
    first = book.tab("Universe").rows[0].values
    expected = {
        "OAS": RvValue(Decimal(425)),
        "Z-Spread": RvValue(Decimal(410)),
        "YTW": RvValue(Decimal("6.85")),
        "Coupon": RvValue(Decimal("7.25")),
        "Next Call Date": RvValue(date(2027, 6, 15)),
        "Industry": RvValue("Technology"),
        "Desk Group": RvValue("Enterprise SaaS"),
    }
    assert {k: first[k] for k in expected} == expected and first["OAS"] != first["Z-Spread"]
    idx_tab = book.tab("Index Statistics")
    assert (idx_tab.tab_kind, len(idx_tab.index_statistics)) == ("index", 1)
    idx_rows = idx_tab.index_statistics[0].rows
    assert len(idx_rows) == 4
    assert (idx_rows[0]["OAS"], idx_rows[0]["Z-Spread"]) == (
        RvValue(Decimal(240)),
        RvValue(Decimal(232)),
    )
    assert RvDesk(root, clock).snapshot().book == book
    return snap


@pytest.mark.parametrize("mixed_order", ["legacy_first", "universe_first"])
def test_atomic_migration_replay_legacy_to_mixed_to_v2_and_malformed_refusal(
    tmp_path: Path, mixed_order: str
) -> None:
    from deploy_workflow.market_file import MarketFileError
    from deploy_workflow.rv_book import read_rv_book
    from react_frontend.market import Options, RvDesk

    now = [START]
    root, book = tmp_path / "root", tmp_path / "live" / "rv-book.xlsx"
    desk = RvDesk(root, lambda: now[0])
    book.parent.mkdir()
    build_rv_book(book)
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    _assert_step_a_legacy(desk)

    uni_50 = ("Universe", [UNIVERSE_HEADERS, *_universe_rows(50, prefix="Mix")])
    sw_80 = _legacy_software_sheet()
    mixed_sheets = [sw_80, uni_50] if mixed_order == "legacy_first" else [uni_50, sw_80]
    shutil.copyfile(_write_xlsx(tmp_path / "mixed.xlsx", mixed_sheets), book)
    now[0] += HOUR
    desk.refresh_due()
    _assert_step_b_mixed(desk)

    v2_uni = (
        "Universe",
        [["Date", "2026-12-05"], [], UNIVERSE_HEADERS, *_universe_rows(55, prefix="V2")],
    )
    v2_idx = ("Index Statistics", [INDEX_V2_HEADERS, *INDEX_V2_ROWS])
    shutil.copyfile(_write_xlsx(tmp_path / "v2.xlsx", [v2_uni, v2_idx]), book)
    now[0] += HOUR
    desk.refresh_due()
    snap_c = _assert_step_c_v2(desk, root, lambda: now[0])

    bad_headers = [*UNIVERSE_HEADERS, "Mid YTM"]
    bad_rows = [[*row, Decimal("7.10")] for row in _universe_rows(5, prefix="Bad")]
    malformed = _write_xlsx(
        tmp_path / "malformed.xlsx", [sw_80, ("Universe", [bad_headers, *bad_rows])]
    )
    with pytest.raises(MarketFileError):
        read_rv_book(malformed, read_at=now[0])
    shutil.copyfile(malformed, book)
    now[0] += HOUR
    desk.refresh_due()
    status_d, snap_d = desk.admin_status(), desk.snapshot()
    assert status_d["last_error"] is not None and status_d["stale"] is True
    assert snap_d.book == snap_c.book and len(snap_d.book.rows()) == 55
    assert len(snap_d.book.tab("Index Statistics").index_statistics[0].rows) == 4


def test_banner_date_accepts_excel_date_and_rejects_slash_dates(tmp_path: Path) -> None:
    from deploy_workflow.rv_book import read_rv_book

    minimal_headers = ["Company", "Borrower Name", "Ranking", "Rating", "Maturity", "OAS"]
    minimal_row = ["Acme", "Acme Corp", "1L Sr. Secd", "B2 / B", date(2030, 1, 15), 425]
    excel_book = _write_xlsx(
        tmp_path / "excel_date.xlsx",
        [("Universe", [["Date", date(2026, 12, 5)], minimal_headers, minimal_row])],
    )
    parsed = read_rv_book(excel_book, read_at=START)
    assert (parsed.schema_version, parsed.workbook_as_of_date, parsed.date_source) == (
        "two_tab_v2",
        date(2026, 12, 5),
        "header",
    )
    assert len(parsed.rows()) == 1

    for idx, bad_date in enumerate(("05/12/2026", "15/12/2026")):
        slash_book = _write_xlsx(
            tmp_path / f"slash_{idx}.xlsx",
            [("Universe", [["Date", bad_date], minimal_headers, minimal_row])],
        )
        parsed_slash = read_rv_book(slash_book, read_at=START)
        assert (parsed_slash.workbook_as_of_date, parsed_slash.date_source) == (None, "read_time")


def test_alias_normalized_duplicate_bloomberg_header_is_refused(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError
    from deploy_workflow.rv_book import read_rv_book

    dup_headers = [
        *("Company", "Borrower Name", "Bloomberg", "Bloomberg ID"),
        *("Ranking", "Rating", "Maturity", "Bid"),
    ]
    dup_row = ["Acme", "Acme Corp", "SYN1", "SYN2", "1L Sr. Secd", "B2 / B", date(2030, 1, 15), 99]
    dup_universe = _write_xlsx(tmp_path / "dup_u.xlsx", [("Universe", [dup_headers, dup_row])])
    with pytest.raises(MarketFileError, match="Bloomberg"):
        read_rv_book(dup_universe, read_at=START)

    dup_legacy = build_rv_book(
        tmp_path / "dup_legacy.xlsx", extra_columns={"software": {"Bloomberg": {0: "SYN999"}}}
    )
    parsed_legacy = read_rv_book(dup_legacy, read_at=START)
    assert (parsed_legacy.tab("software").result, parsed_legacy.tab("software").rows) == (
        "header changed: repeated Bloomberg",
        (),
    )


def _mk_row(tab: str, line: int, borrower: str, extra: dict[str, Any] | None = None) -> Any:
    from deploy_workflow.rv_book import RvRow, RvValue

    base = {
        "Company": borrower,
        "Borrower Name": borrower,
        "FIGI": None,
        "Bloomberg": None,
        "Loan Type": "TLB",
        "Ranking": "1L Sr. Secd",
        "Maturity": date(2030, 6, 15),
    }
    return RvRow(tab, line, {k: RvValue(v) for k, v in {**base, **(extra or {})}.items()})


def test_tranche_identity_hierarchy_conflicts_and_line_invariance(tmp_path: Path) -> None:
    from deploy_workflow.rv_book import assign_tranche_identities, read_rv_book, tranche_identity

    d29, d31 = date(2029, 1, 1), date(2031, 1, 1)
    rows = (
        _mk_row("Universe", 2, "Alpha Corp", {"FIGI": "SYNFIGI0001", "Bloomberg": "SYNBBG0001"}),
        _mk_row("Universe", 3, "Beta Corp", {"Bloomberg": "SYNBBG0002"}),
        _mk_row("Universe", 4, "Gamma Corp", {"Bloomberg": "SYNBBG_DUP", "Maturity": d29}),
        _mk_row("Universe", 5, "Delta Corp", {"Bloomberg": "SYNBBG_DUP", "Maturity": d31}),
        _mk_row("Universe", 6, "Epsilon Corp"),
        _mk_row("Universe", 7, "Epsilon Corp"),
    )
    ids = assign_tranche_identities(rows)
    assert (ids[0].key, ids[0].kind) == ("SYNFIGI0001", "figi")
    assert (ids[1].key, ids[1].kind) == ("SYNBBG0002", "bloomberg_id")
    assert (ids[2].key, ids[2].kind) == (None, "id_conflict") and ids[2].reason
    assert (ids[3].key, ids[3].kind) == (None, "id_conflict") and ids[3].reason
    assert ids[4].kind == "unresolved_ephemeral" and str(ids[4].key).startswith("ephemeral:")
    assert ids[5].kind == "unresolved_ephemeral" and ids[5].key != ids[4].key

    moved = _mk_row("RenamedTab", 999, "Epsilon Corp")
    assert tranche_identity(moved, (moved,)).key == ids[4].key

    hdr = ["Company", "Borrower Name", "Bloomberg", "Ranking", "Rating", "Maturity", "Bid"]
    c_rows = [
        ["Gamma", "Gamma Corp", "SYNBBG_DUP", "1L Sr. Secd", "B2 / B", d29, 99],
        ["Delta", "Delta Corp", "SYNBBG_DUP", "1L Sr. Secd", "B2 / B", d31, 98],
    ]
    c_book = _write_xlsx(tmp_path / "conflict.xlsx", [("Universe", [hdr, *c_rows])])
    assert any("SYNBBG_DUP" in note for note in read_rv_book(c_book, read_at=START).notices)
