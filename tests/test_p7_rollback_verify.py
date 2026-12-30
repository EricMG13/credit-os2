"""Offline P7B-07 checks against production stores and independent expected outcomes."""

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pytest import CaptureFixture, MonkeyPatch, fixture, mark
from test_ae8_storage_isolation_backup_answer_key import _make_nine
from test_iq_70a_ops_health import _sql

from deploy_workflow.inbox.layout import Layout
from react_frontend import _open_iq, market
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
_READER = b"""import json
import sqlite3
from contextlib import closing

def probe_revocations(stores_dir, authority):
    outcomes = {}
    for field, name, fields, sql in (
        ("revoked_grants", "host_private.db", ("actor_id", "issuer_id"),
         "SELECT 1 FROM deal_entitlements WHERE user_id=? AND issuer_id=?"),
        ("withdrawn_notes", "iq.db", (),
         "SELECT 1 FROM research_notes WHERE idea_id=? AND status!='withdrawn' "
         "AND idea_id NOT IN (SELECT note_id FROM pub_withdrawals)"),
        ("revoked_desk_memberships", "host_private.db", ("actor_id", "desk_id"),
         "SELECT 1 FROM desk_roster WHERE account_id=? AND desk_id=? AND status='active'"),
    ):
        with closing(sqlite3.connect((stores_dir / name).as_uri() + "?mode=ro", uri=True)) as db:
            for entry in authority[field]:
                values = tuple(entry[key] for key in fields) if fields else (str(entry),)
                payload = values if fields else values[0]
                key = field + ":" + json.dumps(payload, separators=(",", ":"))
                outcomes[key] = "allowed" if db.execute(sql, values).fetchone() else "denied"
    return outcomes
"""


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
    zones = _make_nine(tmp_path)
    market.Desk(zones.root)._connect().close()
    assert _open_iq(zones.accounts_dir, Layout(zones.root), None)[1] is not None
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
    digest = _bundle(previous, _N1, None, reader=_READER)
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


@mark.parametrize(
    "fault", ["outer", "inner", "link", "rollback-array", "prior", "size", "no-reader", "allow"]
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
    if fault == "allow":
        sql = "INSERT INTO deal_entitlements VALUES ('issuer',7,'private_read',NULL,'')"
        _sql(release.stores_dir / "host_private.db", sql)
    link = {"name": previous.name, "sha256": hashlib.sha256(previous.read_bytes()).hexdigest()}
    _bundle(release.candidate_zip, "2" * 40, None if fault == "link" else link, fault=fault)
    assert main() == 1
    expected = {
        "link": "missing_rollback_link",
        "no-reader": "n1_revocation_enforcement_failed",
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
