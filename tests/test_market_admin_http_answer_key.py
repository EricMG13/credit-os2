"""Answer key K5b for the market desk's admin HTTP actions after the cut-over (S4 Phase B plan
`phase-b-plan.md` section 3.4, section 5.1 item 13 as moved by section 8 P-2, and P-12, P-13, P-15).
T5b writes against it; the implementer does not edit it.

The application runs on a thread (`signal_app.Live`) with its real `running_desk`, so every test
goes through `admin_reply` and the desk the application builds, over HTTP, with real account
sessions. Nothing here calls the network: `openfigi_check._post` is replaced for every test (by a
function that fails the test unless the test installs `FakeOpenFigi`, whose replies are fixtures
written from the documented shape). Every expected value is a literal from the plan, the fixture
CSVs or the module sources read as specification; none is read from production output.

Decided request shapes (section 3.4): configure is the four-key body of today's page; the other
actions are `{"action": "mapping", "mapping": [{tab, l1, l2}]}`, `{"action": "aliases",
"aliases": [{name, borrower_name}]}`, `{"action": "openfigi", "enabled": <bool>}` and
`{"action": "check"}`. Each POST answers with the status of `RvDesk.admin_status`.

Status codes (read from `react_frontend/market.py::admin_reply` and `deploy_workflow/http_base.py`):
a refusal by the desk is 400 with the desk's text; a body over its limit is 413 from the header
alone; a check already running is 409 (P-15, `CheckRunning`); a non-admin is 403, no session 401.

Not in this key (landing L-S4b2): the clear-binding action.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book
from signal_app import Live
from test_react_frontend_signal import call
from test_rv_desk_admin_answer_key import (
    KEY,
    KEY_VARIABLE,
    OPENFIGI_KEYS,
    STATUS_KEYS,
    FakeOpenFigi,
)

from react_frontend.market import ADMIN_PATH, Options

REFUSED_CSV = "Use an XLSX workbook as the RV book."
SWITCH_OFF = "Turn the OpenFIGI check on first."
TELECOMS_MAPPING = [{"tab": "telecoms", "l1": "communications", "l2": "telecommunications"}]
TELECOMS_STORED = [{"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"}]
BODY_CAP = 1_048_576  # P-13
SMALL_CAP = 8_192  # today's cap, which a valid action body must be allowed to pass


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reaches OpenFIGI: the transport fails the test unless a test installs a fake."""

    def forbidden(body: bytes, headers: Mapping[str, str], **_: Any) -> Any:
        raise AssertionError("the OpenFIGI transport was called")

    monkeypatch.setattr("deploy_workflow.openfigi_check._post", forbidden)
    monkeypatch.delenv(KEY_VARIABLE, raising=False)


class Session:
    """One signed-in caller of the admin path; every reply body it saw is kept for leak checks."""

    def __init__(self, app: Live, token: str) -> None:
        self.app = app
        self.headers = {"Cookie": f"credit_os_session={token}"}
        self.replies: list[bytes] = []

    def send(
        self,
        method: str,
        body: str | bytes | None = None,
        *,
        extra: Mapping[str, str | None] | None = None,
    ) -> tuple[int, Any]:
        sent = {**self.headers, **(extra or {})}
        status, reply, _ = call(self.app.server, ADMIN_PATH, method, headers=sent, body=body)
        self.replies.append(reply)
        return status, json.loads(reply)

    def get(self) -> tuple[int, Any]:
        return self.send("GET")

    def post(self, payload: object) -> tuple[int, Any]:
        return self.send("POST", json.dumps(payload))


def _admin(app: Live) -> Session:
    return Session(app, app.create_account_session("Market Admin", "admin")[1])


def _book(tmp_path: Path, name: str = "book.xlsx") -> Path:
    folder = tmp_path / "books"
    folder.mkdir(exist_ok=True)
    return build_rv_book(folder / name)


def _configure(admin: Session, book: Path) -> tuple[int, Any]:
    return admin.post(asdict(Options(str(book), 30, True)))


def _until(admin: Session, ready: Callable[[Any], bool]) -> Any:
    """The status once `ready(status)` holds; at most 400 reads, 0.05 seconds apart (20 seconds)."""
    pause = threading.Event()
    for _ in range(400):
        status, reply = admin.get()
        assert status == 200
        if ready(reply):
            return reply
        pause.wait(0.05)
    raise AssertionError("the desk did not reach the expected state within 20 seconds")


def _read(admin: Session, tmp_path: Path) -> Path:
    """Configure a built book and wait for the desk's first read of it."""
    book = _book(tmp_path)
    assert _configure(admin, book)[0] == 200
    _until(admin, lambda reply: reply["last_read"] is not None)
    return book


# --- 1. Configure --------------------------------------------------------------------------------


def test_configure_with_a_built_workbook_is_200_with_the_new_status_and_the_book_is_read(
    tmp_path: Path,
) -> None:
    book = _book(tmp_path)
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        status, reply = _configure(admin, book)
        assert status == 200
        assert STATUS_KEYS <= set(reply)
        assert set(reply["openfigi"]) == OPENFIGI_KEYS
        assert reply["options"]["path"] == str(book)
        assert reply["options"]["interval_minutes"] == 30
        assert reply["options"]["enabled"] is True
        read = _until(admin, lambda found: found["last_read"] is not None)
        assert read["last_error"] is None
        assert read["row_count"] == 267  # O-13 amended (2026-12-05): 171 issuer + 96 peer rows
        by_tab = {tab["tab"]: tab["rows"] for tab in read["tabs"]}
        assert by_tab["software"] == 80
        assert by_tab["telecoms"] == 40
        assert by_tab["it-services"] == 35
        assert by_tab["entertainment"] == 16
        assert by_tab["chemicals"] == 24
        assert by_tab["healthcare"] == 45
        assert by_tab["power"] == 27


@pytest.mark.parametrize("name", ["flat.csv", "FLAT.CSV"])
def test_a_csv_path_is_refused_with_the_xlsx_text_and_nothing_is_stored(
    tmp_path: Path, name: str
) -> None:
    flat = tmp_path / name
    flat.write_text("Instrument,Maturity\r\nTerm loan B,2030-01-01\r\n", encoding="utf-8")
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        before = admin.get()[1]["options"]
        status, reply = admin.post(asdict(Options(str(flat), 30, True)))
        assert (status, reply) == (400, {"error": REFUSED_CSV})  # admin_reply: refuse(400, ...)
        assert str(flat) not in json.dumps(reply)
        assert admin.get()[1]["options"] == before
        assert admin.get()[1]["options"]["path"] == ""


# --- 2. Mapping, aliases, the OpenFIGI switch ----------------------------------------------------


def test_a_mapping_post_is_200_and_the_reply_carries_the_new_mapping(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        status, reply = admin.post({"action": "mapping", "mapping": TELECOMS_MAPPING})
        assert status == 200
        assert reply["mapping"] == TELECOMS_STORED  # stored in the BICS list's own spelling
        assert admin.get()[1]["mapping"] == TELECOMS_STORED


def test_a_refused_mapping_is_400_and_the_stored_table_stays(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        assert admin.post({"action": "mapping", "mapping": TELECOMS_MAPPING})[0] == 200
        wrong = [{"tab": "telecoms", "l1": "Communications", "l2": "Banking"}]  # not an L2 of it
        status, reply = admin.post({"action": "mapping", "mapping": wrong})
        assert status == 400
        assert isinstance(reply["error"], str) and reply["error"]
        twice = [
            {"tab": "Telecoms", "l1": "Communications", "l2": "Telecommunications"},
            {"tab": "telecoms ", "l1": "Communications", "l2": "Media"},
        ]
        assert admin.post({"action": "mapping", "mapping": twice})[0] == 400  # equal once folded
        assert admin.get()[1]["mapping"] == TELECOMS_STORED


def test_an_aliases_post_is_200_and_the_reply_carries_the_new_list(tmp_path: Path) -> None:
    rows = [{"name": "Northbridge Synthetic Group", "borrower_name": "Kestrel Ridge Finco Inc"}]
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        status, reply = admin.post({"action": "aliases", "aliases": rows})
        assert status == 200
        assert reply["aliases"] == rows
        assert admin.get()[1]["aliases"] == rows
        twice = [
            *rows,
            {"name": " northbridge synthetic group", "borrower_name": "KESTREL RIDGE FINCO INC "},
        ]
        assert admin.post({"action": "aliases", "aliases": twice})[0] == 400  # the same pair twice
        assert admin.get()[1]["aliases"] == rows


def test_the_openfigi_switch_post_is_200_and_only_a_bool_is_accepted(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        assert admin.get()[1]["openfigi"]["enabled"] is False  # the default
        status, reply = admin.post({"action": "openfigi", "enabled": True})
        assert status == 200
        assert reply["openfigi"]["enabled"] is True
        for wrong in ("true", 1, None):
            assert admin.post({"action": "openfigi", "enabled": wrong})[0] == 400
        assert admin.get()[1]["openfigi"]["enabled"] is True
        status, reply = admin.post({"action": "openfigi", "enabled": False})
        assert status == 200
        assert reply["openfigi"]["enabled"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "nonsense"},
        {"action": "openfigi", "enabled": True, "extra": 1},
        {"action": "mapping", "mapping": [], "extra": 1},
        {"action": "check", "extra": 1},
        {"mapping": TELECOMS_MAPPING},
        ["mapping"],
    ],
)
def test_an_unknown_action_or_an_extra_key_is_400_and_changes_nothing(
    tmp_path: Path, payload: object
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        before = admin.get()[1]
        status, reply = admin.post(payload)
        assert status == 400
        assert isinstance(reply["error"], str) and reply["error"]
        after = admin.get()[1]
        assert (after["mapping"], after["aliases"], after["options"]) == (
            before["mapping"],
            before["aliases"],
            before["options"],
        )
        assert after["openfigi"]["enabled"] is False


# --- 3. Body size (P-13) ------------------------------------------------------------------------


def test_a_valid_body_above_8192_bytes_is_accepted(tmp_path: Path) -> None:
    rows = [
        {
            "name": f"Issuer {number:03d} {'n' * 100}",
            "borrower_name": f"Borrower {number:03d} {'b' * 100}",
        }
        for number in range(60)
    ]
    body = json.dumps({"action": "aliases", "aliases": rows})
    assert SMALL_CAP < len(body.encode()) < BODY_CAP
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        status, reply = admin.send("POST", body)
        assert status == 200
        assert reply["aliases"] == rows


def test_a_body_of_exactly_the_cap_is_accepted(tmp_path: Path) -> None:
    padding = " " * (BODY_CAP - len(json.dumps({"action": "openfigi", "enabled": True})))
    body = json.dumps({"action": "openfigi", "enabled": True}) + padding  # valid JSON, whitespace
    assert len(body.encode()) == BODY_CAP
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        status, reply = admin.send("POST", body)
        assert status == 200
        assert reply["openfigi"]["enabled"] is True


def test_a_body_above_1048576_bytes_is_413_from_its_length_alone(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        status, reply = admin.send("POST", extra={"Content-Length": str(BODY_CAP + 1)})
        assert (status, reply) == (413, {"error": "a request body is at most 1024 KiB"})
        assert admin.get()[1]["openfigi"]["enabled"] is False


# --- 4. A check already running (P-15) -----------------------------------------------------------


def test_the_check_is_refused_while_the_switch_is_off_or_no_book_is_read(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        status, reply = admin.post({"action": "check"})
        assert (status, reply) == (400, {"error": SWITCH_OFF})
        assert admin.post({"action": "openfigi", "enabled": True})[0] == 200
        status, reply = admin.post({"action": "check"})  # on, but nothing has been read
        assert status == 400
        assert isinstance(reply["error"], str) and reply["error"]
        assert admin.get()[1]["openfigi"]["state"] == "idle"  # the transport guard held


def test_a_second_check_while_one_runs_is_409(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeOpenFigi(block_first=True)  # the first call waits for `release`, at most 5 seconds
    monkeypatch.setattr("deploy_workflow.openfigi_check._post", fake)
    monkeypatch.setenv(KEY_VARIABLE, KEY)
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        book = _read(admin, tmp_path)
        assert admin.post({"action": "openfigi", "enabled": True})[0] == 200
        try:
            status, reply = admin.post({"action": "check"})
            assert status == 200
            assert reply["openfigi"]["state"] == "running"
            assert fake.entered.wait(5)
            status, reply = admin.post({"action": "check"})
            assert status == 409
            assert isinstance(reply["error"], str) and reply["error"]
            assert str(book) not in json.dumps(reply)
            assert len(fake.calls) == 1  # the refused request sent nothing
            assert admin.get()[1]["openfigi"]["state"] == "running"
        finally:
            fake.release.set()
        finished = _until(admin, lambda found: found["openfigi"]["state"] == "idle")
        assert finished["openfigi"]["failures"] == []
        assert admin.post({"action": "check"})[0] == 200  # a finished check frees the slot
        _until(admin, lambda found: found["openfigi"]["state"] == "idle")  # nothing outlives us


# --- 5. Non-admin callers are refused as today ---------------------------------------------------

ACTIONS: list[object] = [
    {"path": "", "interval_minutes": 30, "enabled": False, "bands": None},
    {"action": "mapping", "mapping": TELECOMS_MAPPING},
    {"action": "aliases", "aliases": [{"name": "A", "borrower_name": "B"}]},
    {"action": "openfigi", "enabled": True},
    {"action": "check"},
]


def test_analyst_and_reader_get_403_for_every_action_and_nothing_changes(tmp_path: Path) -> None:
    book = _book(tmp_path)
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        assert _configure(admin, book)[0] == 200
        before = admin.get()[1]
        for name, kind in (("Market Analyst", "analyst"), ("Market Reader", "reader")):
            caller = Session(app, app.create_account_session(name, kind)[1])
            assert caller.get()[0] == 403
            assert caller.send("POST", "not JSON")[0] == 403
            for payload in ACTIONS:
                status, reply = caller.post(payload)
                assert status == 403
                assert reply == {"error": "Only an Admin can manage the market file."}
            assert all(str(book).encode() not in body for body in caller.replies)
        after = admin.get()[1]
        for key in ("options", "mapping", "aliases", "openfigi"):
            assert after[key] == before[key]
        assert call(app.server, ADMIN_PATH)[0] == 401  # no session
        assert call(app.server, ADMIN_PATH, "POST", body=json.dumps(ACTIONS[3]))[0] == 401
        foreign = {**admin.headers, "Origin": "https://foreign.invalid"}
        for payload in ACTIONS:
            assert (
                call(app.server, ADMIN_PATH, "POST", headers=foreign, body=json.dumps(payload))[0]
                == 403
            )


# --- 6. No reply holds the store path or the OpenFIGI key ----------------------------------------


def test_no_reply_holds_the_store_path_or_the_openfigi_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("deploy_workflow.openfigi_check._post", FakeOpenFigi())
    monkeypatch.setenv(KEY_VARIABLE, KEY)
    flat = tmp_path / "flat.csv"
    flat.write_text("x", encoding="utf-8")
    with Live(tmp_path, signed_in=True) as app:
        admin = _admin(app)
        book = _read(admin, tmp_path)
        refused = [
            admin.post(asdict(Options(str(flat), 30, True))),
            admin.post({"action": "mapping", "mapping": [{"tab": "t", "l1": "x", "l2": "y"}]}),
            admin.post({"action": "nonsense"}),
            admin.post({"action": "check"}),  # switch off
            admin.send("POST", "not JSON"),
        ]
        accepted = [
            admin.post({"action": "mapping", "mapping": TELECOMS_MAPPING}),
            admin.post({"action": "aliases", "aliases": [{"name": "A", "borrower_name": "B"}]}),
            admin.post({"action": "openfigi", "enabled": True}),
            admin.post({"action": "check"}),
        ]
        _until(admin, lambda found: found["openfigi"]["state"] == "idle")
        admin.get()
        assert [status for status, _ in refused] == [400, 400, 400, 400, 400]
        assert [status for status, _ in accepted] == [200, 200, 200, 200]
        for body in admin.replies:
            assert KEY.encode() not in body
            assert b"market.sqlite" not in body
            assert b"_engine" not in body
        for _, reply in refused:  # a refusal names no path at all, the workbook's included
            assert str(book) not in json.dumps(reply)
            assert str(flat) not in json.dumps(reply)
