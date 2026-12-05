"""R15-7 peers: the X / P1..P6 key is copied by hand from the brief."""

from __future__ import annotations

from react_frontend import coverage_peers as cp

# name: (net leverage, sector, rating bucket) -- hand key; P6 has no figure.
KEY = {
    "X": ("4.0", "A", "B"),
    "P1": ("4.5", "A", "B"),
    "P2": ("4.1", "A", "BB"),
    "P3": ("4.0", "C", "B"),
    "P4": ("6.0", "A", "B"),
    "P5": ("4.0", "C", "CCC"),
    "P6": (None, "A", "B"),
}
GID = "FY/2024-Q3"


def _inputs(names: list[str]) -> tuple[list, list, dict, dict]:
    issuers = [{"key": n, "name": n, "sector": KEY[n][1]} for n in names]
    facts = [
        {
            "field": cp.NET_LEVERAGE,
            "issuer": n,
            "group": GID,
            "text": KEY[n][0],
            "gap": False,
            "row": None,
        }
        for n in names
        if KEY[n][0] is not None
    ]
    groups = {"groups": [{"id": GID, "members": [{"issuer": n} for n in names]}]}
    return issuers, facts, groups, {n: KEY[n][2] for n in names}


def test_peers_of_x_are_p1_p4_p2() -> None:
    issuers, facts, groups, buckets = _inputs(list(KEY))
    out = cp.peers_reply(issuers, facts, groups, buckets, {})[GID]["X"]
    assert [p["issuer"] for p in out["peers"]] == ["P1", "P4", "P2"]
    assert out["computed"] is True and out["fewer"] is False
    assert out["peers"][0]["netLeverage"] == "4.5"


def test_named_peers_come_first_and_fewer_is_stated() -> None:
    issuers, facts, groups, buckets = _inputs(["X", "P1", "P5"])
    out = cp.peers_reply(issuers, facts, groups, buckets, {"X": ["p5", "Nobody"]})[GID]["X"]
    assert [(p["issuer"], p["named"]) for p in out["peers"]] == [("P5", True), ("P1", False)]
    assert out["fewer"] is True


def test_alias_matches_exactly_and_no_fuzzy() -> None:
    issuers, facts, groups, buckets = _inputs(["X", "P1", "P2", "P3"])
    issuers[1]["aliases"] = ["peer one ltd"]
    out = cp.peers_reply(issuers, facts, groups, buckets, {"X": ["Peer One Ltd", "P"]})[GID]["X"]
    assert out["peers"][0] == {"issuer": "P1", "name": "P1", "named": True, "netLeverage": "4.5"}


def test_named_peers_read_from_cp1c_table() -> None:
    table = {
        "type": "table",
        "headers": ["Peer", "Comparability"],
        "rows": [
            {"cells": ["Borrower", "Comparable"]},
            {"cells": ["P1", "Comparable"]},
            {"cells": ["P2", "Not comparable"]},
            {"cells": ["P3", "Excluded"]},
            {"cells": ["P4", "Partly comparable"]},
        ],
    }
    assert cp.named_peers([{"heading": "Peer universe", "blocks": [table]}]) == ["P1", "P4"]
    assert cp.named_peers([]) == []


def test_named_peers_read_the_older_peer_universe_register() -> None:
    """Hand-copied from the TransDigm CP-1C `T4.1 Peer universe register` (R15-21)."""
    table = {
        "type": "table",
        "headers": ["Entity Name", "Peer Category Label", "Source of Selection"],
        "rows": [
            {"cells": ["TransDigm Group Incorporated (borrower)", "Borrower/Issuer", "x"]},
            {"cells": ["StandardAero, Inc.", "Sector Peer", "Research questions TDR.4-TDR.6"]},
            {"cells": ["HEICO Corporation", "Sector Peer", "Research questions TDR.4-TDR.6"]},
            {"cells": ["Karman; Signia Aerospace", "Excluded/Not Comparable", "search"]},
        ],
    }
    sections = [{"heading": "T4.1 Peer universe register", "blocks": [table]}]
    assert cp.named_peers(sections) == ["StandardAero, Inc.", "HEICO Corporation"]


def test_unclassified_sector_is_not_stated_and_never_matches() -> None:
    issuers, facts, groups, buckets = _inputs(["X", "P1", "P4"])
    for issuer in issuers:  # X and P4 both carry the store's stand-in; P1 states sector A.
        issuer["sector"] = "Unclassified" if issuer["key"] != "P1" else "A"
    issuers[0]["sector"] = "Unclassified"
    out = cp.peers_reply(issuers, facts, groups, buckets, {})[GID]["X"]
    # 4.0: P1 4.5 (0.5) then P4 6.0 (2.0) by leverage; P4's placeholder gives it no sector edge.
    assert [p["issuer"] for p in out["peers"]] == ["P1", "P4"]
    issuers[1]["sector"] = "unclassified "
    issuers[2]["sector"] = ""
    assert not cp.sector_stated("Unclassified") and not cp.sector_stated(" ")
    assert cp.sector_stated("Airlines")


def test_one_figure_written_twice_still_stands_and_words_beside_it_are_dropped() -> None:
    # P1 writes the same number twice, in two spellings: one figure. P2 writes a number and words
    # for the field: the words are no figure, so its number stands, as the saved screens read it.
    # P6 writes words only: no figure.
    issuers, facts, groups, buckets = _inputs(["X", "P1", "P2", "P6"])
    facts += [
        {**facts[1], "text": "4.50"},
        {**facts[2], "text": "not meaningful"},
        {**facts[2], "text": "(n.m.)"},
        {**facts[1], "issuer": "P6", "text": "n.m."},
    ]
    out = cp.peers_reply(issuers, facts, groups, buckets, {})[GID]
    # X is 4.0, sector A, bucket B: P1 shares both; P2 (4.1) is bucket BB, so it comes second.
    assert [(p["issuer"], p["netLeverage"]) for p in out["X"]["peers"]] == [
        ("P1", "4.5"),
        ("P2", "4.1"),
    ]
    assert out["P1"]["netLeverage"] == "4.5" and out["P2"]["netLeverage"] == "4.1"
    assert out["P6"]["netLeverage"] is None
