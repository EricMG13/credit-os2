"""Own tests for the RV desk's store, migration, decoding and paths (S4 Phase B, T5a1).

What `test_rv_desk_answer_key.py` (K5a1) does not cover. Expected values are written here from the
plan's rules, not read from production output. Threads wait on events with timeouts of at most
5 seconds.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
LINKS_REFUSED = "Market file paths cannot use links."


def _clock() -> datetime:
    return START


def _desk(root: Path) -> Any:
    from react_frontend.market import RvDesk

    return RvDesk(root, _clock)


def _options(path: Path, enabled: bool = True) -> Any:
    from react_frontend.market import Options

    return Options(str(path), 60, enabled)


def _store(root: Path) -> Path:
    return root / "_engine" / "market.sqlite"


# --- The post-open link check, and the path-check order --------------------------------------------


def test_read_market_file_refuses_a_file_with_a_second_hard_link(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError, read_market_file

    flat = tmp_path / "desk.csv"
    flat.write_text("Instrument\r\n", encoding="utf-8")
    os.link(flat, tmp_path / "other-name.csv")
    with pytest.raises(MarketFileError) as refused:
        read_market_file(flat)
    assert str(refused.value) == LINKS_REFUSED
    assert str(tmp_path) not in str(refused.value)


def test_the_open_refuses_a_second_link_even_when_validation_is_skipped(tmp_path: Path) -> None:
    from deploy_workflow import market_file

    book = build_rv_book(tmp_path / "book.xlsx")
    os.link(book, tmp_path / "second.xlsx")
    with pytest.raises(market_file.MarketFileError) as refused:
        market_file._read_bytes(book)
    assert str(refused.value) == LINKS_REFUSED


def test_a_csv_is_refused_with_the_xlsx_text_before_any_other_check(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError, validate_rv_book_path

    for value in (tmp_path / "missing.csv", "relative.CSV", tmp_path / "up" / ".." / "a.Csv"):
        with pytest.raises(MarketFileError) as refused:
            validate_rv_book_path(value)
        assert str(refused.value) == "Use an XLSX workbook as the RV book."
