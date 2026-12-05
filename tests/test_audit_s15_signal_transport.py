"""S15.1 audit tests: E-SG-11 (a non-object body on a bodiless write route) and E-SG-13 (the issuer
edit line after a CIK change)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from signal_app import Live, short_folder
from test_react_frontend_signal import rows, seed
from test_signal_issuer_cli import run


@pytest.fixture
def seeded() -> Iterator[Path]:
    with short_folder() as name:
        seed(Path(name))
        yield Path(name)


@pytest.mark.parametrize("sent", ["[1]", '"Dana"', "3", "null", "true"])
@pytest.mark.parametrize("route", ["/api/topics/1/follow", "/api/stories/1/save"])
def test_a_non_object_body_on_a_route_that_needs_none_is_400_and_writes_nothing(
    seeded: Path,
    sent: str,
    route: str,
) -> None:
    with Live(seeded, signed_in=True) as app:
        _, token = app.create_account_session("Test Analyst", "analyst")
        cookie = f"credit_os_session={token}"
        status, _, body = app.call("POST", route, raw=sent.encode(), cookie=cookie)
        assert status == 400, (route, sent, body)
        assert body == {"error": "the request body must be a JSON object"}
        assert rows(seeded, "SELECT user_name, topic_id FROM topic_follows") == []
        assert rows(seeded, "SELECT * FROM saves") == []


def test_an_empty_body_and_an_object_body_are_still_accepted_on_follow(
    seeded: Path,
) -> None:
    with Live(seeded, signed_in=True) as app:
        _, token = app.create_account_session("Test Analyst", "analyst")
        cookie = f"credit_os_session={token}"
        assert app.call("POST", "/api/topics/1/follow", cookie=cookie)[0] == 200
        assert app.call("POST", "/api/topics/1/follow", raw=b"{}", cookie=cookie)[0] == 200


def test_an_edit_that_changes_the_cik_says_its_filing_source_waits(tmp_path: Path) -> None:
    assert run(tmp_path, "issuers", "add", "Alpha Corp", "--cik", "0000000001", "--by", "x")[0] == 0
    code, out, _ = run(tmp_path, "issuers", "edit", "1", "--cik", "0000000002")
    # D-SIG-005 (#379) reports the deleted prior source before E-SG-13's new waiting source.
    assert (code, out) == (
        0,
        (
            "issuer 1 changed: Alpha Corp; its filing source 1 is deleted;"
            " its filing source 1 waits for the owner\n"
        ),
    )


def test_an_edit_that_leaves_the_cik_alone_prints_neither(tmp_path: Path) -> None:
    assert run(tmp_path, "issuers", "add", "Alpha Corp", "--cik", "0000000001", "--by", "x")[0] == 0
    code, out, _ = run(tmp_path, "issuers", "edit", "1", "--aliases", "Alfa Group")
    assert (code, out) == (0, "issuer 1 changed: Alpha Corp\n")
