"""Synthetic regression coverage for the connected Snapshot and Library projections."""

import json
import re
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import library_fixtures as lf
import pytest
import test_ae4_snapshot_entitlements_csp_answer_key as ae4
from test_ae4_snapshot_entitlements_csp_answer_key import host, world
from test_credit_snapshot_html import PUBLIC, assets
from test_p2_14b1_notes_leading import _new_draft, _publish, _Stores, stores

from deploy_workflow import credit_snapshot_html as html
from deploy_workflow.accounts import entitlements
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import notes
from deploy_workflow.storage_core.publications import CoverageOwnerDto, DealEntitlementDto
from react_frontend import deliverables, library, routes_deliverables

__all__ = ["host", "stores", "world"]

_NONCE = "n" * 32
_CONFIG: dict[str, object] = {
    "endpoint": "/connected/deliverables/snapshot/1",
    "csrfHeader": "X-CSRF-Token",
    "csrfToken": "fixture-csrf",
    "revisionId": 1,
    "version": 1,
    "runDigest": "a" * 64,
}


def test_mode_one_embeds_validated_json_before_the_bundle(tmp_path: Path) -> None:
    state = {"schema": "credit-snapshot-analyst/1", "thesis": "Evidence includes < and >."}
    document = html.render_html(
        {},
        assets_dir=assets(tmp_path),
        public_dir=PUBLIC,
        mode="connected",
        nonce=_NONCE,
        connected_config=_CONFIG,
        initial_analyst_state=state,
    )
    assert ae4._Page(document).data("credit-snapshot-analyst") == state
    connected = re.search(
        rf'<script id="credit-snapshot-connected" type="application/json" nonce="{_NONCE}">'
        r"(.*?)</script>",
        document,
    )
    assert connected is not None
    assert json.loads(connected[1]) == _CONFIG
    assert document.index(connected[0]) < document.index(f'<script nonce="{_NONCE}">')
    assert "Evidence includes < and >." not in document


def test_config_requires_connected_mode_nonce_and_no_publication() -> None:
    with pytest.raises(ValueError):
        html.render_html({}, connected_config=_CONFIG)
    with pytest.raises(ValueError):
        html.render_html({}, mode="connected", connected_config=_CONFIG)
    publication = html.SnapshotPublication(1, "Avery Owner", ae4.STAMP, {})
    with pytest.raises(ValueError):
        html.render_html(
            {}, publication=publication, mode="connected", nonce=_NONCE, connected_config=_CONFIG
        )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("endpoint", "/connected/deliverables/snapshot/wrong-id"),
        ("endpoint", "https://example.org/snapshot/1"),
        ("csrfHeader", "Authorization"),
        ("csrfToken", " "),
        ("revisionId", ""),
        ("version", True),
        ("runDigest", "a" * 63),
    ],
)
def test_invalid_connected_config_is_refused_before_asset_reads(key: str, value: object) -> None:
    with pytest.raises(ValueError, match="autosave"):
        html.render_html(
            {}, mode="connected", nonce=_NONCE, connected_config={**_CONFIG, key: value}
        )


def test_run_page_hydrates_only_the_owners_latest_draft(world: ae4._World) -> None:
    owner = world.client("owner")
    owner.load(world.private.id)
    saved = owner.write(world.path, ae4._edit(60))
    status, document, headers = owner.send("GET", world.page)
    assert status == 200 and headers["cache-control"] == "no-store"
    page = ae4._Page(document)
    endpoint = f"{ae4.SNAPSHOTS}/{saved['id']}"
    assert page.data("credit-snapshot-connected") == {
        "endpoint": endpoint,
        "csrfHeader": "X-CSRF-Token",
        "csrfToken": owner.csrf,
        "revisionId": str(saved["id"]),
        "version": 2,
        "runDigest": world.private.run_digest,
    }
    assert page.data("credit-snapshot-analyst") == ae4._state(60)
    assert all(owner.csrf.encode() not in data for data in deliverables._CACHE.values())
    for viewer, target in (
        (world.client("reader"), world.page),
        (owner, world.page + "?download=1"),
    ):
        status, other, _ = viewer.send("GET", target)
        assert status == 200
        assert all(value not in other for value in (endpoint, owner.csrf, ae4.THESIS))
        assert 'id="credit-snapshot-connected"' not in other


def test_run_page_ignores_stale_owner_draft_after_redelivery(world: ae4._World) -> None:
    folder = world.server.scheduler.layout.runs / world.private.run_folder
    (receipt,) = folder.glob("deliveries/*/delivery.json")
    seal = lf.put(receipt, receipt.read_bytes() + b"\n")
    lf.rewrite_completion(folder, lambda record: record.update(delivery_sha256=seal))

    status, document, _ = world.client("owner").send("GET", world.page)
    assert status == 200
    assert 'id="credit-snapshot-connected"' not in document
    assert ae4.THESIS not in document


def _library_publication(root: Path, records: dict[str, Any]) -> Layout:
    layout = Layout(root)
    index = layout.engine / "library"
    index.mkdir(parents=True)
    publication = {
        "catalogue": {"real": []},
        "workspace": {"runs": records},
        "activity": {},
        "chips": {},
    }
    (index / "data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(publication)};", encoding="utf-8"
    )
    return layout


def test_published_shelf_checks_live_private_authority(tmp_path: Path, stores: _Stores) -> None:
    run = {"folder": "P1", "issuerKey": "id:xp", "issuerName": "Example Credit"}
    listed = {"P1": run, "P2": {"folder": "P2", "issuerKey": ae4.ISSUER}}
    layout = _library_publication(tmp_path / "shared", listed)
    public = _new_draft(stores.iq)
    private = _new_draft(stores.iq, label="private", issuers=("id:xp", "id:peer"))
    for idea in (public, private):
        _publish(stores, idea)
    with stores.iq:
        stores.iq.execute(
            """INSERT INTO inputs (topic_id, kind, author_id, grade, run_id, label,
                                  state, committed_at, rev)
               SELECT id, 'recommendation', 7, 'Buy', 'P1', 'public', 'published', ?, 1
               FROM topics WHERE key = 'id:xp'""",
            (ae4.STAMP,),
        )
    with stores.host:
        for issuer in ("xp", "peer"):
            entitlements.grant_entitlement(
                stores.host, DealEntitlementDto(issuer, 8, "private_read", 7, ae4.STAMP)
            )
            entitlements.set_coverage_owner(stores.host, CoverageOwnerDto(issuer, 7, 7, ae4.STAMP))
        for revision in (ae4.DRAFT, ae4.EDITION):
            edition = replace(revision, run_folder="P2")
            ae4._insert(stores.host, "deliv_revisions", edition.to_dict())

    ctx = library.LibraryContext(
        host_private_dir=tmp_path / "host", iq_db_path=tmp_path / "iq" / "iq.db"
    )

    def items(**viewer: Any) -> list[dict[str, Any]]:
        reply = library.library_index_reply(layout, library_ctx=replace(ctx, **viewer))
        items: list[dict[str, Any]] = reply.body["publishedItems"]
        return items

    visitor = items()
    assert {(row["kind"], row["edition"]) for row in visitor} == {
        ("Published Research Note", "Edition 1"),
        ("Desk View", "Edition 1"),
    }
    assert all(row["coverageOwner"] is True for row in visitor)
    assert f"/research-notes?note={public}" in {row["href"] for row in visitor}
    assert visitor == items(viewer_user_id=9, viewer_is_admin=True)
    unlocked = items(viewer_user_id=8)
    assert len(unlocked) == 3
    assert f"/research-notes?note={private}" in {row["href"] for row in unlocked}
    owner_links = {row["href"] for row in items(viewer_user_id=ae4.OWNER_A)}
    assert "/connected/deliverables/P2/credit-snapshot.html" in owner_links
    with stores.host:
        entitlements.revoke_entitlement(stores.host, "peer", 8)
    assert items(viewer_user_id=8) == visitor
    notes.withdraw(stores.iq, private, actor_id=7, now=datetime.fromisoformat(ae4.STAMP))
    assert items(viewer_user_id=7) == visitor
    assert "publishedItems" not in library.library_index_reply(layout).body
    with stores.host:
        stores.host.execute("UPDATE deliv_revisions SET run_folder = 'unlisted'")
    assert "" in {row["href"] for row in items(viewer_user_id=ae4.OWNER_A)}
    with stores.host:
        stores.host.execute("UPDATE deliv_revisions SET html_sha256 = '' WHERE state = 'published'")
    assert items(viewer_user_id=ae4.OWNER_A) == visitor
    missing = replace(ctx, iq_db_path=tmp_path / "unavailable.db")
    assert "publishedItems" not in library.library_index_reply(layout, library_ctx=missing).body


def _analysis_run() -> dict[str, Any]:
    return {
        "folder": "P1",
        "issuerKey": "id:xp",
        "publicationVerified": True,
        "trust_inputs": {
            "evidence": {
                "deal_stage": "marketed",
                "band": "Preliminary",
                "core_present": 4,
                "core_due": 4,
                "supp_present": 0,
                "supp_due": 4,
                "solvency_core_ok": True,
            },
            "module_groundings": [
                {
                    "band": "Strong",
                    "assessable": 16,
                    "verified_assessable": 15,
                    "critical_errors": 0,
                    "material_errors": 0,
                    "minor_errors": 0,
                },
            ],
            "readiness_blockers": [
                {
                    "id": "final-pricing",
                    "item": "Final pricing pending",
                    "severity": "conditional",
                    "module": "CP-3",
                    "locator": "Gaps",
                },
            ],
        },
        "valuation_inputs": {
            "credit_score": {
                "status": "Provisional",
                "composite_score": "2.00",
                "scored_count": 9,
                "liquidity_scored": True,
                "maturity_scored": True,
            },
            "valuations": [
                {
                    "instrument_id": "first-lien-loan",
                    "valuation_band": "Fair",
                    "wide_band": "Cheap",
                    "spread_diff_bps": "1.666667",
                    "wide_diff_bps": "43.333333",
                    "indicative_badge": "Indicative (Talk)",
                },
            ],
        },
    }


def test_analysis_is_projected_on_both_run_surfaces(tmp_path: Path) -> None:
    run = _analysis_run()
    records = {
        "P1": run,
        "held": {**run, "folder": "held", "actionTreatment": {"CP-3": {"state": "withheld"}}},
        "unverified": {**run, "folder": "unverified", "publicationVerified": False},
        "legacy": {"folder": "legacy", "publicationVerified": True},
    }
    layout = _library_publication(tmp_path / "shared", records)
    encoded, _ = routes_deliverables._visible_scope(layout, None)
    report_runs = json.loads(encoded)["workspace"]["runs"]
    library_runs = library.library_index_reply(layout).body["workspace"]["runs"]
    proof = getattr(library, "_PROVED", object())
    calculated: dict[str, Any] = {
        key: library.run_analysis_fields({**row, "_analysis_receipt": proof})
        for key, row in records.items()
    }
    trust = calculated["P1"]["trust_strip"]
    assert trust["schema_version"] == "1"
    assert trust["evidence"]["band"] == "Preliminary"
    assert trust["grounding"]["verified_assessable"] == 15
    assert trust["readiness"]["band"] == "Conditional"
    assert trust["readiness"]["blockers"][0]["id"] == "final-pricing"
    (proposal,) = calculated["P1"]["tranche_proposals"]
    assert proposal["uncapped_call"] == "Hold to Buy"
    assert proposal["provisional"] is True
    assert proposal["valuation"]["wide_diff_bps"] == "43.333333"
    assert calculated["held"]["trust_strip"] == trust
    assert "tranche_proposals" not in calculated["held"]
    for key in ("unverified", "legacy"):
        assert {"trust_strip", "tranche_proposals"}.isdisjoint(calculated[key])
    for runs in (report_runs, library_runs):
        for key in records:
            assert {"trust_strip", "tranche_proposals"}.isdisjoint(runs[key])
        for key in ("P1", "held", "unverified"):
            assert runs[key]["deal_hold"] == "The sealed run could not be verified."
            assert {"trust_inputs", "valuation_inputs"}.isdisjoint(runs[key])
        assert "deal_hold" not in runs["legacy"]
