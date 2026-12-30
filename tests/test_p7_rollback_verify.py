"""Offline P7B-07 answer key using independently specified bundle and store fixtures."""

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from deploy_workflow.storage_core.external_authority import Authority
from tools.verify_release_rollback import RollbackInputs, main, verify_release_rollback

_N1 = "1" * 40
_COLUMNS = "origin_state,origin_cause,revision_id,restore_generation,pending_marker,create_result"
_TABLES = ["screen_app_refs", "baselines", "notifications", "market_cut_over", "market_matched"]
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


def _bundle(path: Path, commit: str, link: object, *, fault: str = "") -> str:
    rollback = json.dumps({"source_commit": commit, "previous_bundle": link}).encode()
    files = {
        "SOURCE-COMMIT.txt": f"{commit}\n".encode(),
        "rollback.json": b"[]" if fault == "rollback-array" else rollback,
        "src/example.py": b"value = 1\n",
    }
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


@pytest.fixture
def release(tmp_path: Path) -> RollbackInputs:
    root = tmp_path / "stores"
    (root / "_engine").mkdir(parents=True)
    stores: dict[str, dict[str, object]] = {}
    for name, version, meta in (
        ("accounts.db", 4, "meta"),
        ("iq.db", 2, "meta"),
        ("host_private.db", 6, "schema_meta"),
        ("library.db", 1, "meta"),
        ("_engine/market.sqlite", 2, ""),
        ("signal.db", 15, "meta"),
        ("shared_catalog.db", 1, "schema_meta"),
    ):
        with closing(sqlite3.connect(root / name)) as db, db:
            if meta != "meta":
                db.execute(f"PRAGMA user_version = {version}")
            if meta:
                db.execute(f"CREATE TABLE {meta}(key TEXT PRIMARY KEY, value TEXT)")
                db.execute(f"INSERT INTO {meta} VALUES ('schema_version', ?)", (str(version),))
        stores[name] = {"max_version": version}
    with closing(sqlite3.connect(root / "host_private.db")) as db, db:
        db.execute("CREATE TABLE host_restore_state(singleton, generation, authority_revision)")
        db.execute("INSERT INTO host_restore_state VALUES (1, 2, 'tuesday')")
        db.execute("CREATE TABLE visible(item TEXT PRIMARY KEY)")
    with closing(sqlite3.connect(root / "iq.db")) as db, db:
        db.executemany(
            "INSERT INTO meta VALUES (?, ?)",
            ((f"{key}_schema_version", version) for key, version in _FAMILIES.items()),
        )
    stores["iq.db"].update(journal_mode="delete", families=_FAMILIES)
    for table in ("watchlists", "screens"):
        tables = [table, "save_operations", *(_TABLES if table == "screens" else [])]
        with closing(sqlite3.connect(root / f"{table}.db")) as db, db:
            db.execute(f"CREATE TABLE {table}({_COLUMNS})")
            db.execute("CREATE TABLE save_operations(binding_digest)")
            for extra in tables[2:]:
                db.execute(f"CREATE TABLE {extra}(id)")
        stores[f"{table}.db"] = {"required_columns": _COLUMNS.split(","), "required_tables": tables}
    spec, authority = tmp_path / "compat.json", tmp_path / "authority.json"
    fields = [key.split(":", 1)[0] for key in _KEYS]
    spec_data = {"source_commit": _N1, "stores": stores, "supported_r6_fields": fields}
    spec.write_text(json.dumps(spec_data))
    authority_data = {"authority_revision": "tuesday", "restore_generation": 2} | {
        "dated_at": "2025-12-02T00:00:00Z",
        "reconciliation_complete": True,
        "revoked_grants": [{"actor_id": 7, "issuer_id": "issuer"}],
        "withdrawn_notes": [42],
        "revoked_desk_memberships": [{"actor_id": 7, "desk_id": "desk"}],
    }
    authority.write_text(json.dumps(authority_data))
    previous, candidate = tmp_path / "old.zip", tmp_path / "new.zip"
    digest = _bundle(previous, _N1, None)
    _bundle(candidate, "2" * 40, {"name": previous.name, "sha256": digest})
    return RollbackInputs(candidate, previous, root, spec, authority)


def _probe(scratch: Path, authority: Authority) -> dict[str, str]:
    assert authority.revision == "tuesday"
    with closing(sqlite3.connect(scratch / "host_private.db")) as db, db:
        visible = {row[0] for row in db.execute("SELECT item FROM visible")}
        db.execute("INSERT INTO visible VALUES ('scratch only')")
    return {key: "allowed" if key in visible else "denied" for key in _KEYS}


def test_probe_json(release: RollbackInputs, monkeypatch: pytest.MonkeyPatch) -> None:
    host = release.stores_dir / "host_private.db"
    before = host.read_bytes()
    assert verify_release_rollback(release, reader_probe=_probe).passed
    assert host.read_bytes() == before

    def digest(pairs: list[tuple[str, str]]) -> str:
        return hashlib.sha256(json.dumps(sorted(pairs), separators=(",", ":")).encode()).hexdigest()

    stores = json.loads(release.n1_compat_spec.read_bytes())["stores"]
    pairs = [
        (name, digest([("", hashlib.sha256((release.stores_dir / name).read_bytes()).hexdigest())]))
        for name in stores
    ]
    record = {"source_commit": _N1, "restore_generation": 2, "authority_revision": "tuesday"} | {
        "stores_sha256": digest(pairs),
        "authority_sha256": hashlib.sha256(release.authority.read_bytes()).hexdigest(),
        "outcomes": dict.fromkeys(_KEYS, "denied"),
    }
    receipt = release.authority.with_name("observations.json")
    receipt.write_text(json.dumps(record))
    argv = ["verify_release_rollback.py", "--json", "--reader-probe-json", str(receipt)]
    for flag, path in vars(release).items():
        argv.extend([f"--{flag.replace('_', '-')}", str(path)])
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    receipt.write_text(json.dumps(record | {"outcomes": dict.fromkeys(_KEYS[1:], "denied")}))
    assert main() == 1
    receipt.write_text(json.dumps(record))
    with closing(sqlite3.connect(host)) as db, db:
        db.execute("INSERT INTO visible VALUES ('changed since observation')")
    assert main() == 1
    result = verify_release_rollback(release, reader_probe_json=receipt)
    assert result.reason_code == "n1_revocation_enforcement_failed"


def test_oversized_bundle_member(release: RollbackInputs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tools.verify_release_rollback._MEMBER_LIMIT", 9, raising=False)
    assert verify_release_rollback(release, reader_probe=_probe).reason_code == "digest_mismatch"


@pytest.mark.parametrize("fault", ["outer", "inner", "link", "rollback-array"])
def test_bundle_refusals(release: RollbackInputs, fault: str) -> None:
    previous = release.previous_zip
    link = {"name": previous.name, "sha256": hashlib.sha256(previous.read_bytes()).hexdigest()}
    _bundle(release.candidate_zip, "2" * 40, None if fault == "link" else link, fault=fault)
    result = verify_release_rollback(release, reader_probe=_probe)
    assert not result.passed
    assert result.reason_code == ("missing_rollback_link" if fault == "link" else "digest_mismatch")


@pytest.mark.parametrize(
    ("file", "old", "new", "reason"),
    [
        ("spec", '"max_version": 6', '"max_version": 4', "incompatible_schema_downgrade"),
        ("spec", '": 8', '": 7', "incompatible_schema_downgrade"),
        ("spec", '"revision_id", ', "", "incompatible_schema_downgrade"),
        ("spec", _N1, "0" * 40, "unknown_n1_compatibility"),
        ("spec", '"signal.db":', '"surprise.db":', "unknown_n1_compatibility"),
        ("spec", '"max_version": 6', '"max_version": true', "unknown_n1_compatibility"),
        ("spec", '"withdrawn_notes", ', "", "unsupported_n1_revocation"),
        ("authority", '"tuesday"', '"monday"', "authority_incomplete"),
        ("authority", "true", "false", "authority_incomplete"),
    ],
)
def test_rollback_refusals(
    release: RollbackInputs, file: str, old: str, new: str, reason: str
) -> None:
    path = release.n1_compat_spec if file == "spec" else release.authority
    path.write_text(path.read_text().replace(old, new))
    assert verify_release_rollback(release, reader_probe=_probe).reason_code == reason


@pytest.mark.parametrize("key", _KEYS)
def test_reader_allows_a_revocation(release: RollbackInputs, key: str) -> None:
    with closing(sqlite3.connect(release.stores_dir / "host_private.db")) as db, db:
        db.execute("INSERT INTO visible VALUES (?)", (key,))
    result = verify_release_rollback(release, reader_probe=_probe)
    assert result.reason_code == "n1_revocation_enforcement_failed"
