"""R15 end to end: the Coverage reply built in-process from an admitted publication and a market
snapshot. Entry shapes are hand-copied from the retained preview publication; expected values
are the brief's keys (R15-4, R15-6, R15-20)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from deploy_workflow.market_file import read_market_file
from react_frontend import coverage
from react_frontend.market import DEFAULT_BANDS, Snapshot

CSV = Path(__file__).parent / "fixtures" / "coverage" / "m3-synthetic-market.csv"


class _Desk:
    """The two reads the service makes of the market desk, over a fixed snapshot."""

    def __init__(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot

    def snapshot(self) -> Snapshot:
        return self._snapshot

    def bands(self) -> dict[str, tuple[float, float]]:
        return dict(DEFAULT_BANDS)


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


def test_reply_carries_market_ratings_peers_and_no_path() -> None:
    publication = _publication()
    before = copy.deepcopy(publication)
    desk = _Desk(Snapshot("2026-12-01T12:00:00+00:00", False, read_market_file(CSV)))
    reply = coverage.coverage(publication, desk=desk)  # type: ignore[arg-type]
    assert reply is not None and reply["market"] is not None
    rating = reply["market"]["issuers"]
    assert rating["id:northbridge"]["composite"] == "B"  # the market row's B1 / B
    assert rating["id:northbridge"]["source"] == "market"
    assert rating["id:vsat"]["composite"] == "NR"
    assert "peers" in reply
    text = json.dumps(reply)
    assert str(CSV) not in text and "m3-synthetic" not in text and ".csv" not in text
    assert publication == before  # the cached publication is not mutated


def test_without_a_desk_market_is_null_and_run_start_rating_is_not_sent_as_market() -> None:
    reply = coverage.coverage(_publication())
    assert reply is not None and reply["market"] is None
