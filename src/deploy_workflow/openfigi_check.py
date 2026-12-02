"""OpenFIGI check: confirm the FIGIs read from the RV book against OpenFIGI's v3 mapping.

An optional, switched-off-by-default outbound call (ruling G-23; spec 6.2a). Only FIGIs leave the
machine: the body holds `{"idType": "ID_BB_GLOBAL", "idValue": <figi>}` items and nothing else, and
the URL is the fixed `ENDPOINT`. The API key, when `OPENFIGI_API_KEY` is set, is read from the
environment at each run, format-checked before any request and sent only as `X-OPENFIGI-APIKEY`;
it is never logged, returned, put in an exception or reason, or written anywhere.

The check only raises flags. A returned FIGI never replaces a stored one. A batch that fails
(status, network, TLS, bad reply) marks only its own FIGIs with "check failed: <reason>", the
reason being a status or an exception class name, never the exception's text, and the run goes on
with the next batch (a logged fail-open). Two statuses end the run: after HTTP 429 (its tries
spent) or HTTP 401 the remaining FIGIs are not sent, keep their previous flags and are marked
"check failed: not sent (<reason>)". `CheckOptions.stop`, when it turns true, ends the run the same
way with the reason "stopped", before each batch and before each retry. A malformed key sends
nothing. Earlier batches and previous results are never altered.

Standard library only.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import IO, Any, Final, Protocol

from deploy_vii.inputs.portfolio_export import FIGI as _FIGI_SHAPE
from deploy_workflow.market_file import _name

logger = logging.getLogger(__name__)

ENDPOINT: Final = "https://api.openfigi.com/v3/mapping"
KEY_VARIABLE: Final = "OPENFIGI_API_KEY"
NOT_FOUND = "not found"
NAME_DIFFERS = "name differs"
TWO_ISSUERS = "two issuers"
SECTOR_NOT_CORP = "marketSector not Corp"
TYPE_NOT_ACCEPTED = "type not accepted"

KEY_FAILURE: Final = "check failed: key format"
_KEY_SHAPE: Final = re.compile(r"[A-Za-z0-9-]{1,128}")
_KEY_HEADER: Final = "X-OPENFIGI-APIKEY"
TIMEOUT_SECONDS: Final = 30
DEADLINE_SECONDS: Final = 30.0
MAX_REPLY_BYTES: Final = 2 * 1024 * 1024
_CHUNK: Final = 64 * 1024
_MAX_READS: Final = 1000
KEYED_BATCH: Final = 100
UNKEYED_BATCH: Final = 10
KEYED_SPACING: Final = 60 / 250
UNKEYED_SPACING: Final = 60 / 25
MAX_BATCHES: Final = 1000
MAX_TRIES: Final = 3
MAX_FIELD_CHARS: Final = 512
STOPPED: Final = "stopped"
_STOPS: Final = frozenset({"HTTP 429", "HTTP 401", STOPPED})
RETRY_CAP: Final = 60
_CAP_FAILURE: Final = "check failed: not sent (cap)"
_NOT_A_FIGI: Final = "check failed: not a FIGI"


@dataclass(frozen=True)
class FigiEntry:
    figi: str
    borrower_name: str
    issuer: str  # whom the FIGI is stored under (app issuer key, else Borrower Name)


@dataclass(frozen=True)
class Reply:
    status: int
    headers: Mapping[str, str]  # names lower-cased
    body: bytes


Transport = Callable[[bytes, Mapping[str, str]], Reply]


@dataclass(frozen=True)
class FigiResult:
    figi: str
    checked_names: tuple[str, ...]  # the Borrower Names compared, distinct, sorted
    flags: tuple[str, ...]
    returned_name: str | None
    market_sector: str | None
    security_type: str | None
    failure: str | None  # "check failed: <reason>" when its batch failed


@dataclass(frozen=True)
class CheckResult:
    ran: bool  # False when the switch is off
    results: Mapping[str, FigiResult]  # by FIGI as stored
    failures: tuple[
        str, ...
    ]  # "check failed: <reason>" per failed batch, plus any stop, cap or key-format line
    sent: tuple[str, ...]  # FIGIs sent, in order


def _never() -> bool:
    return False


@dataclass(frozen=True)
class CheckOptions:
    accepted_types: frozenset[str] | None = None
    transport: Transport | None = None  # None: _post
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    stop: Callable[[], bool] = _never  # true: send no further request (checked before each one)


class _BatchFailure(Exception):
    """A batch failed for a reason this module names; `reason` never holds the key."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _Stopped(_BatchFailure):
    """`CheckOptions.stop` turned true before a request. `after_send`: an earlier try of this
    batch had already gone out (a retry after HTTP 429)."""

    def __init__(self, *, after_send: bool) -> None:
        super().__init__(STOPPED)
        self.after_send = after_send


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect: a 3xx then surfaces as an HTTP error status."""

    def redirect_request(  # noqa: PLR0913
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        return None


# --- The default transport ---------------------------------------------------------------------


def _opener() -> urllib.request.OpenerDirector:
    # Not create_default_context(): that honours SSLKEYLOGFILE and would write TLS secrets to disk.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # The flags create_default_context() sets, which a bare SSLContext lacks.
    context.verify_flags |= (
        ssl.VERIFY_X509_STRICT | ssl.VERIFY_X509_TRUSTED_FIRST | ssl.VERIFY_X509_PARTIAL_CHAIN
    )
    return urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=context))


class _Readable(Protocol):
    def read1(self, size: int = ..., /) -> bytes: ...


def _read_capped(stream: _Readable, clock: Callable[[], float]) -> bytes:
    """Read at most MAX_REPLY_BYTES, within DEADLINE_SECONDS measured by `clock`."""
    started = clock()
    chunks: list[bytes] = []
    total = 0
    for _ in range(_MAX_READS):
        chunk = stream.read1(_CHUNK)  # one socket read at most, so the deadline is checked often
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > MAX_REPLY_BYTES:
            raise _BatchFailure("reply too large")
        if clock() - started > DEADLINE_SECONDS:
            raise TimeoutError("reply deadline")
        chunks.append(chunk)
    raise _BatchFailure("reply too slow")


def _post(
    body: bytes, headers: Mapping[str, str], *, clock: Callable[[], float] = time.monotonic
) -> Reply:
    """POST `body` to ENDPOINT and return the reply, whatever its status (a 3xx is not followed)."""
    request = urllib.request.Request(ENDPOINT, data=body, headers=dict(headers), method="POST")
    try:
        with _opener().open(request, timeout=TIMEOUT_SECONDS) as response:
            return Reply(
                response.status,
                _lower(response.headers.items()),
                _read_capped(response, clock),
            )
    except urllib.error.HTTPError as error:
        with error:
            return Reply(error.code, _lower(error.headers.items()), _read_capped(error, clock))


def _lower(items: Sequence[tuple[str, str]] | Any) -> dict[str, str]:
    return {name.lower(): value for name, value in items}


# --- The run -------------------------------------------------------------------------------------


@dataclass
class _Session:
    transport: Transport
    options: CheckOptions
    key: str | None = field(repr=False)
    spacing: float
    last: float | None = None


def _retry_after(headers: Mapping[str, str]) -> int:
    text = headers.get("retry-after", "").strip()
    if text.isascii() and text.isdigit() and len(text) <= 6:
        return min(int(text), RETRY_CAP)
    return RETRY_CAP


def _pace(session: _Session) -> None:
    now = session.options.clock()
    if session.last is not None:
        gap = session.spacing - (now - session.last)
        if gap > 0:
            session.options.sleep(gap)
            now += gap
    session.last = now


def _send(
    body: bytes, headers: Mapping[str, str], session: _Session, *, retry: bool = False
) -> Reply:
    _pace(session)  # the pause can outlast a stop, so the stop is looked at after it
    if session.options.stop():
        raise _Stopped(after_send=retry)
    return session.transport(body, headers)


def _attempt(body: bytes, headers: Mapping[str, str], session: _Session) -> Reply:
    reply = _send(body, headers, session)
    for _ in range(MAX_TRIES - 1):
        if reply.status != 429:
            break
        session.options.sleep(_retry_after(reply.headers))
        reply = _send(body, headers, session, retry=True)
    return reply


def _string_ok(value: object) -> bool:
    if not isinstance(value, str):
        return True
    if len(value) > MAX_FIELD_CHARS:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _element_ok(element: object) -> bool:
    if not isinstance(element, dict):
        return False
    return all(_string_ok(element.get(name)) for name in ("name", "marketSector", "securityType"))


def _item_ok(item: object) -> bool:
    if not isinstance(item, dict):
        return False
    data = item.get("data")
    if isinstance(data, list):
        return all(_element_ok(element) for element in data)
    return isinstance(item.get("warning"), str) or isinstance(item.get("error"), str)


def _exchange(batch: Sequence[str], session: _Session) -> list[dict[str, Any]]:
    jobs = [{"idType": "ID_BB_GLOBAL", "idValue": figi} for figi in batch]
    headers = {"Content-Type": "application/json"}
    if session.key is not None:
        headers[_KEY_HEADER] = session.key
    reply = _attempt(json.dumps(jobs).encode(), headers, session)
    if reply.status != 200:
        raise _BatchFailure(f"HTTP {reply.status}")
    payload = json.loads(reply.body)
    if not isinstance(payload, list) or len(payload) != len(batch):
        raise _BatchFailure("reply shape")
    if not all(_item_ok(item) for item in payload):
        raise _BatchFailure("reply shape")
    return payload


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _judge(
    figi: str, names: tuple[str, ...], item: Mapping[str, Any], accepted: frozenset[str] | None
) -> FigiResult:
    data = item.get("data")
    elements: list[Mapping[str, Any]] = data if isinstance(data, list) else []
    if not elements:
        return FigiResult(figi, names, (NOT_FOUND,), None, None, None, None)
    flags: list[str] = []
    wanted = {_name(name) for name in names}
    returned = (_text(element.get("name")) for element in elements)
    if not any(name is not None and _name(name) in wanted for name in returned):
        flags.append(NAME_DIFFERS)
    off_sector = [e for e in elements if _text(e.get("marketSector")) != "Corp"]
    if off_sector:
        flags.append(SECTOR_NOT_CORP)
    off_type = (
        [e for e in elements if _text(e.get("securityType")) not in accepted]
        if accepted is not None
        else []
    )
    if off_type:
        flags.append(TYPE_NOT_ACCEPTED)
    return FigiResult(
        figi,
        names,
        tuple(flags),
        _text(elements[0].get("name")),
        _text((off_sector or elements)[0].get("marketSector")),
        _text((off_type or elements)[0].get("securityType")),
        None,
    )


def _failed(
    figi: str, names: tuple[str, ...], previous: FigiResult | None, failure: str
) -> FigiResult:
    if previous is None:
        return FigiResult(figi, names, (), None, None, None, failure)
    return replace(previous, checked_names=names, failure=failure)


def _reason(error: BaseException) -> str:
    return error.reason if isinstance(error, _BatchFailure) else type(error).__name__


def _run_batches(
    batches: Sequence[Sequence[str]],
    names: Mapping[str, tuple[str, ...]],
    previous: Mapping[str, FigiResult],
    session: _Session,
) -> tuple[dict[str, FigiResult], list[str], list[str], dict[str, str]]:
    """Outcomes, failure lines, FIGIs sent, and the FIGIs left unsent by a stop (with why)."""
    outcomes: dict[str, FigiResult] = {}
    failures: list[str] = []
    sent: list[str] = []
    accepted = session.options.accepted_types
    for number, batch in enumerate(batches[:MAX_BATCHES], start=1):
        if session.options.stop():
            return outcomes, failures, sent, _stopped(batches[number - 1 :], STOPPED, failures)
        sent.extend(batch)
        try:
            items = _exchange(batch, session)
        except _Stopped as error:
            if not error.after_send:
                del sent[len(sent) - len(batch) :]
            return outcomes, failures, sent, _stopped(batches[number - 1 :], STOPPED, failures)
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            RecursionError,
            _BatchFailure,
        ) as error:
            reason = _reason(error)
            logger.warning("OpenFIGI check: a batch of %d FIGIs failed: %s", len(batch), reason)
            failures.append(f"check failed: {reason}")
            for figi in batch:
                outcomes[figi] = _failed(figi, names[figi], previous.get(figi), failures[-1])
            if reason in _STOPS:
                return outcomes, failures, sent, _stopped(batches[number:], reason, failures)
            continue
        for figi, item in zip(batch, items, strict=True):
            outcomes[figi] = _judge(figi, names[figi], item, accepted)
    return outcomes, failures, sent, {}


def _stopped(rest: Sequence[Sequence[str]], reason: str, failures: list[str]) -> dict[str, str]:
    left = {figi: f"check failed: not sent ({reason})" for batch in rest for figi in batch}
    if left:
        failures.append(f"check failed: {len(left)} FIGIs not sent ({reason})")
        logger.warning("OpenFIGI check stopped (%s): %d FIGIs not sent", reason, len(left))
    return left


def _group(entries: Sequence[FigiEntry]) -> tuple[dict[str, tuple[str, ...]], set[str]]:
    """Sorted distinct Borrower Names per FIGI (first-seen order); FIGIs held by two issuers."""
    names: dict[str, set[str]] = {}
    issuers: dict[str, set[str]] = {}
    for entry in entries:
        names.setdefault(entry.figi, set()).add(entry.borrower_name)
        issuers.setdefault(entry.figi, set()).add(entry.issuer)
    shared = {figi for figi, owners in issuers.items() if len(owners) > 1}
    return {figi: tuple(sorted(found)) for figi, found in names.items()}, shared


def _needs_sending(figi: str, names: tuple[str, ...], previous: Mapping[str, FigiResult]) -> bool:
    before = previous.get(figi)
    return before is None or before.failure is not None or before.checked_names != names


def _with_two_issuers(result: FigiResult, shared: bool) -> FigiResult:
    flags = tuple(flag for flag in result.flags if flag != TWO_ISSUERS)
    return replace(result, flags=(*flags, TWO_ISSUERS) if shared else flags)


def _batch_size(key: str | None) -> int:
    return KEYED_BATCH if key is not None else UNKEYED_BATCH


def _read_key() -> tuple[str | None, bool]:
    """The key (None when unset or blank) and whether its format is acceptable."""
    raw = os.environ.get(KEY_VARIABLE, "")
    if not raw.strip():
        return None, True
    return raw, _KEY_SHAPE.fullmatch(raw) is not None


def _assemble(
    names: Mapping[str, tuple[str, ...]],
    shared: set[str],
    outcomes: Mapping[str, FigiResult],
    skipped: Mapping[str, str],
    before: Mapping[str, FigiResult],
) -> dict[str, FigiResult]:
    """One result per listed FIGI, as stored: sent, skipped (with why) or carried."""
    results: dict[str, FigiResult] = {}
    for figi, found in names.items():
        if not _FIGI_SHAPE.fullmatch(figi):
            result = _failed(figi, found, before.get(figi), _NOT_A_FIGI)
        elif figi in skipped:
            result = _failed(figi, found, before.get(figi), skipped[figi])
        else:
            result = outcomes.get(figi) or before[figi]
        results[figi] = _with_two_issuers(result, figi in shared)
    return results


def run_check(
    entries: Sequence[FigiEntry],
    *,
    enabled: bool,
    previous: Mapping[str, FigiResult] | None = None,
    options: CheckOptions = CheckOptions(),  # noqa: B008  (frozen, immutable)
) -> CheckResult:
    before = dict(previous or {})
    if enabled is not True:
        return CheckResult(False, before, (), ())
    key, key_ok = _read_key()
    names, shared = _group(entries)
    if not key_ok:
        logger.warning("OpenFIGI check sent nothing: %s has an unusable key format", KEY_VARIABLE)
        skipped = dict.fromkeys(names, KEY_FAILURE)
        return CheckResult(True, _assemble(names, shared, {}, skipped, before), (KEY_FAILURE,), ())
    to_send = [
        figi
        for figi in names
        if _FIGI_SHAPE.fullmatch(figi) and _needs_sending(figi, names[figi], before)
    ]
    size = _batch_size(key)
    batches = [to_send[start : start + size] for start in range(0, len(to_send), size)]
    transport = options.transport or (
        lambda body, headers: _post(body, headers, clock=options.clock)
    )
    session = _Session(
        transport, options, key, KEYED_SPACING if key is not None else UNKEYED_SPACING
    )
    outcomes, failures, sent, skipped = _run_batches(batches, names, before, session)
    left_out = to_send[MAX_BATCHES * size :] if not skipped else []
    if left_out:
        failures.append(f"check failed: {len(left_out)} FIGIs not sent (cap of {MAX_BATCHES})")
        logger.warning("OpenFIGI check: %d FIGIs not sent (cap)", len(left_out))
        skipped = dict.fromkeys(left_out, _CAP_FAILURE)
    results = _assemble(names, shared, outcomes, skipped, before)
    return CheckResult(True, results, tuple(failures), tuple(sent))
