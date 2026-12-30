"""Frozen 40B portable edition, digest and offline verification examples."""

import html as html_lib
import json
import re
import shutil
import subprocess
from contextlib import closing
from hashlib import sha256

import pytest
from test_iq_10d_http_and_10c_return import _answer, _enable
from test_iq_40a_publication_authority import _create
from test_iq_40a_resolver_and_publish import (
    _activate,
    _claims,
    _comparison_note,
    _facts,
    _indexed_run,
    _other_id,
)
from test_iq_40b_distribution_and_lineage import _comparison_audience, _get, _revoke, _set_licences

from deploy_workflow.accounts import store
from deploy_workflow.credit_snapshot_html import STANDALONE_CSP
from deploy_workflow.iq import claims, theme_claims, theme_evidence
from deploy_workflow.iq.edition_export_html import _comparison_table, _reader_claims
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog

pytest_plugins = ["test_iq_10b_e2e_controls"]

_REQUEST = {"operation_id": "exp-1", "recall_limit_acknowledged": True, "format": "html"}
_FIELDS = {
    "noteId",
    "title",
    "authorLabel",
    "publishedAt",
    "status",
    "mnpiLabel",
    "eligibleRowsOnly",
    "text",
    "claims",
    "entries",
    "omittedOperations",
    "pins",
    "policyDigest",
    "contentDigest",
    "rights",
}
_PAYLOAD = re.compile(
    r'<script id="edition-payload" type="application/json">(.*?)</script>', re.DOTALL
)
_VERIFY = re.compile(r"<script>(.*?)</script>", re.DOTALL)
_RENDERED = re.compile(r'<div id="edition-rendered">(.*?)</div>', re.DOTALL)
_RENDERED_DIGEST = re.compile(r'<meta name="edition-rendered-sha256" content="([a-f0-9]{64})">')


def _json(html):
    match = _PAYLOAD.search(html)
    assert match, "Missing embedded edition payload"
    return match[1], json.loads(match[1])


def _offline(wave, path, *, token=None):
    result = wave.post(path + "/export", _REQUEST, token=token)
    html = result["html"]
    encoded, payload = _json(html)
    assert set(payload) == _FIELDS
    assert result["payloadSha256"] == sha256(encoded.encode("utf-8")).hexdigest()
    assert result["exportSha256"] == sha256(html.encode("utf-8")).hexdigest()
    assert result["filename"] == f"edition-{payload['noteId']}.html"
    assert result["replayed"] is False
    assert result["delivery"]["channel"] == "offline_html"
    assert result["delivery"]["recallLimitAcknowledged"] is True
    assert result["delivery"]["exportSha256"] == result["exportSha256"]
    assert f'name="edition-payload-sha256" content="{result["payloadSha256"]}"' in html
    assert STANDALONE_CSP in html and "@media print" in html
    assert "Offline copies cannot be recalled" in html
    assert '<details class="edition-verify"><summary>Verify</summary>' in html
    assert '<main><div id="edition-modified-copy" role="alert" hidden>' in html
    assert html.index('id="edition-modified-copy"') < html.index('id="edition-rendered"')
    assert html.index('id="edition-modified-copy"') < html.index("<header>")
    assert "data:font/woff2;base64," in html
    for forbidden in (
        "source_session_id",
        "source_message_id",
        "csrf_token",
        "session_token",
        "credit_os_session",
        "provider_cost_usd",
        "host_private",
        "accounts.db",
        "/Users/",
        "/tmp/",
        "http://",
        "https://",
        wave.token,
        wave.other,
    ):
        assert forbidden not in html
    return result, payload


def _keep(wave, body, op, *, note=None):
    source = _answer(wave, body=body)
    keep = source | {"operation_id": op, "mnpi_label": "public"}
    if note is None:
        return wave.post("/notes/keep", keep, status=201)["note"]
    keep.pop("mnpi_label")
    return wave.post(f"/notes/{note['id']}/keep", keep | {"expected_rev": note["rev"]})["note"]


def test_ex_40b_07_normal_retained_entries_author_without_audience_and_frozen_label(
    wave, monkeypatch
):
    _activate(wave, monkeypatch)
    _enable(wave)
    retained = "Café <strong>& documented</strong>"
    discarded = "Superseded covenant commentary"
    note = _keep(wave, discarded, "discard")
    note = _keep(wave, retained, "retain", note=note)
    path = f"/notes/{note['id']}"
    updated = wave.call("PATCH", "/iq" + path, {"rev": note["rev"], "text": retained})
    reader = _other_id(wave)
    edition = wave.post(path + "/publish", {"rev": updated["rev"], "intended_audience": [reader]})
    assert edition["publicationReceipt"]["intendedAudience"] == [reader]
    assert [entry["body"] for entry in _get(wave, path)["entries"]] == [retained]
    assert _get(wave, path, token=wave.other)["entries"] == []

    assert wave.post(path + "/export", _REQUEST | {"format": "xlsx"}, status=400) == {
        "error": "unsupported_export_format"
    }
    assert wave.post(
        path + "/export", _REQUEST | {"recall_limit_acknowledged": False}, status=422
    ) == {"error": "recall_limit_unacknowledged"}
    assert wave.post(path + "/export", {"operation_id": "exp-1"}, status=422) == {
        "error": "recall_limit_unacknowledged"
    }
    owner_name = wave.owner.display_name
    with closing(store.open_db(wave.accounts)) as db, db:
        db.execute("UPDATE accounts SET display_name='Renamed author' WHERE id=?", (wave.owner.id,))
    first, payload = _offline(wave, path)
    assert payload["authorLabel"] == owner_name
    published_at = edition["publicationReceipt"]["publishedAt"]
    assert payload["publishedAt"] == published_at
    visible_time = published_at[:16].replace("T", " ") + " UTC"
    assert f"<time>{visible_time}</time>" in first["html"]
    rendered_digest = _RENDERED_DIGEST.search(first["html"])
    expected_digest = sha256(_rendered_text(first["html"]).encode("utf-8")).hexdigest()
    assert rendered_digest and rendered_digest[1] == expected_digest
    assert payload["eligibleRowsOnly"] is False and payload["text"] == retained
    assert [item["body"] for item in payload["entries"]] == [retained]
    assert discarded not in first["html"] and "Renamed author" not in first["html"]
    with closing(store.open_db(wave.accounts)) as db, db:
        db.execute("UPDATE accounts SET display_name='Renamed again' WHERE id=?", (wave.owner.id,))
    replay = wave.post(path + "/export", _REQUEST)
    assert replay["replayed"] is True
    assert replay["delivery"]["deliveryId"] == first["delivery"]["deliveryId"]
    assert replay["exportSha256"] == first["exportSha256"] and replay["html"] == first["html"]
    assert wave.rows("SELECT export_sha256 FROM pub_deliveries") == [(first["exportSha256"],)]
    assert wave.post(
        path + "/export", _REQUEST | {"recall_limit_acknowledged": False}, status=409
    ) == {"error": "operation_conflict"}
    reader_export, reader_payload = _offline(wave, path, token=wave.other)
    reader_html = reader_export["html"]
    assert [item["body"] for item in reader_payload["entries"]] == [retained]
    assert discarded not in reader_html
    assert "source_session_id" not in reader_html and "source_message_id" not in reader_html


def test_ex_40b_07_eligible_only_comparison_renders_rows_and_omits_median(wave, monkeypatch):
    path, _, _, request, (_, token), _ = _comparison_audience(wave, monkeypatch, variant="joint")
    edition = wave.post(path + "/publish", request)
    [entry] = _get(wave, path, token=token)["entries"]
    assert entry["body"] == edition["entries"][0]["body"]
    assert entry["source_session_id"] is None and entry["source_message_id"] is None
    first, payload = _offline(wave, path)
    assert payload["eligibleRowsOnly"] is True
    assert payload["text"] == edition["text"]
    matrix = payload["entries"][0]["typed_result"]["structured"]["comparison"]
    assert matrix["subjectIncluded"]["median"] is None
    assert matrix["peersOnly"]["median"] is None
    assert {row["display"] for row in matrix["rows"]} >= {"4.2x", "3.8x", "Not recorded"}
    assert "4.35x" not in first["html"]
    assert "<caption>Kept comparison</caption>" in first["html"]
    assert "<td>4.2x</td>" in first["html"]
    assert payload["omittedOperations"] == edition["publicationReceipt"]["omittedOperations"]
    assert "<li>Median — omitted (outside v2 policy)</li>" in first["html"]


@pytest.mark.parametrize("mixed", [None, "metric", "period"])
def test_d33_comparison_table_shows_shared_scope_and_humanized_metrics(mixed):
    first = {
        "issuerName": "Acme",
        "metric": "net_leverage",
        "period": "FY2025",
        "display": "4.2x",
        "exclusionReason": None,
    }
    missing = first | {
        "issuerName": "Beacon",
        "display": "Not recorded",
        "exclusionReason": "Not recorded",
    }
    if mixed == "metric":
        missing["metric"] = "gross_leverage"
    if mixed == "period":
        missing["period"] = "FY2024"
    excluded = first | {"issuerName": "Cedar", "exclusionReason": "Definition mismatch"}
    visible = _comparison_table(
        {"typed_result": {"kind": "comparison", "structured": {"rows": [first, missing, excluded]}}}
    )
    assert "<td>4.2x</td>" in visible
    assert "<td>Not recorded</td><td>—</td>" in visible
    assert '<tr class="excluded">' in visible and "<td>Definition mismatch</td>" in visible
    assert "Net leverage" in visible and "net_leverage" not in visible
    assert first["metric"] == "net_leverage"
    assert ('<th scope="col">Metric</th>' in visible) == (mixed == "metric")
    assert ('<th scope="col">Period</th>' in visible) == (mixed == "period")
    if mixed is None:
        assert "Net leverage · FY2025" in visible


def test_offline_reader_claims_include_issuer_currency_and_unit_without_duplication() -> None:
    sourced: dict[str, object] = {
        "kind": "sourced",
        "issuer": "Issuer A",
        "metric": "EBITDA",
        "period": "FY25",
        "value": "450",
        "currency": "USD",
        "unit": "millions",
    }
    derived: dict[str, object] = {
        "kind": "derived",
        "issuer": "Issuer A",
        "metric": "Net leverage",
        "periods": ["FY25"],
        "result": "3.75",
        "unit": "x",
        "currency": None,
    }
    visible = _reader_claims(
        [
            sourced,
            sourced | {"issuer": "Issuer B", "currency": "EUR"},
            derived,
            sourced | {"display_text": "$450m"},
            sourced | {"issuer": "Issuer B", "currency": "EUR", "display_text": "450m"},
            sourced | {"display_text": "  usd 450m  "},
            derived | {"issuer": "Issuer A & Co", "result": "0.000", "display_text": "   "},
        ]
    )
    assert "Issuer A · EBITDA · FY25 · 450 USD millions</li>" in visible
    assert "Issuer B · EBITDA · FY25 · 450 EUR millions</li>" in visible
    assert "Issuer A · Net leverage · FY25 · 3.75 x</li>" in visible
    assert "Issuer A · EBITDA · FY25 · $450m</li>" in visible
    assert "Issuer B · EBITDA · FY25 · 450m (EUR)</li>" in visible
    assert "Issuer A · EBITDA · FY25 · usd 450m</li>" in visible
    assert "Issuer A &amp; Co · Net leverage · FY25 · 0.000 x</li>" in visible

    for fields, expected in (
        ({"display_text": "450"}, "450 USD millions"),
        ({"display_text": "450", "currency": None, "unit": "USD millions"}, "450 USD millions"),
        ({"display_text": "0"}, "0 USD millions"),
        ({"display_text": "-12.5"}, "-12.5 USD millions"),
        ({"display_text": "- 450"}, "- 450 USD millions"),
        ({"display_text": "- 450", "currency": None, "unit": "USD millions"}, "- 450 USD millions"),
        ({"display_text": "1,250.50"}, "1,250.50 USD millions"),
        ({"display_text": "450m", "currency": None, "unit": "USD millions"}, "450m (USD)"),
        ({"display_text": "USD450m"}, "USD450m"),
        ({"unit": "USD millions"}, "450 USD millions"),
        ({"display_text": "4.2", "unit": "x"}, "4.2 x"),
        ({"display_text": "12.5", "unit": "%"}, "12.5 %"),
        ({"display_text": "4.2x", "unit": "x"}, "4.2x"),
        ({"display_text": "12.5%", "unit": "%"}, "12.5%"),
    ):
        visible = _reader_claims([sourced | fields])
        assert f"Issuer A · EBITDA · FY25 · {expected}</li>" in visible

    for fields, expected in (
        ({}, "3.75 x"),
        ({"display_text": "1.1053x", "unit": "ratio"}, "1.1053x"),
        ({"display_text": "1.1053x", "unit": claims.RATIO_UNIT}, "1.1053x"),
    ):
        visible = _reader_claims([derived | {"currency": "USD"} | fields])
        assert f"Issuer A · Net leverage · FY25 · {expected}</li>" in visible

    missing_value = {key: value for key, value in sourced.items() if key != "value"}
    missing_result = {key: value for key, value in derived.items() if key != "result"}
    for invalid in (
        missing_value,
        sourced | {"value": None, "display_text": "   "},
        missing_value | {"display_text": "$450m", "result": "450"},
        missing_result | {"display_text": "3.75x", "value": "3.75"},
    ):
        with pytest.raises(ValueError, match=r"^Missing edition claim value\.$"):
            _reader_claims([invalid])


def test_ex_40b_07_first_read_freezes_author_of_legacy_edition(wave, monkeypatch):
    _activate(wave, monkeypatch)
    path, request = _create(wave)
    edition = wave.post(path + "/publish", request)
    with wave.deps.store.write() as db:
        db.execute("DELETE FROM pub_edition_meta WHERE note_id=?", (edition["id"],))
    with closing(store.open_db(wave.accounts)) as db, db:
        db.execute("UPDATE accounts SET display_name='Legacy Author' WHERE id=?", (wave.owner.id,))
    assert _get(wave, path, token=wave.other)["authorLabel"] == "Legacy Author"
    assert wave.rows("SELECT author_label FROM pub_edition_meta") == [("Legacy Author",)]
    with closing(store.open_db(wave.accounts)) as db, db:
        db.execute("UPDATE accounts SET display_name='Another Name' WHERE id=?", (wave.owner.id,))
    _, payload = _offline(wave, path)
    assert payload["authorLabel"] == "Legacy Author"


def test_ex_40b_07_export_replay_rechecks_restriction_and_revocation(wave, monkeypatch):
    path, _, _, publish, (reader, token), _ = _comparison_audience(wave, monkeypatch)
    wave.post(path + "/publish", publish)
    _offline(wave, path, token=token)
    _set_licences(wave, json.dumps({"run:A1": {"item": "incomplete"}}))
    restricted = wave.post(path + "/export", _REQUEST, token=token, status=403)
    assert restricted["error"] == "export_not_permitted" and not restricted["rights"]["export"]
    _set_licences(wave, "{}")
    _revoke(wave, reader, "ISS-A")
    assert wave.post(path + "/export", _REQUEST, token=token, status=404) == {"error": "not_found"}
    assert wave.rows("SELECT COUNT(*) FROM pub_deliveries") == [(1,)]


@pytest.mark.parametrize(
    "value",
    [
        "/Users/alice/private.doc",
        "/home/alice/private.doc",
        "/private/var/secret",
        "/var/folders/secret",
        r"\\server\share\file",
        "https://example.test/file",
        '{"session_token":"example-value"}',
        '{"cost_usd": 5}',
        "cost_usd=5",
        '{"spend": 12}',
        "api_key=example-value",
        "'authorization': 'example-value'",
    ],
)
def test_ex_40b_07_refuses_nonportable_text_without_recording_export(wave, monkeypatch, value):
    _activate(wave, monkeypatch, include_other=False)
    path, request = _create(wave, text=f"Source is {value}.")
    wave.post(path + "/publish", request)
    assert wave.post(path + "/export", _REQUEST, status=422) == {"error": "non_portable_edition"}
    assert wave.rows("SELECT COUNT(*) FROM pub_deliveries") == [(0,)]


def test_round_two_credit_prose_with_plain_policy_words_exports(wave, monkeypatch):
    _activate(wave, monkeypatch, include_other=False)
    text = (
        "Capital spend: £40m in FY25. Growth capex spend = 4% of sales. "
        "Prior authorization: required."
    )
    path, request = _create(wave, text=text)
    wave.post(path + "/publish", request)
    result, payload = _offline(wave, path)
    assert payload["text"] == text
    assert wave.rows("SELECT export_sha256 FROM pub_deliveries") == [(result["exportSha256"],)]


_NODE_VERIFY = """
const fs = require("node:fs");
const vm = require("node:vm");
const {script, text, digest, rendered, renderedDigest} = JSON.parse(fs.readFileSync(0, "utf8"));
const elements = {
  "edition-payload": {textContent: text},
  "edition-rendered": {textContent: rendered},
  "edition-verify-status": {textContent: ""},
  "edition-modified-copy": {hidden: true},
  "edition-verify-button": {addEventListener() {}},
};
const document = {
  getElementById: (id) => elements[id],
  querySelector: (selector) => ({
    content: selector.includes("edition-rendered") ? renderedDigest : digest,
  }),
};
vm.runInNewContext(script, {document, TextEncoder});
process.stdout.write(JSON.stringify({
  status: elements["edition-verify-status"].textContent,
  hidden: elements["edition-modified-copy"].hidden,
}));
"""


def _rendered_text(html):
    rendered = _RENDERED.search(html)
    assert rendered
    return html_lib.unescape(re.sub(r"<[^>]*>", "", rendered[1]))


def _verify_html(html, *, text=None):
    script = _VERIFY.search(html)
    rendered_digest = _RENDERED_DIGEST.search(html)
    payload_digest = re.search(r'name="edition-payload-sha256" content="([a-f0-9]{64})"', html)
    assert script and rendered_digest and payload_digest
    return _verify(
        script[1],
        _json(html)[0] if text is None else text,
        payload_digest[1],
        _rendered_text(html),
        rendered_digest[1],
    )


def _verify(script, text, digest, rendered, rendered_digest):
    evidence = subprocess.run(
        ["node", "-e", _NODE_VERIFY],
        input=json.dumps(
            {
                "script": script,
                "text": text,
                "digest": digest,
                "rendered": rendered,
                "renderedDigest": rendered_digest,
            }
        ),
        capture_output=True,
        check=True,
        text=True,
        timeout=20,
    )
    return json.loads(evidence.stdout)


_VERIFIED = {"status": "Verified — embedded content matches recorded digest.", "hidden": True}
_MODIFIED = {"status": "", "hidden": False}


@pytest.mark.parametrize(
    ("title", "text", "unchecked"),
    [
        ("Credit view", "Capital spend: £40m in FY25", True),
        ("Capital spend: £40m in FY25", "Maturities staggered.", True),
        ("Credit view", "Maturities staggered.", False),
    ],
)
def test_stage_seven_offline_prose_preserves_quantity_warning(
    wave, monkeypatch, title, text, unchecked
):
    _activate(wave, monkeypatch, include_other=False)
    path, publish = _create(wave, title=title, text=text)
    wave.post(path + "/publish", publish)
    result, _ = _offline(wave, path)
    rendered = _RENDERED.search(result["html"])
    assert rendered
    badge = '<p class="advisory-badge">Analyst prose — unchecked</p>'
    assert (badge in rendered[1]) is unchecked
    if unchecked:
        assert rendered[1].index(badge) < rendered[1].index('<article class="prose">')


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for the JS verifier")
def test_stage_seven_offline_verifier_protects_prose_and_claim_classifications(
    wave, monkeypatch, tmp_path
):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog, include_other=False)
    pin = _indexed_run(wave)
    with closing(open_shared_catalog(catalog)) as db, db:
        _facts(db, pin)
    path, publish = _create(wave, issuer_id="acme", text="Capital spend: £40m in FY25")
    statement = "Management expects a further reduction."
    sourced_and_derived = tuple(
        theme_evidence.ThemeClaim(claim, "id:acme", None, None, None) for claim in _claims(pin)
    )
    accepted = theme_evidence.ThemeClaim(
        claims.Accepted("override", statement, wave.owner.id),
        "id:acme",
        metric="net_leverage",
        period_kind=None,
        period_end=None,
    )
    saved = (*sourced_and_derived, accepted)
    with wave.deps.store.write() as db:
        version_id = db.execute(
            "SELECT id FROM thesis_versions WHERE idea_id=?", (int(path.rsplit("/", 1)[1]),)
        ).fetchone()[0]
        theme_claims.save(db, version_id, saved)
        assert theme_claims.read(db, version_id) == saved
    wave.post(path + "/publish", publish)
    result, _ = _offline(wave, path)
    html = result["html"]
    rendered = _RENDERED.search(html)
    assert rendered
    for label in ("Cited", "Derived", "Analyst"):
        assert f">{label}</span>" in rendered[1]
    assert "acme · leverage · FY26 · 4.2x</li>" in rendered[1]
    assert "acme · leverage · FY26 · 1.1053x</li>" in rendered[1]
    assert statement in rendered[1]
    assert "row-1" not in rendered[1] and "override" not in rendered[1]
    assert _verify_html(html) == _VERIFIED
    for label in ("Analyst prose — unchecked", "Analyst prose — unchecked · advisory"):
        original = f">{label}</p>"
        assert original in rendered[1]
        altered = html.replace(original, ">Checked figure</p>", 1)
        assert altered != html and _json(altered) == _json(html)
        assert _verify_html(altered) == _MODIFIED


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for the JS verifier")
def test_ex_40b_07_embedded_verifier_detects_payload_tampering(wave, monkeypatch):
    _activate(wave, monkeypatch, include_other=False)
    path, publish = _create(wave, text="Résumé — coverage is 4.20× <screen> & findings.")
    wave.post(path + "/publish", publish)
    result, _ = _offline(wave, path)
    html = result["html"]
    assert "Modified copy — embedded content does not match the recorded digest." in html
    encoded, _ = _json(html)
    altered = encoded.replace("4.20", "4.21", 1)
    assert altered != encoded
    assert _verify_html(html) == _VERIFIED
    assert _verify_html(html, text=altered) == _MODIFIED


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for the JS verifier")
def test_round_one_embedded_verifier_detects_visible_cell_tampering(wave, monkeypatch):
    path, note, _, _ = _comparison_note(wave, monkeypatch, variant="joint", public=True)
    wave.post(path + "/publish", {"rev": note["rev"], "eligible_rows_only": True})
    result, _ = _offline(wave, path)
    html = result["html"]
    altered = html.replace("<td>4.2x</td>", "<td>9.2x</td>", 1)
    assert altered != html and _json(altered) == _json(html)
    assert _verify_html(html) == _VERIFIED
    assert _verify_html(altered) == _MODIFIED


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for the JS verifier")
@pytest.mark.parametrize("length", [55, 56, 64])
def test_round_one_embedded_sha256_matches_utf8_padding_boundaries(length):
    from deploy_workflow.iq.edition_export_html import _VERIFY as script

    text = "é—🙂" + "a" * (length - 9)
    encoded = text.encode("utf-8")
    assert len(encoded) == length
    digest = sha256(encoded).hexdigest()
    assert _verify(script, text, digest, text, digest) == _VERIFIED
