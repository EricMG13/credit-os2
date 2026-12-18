"""The family, `connect` and the check (PR 1a-49a; spec 2026-12-18-iq-install INK-3 to INK-16)."""

import importlib
import os
import sqlite3
from contextlib import closing

import pytest
from iq_install_fixtures import (
    CHAT_SHA256,
    PROBE_BACKUP,
    PROBE_DDL,
    PROBE_HASH_KEY,
    PROBE_NAMES,
    PROBE_SHA256,
    PROBE_TABLES,
    PROBE_VERSION_KEY,
    hand_install_other,
    hand_install_probe,
    make_slice_0,
    other,
    probe,
    sql,
)

from deploy_workflow.iq.store import FILE, StoreRefused


@pytest.fixture
def install():
    return importlib.import_module("deploy_workflow.iq.install")


@pytest.fixture
def live(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return make_slice_0(tmp_path)


def _check(install, live, family):
    with install.connect(live, preserve_wal=True) as db, db:
        db.execute("BEGIN")
        return install.installed(db, live, family)


def _refusal(install, live, family=None):
    with pytest.raises(StoreRefused) as caught:
        _check(install, live, family or probe())
    return caught.value.reason


NTB, UV = "not_this_build", "unknown_version"
_VK, _HK = PROBE_VERSION_KEY, PROBE_HASH_KEY
_PUT_V = lambda v: f"INSERT INTO meta VALUES ('{_VK}', '{v}')"
_PUT_H = f"INSERT INTO meta VALUES ('{_HK}', '{PROBE_SHA256}')"
_SET = lambda key, v: f"UPDATE meta SET value = '{v}' WHERE key = '{key}'"
_DEL = lambda key: f"DELETE FROM meta WHERE key = '{key}'"
_TRIG = "CREATE TRIGGER probe_extra AFTER INSERT ON {} BEGIN SELECT 1; END"
_ELSE = "CREATE TABLE elsewhere (x)"
_META_TRIGGER = (
    "CREATE TRIGGER meta_watch AFTER INSERT ON meta BEGIN UPDATE inputs SET rev = rev + 1; END"
)
_META_TRIGGER_UPPER = _META_TRIGGER.replace("ON meta", "ON META")
_VIEW = "CREATE VIEW inputs_view AS SELECT id FROM inputs"
_UPPER_TYPE = (
    "PRAGMA writable_schema = ON",
    "UPDATE sqlite_master SET type = upper(type) WHERE name IN ('meta_watch', 'inputs_view')",
)
# (id, hand-install the probe first, statements, expected reason)
_INK_3 = [
    ("a", False, ["CREATE TABLE probe_items (other TEXT)"], NTB),
    ("b", False, [_PUT_V(1)], NTB),
    ("c", False, [_PUT_V(1), _PUT_H], NTB),
    ("d", True, ["DROP INDEX probe_notes_by_item"], NTB),
    ("e", True, ["DROP TRIGGER probe_items_keep_rows"], NTB),
    ("f", True, ["CREATE INDEX probe_notes_extra ON probe_notes(body)"], NTB),
    ("g", True, [_TRIG.format("probe_items").replace("extra", "items_extra")], NTB),
    ("h", False, [_ELSE, "CREATE INDEX probe_notes_by_item ON elsewhere(x)"], NTB),
    ("i", False, [_ELSE, "CREATE INDEX PROBE_NOTES_BY_ITEM ON elsewhere(x)"], NTB),
    ("j", True, [_TRIG.format("PROBE_ITEMS")], NTB),
    ("k", True, [_DEL(_VK)], NTB),
    ("l", False, [_PUT_H], NTB),
    ("m", True, ["ALTER TABLE probe_notes ADD COLUMN extra TEXT"], NTB),
]
_INK_4 = [
    ("a", True, [_SET(_VK, 2)], UV),
    ("b", True, [_SET(_VK, 0)], UV),
    ("c", False, [_PUT_V(2)], UV),
    ("d", False, [_SET("schema_hash", "other-hash"), _PUT_V(2)], NTB),
]
_INK_5 = [("a", True, [_SET(_HK, "other-hash")], NTB), ("b", True, [_DEL(_HK)], NTB)]
_INK_11 = [
    ("a", False, [_META_TRIGGER], NTB),
    ("b", True, [_META_TRIGGER], NTB),
    ("c", False, [_VIEW], NTB),
    ("d", True, [_VIEW], NTB),
    ("e", False, [_META_TRIGGER_UPPER], NTB),
    ("f", True, [_META_TRIGGER_UPPER], NTB),
    ("g", False, [_META_TRIGGER, *_UPPER_TYPE], NTB),
    ("h", True, [_VIEW, *_UPPER_TYPE], NTB),
]
_FSR = ("first", "statements", "reason")
_REFUSALS = [
    pytest.param(first, statements, reason, id=f"{row}-{case}")
    for row, cases in (("INK-3", _INK_3), ("INK-4", _INK_4), ("INK-5", _INK_5), ("INK-11", _INK_11))
    for case, first, statements, reason in cases
]


def _plant(live, first, statements):
    if first:
        hand_install_probe(live)
    sql(live, *statements)


_A = "CREATE TABLE probe_a (x)"
_PT = "CREATE TRIGGER {}probe_t AFTER INSERT ON {} BEGIN SELECT 1; END"
_PAD = "CREATE TABLE probe_y AS SELECT" + " " * 12 + "CAST(1 AS TEXT), CAST(2 AS TEXT)"
_ABS = ("CREATE TABLE abs(x)", "CREATE TABLE sqlitex AS SELECT x FROM abs WHERE abs(x)")
_UNBUILDABLE = [
    pytest.param(name, version, ddl, id=case)
    for case, name, version, ddl in (
        ("upper-case-name", "Chat", 1, PROBE_DDL),
        ("hyphen-name", "a-b", 1, PROBE_DDL),
        ("empty-name", "", 1, PROBE_DDL),
        ("version-0", "probe", 0, PROBE_DDL),
        ("no-statement", "probe", 1, ()),
        ("view", "probe", 1, (_A, "CREATE VIEW probe_v AS SELECT 1")),
        ("insert", "probe", 1, (_A, "INSERT INTO probe_a VALUES (1)")),
        ("drop", "probe", 1, (_A, "DROP TABLE probe_a")),
        ("trigger-on-meta", "probe", 1, (_A, _PT.format("", "meta"))),
        ("index-on-a-foreign-table", "probe", 1, (_A, "CREATE INDEX probe_i ON elsewhere(x)")),
        ("index-and-no-table", "probe", 1, ("CREATE INDEX probe_i ON probe_a(x)",)),
        ("temp-table", "probe", 1, ("CREATE TABLE temp.probe_x (a)",)),
        ("temp-trigger", "probe", 1, (_A, _PT.format("temp.", "probe_a"))),
        ("duplicate-if-not-exists", "probe", 1, (_A, "CREATE TABLE IF NOT EXISTS probe_a (x)")),
        ("table-as-select", "probe", 1, ("CREATE TABLE probe_y AS SELECT 1",)),
        ("ctas-comment", "probe", 1, ("CREATE TABLE probe_y AS/**/SELECT 1",)),
        ("ctas-line-comment", "probe", 1, ("CREATE TABLE probe_y AS -- c\nSELECT 1",)),
        ("ctas-with", "probe", 1, ("CREATE TABLE probe_y AS/**/WITH c AS (SELECT 1) SELECT 1",)),
        ("upper-case-table", "probe", 1, ("CREATE TABLE Probe_Items (x)",)),
        ("ctas-in-where", "probe", 1, ("CREATE TABLE abs AS SELECT 1 AS x WHERE abs(x)",)),
        (
            "ctas-trailing-comment",
            "probe",
            1,
            ("CREATE TABLE probe_t AS SELECT 1 AS x -- probe_t(x)",),
        ),
        ("ctas-after-abs-table", "probe", 1, _ABS),
        ("ctas-same-length-tail", "probe", 1, (_PAD,)),
        ("slice-0-table-name", "probe", 1, ("CREATE TABLE inputs (x)",)),
        ("slice-0-index-name", "probe", 1, (_A, "CREATE INDEX one_review ON probe_a(x)")),
    )
]


@pytest.mark.parametrize(("name", "version", "ddl"), _UNBUILDABLE)
def test_a_family_that_cannot_be_checked_cannot_be_built(install, name, version, ddl):
    with pytest.raises(ValueError):
        install.Family(name=name, version=version, ddl=ddl)


def test_a_failed_statement_names_nothing_of_itself(install):
    ddl = ("CREATE INDEX probe_i ON probe_missing_table(x)",)
    with pytest.raises(ValueError) as caught:
        install.Family(name="probe", version=1, ddl=ddl)
    assert not ("probe_missing_table" in str(caught.value) or "no such table" in str(caught.value))


_I = lambda name: importlib.import_module(f"deploy_workflow.iq.{name}")
_BUILDS = {
    "chat": lambda: _I("chat_schema").DDL,
    "slice-1b": lambda: _traced(_I("schema_1b").create_all),
    "alerts": lambda: _traced(lambda db: db.executescript(_I("alerts_schema").SCHEMA)),
    "thesis": lambda: _traced(_I("thesis").create_tables),
    "check-text": lambda: ("CREATE TABLE probe_t (kind TEXT CHECK (kind <> 'as select'))",),
    "default-text": lambda: ("CREATE TABLE probe_t (x TEXT DEFAULT 'kept as values')",),
    "sqlite-prefix": lambda: ("CREATE TABLE sqlitefiles (x)",),
    "sqlite-prefix-after": lambda: (_A, "CREATE TABLE sqlitefiles (x)"),
    "if-not-exists": lambda: ("CREATE TABLE IF NOT EXISTS probe_a (x)",),
    "main-schema": lambda: ("CREATE TABLE main.probe_a (x)",),
    "double-space": lambda: ("CREATE TABLE  probe_a (x)",),
    "strict-newline": lambda: ("CREATE TABLE probe_a (\n    x INTEGER\n) STRICT\n",),
    "without-rowid-newline": lambda: ("CREATE TABLE probe_a (x PRIMARY KEY) WITHOUT ROWID\n",),
    "head-spelling": lambda: ('CREATE TABLE if not exists "main" . probe_a (x)',),
    "leading-space": lambda: ("\n    CREATE TABLE probe_a (x)",),
    "comment-text": lambda: ("CREATE TABLE probe_t (x TEXT -- stored AS VALUES\n)",),
}


def _traced(create):
    seen = []
    with closing(sqlite3.connect(":memory:")) as db:
        db.set_trace_callback(seen.append)
        create(db)
    return tuple(s.strip() for s in seen if s.strip().startswith("CREATE "))


@pytest.mark.parametrize("case", _BUILDS)
def test_real_and_wordy_statements_build(install, case):
    assert install.Family(name="probe", version=1, ddl=_BUILDS[case]()).schema


def test_the_probe_familys_names(install):
    family = probe()
    assert family.tables == PROBE_TABLES
    assert family.names == PROBE_NAMES
    assert ("table", "sqlite_sequence") not in family.schema
    assert not any(name == "sqlite_sequence" for _, name in family.schema)
    assert family.backup == PROBE_BACKUP
    assert family.version_key == PROBE_VERSION_KEY
    assert family.hash_key == PROBE_HASH_KEY
    assert family.sha256 == PROBE_SHA256
    assert family.version == 1
    assert family.ddl == PROBE_DDL


def test_the_chat_ddl_builds_with_the_literal_hash(install):
    chat_schema = importlib.import_module("deploy_workflow.iq.chat_schema")
    family = install.Family(name="chat", version=1, ddl=chat_schema.DDL)
    assert family.sha256 == CHAT_SHA256
    assert family.backup == "iq.db.before-chat-1"


def test_a_trigger_typed_in_capitals_is_still_found(install, live):
    hand_install_probe(live)
    with closing(sqlite3.connect(live)) as db, db:
        db.execute("PRAGMA writable_schema = ON")
        db.execute("UPDATE sqlite_master SET type = 'TRIGGER' WHERE name = 'probe_items_keep_rows'")
    assert _check(install, live, probe()) is True


def test_an_absent_family_is_not_installed(install, live):
    assert _check(install, live, probe()) is False


def test_a_family_installed_by_hand_is_accepted(install, live):
    with closing(sqlite3.connect(live)) as db:
        # Slice 0's inputs table is AUTOINCREMENT, so the file had sqlite_sequence already.
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name = 'sqlite_sequence'").fetchone()
    hand_install_probe(live)
    assert _check(install, live, probe()) is True


@pytest.mark.parametrize(_FSR, [p for p in _REFUSALS if p.id.startswith("INK-3")])
def test_a_partial_family_is_refused(install, live, first, statements, reason):
    _plant(live, first, statements)
    assert _refusal(install, live) == reason


@pytest.mark.parametrize(_FSR, [p for p in _REFUSALS if p.id.startswith("INK-4")])
def test_another_version_is_refused(install, live, first, statements, reason):
    _plant(live, first, statements)
    assert _refusal(install, live) == reason


@pytest.mark.parametrize(_FSR, [p for p in _REFUSALS if p.id.startswith("INK-5")])
def test_another_hash_is_refused(install, live, first, statements, reason):
    _plant(live, first, statements)
    assert _refusal(install, live) == reason


_EXTRAS = (
    "CREATE TABLE elsewhere (x TEXT)",
    "CREATE INDEX elsewhere_by_x ON elsewhere(x)",
    (
        "CREATE TRIGGER elsewhere_log AFTER INSERT ON elsewhere BEGIN"
        " INSERT INTO elsewhere (x) VALUES ('logged'); END"
    ),
    "CREATE TRIGGER inputs_watch AFTER INSERT ON inputs BEGIN SELECT 1; END",
    "INSERT INTO meta VALUES ('elsewhere_schema_version', '9')",
    "INSERT INTO meta VALUES ('probe_unkeyed', 'x')",
)


def _extras(path):
    with closing(sqlite3.connect(path)) as db:
        objects = db.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master"
            " WHERE name LIKE 'elsewhere%' OR name = 'inputs_watch' ORDER BY name"
        ).fetchall()
        keys = db.execute(
            "SELECT key, value FROM meta WHERE key IN ('elsewhere_schema_version', 'probe_unkeyed')"
            " ORDER BY key"
        ).fetchall()
    assert len(objects) == 4
    assert len(keys) == 2
    return objects, keys


def test_unknown_extras_never_refuse(install, live, tmp_path_factory):
    sql(live, *_EXTRAS)
    extras = _extras(live)
    assert _check(install, live, probe()) is False
    assert _extras(live) == extras
    hand_install_probe(live)
    assert _check(install, live, probe()) is True
    assert _extras(live) == extras

    after = make_slice_0(tmp_path_factory.mktemp("after"))
    hand_install_probe(after)
    sql(after, *_EXTRAS)
    assert _extras(after) == extras
    assert _check(install, after, probe()) is True
    assert _extras(after) == extras
    with closing(sqlite3.connect(after)) as db:
        keys = dict(db.execute("SELECT key, value FROM meta WHERE key LIKE '%_schema_version'"))
        assert keys["elsewhere_schema_version"] == "9"
        assert db.execute("SELECT value FROM meta WHERE key = 'probe_unkeyed'").fetchone() == ("x",)


def test_another_family_beside_the_probe_is_out_of_scope(install, live):
    hand_install_probe(live)
    hand_install_other(live)
    assert _check(install, live, probe()) is True
    assert _check(install, live, other()) is True


@pytest.mark.parametrize(_FSR, [p for p in _REFUSALS if p.id.startswith("INK-11")])
def test_a_meta_trigger_or_a_view_is_refused(install, live, first, statements, reason):
    # On the "after" cases the trigger goes in after the install, so the install never fires it.
    _plant(live, first, statements)
    assert _refusal(install, live) == reason


def _files(live):
    return {
        end: (path.stat().st_ino, path.read_bytes()) if path.exists() else None
        for end in ("", "-wal")
        for path in [live.with_name(live.name + end)]
    }


def _wal_write(live):
    with closing(sqlite3.connect(live)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        with db:
            db.execute("INSERT INTO meta VALUES ('elsewhere_wal_note', 'x')")


def _check_writes_nothing(install, live, wal, expected):
    if wal:
        _wal_write(live)
    before = _files(live)
    assert (before["-wal"] is not None) == wal

    with install.connect(live, preserve_wal=True) as db, db:
        db.execute("BEGIN")
        if isinstance(expected, bool):
            assert install.installed(db, live, probe()) is expected
        else:
            with pytest.raises(StoreRefused):
                install.installed(db, live, probe())
        assert db.total_changes == 0

    after = _files(live)
    assert after[""] == before[""]
    if wal:
        assert after["-wal"] == before["-wal"]
    else:
        assert after["-wal"] is None or after["-wal"][1] == b""
    with closing(sqlite3.connect(live, timeout=0, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        other.execute("ROLLBACK")


@pytest.mark.parametrize("wal", [False, True], ids=["no-wal", "wal"])
@pytest.mark.parametrize("case", [pytest.param(p.values, id=p.id) for p in _REFUSALS])
def test_the_check_writes_nothing(install, live, case, wal):
    first, statements, reason = case
    _plant(live, first, statements)
    _check_writes_nothing(install, live, wal, reason)


@pytest.mark.parametrize("wal", [False, True], ids=["no-wal", "wal"])
@pytest.mark.parametrize("first", [False, True], ids=["absent", "installed"])
def test_the_check_writes_nothing_when_it_accepts(install, live, first, wal):
    _plant(live, first, [])
    _check_writes_nothing(install, live, wal, first)


def test_no_slice_0_store_is_refused(install, tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    path = tmp_path / FILE
    with pytest.raises(StoreRefused) as no_file, install.connect(path):
        pass
    assert no_file.value.reason == "cannot_open"
    assert not path.exists()

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE unrelated (x TEXT)")
    path.chmod(0o600)
    before = path.read_bytes()
    assert _refusal(install, path) == "not_this_build"
    assert path.read_bytes() == before
    path.unlink()

    path.write_bytes(b"")
    path.chmod(0o600)
    assert _refusal(install, path) == "not_this_build"
    assert path.read_bytes() == b""
    path.unlink()

    slice_0 = make_slice_0(tmp_path)
    sql(slice_0, "UPDATE meta SET value = '2' WHERE key = 'schema_version'")
    before = slice_0.read_bytes()
    with pytest.raises(StoreRefused) as unknown:
        _check(install, slice_0, probe())
    assert unknown.value.reason == "unknown_version"
    assert str(unknown.value).endswith("has an unknown version.")
    assert slice_0.read_bytes() == before


def test_connect_refuses_what_the_chat_store_refuses(install, live, tmp_path):
    missing = tmp_path / "elsewhere.db"
    with pytest.raises(StoreRefused) as no_file, install.connect(missing):
        pass
    assert no_file.value.reason == "cannot_open"
    assert not missing.exists()

    link = tmp_path / "link.db"
    link.symlink_to(live)
    with pytest.raises(StoreRefused) as symlink, install.connect(link):
        pass
    assert symlink.value.reason == "not_private"

    with install.connect(live, mode="ro") as db:
        assert isinstance(db.execute("SELECT key FROM meta").fetchone(), sqlite3.Row)
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def _file_at_644(live):
    live.chmod(0o644)
    return live


def _folder_at_750(live):
    live.parent.chmod(0o750)
    return live


def _folder_symlink(live):
    link = live.parent.with_name(live.parent.name + "-link")
    link.symlink_to(live.parent)
    return link / FILE


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and symlinks")
@pytest.mark.parametrize("break_privacy", [_file_at_644, _folder_at_750, _folder_symlink])
def test_connect_refuses_what_is_not_private(install, live, break_privacy):
    path = break_privacy(live)
    listing = sorted(os.listdir(live.parent))

    with pytest.raises(StoreRefused) as caught, install.connect(path):
        pass

    assert caught.value.reason == "not_private"
    assert sorted(os.listdir(live.parent)) == listing
