"""Independent checks against frozen EX-50D-01 through EX-50D-06."""

import json
import socket
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime
from functools import partial
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_iq_10b_e2e_controls import wave as wave
from test_iq_40a_publication_authority import _create
from test_iq_40d_routes import _register_pair
from test_iq_40d_routes import live as live
from test_iq_50a_registry_rights import DEFINITION, NOW, _checks
from test_iq_50a_registry_rights import registry as registry

from deploy_workflow.accounts import store as account_store
from deploy_workflow.iq import connector_observations, connectors, sec_filings
from deploy_workflow.run_start import public_sources
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import Authority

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
    return sec_filings.SecView(_instant(cutoff), NOW, _public_rights)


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
        row["accession"] == _CZR_ORIGINAL and row["filed"] == "2024-07-02"
        for row in after["rows"]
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
    return sec_filings.ArchivedBody(
        accession,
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


def _filing_policy(registry, filed: sec_filings.SecFiling, accounts_dir: Path):
    host, reader, change, admin_id = registry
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
        "source_class": "sec_filings",
        "cutoff_policy": "accepted_utc_inclusive",
        "fields": [field],
    }
    change(connectors.register_connector, 0, definition=definition)
    change(connectors.validate_connector, 1, checks=_checks(admin_id))
    change(connectors.approve_connector, 2)
    observation = connector_observations.ConnectorObservation(
        connector_id="active",
        descriptor_version=1,
        observation_id=filed.accession,
        field_id="filing_form",
        issuer_id="acme",
        raw_issuer="Acme",
        perimeter="Issuer",
        period=filed.report_date,
        source_locator=_SYNTHETIC_LINK,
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
    with closing(account_store.open_db(accounts_dir, create=False)) as accounts:
        admin = account_store.account_by_id(accounts, admin_id)
    assert admin is not None
    connector_observations.record_observation(host, actor=admin, observation=observation, now=NOW)
    lookup = partial(
        connector_observations.resolve_observation,
        host,
        actor=reader,
        connector_id="active",
        authority=Authority("1", 0, NOW, frozenset()),
        requested_use="display",
    )
    return lambda filing, now: lookup(observation_id=filing.accession, now=now).rights


def test_reopen_revalidates_cutoff_and_live_access(synthetic, registry, tmp_path) -> None:
    """EX-50D-06 [SYNTHETIC-UNIT], backed by a real connector suspension."""
    first = synthetic.open_accession(_AMENDMENT, _view())
    view = replace(_view(), rights_for=_filing_policy(registry, first, tmp_path / "accounts"))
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


@pytest.mark.parametrize("right", ["retention", "quote"])
def test_add_to_enforces_retention_and_quote(synthetic, right) -> None:
    """EX-50D-06 [SYNTHETIC-UNIT], operation-specific live rights."""
    view = _view()

    def narrowed(filing, now):
        return replace(view.rights_for(filing, now), **{right: False})

    limited = replace(view, rights_for=narrowed)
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
