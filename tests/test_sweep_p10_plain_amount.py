"""A plain amount groups thousands in threes or not at all.

Oracle: AGENTS.md (exact amounts; the store mirrors the launcher's plain-number check): `1,0`,
`5,`, `12,34`, `1,,2` and `1,` are not amounts, so a table holding one is refused and named.
"""

import pytest

from deploy_workflow.credit_os import store

BRIDGE = "Chart data: EBITDA bridge"


def _bridge(opening: str, closing: str) -> dict:
    text = (
        f"## Findings\n\n### {BRIDGE}\n\n"
        "| Step | Amount | Add-Back ID | Reporting unit | Basis and limitation |\n"
        "|---|---|---|---|---|\n"
        f"| Opening | {opening} | Not applicable | US$m | Reported. |\n"
        f"| Closing | {closing} | Not applicable | US$m | Reported. |\n"
    )
    return store.reader_fields(store.sections_of(text))


@pytest.mark.parametrize("bad", ["1,0", "5,", "12,34", "1,,2", "1,"])
def test_a_malformed_thousands_separator_is_not_a_plain_amount(bad):
    assert not store.PLAIN_AMOUNT.fullmatch(bad)
    fields = _bridge(bad, bad)
    assert fields["charts"] == []
    assert fields["issue"] == f"{BRIDGE} is not in its fixed table"


@pytest.mark.parametrize("good", ["1,234", "12,345,678", "15", "-1,234.5", "0.5", "1234"])
def test_well_formed_amounts_stay_plain(good):
    assert store.PLAIN_AMOUNT.fullmatch(good)


def test_a_bridge_of_well_formed_amounts_is_drawn():
    fields = _bridge("1,234", "1,234")
    assert fields["issue"] is None
    assert len(fields["charts"]) == 1
