"""D-WCV-015 on Coverage (owner decision D174): a run whose publication is not verified reads
Unverified in the coverage reply and in saved screens. Expected words and members are written from
the decision, not computed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from signal_app import Live

from react_frontend import coverage, screens
from tests.test_react_coverage import _snapshot
from tests.test_react_screens_http import SCREEN, _as
from tests.test_screens_membership_cases import _BASE


@pytest.mark.parametrize("flag", [{}, {"publicationVerified": False}])
def test_an_unverified_publication_reads_unverified(flag: dict[str, Any]) -> None:
    record = {"pathway": "credit_snapshot", **flag}
    assert coverage.run_state({}, record, "k", preview=False) == "Unverified"
    assert coverage.run_state({}, record, "k", preview=True) == "Test preview"


def test_a_saved_delivered_filter_keeps_an_unverified_run_out() -> None:
    reply = coverage.coverage(_snapshot())  # no run of this publication is verified
    assert reply is not None
    everyone = {issuer["key"] for issuer in reply["issuers"]}

    def kept(*states: str) -> set[str]:
        screen = {"periodGroup": None, "filters": {**_BASE, "state": list(states)}}
        return screens.members(screen, reply, None)

    assert kept("Delivered") == set()
    assert kept("Unverified") == everyone != set()
    # A screen saved with the old words only gains nothing and loses only the unverified runs.
    assert kept("Delivered", "Partial", "Test preview") == set()


def test_a_screen_saves_and_reads_back_old_and_new_state_words(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        _, token = app.create_account_session("Mara A", "analyst")
        for words in (["Delivered"], ["Delivered", "Unverified"]):
            body = {**SCREEN, "filters": {"state": words}}
            status, made = _as(app, token, "/connected/screens", "POST", body)
            assert status == 200
            assert made["filters"]["state"] == words
