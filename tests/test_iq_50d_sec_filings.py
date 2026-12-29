"""Independent checks against frozen EX-50D-01 through EX-50D-06."""

import json
import socket
from contextlib import closing, nullcontext
from dataclasses import replace
from datetime import date, datetime
from functools import partial
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection
from typing import Unpack
from unittest.mock import Mock

import pytest
from test_iq_10b_e2e_controls import wave
from test_iq_40a_publication_authority import _create
from test_iq_40d_routes import _register_pair, live
from test_iq_50a_registry_rights import DEFINITION, NOW, _checks, registry

from deploy_workflow.iq import connector_observations, connectors, sec_filings
from deploy_workflow.run_start import public_sources
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
)
from deploy_workflow.storage_core.host_private import open_host_private

__all__ = ["live", "registry", "wave"]

_CZR = Path(__file__).parent / "fixtures" / "sec-edgar" / "czr-submissions.json"
_CZR_DIGEST = "c0408af58f780bf371ecd264b4eb3f04b8cacea7c68dcb0905a7db433b2c3923"
_CZR_ORIGINAL = "0001590895-24-000109"
_CZR_AMENDMENT = "0001193125-24-188940"
_CZR_FUTURE = "0001590895-26-000032"
_CZR_ROWS = (_CZR_ORIGINAL, _CZR_AMENDMENT, _CZR_FUTURE)
_CZR_LINK = "https://www.sec.gov/Archives/edgar/data/1590895/000119312524188940/d874232d8ka.htm"
_CIK = "0009990001"
_ORIGINAL = "0009990001-26-000010"
_AMENDMENT = "0009990001-26-000042"
_MISSING = "0009990001-26-000099"
_ACCEPTED_ORIGINAL = "2026-02-20T21:14:03Z"
_ACCEPTED_AMENDMENT = "2026-03-15T16:45:12Z"
_EARLY = "2026-03-01T00:00:00Z"
_LATE = "2026-03-20T00:00:00Z"
_SYNTHETIC_LINK = "https://www.sec.gov/Archives/edgar/data/9990001/000999000126000042/revised.htm"
_BEFORE = b"Debt due in 2031 was $450 million."
_AFTER = b"Debt due in 2031 was $540 million."
_HTML_START = b'<html><body><p id="debt">'
_HTML_END = b"</p></body></html>"
_TERMS_COUNT = "SELECT count(*) FROM review_events WHERE trigger_kind='executed_terms'"


def _instant(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _public_rights(_filing: sec_filings.SecFiling, _now: datetime) -> connectors.ConnectorRights:
    return connectors.ConnectorRights(display=True, retention=True, quote=True)


def _view(cutoff: str = _LATE) -> sec_filings.SecView:
    snapshot = partial(nullcontext, _public_rights)
    return sec_filings.SecView(_instant(cutoff), NOW, snapshot)


def _ids(rows: tuple[sec_filings.SecFiling, ...]) -> tuple[str, ...]:
    return tuple(row.accession for row in rows)


def _unavailable(call, *args, **kwargs) -> None:
    error = pytest.raises(sec_filings.SecAccessError, call, *args, **kwargs)
    assert (error.value.status, error.value.code, error.value.args) == (
        404,
        "unavailable",
        ("unavailable",),
    )


@pytest.fixture
def czr_bytes() -> bytes:
    data = _CZR.read_bytes()
    assert sha256(data).hexdigest() == _CZR_DIGEST
    return data


@pytest.mark.parametrize(
    ("cutoff", "expected"),
    [
        ("2024-07-01T23:46:36Z", ()),
        ("2024-07-01T23:46:37Z", (_CZR_ORIGINAL,)),
        ("2024-07-30T20:51:30Z", (_CZR_ORIGINAL,)),
        ("2024-07-30T20:51:31Z", (_CZR_ORIGINAL, _CZR_AMENDMENT)),
        ("2024-07-30T20:51:32Z", (_CZR_ORIGINAL, _CZR_AMENDMENT)),
    ],
)
def test_czr_inclusive_acceptance(czr_bytes, cutoff, expected) -> None:
    """EX-50D-01 [RETAINED-PUBLIC-METADATA]."""
    index = sec_filings.SecFilings(json.loads(czr_bytes))
    view = _view(cutoff)
    assert index.time_basis == "Accepted by SEC (UTC)"
    assert _ids(index.list_filings(view, accessions=_CZR_ROWS)) == expected
    assert _ids(index.list_filings(view, accessions=_CZR_ROWS, search="8-k")) == expected
    _unavailable(index.open_accession, _CZR_FUTURE, view)
    if _CZR_ORIGINAL in expected:
        original = index.open_accession(_CZR_ORIGINAL, view)
        assert (original.form, original.filing_date, original.accepted_utc) == (
            "8-K",
            date(2024, 7, 2),
            _instant("2024-07-01T23:46:37Z"),
        )
        assert original.items == ("5.02", "7.01", "9.01")
    else:
        _unavailable(index.open_accession, _CZR_ORIGINAL, view)
    if _CZR_AMENDMENT not in expected:
        _unavailable(index.open_accession, _CZR_AMENDMENT, view)
        _unavailable(index.open_link, _CZR_LINK, view)
    else:
        changed = index.open_accession(_CZR_AMENDMENT, view)
        assert (changed.form, changed.filing_date, changed.accepted_utc) == (
            "8-K/A",
            date(2024, 7, 30),
            _instant("2024-07-30T20:51:31Z"),
        )
        assert index.open_link(_CZR_LINK, view) == changed


def test_legacy_date_cutoff_still_excludes_july_second(czr_bytes, tmp_path, monkeypatch) -> None:
    """EX-50D-01 [RETAINED-PUBLIC-METADATA], legacy date-level control."""
    desk = public_sources.Desk(tmp_path)

    def retained(request_desk, url, _kind):
        assert request_desk is desk
        assert url == "https://data.sec.gov/submissions/CIK0001590895.json"
        return czr_bytes

    monkeypatch.setattr(public_sources, "_get", retained)
    before = public_sources.filings_of(desk, "0001590895", date(2024, 7, 1))
    after = public_sources.filings_of(desk, "0001590895", date(2024, 7, 2))
    assert _CZR_ORIGINAL not in {row["accession"] for row in before["rows"]}
    assert any(
        row["accession"] == _CZR_ORIGINAL and row["filed"] == "2024-07-02" for row in after["rows"]
    )


def test_czr_metadata_cannot_supply_amendment_passages(czr_bytes) -> None:
    """EX-50D-02 [RETAINED-PUBLIC-METADATA]."""
    index = sec_filings.SecFilings(json.loads(czr_bytes))
    result = index.compare_amendment(_CZR_ORIGINAL, _CZR_AMENDMENT, _view())
    assert result.status == "amendment_bodies_unavailable"
    assert result.passages is None


def test_czr_missing_and_blank_acceptance_are_distinct(czr_bytes) -> None:
    """EX-50D-03(a/b) [SYNTHETIC-UNIT] edits a disposable copy of retained metadata."""
    doc = json.loads(czr_bytes)
    rows = doc["filings"]["recent"]
    times = rows["acceptanceDateTime"]
    position = rows["accessionNumber"].index(_CZR_ORIGINAL)
    del times[position]
    with pytest.raises(sec_filings.SecSubmissionsError, match="^misaligned_acceptance_column$"):
        sec_filings.SecFilings(doc)
    times.insert(position, "")
    view = _view("2024-07-30T20:51:31Z")
    index = sec_filings.SecFilings(doc)
    assert _ids(index.list_filings(view, accessions=_CZR_ROWS)) == (_CZR_AMENDMENT,)
    _unavailable(index.open_accession, _CZR_ORIGINAL, view)
    assert index.open_accession(_CZR_AMENDMENT, view).accepted_utc == view.cutoff_utc


@pytest.mark.parametrize("reverse", [False, True], ids=["forward", "reversed"])
@pytest.mark.parametrize(
    ("column", "conflict"),
    [("acceptanceDateTime", "2024-07-01T23:46:38Z"), ("filmNumber", "999"), ("isXBRL", True)],
)
def test_czr_conflicting_accession_in_both_orders(czr_bytes, column, conflict, reverse) -> None:
    """EX-50D-03(c) [SYNTHETIC-UNIT] edits a disposable copy of retained metadata."""
    doc = json.loads(czr_bytes)
    rows = doc["filings"]["recent"]
    position = rows["accessionNumber"].index(_CZR_ORIGINAL)
    for values in rows.values():
        values.append(values[position])
    assert _ids(sec_filings.SecFilings(doc).list_filings(_view(), accessions=[_CZR_ORIGINAL])) == (
        _CZR_ORIGINAL,
    )
    rows[column][-1] = conflict
    if reverse:
        for values in rows.values():
            values.reverse()
    with pytest.raises(sec_filings.SecSubmissionsError, match="^conflicting_accession$"):
        sec_filings.SecFilings(doc)


@pytest.fixture
def synthetic() -> sec_filings.SecFilings:
    """[SYNTHETIC-UNIT] CIK 0009990001, a fictional registrant."""
    return sec_filings.SecFilings(
        {
            "cik": _CIK,
            "name": "Synthetic Acme",
            "filings": {
                "recent": {
                    "accessionNumber": [_ORIGINAL, _AMENDMENT],
                    "acceptanceDateTime": [_ACCEPTED_ORIGINAL, _ACCEPTED_AMENDMENT],
                    "form": ["10-K", "10-K/A"],
                    "filingDate": ["2026-02-20", "2026-03-16"],
                    "reportDate": ["2025-12-31", "2025-12-31"],
                    "primaryDocument": ["original.htm", "revised.htm"],
                }
            },
        }
    )


def _archive(accession: str, footnote: bytes) -> sec_filings.ArchivedBody:
    body = _HTML_START + footnote + _HTML_END
    start = len(_HTML_START)
    original = _ORIGINAL if accession == _AMENDMENT else None
    document = "revised.htm" if accession == _AMENDMENT else "original.htm"
    return sec_filings.ArchivedBody(
        accession,
        document,
        body,
        sha256(body).hexdigest(),
        "Debt footnote",
        (start, start + len(footnote)),
        original,
    )


def test_verified_amendment_passages_keep_older_view(synthetic) -> None:
    """EX-50D-04 [SYNTHETIC-UNIT], CIK 0009990001."""
    before = synthetic.list_filings(_view(_EARLY))
    assert _ids(before) == (_ORIGINAL,)
    original, changed = _archive(_ORIGINAL, _BEFORE), _archive(_AMENDMENT, _AFTER)
    synthetic.ingest_archived_body(original)
    with pytest.raises(sec_filings.SecSubmissionsError, match="^invalid_archived_body$"):
        synthetic.ingest_archived_body(replace(changed, body=changed.body.replace(b"540", b"999")))
    assert synthetic.compare_amendment(_ORIGINAL, _AMENDMENT, _view()).passages is None
    synthetic.ingest_archived_body(changed)
    assert _ids(synthetic.list_filings(_view())) == (_ORIGINAL, _AMENDMENT)
    result = synthetic.compare_amendment(_ORIGINAL, _AMENDMENT, _view())
    assert result.status == "changed"
    assert result.passages is not None
    old, new = result.passages
    assert (old.accession, new.accession) == (_ORIGINAL, _AMENDMENT)
    assert (old.sha256, new.sha256) == (
        "b752d71333b190b6076a701cde2729118378dbfbcd60b9b874444ab220633277",
        "5513aa7963c8eaa4ab50802162ec7d7f8444253c3862ea1ea1c41b347c866fba",
    )
    assert (old.text, new.text) == (
        "Debt due in 2031 was $450 million.",
        "Debt due in 2031 was $540 million.",
    )
    assert (old.locator, new.locator) == ("Debt footnote", "Debt footnote")
    archive_root = "https://www.sec.gov/Archives/edgar/data/9990001"
    assert old.citation == f"{archive_root}/000999000126000010/original.htm#bytes=25-58"
    assert new.citation == _SYNTHETIC_LINK + "#bytes=25-58"
    assert synthetic.list_filings(_view(_EARLY)) == before
    _unavailable(synthetic.compare_amendment, _ORIGINAL, _AMENDMENT, _view(_EARLY))


def test_matching_period_does_not_establish_amendment_link(synthetic) -> None:
    """EX-50D-04 [SYNTHETIC-UNIT], digest alone confers no linkage."""
    synthetic.ingest_archived_body(_archive(_ORIGINAL, _BEFORE))
    body = replace(_archive(_AMENDMENT, _AFTER), original_accession=None)
    synthetic.ingest_archived_body(body)
    result = synthetic.compare_amendment(_ORIGINAL, _AMENDMENT, _view())
    assert result.status == "amendment_link_unverified"
    assert result.passages is None


@pytest.fixture
def archived_pair(synthetic: sec_filings.SecFilings) -> sec_filings.SecFilings:
    synthetic.ingest_archived_body(_archive(_ORIGINAL, _BEFORE))
    synthetic.ingest_archived_body(_archive(_AMENDMENT, _AFTER))
    return synthetic


@pytest.mark.parametrize("accession", [_ORIGINAL, _AMENDMENT])
@pytest.mark.parametrize("restriction", ["retention", "quote", "expiry"])
def test_comparison_requires_both_excerpt_rights(
    archived_pair: sec_filings.SecFilings, accession: str, restriction: str
) -> None:
    view = _view()

    def rights(row: sec_filings.SecFiling, now: datetime) -> connectors.ConnectorRights:
        if row.accession != accession:
            return _public_rights(row, now)
        policy = {"display": True, "retention": True, "quote": True}
        if restriction == "expiry":
            return connectors.ConnectorRights.from_policy(
                policy | {"retention_expires_at": NOW.isoformat()}, now=now
            )
        return connectors.ConnectorRights.from_policy(policy | {restriction: False})

    limited = replace(view, rights_snapshot=lambda: nullcontext(rights))
    assert archived_pair.open_accession(accession, limited).accession == accession
    _unavailable(archived_pair.compare_amendment, _ORIGINAL, _AMENDMENT, limited)


def test_archive_rejects_same_accession_exhibit(
    synthetic: sec_filings.SecFilings,
) -> None:
    original = _archive(_ORIGINAL, _BEFORE)
    exhibit = replace(_archive(_ORIGINAL, b"Press release"), document="ex99-1.htm")
    with pytest.raises(
        sec_filings.SecSubmissionsError,
        match="^invalid_archived_body$",
    ):
        synthetic.ingest_archived_body(exhibit)
    synthetic.ingest_archived_body(_archive(_AMENDMENT, _AFTER))
    assert synthetic.compare_amendment(_ORIGINAL, _AMENDMENT, _view()).passages is None
    synthetic.ingest_archived_body(original)
    result = synthetic.compare_amendment(_ORIGINAL, _AMENDMENT, _view())
    assert result.passages is not None
    assert result.passages[0].citation.endswith("/original.htm#bytes=25-58")


def test_sec_amendment_is_not_an_admin_verified_terms_replacement(synthetic, live) -> None:
    """EX-50D-05 [CONTROLLED-OFFLINE-FIXTURE], with a [SYNTHETIC-UNIT] SEC archive."""
    _pre, _alias, replacement = _register_pair(live)
    path, request = _create(live, issuer_id="acme")
    pin = {
        "doc_id": replacement["preliminary_doc_id"],
        "role": "current_basis",
        "operation_id": "pin",
        "expected_rev": request["rev"],
    }
    revision = live.post(path + "/doc-pins", pin)["rev"]
    published = live.post(path + "/publish", request | {"rev": revision})
    assert published["publicationStatus"] == "published"
    assert live.call("GET", "/iq" + path + "/doc-pins")["pins"][0]["docId"] == pin["doc_id"]
    assert live.rows(_TERMS_COUNT) == [(0,)]
    synthetic.ingest_archived_body(_archive(_ORIGINAL, _BEFORE))
    synthetic.ingest_archived_body(_archive(_AMENDMENT, _AFTER))
    assert synthetic.compare_amendment(_ORIGINAL, _AMENDMENT, _view()).status == "changed"
    assert live.rows("SELECT count(*) FROM doc_replacements") == [(0,)]
    assert live.rows(_TERMS_COUNT) == [(0,)]
    live.post("/admin/monitoring/status", {"action": "run", "job_name": "executed_terms"})
    assert live.rows(_TERMS_COUNT) == [(0,)]
    live.post("/doc-replacements", replacement)
    assert live.rows(_TERMS_COUNT) == [(1,)]


def _filing_policy(registry, *filings: sec_filings.SecFiling, source_class: str = "sec_filings"):
    host, reader, change, admin = registry
    field = DEFINITION["fields"][0] | {
        "field_id": "filing_form",
        "label": "Form",
        "unit": "form",
        "currency": None,
        "definition": "SEC form",
        "value_kind": "text",
    }
    definition = DEFINITION | {
        "display_name": "Archived SEC filings",
        "source_class": source_class,
        "cutoff_policy": "accepted_utc_inclusive",
        "fields": [field],
    }
    change(connectors.register_connector, 0, definition=definition)
    change(connectors.validate_connector, 1, checks=_checks(admin.id))
    change(connectors.approve_connector, 2)
    for filing in filings:
        observation = _filing_observation(filing)
        connector_observations.record_observation(
            host, actor=admin, observation=observation, now=NOW
        )
    return partial(
        sec_filings.connector_filing_rights,
        host,
        actor=reader,
        connector_id="active",
        authority=Authority("1", 0, NOW, frozenset()),
    )


def _filing_observation(
    filed: sec_filings.SecFiling,
) -> connector_observations.ConnectorObservation:
    issuer = "other" if filed.accession == _ORIGINAL else "acme"
    path = filed._archive_path(filed.primary_document)
    return connector_observations.ConnectorObservation(
        connector_id="active",
        descriptor_version=1,
        observation_id=filed.accession,
        field_id="filing_form",
        issuer_id=issuer,
        raw_issuer=issuer,
        perimeter="Issuer",
        period=filed.report_date,
        source_locator=f"https://www.sec.gov{path}",
        value_text=filed.form,
        display_text=filed.form,
        unit="form",
        scale="1",
        currency=None,
        definition="SEC form",
        limitations="Offline fixture",
        observation_time=NOW,
        publication_time=filed.accepted_utc,
        release_vintage=None,
        ingestion_time=NOW,
    )


@pytest.mark.parametrize("period_format", ("%Y-%m-%d", "%Y%m%d"))
def test_reopen_revalidates_cutoff_and_live_access(synthetic, registry, period_format) -> None:
    """EX-50D-06 [SYNTHETIC-UNIT], backed by a real connector suspension."""
    first = synthetic.open_accession(_AMENDMENT, _view())
    period = date.fromisoformat(first.report_date).strftime(period_format)
    snapshot = _filing_policy(registry, replace(first, report_date=period))
    view = replace(_view(), rights_snapshot=snapshot)
    assert _ids(synthetic.list_filings(view, search=_AMENDMENT)) == (_AMENDMENT,)
    assert synthetic.open_link(_SYNTHETIC_LINK, view) == first
    for use in ("display", "cache", "add_to"):
        assert synthetic.open_accession(_AMENDMENT, view, use=use) == first
    early = replace(view, cutoff_utc=_instant(_EARLY))
    _, _, change, _ = registry
    assert synthetic.list_filings(early, search=_AMENDMENT) == ()
    _unavailable(synthetic.open_link, _SYNTHETIC_LINK, early)
    for use in ("display", "cache", "add_to"):
        _unavailable(synthetic.open_accession, _AMENDMENT, early, use=use)
    change(connectors.suspend_connector, 3)
    assert synthetic.list_filings(view, search=_AMENDMENT) == ()
    _unavailable(synthetic.open_link, _SYNTHETIC_LINK, view)
    for use in ("display", "cache", "add_to"):
        _unavailable(synthetic.open_accession, _MISSING, view, use=use)
        _unavailable(synthetic.open_accession, _AMENDMENT, view, use=use)


@pytest.mark.parametrize(
    ("metadata", "source_class"),
    [
        ({"accepted_utc": _instant(_ACCEPTED_ORIGINAL)}, "sec_filings"),
        ({"primary_document": "different.htm"}, "sec_filings"),
        ({"form": "10-Q"}, "sec_filings"),
        ({"report_date": "2024-09-30"}, "sec_filings"),
        ({"report_date": ""}, "sec_filings"),
        ({}, "internal_documents"),
    ],
)
def test_inconsistent_observation_cannot_authorize_filing(
    synthetic, registry, metadata, source_class
) -> None:
    indexed = synthetic.open_accession(_AMENDMENT, _view())
    snapshot = _filing_policy(registry, replace(indexed, **metadata), source_class=source_class)
    view = replace(_view(), rights_snapshot=snapshot)
    assert synthetic.list_filings(view) == ()
    _unavailable(synthetic.open_link, _SYNTHETIC_LINK, view)
    for use in ("display", "cache", "add_to"):
        _unavailable(synthetic.open_accession, _AMENDMENT, view, use=use)


def test_comparison_pins_authority_and_registry(
    archived_pair: sec_filings.SecFilings, registry, tmp_path: Path, monkeypatch
) -> None:
    view = _view()
    filings = archived_pair.list_filings(view)
    snapshot = _filing_policy(registry, *filings)
    _, reader, _, admin = registry
    initial = Authority("1", 0, NOW, frozenset({(reader.id, "acme")}))
    updated = replace(initial, revision="2", revoked_grants=frozenset())
    authority = Mock(side_effect=[initial, updated])
    resolve = connector_observations.resolve_observation
    checked: list[tuple[str, datetime, connectors.AuthoritySource]] = []

    def switch_after_first(
        host: Connection,
        *,
        requested_use: str,
        **lookup: Unpack[connector_observations.ObservationScope],
    ) -> connector_observations.ConnectorObservation:
        assert host.in_transaction
        checked.append((lookup["observation_id"], lookup["now"], lookup["authority"]))
        saved = resolve(host, requested_use=requested_use, **lookup)
        if lookup["observation_id"] == _ORIGINAL:
            with closing(open_host_private(tmp_path / "host")) as writer:
                connectors.suspend_connector(
                    writer,
                    actor=admin,
                    connector_id="active",
                    now=NOW,
                    expected_rev=3,
                    operation_id="during-comparison",
                )
            sql = "SELECT status FROM connector_state WHERE connector_id='active'"
            assert host.execute(sql).fetchone()[0] == "approved"
        return saved

    monkeypatch.setattr(sec_filings, "resolve_observation", switch_after_first)
    limited = replace(view, rights_snapshot=partial(snapshot, authority=authority))
    _unavailable(archived_pair.compare_amendment, _ORIGINAL, _AMENDMENT, limited)
    assert checked == [(_ORIGINAL, NOW, initial), (_AMENDMENT, NOW, initial)]
    authority.assert_called_once_with()
    _unavailable(archived_pair.open_accession, _AMENDMENT, limited)


def test_authority_outage_propagates_and_recovers(
    archived_pair: sec_filings.SecFilings, registry
) -> None:
    view = _view()
    filings = archived_pair.list_filings(view)
    snapshot = _filing_policy(registry, *filings)
    recovered = Authority("1", 0, NOW, frozenset())
    authority = Mock(side_effect=[AuthorityUnavailableError("offline"), recovered])
    view = replace(view, rights_snapshot=partial(snapshot, authority=authority))
    with pytest.raises(connectors.ConnectorUnavailable) as outage:
        archived_pair.compare_amendment(_ORIGINAL, _AMENDMENT, view)
    assert (outage.value.status, str(outage.value)) == (503, "unavailable")
    result = archived_pair.compare_amendment(_ORIGINAL, _AMENDMENT, view)
    assert result.status == "changed"


def test_resolver_outage_propagates(synthetic: sec_filings.SecFilings) -> None:
    rights = _public_rights(synthetic.open_accession(_ORIGINAL, _view()), NOW)
    resolve = Mock(side_effect=[connectors.ConnectorUnavailable(), rights])
    view = replace(_view(), rights_snapshot=lambda: nullcontext(resolve))
    with pytest.raises(connectors.ConnectorUnavailable, match="^unavailable$"):
        synthetic.open_accession(_ORIGINAL, view)
    assert synthetic.open_accession(_ORIGINAL, view).accession == _ORIGINAL


def test_unexpected_connector_failure_is_sanitized(
    synthetic: sec_filings.SecFilings, caplog: pytest.LogCaptureFixture
) -> None:
    error = connectors.ConnectorError(500, "internal", "private filing path")
    failed = Mock(side_effect=error)
    view = replace(_view(), rights_snapshot=lambda: nullcontext(failed))
    with pytest.raises(connectors.ConnectorUnavailable, match="^unavailable$"):
        synthetic.open_accession(_ORIGINAL, view)
    assert "SEC filing authorization failed" in caplog.text
    assert "private filing path" not in caplog.text


@pytest.mark.parametrize("right", ["retention", "quote"])
def test_add_to_enforces_retention_and_quote(synthetic, right) -> None:
    """EX-50D-06 [SYNTHETIC-UNIT], operation-specific live rights."""
    view = _view()

    def narrowed(filing, now):
        return replace(_public_rights(filing, now), **{right: False})

    limited = replace(view, rights_snapshot=lambda: nullcontext(narrowed))
    assert synthetic.open_accession(_AMENDMENT, limited).form == "10-K/A"
    _unavailable(synthetic.open_accession, _AMENDMENT, limited, use="add_to")
    if right == "retention":
        _unavailable(synthetic.open_accession, _AMENDMENT, limited, use="cache")
    else:
        assert synthetic.open_accession(_AMENDMENT, limited, use="cache").form == "10-K/A"


def test_offline_refusals_never_enter_outbound_paths(synthetic, monkeypatch) -> None:
    """EX-50D-06 [SYNTHETIC-UNIT], with fail-if-called outbound tripwires."""
    tripwire = Mock(side_effect=AssertionError("offline filings reached an outbound dependency"))
    for module, name in (
        (public_sources, "_contact"),
        (signal_store, "open_db"),
        (socket, "create_connection"),
        (socket, "getaddrinfo"),
        (socket, "socket"),
    ):
        monkeypatch.setattr(module, name, tripwire)
    view = _view()
    disguised = _SYNTHETIC_LINK.replace("www.sec.gov", "www.sec.gov@untrusted.example")
    for url, options, code in (
        (_SYNTHETIC_LINK.replace("www.sec.gov", "untrusted.example"), {}, "sec_refused"),
        (disguised, {}, "sec_refused"),
        (_SYNTHETIC_LINK, {"archived_status": 302}, "redirect_refused"),
        (_SYNTHETIC_LINK, {"fetch": True}, "sec_refused"),
    ):
        error = pytest.raises(sec_filings.SecAccessError, synthetic.open_link, url, view, **options)
        assert error.value.code == code
    _unavailable(synthetic.open_accession, _MISSING, view)
    unknown = _SYNTHETIC_LINK.replace("000999000126000042", "000999000126000099")
    _unavailable(synthetic.open_link, unknown, view)
    _unavailable(synthetic.open_link, _SYNTHETIC_LINK.replace("revised.htm", "unlisted.htm"), view)
    future = replace(view, now_utc=_instant("2026-03-15T16:45:11Z"))
    _unavailable(synthetic.open_accession, _AMENDMENT, future)
    _unavailable(synthetic.open_link, _SYNTHETIC_LINK, future)
    assert _ids(synthetic.list_filings(future)) == (_ORIGINAL,)
    now = replace(view, now_utc=_instant(_ACCEPTED_AMENDMENT))
    assert synthetic.open_accession(_AMENDMENT, now).accepted_utc == now.now_utc
    tripwire.assert_not_called()
