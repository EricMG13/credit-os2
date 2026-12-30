"""Offline coverage for the PostgreSQL blueprint against the SQLite schema contracts."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from deploy_workflow.iq import chat_schema, notes_schema, step_holds_schema, thesis
from deploy_workflow.storage_core import host_private, shared_catalog

_ROOT = Path(__file__).resolve().parents[1]
_PG_DDL = (_ROOT / "src/deploy_workflow/storage_core/pg_schema.sql").read_text(encoding="utf-8")
_PG_TABLES = {
    (schema, table): body
    for schema, table, body in re.findall(
        r"^CREATE TABLE (\w+)\.(\w+) \(([^;]*)\);", _PG_DDL, re.MULTILINE
    )
}
_SQLITE_TABLE = re.compile(r"^CREATE (?:VIRTUAL )?TABLE (?:IF NOT EXISTS )?(\w+)")
_ENUM = re.compile(r"\b(\w+\s+(?:NOT\s+)?IN)\s*\(\s*('[^']*'(?:\s*,\s*'[^']*')*)\s*\)")
_SCHEMA_META = "CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
_PRIVATE_TABLES = {
    "deal_entitlements",
    "deliv_revisions",
    "note_publications",
    "private_lib_facts",
    "fts_notes",
    "fts_private_passages",
}
_SQLITE_DDL = {
    "host_private": (*host_private._DDL, _SCHEMA_META),
    "shared_catalog": (*shared_catalog._DDL, _SCHEMA_META),
    "iq": (*chat_schema.DDL, *step_holds_schema.DDL, *notes_schema.DDL, thesis.DDL[0].strip()),
}


def _enums(ddl: str) -> set[tuple[str, frozenset[str]]]:
    return {
        (" ".join(key.split()), frozenset(re.findall(r"'([^']*)'", values)))
        for key, values in _ENUM.findall(ddl)
    }


def _pg_columns(body: str) -> dict[str, str]:
    columns: dict[str, str] = {}
    start = depth = 0
    constraints = {"CHECK", "CONSTRAINT", "EXCLUDE", "FOREIGN", "PRIMARY", "UNIQUE"}
    for token in re.finditer(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|[(),]""", body + ","):
        match token[0]:
            case "(":
                depth += 1
            case ")":
                depth -= 1
            case "," if depth == 0:
                name, definition = body[start : token.start()].split(maxsplit=1)
                if name.upper() not in constraints:
                    columns[name] = definition
                start = token.end()
    return columns


@pytest.mark.parametrize("schema", _SQLITE_DDL)
def test_tables_columns_and_check_enums_match_sqlite(schema: str) -> None:
    sqlite_tables = {
        match[1]: statement
        for statement in _SQLITE_DDL[schema]
        if (match := _SQLITE_TABLE.match(statement))
    }
    pg_tables = {table: body for (owner, table), body in _PG_TABLES.items() if owner == schema}
    assert pg_tables.keys() == sqlite_tables.keys()
    with closing(sqlite3.connect(":memory:")) as conn:
        for table, sql in sqlite_tables.items():
            conn.execute(sql)
            names = conn.execute("SELECT name FROM pragma_table_info(?)", (table,))
            sqlite_columns = {name for (name,) in names}
            assert _pg_columns(pg_tables[table]).keys() - {"search_vector"} == sqlite_columns, table
            assert _enums(pg_tables[table]) == _enums(sql), table


def test_iq_money_and_percent_checks_reject_infinity() -> None:
    numeric_columns = {
        (table, column): definition
        for (schema, table), body in _PG_TABLES.items()
        if schema == "iq"
        for column, definition in _pg_columns(body).items()
        if definition.startswith("NUMERIC(38, 10)")
    }
    assert numeric_columns.keys() == {
        ("holds", "usd"),
        ("holds", "settled_usd"),
        ("admin_settlements", "percent"),
        ("admin_settlements", "usd"),
        ("charges", "usd"),
        ("budgets", "limit_usd"),
        ("step_holds", "reserved_usd"),
        ("step_holds", "observed_usd"),
        ("step_admin_settlements", "settlement_usd_exact"),
    }
    for (table, column), definition in numeric_columns.items():
        check = rf"\bCHECK\s*\(\s*{column} >=? 0 AND {column} < 'Infinity'\s*\)"
        assert re.search(check, definition), (table, column)


def _normalize_index(sql: str, schema: str) -> str:
    compact = re.sub(r"\s+", "", sql.lower())
    return compact.replace(f"{schema}.", "").replace("ifnull(", "coalesce(")


def _pg_unique_indexes(ddl: str) -> dict[str, set[str]]:
    indexes: dict[str, set[str]] = {"iq": set(), "host_private": set()}
    target_pattern = r'CREATE UNIQUE INDEX (?:\w+|"(?:[^"]|"")+")\s+ON (iq|host_private)\.\w+\s*\('
    for sql in re.findall(r"^CREATE UNIQUE INDEX [^;]+;", ddl, re.MULTILINE):
        target = re.match(target_pattern, sql)
        assert target, sql
        schema = target[1]
        indexes[schema].add(_normalize_index(sql[:-1], schema))
    return indexes


def test_pg_unique_index_parser_includes_quoted_names_and_checks_schema() -> None:
    probe = 'CREATE UNIQUE INDEX "idx_foo" ON iq.messages(session_id);'
    assert _pg_unique_indexes(probe)["iq"] == {'createuniqueindex"idx_foo"onmessages(session_id)'}
    with pytest.raises(AssertionError, match="shared_catalog"):
        _pg_unique_indexes(probe.replace("iq.", "shared_catalog."))


@pytest.mark.parametrize("schema", ["iq", "host_private"])
def test_iq_unique_indexes_match_sqlite(schema: str) -> None:
    ddl = chat_schema.DDL if schema == "iq" else host_private._DDL
    assert _pg_unique_indexes(_PG_DDL)[schema] == {
        _normalize_index(sql, schema) for sql in ddl if sql.startswith("CREATE UNIQUE INDEX ")
    }


def test_app_shares_active_pair_is_partial() -> None:
    expected = "CREATE UNIQUE INDEX app_shares_active_pair ON app_shares (app_id, recipient_id)"
    expected += " WHERE status = 'active'"
    assert _normalize_index(expected, "host_private") in _pg_unique_indexes(_PG_DDL)["host_private"]


def _sqlite_objects(pattern: str) -> set[tuple[str, str]]:
    return {
        (schema, table)
        for schema, ddl in _SQLITE_DDL.items()
        for statement in ddl
        for table in re.findall(pattern, statement)
    }


def test_append_only_triggers_match_sqlite() -> None:
    guards: dict[str, set[tuple[str, str]]] = {"update": set(), "delete": set()}
    conditional = set()
    for schema, ddl in _SQLITE_DDL.items():
        for statement in ddl:
            sql = " ".join(statement.lower().split())
            if not sql.startswith("create trigger "):
                continue
            match = re.match(
                r"create trigger (?:if not exists )?(\w+) before (update|delete|insert) "
                r"on (\w+) (when|begin)\b",
                sql,
            )
            assert match, (schema, sql)
            name, action, table, clause = match.groups()
            if clause == "when":
                conditional.add((schema, table, action, name))
            else:
                assert action in guards, (schema, sql)
                guards[action].add((schema, table))

    sqlite_tables = guards["update"]
    assert sqlite_tables == guards["delete"]
    replacements = {
        (schema, table, "insert", f"{table}_no_replace") for schema, table in sqlite_tables
    }
    assert conditional == replacements | {
        ("host_private", "schema_meta", "insert", "v2_receipt_no_insert"),
        ("host_private", "schema_meta", "update", "v2_receipt_no_update"),
    }
    pg_guards = re.findall(
        r"^CREATE TRIGGER \w+\s+BEFORE (UPDATE OR DELETE|UPDATE|DELETE) ON (\w+)\.(\w+)\s+"
        r"FOR EACH ROW EXECUTE FUNCTION host_private\.reject_append_only_mutation\(\);",
        _PG_DDL,
        re.MULTILINE,
    )
    for action, expected in guards.items():
        assert {
            (schema, table)
            for events, schema, table in pg_guards
            if action.upper() in events.split(" OR ")
        } == expected
    assert "RAISE EXCEPTION '% is append-only'" in _PG_DDL


def test_pg_roster_revision_and_audit_protections() -> None:
    ddl = " ".join(_PG_DDL.split())
    assert (
        "INSERT INTO host_private.schema_meta (key, value) VALUES ('desk_roster_rev', '0') "
        "ON CONFLICT (key) DO NOTHING;"
    ) in ddl
    audit = _PG_TABLES["host_private", "desk_roster_audit"]
    assert "audit_id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" in audit
    assert "WHERE audit_id = NEW.audit_id" in ddl
    assert (
        "CREATE TRIGGER desk_roster_audit_no_replace "
        "BEFORE INSERT ON host_private.desk_roster_audit "
        "FOR EACH ROW EXECUTE FUNCTION host_private.reject_desk_roster_audit_replace();"
    ) in ddl
    for role in ("PUBLIC", "cpos_host_rw"):
        assert f"REVOKE UPDATE, DELETE ON host_private.desk_roster_audit FROM {role};" in ddl


@pytest.mark.parametrize(
    ("table", "version"),
    [("app_shares", "granted_version"), ("app_desk_defaults", "approved_version")],
)
def test_pg_desk_access_pins_app_version(table: str, version: str) -> None:
    body = " ".join(_PG_TABLES["host_private", table].split())
    assert (
        f"FOREIGN KEY (app_id, {version}) REFERENCES host_private.app_definitions(app_id, version)"
        in body
    )


def test_fts5_tables_have_stored_vectors_and_gin_indexes() -> None:
    sqlite_tables = _sqlite_objects(r"CREATE VIRTUAL TABLE IF NOT EXISTS (\w+) USING fts5")
    gin_tables = re.findall(
        r"^CREATE INDEX \w+ ON (\w+)\.(\w+)\s+USING GIN \(search_vector\);", _PG_DDL, re.MULTILINE
    )
    assert set(gin_tables) == sqlite_tables
    for table in sqlite_tables:
        assert re.search(
            r"search_vector TSVECTOR GENERATED ALWAYS AS \([^;]+\) STORED", _PG_TABLES[table]
        )


@pytest.mark.parametrize("mode", ["ENABLE", "FORCE"])
def test_private_tables_have_rls_policies(mode: str) -> None:
    protected = re.findall(
        rf"^ALTER TABLE host_private\.(\w+) {mode} ROW LEVEL SECURITY;", _PG_DDL, re.MULTILINE
    )
    assert set(protected) == _PRIVATE_TABLES
    policies = re.findall(
        r"^CREATE POLICY \w+ ON host_private\.(\w+)([^;]+);", _PG_DDL, re.MULTILINE
    )
    assert {table for table, _ in policies} == _PRIVATE_TABLES
    for _, body in policies:
        assert "TO cpos_host_rw" in body
        assert re.search(r"host_private\.(actor_id|can_read_run)\(", body)
    assert "current_setting('app.actor_id', true)" in _PG_DDL


def test_no_psycopg_dependency() -> None:
    pyproject = (_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert not re.search(r"\bpsycopg(?:2|3)?\b", pyproject, re.IGNORECASE)
