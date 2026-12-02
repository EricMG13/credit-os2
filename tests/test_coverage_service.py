"""R15 end to end: the Coverage reply built in-process from an admitted publication and a market
snapshot. Entry shapes are hand-copied from the retained preview publication; expected values
are the brief's keys (R15-4, R15-6, R15-20)."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book

from react_frontend import coverage
from react_frontend.market import Desk, Options

BOOK_NAME = "synthetic-rv-book.xlsx"
KESTREL = "Kestrel Ridge Finco Inc"  # the borrower of telecoms lines 17 and 18 of the built book


def _desk(root: Path, *, read: bool) -> Desk:
    """A real desk over a tmp dir; with `read` it has read a built RV workbook once, and the
    Admin alias links Northbridge to the Kestrel borrower (G-21: the flat CSV is gone)."""
    desk = Desk(root, lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
    if read:
        folder = root / "books"
        folder.mkdir(parents=True, exist_ok=True)
        rated = {(row, "Ratings"): "B1 / B" for row in (15, 16)}  # lines 17 and 18
        book = build_rv_book(folder / BOOK_NAME, edits={"telecoms": rated})
        desk.configure(Options(path=str(book), interval_minutes=60, enabled=True))
        desk.refresh_due()
        desk.set_aliases([{"name": "Northbridge Synthetic Group", "borrower_name": KESTREL}])
    return desk


def _publication() -> dict[str, Any]:
    def run(folder: str, issuer: str, terms: list[str]) -> dict[str, Any]:
        return {
            "folder": folder,
            "issuerKey": issuer,
            "pathway": "credit_snapshot",
            "requested": ["CP-0", "CP-1"],
            "sector": None,
            "issuerTerms": terms,
            "modules": {},
        }

    moodys = {
        "label": "B1",
        "agency": "Moody's",
        "scope": "issuer",
        "outlook": "",
        "date": "2025-02-28",
    }
    return {
        "catalogue": {
            "real": [
                {
                    "id": "nb1",
                    "name": "Northbridge Synthetic Group",
                    "date": "2025-03-31",
                    "ratings": [moodys],
                },
                {
                    "id": "vs1",
                    "name": "VIASAT INC",
                    "ticker": "VSAT",
                    "date": "2026-11-05",
                    "ratings": [],
                },
            ]
        },
        "workspace": {
            "runs": {
                "nb1": run("nb1", "id:northbridge", ["Northbridge Synthetic Group", "northbridge"]),
                "vs1": run("vs1", "id:vsat", ["VIASAT INC", "vsat"]),
            },
            "outputs": {},
            "handoffs": {},
        },
    }


def test_reply_carries_market_ratings_peers_and_no_path(tmp_path: Path) -> None:
    publication = _publication()
    before = copy.deepcopy(publication)
    desk = _desk(tmp_path, read=True)
    reply = coverage.coverage(publication, desk=desk, signal_root=tmp_path)
    assert reply is not None and reply["market"] is not None
    assert reply["market"]["readAt"] == "2026-12-01T12:00:00+00:00"
    rating = reply["market"]["issuers"]
    assert (
        rating["id:northbridge"]["composite"] == "B"
    )  # G-21: the RV row's "B1 / B" (Moody's, S&P)
    assert rating["id:northbridge"]["source"] == "market"
    assert rating["id:vsat"]["composite"] == "NR"
    assert reply["peers"] == {}  # no issuer states a period, so no group and no peers
    text = json.dumps(reply)
    for leak in (str(tmp_path), BOOK_NAME, ".xlsx", ".sqlite"):
        assert leak not in text
    assert publication == before  # the cached publication is not mutated


def test_without_a_desk_market_is_null_and_peers_still_answer() -> None:
    reply = coverage.coverage(_publication())
    assert reply is not None and reply["market"] is None
    assert reply["peers"] == {}


def test_desk_before_any_read_falls_back_to_the_run_start_rating(tmp_path: Path) -> None:
    reply = coverage.coverage(
        _publication(), desk=_desk(tmp_path, read=False), signal_root=tmp_path
    )
    assert reply is not None and reply["market"] is not None
    nb = reply["market"]["issuers"]["id:northbridge"]  # Moody's B1 entered 2025-02-28 -> B+
    assert (nb["composite"], nb["source"]) == ("B+", "entered at run start")
    assert nb["agencies"] == [{"agency": "Moody's", "rating": "B1", "date": "2025-02-28"}]
    assert "reason" not in reply["market"]["issuers"]["id:vsat"]  # none entered is not a refusal


def test_a_refused_context_says_so_instead_of_a_bare_nr(tmp_path: Path) -> None:
    publication = _publication()
    publication["catalogue"]["issues"] = ["vs1: context not used (not valid JSON)"]
    reply = coverage.coverage(publication, desk=_desk(tmp_path, read=False), signal_root=tmp_path)
    assert reply is not None and reply["market"] is not None
    vsat = reply["market"]["issuers"]["id:vsat"]
    assert (vsat["composite"], vsat["source"], vsat["reason"]) == ("NR", None, "context not read")
    assert "reason" not in reply["market"]["issuers"]["id:northbridge"]


def test_peers_rate_bucket_falls_back_to_the_run_start_composite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def spy(*args: Any) -> dict[str, Any]:
        seen["buckets"] = args[3]
        return {}

    monkeypatch.setattr(coverage.coverage_peers, "peers_reply", spy)
    assert coverage.coverage(_publication()) is not None  # preview: no desk, no market
    assert seen["buckets"] == {"id:northbridge": "B", "id:vsat": "NR"}  # B+ -> bucket B


def test_placeholder_sector_is_sent_as_null() -> None:
    publication = _publication()
    publication["workspace"]["runs"]["nb1"]["sector"] = "Unclassified"
    publication["workspace"]["runs"]["vs1"]["sector"] = "Satellites"
    reply = coverage.coverage(publication)
    assert reply is not None
    assert {i["key"]: i["sector"] for i in reply["issuers"]} == {
        "id:northbridge": None,
        "id:vsat": "Satellites",
    }


def test_a_desk_store_error_sends_market_null_and_the_rest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import sqlite3

    class Broken:
        def snapshot(self) -> None:
            raise sqlite3.DatabaseError("database disk image is malformed")

    with caplog.at_level("ERROR"):
        reply = coverage.coverage(_publication(), desk=Broken(), signal_root=Path("."))  # type: ignore[arg-type]
    assert reply is not None
    assert reply["market"] is None and reply["marketError"] == "market data unavailable"
    assert [i["key"] for i in reply["issuers"]] == ["id:northbridge", "id:vsat"]
    assert "malformed" in caplog.text


def test_a_signal_store_error_sends_market_null_and_the_rest(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R15-31: the Signal store's StoreError is a market-side store error like sqlite's."""
    from deploy_workflow.signal.store import StoreError

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise StoreError("signal store was not made by this build")

    monkeypatch.setattr(coverage.market_desk, "issuer_identities", refuse)
    desk = Desk(tmp_path, lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
    with caplog.at_level("ERROR"):
        reply = coverage.coverage(_publication(), desk=desk, signal_root=tmp_path)
    assert reply is not None
    assert reply["market"] is None and reply["marketError"] == "market data unavailable"
    assert [i["key"] for i in reply["issuers"]] == ["id:northbridge", "id:vsat"]
    assert "signal store" in caplog.text
