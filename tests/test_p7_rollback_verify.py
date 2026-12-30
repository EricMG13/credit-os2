"""Offline P7B-07 checks against production stores and independent expected outcomes."""

import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path
from stat import S_IFLNK
from zipfile import ZIP_BZIP2, ZIP_DEFLATED, ZipFile, ZipInfo

from p7_storage_fixtures import make_current_stores
from pytest import CaptureFixture, MonkeyPatch, fail, fixture, mark, skip
from test_iq_70a_ops_health import _sql

from src import n1_rollback_reader
from tools import verify_release_rollback as verifier
from tools.build_work_pc_bundle import _write_bundle
from tools.verify_release_rollback import RollbackInputs, main, verify_release_rollback

_N1 = "1" * 40
_COLUMNS = "origin_state origin_cause revision_id restore_generation pending_marker create_result"
_TABLES = (
    "screens save_operations screen_app_refs baselines notifications market_cut_over market_matched"
)
_FAMILIES = (
    {"chat": 1, "iq1b": 1, "iq1bfork": 1, "iq1bqueue": 4, "thesis": 2, "iq2chat": 2}
    | {"iq2workbench": 8, "iq2stepholds": 1, "iq2notes": 1, "publications": 2}
    | {"monitoring": 1, "scenarios": 1}
)
_KEYS = (
    'revoked_grants:[7,"issuer"]',
    'withdrawn_notes:"42"',
    'revoked_desk_memberships:[7,"desk"]',
)
_READER = Path(__file__).resolve().parents[1] / "src" / "n1_rollback_reader.py"
_ACCOUNT = """INSERT INTO accounts
    (id,identity_key,display_name,email,profile_type,created_at)
    VALUES (7,'test:reader','Reader','reader@example.test','reader','2025-12-01T00:00:00Z');"""
_DISABLED_ACCOUNT = _ACCOUNT + "UPDATE accounts SET disabled = 1 WHERE id = 7;"
_SIGNAL_LINKS = """
    INSERT INTO sources (id,name,kind,url,state,proposed_by,created_at)
    VALUES (17,'Revoked','news','https://example.test/17','paused','owner',''),
           (18,'Retained','news','https://example.test/18','approved','owner',''),
           (19,'Filing','filing','https://example.test/19','paused','owner','');
    INSERT INTO stories (id,source_id,title,link,link_key,title_key,published_at,fetched_at,summary)
    VALUES (101,17,'Acme headlines','','1','','','',''),
           (102,18,'Retained','','2','','','','Retained summary'),
           (103,19,'Filing','','3','','','','');
    INSERT INTO topics (id,name,keywords,kinds,created_by,created_at)
    VALUES (1,'Title','["Acme"]','[]','',''), (2,'Excerpt','["Excerpt only"]','[]','','');
    INSERT INTO issuers (id,name,aliases,created_by,created_at)
    VALUES (1,'Acme','[]','',''), (2,'Excerpt only','[]','','');
    INSERT INTO topic_stories VALUES (1,101), (2,102);
    INSERT INTO issuer_stories VALUES (1,101), (2,102), (2,103);
    INSERT INTO story_ai_tries (story_id,attempts,batch) VALUES (102,1,1);
"""
_PROBE_CASES = (
    ("disabled_accounts", [7], "accounts.db", _ACCOUNT),
    (
        "disabled_accounts",
        [7],
        "accounts.db",
        _DISABLED_ACCOUNT + "INSERT INTO invites VALUES (7,X'01',X'02','','');",
    ),
    (
        "disabled_accounts",
        [7],
        "accounts.db",
        _DISABLED_ACCOUNT + "INSERT INTO devices VALUES ('hash',7,'');",
    ),
    (
        "disabled_accounts",
        [7],
        "accounts.db",
        _DISABLED_ACCOUNT
        + """INSERT INTO devices VALUES ('hash',7,'');
             INSERT INTO sign_in_attempts VALUES ('p:dev:hash',1,'',NULL);""",
    ),
    (
        "revoked_grants",
        [{"actor_id": 7, "issuer_id": "acme"}],
        "host_private.db",
        "INSERT INTO deal_entitlements VALUES ('Acme',7,'private_read',NULL,'');",
    ),
    (
        "revoked_grants",
        [{"actor_id": 7, "issuer_id": "acme"}],
        "host_private.db",
        "INSERT INTO deal_entitlements VALUES ('ID:Acme',7,'private_read',NULL,'');",
    ),
    (
        "revoked_grants",
        [{"actor_id": 7, "issuer_id": "NaMe:Acme"}],
        "host_private.db",
        "INSERT INTO deal_entitlements VALUES ('name:ACME',7,'private_read',NULL,'');",
    ),
    (
        "revoked_grants",
        [{"actor_id": 7, "issuer_id": "vendor:Acme"}],
        "host_private.db",
        "INSERT INTO deal_entitlements VALUES ('id:vendor:Acme',7,'private_read',NULL,'');",
    ),
    (
        "revoked_grants",
        [{"actor_id": 7, "issuer_id": "vendor:Acme"}],
        "host_private.db",
        "INSERT INTO deal_entitlements VALUES ('ID:vendor:Acme',7,'private_read',NULL,'');",
    ),
    (
        "revoked_grants",
        [{"actor_id": 7, "issuer_id": "vendor:Acme"}],
        "host_private.db",
        "INSERT INTO deal_entitlements VALUES ('Id:vendor:Acme',7,'private_read',NULL,'');",
    ),
    (
        "invalidated_sessions_before",
        "2025-12-02T01:00:00+01:00",
        "accounts.db",
        _ACCOUNT
        + """INSERT INTO sessions VALUES ('hash',7,'2025-12-02T01:00:00+02:00',
                  '2025-12-02T01:00:00+02:00','2025-12-31T00:00:00Z');""",
    ),
    (
        "invalidated_previews_before",
        "2025-12-02T00:00:00Z",
        "screens.db",
        """INSERT INTO screens (id,owner,record,shared,desk_default,created_at,updated_at)
           VALUES ('s',7,'{}',0,0,'','');
           INSERT INTO screen_app_refs VALUES ('s',7,'ref',1,1,'2025-12-01T23:59:00Z');""",
    ),
    (
        "withdrawn_notes",
        [42],
        "iq.db",
        """INSERT INTO ideas VALUES (42,7,'Note','[]','published',1,'','');
           INSERT INTO research_notes (idea_id,note_kind,mnpi_label,owner_id,status,
               created_at,updated_at) VALUES (42,'note','public',7,'published','','');""",
    ),
    (
        "revoked_feature_grants",
        [{"actor_id": 7, "feature": "IQ_WORKSPACE_PREVIEW"}],
        "host_private.db",
        "INSERT INTO user_feature_grants VALUES (7,'iq_workspace_preview',1,NULL,'');",
    ),
    (
        "revoked_signal_sources",
        ["17"],
        "shared_catalog.db",
        "INSERT INTO fts_signal VALUES ('item','issuer',17,1,1,'news','Title','Excerpt');",
    ),
    (
        "revoked_signal_sources",
        ["17"],
        "signal.db",
        """INSERT INTO sources (id,name,kind,url,state,proposed_by,created_at,ai_permitted)
           VALUES (17,'Feed','news','https://example.test/feed','approved','owner','',1);""",
    ),
    (
        "suspended_connectors",
        ["connector"],
        "host_private.db",
        """INSERT INTO connector_versions VALUES ('connector',1,'Connector','Operator','',
             'macro','[]',NULL,printf('%064d',0),'[]','[]',1,'as_of_date','{}',1,'');
           INSERT INTO connector_state (connector_id,active_version,status,updated_at)
             VALUES ('connector',1,'approved','');""",
    ),
)


def _bundle(
    path: Path, commit: str, link: object, *, fault: str = "", reader: bytes | None = None
) -> str:
    rollback = json.dumps({"source_commit": commit, "previous_bundle": link}).encode()
    files = {
        "SOURCE-COMMIT.txt": f"{commit}\n".encode(),
        "rollback.json": b"[]" if fault == "rollback-array" else rollback,
        "src/example.py": b"value = 1\n",
    }
    if reader is not None:
        files["src/n1_rollback_reader.py"] = reader
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    if fault == "inner":
        files["src/example.py"] = b"value = 2\n"
    files["bundle-manifest.json"] = json.dumps({"source_commit": commit, "files": hashes}).encode()
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    receipt = "0" * 64 if fault == "outer" else digest
    path.with_suffix(".zip.sha256").write_bytes(f"{receipt}  {path.name}\n".encode())
    return digest


@fixture
def release(tmp_path: Path, monkeypatch: MonkeyPatch) -> RollbackInputs:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    zones = make_current_stores(tmp_path)
    root = tmp_path / "stores"
    (root / "_engine").mkdir(parents=True)
    for name, path in zones.files().items():
        _sql(path, "PRAGMA wal_checkpoint(TRUNCATE)")
        (root / name).write_bytes(path.read_bytes())
    _sql(root / "iq.db", "PRAGMA journal_mode=DELETE")
    _sql(root / "host_private.db", "INSERT INTO host_restore_state VALUES (1, 2, 'tuesday')")
    _sql(root / "host_private.db", "PRAGMA wal_checkpoint(TRUNCATE)")
    versions = {"accounts.db": 4, "iq.db": 2, "host_private.db": 6, "library.db": 1}
    versions.update({"_engine/market.sqlite": 2, "signal.db": 15, "shared_catalog.db": 1})
    stores: dict[str, dict[str, object]] = {key: {"max_version": v} for key, v in versions.items()}
    stores["iq.db"].update(journal_mode="delete", families=_FAMILIES)
    stores["watchlists.db"] = {
        "required_columns": _COLUMNS.split(),
        "receipt_columns": ["binding_digest"],
    }
    stores["screens.db"] = stores["watchlists.db"] | {"required_tables": _TABLES.split()}
    spec, authority = tmp_path / "compat.json", tmp_path / "authority.json"
    r6 = [key.split(":", 1)[0] for key in _KEYS]
    spec.write_text(json.dumps({"source_commit": _N1, "stores": stores, "supported_r6_fields": r6}))
    authority_data = {"authority_revision": "tuesday", "restore_generation": 2} | {
        "dated_at": "2025-12-02T00:00:00Z",
        "reconciliation_complete": True,
        "revoked_grants": [{"actor_id": 7, "issuer_id": "issuer"}],
        "withdrawn_notes": [42],
        "revoked_desk_memberships": [{"actor_id": 7, "desk_id": "desk"}],
    }
    authority.write_text(json.dumps(authority_data))
    previous, candidate = tmp_path / "old.zip", tmp_path / "new.zip"
    digest = _bundle(previous, _N1, None, reader=_READER.read_bytes())
    _bundle(candidate, "2" * 40, {"name": previous.name, "sha256": digest})
    inputs = RollbackInputs(candidate, previous, root, spec, authority)
    argv = ["verify_release_rollback.py", "--json"]
    for flag, path in vars(inputs).items():
        argv.extend(["--" + flag.replace("_", "-"), str(path)])
    monkeypatch.setattr("sys.argv", argv)
    return inputs


def test_live_and_receipt(release: RollbackInputs) -> None:
    root, host = release.stores_dir, release.stores_dir / "host_private.db"
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert main() == 0
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before

    def digest(pairs: list[tuple[str, str]]) -> str:
        return hashlib.sha256(json.dumps(sorted(pairs), separators=(",", ":")).encode()).hexdigest()

    pairs = [
        (p.relative_to(root).as_posix(), digest([("", hashlib.sha256(data).hexdigest())]))
        for p, data in before.items()
    ]
    record = {"source_commit": _N1, "restore_generation": 2, "authority_revision": "tuesday"}
    record.update(
        stores_sha256=digest(pairs),
        authority_sha256=hashlib.sha256(release.authority.read_bytes()).hexdigest(),
        outcomes=dict.fromkeys(_KEYS, "denied"),
    )
    receipt = root.parent / "observations.json"
    receipt.write_text(json.dumps(record))
    assert verify_release_rollback(release, reader_probe_json=receipt).passed
    receipt.write_text(json.dumps(record | {"outcomes": dict.fromkeys(_KEYS[1:], "denied")}))
    assert not verify_release_rollback(release, reader_probe_json=receipt).passed
    receipt.write_text(json.dumps(record))
    _sql(host, "INSERT INTO desk_roster VALUES ('other', 7, 'active', 1, 7, '')")
    assert not verify_release_rollback(release, reader_probe_json=receipt).passed
    _sql(host, "UPDATE desk_roster SET desk_id='desk'")
    assert verify_release_rollback(release).reason_code == "n1_revocation_enforcement_failed"
    _sql(host, "UPDATE host_restore_state SET generation=1")
    assert verify_release_rollback(release).reason_code == "incompatible_schema_downgrade"


def test_work_pc_bundle_includes_rollback_reader(tmp_path: Path) -> None:
    name = "src/n1_rollback_reader.py"
    raw = _READER.read_bytes()
    source, output = tmp_path / "source.zip", tmp_path / "release.zip"
    (tmp_path / "web" / "dist").mkdir(parents=True)
    with ZipFile(source, "w") as archive:
        archive.writestr(name, raw)
    with ZipFile(source) as archive:
        _write_bundle(archive, tmp_path, output, _N1, None)
    with ZipFile(output) as archive:
        assert archive.read(name) == raw
        manifest = json.loads(archive.read("bundle-manifest.json"))
        assert manifest["files"][name] == hashlib.sha256(raw).hexdigest()


@mark.parametrize(("field", "value", "store", "seed"), _PROBE_CASES)
def test_bundled_reader_checks_remaining_revocation_surfaces(
    release: RollbackInputs, field: str, value: object, store: str, seed: str
) -> None:
    _add_revocation(release, field, value)
    assert verify_release_rollback(release).passed
    _sql(release.stores_dir / store, seed)
    assert verify_release_rollback(release).reason_code == "n1_revocation_enforcement_failed"


def _add_revocation(release: RollbackInputs, field: str, value: object) -> None:
    spec = json.loads(release.n1_compat_spec.read_bytes())
    if field not in spec["supported_r6_fields"]:
        spec["supported_r6_fields"].append(field)
    release.n1_compat_spec.write_text(json.dumps(spec))
    authority = json.loads(release.authority.read_bytes())
    authority[field] = value
    release.authority.write_text(json.dumps(authority))


@mark.parametrize(
    "artifact",
    [
        "UPDATE stories SET summary='Retained excerpt' WHERE id=101",
        (
            "INSERT INTO story_ai (story_id,outcome,config_id,written_at,month) "
            "VALUES (101,'invalid','','','')"
        ),
        "INSERT INTO story_ai_tries (story_id,attempts,batch) VALUES (101,1,1)",
        "INSERT INTO issuer_story_ai VALUES (1,101,1,'','')",
        "INSERT INTO topic_stories VALUES (2,101)",
        "INSERT INTO issuer_stories VALUES (2,101)",
    ],
)
def test_bundled_reader_refuses_retained_signal_artifact(
    release: RollbackInputs, artifact: str
) -> None:
    _add_revocation(release, "revoked_signal_sources", ["17", "19"])
    signal = release.stores_dir / "signal.db"
    _sql(signal, _SIGNAL_LINKS)
    assert verify_release_rollback(release).passed
    _sql(signal, artifact)
    assert verify_release_rollback(release).reason_code == "n1_revocation_enforcement_failed"


def test_bundled_reader_checks_signal_thread_topic_without_story_link(
    release: RollbackInputs,
) -> None:
    _add_revocation(release, "revoked_signal_sources", ["17"])
    signal = release.stores_dir / "signal.db"
    _sql(signal, _SIGNAL_LINKS)
    _sql(
        signal,
        """DELETE FROM topic_stories WHERE story_id=101;
           INSERT INTO groups (id,name,visibility,created_by,created_at)
           VALUES (1,'Group','everyone','owner','');
           INSERT INTO threads (group_id,story_id,topic_id,created_at,last_activity_at)
           VALUES (1,101,1,'','');""",
    )
    assert verify_release_rollback(release).passed
    _sql(signal, "UPDATE threads SET topic_id=2 WHERE story_id=101")
    assert verify_release_rollback(release).reason_code == "n1_revocation_enforcement_failed"


@mark.parametrize("issuer", ["id:vendor:Acme", "ID:vendor:Acme", " ID: vendor:Acme "])
def test_bundled_reader_preserves_case_sensitive_namespaces(
    release: RollbackInputs, issuer: str
) -> None:
    grant = {"actor_id": 7, "issuer_id": issuer}
    _add_revocation(release, "revoked_grants", [grant])
    host = release.stores_dir / "host_private.db"
    _sql(host, "INSERT INTO deal_entitlements VALUES ('ID:vendor:acme',7,'private_read',NULL,'')")
    assert verify_release_rollback(release).passed
    _sql(host, "UPDATE deal_entitlements SET issuer_id='ID:vendor:Acme'")
    assert verify_release_rollback(release).reason_code == "n1_revocation_enforcement_failed"


def test_bundled_reader_refuses_lossy_cutoff_comparisons(release: RollbackInputs) -> None:
    _add_revocation(release, "invalidated_sessions_before", "2025-12-02T00:00:00Z")
    accounts = release.stores_dir / "accounts.db"
    _sql(
        accounts,
        _ACCOUNT
        + """INSERT INTO sessions VALUES ('hash',7,'2025-12-02T00:00:00.0000000Z',
             '2025-12-02T00:00:00Z','2025-12-31T00:00:00Z');""",
    )
    assert verify_release_rollback(release).passed
    _sql(accounts, "UPDATE sessions SET created_at='2025-12-02T00:00:00.0000001Z'")
    assert verify_release_rollback(release).reason_code == "n1_revocation_enforcement_failed"


def test_bundled_sign_in_attempt_query_matches_only_the_account_device(
    release: RollbackInputs,
) -> None:
    root = release.stores_dir
    _sql(
        root / "accounts.db",
        _DISABLED_ACCOUNT
        + """INSERT INTO accounts
                 (id,identity_key,display_name,email,profile_type,created_at)
               VALUES (8,'test:other','Other','other@example.test','reader','2025-12-01T00:00:00Z');
             INSERT INTO devices VALUES ('hash',7,''), ('other-hash',8,'');
             INSERT INTO sign_in_attempts VALUES ('p:dev:hash',1,'',NULL);""",
    )
    [attempt_check] = [
        query
        for query in n1_rollback_reader._DISABLED_CHECKS
        if len(query) == 3 and query[2] == ("devices", "sign_in_attempts")
    ]
    assert n1_rollback_reader._accessible(root, attempt_check, (7,))
    assert not n1_rollback_reader._accessible(root, attempt_check, (8,))


@mark.parametrize(
    "fault",
    [
        "outer",
        "inner",
        "link",
        "rollback-array",
        "prior",
        "size",
        "no-reader",
        "bad-reader",
        "allow",
    ],
)
def test_cli_refuses_invalid_release(
    release: RollbackInputs, fault: str, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
) -> None:
    previous = release.previous_zip
    if fault == "size":
        monkeypatch.setattr("tools.verify_release_rollback._MEMBER_LIMIT", 9)
    if fault in {"prior", "no-reader"}:
        prior = {"name": "older.zip", "sha256": "x" * 64}
        _bundle(previous, _N1, prior if fault == "prior" else None)
    if fault == "bad-reader":
        reader = b"def probe_revocations(stores, authority):\n raise KeyError('broken reader')\n"
        _bundle(previous, _N1, None, reader=reader)
    if fault == "allow":
        sql = "INSERT INTO deal_entitlements VALUES ('issuer',7,'private_read',NULL,'')"
        _sql(release.stores_dir / "host_private.db", sql)
    link = {"name": previous.name, "sha256": hashlib.sha256(previous.read_bytes()).hexdigest()}
    _bundle(release.candidate_zip, "2" * 40, None if fault == "link" else link, fault=fault)
    assert main() == 1
    expected = {
        "link": "missing_rollback_link",
        "no-reader": "n1_revocation_enforcement_failed",
        "bad-reader": "n1_revocation_enforcement_failed",
        "allow": "n1_revocation_enforcement_failed",
    }.get(fault, "digest_mismatch")
    assert json.loads(capsys.readouterr().out)["reason_code"] == expected


@mark.parametrize(
    ("file", "old", "new", "reason"),
    [
        ("spec", '"max_version": 6', '"max_version": 4', "incompatible_schema_downgrade"),
        ("spec", '": 8', '": 7', "incompatible_schema_downgrade"),
        ("spec", '"revision_id", ', "", "incompatible_schema_downgrade"),
        ("spec", '["binding_digest"]}', "[]}", "incompatible_schema_downgrade"),
        ("spec", '["binding_digest"],', "[],", "incompatible_schema_downgrade"),
        ("spec", '"binding_digest"]}', '"binding_digest","x"]}', "incompatible_schema_downgrade"),
        ("spec", _N1, "0" * 40, "unknown_n1_compatibility"),
        ("spec", '"signal.db":', '"surprise.db":', "unknown_n1_compatibility"),
        ("spec", '"max_version": 6', '"max_version": true', "unknown_n1_compatibility"),
        ("spec", '"withdrawn_notes", ', "", "unsupported_n1_revocation"),
        ("authority", '"tuesday"', '"monday"', "incompatible_schema_downgrade"),
        ("authority", "true", "false", "authority_incomplete"),
    ],
)
def test_rollback_refusals(
    release: RollbackInputs, file: str, old: str, new: str, reason: str
) -> None:
    path = release.n1_compat_spec if file == "spec" else release.authority
    path.write_text(path.read_text().replace(old, new))
    assert verify_release_rollback(release).reason_code == reason


def test_empty_market_schema(release: RollbackInputs) -> None:
    path = release.stores_dir / "_engine/market.sqlite"
    path.unlink()
    _sql(path, "PRAGMA user_version=2")
    assert verify_release_rollback(release).reason_code == "incompatible_schema_downgrade"


_UNSAFE_ZIP_PATHS = {
    "traversal": ("src/../escape.py",),
    "backslash": ("src\\escape.py",),
    "colon": ("src/a:b.py",),
    "reserved": ("src/COM¹.txt",),
    "illegal": ("src/invalid?.py",),
    "docs": ("docs/guide.txt",),
    "proof": ("src/proof-artifacts/data.json",),
    "environment": ("src/.env.local",),
    "credential": ("src/client.key",),
    "credentials-dir": ("src/private/data.txt",),
    "case": ("src/EXAMPLE.py",),
    "parent-case": ("SRC/other.py",),
    "file-parent": ("src/example.py/other.py",),
}
_SCHEMA_FAULTS = (
    "linked-root",
    "linked-ancestor",
    "hardlink-store",
    "linked-sidecar",
    "capture-identity",
)
_READER_FAULTS = ("observation-pins", "system-exit", "non-mapping")


def _add_unsafe_members(path: Path, fault: str) -> None:
    with ZipFile(path) as archive:
        files = {entry.filename: archive.read(entry) for entry in archive.infolist()}
    manifest = json.loads(files.pop("bundle-manifest.json"))
    for name in _UNSAFE_ZIP_PATHS.get(fault, ("src/special.py",)):
        files[name] = b"inventory test"
    manifest["files"] = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    files["bundle-manifest.json"] = json.dumps(manifest).encode()
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in files.items():
            entry = ZipInfo(name)
            if name == "src/special.py" and fault == "symlink":
                entry.external_attr = S_IFLNK << 16
            compression = ZIP_BZIP2 if name == "src/special.py" and fault == "zip-method" else None
            archive.writestr(entry, data, compress_type=compression)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix(".zip.sha256").write_bytes(f"{digest}  {path.name}\n".encode())


def _link(path: Path, target: Path, *, directory: bool = False) -> None:
    try:
        path.symlink_to(target, target_is_directory=directory)
    except OSError as error:
        if os.name != "nt" or getattr(error, "winerror", None) != 1314:
            raise
        skip("Windows symlink privilege is unavailable")


def _snapshot_fault(
    release: RollbackInputs, fault: str, monkeypatch: MonkeyPatch
) -> RollbackInputs:
    root, authority = release.stores_dir, release.authority
    base = root.parent
    if fault == "linked-root":
        link = base / "link"
        _link(link, root, directory=True)
        return replace(release, stores_dir=link)
    if fault == "linked-ancestor":
        link = base / "link"
        _link(link, base, directory=True)
        return replace(release, stores_dir=link / root.name)
    if fault == "authority-inside":
        inside = root / "authority.json"
        inside.write_bytes(authority.read_bytes())
        return replace(release, authority=inside)
    _modify_snapshot_file(root, authority, fault, monkeypatch)
    return release


def _modify_snapshot_file(
    root: Path, authority: Path, fault: str, monkeypatch: MonkeyPatch
) -> None:
    store = (root / "accounts.db").resolve()
    if fault == "hardlink-store":
        os.link(store, root.parent / "linked.db")
    elif fault == "hardlink-authority":
        os.link(authority, root.parent / "linked.json")
    elif fault == "linked-sidecar":
        _link(store.with_suffix(".db-shm"), store)
    elif fault == "capture-identity":
        original_open = verifier.regular_open
        replacement = store.with_suffix(".replacement")
        replacement.write_bytes(store.read_bytes())

        def swap_then_open(path: Path, options: int) -> int:
            if path == store:
                replacement.replace(store)
            return original_open(path, options)

        monkeypatch.setattr(verifier, "regular_open", swap_then_open)


def _reader_fault(release: RollbackInputs, fault: str) -> Path | None:
    if fault == "observation-pins":
        receipt = release.stores_dir.parent / "receipt.json"
        record = {"restore_generation": 99, "outcomes": dict.fromkeys(_KEYS, "denied")}
        receipt.write_text(json.dumps(record))
        return receipt
    statement = "raise SystemExit(0)" if fault == "system-exit" else "return []"
    reader = f"def probe_revocations(stores, authority):\n    {statement}\n".encode()
    previous = release.previous_zip
    digest = _bundle(previous, _N1, None, reader=reader)
    _bundle(release.candidate_zip, "2" * 40, {"name": previous.name, "sha256": digest})
    return None


@mark.parametrize(
    ("fault", "reason"),
    [
        *((name, "digest_mismatch") for name in (*_UNSAFE_ZIP_PATHS, "symlink", "zip-method")),
        *((name, "incompatible_schema_downgrade") for name in _SCHEMA_FAULTS),
        ("hardlink-authority", "authority_incomplete"),
        ("authority-inside", "authority_incomplete"),
        *((name, "n1_revocation_enforcement_failed") for name in _READER_FAULTS),
    ],
)
def test_rollback_refuses_unsafe_inputs_without_changing_stores(
    release: RollbackInputs, fault: str, reason: str, monkeypatch: MonkeyPatch
) -> None:
    receipt = None
    inputs = release
    if reason == "n1_revocation_enforcement_failed":
        receipt = _reader_fault(release, fault)
    else:

        def forbidden_probe(_scratch: Path, _reader: bytes) -> object:
            fail("Bundled reader executed before input validation finished")

        monkeypatch.setattr(verifier, "_run_isolated_n1_probe", forbidden_probe)
        if reason == "digest_mismatch":
            _add_unsafe_members(release.candidate_zip, fault)
        else:
            inputs = _snapshot_fault(release, fault, monkeypatch)
    root = release.stores_dir
    before = _snapshot_file_bytes(root)
    assert verify_release_rollback(inputs, reader_probe_json=receipt).reason_code == reason
    assert _snapshot_file_bytes(root) == before


def _snapshot_file_bytes(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and not p.is_symlink()}
