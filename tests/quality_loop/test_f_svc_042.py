"""D-SVC-002 / T-SVC-042-E02: two differing net leverage figures for one issuer are no figure."""

from react_frontend import coverage_peers as cp

GID = "FY/2024-Q3"


def test_two_differing_figures_are_no_figure() -> None:
    # SYNTHETIC, the reply's shape as tests/test_coverage_peers.py writes it. B states two
    # different net leverage figures in one period group; A names B as its CP-1C peer.
    names = ("A", "B", "C")
    issuers = [{"key": n, "name": n, "sector": "S"} for n in names]
    facts = [
        {"field": cp.NET_LEVERAGE, "issuer": n, "group": GID, "text": t, "gap": False, "row": None}
        for n, t in (("A", "4.0"), ("B", "3.0"), ("B", "6.0"), ("C", "5.0"))
    ]
    groups = {"groups": [{"id": GID, "members": [{"issuer": n} for n in names]}]}
    out = cp.peers_reply(issuers, facts, groups, dict.fromkeys(names, "B"), {"A": ["B"]})[GID]
    named = [(p["issuer"], p["netLeverage"]) for p in out["A"]["peers"] if p["named"]]
    filled = {key: [p["issuer"] for p in out[key]["peers"] if not p["named"]] for key in names}
    in_pool = [key for key, pool in filled.items() if "B" in pool]
    seen = (named, out["B"]["netLeverage"], in_pool)
    assert seen == ([("B", None)], None, []), (seen, filled)
