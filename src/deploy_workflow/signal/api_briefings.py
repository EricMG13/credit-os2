"""Signal's HTTP routes for multi-horizon briefings."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from deploy_workflow.http_base import Reply, refuse
from deploy_workflow.signal import briefings as bf
from deploy_workflow.signal.briefings import BriefingError, ScopePrincipal
from deploy_workflow.signal.routing import ID, Req, Route


def _refusing(fn: Callable[[Req, ScopePrincipal], Any]) -> Callable[[Req], Reply]:
    def run(req: Req) -> Reply:
        p = ScopePrincipal(
            req.person.name, req.person.role, account=req.account, mode=req.principal_mode
        )
        try:
            return Reply(200, fn(req, p))
        except BriefingError as err:
            raise refuse(err.status, str(err)) from None

    return run


def _list(r: Req, p: ScopePrincipal) -> Any:
    return {"briefings": bf.list_briefings(r.db, p, r.scope_provider)}


def _create(r: Req, p: ScopePrincipal) -> Any:
    return bf.create_briefing(r.db, p, r.body(), r.scope_provider)


def _get(r: Req, p: ScopePrincipal) -> Any:
    return bf.get_briefing(r.db, p, int(r.groups[0]), r.scope_provider)


def _share(r: Req, p: ScopePrincipal) -> Any:
    sh = r.body().get("shared")
    if type(sh) is not bool:
        raise refuse(400, "the request needs shared as a boolean")
    return bf.set_sharing(r.db, p, int(r.groups[0]), shared=sh, scope_provider=r.scope_provider)


def _run(r: Req, p: ScopePrincipal) -> Any:
    return bf.queue_run(r.db, p, int(r.groups[0]), datetime.now(UTC), r.scope_provider)


ROUTES: tuple[Route, ...] = (
    Route("GET", re.compile("/api/briefings"), _refusing(_list)),
    Route("POST", re.compile("/api/briefings"), _refusing(_create)),
    Route("GET", re.compile(f"/api/briefings/{ID}"), _refusing(_get)),
    Route("POST", re.compile(f"/api/briefings/{ID}/share"), _refusing(_share)),
    Route("POST", re.compile(f"/api/briefings/{ID}/run"), _refusing(_run)),
)
