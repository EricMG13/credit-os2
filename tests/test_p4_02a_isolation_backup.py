"""Worker environment isolation, sealed projections, and portable edition backups."""

import hashlib
import json
import os
import stat
import tempfile
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_ae8_storage_isolation_backup_answer_key import (
    _SEAL,
    _make_nine,
    _publish_run,
    _rows,
    _Zones,
    _zones,
)

from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs, scheduler
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.library_index import Library
from deploy_workflow.storage_core.protocols import StoreError
from tools import backup_stores


def test_child_environment_filters_keys_and_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    accounts = tmp_path / "account store"
    private = tmp_path / "host store"
    shared = tmp_path / "shared"
    permitted = {
        "LC_TIME": "C",
        "OPENAI_API_KEY": "example",
        "COPILOT_CLI_PATH": "/safe/copilot",
        "CREDIT_OS_PARALLEL_MODULES": "2",
        "CREDIT_OS_BASE_URL": "https://desk.example",
        "CREDIT_OS_SECTOR_RV_REFRESH_CMD": "/safe/refresh --loans",
        "DEPLOY_WORKFLOW_SEC_USER_AGENT": "Credit Desk analyst@example.invalid",
        "TAVILY_API_KEY": "example",
        "CREDIT_OS_SEARCH_API_KEY": "example",
        "CREDIT_OS_SEARCH_PROVIDER": "tavily",
        "CREDIT_OS_TAVILY_SEARCH_DEPTH": "advanced",
        "NODE_EXTRA_CA_CERTS": "/safe/ca.pem",
        "USERNAME": "Analyst",
        "SYSTEMDRIVE": "C:",
        "CREDIT_OS_TEAMS_LINK": "https://desk.example",
        "AZURE_CATALOG": f"{shared.as_uri()}/shared_catalog.db?mode=ro",
    }
    forbidden = {
        "CREDIT_OS_ACCOUNTS_DIR": str(accounts),
        "CREDIT_OS_HOST_PRIVATE_DIR": str(private),
        "CREDIT_OS_PROOF_HANDOFFS": "/safe/handoffs",
        "CREDIT_OS_PROOF_HANDOFF_OVERLAY": str(private / "overlay.json"),
        "FAKE_PLAN": "{}",
        "AE8_DISALLOWED": "arbitrary",
        "USER_AGENT": "legacy",
        "PYTHONPATH": os.pathsep.join(["/safe", str(accounts / "modules")]),
        "SSL_CERT_FILE": f"{private.as_uri()}/cert.pem",
        "GEMINI_CONFIG": "C:\\profiles\\IQ.DB",
        "ANTHROPIC_CONFIG": str(shared / "shared_catalog.db"),
        "AZURE_MULTIPLE": f"shared_catalog.db?mode=rw {permitted['AZURE_CATALOG']}",
    }
    for key, value in (permitted | forbidden).items():
        monkeypatch.setenv(key, value)
    env = runs.child_environment()
    assert {key: env[key] for key in permitted} == permitted
    assert forbidden.keys() & env.keys() == {"PYTHONPATH"}
    assert env["PYTHONPATH"] == str(Path(runs.__file__).resolve().parents[2])
    assert env["PYTHONUTF8"] == "1"
    proof_env = runs.child_environment(
        extra_keys=frozenset({"CREDIT_OS_PROOF_HANDOFFS", "CREDIT_OS_PROOF_HANDOFF_OVERLAY"})
    )
    assert proof_env == env | {"CREDIT_OS_PROOF_HANDOFFS": "/safe/handoffs"}


def test_child_environment_filters_programmatic_host_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    configured = tmp_path / "host-only"
    keys = {
        "REQUESTS_CA_BUNDLE",
        "CREDIT_OS_SECTOR_RV_REFRESH_CMD",
        "DEPLOY_WORKFLOW_SEC_USER_AGENT",
        "TAVILY_API_KEY",
        "NODE_EXTRA_CA_CERTS",
    }
    for key in keys:
        monkeypatch.setenv(key, str(configured / "setting"))
    assert not keys & runs.child_environment(configured).keys()


@pytest.mark.parametrize("folder", [".", "data"])
def test_relative_host_dir_preserves_unrelated_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    tmp_path = tmp_path.resolve()
    monkeypatch.chdir(tmp_path)
    executable_path = str(tmp_path.parent / "bin.data")
    monkeypatch.setenv("PATH", executable_path)
    monkeypatch.setenv("CREDIT_OS_HOST_PRIVATE_DIR", folder)
    monkeypatch.setenv("NODE_EXTRA_CA_CERTS", str(tmp_path / folder / "ca.pem"))
    env = runs.child_environment()
    assert env["PATH"] == executable_path
    assert "NODE_EXTRA_CA_CERTS" not in env


@pytest.fixture
def zones(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Zones]:
    with tempfile.TemporaryDirectory(prefix="p402-") as folder:
        base = Path(folder).resolve()
        if os.name == "nt":
            monkeypatch.setenv("LOCALAPPDATA", str(base))
        yield _make_nine(base / "live")


def _ended_run(zones: _Zones, case_kind: str) -> Library:
    digest = _publish_run(zones, withheld=None)
    files = zones.files()
    with closing(library_store.open_db(files["library.db"].parent)) as db:
        row = library_store.get_run_row(db, "run-1")
        assert row is not None
        row["case_kind"] = case_kind
        library_store.upsert_runs_atomic(
            db,
            upserts=[library_store.RunWrite(row, {"run": {"folder": "run-1"}})],
            remove_folders=[],
            meta_updates={},
        )
    relative = "deliveries/edition"
    delivered = zones.run_dir() / relative
    delivered.mkdir(parents=True)
    (delivered / "delivery.json").write_text(json.dumps(_SEAL), encoding="utf-8")
    handoff = (
        "### Chart data: leverage\n\n"
        "| Period | Total debt / EBITDA | Net debt / EBITDA | "
        "Reporting unit | Basis and limitation |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| FY2025 | 5.20 | Not supplied | x | Annual figures |\n"
    ).encode()
    (delivered / "CP-1.md").write_bytes(handoff)
    return Library(
        runs=[{"id": "run-1"}],
        deliveries={
            "run-1": {
                "manifest_sha256": digest,
                "folder": relative,
                "files": {"CP-1.md": hashlib.sha256(handoff).hexdigest()},
            }
        },
    )


@pytest.mark.parametrize(
    ("mode", "metric_error"),
    [
        ("public", None),
        ("private", None),
        ("unconfigured", None),
        ("bad_seal", None),
        ("bad_handoff", None),
        ("metric_error", StoreError),
        ("metric_error", KeyError),
        ("metric_error", TypeError),
    ],
)
def test_reap_projects_only_verified_runs(
    zones: _Zones,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
    metric_error: type[Exception] | None,
) -> None:
    library = _ended_run(zones, "private" if mode == "private" else "public")
    if mode == "bad_seal":
        digest = library.deliveries["run-1"]["manifest_sha256"]
        (zones.run_dir() / f"delivery-{digest}.json").write_text("{}", encoding="utf-8")
    if mode == "bad_handoff":
        (zones.run_dir() / "deliveries/edition/CP-1.md").write_text("changed", encoding="utf-8")

    def invalid_metric(*_args: object, **_kwargs: object) -> None:
        assert metric_error is not None
        raise metric_error("metric storage unavailable")

    if metric_error is not None:
        monkeypatch.setattr(scheduler.analytics_proj, "record_metric_event", invalid_metric)
    record = runs.Record(
        "run-1",
        "lite_credit_assessment",
        "Issuer",
        "running",
        "2026-12-23T10:00:00Z",
        issuer_id="issuer",
        pid=1,
        started_at="2026-12-23T10:00:00Z",
    )
    service = scheduler.Scheduler(
        scheduler.Settings(
            zones.root,
            publish_on_start=False,
            host_private_dir=zones.private_dir,
            shared_catalog_dir=None if mode == "unconfigured" else zones.shared_dir,
        ),
        now=lambda: datetime(2026, 12, 23, 10, 2, tzinfo=UTC),
    )
    with closing(service):
        service._put(record)
        monkeypatch.setattr(service, "_rebuild", lambda: library)
        monkeypatch.setattr(service, "_exit_of", lambda _record: (True, 0))
        service._reap()
        service._reap()
    assert runs.load_all(Layout(zones.root))[0].status == "finished"

    files = zones.files()
    column_list = "module, metric_key, period, value_exact, unit, source_locator"
    public = _rows(files["shared_catalog.db"], f"SELECT {column_list} FROM public_lib_facts")
    private = _rows(files["host_private.db"], f"SELECT {column_list} FROM private_lib_facts")
    metric = ("CP-1", "leverage", "FY2025", "5.20", "x", "deliveries/edition/CP-1.md#L5")
    assert public == ([metric] if mode in {"public", "metric_error"} else [])
    assert private == ([metric] if mode == "private" else [])
    events = _rows(
        files["host_private.db"], "SELECT event_kind, status, duration_ms FROM adm_metrics_proj"
    )
    assert events == ([("run", "finished", 120_000)] if mode in {"public", "private"} else [])
    warned = mode in {"bad_seal", "bad_handoff", "metric_error"}
    assert ("projection failed" in caplog.text) == warned


def test_editions_round_trip_and_legacy_restore(zones: _Zones) -> None:
    edition = zones.private_dir / "editions" / "edition.html"
    edition.parent.mkdir(mode=0o700)
    edition.write_bytes(b"<!doctype html><p>Published Snapshot</p>")
    edition.with_suffix(".tmp").write_text("draft", encoding="utf-8")
    root = zones.root.parent.parent
    destination = root / "backup"
    manifest = backup_stores.backup(zones.files(), destination)
    data = edition.read_bytes()
    assert manifest["stores"].keys() == zones.files().keys()
    assert manifest["editions"] == [
        {
            "file": "editions/edition.html",
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
        }
    ]
    drill = _zones(root / "drill")
    backup_stores.restore(destination, drill.files())
    restored = drill.private_dir / "editions" / "edition.html"
    assert restored.read_bytes() == data
    assert list(restored.parent.iterdir()) == [restored]
    if os.name == "posix":
        assert stat.S_IMODE(restored.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(restored.stat().st_mode) == 0o600

    manifest.pop("editions")
    (destination / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    legacy = _zones(root / "legacy")
    backup_stores.restore(destination, legacy.files())
    assert not (legacy.private_dir / "editions").exists()


@pytest.mark.parametrize(
    "tamper", ["bytes", "size", "../edition.html", "sub\\edition.html", "a:stream.html", ".html"]
)
def test_restore_refuses_altered_editions_before_installation(zones: _Zones, tamper: str) -> None:
    edition = zones.private_dir / "editions" / "edition.html"
    edition.parent.mkdir(mode=0o700)
    edition.write_bytes(b"original")
    root = zones.root.parent.parent
    destination = root / "backup"
    manifest = backup_stores.backup(zones.files(), destination)
    entry = manifest["editions"][0]
    if tamper == "bytes":
        (destination / entry["file"]).write_bytes(b"modified")  # same size, different digest
    elif tamper == "size":
        entry["bytes"] += 1
    else:
        entry["file"] = f"editions/{tamper}"
    (destination / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    drill = _zones(root / "drill")
    error = None if tamper in {"bytes", "size"} else "Invalid edition filename"
    with pytest.raises(StoreError, match=error):
        backup_stores.restore(destination, drill.files())
    assert not any(path.exists() for path in drill.files().values())
    assert not (drill.private_dir / "editions").exists()
