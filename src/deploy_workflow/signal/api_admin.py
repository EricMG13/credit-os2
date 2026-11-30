"""Signal's Admin-only moderation routes, reusing the CLI's domain operations."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime

from deploy_workflow.http_base import Reply, refuse
from deploy_workflow.signal import groups, store, threads
from deploy_workflow.signal.groups import NotFound
from deploy_workflow.signal.routing import ID, Req, Route
from deploy_workflow.signal.texts import SOURCE_KIND_LABELS


def _admin(req: Req) -> None:
    if req.person.role != "owner":
        raise refuse(403, "only an Admin can do this")


def _id(req: Req) -> int:
    return int(req.groups[0])


_PENDING_PAGE = 50


def _pending_sources(req: Req) -> Reply:
    _admin(req)
    after = req.params.get("after", "0")
    if not re.fullmatch(ID, after):
        raise refuse(400, "the source cursor must be a numeric id")
    rows = req.db.execute(
        "SELECT id, name, kind, proposed_by, review_revision FROM sources"
        " WHERE state='proposed' AND id>? ORDER BY id LIMIT ?",
        (int(after), _PENDING_PAGE + 1),
    ).fetchall()
    page = [
        {
            "id": str(row["id"]),
            "name": row["name"],
            "kind": SOURCE_KIND_LABELS[row["kind"]],
            "by": row["proposed_by"],
            "revision": row["review_revision"],
        }
        for row in rows[:_PENDING_PAGE]
    ]
    return Reply(200, {"sources": page, "more": len(rows) > _PENDING_PAGE})


def _pending_count(req: Req) -> Reply:
    _admin(req)
    count = req.db.execute("SELECT COUNT(*) FROM sources WHERE state='proposed'").fetchone()[0]
    return Reply(200, {"pending": count})


def _source(req: Req, state: str) -> Reply:
    _admin(req)
    source_id = _id(req)
    try:
        store.set_source_state(req.db, source_id, state)
    except store.StoreError as error:
        raise refuse(400, str(error)) from None
    return Reply(200, {"id": str(source_id), "state": state})


def _review_source(req: Req) -> Reply:
    _admin(req)
    body = req.body()
    revision, state = body.get("revision"), body.get("state")
    if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{32}", revision):
        raise refuse(400, "the review needs the proposal revision")
    if state not in ("approved", "paused"):
        raise refuse(400, "choose approved or paused for the proposal")
    source_id = _id(req)
    try:
        store.decide_proposal(req.db, source_id, revision, state)
    except store.Conflict as error:
        raise refuse(409, str(error)) from None
    return Reply(200, {"id": str(source_id), "state": state})


def _approve(req: Req) -> Reply:
    return _source(req, "approved")


def _pause(req: Req) -> Reply:
    return _source(req, "paused")


def _thread(req: Req) -> Reply:
    _admin(req)
    try:
        threads.remove_thread(req.db, _id(req))
    except NotFound as error:
        raise refuse(404, str(error)) from None
    return Reply(200, {"removed": True})


def _comment(req: Req) -> Reply:
    _admin(req)
    try:
        threads.moderate_comment(req.db, _id(req), lambda: datetime.now(UTC))
    except NotFound as error:
        raise refuse(404, str(error)) from None
    return Reply(200, {"removed": True})


def _group(req: Req) -> Reply:
    _admin(req)
    body = req.body()
    cascade = body.get("with_threads")
    if not isinstance(cascade, bool):
        raise refuse(400, "the request needs with_threads as a boolean")
    try:
        groups.remove_group(req.db, _id(req), with_threads=cascade)
    except groups.GroupError as error:
        raise refuse(error.status, str(error)) from None
    return Reply(200, {"removed": True})


def _route(method: str, path: str, handler: Callable[[Req], Reply]) -> Route:
    return Route(method, re.compile(path), handler)


ROUTES: tuple[Route, ...] = (
    _route("GET", "/api/admin/sources/pending-count", _pending_count),
    _route("GET", "/api/admin/sources/pending", _pending_sources),
    _route("POST", f"/api/admin/sources/{ID}/review", _review_source),
    _route("POST", f"/api/admin/sources/{ID}/approve", _approve),
    _route("POST", f"/api/admin/sources/{ID}/pause", _pause),
    _route("DELETE", f"/api/admin/threads/{ID}", _thread),
    _route("DELETE", f"/api/admin/comments/{ID}", _comment),
    _route("POST", f"/api/admin/groups/{ID}/remove", _group),
)
