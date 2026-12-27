"""Connected Forecast scenario and Snapshot transfer HTTP boundary."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from contextlib import ExitStack, contextmanager
from typing import TYPE_CHECKING, Any
from urllib.parse import SplitResult, parse_qs

from pydantic import BaseModel

from deploy_vii.live.schema import payload_document
from deploy_workflow import http_base
from deploy_workflow.iq import scenario_checkpoints as scenarios
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, issuer_grant_key
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE

from . import iq, iq_chat
from .routes_deliverables import _require_snapshot_csrf, _snapshot_db, _snapshot_identity

if TYPE_CHECKING:
    from collections.abc import Iterator

    from . import _AppRoutes, _SignalReplies

PREFIX = "/connected/iq/scenarios"
CONTEXT = PREFIX + "/context"
CHECKPOINTS = PREFIX + "/checkpoints"
_DETAIL = re.compile(CHECKPOINTS + r"/([0-9a-f]{32})(/transfer)?")


@contextmanager
def _stores(
    handler: _SignalReplies, routes: _AppRoutes, actor: int, *, transfer: bool
) -> Iterator[tuple[scenarios.ScenarioStores, Mapping[str, str]]]:
    deps = routes.iq_chat
    if not isinstance(deps, iq_chat.Deps):
        raise http_base.refuse(503, "iq_unavailable")
    library = iq._library(handler._layout)
    if library.status != "ready":
        raise http_base.refuse(409, "library_unavailable")
    revoked = (
        iq_chat._read_issuer_authority(deps.tools).revoked_issuers(actor)
        if AUTHORITY_ENV in os.environ
        else set()
    )
    runs = {
        run.folder: run.issuer_id
        for run in library.runs
        if run.issuer_id is not None and issuer_grant_key(run.issuer_id) not in revoked
    }
    names = {run.folder: run.name for run in library.runs if run.name and run.folder in runs}

    def allowed(folder: str, issuer: str) -> bool:
        return runs.get(folder) == issuer

    settings = handler._service.scheduler.settings
    host = routes.host_private_dir or settings.host_private_dir or handler.accounts
    args = (deps.store, actor, handler._layout, allowed)
    with ExitStack() as connections:
        db = None
        if host is not None and os.path.lexists(host / HOST_PRIVATE_FILE):
            try:
                _, db = connections.enter_context(
                    _snapshot_db(handler, routes, read_only=not transfer)
                )
            except http_base.Reply as error:
                if error.status != 503 or error.body != {"error": "snapshot_store_unavailable"}:
                    raise
                # _snapshot_db logged the failed open. Checkpoint history can still be read.
        resources = scenarios.ScenarioStores(
            *args, host_db=db, writable=not routes.preview, issuer_names=names
        )
        yield resources, runs


def _query(url: SplitResult, name: str) -> str | None:
    values = parse_qs(url.query, keep_blank_values=True).get(name, [])
    if not values:
        return None
    if len(values) != 1 or not values[0]:
        raise http_base.refuse(400, "invalid_request")
    return values[0]


def _body[Request: BaseModel](handler: _SignalReplies, model: type[Request]) -> Request:
    raw = handler.sized_body(256 * 1024)
    try:
        body = payload_document(raw.decode("utf-8"), exact=True)
        if body is None:
            raise http_base.refuse(400, "invalid_request")
        return model.model_validate(body)
    except ValueError as error:
        if isinstance(error, scenarios.ScenarioError):
            raise
        raise http_base.refuse(400, "invalid_request") from error


def _live(
    stores: scenarios.ScenarioStores, runs: Mapping[str, str], folder: str | None
) -> scenarios.LiveBaseline:
    if folder is None or folder not in runs:
        raise http_base.refuse(404, "not_found")
    baseline = scenarios.resolve_live_baseline(stores.layout, folder)
    stores.check_run(folder, baseline.issuer_id)
    return baseline


def _context(
    stores: scenarios.ScenarioStores, runs: Mapping[str, str], url: SplitResult
) -> dict[str, Any]:
    baseline = _live(stores, runs, _query(url, "run_folder"))
    schedule = baseline.schedule
    return {
        "baseline": baseline.ref.wire(),
        "datedLiquidityInput": None if schedule is None else schedule.model_dump(mode="json"),
        "writableSnapshot": scenarios.writable_snapshot(stores, baseline),
        "checkpoints": scenarios.list_checkpoints(stores, run_folder=baseline.ref.run_folder),
    }


def _get(
    stores: scenarios.ScenarioStores,
    runs: Mapping[str, str],
    url: SplitResult,
    detail: re.Match[str] | None,
) -> dict[str, Any]:
    if detail is not None:
        return scenarios.get_checkpoint(stores, detail[1])
    if url.path == CONTEXT:
        return _context(stores, runs, url)
    issuer = _query(url, "issuer_id")
    checkpoints = scenarios.list_checkpoints(stores)
    if issuer is not None:
        key = issuer_grant_key(issuer)
        checkpoints = [row for row in checkpoints if issuer_grant_key(row["issuerId"]) == key]
    return {"checkpoints": checkpoints}


def is_path(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def scenario_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if not is_path(url.path):
        return
    detail = _DETAIL.fullmatch(url.path)
    if detail is None and url.path not in {CONTEXT, CHECKPOINTS}:
        raise http_base.refuse(404, "not_found")
    transfer = detail is not None and detail[2] is not None
    allowed = "POST" if transfer else "GET"
    if url.path == CHECKPOINTS:
        allowed = "GET, POST"
    if handler.command not in allowed.split(", "):
        raise http_base.Reply(405, {"error": "method_not_allowed"}, {"Allow": allowed})
    if handler.command == "POST" and routes.preview:
        raise http_base.refuse(405, "read-only retained preview")
    actor, csrf = _snapshot_identity(handler)
    if handler.command == "POST":
        _require_snapshot_csrf(handler, csrf)
    try:
        with _stores(handler, routes, actor, transfer=transfer) as (stores, runs):
            status, payload = _dispatch(handler, url, detail, stores, runs)
    except scenarios.ScenarioError as error:
        status, payload = error.status, error.payload
    raise http_base.Reply(status, payload, {"Cache-Control": "no-store", "X-CSRF-Token": csrf})


def _dispatch(
    handler: _SignalReplies,
    url: SplitResult,
    detail: re.Match[str] | None,
    stores: scenarios.ScenarioStores,
    runs: Mapping[str, str],
) -> tuple[int, dict[str, Any]]:
    if handler.command == "GET":
        return 200, _get(stores, runs, url, detail)
    if detail is not None:
        transfer = _body(handler, scenarios.TransferRequest)
        return 200, scenarios.transfer_checkpoint(stores, detail[1], transfer)
    checkpoint = _body(handler, scenarios.CheckpointRequest)
    baseline = _live(stores, runs, checkpoint.run_folder)
    return 201, scenarios.save_checkpoint(stores, checkpoint, baseline)
