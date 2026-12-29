import json
from contextlib import closing
from functools import partial
from pathlib import Path

import pytest
import test_iq_50b_data_sources_routes as data_sources
from test_p4_01e_wiring import _request
from web_serving import serving, write_web_folder

from deploy_workflow.accounts import entitlements
from deploy_workflow.storage_core import identity
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.publications import UserFeatureGrantDto
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from proof import iq_scripted_runtime

app = data_sources.app
publication_signing = data_sources.publication_signing
AT = "2026-12-29T00:00:00Z"
FIGI = "BBG000TEST01"
FLAGS = "/connected/iq/workspace-flags"
STARTERS = "/connected/iq/starters"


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
        for invalid in (
            issuer | {"canonical_name": " \t "},
            issuer | {"candidate_issuer_id": " \t "},
        ):
            with pytest.raises(ValueError, match="cannot be blank"):
                identity.record_identity_candidate(
                    db,
                    match_kind="name_candidate",
                    raw_name="Acme",
                    now_iso=AT,
                    **invalid,
                )
        assert db.execute("SELECT count(*) FROM issuers").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM issuer_identity_candidates").fetchone() == (0,)
        candidate = record(raw_name="  ACME   Bond ", figi=FIGI, now_iso=AT, **issuer)
        [row] = identity.list_unmatched_candidates(db)
        assert (row["id"], row["normalized_name"]) == (candidate, "acme bond")
        assert (row["figi"], row["state"], row["reviewed_by"]) == (FIGI, "pending", None)


def test_workspace_flags_follows_iq_grant(app: data_sources.App, tmp_path: Path) -> None:
    root = tmp_path / "iq-root"
    root.mkdir()
    factory = iq_scripted_runtime.factory(lambda _text: iq_scripted_runtime.Script([]))
    with serving(
        root,
        write_web_folder(tmp_path / "iq-web"),
        accounts_dir=app.accounts,
        host_private_dir=app.host,
        iq_client_factory=factory,
    ) as server:

        def call(path: str, token: str) -> tuple[int, dict[str, object]]:
            status, _, body = _request(server, "GET", path, token, b"")
            return status, json.loads(body)

        assert call(FLAGS, app.admin_token)[0] == 200
        host_file = app.host / HOST_PRIVATE_FILE
        host_file.unlink()
        assert call(FLAGS, app.analyst_token)[0] == 403
        assert not host_file.exists()
        with closing(open_host_private(app.host)) as db:
            grant = UserFeatureGrantDto(app.analyst.id, "iq_research_notes", True, app.admin.id, AT)
            entitlements.grant_feature(db, grant)
            db.commit()
            status, payload = call(FLAGS, app.analyst_token)
            assert status == 200
            assert payload["workspacePreview"] is False
            preview_grant = UserFeatureGrantDto(
                app.analyst.id, "iq_workspace_preview", True, app.admin.id, AT
            )
            entitlements.grant_feature(db, preview_grant)
            setting_keys = ("iq_preview_send_enabled", "iq_selection_writes_enabled")
            for key in setting_keys:
                db.execute(
                    "INSERT OR REPLACE INTO adm_settings "
                    "(key, value_json, updated_by, updated_at) VALUES (?, 'true', ?, ?)",
                    (key, app.admin.id, AT),
                )
            db.commit()
            admin_status, admin_payload = call(FLAGS, app.admin_token)
            assert admin_status == 200
            assert admin_payload["previewSendEnabled"] is True
            assert admin_payload["selectionWritesEnabled"] is True
            preview_status, preview_payload = call(FLAGS, app.analyst_token)
            assert preview_status == 200
            assert preview_payload["workspacePreview"] is False
            assert preview_payload["previewSendEnabled"] is False
            assert preview_payload["selectionWritesEnabled"] is False
            entitlements.revoke_feature(db, preview_grant.user_id, preview_grant.feature)
            db.execute("DELETE FROM adm_settings WHERE key IN (?, ?)", setting_keys)
            db.commit()
            assert payload["iqNoteWritesEnabled"] is False
            assert call(STARTERS, app.analyst_token)[0] == 403
            entitlements.revoke_feature(db, grant.user_id, grant.feature)
            db.commit()
            assert call(FLAGS, app.analyst_token)[0] == 403
