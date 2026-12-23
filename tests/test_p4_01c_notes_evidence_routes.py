"""Research Note HTTP contracts and admitted evidence."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime

import pytest
import test_p2_14b1_notes_leading
from test_iq_inputs import input_row

from deploy_workflow import http_base
from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims, claims_policy, theme_claims, theme_evidence
from deploy_workflow.storage_core import publications
from proof import iq_seed
from react_frontend import iq
from react_frontend import routes_notes as routes

_NOW = datetime(2026, 12, 23, tzinfo=UTC)
_AT = _NOW.isoformat()
_OWNER = Account(7, "author", "Author", "author@example.test", None, None, "analyst", _NOW, False)
_ADMIN = replace(_OWNER, id=8, display_name="Admin", profile_type="admin")
_OTHER = replace(_OWNER, id=9, display_name="Other")
_DRAFT = {"title": "Credit view", "text": "Maturities are staggered.", "issuer_id": "id:acme"}
_POLICY = routes.PublicationPolicy(replace(claims_policy.SHIPPED_V2, approved=True))
domain_stores = test_p2_14b1_notes_leading.stores


@pytest.fixture
def stores(domain_stores):
    db = domain_stores.host
    with db:
        grant = publications.UserFeatureGrantDto(7, "iq_research_notes", True, 8, _AT)
        entitlements.grant_feature(db, grant)
    return routes.NoteStores(domain_stores.iq, db)


def _create(stores, actor=_OWNER, **payload):
    return routes.handle_notes_create_post(actor, stores=stores, payload=_DRAFT | payload)


def test_create_get_list_and_draft_permissions(stores):
    with pytest.raises(http_base.Reply) as refusal:
        _create(stores, _OTHER)
    assert (refusal.value.status, refusal.value.body) == (403, {"error": "forbidden"})
    _, public = _create(stores, _ADMIN)
    status, private = _create(stores, mnpi_label="private")
    assert (status, private["mnpi_label"]) == (201, "private")
    assert routes.handle_note_get(_OWNER, 2, stores=stores) == (200, private)
    with pytest.raises(http_base.Reply) as refusal:
        routes.handle_note_get(_OTHER, 2, stores=stores)
    assert refusal.value.status == 403
    listing = routes.handle_notes_list_get
    assert listing(_OTHER, stores=stores, issuer_id="acme") == (200, {"notes": [public]})
    with stores.host:
        grant = publications.DealEntitlementDto("acme", 9, "private_read", 8, _AT)
        entitlements.grant_entitlement(stores.host, grant)
    assert listing(_OTHER, stores=stores, issuer_id="acme") == (200, {"notes": [private, public]})


def test_patch_publish_and_admin_withdraw(stores):
    _create(stores)
    patch, publish = routes.handle_note_patch, routes.handle_note_publish_post
    status, private = patch(_OWNER, 1, stores=stores, payload={"rev": 1, "mnpi_label": "private"})
    assert (status, private["rev"], private["mnpi_label"]) == (200, 2, "private")
    with pytest.raises(http_base.Reply) as refusal:
        patch(_OWNER, 1, stores=stores, payload={"rev": 2, "mnpi_label": "public"})
    assert (refusal.value.status, refusal.value.body) == (422, {"error": "mnpi_breach"})
    status, edition = publish(_OWNER, 1, stores=stores, payload={"rev": 2}, publication=_POLICY)
    assert (status, edition["rev"], edition["status"]) == (200, 3, "published")
    with stores.host:
        grant = publications.DealEntitlementDto("acme", 8, "private_read", 8, _AT)
        entitlements.grant_entitlement(stores.host, grant)
    status, edition = routes.handle_note_withdraw_post(_ADMIN, 1, stores=stores, payload={"rev": 3})
    assert (status, edition["rev"], edition["status"]) == (200, 4, "withdrawn")


@pytest.mark.parametrize("code", ["provenance_mismatch", "mnpi_breach"])
def test_publication_refuses_contradicted_claim_or_mnpi(stores, code):
    _create(stores, **({"text": "CONFIDENTIAL refinancing."} if code == "mnpi_breach" else {}))
    pin = claims.PinnedRun("retained", "a" * 64)
    if code == "provenance_mismatch":
        claim = claims.Sourced("c1", pin, "row-1", "acme", "leverage", "FY26", "x", "3.1")
        with write_transaction(stores.iq):
            theme_claims.save(
                stores.iq, 1, (theme_evidence.ThemeClaim(claim, "id:acme", None, None, None),)
            )
    source = claims.SourceRow(pin.run_id, pin.digest, "acme", "leverage", "FY26", "x", "4.2")
    publication = _POLICY._replace(rows={(pin, "row-1"): source})
    assert routes.handle_note_publish_post(
        _OWNER, 1, stores=stores, payload={"rev": 1}, publication=publication
    ) == (422, {"error": code})


def test_evidence_dimensions_and_coverage_precedence(tmp_path, stores):
    layout, run, key = Layout(tmp_path / "shared"), "retained", "id:acme"
    query = dict(
        scope="instrument",
        event_id="pricing",
        event_date="2026-12-21",
        period="FY26",
        instrument="TL B",
        terms_version="2",
    )
    metadata = {"run": query | {"instruments": ["TL B"]}}
    seed = iq_seed._Run(run, "acme", "Acme", "2026-12-23")
    write = iq_seed._write(seed, key, "Acme", ({}, metadata), latest=True)
    with closing(library_store.open_db(layout.engine / "library", create=True)) as db:
        library_store.rebuild_atomic(db, runs=[write], meta_updates={})
        status, result = routes.handle_evidence_check_post(
            _OWNER, layout=layout, host_private_dir=None, payload=query | {"issuerKey": key}
        )
        assert (status, result["outcome"], result["runFolder"]) == (200, "use_run", run)
        assert result["dimensions"] == dict.fromkeys(query, "verified")
        ref = iq._library(layout).runs[0]
        old = input_row(ref, author=7, kind="recommendation", grade="MW")
        new = replace(old, id=2, author_id=9, committed_at="2026-12-24T00:00:00+00:00")
        view = iq._View(_OWNER, {7: "Author", 9: "Other"}, frozenset({run}), run)
        with stores.host:
            owner = publications.CoverageOwnerDto("acme", 7, 8, _AT)
            entitlements.set_coverage_owner(stores.host, owner)
        for host, expected in ((None, 2), (tmp_path / "host", 1)):
            pin = iq._coverage_owner(layout, host, ref.issuer_id)
            viewer = replace(view, coverage_owner_id=pin)
            assert iq._leading_reply(db, ref, [old, new], viewer, run)["leader"]["id"] == expected
