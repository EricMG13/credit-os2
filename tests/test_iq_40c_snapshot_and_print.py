"""40C checks for portable Snapshot identity and the print banner contract."""

import json
import re
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from test_credit_snapshot_html import assets
from test_iq_10b_e2e_controls import Wave
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import (
    _AT,
    _DELIVERY,
    _NOTE,
    _activate,
    _deal,
    _indexed_run,
    _other_id,
)
from test_iq_40b_offline_export import _REQUEST

from deploy_workflow import credit_snapshot_html
from deploy_workflow.iq import edition_export_html, thesis
from deploy_workflow.iq.edition_rights import ComponentRights, EditionContent
from deploy_workflow.iq.publication_service import Edition
from deploy_workflow.storage_core.publications import ResearchNoteDto

pytest_plugins = ["test_iq_10b_e2e_controls"]

_DIGEST = "f" * 64
_TITLE = "Credit view"
_TEXT = "Maturities staggered."
_UNLINKED = Edition(
    ResearchNoteDto(
        idea_id=1,
        note_kind="note",
        mnpi_label="public",
        owner_id=1,
        status="published",
        supersedes_id=None,
        cos_default=False,
        web_lock_reason=None,
        snapshot_revision_id=None,
        snapshot_html_sha256=None,
        created_at=_AT,
        updated_at=_AT,
    ),
    thesis.Idea(1, 1, _TITLE, (), "published", 1, _AT, _AT),
    thesis.ThesisVersion(1, 1, 1, _TEXT, (), _AT),
)
_CONTENT: EditionContent = {
    "text": _TEXT,
    "claims": [],
    "entries": [],
    "authorLabel": "Avery",
    "pins": [],
    "omittedOperations": [],
}
_TRACE = {
    "published_at": _AT,
    "eligible_rows_only": False,
    "policy_digest": "b" * 64,
    "content_digest": "c" * 64,
}
_RIGHTS: ComponentRights = {
    "display": True,
    "process": True,
    "quote": True,
    "redistribute": True,
    "export": True,
    "components": [],
}


def test_snapshot_print_css_preserves_the_hidden_banner(tmp_path: Path) -> None:
    publication = credit_snapshot_html.SnapshotPublication(1, "Avery", _AT, {})
    document = credit_snapshot_html.render_html(
        {}, assets_dir=assets(tmp_path), publication=publication
    )
    assert '<p id="snapshot-modified-copy" hidden>Modified copy</p>' in document
    css = re.search(r"<style>(.*?)</style>", document, re.DOTALL)
    assert css is not None
    assert re.search(
        r"@media screen\s*\{\s*#snapshot-modified-copy\s*\{\s*display: none;\s*\}\s*\}",
        css[1],
    )
    assert re.search(
        r"@media print\s*\{\s*\.snapshot-verify\s*\{\s*display: none;\s*\}\s*\}", css[1]
    )


def test_unlinked_export_preserves_base_document_and_payload_bytes() -> None:
    exported = edition_export_html.render(_UNLINKED, _CONTENT, _TRACE, _RIGHTS)
    # Frozen from 51daa93e7, including the base template, verifier, and embedded fonts.
    expected_export = "250f71063063930bdb5cbd69c6a02b779fdd0d18573e38151d25879920ce207a"
    expected_payload = "fac6c16243eceda7816571c1474cffe124e306cfad99d053bd144a54b4cd377a"
    assert sha256(exported.html.encode()).hexdigest() == exported.export_sha256 == expected_export
    assert exported.payload_sha256 == expected_payload
    assert "snapshotRevisionId" not in exported.html
    assert "snapshotHtmlSha256" not in exported.html


def test_fixture_only_public_snapshot_link_is_rendered_and_digested() -> None:
    """Fixture-only render of an edition linked to a synthetic public Snapshot revision."""
    linked = replace(_UNLINKED.note, snapshot_revision_id="rev<&>", snapshot_html_sha256=_DIGEST)
    edition = _UNLINKED._replace(note=linked)
    exported = edition_export_html.render(edition, _CONTENT, _TRACE, _RIGHTS)
    reader = re.search(r'<div id="edition-rendered">(.*?)</div>', exported.html, re.DOTALL)
    assert reader is not None
    assert "</header>\n<p>Linked Snapshot revision: rev&lt;&amp;&gt;</p>\n" in reader[1]
    assert _DIGEST not in reader[1]
    expected_text = (
        "Published edition · Avery · 2026-12-22 00:00 UTC\nCredit view\n"
        "Linked Snapshot revision: rev<&>\n"
        "Offline copies cannot be recalled after withdrawal or access revocation.\n"
        "Maturities staggered.\n\n\n"
    )
    rendered_digest = sha256(expected_text.encode()).hexdigest()
    assert f'<meta name="edition-rendered-sha256" content="{rendered_digest}">' in exported.html
    script = re.search(
        r'<script id="edition-payload" type="application/json">(.*?)</script>', exported.html
    )
    assert script is not None
    payload = json.loads(script[1])
    assert payload["snapshotRevisionId"] == "rev<&>"
    assert payload["snapshotHtmlSha256"] == _DIGEST
    payload_digest = sha256(script[1].encode()).hexdigest()
    assert exported.payload_sha256 == payload_digest
    assert f'<meta name="edition-payload-sha256" content="{payload_digest}">' in exported.html


def test_private_snapshot_link_blocks_offline_export(
    wave: Wave, monkeypatch: pytest.MonkeyPatch
) -> None:
    _activate(wave, monkeypatch, include_other=False)
    pin = _indexed_run(wave)
    _deal(wave, wave.owner.id)
    with _host(wave) as host, host:
        host.execute(
            """INSERT INTO deliv_revisions VALUES
               ('1', 'acme', ?, ?, ?, 'private', 'issuer', 'published', 0, 1, NULL, '{}', ?, ?)""",
            (pin.run_id, _DELIVERY, _other_id(wave), _DIGEST, _AT),
        )
    path, request = _create(wave, **_NOTE, snapshot_revision_id=1, snapshot_html_sha256=_DIGEST)
    published = wave.post(path + "/publish", request)
    assert published["publicationStatus"] == "published"
    assert published["snapshot_revision_id"] == 1
    assert published["snapshot_html_sha256"] == _DIGEST
    response = wave.post(path + "/export", _REQUEST, status=403)
    assert response["error"] == "export_not_permitted"
    assert response["rights"]["display"] is True
    assert response["rights"]["export"] is False
    assert "private_mnpi_restriction" in response["rights"]["components"][0]["reasons"]
    assert "html" not in response
    assert wave.rows("SELECT COUNT(*) FROM pub_deliveries") == [(0,)]
