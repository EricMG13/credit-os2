from contextlib import closing
from functools import partial
from pathlib import Path

import pytest
import test_iq_50b_data_sources_routes as data_sources

from deploy_workflow.accounts import entitlements
from deploy_workflow.storage_core import identity
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.publications import UserFeatureGrantDto
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog

app = data_sources.app
AT = "2026-12-29T00:00:00Z"
FIGI = "BBG000TEST01"


def test_auth_me_tracks_iq_grant(app: data_sources.App, caplog: pytest.LogCaptureFixture) -> None:
    me = partial(data_sources._call, app, "GET", "/auth/me", app.analyst_token)
    base = {"id": app.analyst.id, "display_name": "Analyst", "profile_type": "analyst"}
    assert me() == (200, {"account": base})
    with closing(open_host_private(app.host)) as db:
        grant = UserFeatureGrantDto(app.analyst.id, "iq_research_notes", True, app.admin.id, AT)
        entitlements.grant_feature(db, grant)
        db.commit()
        assert me() == (200, {"account": base | {"capabilities": {"iq_access": True}}})
        entitlements.revoke_feature(db, grant.user_id, grant.feature)
        db.commit()
        assert me() == (200, {"account": base})
    path = app.host / HOST_PRIVATE_FILE
    path.write_bytes(b"invalid SQLite file")
    assert me() == (200, {"account": base})
    assert "IQ access lookup failed" in caplog.text
    path.unlink()
    assert me() == (200, {"account": base})


def test_exact_candidate_validation_and_pending_listing(tmp_path: Path) -> None:
    with closing(open_shared_catalog(tmp_path)) as db, db:
        record = partial(identity.record_identity_candidate, db, match_kind="exact_figi")
        issuer = {"candidate_issuer_id": "acme", "canonical_name": "Acme"}
        bad_identity = (("  ", FIGI, AT), ("Acme", "bad", AT), ("Acme", None, AT))
        for raw, figi, at in (*bad_identity, ("Acme", FIGI, "not-a-date")):
            with pytest.raises(ValueError):
                record(raw_name=raw, figi=figi, now_iso=at, **issuer)
        assert db.execute("SELECT count(*) FROM issuers").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM issuer_identity_candidates").fetchone() == (0,)
        candidate = record(raw_name="  ACME   Bond ", figi=FIGI, now_iso=AT, **issuer)
        [row] = identity.list_unmatched_candidates(db)
        assert (row["id"], row["normalized_name"]) == (candidate, "acme bond")
        assert (row["figi"], row["state"], row["reviewed_by"]) == (FIGI, "pending", None)
