"""Answer key AK-L1..AK-L7 (docs/superpowers/specs/2026-12-07-last-items.md §1.4): the launcher
fields on ``Identity``. Expected values are the spec's rows and the content hashes recorded from
the context files at 799803503, before the fields existed. Do not edit them to pass."""

import json
from pathlib import Path
from typing import Any

import pytest

from deploy_vii.context import ContextRefused, load_context

ROOT = Path(__file__).resolve().parents[1]
NEW_KEYS = ("sector_l1", "sector_l2", "sponsors", "bloomberg_ticker", "loan_ids")
RECORDED = {  # AK-L1: content_hash() at 799803503
    "cases/context/primary-full.json": (
        "5de39983b23952cf5e36fa8fe18e3f76cdd93e53c1a53c719649da9df51dd748"
    ),
    "cases/context/research-minimal.json": (
        "033bbb2c1c43376ed86fe55a83d146e7fe616195425fa842bd887c6407d94e3e"
    ),
    "cases/cpdr-context-cutoff/context.json": (
        "29e7303b45052d4c8c97fec201b5a56f043f069b6cc956aa9c8998df209a6651"
    ),
}


def _context(**identity: Any) -> bytes:
    data = json.loads((ROOT / "cases/context/research-minimal.json").read_bytes())
    data["identity"].update(identity)
    return json.dumps(data).encode()


def _problems(**identity: Any) -> tuple[str, ...]:
    with pytest.raises(ContextRefused) as refused:
        load_context(_context(**identity))
    return refused.value.problems


def _paths(problems: tuple[str, ...]) -> set[str]:
    return {p.split(":", 1)[0] for p in problems}


@pytest.mark.parametrize("name", sorted(RECORDED))
def test_ak_l1_existing_context_files_keep_their_hash_and_gain_no_keys(name: str) -> None:
    context = load_context((ROOT / name).read_bytes())
    assert context.content_hash() == RECORDED[name]
    dumped = json.loads(context.model_dump_json())["identity"]
    assert not [key for key in NEW_KEYS if key in dumped]


def test_ak_l2_sector_follows_level_two_else_level_one() -> None:
    ok = load_context(
        _context(
            sector_l1="Industrials", sector_l2="Industrial Services", sector="Industrial Services"
        )
    )
    assert ok.identity.sector_l2 == "Industrial Services"
    assert _paths(
        _problems(sector_l1="Industrials", sector_l2="Industrial Services", sector="Industrials")
    ) == {"identity.sector"}
    only_l1 = load_context(_context(sector_l1="Industrials", sector="Industrials"))
    assert only_l1.identity.sector == "Industrials"


def test_ak_l3_level_two_must_sit_under_level_one() -> None:
    problems = _problems(sector_l1="Industrials", sector_l2="Media", sector="Media")
    assert _paths(problems) == {"identity.sector_l2"}


def test_ak_l4_level_two_needs_level_one() -> None:
    assert _paths(_problems(sector_l1="", sector_l2="Media")) == {"identity.sector_l2"}


def test_ak_l5_ticker_is_valid_for_an_unlisted_issuer() -> None:
    context = load_context(_context(ticker="NBH", listed_equity=False))
    assert (context.identity.ticker, context.identity.listed_equity) == ("NBH", False)


def test_ak_l6_sponsors_list_in_order_and_excludes_the_legacy_sponsor() -> None:
    names = ["Harbour Peak Capital", "Calder Partners"]
    context = load_context(_context(sponsors=names, sponsor=""))
    assert context.identity.sponsor_names() == tuple(names)
    assert json.loads(context.model_dump_json())["identity"]["sponsors"] == names
    assert _paths(_problems(sponsors=names, sponsor="Harbour Peak Capital")) == {"identity.sponsor"}
    assert _paths(_problems(sponsors=["A", " "], sponsor="")) == {"identity.sponsors[1]"}


def test_ak_l7_legacy_sponsor_reads_as_one_name_and_dumps_without_sponsors() -> None:
    context = load_context(_context(sponsor="Harbour Peak Capital"))
    assert context.identity.sponsor_names() == ("Harbour Peak Capital",)
    assert "sponsors" not in json.loads(context.model_dump_json())["identity"]
    assert load_context(_context(sponsor="")).identity.sponsor_names() == ()


def test_bloomberg_ticker_and_loan_ids_round_trip_and_refuse_bad_rows() -> None:
    loans = [{"bloomberg_id": "BL4471234", "figi": "BBG00NB1TLB1"}, {"figi": "BBG00NB1TLB2"}]
    context = load_context(_context(bloomberg_ticker="NBRG US Equity", loan_ids=loans))
    dumped = json.loads(context.model_dump_json())["identity"]
    assert dumped["bloomberg_ticker"] == "NBRG US Equity"
    assert dumped["loan_ids"][0] == {"bloomberg_id": "BL4471234", "figi": "BBG00NB1TLB1"}
    assert _paths(_problems(loan_ids=[{}])) == {"identity.loan_ids[0]"}
    assert _paths(_problems(loan_ids=[loans[0], loans[0]])) == {"identity.loan_ids[1]"}


def test_context_with_the_served_bics_key_is_refused() -> None:
    """The launcher must strip `bics` (served by /connected/context) before posting."""
    data = json.loads((ROOT / "cases/context/research-minimal.json").read_bytes())
    data["bics"] = {"l1": [], "l2ByL1": {}}
    with pytest.raises(ContextRefused) as refused:
        load_context(json.dumps(data).encode())
    assert "bics" in str(refused.value)


def test_loan_ids_differing_only_by_surrounding_space_are_a_repeat() -> None:
    loans = [{"bloomberg_id": "BL1"}, {"bloomberg_id": "BL1 "}]
    assert _paths(_problems(loan_ids=loans)) == {"identity.loan_ids[1]"}
