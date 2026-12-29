"""Owner-scoped immutable app versions and fenced screen references."""

import json
import re
from collections.abc import Callable
from contextlib import closing, nullcontext
from datetime import datetime
from hashlib import sha256
from sqlite3 import Connection, Row, connect
from typing import Any, Literal, NotRequired, TypedDict, Unpack, cast
from uuid import uuid4

from deploy_workflow.accounts.screens import Store
from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.iq import app_validator as validator
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.connectors import AuthoritySource, _cursor, _enabled
from deploy_workflow.iq.notes import _read_snapshot
from deploy_workflow.storage_core.external_authority import Authority, AuthorityUnavailableError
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
type _Claim = tuple[str, str, str, int, int]
type _Action = Literal["create", "save_version", "rollback_pointer", "archive"]
_APP_ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")
_MAX_INT = (1 << 63) - 1
_MATCH = "app_id=? AND screen_id=? AND ref_token=? AND projected_version=? AND projection_seq=?"


def _authority(source: AuthoritySource) -> Authority:
    try:
        auth = source() if callable(source) else source
    except AuthorityUnavailableError as error:
        raise AppUnavailable() from error
    if auth is None:
        raise AppUnavailable()
    return auth


def _json(value: object) -> str:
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


def _digest(action: str, payload: object, request: _Write) -> str:
    op, rev = request["operation_id"], request["expected_rev"]
    if not isinstance(op, str) or not 1 <= len(op) <= 128:
        raise AppRefused("invalid_operation_id")
    if type(rev) is not int or not 0 <= rev <= _MAX_INT:
        raise AppRefused("invalid_expected_rev")
    try:
        body = _json([action, op, rev, payload]).encode("utf-8")
    except (ValueError, TypeError, RecursionError) as error:
        raise AppRefused("invalid_json") from error
    return sha256(body).hexdigest()


def _replay(host: Connection, key: str, digest: str, request: _Write) -> _Result | None:
    sql = """SELECT payload_digest, result_json FROM app_validation_ops
        WHERE app_id = ? AND actor_id = ? AND operation_id = ?"""
    row = host.execute(sql, (key, request["actor"].id, request["operation_id"])).fetchone()
    if row is None:
        return None
    if row[0] != digest:
        raise AppConflict("operation_conflict")
    return dict(json.loads(row[1]), replayed=True)


def _record(
    host: Connection, action: str, digest: str, result: _Result, request: _Write
) -> _Result:
    at = request["now"].isoformat()
    key, rev, version, status = (result[k] for k in ("appId", "rev", "version", "status"))
    identity = key, request["actor"].id, request["operation_id"]
    values = (*identity, action, digest, request["expected_rev"], rev, version, status)
    insert = "INSERT INTO app_validation_ops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    host.execute(insert, (*values, _json(result), at))
    update = "UPDATE app_state SET active_version=?, status=?, rev=?, updated_at=? WHERE app_id=?"
    host.execute(update, (version, status, rev, at, key))
    return result


def _receipt(key: str, version: int, rev: int, status: str = "private") -> _Result:
    return {"appId": key, "version": version, "rev": rev, "status": status, "replayed": False}


def _save(host: Connection, key: str, version: int, definition: object, scope: _Scope) -> None:
    actor, source, now = scope["actor"], scope["authority"], scope["now"]
    catalogue = load_app_catalogue(host, actor=actor, authority=source, now=now)
    try:
        result = validator.validate_app_definition(definition, catalogue)
    except validator.InvalidAppJsonError as error:
        raise AppRefused("invalid_json") from error
    if not result.valid:
        raise AppRefused(result.refusals[0].code, result)
    assert isinstance(definition, dict)
    owner, body = actor.id, _json(definition)
    columns = ["title", "purpose", "subjectType", "defaultCutoffPolicy", "audienceRequest"]
    identity = key, version, definition["schemaVersion"], owner
    metadata = tuple(definition[k] for k in columns)
    digests = sha256(body.encode()).hexdigest(), catalogue.catalogue_digest
    content = body, _json(result.capability_pins), *digests
    sql = """INSERT INTO app_definitions VALUES
        (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
    host.execute(sql, (*identity, *metadata, *content, owner, now.isoformat()))


def _active(row: Row) -> None:
    if row["status"] == "archived":
        raise AppConflict("app_archived")


def _change(host: Connection, key: str, action: _Action, value: object, req: _Write) -> _Result:
    with write_transaction(host):
        creating = action == "create"
        row = _owned(host, key, req["actor"], creating=creating)
        req["authority"] = _authority(req["authority"])
        if creating and (key == "validate" or not _APP_ID.fullmatch(key)):
            raise AppRefused("invalid_app_id")
        if action == "rollback_pointer" and row is not None:
            _active(row)
        digest = _digest(action, value, req)
        if replay := _replay(host, key, digest, req):
            return replay
        if row is None:
            if req["expected_rev"] != 0:
                raise AppConflict("stale_revision")
            _save(host, key, 1, value, req)
            sql = """INSERT INTO app_state (app_id, owner_id, active_version, status, updated_at)
                VALUES (?, ?, 1, 'private', ?)"""
            host.execute(sql, (key, req["actor"].id, req["now"].isoformat()))
            result = _receipt(key, 1, 1)
        else:
            if creating:
                raise AppConflict("app_exists")
            _active(row)
            if row["rev"] != req["expected_rev"]:
                raise AppConflict("stale_revision")
            version = int(row["active_version"])
            if action == "save_version":
                sql = "SELECT MAX(version) + 1 FROM app_definitions WHERE app_id = ?"
                version = int(host.execute(sql, (key,)).fetchone()[0])
                _save(host, key, version, value, req)
            if action == "rollback_pointer":
                version = _rollback_version(host, row, value)
            status = "archived" if action == "archive" else "private"
            result = _receipt(key, version, row["rev"] + 1, status)
        return _record(host, action, digest, result, req)


def _rollback_version(host: Connection, row: Row, target: object) -> int:
    if type(target) is not int or not 1 <= target <= _MAX_INT or target == row["active_version"]:
        raise AppRefused("invalid_target_version")
    sql = "SELECT 1 FROM app_definitions WHERE app_id = ? AND version = ?"
    if host.execute(sql, (row["app_id"], target)).fetchone() is None:
        raise AppRefused("invalid_target_version")
    return target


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


def _live_status(host: Connection, definition: _Result, scope: _Scope) -> _Result:
    scope["authority"] = _authority(scope["authority"])
    catalogue = load_app_catalogue(host, **scope)
    result = validator.validate_app_definition(definition, catalogue)
    if result.valid:
        return {"liveStatus": "current"}
    code = result.refusals[0].code
    if code == "obsolete_capability_schema":
        # The first stale pin can hide a later method version mismatch.
        for block in definition["blocks"]:
            if ref := block["methodRef"]:
                entry = catalogue.methods.get(ref["methodId"])
                actual = (entry.verification_status, entry.method_version) if entry else None
                if actual != ("verified", ref["methodVersion"]):
                    return {"liveStatus": "unverified_migration_required"}
        return {"liveStatus": code, "migrationPreview": result.migration_preview[0]}
    if code.startswith("method_"):
        return {"liveStatus": "unverified_migration_required"}
    return {"liveStatus": "capability_unavailable"}


def get_app(host: Connection, app_id: str, **scope: Unpack[_Scope]) -> _Result:
    with nullcontext() if host.in_transaction else _read_snapshot(host):
        row = _owned(host, app_id, scope["actor"])
        assert row is not None
        version = row["active_version"]
        sql = "SELECT definition_json FROM app_definitions WHERE app_id = ? AND version = ?"
        definition = json.loads(host.execute(sql, (app_id, version)).fetchone()[0])
        details = {"appId": app_id, "version": version, "rev": row["rev"], "status": row["status"]}
        return dict(details, definition=definition, **_live_status(host, definition, scope))


def evaluate_app_live_status(host: Connection, app_id: str, **scope: Unpack[_Scope]) -> _Result:
    app = get_app(host, app_id, **scope)
    return {key: app[key] for key in ("liveStatus", "migrationPreview") if key in app}


def list_apps(host: Connection, **scope: Unpack[_Scope]) -> list[_Result]:
    if not _enabled(scope["actor"]):
        raise AppForbidden()
    _authority(scope["authority"])
    sql = """SELECT s.app_id AS appId, s.active_version AS version, s.rev, s.status, d.title
        FROM app_state s JOIN app_definitions d
        ON (d.app_id, d.version) = (s.app_id, s.active_version)
        WHERE s.owner_id = ? ORDER BY s.app_id"""
    return [dict(row) for row in _cursor(host, sql, scope["actor"].id)]


def list_app_versions(host: Connection, app_id: str, **scope: Unpack[_Scope]) -> list[_Result]:
    _owned(host, app_id, scope["actor"])
    _authority(scope["authority"])
    sql = """SELECT version, definition_json, created_at FROM app_definitions
        WHERE app_id = ? ORDER BY version"""
    rows = host.execute(sql, (app_id,))
    return [{"version": v, "definition": json.loads(body), "createdAt": at} for v, body, at in rows]


def _claim(result: _Result) -> _Claim:
    key, screen, token = result["appId"], result["screenId"], result["refToken"]
    return key, screen, token, result["version"], result["projectionSeq"]


def _claim_state(host: Connection, claim: _Claim) -> str | None:
    row = host.execute("SELECT projection_state FROM app_screen_refs WHERE " + _MATCH, claim)
    match = row.fetchone()
    return str(match[0]) if match is not None else None


def _next_sequence(host: Connection) -> int:
    row = host.execute("SELECT value FROM schema_meta WHERE key = 'app_projection_seq'").fetchone()
    value = row[0] if row else None
    if not isinstance(value, str) or not re.fullmatch(r"0|[1-9][0-9]{0,18}", value):
        raise StoreError("Invalid app projection counter.")
    if (seq := int(value)) >= _MAX_INT:
        raise StoreError("App projection counter exhausted.")
    host.execute("UPDATE schema_meta SET value=? WHERE key='app_projection_seq'", (str(seq + 1),))
    return seq + 1


def _projection(
    host: Connection, key: str, request: _Projection, *, allocate: bool
) -> tuple[_Result | None, str | None]:
    row = _owned(host, key, request["actor"])
    assert row is not None
    _active(row)
    action, screen = "project_screen_ref", request["screen_id"]
    digest = _digest(action, screen, request)
    if result := _replay(host, key, digest, request):
        state = _claim_state(host, _claim(result))
        if state not in ("projected", "pending"):
            raise AppConflict("projection_invalidated")
        return result, state
    if row["rev"] != request["expected_rev"]:
        raise AppConflict("stale_revision")
    if not allocate:
        return None, None
    at, seq = request["now"].isoformat(), _next_sequence(host)
    displace = """UPDATE app_screen_refs SET projection_state='invalidated', updated_at=?
        WHERE screen_id=? AND app_id!=? AND projection_state IN ('pending', 'projected')"""
    host.execute(displace, (at, screen, key))
    result = _receipt(key, row["active_version"], row["rev"] + 1)
    result.update(screenId=screen, refToken=uuid4().hex, projectionSeq=seq)
    upsert = """INSERT INTO app_screen_refs VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        ON CONFLICT(app_id, screen_id) DO UPDATE SET ref_token=excluded.ref_token,
        projected_version=excluded.projected_version, projection_seq=excluded.projection_seq,
        projection_state='pending', updated_at=excluded.updated_at"""
    ref = key, screen, row["owner_id"], result["refToken"], result["version"], seq
    host.execute(upsert, (*ref, at))
    return _record(host, action, digest, result, request), "pending"


def _write_screen(screens: Store, owner: int, claim: _Claim, at: str) -> bool:
    _, screen, token, version, seq = claim
    with screens._write() as db:
        row = db.execute("SELECT owner FROM screens WHERE id = ?", (screen,)).fetchone()
        if row is None or row[0] != owner:
            return False
        upsert = """INSERT INTO screen_app_refs VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(screen_id) DO UPDATE SET owner=excluded.owner,
            ref_token=excluded.ref_token, app_version=excluded.app_version,
            projection_seq=excluded.projection_seq, updated_at=excluded.updated_at
            WHERE excluded.projection_seq > screen_app_refs.projection_seq"""
        written = db.execute(upsert, (screen, owner, token, version, seq, at))
        if written.rowcount == 0:
            sql = "SELECT owner, ref_token, app_version, projection_seq FROM screen_app_refs"
            kept = db.execute(sql + " WHERE screen_id = ?", (screen,)).fetchone()
            if kept is None or tuple(kept) != (owner, token, version, seq):
                raise AppConflict("projection_invalidated")
    return True


def _finish(host: Connection, claim: _Claim, *, exists: bool, at: str) -> bool:
    state = "projected" if exists else "invalidated"
    with write_transaction(host):
        sql = f"""UPDATE app_screen_refs SET projection_state=?, updated_at=?
            WHERE {_MATCH} AND projection_state='pending'"""
        changed = host.execute(sql, (state, at, *claim)).rowcount
        if exists and changed != 1:
            if _claim_state(host, claim) == "projected":
                return True
            raise AppConflict("projection_invalidated")
    if not exists:
        raise AppConflict("screen_missing")
    return False


def _check_screen(screens: Store, screen_id: str, owner: int) -> None:
    path = screens._path.absolute()
    if path.is_file():
        with closing(connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
            row = reader.execute("SELECT owner FROM screens WHERE id = ?", (screen_id,)).fetchone()
            if row is not None and row[0] == owner:
                return
    raise AppNotFound()


def project_screen_app_ref(
    host: Connection, screens: Store, app_id: str, **request: Unpack[_Projection]
) -> _Result:
    _authority(request["authority"])
    with _read_snapshot(host):
        result, state = _projection(host, app_id, request, allocate=False)
    owner = request["actor"].id
    if result is None:
        _check_screen(screens, request["screen_id"], owner)
        with write_transaction(host):
            result, state = _projection(host, app_id, request, allocate=True)
    assert result is not None
    if state == "pending":
        claim, at = _claim(result), request["now"].isoformat()
        if before := request.get("before_screen_write"):
            before()
        exists = _write_screen(screens, owner, claim, at)
        if exists and (after := request.get("after_screen_write")):
            after()
        if _finish(host, claim, exists=exists, at=at):
            result["replayed"] = True
    del result["projectionSeq"]
    return result
