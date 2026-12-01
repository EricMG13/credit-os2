"""Answer key for the OpenFIGI check (S4 brief "Answer key" item 11 and plan ruling A-H3).

Every reply here is written from the OpenFIGI v3 documentation (the brief's "Declared inputs");
not recorded from the live API. A reply is a fixture only: it ships nowhere as a fallback. No test
calls the network: the transport is injected, and the switch-off cases patch `_post` to raise.
Production modules are imported inside the tests. The implementer does not edit this file."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from typing import Any

import pytest

KEY = "test-key-0000"
KEY_VARIABLE = "OPENFIGI_API_KEY"
NAME = "Aster Co"
FIGI = "BBG000AAAA01"


def _element(name: str = NAME, sector: str | None = "Corp", kind: str = "Common Stock") -> Any:
    return {
        "figi": "BBG000ZZZZ99",
        "securityType": kind,
        "marketSector": sector,
        "exchCode": "US",
        "securityType2": "Common Stock",
        "ticker": "AST",
        "name": name,
        "shareClassFIGI": None,
        "compositeFIGI": None,
        "securityDescription": "AST",
    }


def _reply(items: list[Any], status: int = 200, headers: Mapping[str, str] | None = None) -> Any:
    from deploy_workflow.openfigi_check import Reply

    return Reply(status, dict(headers or {}), json.dumps(items).encode())


class Transport:
    """Records every request; answers from `answer(figis, call_number)`."""

    def __init__(self, answer: Callable[[list[str], int], Any]) -> None:
        self.answer = answer
        self.bodies: list[bytes] = []
        self.headers: list[Mapping[str, str]] = []

    def __call__(self, body: bytes, headers: Mapping[str, str]) -> Any:
        self.bodies.append(body)
        self.headers.append(dict(headers))
        figis = [job["idValue"] for job in json.loads(body)]
        return self.answer(figis, len(self.bodies))


def _same(*items: Any) -> Callable[[list[str], int], Any]:
    return lambda figis, call: _reply([items[i % len(items)] for i in range(len(figis))])


def _options(transport: Callable[[bytes, Mapping[str, str]], Any]) -> Any:
    from deploy_workflow.openfigi_check import CheckOptions

    now = [0.0]

    def clock() -> float:
        now[0] += 100.0  # every request is far apart from the last: no spacing wait
        return now[0]

    return CheckOptions(transport=transport, sleep=lambda seconds: None, clock=clock)


def _run(entries: list[Any], transport: Transport, **keywords: Any) -> Any:
    from deploy_workflow.openfigi_check import run_check

    return run_check(entries, enabled=True, options=_options(transport), **keywords)


def _entry(figi: str = FIGI, name: str = NAME, issuer: str = "aster") -> Any:
    from deploy_workflow.openfigi_check import FigiEntry

    return FigiEntry(figi, name, issuer)


@pytest.fixture(autouse=True)
def _no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_VARIABLE, raising=False)


# --- Each flag by its own case ---------------------------------------------------------------------


def test_a_reply_that_matches_the_borrower_name_raises_no_flag_and_no_type_flag():
    transport = Transport(_same({"data": [_element(name=" ASTER CO ", kind="Common Stock")]}))
    result = _run([_entry()], transport)
    assert result.ran is True and result.failures == () and result.sent == (FIGI,)
    found = result.results[FIGI]
    assert found.flags == () and found.failure is None
    assert (found.returned_name, found.market_sector, found.security_type) == (
        " ASTER CO ",
        "Corp",
        "Common Stock",
    )


@pytest.mark.parametrize("key", ["warning", "error"])
def test_a_job_with_no_data_is_not_found_whichever_key_it_carries(key: str):
    from deploy_workflow.openfigi_check import NOT_FOUND

    transport = Transport(_same({key: "No identifier found."}))
    found = _run([_entry()], transport).results[FIGI]
    assert found.flags == (NOT_FOUND,)
    assert found.failure is None


def test_a_job_with_an_empty_data_list_is_not_found():
    from deploy_workflow.openfigi_check import NOT_FOUND

    found = _run([_entry()], Transport(_same({"data": []}))).results[FIGI]
    assert found.flags == (NOT_FOUND,)


def test_a_returned_name_that_is_not_the_borrower_name_raises_name_differs():
    from deploy_workflow.openfigi_check import NAME_DIFFERS

    found = _run([_entry()], Transport(_same({"data": [_element(name="Other Co")]}))).results[FIGI]
    assert found.flags == (NAME_DIFFERS,)
    assert found.returned_name == "Other Co"


def test_one_figi_under_two_issuers_raises_two_issuers_and_is_sent_once():
    from deploy_workflow.openfigi_check import TWO_ISSUERS

    transport = Transport(_same({"data": [_element()]}))
    result = _run([_entry(issuer="aster"), _entry(issuer="other")], transport)
    assert result.sent == (FIGI,) and len(transport.bodies) == 1
    assert result.results[FIGI].flags == (TWO_ISSUERS,)
    assert result.results[FIGI].checked_names == (NAME,)


def test_a_market_sector_that_is_not_corp_raises_sector_not_corp():
    from deploy_workflow.openfigi_check import SECTOR_NOT_CORP

    transport = Transport(_same({"data": [_element(sector="Equity")]}))
    assert _run([_entry()], transport).results[FIGI].flags == (SECTOR_NOT_CORP,)


# --- The stored FIGI never changes ----------------------------------------------------------------


def test_a_reply_returning_another_figi_leaves_entries_and_stored_figi_unchanged():
    entries = [_entry(), _entry("BBG000AAAA02", "Birch Co", "birch")]
    before = list(entries)
    transport = Transport(
        _same({"data": [_element(name=NAME)]}, {"data": [_element(name="Birch Co")]})
    )
    result = _run(entries, transport)
    assert entries == before
    assert tuple(result.results) == (FIGI, "BBG000AAAA02")
    assert [found.figi for found in result.results.values()] == [FIGI, "BBG000AAAA02"]
    assert "BBG000ZZZZ99" not in result.results
    assert all(found.flags == () for found in result.results.values())


# --- What is sent ---------------------------------------------------------------------------------


def test_a_request_holds_figis_and_no_name_and_the_json_content_type():
    entries = [_entry(), _entry("BBG000AAAA02", "Birch Co", "birch")]
    transport = Transport(_same({"data": [_element()]}))
    _run(entries, transport)
    assert len(transport.bodies) == 1
    assert json.loads(transport.bodies[0]) == [
        {"idType": "ID_BB_GLOBAL", "idValue": FIGI},
        {"idType": "ID_BB_GLOBAL", "idValue": "BBG000AAAA02"},
    ]
    body = transport.bodies[0].decode()
    for text in (NAME, "Birch", "aster", "birch"):
        assert text.casefold() not in body.casefold()
    assert {name.casefold(): value for name, value in transport.headers[0].items()}[
        "content-type"
    ] == "application/json"


def test_without_a_key_no_key_header_is_sent():
    transport = Transport(_same({"data": [_element()]}))
    _run([_entry()], transport)
    assert "x-openfigi-apikey" not in {name.casefold() for name in transport.headers[0]}


# --- The key ---------------------------------------------------------------------------------------


def _assert_key_absent(caplog: pytest.LogCaptureFixture, result: Any) -> None:
    assert KEY not in repr(result)
    assert KEY not in caplog.text
    for record in caplog.records:
        assert KEY not in record.getMessage()
        assert KEY not in repr(record.args) and KEY not in str(record.exc_info)


def test_the_key_goes_in_its_header_and_in_no_log_record_or_result(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setenv(KEY_VARIABLE, KEY)
    caplog.set_level(logging.DEBUG)
    transport = Transport(_same({"data": [_element()]}))
    result = _run([_entry()], transport)
    headers = {name.upper(): value for name, value in transport.headers[0].items()}
    assert headers["X-OPENFIGI-APIKEY"] == KEY
    assert json.loads(transport.bodies[0]) == [{"idType": "ID_BB_GLOBAL", "idValue": FIGI}]
    assert KEY not in transport.bodies[0].decode()
    _assert_key_absent(caplog, result)


def test_the_key_is_in_no_log_record_or_result_on_a_failing_batch(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setenv(KEY_VARIABLE, KEY)
    caplog.set_level(logging.DEBUG)
    transport = Transport(lambda figis, call: _reply([], status=500))
    result = _run([_entry()], transport)
    assert result.failures == ("check failed: HTTP 500",)
    assert transport.headers[0]["X-OPENFIGI-APIKEY"] == KEY
    _assert_key_absent(caplog, result)


def test_a_key_that_is_not_plain_text_sends_nothing_and_is_never_shown(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    bad = "abc\r\n"
    monkeypatch.setenv(KEY_VARIABLE, bad)
    caplog.set_level(logging.DEBUG)
    transport = Transport(_same({"data": [_element()]}))
    result = _run([_entry()], transport)
    assert transport.bodies == [] and result.sent == ()
    assert result.failures == ("check failed: key format",)
    assert "abc" not in repr(result) and "abc" not in caplog.text
    for record in caplog.records:
        assert "abc" not in record.getMessage() and "abc" not in repr(record.args)


# --- The switch ------------------------------------------------------------------------------------


def test_with_the_switch_off_neither_the_default_post_nor_a_transport_is_called(
    monkeypatch: pytest.MonkeyPatch,
):
    from deploy_workflow.openfigi_check import CheckOptions, FigiResult, run_check

    from deploy_workflow import openfigi_check

    def refuse(*args: object, **kwargs: object) -> Any:
        raise AssertionError("the network function was called")

    monkeypatch.setattr(openfigi_check, "_post", refuse)
    previous = {FIGI: FigiResult(FIGI, (NAME,), ("name differs",), "Other Co", "Corp", None, None)}
    for options in (CheckOptions(), CheckOptions(transport=refuse)):
        result = run_check([_entry()], enabled=False, previous=previous, options=options)
        assert result.ran is False
        assert dict(result.results) == previous
        assert result.failures == () and result.sent == ()
    assert run_check([_entry()], enabled=False).results == {}


# --- A failed batch ---------------------------------------------------------------------------------


def test_a_failed_second_batch_marks_only_its_figis_and_keeps_earlier_flags():
    from deploy_workflow.openfigi_check import NAME_DIFFERS, FigiResult

    figis = [f"BBG000BBB{i:03d}" for i in range(15)]
    entries = [_entry(figi, f"Name {i}", f"issuer{i}") for i, figi in enumerate(figis)]
    old = FigiResult(figis[12], ("Older Name",), (NAME_DIFFERS,), "Older Name", "Corp", None, None)

    def answer(sent: list[str], call: int) -> Any:
        if call == 2:
            return _reply([], status=500)
        return _reply(
            [{"data": [_element(name="Elsewhere" if i == 0 else f"Name {i}")]} for i in range(10)]
        )

    transport = Transport(answer)
    result = _run(entries, transport, previous={figis[12]: old})
    assert [len(json.loads(body)) for body in transport.bodies] == [10, 5]
    assert result.failures == ("check failed: HTTP 500",)
    assert result.sent == tuple(figis)
    assert result.results[figis[0]].flags == (NAME_DIFFERS,)
    for figi in figis[1:10]:
        assert result.results[figi].flags == () and result.results[figi].failure is None
    for figi in figis[10:]:
        assert result.results[figi].failure == "check failed: HTTP 500"
    assert result.results[figis[12]].flags == old.flags
    assert result.results[figis[12]].returned_name == "Older Name"
    assert result.results[figis[10]].flags == ()
