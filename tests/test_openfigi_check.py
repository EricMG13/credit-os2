"""Tests of `deploy_workflow.openfigi_check` beyond the answer key (plan A-M6, A-T0-2).

Replies are written from the OpenFIGI v3 documentation; they are fixtures, not recorded from the
live API, and ship nowhere. No test reaches the network: the transport-level tests replace the
HTTPS handler under `_post` (the opener), and every test has `socket.connect` refused."""

from __future__ import annotations

import email.message
import http.client
import io
import json
import socket
import ssl
import urllib.request
import urllib.response
from collections.abc import Callable, Mapping
from typing import Any

import pytest

from deploy_workflow import openfigi_check
from deploy_workflow.openfigi_check import (
    ENDPOINT,
    NAME_DIFFERS,
    NOT_FOUND,
    TWO_ISSUERS,
    TYPE_NOT_ACCEPTED,
    CheckOptions,
    FigiEntry,
    FigiResult,
    Reply,
    run_check,
)

KEY_VARIABLE = "OPENFIGI_API_KEY"
FIGI = "BBG000AAAA01"
NAME = "Aster Co"
GOOD = {"data": [{"name": NAME, "marketSector": "Corp", "securityType": "Common Stock"}]}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test reached the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    for name in (KEY_VARIABLE, "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("ALL_PROXY", raising=False)
    monkeypatch.delenv("all_proxy", raising=False)


class Time:
    """A fake clock whose sleep advances it, so spacing arithmetic is exact."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def options(self, transport: Any = None, **keywords: Any) -> CheckOptions:
        return CheckOptions(transport=transport, sleep=self.sleep, clock=self.clock, **keywords)


def _ok(figis: list[str], names: Mapping[str, str] | None = None) -> Reply:
    items = [
        {"data": [{"name": (names or {}).get(figi, NAME), "marketSector": "Corp"}]}
        for figi in figis
    ]
    return Reply(200, {}, json.dumps(items).encode())


class Recorder:
    """A transport that records its calls and answers from `answer(figis, call_number)`."""

    def __init__(self, answer: Callable[[list[str], int], Reply] = lambda figis, n: _ok(figis)):
        self.answer = answer
        self.calls: list[list[str]] = []

    def __call__(self, body: bytes, headers: Mapping[str, str]) -> Reply:
        figis = [job["idValue"] for job in json.loads(body)]
        self.calls.append(figis)
        return self.answer(figis, len(self.calls))


def _entries(count: int, name: str = NAME) -> list[FigiEntry]:
    return [FigiEntry(f"BBG{i:09d}", name, f"issuer{i}") for i in range(count)]


# --- Under _post: the opener -------------------------------------------------------------------


class Network:
    """Stands in for the HTTPS handler under `_post`; records every request it is given."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.requests: list[urllib.request.Request] = []
        self.contexts: list[ssl.SSLContext | None] = []
        self.answer: Callable[[urllib.request.Request, int], Any] = self._good
        network = self

        class Handler(urllib.request.HTTPSHandler):
            def __init__(self, context: ssl.SSLContext | None = None, **_: object) -> None:
                super().__init__(context=context)
                network.contexts.append(context)

            def https_open(self, req: urllib.request.Request) -> Any:
                network.requests.append(req)
                result = network.answer(req, len(network.requests))
                if isinstance(result, BaseException):
                    raise result
                status, headers, body = result
                message = email.message.Message()
                for name, value in headers.items():
                    message[name] = value
                response = urllib.response.addinfourl(
                    io.BytesIO(body), message, req.full_url, status
                )
                response.msg = "fixture"  # type: ignore[attr-defined]
                return response

        monkeypatch.setattr(urllib.request, "HTTPSHandler", Handler)

    @staticmethod
    def _good(req: urllib.request.Request, call: int) -> Any:
        figis = [job["idValue"] for job in json.loads(req.data or b"[]")]
        return 200, {"Content-Type": "application/json"}, _ok(figis).body


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> Network:
    return Network(monkeypatch)


def _live(entries: list[FigiEntry], clock: Time, **keywords: Any) -> Any:
    return run_check(entries, enabled=True, options=clock.options(**keywords))


def test_a_redirect_is_refused_and_no_second_request_is_made(network: Network):
    network.answer = lambda req, call: (302, {"Location": "https://elsewhere.example/x"}, b"")
    result = _live(_entries(1), Time())
    assert result.failures == ("check failed: HTTP 302",)
    assert len(network.requests) == 1
    assert result.results["BBG000000000"].failure == "check failed: HTTP 302"


def test_a_reply_over_two_mebibytes_fails_its_batch_as_too_large(network: Network):
    network.answer = lambda req, call: (200, {}, b" " * (3 * 1024 * 1024))
    result = _live(_entries(1), Time())
    assert result.failures == ("check failed: reply too large",)


def test_a_reply_of_exactly_two_mebibytes_is_read_whole(network: Network):
    pad = 2 * 1024 * 1024 - len(b"[{}]")
    network.answer = lambda req, call: (200, {}, b"[" + b" " * pad + b"{}]")
    result = _live(_entries(1), Time())
    assert result.failures == ("check failed: reply shape",)  # read whole, then judged


def test_the_request_goes_to_the_fixed_endpoint_with_a_30_second_timeout(network: Network):
    result = _live(_entries(2), Time())
    assert result.failures == ()
    request = network.requests[0]
    assert request.full_url == ENDPOINT
    assert request.get_method() == "POST"
    assert request.timeout == 30
    assert json.loads(request.data or b"") == [
        {"idType": "ID_BB_GLOBAL", "idValue": "BBG000000000"},
        {"idType": "ID_BB_GLOBAL", "idValue": "BBG000000001"},
    ]


def test_the_tls_context_verifies_certificates_and_host_names(network: Network):
    _live(_entries(1), Time())
    context = network.contexts[0]
    assert context is not None
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True


def test_a_slow_reply_body_fails_its_batch_by_the_injected_clock(network: Network):
    clock = Time()
    ticks = iter(range(0, 1000, 20))  # each clock reading is 20 s after the last
    options = CheckOptions(sleep=clock.sleep, clock=lambda: float(next(ticks)))
    network.answer = lambda req, call: (200, {}, b" " * (100 * 1024))
    result = run_check(_entries(1), enabled=True, options=options)
    assert result.failures == ("check failed: TimeoutError",)


def test_an_http_exception_fails_only_its_batch(network: Network):
    def answer(req: urllib.request.Request, call: int) -> Any:
        if call == 2:
            return http.client.IncompleteRead(b"")
        return Network._good(req, call)

    network.answer = answer
    entries = _entries(15)
    result = _live(entries, Time())
    assert result.failures == ("check failed: IncompleteRead",)
    assert all(result.results[e.figi].failure is None for e in entries[:10])
    assert all(
        result.results[e.figi].failure == "check failed: IncompleteRead" for e in entries[10:]
    )


def test_a_malformed_json_body_fails_only_its_batch(network: Network):
    def answer(req: urllib.request.Request, call: int) -> Any:
        return (200, {}, b"{not json") if call == 1 else Network._good(req, call)

    network.answer = answer
    entries = _entries(15)
    result = _live(entries, Time())
    assert result.failures == ("check failed: JSONDecodeError",)
    assert all(result.results[e.figi].failure for e in entries[:10])
    assert all(result.results[e.figi].failure is None for e in entries[10:])


def test_a_connection_error_names_its_class_and_never_the_key(
    network: Network, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setenv(KEY_VARIABLE, "test-key-0000")
    network.answer = lambda req, call: ConnectionResetError("test-key-0000 leaked")
    result = _live(_entries(1), Time())
    assert result.failures == ("check failed: ConnectionResetError",)
    assert "test-key-0000" not in repr(result) + caplog.text


def test_a_retry_after_header_from_the_network_is_read_lower_cased(network: Network):
    clock = Time()

    def answer(req: urllib.request.Request, call: int) -> Any:
        return (429, {"Retry-After": "4"}, b"") if call == 1 else Network._good(req, call)

    network.answer = answer
    result = _live(_entries(1), clock)
    assert result.failures == () and clock.sleeps[0] == 4


# --- 429 and spacing ---------------------------------------------------------------------------


def _throttled(retry_after: str | None) -> Callable[[list[str], int], Reply]:
    headers = {} if retry_after is None else {"retry-after": retry_after}
    return lambda figis, call: Reply(429, headers, b"") if call == 1 else _ok(figis)


@pytest.mark.parametrize(
    ("header", "waited"),
    [("7", 7), ("0", 0), ("abc", 60), ("1.5", 60), ("-3", 60), ("120", 60), (None, 60), ("", 60)],
)
def test_a_429_waits_by_retry_after_and_retries(header: str | None, waited: int):
    clock = Time()
    recorder = Recorder(_throttled(header))
    result = _live(_entries(1), clock, transport=recorder)
    assert result.failures == ()
    assert len(recorder.calls) == 2
    assert clock.sleeps[0] == waited  # the retry wait comes first; the spacing top-up after it


def test_a_batch_is_tried_three_times_at_most_and_then_fails_as_429():
    clock = Time()
    recorder = Recorder(lambda figis, call: Reply(429, {"retry-after": "1"}, b""))
    result = _live(_entries(1), clock, transport=recorder)
    assert len(recorder.calls) == 3
    assert clock.sleeps == pytest.approx([1, 1.4, 1, 1.4])  # retry-after, then the spacing
    assert result.failures == ("check failed: HTTP 429",)
    assert result.results["BBG000000000"].failure == "check failed: HTTP 429"


def test_requests_are_spaced_at_least_60_over_25_seconds_unkeyed():
    clock = Time()
    recorder = Recorder()
    _live(_entries(25), clock, transport=recorder)
    assert [len(call) for call in recorder.calls] == [10, 10, 5]
    assert clock.sleeps == pytest.approx([2.4, 2.4])


def test_requests_are_spaced_at_least_60_over_250_seconds_keyed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(KEY_VARIABLE, "test-key-0000")
    clock = Time()
    recorder = Recorder()
    _live(_entries(250), clock, transport=recorder)
    assert [len(call) for call in recorder.calls] == [100, 100, 50]
    assert clock.sleeps == pytest.approx([0.24, 0.24])


def test_no_wait_is_added_when_requests_are_already_far_apart():
    clock = Time()

    def answer(figis: list[str], call: int) -> Reply:
        clock.now += 10
        return _ok(figis)

    _live(_entries(20), clock, transport=Recorder(answer))
    assert clock.sleeps == []


# --- The batch cap -----------------------------------------------------------------------------


def test_at_most_1000_batches_are_sent_and_the_rest_are_recorded():
    count = 1001 * 10
    recorder = Recorder()
    entries = _entries(count)
    old = FigiResult(
        entries[-1].figi, (NAME,), (NAME_DIFFERS,), "Old", "Corp", None, "check failed: HTTP 500"
    )
    result = _live(entries, Time(), transport=recorder)
    assert len(recorder.calls) == 1000
    assert len(result.sent) == 10_000
    assert result.failures == ("check failed: 10 FIGIs not sent (cap of 1000)",)
    left = [result.results[e.figi] for e in entries[10_000:]]
    assert all(r.failure == "check failed: not sent (cap)" and r.flags == () for r in left)
    assert result.results[entries[0].figi].failure is None
    previous = {old.figi: old}
    again = run_check(
        entries, enabled=True, previous=previous, options=Time().options(transport=Recorder())
    )
    assert again.results[old.figi].flags == (NAME_DIFFERS,)  # kept through the cap
    assert again.results[old.figi].failure == "check failed: not sent (cap)"


# --- Flags and re-sending ----------------------------------------------------------------------


def _types(kind: str, accepted: frozenset[str] | None) -> FigiResult:
    item = {"data": [{"name": NAME, "marketSector": "Corp", "securityType": kind}]}
    recorder = Recorder(lambda figis, call: Reply(200, {}, json.dumps([item]).encode()))
    options = CheckOptions(transport=recorder, sleep=Time().sleep, accepted_types=accepted)
    entry = FigiEntry(FIGI, NAME, "aster")
    return run_check([entry], enabled=True, options=options).results[FIGI]


def test_a_type_outside_the_given_list_raises_type_not_accepted():
    accepted = frozenset({"Common Stock"})
    off = _types("Preferred Stock", accepted)
    assert off.flags == (TYPE_NOT_ACCEPTED,) and off.security_type == "Preferred Stock"
    assert _types("Common Stock", accepted).flags == ()
    assert _types("Preferred Stock", None).flags == ()


def test_not_found_and_name_differs_from_a_batch_are_per_figi():
    items = [
        {"warning": "No identifier found."},
        {"data": [{"name": "Other", "marketSector": "Corp"}]},
    ]
    recorder = Recorder(lambda figis, call: Reply(200, {}, json.dumps(items).encode()))
    entries = [FigiEntry(FIGI, NAME, "a"), FigiEntry("BBG000AAAA02", NAME, "b")]
    results = run_check(entries, enabled=True, options=Time().options(transport=recorder)).results
    assert results[FIGI].flags == (NOT_FOUND,)
    assert results["BBG000AAAA02"].flags == (NAME_DIFFERS,)


@pytest.mark.parametrize(
    "payload",
    [{"data": []}, [{"data": []}, {"data": []}], ["text"], [{"neither": 1}], [{"data": ["x"]}]],
)
def test_a_reply_of_the_wrong_shape_fails_its_batch(payload: Any):
    recorder = Recorder(lambda figis, call: Reply(200, {}, json.dumps(payload).encode()))
    result = run_check(_entries(1), enabled=True, options=Time().options(transport=recorder))
    assert result.failures == ("check failed: reply shape",)


def _result(
    figi: str, names: tuple[str, ...], flags: tuple[str, ...] = (), **kw: Any
) -> FigiResult:
    fields: dict[str, Any] = {"returned_name": names[0], "market_sector": "Corp"}
    fields.update(kw)
    return FigiResult(
        figi,
        names,
        flags,
        fields["returned_name"],
        fields["market_sector"],
        None,
        fields.get("failure"),
    )


def test_a_checked_figi_is_not_sent_again_and_its_two_issuers_flag_is_recomputed():
    recorder = Recorder()
    previous = {
        FIGI: _result(FIGI, (NAME,), (NAME_DIFFERS,)),
        "BBG000AAAA02": _result("BBG000AAAA02", ("Birch Co",), (TWO_ISSUERS,)),
    }
    entries = [
        FigiEntry(FIGI, NAME, "aster"),
        FigiEntry(FIGI, NAME, "other"),  # now under two issuers
        FigiEntry("BBG000AAAA02", "Birch Co", "birch"),  # now under one
    ]
    result = run_check(
        entries, enabled=True, previous=previous, options=Time().options(transport=recorder)
    )
    assert recorder.calls == [] and result.sent == ()
    assert result.results[FIGI].flags == (NAME_DIFFERS, TWO_ISSUERS)
    assert result.results["BBG000AAAA02"].flags == ()
    assert result.results[FIGI].returned_name == NAME


def test_a_figi_is_sent_when_new_when_its_check_failed_or_when_its_names_changed():
    recorder = Recorder()
    previous = {
        "BBG000AAAA02": _result("BBG000AAAA02", ("Birch Co",), failure="check failed: HTTP 500"),
        "BBG000AAAA03": _result("BBG000AAAA03", ("Cedar Co",)),
        "BBG000AAAA04": _result("BBG000AAAA04", ("Date Co",)),
    }
    entries = [
        FigiEntry(FIGI, NAME, "aster"),  # not in previous
        FigiEntry("BBG000AAAA02", "Birch Co", "birch"),  # previous failed
        FigiEntry("BBG000AAAA03", "Cedar Co", "cedar"),
        FigiEntry("BBG000AAAA03", "Cedar Holdings", "cedar"),  # name set changed
        FigiEntry("BBG000AAAA04", "Date Co", "date"),  # unchanged: carried
    ]
    options = Time().options(transport=recorder)
    result = run_check(entries, enabled=True, previous=previous, options=options)
    assert result.sent == (FIGI, "BBG000AAAA02", "BBG000AAAA03")
    assert result.results["BBG000AAAA03"].checked_names == ("Cedar Co", "Cedar Holdings")
    assert result.results["BBG000AAAA04"] == previous["BBG000AAAA04"]


def test_a_previous_result_for_a_figi_no_longer_listed_is_not_carried_over():
    old = _result("BBG000AAAA09", ("Gone Co",), (NAME_DIFFERS,))
    result = run_check(
        [], enabled=True, previous={old.figi: old}, options=Time().options(transport=Recorder())
    )
    assert result.results == {}


@pytest.mark.parametrize(
    "text", ["bbg000aaaa01", "BBG000AAAA0", "BBG000AAAA011", "BBG000AAAA01\n", ""]
)
def test_a_string_that_is_not_a_figi_is_not_sent(text: str):
    recorder = Recorder()
    result = run_check(
        [FigiEntry(text, NAME, "aster")], enabled=True, options=Time().options(transport=recorder)
    )
    assert recorder.calls == [] and result.sent == () and result.failures == ()
    assert result.results[text].failure == "check failed: not a FIGI"


def test_a_failed_check_keeps_the_previous_flags_of_that_figi():
    old = _result(FIGI, ("Older Co",), (NAME_DIFFERS,))
    recorder = Recorder(lambda figis, call: Reply(503, {}, b""))
    result = run_check(
        [FigiEntry(FIGI, NAME, "aster")],
        enabled=True,
        previous={FIGI: old},
        options=Time().options(transport=recorder),
    )
    kept = result.results[FIGI]
    assert kept.flags == (NAME_DIFFERS,) and kept.returned_name == "Older Co"
    assert kept.failure == "check failed: HTTP 503"


def test_the_default_transport_is_used_when_none_is_given(monkeypatch: pytest.MonkeyPatch):
    seen: list[Mapping[str, str]] = []

    def fake(body: bytes, headers: Mapping[str, str], *, clock: Callable[[], float]) -> Reply:
        seen.append(headers)
        return _ok([job["idValue"] for job in json.loads(body)])

    monkeypatch.setattr(openfigi_check, "_post", fake)
    result = run_check(_entries(1), enabled=True, options=Time().options())
    assert result.failures == () and len(seen) == 1


# --- Fix round 1 -------------------------------------------------------------------------------


def test_deeply_nested_json_fails_only_its_batch_and_keeps_earlier_results():
    nested = b"[" * 200_000 + b"]" * 200_000

    def answer(figis: list[str], call: int) -> Reply:
        return Reply(200, {}, nested) if call == 2 else _ok(figis)

    entries = _entries(15)
    result = _live(entries, Time(), transport=Recorder(answer))
    assert result.failures == ("check failed: RecursionError",)
    assert all(result.results[e.figi].failure is None for e in entries[:10])
    assert all(result.results[e.figi].failure for e in entries[10:])


class _Drip:
    """A raw stream: `read` must not be used; `read1` gives one byte per call."""

    def read(self, size: int = -1) -> bytes:
        raise AssertionError("read blocks until the whole chunk arrives; use read1")

    def read1(self, size: int = -1) -> bytes:
        return b"x"


def test_the_deadline_is_checked_between_socket_reads_not_between_chunks():
    ticks = iter(range(0, 1000, 10))
    with pytest.raises(TimeoutError):
        openfigi_check._read_capped(_Drip(), lambda: float(next(ticks)))  # type: ignore[arg-type]


def test_a_key_format_refusal_is_logged_without_the_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setenv(KEY_VARIABLE, "bad key\r\n")
    caplog.set_level("WARNING")
    result = run_check(_entries(1), enabled=True, options=Time().options(transport=Recorder()))
    assert result.failures == ("check failed: key format",)
    assert "key format" in caplog.text and "bad key" not in caplog.text


def test_the_cap_line_is_logged_with_its_count(caplog: pytest.LogCaptureFixture):
    caplog.set_level("WARNING")
    _live(_entries(1001 * 10), Time(), transport=Recorder())
    assert any("10 FIGIs not sent" in message for message in caplog.messages)


# --- Fix round 2 -------------------------------------------------------------------------------


def test_a_bad_key_still_recomputes_two_issuers_and_records_every_listed_figi(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setenv(KEY_VARIABLE, "abc\n")
    recorder = Recorder()
    previous = {
        FIGI: _result(FIGI, (NAME,), (NAME_DIFFERS,)),
        "BBG000AAAA09": _result("BBG000AAAA09", ("Gone Co",), (NAME_DIFFERS,)),
    }
    entries = [
        FigiEntry(FIGI, NAME, "aster"),
        FigiEntry(FIGI, NAME, "other"),
        FigiEntry("BBG000AAAA02", "Birch Co", "birch"),
        FigiEntry("not a figi", "Cedar Co", "cedar"),
    ]
    result = run_check(
        entries, enabled=True, previous=previous, options=Time().options(transport=recorder)
    )
    assert recorder.calls == [] and result.sent == ()
    assert result.failures == ("check failed: key format",)
    assert set(result.results) == {FIGI, "BBG000AAAA02", "not a figi"}
    assert result.results[FIGI].flags == (NAME_DIFFERS, TWO_ISSUERS)
    assert result.results[FIGI].failure == "check failed: key format"
    assert result.results["BBG000AAAA02"].failure == "check failed: key format"
    assert result.results["not a figi"].failure == "check failed: not a FIGI"
    assert "abc" not in repr(result) + caplog.text


def test_the_tls_context_ignores_sslkeylogfile(
    network: Network, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
):
    log = tmp_path / "keys.log"
    monkeypatch.setenv("SSLKEYLOGFILE", str(log))
    _live(_entries(1), Time())
    context = network.contexts[0]
    assert context is not None
    assert context.keylog_filename is None and not log.exists()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert context.verify_flags & ssl.VERIFY_X509_STRICT
    assert context.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN


@pytest.mark.parametrize(("status", "calls"), [(429, 3), (401, 1)])
def test_a_429_or_401_stops_the_run_and_marks_the_rest_not_sent(status: int, calls: int):
    recorder = Recorder(lambda figis, call: Reply(status, {"retry-after": "1"}, b""))
    entries = _entries(25)
    old = _result(entries[24].figi, (NAME,), (NAME_DIFFERS,), failure="check failed: HTTP 500")
    result = run_check(
        entries,
        enabled=True,
        previous={old.figi: old},
        options=Time().options(transport=recorder),
    )
    assert len(recorder.calls) == calls and len(result.sent) == 10
    assert result.failures == (
        f"check failed: HTTP {status}",
        f"check failed: 15 FIGIs not sent (HTTP {status})",
    )
    assert result.results[entries[0].figi].failure == f"check failed: HTTP {status}"
    for entry in entries[10:]:
        assert result.results[entry.figi].failure == f"check failed: not sent (HTTP {status})"
    assert result.results[old.figi].flags == (NAME_DIFFERS,)


def test_a_stop_is_logged(caplog: pytest.LogCaptureFixture):
    caplog.set_level("WARNING")
    recorder = Recorder(lambda figis, call: Reply(401, {}, b""))
    run_check(_entries(25), enabled=True, options=Time().options(transport=recorder))
    assert any("15 FIGIs not sent" in message for message in caplog.messages)


@pytest.mark.parametrize("name", ["x" * 513, "bad\udc80name"])
def test_a_reply_string_that_is_too_long_or_not_utf8_fails_its_batch(name: str):
    item = {"data": [{"name": name, "marketSector": "Corp"}]}
    recorder = Recorder(lambda figis, call: Reply(200, {}, json.dumps([item]).encode()))
    result = run_check(_entries(1), enabled=True, options=Time().options(transport=recorder))
    assert result.failures == ("check failed: reply shape",)


def test_a_reply_string_of_512_characters_is_kept():
    item = {"data": [{"name": "x" * 512, "marketSector": "Corp"}]}
    recorder = Recorder(lambda figis, call: Reply(200, {}, json.dumps([item]).encode()))
    result = run_check(_entries(1), enabled=True, options=Time().options(transport=recorder))
    assert result.failures == ()


def test_only_a_true_bool_switches_the_check_on():
    recorder = Recorder()
    options = Time().options(transport=recorder)
    result = run_check(_entries(1), enabled="false", options=options)  # type: ignore[arg-type]
    assert result.ran is False and recorder.calls == []


def test_the_session_repr_does_not_show_the_key():
    session = openfigi_check._Session(Recorder(), CheckOptions(), "test-key-0000", 1.0)
    assert "test-key-0000" not in repr(session)


# --- Mutation-gap tests ------------------------------------------------------------------------


def _header_map(request: urllib.request.Request) -> dict[str, str]:
    return {name.lower(): value for name, value in request.header_items()}


def test_the_request_carries_the_key_header_content_type_url_method_and_body(
    network: Network, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv(KEY_VARIABLE, "test-key-0000")
    _live(_entries(1), Time())
    request = network.requests[0]
    headers = _header_map(request)
    assert headers["x-openfigi-apikey"] == "test-key-0000"
    assert headers["content-type"] == "application/json"
    assert request.full_url == ENDPOINT and request.get_method() == "POST"
    assert json.loads(request.data or b"") == [
        {"idType": "ID_BB_GLOBAL", "idValue": "BBG000000000"}
    ]


def test_the_request_without_a_key_has_the_content_type_and_no_key_header(network: Network):
    _live(_entries(1), Time())
    headers = _header_map(network.requests[0])
    assert headers["content-type"] == "application/json"
    assert "x-openfigi-apikey" not in headers


class _Stream:
    """A raw stream of `count` one-byte reads, then the end (count None: never ends)."""

    def __init__(self, count: int | None) -> None:
        self.left = count

    def read1(self, size: int = -1) -> bytes:
        if self.left is None:
            return b"x"
        if self.left == 0:
            return b""
        self.left -= 1
        return b"x"


@pytest.mark.parametrize(("elapsed", "passes"), [(29.0, True), (30.0, True), (31.0, False)])
def test_the_read_deadline_is_30_seconds_from_the_first_clock_reading(elapsed: float, passes: bool):
    readings = iter([1000.0, 1000.0 + elapsed, 1000.0 + elapsed])
    stream = _Stream(1)
    if passes:
        assert openfigi_check._read_capped(stream, lambda: next(readings)) == b"x"
    else:
        with pytest.raises(TimeoutError):
            openfigi_check._read_capped(stream, lambda: next(readings))


def test_a_stream_that_never_ends_fails_as_too_slow():
    with pytest.raises(openfigi_check._BatchFailure) as caught:
        openfigi_check._read_capped(_Stream(None), lambda: 0.0)
    assert caught.value.reason == "reply too slow"


def test_no_wait_is_added_when_the_gap_equals_the_spacing_exactly():
    clock = Time()

    def answer(figis: list[str], call: int) -> Reply:
        clock.now += openfigi_check.UNKEYED_SPACING
        return _ok(figis)

    _live(_entries(11), clock, transport=Recorder(answer))
    assert clock.sleeps == []


@pytest.mark.parametrize("field", ["marketSector", "securityType"])
def test_an_over_long_sector_or_type_fails_its_batch(field: str):
    item = {"data": [{"name": NAME, "marketSector": "Corp", field: "x" * 513}]}
    recorder = Recorder(lambda figis, call: Reply(200, {}, json.dumps([item]).encode()))
    result = run_check(_entries(1), enabled=True, options=Time().options(transport=recorder))
    assert result.failures == ("check failed: reply shape",)


def test_a_not_found_result_is_whole():
    recorder = Recorder(lambda figis, call: Reply(200, {}, b'[{"warning": "none"}]'))
    entry = FigiEntry(FIGI, NAME, "aster")
    result = run_check([entry], enabled=True, options=Time().options(transport=recorder))
    assert result.results[FIGI] == FigiResult(FIGI, (NAME,), (NOT_FOUND,), None, None, None, None)


def test_a_failed_figi_is_whole_with_and_without_a_prior():
    recorder = Recorder(lambda figis, call: Reply(500, {}, b""))
    options = Time().options(transport=recorder)
    entry = FigiEntry(FIGI, NAME, "aster")
    fresh = run_check([entry], enabled=True, options=options).results[FIGI]
    assert fresh == FigiResult(FIGI, (NAME,), (), None, None, None, "check failed: HTTP 500")
    prior = FigiResult(FIGI, ("Old Co",), (NAME_DIFFERS,), "Old Co", "Equity", "Bond", None)
    again = run_check([entry], enabled=True, previous={FIGI: prior}, options=options).results[FIGI]
    assert again == FigiResult(
        FIGI, (NAME,), (NAME_DIFFERS,), "Old Co", "Equity", "Bond", "check failed: HTTP 500"
    )


def test_a_malformed_figi_and_a_skipped_figi_keep_their_prior_fields():
    prior_bad = FigiResult("not a figi", ("Old",), (NAME_DIFFERS,), "Old", "Equity", "Bond", None)
    prior_ok = FigiResult(FIGI, (NAME,), (NAME_DIFFERS,), "Seen", "Equity", "Bond", None)
    entries = [FigiEntry("not a figi", NAME, "a"), FigiEntry(FIGI, NAME, "b")]
    previous = {"not a figi": prior_bad, FIGI: prior_ok}
    recorder = Recorder()
    result = run_check(
        entries, enabled=True, previous=previous, options=Time().options(transport=recorder)
    )
    assert recorder.calls == []
    assert result.results[FIGI] == prior_ok
    assert result.results["not a figi"] == FigiResult(
        "not a figi", (NAME,), (NAME_DIFFERS,), "Old", "Equity", "Bond", "check failed: not a FIGI"
    )


def test_a_malformed_key_keeps_prior_fields_and_reports_ran_and_nothing_sent(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv(KEY_VARIABLE, "abc\n")
    prior = FigiResult(FIGI, (NAME,), (NAME_DIFFERS,), "Seen", "Equity", "Bond", None)
    result = run_check(
        [FigiEntry(FIGI, NAME, "a")],
        enabled=True,
        previous={FIGI: prior},
        options=Time().options(transport=Recorder()),
    )
    assert result.ran is True and result.sent == ()
    assert result.failures == (openfigi_check.KEY_FAILURE,)
    assert result.results[FIGI] == FigiResult(
        FIGI, (NAME,), (NAME_DIFFERS,), "Seen", "Equity", "Bond", openfigi_check.KEY_FAILURE
    )


def test_each_warning_names_its_cause(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    caplog.set_level("WARNING")
    run_check(
        _entries(1),
        enabled=True,
        options=Time().options(transport=Recorder(lambda f, c: Reply(500, {}, b""))),
    )
    assert "OpenFIGI check: a batch of 1 FIGIs failed: HTTP 500" in caplog.messages
    caplog.clear()
    run_check(
        _entries(25),
        enabled=True,
        options=Time().options(transport=Recorder(lambda f, c: Reply(401, {}, b""))),
    )
    assert "OpenFIGI check stopped (HTTP 401): 15 FIGIs not sent" in caplog.messages
    caplog.clear()
    monkeypatch.setenv(KEY_VARIABLE, "abc\n")
    run_check(_entries(1), enabled=True, options=Time().options(transport=Recorder()))
    assert (
        f"OpenFIGI check sent nothing: {KEY_VARIABLE} has an unusable key format" in caplog.messages
    )
    caplog.clear()
    monkeypatch.delenv(KEY_VARIABLE)
    _live(_entries(10_010), Time(), transport=Recorder())
    assert "OpenFIGI check: 10 FIGIs not sent (cap)" in caplog.messages


def test_a_malformed_figi_and_a_skipped_figi_without_a_prior_keep_their_own_figi(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv(KEY_VARIABLE, "abc\n")
    entries = [FigiEntry("not a figi", NAME, "a"), FigiEntry(FIGI, NAME, "b")]
    result = run_check(entries, enabled=True, options=Time().options(transport=Recorder()))
    assert result.results["not a figi"].figi == "not a figi"
    assert result.results[FIGI].figi == FIGI
