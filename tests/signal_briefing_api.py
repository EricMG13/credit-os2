"""Shared in-process Signal briefing API helpers for the briefing tests."""

from __future__ import annotations

from functools import partial
from typing import Any

from deploy_workflow.accounts.store import Account
from deploy_workflow.http_base import Reply
from deploy_workflow.signal import service
from deploy_workflow.signal.routing import Incoming
from react_frontend.signal_host import SignalHost


def _api(h: SignalHost, a: Account, m: str, p: str, d: dict[str, Any] | None = None) -> Reply:
    fn = partial(dict, d or {})
    req = Incoming(m, p, "", a, body=fn, optional_body=fn, scope_provider=h.scope_provider)
    try:
        return service.answer(h.loop.root, h.loop, req)
    except Reply as reply:
        return reply


def _queue(h: SignalHost, acct: Account, form: dict[str, Any]) -> tuple[int, int]:
    cr = _api(h, acct, "POST", "/api/briefings", form)
    assert cr.status == 200, cr.body
    bid = int(cr.body["id"])
    qr = _api(h, acct, "POST", f"/api/briefings/{bid}/run")
    assert qr.status == 200, qr.body
    return bid, int(qr.body["id"])
