"""HTTP/SQLite coverage for the frozen 30D checkpoint and transfer examples."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import AbstractContextManager, closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from library_fixtures import make_run, put, rewrite_completion, rewrite_manifest
from test_ae4_snapshot_entitlements_csp_answer_key import DRAFT, _Client, _people
from web_serving import serving, short_root, write_web_folder

from deploy_workflow import library_index
from deploy_workflow.accounts import entitlements, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import scenario_transfers
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.scenarios_schema import has_scenario_tables
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.publications import DealEntitlementDto, DelivRevisionDto
from proof import iq_seed
from react_frontend import deliverables

RUN = "synthetic-ae7"
ISSUER = "fx-10"
PREFIX = "/connected/iq/scenarios"
CHECKPOINTS = PREFIX + "/checkpoints"
CONTEXT = PREFIX + "/context?run_folder=" + RUN
SNAPSHOTS = "/connected/deliverables/snapshot"
INPUT_FILE = "dated_liquidity_inputs.json"
ANNUAL = {"cash_tax": "33", "working_capital": "-11", "annualComparison": [{"exact": "33"}]}
DRIVERS = [{"driver": "Revenue growth", "amount": "1", "unit": "percentage points"}]
CAPEX = [
    {"date": "2027-06-30", "amount": "10", "unit": "USD millions"},
    {"date": "2027-09-01", "amount": "10", "unit": "USD millions"},
]
SCHEDULE = {
    "currency": "USD",
    "unit": "millions",
    "opening_cash": "120",
    "revolver_available": "50",
    "revolver_rate": "0.06",
    "minimum_cash": "30",
    "quarterly_fcf": [
        {"date": "2027-03-31", "amount": "15"},
        {"date": "2027-06-30", "amount": "10"},
        {"date": "2027-09-30", "amount": "5"},
    ],
    "maturities": [{"date": "2027-09-15", "label": "Maturity", "amount": "150"}],
    "dated_capex": [],
    "undated_receipts": [],
}


def _pin(run_dir: Path, schedule: dict | None, *, edition: int, inline: bool = False) -> str:
    (folder,) = (run_dir / "deliveries").iterdir()
    receipt = folder / "delivery.json"
    files = json.loads(receipt.read_text())["files"]
    if schedule is None and INPUT_FILE in files:
        (folder / INPUT_FILE).unlink()
        del files[INPUT_FILE]
    if schedule is not None:
        files[INPUT_FILE] = put(folder / INPUT_FILE, json.dumps(schedule).encode())
    digest = put(receipt, json.dumps({"files": files}).encode())

    def manifest_changes(manifest: dict) -> None:
        manifest["run"]["edition"] = edition
        if inline:
            manifest["datedLiquidityInput"] = SCHEDULE

    rewrite_manifest(run_dir, manifest_changes)

    def completion_changes(completion: dict) -> None:
        completion.pop("report_sha256", None)
        completion["delivery_sha256"] = digest

    rewrite_completion(run_dir, completion_changes)
    return digest


@dataclass(frozen=True)
class _World:
    layout: Layout
    accounts: Path
    host: Path
    owner: _Client
    outsider: _Client
    draft: DelivRevisionDto
    authority: Path

    @property
    def run_dir(self) -> Path:
        return self.layout.runs / RUN

    def form(self, **changes: object) -> dict:
        return {
            "operation_id": "save-checkpoint",
            "run_folder": RUN,
            "run_digest": self.draft.run_digest,
            "edition": 1,
            "title": "Capex stress",
            "driver_deltas": [],
            "dated_capex": CAPEX,
            "tax_wc_mode": "separate",
            "outputs": ANNUAL,
        } | changes

    def context(self) -> dict:
        return _reply(self.owner, "GET", CONTEXT, 200)

    def save(self, **changes: object) -> dict:
        return _reply(self.owner, "POST", CHECKPOINTS, 201, self.form(**changes))

    def transfer(self, checkpoint: dict, status: int, **changes: object) -> dict:
        data = {
            "operation_id": "transfer-checkpoint",
            "source_snapshot_revision_id": self.draft.id,
            "expected_snapshot_version": 3,
        } | changes
        return _reply(self.owner, "POST", _path(checkpoint) + "/transfer", status, data)

    def versions(self) -> list[int]:
        with closing(open_host_private(self.host, read_only=True)) as db:
            return [row[0] for row in db.execute("SELECT version FROM deliv_revisions ORDER BY 1")]

    def counts(self) -> tuple[int, int]:
        with ChatStore(self.accounts).read() as db:
            assert has_scenario_tables(db)
            return (
                db.execute("SELECT count(*) FROM scenario_checkpoints").fetchone()[0],
                db.execute("SELECT count(*) FROM scenario_transfers").fetchone()[0],
            )


def _reply(client: _Client, method: str, path: str, status: int, body: object = None) -> dict:
    actual, text, _ = client.send(method, path, body)
    assert actual == status, text
    return json.loads(text)


def _path(checkpoint: dict) -> str:
    return f"{CHECKPOINTS}/{checkpoint['id']}"


def _revoke(authority: Path, *, actor: int | None = None) -> None:
    revoked = [] if actor is None else [{"actor_id": actor, "issuer_id": ISSUER}]
    document = {
        "authority_revision": "fx-10",
        "restore_generation": 0,
        "dated_at": "2026-01-01T00:00:00+00:00",
        "revoked_grants": revoked,
    }
    authority.write_text(json.dumps(document), encoding="utf-8")


def _draft(host: Path, digest: str, owner: int, writer: int) -> DelivRevisionDto:
    draft = replace(
        DRAFT,
        id=None,
        issuer_id=ISSUER,
        run_folder=RUN,
        run_digest=digest,
        owner_id=owner,
    )
    with closing(open_host_private(host)) as db, store.write_transaction(db):
        for version in range(3):
            draft = entitlements.save_draft(
                db,
                draft,
                base_version=version,
                analyst_state_json='{"thesis":"Original"}',
            )
        entitlements.grant_entitlement(
            db,
            DealEntitlementDto(ISSUER, writer, "private_write", owner, draft.created_at),
        )
    return draft


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_World]:
    web = write_web_folder(tmp_path / "web")
    accounts, host = tmp_path / "accounts", tmp_path / "host"
    authority = tmp_path / "authority.json"
    _revoke(authority)
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    seed = iq_seed._Run(RUN, ISSUER, "FX-10 synthetic issuer")
    monkeypatch.setitem(iq_seed._SCENARIOS, "30d-fx-10", (seed,))
    with contextmanager(short_root)() as root:
        layout = Layout(root)
        run_dir = make_run(layout.engine, RUN, issuer_id=ISSUER, pathway="credit_snapshot")
        digest = _pin(run_dir, SCHEDULE, edition=1)
        iq_seed.publish(layout, "30d-fx-10")
        with serving(root, web, sign_in=True, accounts_dir=accounts, host_private_dir=host) as srv:
            people = _people(accounts)
            owner, outsider = _Client(srv, people["owner"][1]), _Client(srv, people["outsider"][1])
            draft = _draft(host, digest, people["owner"][0].id, people["writer"][0].id)
            owner.load(draft.id)
            status, _, headers = outsider.send("GET", SNAPSHOTS)
            assert status == 200
            outsider.csrf = headers["x-csrf-token"]
            yield _World(layout, accounts, host, owner, outsider, draft, authority)


def test_iq_30d_receipt_listed_context_and_checkpoint_isolation(world: _World) -> None:
    """EX-K4-09/10/12/13/15/16/22, server portion."""
    context = world.context()
    assert context["datedLiquidityInput"] == SCHEDULE
    baseline = {"runFolder": RUN, "edition": 1, "runDigest": world.draft.run_digest}
    assert context["baseline"] == baseline
    source = {"id": world.draft.id, "version": 3, "runDigest": world.draft.run_digest}
    assert context["writableSnapshot"] == source
    assert context["checkpoints"] == []
    assert _reply(world.outsider, "GET", CONTEXT, 200)["writableSnapshot"] is None

    checkpoint = world.save()
    assert checkpoint["revision"] == 1 and checkpoint["baseline"] == baseline
    assert checkpoint["assumptions"]["dated_capex"] == CAPEX
    assert checkpoint["outputs"]["cash_tax"] == "33"
    assert checkpoint["outputs"]["working_capital"] == "-11"
    assert world.save() == checkpoint
    for edits in (
        {"dated_capex": CAPEX[:1]},
        {"driver_deltas": DRIVERS},
        {"outputs": ANNUAL | {"cash_tax": "34"}},
    ):
        assert _reply(world.owner, "POST", CHECKPOINTS, 409, world.form(**edits)) == {
            "error": "operation_conflict"
        }
    assert world.counts() == (1, 0)
    reset = world.save(operation_id="reset-copy", dated_capex=[])
    assert reset["assumptions"]["dated_capex"] == []
    assert all(row["difference"] == "0.0000" for row in reset["outputs"]["datedCashComparison"])
    assert _reply(world.owner, "GET", _path(checkpoint), 200) == checkpoint | {"transfers": []}
    listed = _reply(world.owner, "GET", f"{CHECKPOINTS}?issuer_id={ISSUER}", 200)
    assert len(listed["checkpoints"]) == 2


def test_iq_30d_legacy_combined_tax_keeps_one_value(world: _World) -> None:
    """EX-K4-11."""
    checkpoint = world.save(tax_wc_mode="combined", outputs={"tax_wc": "22"})
    outputs = checkpoint["outputs"]
    assert outputs["tax_wc"] == "22"
    assert outputs["taxWcDisclosure"] == "Cash taxes and working capital, combined"
    assert "cash_tax" not in outputs and "working_capital" not in outputs
    mixed = world.form(
        operation_id="mixed",
        tax_wc_mode="combined",
        outputs={"tax_wc": "22", "cash_tax": "33", "working_capital": "-11"},
    )
    assert _reply(world.owner, "POST", CHECKPOINTS, 400, mixed)["error"] == "invalid_tax_wc"


@pytest.mark.parametrize(
    ("changes", "name"),
    [
        ({"driver_deltas": [{"driver": "Revenue growth", "amount": "1"}]}, "Revenue growth"),
        ({"dated_capex": [{"date": "2027-06-30", "amount": "10", "unit": " "}]}, "dated capex 1"),
    ],
)
def test_iq_30d_missing_assumption_unit_is_named(world: _World, changes: dict, name: str) -> None:
    """EX-K4-18."""
    assert _reply(world.owner, "POST", CHECKPOINTS, 400, world.form(**changes)) == {
        "error": "missing_unit",
        "message": f"Missing unit for {name}.",
        "driver": name,
    }
    assert world.counts() == (0, 0)


def _committed(world: _World, checkpoint: dict, transfer: dict, digest: str) -> dict:
    assert transfer["status"] == "transferred"
    key = transfer["committedSnapshotRevisionId"]
    assert str(key) != str(world.draft.id)
    assert transfer["committedSnapshotVersion"] == 4
    saved = world.owner.load(key)
    receipt = saved["analyst_state"]["scenarioTransfer"]
    assert saved["run_digest"] == digest and saved["version"] == 4
    assert saved["analyst_state"]["thesis"] == "Original"
    assert receipt == transfer["receipt"]
    assert receipt["checkpointId"] == checkpoint["id"] and receipt["checkpointRevision"] == 1
    assert receipt["assumptions"]["dated_capex"] == CAPEX
    assert receipt["baseline"]["runDigest"] == digest
    return receipt


def test_iq_30d_transfer_readback_uses_returned_snapshot_id(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """EX-K4-19/20/23/24."""
    checkpoint = world.save()
    write, transaction = ChatStore.write, store.write_transaction
    host: sqlite3.Connection | None = None

    def host_write(db: sqlite3.Connection) -> AbstractContextManager[None]:
        nonlocal host
        host = db
        return transaction(db)

    def iq_write(iq: ChatStore) -> AbstractContextManager[sqlite3.Connection]:
        assert host is None or not host.in_transaction
        return write(iq)

    with monkeypatch.context() as probe:
        probe.setattr(store, "write_transaction", host_write)
        probe.setattr(ChatStore, "write", iq_write)
        transfer = world.transfer(checkpoint, 200)
    receipt = _committed(world, checkpoint, transfer, world.draft.run_digest)
    assert receipt["baseline"] == checkpoint["baseline"]
    minimum = receipt["datedMinimum"]
    assert minimum["eventDate"] == "2027-09-15"
    assert minimum["cashBeforeDraw"] == "-25.0000"
    assert minimum["availableLiquidity"] == "-5.0000"
    with closing(open_host_private(world.host, read_only=True)) as db:
        revision = entitlements.get_revision(db, str(transfer["committedSnapshotRevisionId"]))
        assert revision is not None and revision.supersedes_id == world.draft.id
    assert world.versions() == [1, 2, 3, 4]


def _interrupt(*_args: object, **_kwargs: object) -> None:
    raise sqlite3.OperationalError("simulated lost response")


def test_iq_30d_precommit_rollback_is_checkpoint_only_and_group_retry_is_idempotent(
    world: _World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EX-R2-01/02, including reload before retry."""
    checkpoint = world.save()
    original = entitlements.save_draft

    def interrupted(*args: object, **kwargs: object) -> None:
        original(*args, **kwargs)
        _interrupt()

    with monkeypatch.context() as failure:
        failure.setattr(entitlements, "save_draft", interrupted)
        world.transfer(checkpoint, 503)
    assert world.versions() == [1, 2, 3]
    (pending,) = _reply(world.owner, "GET", _path(checkpoint), 200)["transfers"]
    assert pending["status"] == "checkpoint_only"
    assert "committedSnapshotRevisionId" not in pending
    transfer = world.transfer(checkpoint, 200)
    assert world.transfer(checkpoint, 200) == transfer
    _committed(world, checkpoint, transfer, world.draft.run_digest)
    assert world.counts() == (1, 1) and world.versions() == [1, 2, 3, 4]


@pytest.mark.parametrize("recover_via", ["detail", "context", "retry"])
def test_iq_30d_postcommit_recovery_records_v4_without_v5(
    world: _World,
    monkeypatch: pytest.MonkeyPatch,
    recover_via: str,
) -> None:
    """EX-K4-21. Kill the confirmation after the host transaction has committed."""
    checkpoint = world.save()
    with monkeypatch.context() as failure:
        failure.setattr(scenario_transfers, "_record_confirmation", _interrupt)
        world.transfer(checkpoint, 503)
    assert world.versions() == [1, 2, 3, 4]
    with ChatStore(world.accounts).read() as db:
        row = db.execute("SELECT status, committed_snapshot_revision_id FROM scenario_transfers")
        assert tuple(row.fetchone()) == ("checkpoint_only", None)

    if recover_via == "context":
        (transfer,) = world.context()["checkpoints"][0]["transfers"]
    elif recover_via == "detail":
        (transfer,) = _reply(world.owner, "GET", _path(checkpoint), 200)["transfers"]
    else:
        transfer = world.transfer(checkpoint, 200)
    _committed(world, checkpoint, transfer, world.draft.run_digest)
    assert world.counts() == (1, 1) and world.versions() == [1, 2, 3, 4]
    with ChatStore(world.accounts).read() as db:
        row = db.execute("SELECT status, committed_snapshot_version FROM scenario_transfers")
        assert tuple(row.fetchone()) == ("transferred", 4)


def test_iq_30d_unrelated_snapshot_write_requires_manual_reconciliation(
    world: _World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EX-R2-03/04/05."""
    checkpoint = world.save()
    with monkeypatch.context() as failure:
        failure.setattr(entitlements, "save_draft", _interrupt)
        world.transfer(checkpoint, 503)
    with closing(open_host_private(world.host)) as db, store.write_transaction(db):
        changed = entitlements.save_draft(
            db,
            world.draft,
            base_version=3,
            analyst_state_json='{"thesis":"Concurrent edit"}',
        )
    assert world.transfer(checkpoint, 409) == {
        "error": "version_conflict",
        "manualReconciliationRequired": True,
    }
    assert world.owner.load(changed.id)["analyst_state"] == {"thesis": "Concurrent edit"}
    detail = _reply(world.owner, "GET", _path(checkpoint), 200)
    assert detail.pop("transfers")[0]["status"] == "checkpoint_only"
    assert detail == checkpoint and world.versions() == [1, 2, 3, 4]


@pytest.mark.parametrize("crash", [False, True])
@pytest.mark.parametrize("inaccessible", ["revision", "source", "missing_store", "corrupt_store"])
def test_iq_30d_inaccessible_snapshot_status(
    world: _World, monkeypatch: pytest.MonkeyPatch, crash: bool, inaccessible: str
) -> None:
    checkpoint = world.save()
    with monkeypatch.context() as failure:
        if crash:
            failure.setattr(scenario_transfers, "_record_confirmation", _interrupt)
        world.transfer(checkpoint, 503 if crash else 200)
    assert world.versions() == [1, 2, 3, 4]
    host_file = world.host / HOST_PRIVATE_FILE
    if inaccessible.endswith("store"):
        host_file.rename(world.host / "offline.db")
        if inaccessible == "corrupt_store":
            host_file.write_text("unreadable")
    else:
        version = 3 if inaccessible == "source" else 4
        with closing(open_host_private(world.host)) as db, store.write_transaction(db):
            sql = "UPDATE deliv_revisions SET state = 'withdrawn' WHERE version = ?"
            db.execute(sql, (version,))
    (record,) = _reply(world.owner, "GET", _path(checkpoint), 200)["transfers"]
    if inaccessible == "source" and not crash:
        assert record["status"] == "transferred"
        return
    assert record["status"] == ("unconfirmed" if crash else "unavailable")
    assert record.keys() == {"operationId", "checkpointId", "status"}
    assert world.context()["checkpoints"][0]["transfers"] == [record]
    assert world.transfer(checkpoint, 200) == record


def test_iq_30d_reverted_admission_rejects_previously_accepted_digest(world: _World) -> None:
    checkpoint = world.save()
    digest = _pin(world.run_dir, SCHEDULE | {"opening_cash": "123"}, edition=2)
    assert world.transfer(checkpoint, 409)["currentBaseline"]["runDigest"] == digest
    assert _pin(world.run_dir, SCHEDULE, edition=1) == world.draft.run_digest
    for acceptance in (
        {"accepted_rebase_edition": 2},
        {"accepted_rebase_digest": digest},
        {"accepted_rebase_edition": 2, "accepted_rebase_digest": digest},
    ):
        refusal = world.transfer(checkpoint, 409, **acceptance)
        assert refusal["error"] == "baseline_changed"
        assert refusal["currentBaseline"] == checkpoint["baseline"]
    assert world.versions() == [1, 2, 3]


def test_iq_30d_fresh_checkpoint_requires_acceptance_for_stale_snapshot(world: _World) -> None:
    digest = _pin(world.run_dir, SCHEDULE | {"opening_cash": "123"}, edition=2)
    checkpoint = world.save(edition=2, run_digest=digest)
    refusal = world.transfer(checkpoint, 409)
    assert refusal["error"] == "baseline_changed"
    assert refusal["checkpointBaseline"] == refusal["currentBaseline"] == checkpoint["baseline"]
    assert world.versions() == [1, 2, 3]
    accepted = {"accepted_rebase_edition": 2, "accepted_rebase_digest": digest}
    transfer = world.transfer(checkpoint, 200, **accepted)
    assert _committed(world, checkpoint, transfer, digest)["outputs"] == checkpoint["outputs"]


@pytest.mark.parametrize(("edition", "drivers"), [(1, []), (2, []), (2, DRIVERS)])
def test_iq_30d_live_rebase_blocks_annual_edits_or_seals_dated_comparison(
    world: _World, edition: int, drivers: list[dict[str, str]]
) -> None:
    """EX-K4-17 also detects a digest replacement without an edition change."""
    checkpoint = world.save(driver_deltas=drivers)
    digest = _pin(world.run_dir, SCHEDULE | {"opening_cash": "123"}, edition=edition)
    assert digest != world.draft.run_digest
    context = world.context()
    assert context["writableSnapshot"]["runDigest"] == world.draft.run_digest
    assert context["baseline"]["runDigest"] == digest
    refusal = world.transfer(checkpoint, 409, accepted_rebase_edition=edition)
    assert refusal["error"] == "baseline_changed"
    assert refusal["checkpointBaseline"] == checkpoint["baseline"]
    assert refusal["currentBaseline"] == context["baseline"]
    assert refusal["rebasedComparison"]["annualComparisonUnavailable"] is True
    rebased = refusal["rebasedComparison"]["datedLiquidity"]["datedMinimum"]
    assert (rebased["eventDate"], rebased["cashBeforeDraw"], rebased["shortfallAmount"]) == (
        "2027-09-15",
        "-22.0000",
        "2.0000",
    )
    accepted = {"accepted_rebase_edition": edition, "accepted_rebase_digest": digest}
    if drivers:
        assert refusal["rebasedComparison"]["blocked"]
        assert world.transfer(checkpoint, 409, **accepted) == refusal
        assert world.versions() == [1, 2, 3]
        detail = _reply(world.owner, "GET", _path(checkpoint), 200)
        assert detail["assumptions"]["driver_deltas"] == DRIVERS
        assert detail["outputs"] == checkpoint["outputs"]
        return
    transfer = world.transfer(checkpoint, 200, **accepted)
    receipt = _committed(world, checkpoint, transfer, digest)
    assert receipt["baseline"] == context["baseline"]
    assert receipt["annualComparisonUnavailable"] is True
    assert receipt["datedLiquidity"] == refusal["rebasedComparison"]["datedLiquidity"]
    with closing(open_host_private(world.host, read_only=True)) as db:
        saved = entitlements.get_revision(db, str(transfer["committedSnapshotRevisionId"]))
    assert saved is not None
    reopened = deliverables.load_snapshot_run(world.layout, RUN, saved, include_references=False)
    assert reopened.run_id == f"{ISSUER}-2025-03-31-credit_snapshot"
    detail = _reply(world.owner, "GET", _path(checkpoint), 200)
    assert detail.pop("transfers") == [transfer]
    assert detail == checkpoint


def test_iq_30d_inline_and_unlisted_schedule_are_ignored(world: _World) -> None:
    digest = _pin(world.run_dir, None, edition=0, inline=True)
    put(world.run_dir / INPUT_FILE, json.dumps(SCHEDULE).encode())
    assert world.context()["baseline"] == {"runFolder": RUN, "edition": 1, "runDigest": digest}
    assert world.context()["datedLiquidityInput"] is None


def test_iq_30d_tampering_with_the_pinned_schedule_refuses_context(world: _World) -> None:
    completion = library_index.report_completion(world.run_dir)
    delivery = library_index.verified_delivery(world.run_dir, completion)
    path = world.run_dir / delivery["folder"] / INPUT_FILE
    path.write_bytes(path.read_bytes() + b" ")
    assert _reply(world.owner, "GET", CONTEXT, 409)["error"] == "baseline_unavailable"


def test_iq_30d_read_write_and_replay_enforce_owner_r4_and_csrf(world: _World) -> None:
    request = world.form()
    status, _, _ = world.owner.send("POST", CHECKPOINTS, request, {"Sec-Fetch-Site": "cross-site"})
    assert status == 403
    checkpoint = world.save()
    assert _reply(world.outsider, "GET", CHECKPOINTS, 200) == {"checkpoints": []}
    assert _reply(world.outsider, "GET", _path(checkpoint), 404) == {"error": "not_found"}
    world.transfer(checkpoint, 200)
    _revoke(world.authority, actor=world.draft.owner_id)
    assert _reply(world.owner, "GET", CONTEXT, 404) == {"error": "not_found"}
    assert _reply(world.owner, "GET", CHECKPOINTS, 200) == {"checkpoints": []}
    assert _reply(world.owner, "GET", _path(checkpoint), 404) == {"error": "not_found"}
    assert world.transfer(checkpoint, 404) == {"error": "not_found"}
    assert world.counts() == (1, 1)


def test_iq_30d_preview_refuses_both_writes(tmp_path: Path) -> None:
    web = write_web_folder(tmp_path / "web")
    with contextmanager(short_root)() as root, serving(root, web, read_only=True) as server:
        tab = _Client(server, "")
        for path in (CHECKPOINTS, CHECKPOINTS + "/" + "a" * 32 + "/transfer"):
            assert _reply(tab, "POST", path, 405, {})["error"] == "read-only retained preview"
