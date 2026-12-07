"""D277 and D291 regressions for native RV alerts across reads."""

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from test_screens_v2_evaluator_answer_key import _v2_screen

from deploy_workflow.rv_book import RvBookRead, RvRow, RvValue, TabRead
from react_frontend.coverage_engine import live_market
from react_frontend.coverage_engine.screens_v2_eval import _notes, _state
from react_frontend.market import Snapshot

ISSUER = "id:alpha"
NAME = "Alpha Holdings"
FIELD = "rv.mid_3y_dm"
NOW = datetime(2026, 12, 5, tzinfo=UTC)
PUBLICATION = {
    "catalogue": {"real": [{"id": "alpha-run", "name": NAME}]},
    "workspace": {"runs": {"alpha-run": {"folder": "alpha-run", "issuerKey": ISSUER}}},
}
SCREEN = _v2_screen(
    {"kind": "all"},
    subView="instruments",
    notify={
        "membership": False,
        "levels": [{"field": FIELD, "op": "above", "level": "400"}],
        "news": False,
    },
)


def _read(rows: tuple[RvRow, ...], *, screen: dict = SCREEN) -> dict:
    tab = TabRead("Universe", "read", rows, {}, False, NOW, (), ())
    snapshot = Snapshot(NOW.isoformat(), False, book=RvBookRead(NOW, (tab,)))
    rows, _ = live_market.market_fields(PUBLICATION, snapshot, ())
    fields = rows[ISSUER]
    issuer = dict(fields, key=ISSUER, name=NAME, runState="Delivered")
    return json.loads(json.dumps(_state(screen, (issuer,), {}, None)))


def _tranche(line: int, column: str, identifier: str, spread: int) -> RvRow:
    return RvRow(
        "Universe",
        line,
        {
            "Borrower Name": RvValue(NAME),
            "Ranking": RvValue("1L"),
            column: RvValue(identifier),
            "Mid 3Y DM": RvValue(Decimal(spread)),
        },
    )


@pytest.mark.parametrize(
    ("column", "first", "second"),
    (("FIGI", "BBG000ALPHA1", "BBG000ALPHA2"), ("Bloomberg", "ALPHA1", "ALPHA2")),
)
def test_row_swap_is_silent_and_same_instrument_crossing_alerts_once(
    column: str, first: str, second: str
) -> None:
    baseline = _read((_tranche(2, column, first, 300), _tranche(3, column, second, 500)))
    swapped = _read((_tranche(2, column, second, 500), _tranche(3, column, first, 300)))
    crossed = _read((_tranche(2, column, second, 500), _tranche(3, column, first, 450)))

    assert list(_notes(SCREEN, swapped, baseline, {})) == []
    assert list(_notes(SCREEN, crossed, swapped, {})) == [
        {
            "kind": "level",
            "issuer": ISSUER,
            "issuerName": NAME,
            "message": f"{FIELD} 450 bps, crossed above 400 bps",
        }
    ]
    assert list(_notes(SCREEN, crossed, crossed, {})) == []


@pytest.mark.parametrize(
    ("column", "first", "second"),
    (("FIGI", "BBG000ALPHA1", "BBG000ALPHA2"), ("Bloomberg", "ALPHA1", "ALPHA2")),
)
def test_issuer_row_swap_is_silent_and_same_representative_crossing_alerts_once(
    column: str, first: str, second: str
) -> None:
    screen = {**SCREEN, "subView": "issuers"}
    baseline = _read(
        (_tranche(2, column, first, 300), _tranche(3, column, second, 500)), screen=screen
    )
    swapped = _read(
        (_tranche(2, column, second, 500), _tranche(3, column, first, 300)), screen=screen
    )
    crossed = _read(
        (_tranche(2, column, first, 450), _tranche(3, column, second, 500)), screen=screen
    )

    assert list(_notes(screen, swapped, baseline, {})) == []
    assert list(_notes(screen, crossed, baseline, {})) == [
        {
            "kind": "level",
            "issuer": ISSUER,
            "issuerName": NAME,
            "message": f"{FIELD} 450 bps, crossed above 400 bps",
        }
    ]
    assert list(_notes(screen, crossed, crossed, {})) == []


def test_issuer_rv_crossing_without_a_representative_alerts_once() -> None:
    screen = {**SCREEN, "subView": "issuers"}
    issuer = {"key": ISSUER, "name": NAME, "runState": "Delivered", "tranches": []}
    baseline = _state(screen, (dict(issuer, rv={"mid_3y_dm": 300}),), {}, None)
    crossed = _state(screen, (dict(issuer, rv={"mid_3y_dm": 450}),), {}, None)

    assert list(_notes(screen, crossed, baseline, {})) == [
        {
            "kind": "level",
            "issuer": ISSUER,
            "issuerName": NAME,
            "message": f"{FIELD} 450 bps, crossed above 400 bps",
        }
    ]
    assert list(_notes(screen, crossed, crossed, {})) == []


@pytest.mark.parametrize("identifier", ("", "BBG000ALPHA1"))
@pytest.mark.parametrize("sub_view", ("issuers", "instruments"))
def test_unresolved_or_duplicate_ids_do_not_link_rows_across_reads(
    identifier: str, sub_view: str
) -> None:
    screen = {**SCREEN, "subView": sub_view}
    baseline = _read(
        (_tranche(2, "FIGI", identifier, 300), _tranche(3, "FIGI", identifier, 500)), screen=screen
    )
    swapped = _read(
        (_tranche(2, "FIGI", identifier, 500), _tranche(3, "FIGI", identifier, 300)), screen=screen
    )

    assert list(_notes(screen, swapped, baseline, {})) == []


def test_older_issuer_baseline_without_identity_establishes_a_new_baseline() -> None:
    screen = {**SCREEN, "subView": "issuers"}
    first = _read((_tranche(2, "FIGI", "BBG000ALPHA1", 300),), screen=screen)
    old = {k: first[k] for k in ("group", "members", "names", "periods", "stories", "values")}
    crossed = _read((_tranche(2, "FIGI", "BBG000ALPHA1", 450),), screen=screen)

    assert list(_notes(screen, crossed, old, {})) == []
    assert list(_notes(screen, crossed, crossed, {})) == []


def test_issuer_only_baseline_does_not_claim_an_instrument_crossing() -> None:
    baseline = _read((_tranche(2, "FIGI", "BBG000ALPHA1", 300),))
    del baseline["legValues"], baseline["matchedLegs"]
    different_leg = _read((_tranche(2, "FIGI", "BBG000ALPHA2", 500),))

    assert list(_notes(SCREEN, different_leg, baseline, {})) == []
