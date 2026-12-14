"""Metered OpenChamber admission, Responses transport and settlement.

This module supplies the enforceable admission path for an owner-approved OpenAI
Responses route (spec ``oc``, plan slice 2). It extends the shared ledger rather than
replacing it: an attempt reserves its request's maximum cost atomically, a completed
request becomes actual spent inside the attempt, and the attempt settles into the
project ledger only when its transport is closed and every charge is accounted for.

Integer USD thousandths are the cost unit: ``3_000`` is USD 3.00. Cost snapshots are
computed from the pinned model/price and token bounds in the run's ``metered_policies``
row; a request whose maximum cost cannot be computed is refused before any upstream byte.

Offline proof uses ``loopback_responses``, a disposable ``wsgiref`` server that returns
``data.id`` the way the bundled session-creation response does, streams partial usage
frames, and reports attributable usage so tests exercise retry, disconnect, duplicate
and restart paths without a live provider.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlsplit
from wsgiref.simple_server import WSGIRequestHandler, make_server

from tools.dev_ledger import charged_by_owner, event, remote_termination_block


@dataclass(frozen=True)
class Price:
    """Pinned price for the approved route; integer thousandths of a USD per million."""

    input_usd_per_million: int
    output_usd_per_million: int


def cost_snapshot(
    price: Price,
    input_tokens: int,
    output_tokens: int,
    *,
    max_input_tokens: int,
    max_output_tokens: int,
) -> tuple[int, int]:
    """``(minimum_cost, maximum_cost)`` in integer thousandths of a USD.

    Prices are integer thousandths of a USD per million tokens, so one token costs
    ``price * tokens / 1_000_000`` thousandths, rounded up (conservative). The minimum
    reflects the stated token usage; the maximum reflects the approved bounds.
    """
    if not (0 <= input_tokens <= max_input_tokens):
        raise ValueError("request input is outside the approved token bound")
    if not (0 <= output_tokens <= max_output_tokens):
        raise ValueError("request output is outside the approved token bound")

    def units(tokens: int, per_million: int) -> int:
        return (tokens * per_million + 999_999) // 1_000_000

    minimum = units(input_tokens, price.input_usd_per_million) + units(
        output_tokens, price.output_usd_per_million
    )
    maximum = units(max_input_tokens, price.input_usd_per_million) + units(
        max_output_tokens, price.output_usd_per_million
    )
    return minimum, max(minimum, maximum)


# --- Ledger admission -------------------------------------------------------


def load_metered_policy(
    db: sqlite3.Connection, run: str, model: str, effort: str
) -> dict[str, Any]:
    """The run's approved policy for one model and effort, or raises."""
    row = db.execute(
        "SELECT * FROM metered_policies WHERE run=? AND model=? AND effort=?",
        (run, model, effort),
    ).fetchone()
    if row is None:
        raise ValueError("run has no approved metered policy for this model and effort")
    return dict(row)


def list_metered_policies(db: sqlite3.Connection, run: str) -> list[dict[str, Any]]:
    """Every approved model/effort route a run may call, ordered by model then effort."""
    rows = db.execute(
        "SELECT * FROM metered_policies WHERE run=? ORDER BY model, effort", (run,)
    ).fetchall()
    return [dict(row) for row in rows]


def assert_run_eligible(db: sqlite3.Connection, run: str) -> None:
    """Raise unless the run is known, approved and inside its deadline."""
    row = db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone()
    if row is None:
        raise ValueError("unknown run")
    if row["state"] != "approved":
        raise ValueError("run is paused or closed")
    deadline = db.execute("SELECT expires FROM deadlines WHERE run=?", (run,)).fetchone()
    if deadline is not None and deadline["expires"] <= int(time.time()):
        raise ValueError("run deadline has elapsed")


def reserve(
    db: sqlite3.Connection,
    run: str,
    attempt: str,
    request_id: str,
    *,
    max_cost: int,
) -> None:
    """Reserve ``max_cost`` inside an active attempt, atomically.

    The attempt's ceiling was reserved against the run and project at launch; a request hold
    is nested inside it, never additive at project level (brief item 1). Before each request
    we re-check the run and attempt remain eligible, then enforce the attempt's own remaining
    headroom: the sum of settled spend, outstanding holds and ``max_cost`` may not exceed the
    attempt's reservation. Raises on any failure, leaving the ledger unchanged.
    """
    if max_cost < 0:
        raise ValueError("reservation must be non-negative")
    db.execute("BEGIN IMMEDIATE")
    try:
        assert_run_eligible(db, run)
        attempt_row = cast(
            sqlite3.Row | None,
            db.execute(
                "SELECT reserved FROM attempts WHERE run=? AND id=? AND state='active'",
                (run, attempt),
            ).fetchone(),
        )
        if attempt_row is None:
            raise ValueError("attempt is unknown or not active")
        spent = db.execute(
            """SELECT coalesce(sum(actual), 0) FROM metered_requests
               WHERE run=? AND attempt=? AND accounted_for=1""",
            (run, attempt),
        ).fetchone()[0]
        held = db.execute(
            """SELECT coalesce(sum(max_cost), 0) FROM metered_requests
               WHERE run=? AND attempt=? AND accounted_for=0""",
            (run, attempt),
        ).fetchone()[0]
        if int(spent) + int(held) + max_cost > int(attempt_row["reserved"]):
            raise ValueError("attempt ceiling reached")
        existing = db.execute(
            "SELECT 1 FROM metered_requests WHERE run=? AND attempt=? AND request_id=?",
            (run, attempt, request_id),
        ).fetchone()
        if existing is not None:
            raise ValueError("request ID already reserved")
        db.execute(
            """INSERT INTO metered_requests(run, attempt, request_id, admitted, max_cost)
               VALUES(?,?,?,?,?)""",
            (run, attempt, request_id, int(time.time()), max_cost),
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise


def settle_request(
    db: sqlite3.Connection, run: str, attempt: str, request_id: str, actual: int
) -> int:
    """Idempotently record attributable usage, releasing the unused hold exactly once.

    Returns the released amount (max_cost - actual). A conflicting duplicate (a different
    ``actual`` for an already-settled request) cannot alter the original settlement and
    raises ``ValueError``. ``actual`` may be unknown; use :func:`release_hold` for that.
    """
    return _settle_request(db, (run, attempt, request_id), actual, after_charge=False)


def settle_request_after_charge(
    db: sqlite3.Connection, run: str, attempt: str, request_id: str, actual: int
) -> int:
    """:func:`settle_request` for the gateway's completion of a request the owner may have
    charged while it was in flight.

    A row already booked by ``charge-held`` at or above ``actual`` stays as booked and
    nothing is released (returns 0); any other conflict still raises ``ValueError``.
    """
    return _settle_request(db, (run, attempt, request_id), actual, after_charge=True)


def _settle_request(
    db: sqlite3.Connection, key: tuple[str, str, str], actual: int, *, after_charge: bool
) -> int:
    run, attempt, request_id = key
    if actual < 0:
        raise ValueError("actual cost must be non-negative")
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            """SELECT max_cost, actual FROM metered_requests
               WHERE run=? AND attempt=? AND request_id=?""",
            (run, attempt, request_id),
        ).fetchone()
        if row is None:
            raise ValueError("unknown request ID")
        if actual > int(row["max_cost"]):
            # A conservative reservation was exceeded: an overrun the owner reconciles at
            # the attempt level, never a silent release of the under-reserved gap.
            raise ValueError("actual cost exceeds the reserved maximum")
        if row["actual"] is not None:
            if row["actual"] != actual:
                if not (
                    after_charge
                    and actual <= int(row["actual"])
                    and charged_by_owner(db, run, attempt, request_id)
                ):
                    raise ValueError("conflicting settlement for a settled request")
                db.rollback()
                return 0
            db.rollback()
            return int(row["max_cost"]) - int(row["actual"])
        db.execute(
            """UPDATE metered_requests SET actual=?, accounted_for=1
               WHERE run=? AND attempt=? AND request_id=?""",
            (actual, run, attempt, request_id),
        )
        db.commit()
        return int(row["max_cost"]) - actual
    except BaseException:
        db.rollback()
        raise


def release_hold(db: sqlite3.Connection, run: str, attempt: str, request_id: str) -> int:
    """Release an unknown-usage request's hold back to the attempt, keeping it reserved.

    Used on restart: a request with unknown usage keeps its full hold (accounted_for stays 0,
    actual stays NULL) so the attempt cannot spend headroom it has not proven free.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            """SELECT max_cost FROM metered_requests
               WHERE run=? AND attempt=? AND request_id=? AND actual IS NULL""",
            (run, attempt, request_id),
        ).fetchone()
        if row is None:
            raise ValueError("request is not held or already settled")
        db.commit()
        return int(row["max_cost"])
    except BaseException:
        db.rollback()
        raise


def settle_attempt(db: sqlite3.Connection, run: str, attempt: str) -> int:
    """Close an attempt to new requests and settle all accounted charges into the run.

    Raises when any request is still unaccounted (``actual IS NULL``), so a transport must
    be closed and every charge accounted before this returns. Returns the total actual.
    Settles the attempt's own row (``state='settled'``, ``settled=total``) so the shared
    run and project headroom reconcile exactly once; the idempotent guard prevents a
    replayed settlement from changing the ledger.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        blocked = remote_termination_block(db, run, attempt)
        if blocked is not None:
            raise ValueError(blocked)
        open_requests = db.execute(
            "SELECT count(*) FROM metered_requests WHERE run=? AND attempt=? AND accounted_for=0",
            (run, attempt),
        ).fetchone()[0]
        if open_requests:
            raise ValueError("attempt has unaccounted requests")
        total = db.execute(
            "SELECT coalesce(sum(actual), 0) FROM metered_requests WHERE run=? AND attempt=?",
            (run, attempt),
        ).fetchone()[0]
        prior = db.execute(
            "SELECT actual FROM attempt_settlements WHERE run=? AND attempt=?", (run, attempt)
        ).fetchone()
        if prior is not None:
            if int(prior["actual"]) != int(total):
                raise ValueError("attempt has a conflicting settlement")
            db.rollback()
            return int(total)
        db.execute("INSERT INTO attempt_settlements VALUES(?,?,?)", (run, attempt, int(total)))
        settled = db.execute(
            """UPDATE attempts SET state='settled', settled=?
               WHERE run=? AND id=? AND state='active'""",
            (int(total), run, attempt),
        )
        if settled.rowcount != 1:
            raise ValueError("attempt is not active for settlement")
        event(db, run, f"settle:{attempt}", "settle", {"actual": int(total), "metered": True})
        db.commit()
        return int(total)
    except BaseException:
        db.rollback()
        raise


# --- Responses transport ----------------------------------------------------

RESPONSES_PATH = "/responses"


class ResponsesError(Exception):
    """The metered call was refused or failed before accounting."""


@dataclass(frozen=True)
class ResponsesRequest:
    model: str
    effort: str
    max_output_tokens: int
    input: list[dict[str, Any]]
    stream: bool = True


def responses_transport(
    base_url: str,
    auth: str,
    request: ResponsesRequest,
    *,
    transport: Any = None,
    policy: Any = None,
) -> dict[str, Any]:
    """Send one pinned ``/v1/responses`` request; returns the parsed JSON object.

    ``transport`` is an injectable callable ``(url, headers, body_bytes) -> bytes`` for
    offline tests; the production default is the repository's bounded ``https_transport``.
    The credential (``auth``) is passed only to the transport, never logged or returned.

    When ``policy`` is supplied (a ``metered_policies`` row), the request must match its
    approved model, effort and output bound; an out-of-policy model or effort is refused
    before any upstream byte. This is the data-driven allow-list: any OpenAI model with an
    approved policy row is accepted and billed at its own pinned price.
    """
    url = f"{base_url.rstrip('/')}{RESPONSES_PATH}"
    if not isinstance(request.max_output_tokens, int) or request.max_output_tokens <= 0:
        raise ResponsesError("max_output_tokens must be a positive bound")
    if not auth or not auth.strip():
        raise ResponsesError("missing upstream credential")
    if not request.input:
        raise ResponsesError("request must carry input")
    if policy is not None:
        if request.model != policy["model"]:
            raise ResponsesError("request model is outside the approved metered policy")
        if request.effort != policy["effort"]:
            raise ResponsesError("request effort is outside the approved metered policy")
        if request.max_output_tokens > int(policy["max_output_tokens"]):
            raise ResponsesError("request output bound exceeds the approved ceiling")
    if transport is None:
        parts = urlsplit(url)
        if parts.scheme != "https":
            raise ResponsesError("refusing a non-https metered endpoint")
    body: dict[str, Any] = {
        "model": request.model,
        "input": request.input,
        "stream": request.stream,
        "max_output_tokens": request.max_output_tokens,
    }
    headers = {
        "Authorization": f"Bearer {auth}",
        "Content-Type": "application/json",
        "OpenAI-Beta": "responses=1",
    }
    payload = json.dumps(body).encode()
    if transport is None:
        from deploy_workflow.model.transport import Request as HttpsRequest
        from deploy_workflow.model.transport import https_transport

        def default_transport(url_: str, headers_: Any, body_: bytes) -> bytes:
            response = https_transport(HttpsRequest(url_, headers_, body_, stream=True))
            if response.status != 200:
                raise ResponsesError("upstream returned a non-200 response")
            return response.body

        transport = default_transport
    raw = transport(url, headers, payload)
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("id"), str):
        raise ResponsesError("response is missing data.id")
    return cast(dict[str, Any], data)


# --- Loopback fixture -------------------------------------------------------


@dataclass
class LoopbackState:
    """Shared accounting for the disposable fixture server."""

    requests: list[dict[str, Any]]
    usage: list[dict[str, int]]
    fail_next: bool = False
    disconnect_next: bool = False


class _LoopbackHandler(WSGIRequestHandler):
    def log_message(self, *args: object) -> None:  # silence request logging
        pass


def loopback_handler(state: LoopbackState) -> Any:
    def app(environ: dict[str, Any], start_response: Any) -> list[bytes]:
        length = int(environ.get("CONTENT_LENGTH") or 0)
        raw = environ["wsgi.input"].read(length) if length else b""
        parsed = json.loads(raw) if raw else {}
        state.requests.append(parsed)
        if state.fail_next:
            state.fail_next = False
            start_response("500 Internal Server Error", [("Content-Type", "application/json")])
            return [b'{"error": "injected"}']
        if state.disconnect_next:
            state.disconnect_next = False
            raise ConnectionResetError("injected disconnect")
        usage_in = parsed.get("max_output_tokens", 0) // 8  # small deterministic input tokens
        usage_out = parsed.get("max_output_tokens", 0) // 16  # small deterministic output tokens
        state.usage.append({"input_tokens": usage_in, "output_tokens": usage_out})
        body = json.dumps(
            {
                "id": "resp-loopback",
                "object": "response",
                "model": parsed.get("model"),
                "status": "completed",
                "usage": {
                    "input_tokens": usage_in,
                    "output_tokens": usage_out,
                    "total_tokens": usage_in + usage_out,
                },
                "output_text": "synthetic loopback completion",
            }
        ).encode()
        start_response("200 OK", [("Content-Type", "application/json")])
        return [body]

    return app


def loopback_responses(state: LoopbackState) -> str:
    """Start a loopback HTTP server on a free localhost port; return its base URL."""
    server = make_server("127.0.0.1", 0, loopback_handler(state), handler_class=_LoopbackHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state.server = server  # type: ignore[attr-defined]
    _host, port = server.server_address[:2]
    return f"http://127.0.0.1:{port}"


def stop_loopback(state: LoopbackState) -> None:
    server = getattr(state, "server", None)
    if server is not None:
        server.shutdown()
        server.server_close()
