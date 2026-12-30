"""Owner-scoped immutable app versions and fenced screen references."""

import json
import re
from collections.abc import Callable, Mapping
from contextlib import closing, nullcontext
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection, Row, connect
from typing import Any, Literal, NotRequired, TypedDict, Unpack, cast
from uuid import uuid4

from deploy_workflow.accounts.screens import Store
from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.iq import app_validator as validator
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.app_validator import AppCatalogue, _Object
from deploy_workflow.iq.connectors import AuthoritySource, _cursor, _enabled
from deploy_workflow.iq.notes import _read_snapshot
from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError
from deploy_workflow.storage_core.protocols import StoreError


class AppError(ValueError):
    status: int
    code = "unavailable"

    def __init__(self, code: str | None = None) -> None:
        self.code = self.code if code is None else code
        super().__init__(self.code)


class AppNotFound(AppError):
    status = 404


class AppForbidden(AppError):
    status, code = 403, "forbidden"


class AppConflict(AppError):
    status = 409


class AppRefused(AppError):
    status = 422

    def __init__(self, code: str, validation: validator.ValidationResult | None = None) -> None:
        super().__init__(code)
        self.refusals = validation.refusals if validation else ()
        self.migration_preview = validation.migration_preview if validation else ()


class AppUnavailable(AppError):
    status = 503


class _Scope(TypedDict):
    actor: Account
    authority: AuthoritySource
    now: datetime


class _AccessScope(_Scope):
    accounts_dir: NotRequired[Path | None]
    owners: NotRequired[Mapping[int, Account] | None]


class _Write(_Scope):
    expected_rev: int
    operation_id: str


class _Save(_Write):
    definition: object


class _Projection(_Write):
    screen_id: str
    before_screen_write: NotRequired[Callable[[], None] | None]
    after_screen_write: NotRequired[Callable[[], None] | None]


type _Result = dict[str, Any]
type _Action = Literal["create", "save_version", "rollback_pointer", "archive"]
type _Version = tuple[str, int]
_MAX_INT = (1 << 63) - 1
_REDACTED = "__unavailable__"
_SCREEN_OWNER = "SELECT 1 FROM screens WHERE id = ? AND owner = ?"


def _require_object(value: object) -> _Object:
    if not isinstance(value, dict):
        raise TypeError("definition must be a mapping")
    return value


def _require_row(row: Row | None) -> Row:
    if row is None:
        raise AppNotFound()
    return row


def _require_result(result: _Result | None) -> _Result:
    if result is None:
        raise AppConflict("projection_missing")
    return result


def _resolve_authority(scope: _Scope) -> None:
    actor, source = scope["actor"], scope["authority"]
    if not isinstance(actor, Account) or actor.disabled is not False:
        raise AppNotFound()
    try:
        if (auth := source() if callable(source) else source) is None:
            raise AppUnavailable()
    except AuthorityUnavailableError as error:
        raise AppUnavailable() from error
    scope["authority"] = auth


def _actor_scope(scope: _Scope) -> _Scope:
    return {"actor": scope["actor"], "authority": scope["authority"], "now": scope["now"]}


def _json(value: object, *, compact: bool = True) -> str:
    if not compact:
        return json.dumps(value, allow_nan=False)
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def _owned(host: Connection, key: str, actor: Account, *, creating: bool = False) -> Row | None:
    sql = "SELECT * FROM app_state WHERE app_id = ?"
    row = cast("Row | None", _cursor(host, sql, key).fetchone())
    owned = creating if row is None else row["owner_id"] == actor.id
    if not owned or not _enabled(actor):
        raise AppNotFound()
    return row


def _operation(
    host: Connection, key: str, action: str, payload: object, request: _Write
) -> tuple[str, _Result | None]:
    op, rev = request["operation_id"], request["expected_rev"]
    if not isinstance(op, str) or not 1 <= len(op) <= 128:
        raise AppRefused("invalid_operation_id")
    if type(rev) is not int:
        raise AppRefused("invalid_expected_rev")
    try:
        digest = sha256(_json([action, op, rev, payload]).encode("utf-8")).hexdigest()
    except (ValueError, TypeError, RecursionError) as error:
        raise AppRefused("invalid_json") from error
    sql = """SELECT payload_digest, result_json FROM app_validation_ops
        WHERE app_id = ? AND actor_id = ? AND operation_id = ?"""
    row = host.execute(sql, (key, request["actor"].id, op)).fetchone()
    if row is not None:
        if row[0] != digest:
            raise AppConflict("operation_conflict")
        return digest, dict(json.loads(row[1]), replayed=True)
    if not 0 <= rev <= _MAX_INT:
        raise AppRefused("invalid_expected_rev")
    return digest, None


def _record(
    host: Connection, action: str, digest: str, result: _Result, request: _Write
) -> _Result:
    at = request["now"].isoformat()
    key, rev, version, status = (result[k] for k in ("appId", "rev", "version", "status"))
    identity = key, request["actor"].id, request["operation_id"]
    outcome = rev, version, status, _json(result), at
    insert = "INSERT INTO app_validation_ops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    host.execute(insert, (*identity, action, digest, request["expected_rev"], *outcome))
    update = "UPDATE app_state SET active_version=?, status=?, rev=?, updated_at=? WHERE app_id=?"
    host.execute(update, (version, status, rev, at, key))
    return result


def _receipt(key: str, version: int, rev: int, status: str = "private") -> _Result:
    return {"appId": key, "version": version, "rev": rev, "status": status, "replayed": False}


def _is_redacted_pin(pin: object) -> bool:
    return isinstance(pin, dict) and pin.keys() == {"unavailable"} and pin["unavailable"] is True


def _preview_definition(definition: _Object) -> _Object:
    # Supply a validation pin without restoring any source metadata.
    pin = {"connectorId": _REDACTED, "fieldId": _REDACTED, "descriptorVersion": 1}
    pin["schemaSha256"] = "0" * 64
    blocks = list(definition["blocks"])
    for index, block in enumerate(blocks):
        if type(block) is dict and _is_redacted_pin(block.get("capabilityPin")):
            blocks[index] = block | {"capabilityPin": pin}
    return definition | {"blocks": blocks}


def _check_preview_pins(definition: _Object, catalogue: AppCatalogue) -> frozenset[str]:
    checked = validator.validate_app_for_preview(
        _preview_definition(definition), catalogue, permit=lambda pin: pin[0] != _REDACTED
    )
    if (refusals := checked.blocking_refusals) or checked.migration_previews:
        raise AppRefused(refusals[0].code if refusals else "obsolete_capability_schema")
    return checked.unavailable_block_ids


def _redacted_blocks(blocks: list[object]) -> list[_Object]:
    return [b for b in blocks if isinstance(b, dict) and _is_redacted_pin(b.get("capabilityPin"))]


def _retained_redactions(host: Connection, key: str, version: int, definition: _Object) -> set[str]:
    blocks = definition.get("blocks")
    if type(blocks) is not list or not (incoming := _redacted_blocks(blocks)):
        return set()
    sql = "SELECT definition_json FROM app_definitions WHERE app_id=? AND version=?"
    saved = json.loads(host.execute(sql, (key, version)).fetchone()[0])
    prior = {(b["blockId"], b["kind"]) for b in _redacted_blocks(saved["blocks"])}
    for block in incoming:
        name, kind = block.get("blockId"), block.get("kind")
        if not (type(name) is str and type(kind) is str and (name, kind) in prior):
            return set()
    return {b["blockId"] for b in incoming}


def _save(
    host: Connection, key: _Version, definition: object, scope: _Scope, active: int | None = None
) -> None:
    actor, source, now = scope["actor"], scope["authority"], scope["now"]
    catalogue = load_app_catalogue(host, actor=actor, authority=source, now=now)
    if (
        active is not None
        and type(definition) is dict
        and (redacted := _retained_redactions(host, key[0], active, definition))
    ):
        if _check_preview_pins(definition, catalogue) != redacted:
            raise AppRefused("capability_unavailable")
        _insert_definition(host, key, definition, catalogue, scope)
        return
    try:
        result = validator.validate_app_definition(definition, catalogue)
    except validator.InvalidAppJsonError as error:
        raise AppRefused("invalid_json") from error
    if not result.valid:
        raise AppRefused(result.refusals[0].code, result)
    _insert_definition(host, key, _require_object(definition), catalogue, scope)


def _insert_definition(
    host: Connection, key: _Version, definition: _Object, catalogue: AppCatalogue, scope: _Scope
) -> None:
    owner, body = scope["actor"].id, _json(definition)
    columns = ["title", "purpose", "subjectType", "defaultCutoffPolicy", "audienceRequest"]
    identity = (*key, definition["schemaVersion"], owner)
    metadata = tuple(definition[k] for k in columns)
    pins = (b["capabilityPin"] for b in definition["blocks"])
    saved_pins = [p for p in pins if p is not None and not _is_redacted_pin(p)]
    content = body, _json(saved_pins), sha256(body.encode()).hexdigest()
    sql = "INSERT INTO app_definitions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    values = (*identity, *metadata, *content, catalogue.catalogue_digest, owner)
    host.execute(sql, (*values, scope["now"].isoformat()))


def _active(row: Row) -> None:
    if row["status"] == "archived":
        raise AppConflict("app_archived")


def _create_app_in_tx(
    host: Connection, key: str, value: object, req: _Write, *, redacted: AppCatalogue | None = None
) -> _Result:
    """Create an app and receipt under the caller's existing write lock."""
    if not host.in_transaction:
        raise RuntimeError("App creation requires an open write transaction.")
    _resolve_authority(req)
    row = _owned(host, key, req["actor"], creating=True)
    if key in {"validate", "preview", "trial-grid"} or not re.fullmatch(
        r"[a-z][a-z0-9_-]{0,47}", key
    ):
        raise AppRefused("invalid_app_id")
    digest, replay = _operation(host, key, "create", value, req)
    if replay is not None:
        return replay
    if row is not None:
        raise AppConflict("app_exists")
    if req["expected_rev"] != 0:
        raise AppConflict("stale_revision")
    if redacted is None:
        _save(host, (key, 1), value, req)
    else:
        _insert_definition(host, (key, 1), _require_object(value), redacted, req)
    sql = """INSERT INTO app_state (app_id, owner_id, active_version, status, updated_at)
        VALUES (?, ?, 1, 'private', ?)"""
    host.execute(sql, (key, req["actor"].id, req["now"].isoformat()))
    return _record(host, "create", digest, _receipt(key, 1, 1), req)


def _change(host: Connection, key: str, action: _Action, value: object, req: _Write) -> _Result:
    _resolve_authority(req)
    with write_transaction(host):
        if action == "create":
            return _create_app_in_tx(host, key, value, req)
        row = _require_row(_owned(host, key, req["actor"]))
        if action == "rollback_pointer":
            _active(row)
        digest, replay = _operation(host, key, action, value, req)
        if replay is not None:
            return replay
        _active(row)
        rev, version = row["rev"], row["active_version"]
        if rev != req["expected_rev"]:
            raise AppConflict("stale_revision")
        if action == "save_version":
            sql = "SELECT MAX(version) + 1 FROM app_definitions WHERE app_id = ?"
            version = int(host.execute(sql, (key,)).fetchone()[0])
            _save(host, (key, version), value, req, active=row["active_version"])
        if action == "rollback_pointer":
            if type(value) is not int or not 1 <= value <= _MAX_INT or value == version:
                raise AppRefused("invalid_target_version")
            sql = "SELECT 1 FROM app_definitions WHERE app_id = ? AND version = ?"
            if host.execute(sql, (key, value)).fetchone() is None:
                raise AppRefused("invalid_target_version")
            version = value
        status = "archived" if action == "archive" else "private"
        return _record(host, action, digest, _receipt(key, version, rev + 1, status), req)


def create_app(host: Connection, app_id: str, **request: Unpack[_Save]) -> _Result:
    return _change(host, app_id, "create", request["definition"], request)


def save_app_version(host: Connection, app_id: str, **request: Unpack[_Save]) -> _Result:
    return _change(host, app_id, "save_version", request["definition"], request)


def rollback_app_pointer(
    host: Connection, app_id: str, *, target_version: int, **request: Unpack[_Write]
) -> _Result:
    return _change(host, app_id, "rollback_pointer", target_version, request)


def archive_app(host: Connection, app_id: str, **request: Unpack[_Write]) -> _Result:
    return _change(host, app_id, "archive", None, request)


def get_app(host: Connection, app_id: str, **scope: Unpack[_Scope]) -> _Result:
    _resolve_authority(scope)
    with nullcontext() if host.in_transaction else _read_snapshot(host):
        row = _require_row(_owned(host, app_id, scope["actor"]))
        version = row["active_version"]
        sql = "SELECT definition_json FROM app_definitions WHERE app_id = ? AND version = ?"
        definition = json.loads(host.execute(sql, (app_id, version)).fetchone()[0])
        app = {"appId": app_id, "version": version, "rev": row["rev"], "status": row["status"]}
        catalogue = load_app_catalogue(host, **scope)
    app["definition"] = definition
    result = validator.validate_app_definition(definition, catalogue)
    if result.valid:
        return dict(app, liveStatus="current")
    codes = {refusal.code for refusal in result.refusals}
    if next((code for code in codes if code.startswith("method_")), None):
        return dict(app, liveStatus="unverified_migration_required")
    if codes == {"obsolete_capability_schema"}:
        app["migrationPreview"] = result.migration_preview[0]
        return dict(app, liveStatus="obsolete_capability_schema")
    return dict(app, liveStatus="capability_unavailable")


def evaluate_app_live_status(host: Connection, app_id: str, **scope: Unpack[_Scope]) -> _Result:
    app = get_app(host, app_id, **scope)
    return {key: app[key] for key in ("liveStatus", "migrationPreview") if key in app}


def list_apps(host: Connection, **scope: Unpack[_Scope]) -> list[_Result]:
    _resolve_authority(scope)
    with nullcontext() if host.in_transaction else _read_snapshot(host):
        if not _enabled(scope["actor"]):
            raise AppForbidden()
        sql = """SELECT s.app_id AS appId, s.active_version AS version, s.rev, s.status, d.title
            FROM app_state s JOIN app_definitions d
            ON (d.app_id, d.version) = (s.app_id, s.active_version)
            WHERE s.owner_id = ? ORDER BY s.app_id"""
        return [dict(row) for row in _cursor(host, sql, scope["actor"].id)]


def list_app_versions(host: Connection, app_id: str, **scope: Unpack[_Scope]) -> list[_Result]:
    _resolve_authority(scope)
    with nullcontext() if host.in_transaction else _read_snapshot(host):
        _owned(host, app_id, scope["actor"])
        sql = """SELECT version, definition_json, created_at FROM app_definitions
            WHERE app_id = ? ORDER BY version"""
        rows = host.execute(sql, (app_id,)).fetchall()
    return [{"version": v, "definition": json.loads(body), "createdAt": at} for v, body, at in rows]


def resolve_screen_app_ref(
    host: Connection,
    screens: Store,
    screen_id: str,
    *,
    expected_owner: int | None = None,
    **scope: Unpack[_AccessScope],
) -> dict[str, object] | None:
    """Read a projected screen attachment under the viewer's current app access."""
    from deploy_workflow.iq import app_sharing

    _resolve_authority(scope)
    ref = screens.get_app_ref(screen_id)
    if ref is None:
        return None
    if expected_owner is not None and ref["owner"] != expected_owner:
        return {"status": "unavailable"}
    with nullcontext() if host.in_transaction else _read_snapshot(host):
        sql = """SELECT app_id FROM app_screen_refs WHERE screen_id=:screenId AND owner_id=:owner
            AND ref_token=:refToken AND projected_version=:appVersion
            AND projection_seq=:projectionSeq AND projection_state='projected'"""
        row = host.execute(sql, ref).fetchone()
        if row is None:
            return {"status": "unavailable"}
        try:
            app = app_sharing.open_shared_or_owned_app(host, row[0], **scope)
        except (AppNotFound, AppForbidden):
            return {"status": "unavailable"}
        if app["version"] != ref["appVersion"] or app["status"] == "archived":
            return {"status": "unavailable"}
    return {
        "status": "resolved",
        "appId": app["appId"],
        "version": app["version"],
        "refToken": ref["refToken"],
        "liveStatus": app["liveStatus"],
        "accessRole": app["accessRole"],
    }


def _claim_state(host: Connection, result: _Result) -> str | None:
    sql = """SELECT projection_state FROM app_screen_refs
        WHERE app_id=:appId AND screen_id=:screenId AND ref_token=:refToken
        AND projected_version=:version AND projection_seq=:projectionSeq"""
    match = host.execute(sql, result).fetchone()
    return str(match[0]) if match is not None else None


def _projection(
    host: Connection, key: str, request: _Projection, *, phase: Literal["check", "miss", "claim"]
) -> tuple[_Result | None, str | None]:
    row = _require_row(_owned(host, key, request["actor"]))
    _active(row)
    action, screen = "project_screen_ref", request["screen_id"]
    digest, result = _operation(host, key, action, screen, request)
    if result is not None:
        state = _claim_state(host, result)
        if state not in ("projected", "pending"):
            raise AppConflict("projection_invalidated")
        return result, state
    if phase == "miss":
        raise AppNotFound()
    if row["rev"] != request["expected_rev"]:
        raise AppConflict("stale_revision")
    if phase == "check":
        return None, None
    counter_sql = "SELECT value FROM schema_meta WHERE key='app_projection_seq'"
    counter = host.execute(counter_sql).fetchone()
    value = counter[0] if counter else None
    if not isinstance(value, str) or not re.fullmatch(r"0|[1-9][0-9]{0,18}", value):
        raise StoreError("Invalid app projection counter.")
    if (seq := int(value) + 1) > _MAX_INT:
        raise StoreError("App projection counter exhausted.")
    host.execute("UPDATE schema_meta SET value=? WHERE key='app_projection_seq'", (str(seq),))
    at = request["now"].isoformat()
    displace = """UPDATE app_screen_refs SET projection_state='invalidated', updated_at=?
        WHERE screen_id=? AND app_id!=? AND projection_state IN ('pending', 'projected')"""
    host.execute(displace, (at, screen, key))
    result = _receipt(key, row["active_version"], row["rev"] + 1)
    result.update(screenId=screen, refToken=uuid4().hex, projectionSeq=seq)
    upsert = """INSERT INTO app_screen_refs VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        ON CONFLICT(app_id, screen_id) DO UPDATE SET ref_token=excluded.ref_token,
        projected_version=excluded.projected_version, projection_seq=excluded.projection_seq,
        projection_state='pending', updated_at=excluded.updated_at"""
    values = key, screen, row["owner_id"], result["refToken"], result["version"], seq, at
    host.execute(upsert, values)
    return _record(host, action, digest, result, request), "pending"


def _write_screen(screens: Store, owner: int, result: _Result, at: str) -> bool:
    screen, token = result["screenId"], result["refToken"]
    version, seq = result["version"], result["projectionSeq"]
    with screens._write() as db:
        if db.execute(_SCREEN_OWNER, (screen, owner)).fetchone() is None:
            return False
        upsert = """INSERT INTO screen_app_refs VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(screen_id) DO UPDATE SET owner=excluded.owner,
            ref_token=excluded.ref_token, app_version=excluded.app_version,
            projection_seq=excluded.projection_seq, updated_at=excluded.updated_at
            WHERE excluded.projection_seq > screen_app_refs.projection_seq"""
        if db.execute(upsert, (screen, owner, token, version, seq, at)).rowcount == 0:
            sql = "SELECT owner, ref_token, app_version, projection_seq FROM screen_app_refs"
            kept = db.execute(sql + " WHERE screen_id = ?", (screen,)).fetchone()
            if kept is None or tuple(kept) != (owner, token, version, seq):
                raise AppConflict("projection_invalidated")
    return True


def _check_screen(screens: Store, screen_id: str, owner: int) -> bool:
    path = screens._path.absolute()
    if not path.is_file():
        return False
    with closing(connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
        return reader.execute(_SCREEN_OWNER, (screen_id, owner)).fetchone() is not None


def project_screen_app_ref(
    host: Connection, screens: Store, app_id: str, **request: Unpack[_Projection]
) -> _Result:
    _resolve_authority(request)
    with _read_snapshot(host):
        result, state = _projection(host, app_id, request, phase="check")
    owner = request["actor"].id
    if result is None:
        owned_screen = _check_screen(screens, request["screen_id"], owner)
        # A competing request may have recorded a receipt before the screen disappeared.
        with write_transaction(host) if owned_screen else _read_snapshot(host):
            phase: Literal["claim", "miss"] = "claim" if owned_screen else "miss"
            result, state = _projection(host, app_id, request, phase=phase)
    result = _require_result(result)
    if state == "pending":
        at = request["now"].isoformat()
        if before := request.get("before_screen_write"):
            before()
        exists = _write_screen(screens, owner, result, at)
        if exists and (after := request.get("after_screen_write")):
            after()
        with write_transaction(host):
            sql = """UPDATE app_screen_refs SET projection_state=:target, updated_at=:at
                WHERE app_id=:appId AND screen_id=:screenId AND ref_token=:refToken
                AND projected_version=:version AND projection_seq=:projectionSeq
                AND projection_state='pending'"""
            target = "projected" if exists else "invalidated"
            if host.execute(sql, dict(result, target=target, at=at)).rowcount != 1 and exists:
                if _claim_state(host, result) != "projected":
                    raise AppConflict("projection_invalidated")
                result["replayed"] = True
        if not exists:
            raise AppConflict("screen_missing")
    del result["projectionSeq"]
    return result
