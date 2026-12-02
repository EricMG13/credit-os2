"""Answer key K-CB-HTTP for the clear-binding admin action and the `bindings` status field
(landing L-S4b2; S4 Phase B plan `phase-b-plan.md` section 3.4). The implementer does not edit it.

It extends K5b (`test_market_admin_http_answer_key`): the same live application through
`signal_app.Live`, real admin / analyst / reader sessions, and `openfigi_check._post` replaced so
that no test reaches the network. The desk contract is K-CB (`test_rv_desk_clear_answer_key`).

Decided contract (coordinator, L-S4b2):
- `POST {"action": "clear_binding", "issuer": "<issuer key>"}` to the market admin path answers
  200 with the new status; the issuer's `identifiers` and `name_inputs` rows are gone and
  `catalog_version` rose by exactly 1. A refused key (non-string, empty, blank, padded, not valid
  UTF-8) is 400 with the desk's text, no path, the key not echoed, nothing changed. An unknown or
  extra key in the body is 400, nothing changed. Admin only (403 for analyst and reader, 401 with
  no session, 403 for a foreign Origin).
- Every admin status carries `bindings`: one entry per given issuer that holds stored
  identifiers, sorted by display name then key, `{"issuer", "name", "figis" (sorted, distinct),
  "rows": [{"tab", "line"}] in book order}`; an issuer with none is absent; it never holds the
  store path or the OpenFIGI key.

The issuers the application gives the desk come from the Library, which this harness does not
build; each test sets them by replacing `react_frontend.market.issuer_identities` (the function
the admin route calls for them). Expected values are literals read from the fixture book
(`rv_book_workbook`), as in K-CB.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from signal_app import Live
from test_market_admin_http_answer_key import (
    Session,
    _admin,
    _no_network,  # noqa: F401 - autouse: no test reaches OpenFIGI
    _read,
)
from test_react_frontend_signal import call

from deploy_workflow.market_file import MarketIssuer
from react_frontend.market import ADMIN_PATH

KESTREL = "Kestrel Ridge Finco Inc"
KESTREL_KEY = "id:kestrel"
NORTHBRIDGE = "Northbridge Synthetic Group"
NORTHBRIDGE_KEY = "id:northbridge"
AMBER = "Amber Field Lux Sarl"
KESTREL_BINDING = {
    "issuer": KESTREL_KEY,
    "name": KESTREL,
    "figis": ["SYN01884PBNZ", "SYN01XC2X70H"],
    "rows": [{"tab": "telecoms", "line": 17}, {"tab": "telecoms", "line": 18}],
}
NORTHBRIDGE_BINDING = {
    "issuer": NORTHBRIDGE_KEY,
    "name": NORTHBRIDGE,
    "figis": ["SYN01SXS88NT"],
    "rows": [{"tab": "telecoms", "line": 2}],
}
ALIAS = [{"name": NORTHBRIDGE, "borrower_name": AMBER}]
OWN_KEY_MARKER = "marker-key-zz"
ADMIN_ONLY = {"error": "Only an Admin can manage the market file."}


def _give(monkeypatch: pytest.MonkeyPatch, *issuers: MarketIssuer) -> None:
    monkeypatch.setattr(
        "react_frontend.market.issuer_identities", lambda *_args, **_kw: tuple(issuers)
    )


def _both() -> tuple[MarketIssuer, MarketIssuer]:
    return MarketIssuer(KESTREL_KEY, KESTREL), MarketIssuer(NORTHBRIDGE_KEY, NORTHBRIDGE)


def _sql(app: Live, sql: str) -> list[tuple[Any, ...]]:
    store = app.server.market_desk._store  # read only: the desk's own store file
    with closing(sqlite3.connect(store)) as conn:
        return conn.execute(sql).fetchall()


def _version(app: Live) -> int:
    return int(_sql(app, "SELECT catalog_version FROM state")[0][0])


def _held(app: Live, issuer: str) -> tuple[int, int]:
    """(identifiers rows, name_inputs rows) stored for one issuer key."""
    ids = _sql(app, f"SELECT COUNT(*) FROM identifiers WHERE issuer = '{issuer}'")
    names = _sql(app, f"SELECT COUNT(*) FROM name_inputs WHERE issuer = '{issuer}'")
    return int(ids[0][0]), int(names[0][0])


def _bound(
    app: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, both: bool = False
) -> Session:
    """A signed-in admin on a desk that has read the built book and matched the given issuers."""
    _give(monkeypatch, *(_both() if both else _both()[:1]))
    admin = _admin(app)
    if both:
        assert admin.post({"action": "aliases", "aliases": ALIAS})[0] == 200
    _read(admin, tmp_path)
    return admin


def _clear(admin: Session, issuer: object) -> tuple[int, Any]:
    return admin.post({"action": "clear_binding", "issuer": issuer})


# --- 1. The bindings status field ----------------------------------------------------------------


def test_bindings_lists_kestrel_with_its_two_figis_and_telecoms_lines_17_and_18(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        status, reply = admin.get()
        assert status == 200
        assert reply["bindings"] == [KESTREL_BINDING]


def test_bindings_is_empty_before_a_book_is_read_and_for_an_unmatched_issuer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        _give(monkeypatch, MarketIssuer("id:nobody", "Nobody At All Holdings Ltd"))
        admin = _admin(app)
        assert admin.get()[1]["bindings"] == []
        _read(admin, tmp_path)
        assert admin.get()[1]["bindings"] == []  # given, but no row names it: absent


def test_bindings_is_sorted_by_display_name_then_key_not_by_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Kestrel's key sorts after Northbridge's; its name sorts before. Name decides.
    _give(monkeypatch, MarketIssuer("id:zz", KESTREL), MarketIssuer("id:aa", NORTHBRIDGE))
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        assert admin.post({"action": "aliases", "aliases": ALIAS})[0] == 200
        _read(admin, tmp_path)
        reply = admin.get()[1]
        assert reply["bindings"] == [
            {**KESTREL_BINDING, "issuer": "id:zz"},
            {**NORTHBRIDGE_BINDING, "issuer": "id:aa"},
        ]


def test_bindings_holds_only_the_given_issuers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch, both=True)
        assert admin.get()[1]["bindings"] == [KESTREL_BINDING, NORTHBRIDGE_BINDING]
        _give(monkeypatch, _both()[1])  # Kestrel is no longer given: no entry for it
        assert admin.get()[1]["bindings"] == [NORTHBRIDGE_BINDING]


def test_bindings_holds_neither_the_store_path_nor_the_openfigi_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        reply = admin.get()[1]
        assert reply["bindings"] == [KESTREL_BINDING]
        assert [set(entry) for entry in reply["bindings"]] == [{"issuer", "name", "figis", "rows"}]
        text = json.dumps(reply["bindings"])
        assert "market.sqlite" not in text
        assert "_engine" not in text
        assert str(tmp_path) not in text


# --- 2. The clear_binding action -----------------------------------------------------------------


def test_clear_binding_is_200_removes_the_rows_and_raises_the_version_by_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        assert _held(app, KESTREL_KEY) == (2, 1)
        before = _version(app)
        status, reply = _clear(admin, KESTREL_KEY)
        assert status == 200
        assert "bindings" in reply and "options" in reply  # the new status, as every action
        assert _held(app, KESTREL_KEY) == (0, 0)
        assert _version(app) == before + 1
        assert all(entry["issuer"] != KESTREL_KEY for entry in reply["bindings"])


def test_clearing_one_issuer_leaves_the_other_issuers_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch, both=True)
        status, reply = _clear(admin, KESTREL_KEY)
        assert status == 200
        assert reply["bindings"] == [NORTHBRIDGE_BINDING]
        assert _held(app, NORTHBRIDGE_KEY) == (1, 1)


def test_clear_then_the_next_get_binds_kestrel_again_from_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        assert admin.get()[1]["bindings"] == [KESTREL_BINDING]
        status, reply = _clear(admin, KESTREL_KEY)
        assert status == 200
        assert reply["bindings"] == []  # Kestrel was the only binding
        status, again = admin.get()  # the matching pass
        assert status == 200
        assert again["bindings"] == [KESTREL_BINDING]
        assert _held(app, KESTREL_KEY) == (2, 1)


def test_clearing_an_issuer_with_no_binding_is_200_and_only_raises_the_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        before = _version(app)
        status, reply = _clear(admin, "id:never-bound")
        assert status == 200
        assert reply["bindings"] == [KESTREL_BINDING]
        assert _version(app) == before + 1


@pytest.mark.parametrize(
    "bad",
    [
        1,
        None,
        True,
        [OWN_KEY_MARKER],
        {"k": OWN_KEY_MARKER},
        "",
        "   ",
        f" {OWN_KEY_MARKER}",
        f"{OWN_KEY_MARKER} ",
        f"{OWN_KEY_MARKER}\ud800",  # a lone surrogate: not valid UTF-8
    ],
    ids=["int", "null", "bool", "list", "object", "empty", "blank", "lead", "trail", "surrogate"],
)
def test_a_refused_key_is_400_with_the_desk_text_and_nothing_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad: object
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        before_version = _version(app)
        status, reply = _clear(admin, bad)
        assert status == 400
        assert set(reply) == {"error"}
        assert isinstance(reply["error"], str) and reply["error"]
        assert OWN_KEY_MARKER not in reply["error"]  # the key is not echoed
        assert "market.sqlite" not in reply["error"]
        assert str(tmp_path) not in reply["error"]
        assert _held(app, KESTREL_KEY) == (2, 1)
        assert _version(app) == before_version
        assert admin.get()[1]["bindings"] == [KESTREL_BINDING]


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "clear_binding"},
        {"action": "clear_binding", "issuer": KESTREL_KEY, "extra": 1},
        {"action": "clear_binding", "issue": KESTREL_KEY},
        {"issuer": KESTREL_KEY},
    ],
)
def test_an_unknown_or_extra_key_is_400_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: object
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        before_version = _version(app)
        status, reply = admin.post(payload)
        assert status == 400
        assert isinstance(reply["error"], str) and reply["error"]
        assert _held(app, KESTREL_KEY) == (2, 1)
        assert _version(app) == before_version
        assert admin.get()[1]["bindings"] == [KESTREL_BINDING]


# --- 3. Admin only -------------------------------------------------------------------------------


def test_analyst_and_reader_get_403_no_session_401_foreign_origin_403_and_nothing_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = json.dumps({"action": "clear_binding", "issuer": KESTREL_KEY})
    with Live(tmp_path, signed_in=True) as app:
        admin = _bound(app, tmp_path, monkeypatch)
        before_version = _version(app)
        for name, kind in (("Market Analyst", "analyst"), ("Market Reader", "reader")):
            caller = Session(app, app.create_account_session(name, kind)[1])
            status, reply = _clear(caller, KESTREL_KEY)
            assert (status, reply) == (403, ADMIN_ONLY)
        assert call(app.server, ADMIN_PATH, "POST", body=body)[0] == 401  # no session
        foreign = {**admin.headers, "Origin": "https://foreign.invalid"}
        assert call(app.server, ADMIN_PATH, "POST", headers=foreign, body=body)[0] == 403
        assert _held(app, KESTREL_KEY) == (2, 1)
        assert _version(app) == before_version
        assert admin.get()[1]["bindings"] == [KESTREL_BINDING]
