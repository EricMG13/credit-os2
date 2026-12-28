"""D-SVC-001, the edges of "a figure in another unit is no prior": the same unit still crosses,
and a prior whose unit is not recorded is not compared, and the log says so."""

import logging
from typing import Any

import pytest
from quality_loop.test_f_svc_052 import REVENUE, _reply, _screen

from react_frontend import screens

SCREEN = _screen(REVENUE, "500")


def _levels(reply: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    found = screens.evaluate(SCREEN, reply, {}, baseline)
    assert found is not None
    return [note["message"] for note in found[1] if note["kind"] == "level"]


def _baseline(reply: dict[str, Any]) -> dict[str, Any]:
    found = screens.evaluate(SCREEN, reply, {}, None)
    assert found is not None
    return found[0]


def test_the_same_unit_still_crosses() -> None:
    first = _baseline(_reply(REVENUE, "900", "GBPm"))
    assert first["units"] == {REVENUE: {"a": "GBPm"}}
    assert _levels(_reply(REVENUE, "450", "GBPm"), first) == [
        "revenue 450 GBPm, crossed below 500 GBPm"
    ]


def test_one_figure_stated_in_two_units_is_no_prior() -> None:
    both = _reply(REVENUE, "900", "GBPm")
    both["facts"].append({**both["facts"][0], "unit": "US$m"})
    assert _levels(_reply(REVENUE, "450", "GBPm"), _baseline(both)) == []


def test_a_baseline_with_no_units_is_no_prior_and_the_log_says_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    old = _baseline(_reply(REVENUE, "900", "GBPm"))
    del old["units"]  # as a baseline stored before units were kept
    now = _reply(REVENUE, "450", "GBPm")
    assert _levels(now, old) == []
    with caplog.at_level(logging.INFO, logger=screens.__name__):
        screens._log_cut_over("s1", SCREEN, old)
        screens._log_cut_over("s1", SCREEN, _baseline(now))  # units kept: nothing to say
    said = (
        "Screen s1: its baseline records no units for its level figures; no level crossing is "
        "measured against it."
    )
    assert [r.getMessage() for r in caplog.records] == [said]
