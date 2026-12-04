"""R17 parity round: the run state word the coverage reply carries (R17-18), levels only on typed
field ids (R17-23), another account's read of a shared screen (BR-6) and the library-key write
(BR-3). Expected words and statuses are written from the rulings."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from signal_app import Live

from deploy_workflow.accounts.screens import Store
from react_frontend import coverage
from tests.test_react_coverage import _snapshot
from tests.test_react_screens_http import SCREEN, _as

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
LEAD = {"module": "CP-2", "output": "o1", "sha256": "a" * 64, "line": 3, "text": "Credit view."}


def test_every_run_of_the_real_reply_carries_a_library_state_word() -> None:
    reply = coverage.coverage(_snapshot())
    assert reply is not None
    states = {run["state"] for issuer in reply["issuers"] for run in issuer["runs"]}
    assert states and states <= {"Delivered", "Unverified", "Partial", "Test preview"}


def test_a_preview_snapshot_reads_test_preview() -> None:
    snapshot = {**_snapshot(), "preview": {"reason": "read-only test preview"}}
    reply = coverage.coverage(snapshot)
    assert reply is not None
    assert {run["state"] for i in reply["issuers"] for run in i["runs"]} == {"Test preview"}


@pytest.mark.parametrize(
    ("record", "lead", "word"),
    [
        (
            {"pathway": "credit_snapshot"},
            None,
            "Unverified",
        ),  # not verified: the Library's Unverified (D-WCV-015, owner decision D174)
        ({"publicationVerified": True, "assessmentScope": "partial"}, LEAD, "Partial"),
        (
            {
                "publicationVerified": True,
                "assessmentScope": "standard",
                "pathway": "credit_snapshot",
            },
            LEAD,
            "Delivered",
        ),
        (
            {
                "publicationVerified": True,
                "assessmentScope": "standard",
                "pathway": "credit_snapshot",
            },
            None,
            "Partial",  # verified but no readable lead: not an issuer assessment
        ),
        (
            {"publicationVerified": True, "assessmentScope": "standard", "pathway": "custom"},
            LEAD,
            "Delivered",
        ),
        (
            {"publicationVerified": True, "assessmentScope": "standard", "pathway": "custom"},
            {**LEAD, "module": "CP-1B"},
            "Partial",
        ),
        (
            {
                "publicationVerified": True,
                "assessmentScope": "standard",
                "pathway": "earnings_update",
            },
            LEAD,
            "Partial",
        ),
    ],
)
def test_run_state_follows_the_library_rule(
    monkeypatch: pytest.MonkeyPatch, record: dict[str, Any], lead: Any, word: str
) -> None:
    monkeypatch.setattr(coverage, "lead_summary", lambda *_: lead)
    assert coverage.run_state({}, record, "k", preview=False) == word


def test_levels_on_market_measures_and_non_field_ids_are_400(tmp_path: Path) -> None:
    def level(field: str) -> dict[str, Any]:
        notify = {"membership": False, "levels": [{"field": field, "op": "below", "level": "4"}]}
        return {**SCREEN, "notify": notify}

    with Live(tmp_path, signed_in=True) as app:
        _, token = app.create_account_session("Mara A", "analyst")
        for bad in ("dm", "spread", "yield", "liquidity", "cp-1/leverage/net-debt-ebitda", "x"):
            assert _as(app, token, "/connected/screens", "POST", level(bad))[0] == 400, bad
        ok = level("cp-1/coverage-data/net-leverage")
        status, made = _as(app, token, "/connected/screens", "POST", ok)
        assert status == 200
        path = f"/connected/screens/{made['id']}"
        assert _as(app, token, path, "PUT", level("dm"))[0] == 400
        assert _as(app, token, path, "PUT", ok)[0] == 200


def test_another_accounts_read_omits_notify_and_the_admin_desk_mark_keeps_it(
    tmp_path: Path,
) -> None:
    notify = {
        "membership": True,
        "levels": [{"field": "cp-1/coverage-data/net-leverage", "op": "below", "level": "4"}],
        "news": False,
    }
    with Live(tmp_path, signed_in=True) as app:
        _, mara = app.create_account_session("Mara A", "analyst")
        _, other = app.create_account_session("Other B", "analyst")
        _, admin = app.create_account_session("Admin C", "admin")
        body = {**SCREEN, "shared": True, "notify": notify}
        _, made = _as(app, mara, "/connected/screens", "POST", body)
        assert made["notify"] == notify
        path = f"/connected/screens/{made['id']}"
        seen = _as(app, other, "/connected/screens")[1]["screens"][0]
        assert "notify" not in seen and seen["name"] == "Mine"
        read = _as(app, admin, "/connected/screens")[1]["screens"][0]
        assert "notify" not in read
        status, marked = _as(app, admin, path, "PUT", {**read, "deskDefault": True})
        assert status == 200 and marked["deskDefault"] is True and "notify" not in marked
        stored = Store(app.accounts_dir).to_evaluate()[0]["screen"]
        assert stored["notify"] == notify  # the owner's levels are untouched
        assert _as(app, mara, "/connected/screens")[1]["screens"][0]["notify"] == notify
        assert json.dumps(stored["filters"])  # the record is intact


def test_set_library_key_writes_only_the_key_when_a_rename_lands_first(tmp_path: Path) -> None:
    from contextlib import closing

    from deploy_workflow.signal import issuers, store

    with closing(store.open_db(tmp_path)) as db:
        one = issuers.add_issuer(db, issuers.Form("Acme Holdings Inc", ()), "Mara L")
    real_get = issuers.get
    calls = {"n": 0}

    def racing_get(db: Any, issuer_id: int) -> Any:
        found = real_get(db, issuer_id)
        calls["n"] += 1
        if calls["n"] == 1:  # the lookup before the write: another writer commits a rename now
            with closing(store.open_db(tmp_path)) as other:
                form = issuers.Form("Acme Holdings Renamed", found.aliases, found.cik, None)
                issuers.edit_issuer(other, issuer_id, form, "another writer")
        return found

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(issuers, "get", racing_get)
        with closing(store.open_db(tmp_path)) as db:
            issuers.set_library_key(db, one, "id:acme")
    with closing(store.open_db(tmp_path)) as db:
        after = issuers.get(db, one)
    assert (after.name, after.library_key) == ("Acme Holdings Renamed", "id:acme")


@pytest.mark.parametrize("market", [None, {"readAt": None, "instruments": [], "issuers": {}}])
def test_a_rating_screen_is_skipped_without_a_market_read(market: Any) -> None:
    from react_frontend import screens

    screen = {
        "id": "s",
        "name": "S",
        "periodGroup": None,
        "filters": {
            "rating": {"basis": "composite", "values": ["NR"]}, "sector": [], "tenor": [],
            "ranges": {}, "trend": None, "pathway": [], "state": [], "news7d": False,
        },
        "notify": {"membership": True, "levels": [], "news": False},
    }  # fmt: skip
    reply = {
        "issuers": [{"key": "a", "name": "A", "runs": [{}]}],
        "fields": [], "facts": [], "periodGroups": {"groups": [], "opens": None}, "market": market,
    }  # fmt: skip
    assert screens.evaluate(screen, reply, {}, None, NOW) is None
