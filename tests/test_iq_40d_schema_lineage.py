"""Frozen 40D-E comparisons against the IQ store and durable host receipts."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from inspect import signature
from pathlib import Path

import pytest

from deploy_workflow.iq import install, monitoring_schema, notes_schema, publications_schema, store
from deploy_workflow.iq import monitoring_lineage as lineage
from deploy_workflow.iq.thesis import FAMILY as THESIS_FAMILY
from deploy_workflow.storage_core.host_private import open_host_private

_PIN = lineage.FrozenDocPin("exec", "acme", "bond", "current_basis", "claim")
_CHECK = lineage.RevisionCheck(1, "signal_spread", "acme", "bond", "exec", "pre", "claim", 2, 7)
_INVALID = (False, "invalid_successor")
_DOC_DIGESTS = {"run_digest": "a" * 64, "doc_sha256": "b" * 64}
type _Dbs = tuple[sqlite3.Connection, sqlite3.Connection]
type _Pins = tuple[lineage.FrozenDocPin, ...]


@pytest.fixture
def iq_path(tmp_path: Path) -> Path:
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    for family in (THESIS_FAMILY, notes_schema.FAMILY, publications_schema.FAMILY):
        install.ensure(tmp_path, family)
    return tmp_path / store.FILE


@pytest.fixture
def dbs(iq_path: Path) -> Iterator[_Dbs]:
    install.ensure(iq_path.parent, monitoring_schema.FAMILY)
    host_dir = iq_path.parent / "host"
    with install.connect(iq_path) as iq, closing(open_host_private(host_dir)) as host:
        yield iq, host


def _edition(iq: sqlite3.Connection, note: int, parent: int | None, status: str) -> None:
    iq.execute("INSERT INTO ideas VALUES (?, 7, 'Terms', '[]', 'draft', 1, 't', 't')", (note,))
    iq.execute(
        """INSERT INTO research_notes
           (idea_id, note_kind, mnpi_label, owner_id, status, supersedes_id, created_at, updated_at)
           VALUES (?, 'note', 'public', 7, ?, ?, 'draft', 'edit')""",
        (note, status, parent),
    )
    iq.executemany(
        "INSERT INTO thesis_versions VALUES (NULL, ?, ?, 'Terms', '[\"acme\"]', ?)",
        [(note, 1, "2026-12-05"), (note, 2, "2026-12-02")],
    )


def _receipt(host: sqlite3.Connection, note: int) -> None:
    host.execute("INSERT INTO note_publications VALUES (?, '2026-12-04')", (note,))


def _pub(iq: sqlite3.Connection, status: str) -> None:
    iq.execute(
        """INSERT INTO pub_operations VALUES
           ('op', 2, 7, 1, '[]', 0, 'policy', 'content', 'payload', '[]', '{}', '[]', ?,
            '2026-12-03', 'created', 'updated')""",
        (status,),
    )


def test_monitoring_install(iq_path: Path) -> None:
    with install.connect(iq_path) as iq:
        assert not monitoring_schema.has_monitoring_tables(iq)
    install.ensure(iq_path.parent, monitoring_schema.FAMILY)
    with install.connect(iq_path) as iq:
        assert monitoring_schema.has_monitoring_tables(iq)
        iq.execute("DROP TABLE monitoring_jobs")
        assert not monitoring_schema.has_monitoring_tables(iq)


def _doc(iq: sqlite3.Connection, doc: str | None = "exec", **changes: object) -> None:
    fields = {"stage": "executed", "mnpi_label": "public", "raw_issuer": "ACME"}
    iq.execute(
        """INSERT INTO doc_versions VALUES
           (:id, :key, 'acme', :raw_issuer, 'bond', :stage, 'release', 'run', :run_digest,
            :doc_sha256, '/evidence', :mnpi_label, NULL, 'source', 'Terms', 7, 'verified')""",
        fields | _DOC_DIGESTS | changes | {"id": doc, "key": f"canon-{doc}"},
    )


@pytest.mark.parametrize("field", ("doc", "stage", "mnpi_label", "raw_issuer", *_DOC_DIGESTS))
def test_doc_columns(dbs: _Dbs, field: str) -> None:
    iq, _ = dbs
    invalid = (None, "a" * 63, "B" * 64) if field in _DOC_DIGESTS else (None,)
    missing = r"NOT NULL.*doc_versions\.doc_id" if field == "doc" else "NOT NULL"
    for value in invalid:
        with pytest.raises(sqlite3.IntegrityError, match=missing if value is None else "CHECK"):
            _doc(iq, **{field: value})


def test_doc_identity_and_current_basis(dbs: _Dbs) -> None:
    iq, _ = dbs
    _edition(iq, 1, None, "published")
    _doc(iq)
    with pytest.raises(sqlite3.IntegrityError, match="doc_versions.stage, doc_versions.doc_sha256"):
        _doc(iq, "copy")
    _doc(iq, "pre", stage="preliminary")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        iq.execute("INSERT INTO doc_replacements VALUES ('r','acme','bond','exec','exec','s',7,'t')")
    sql = "INSERT INTO note_doc_pins VALUES (1, ?, 'acme', 'bond', ?, NULL, 'pinned')"
    iq.execute(sql, ("exec", "current_basis"))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        iq.execute(sql, ("pre", "current_basis"))
    iq.execute(sql, ("pre", "historical_comparison"))


@pytest.mark.parametrize(
    ("event", "status", "error"), [(None, "open", "NOT NULL"), ("e", "revised", "CHECK")]
)
def test_review_constraints(dbs: _Dbs, event: str | None, status: str, error: str) -> None:
    iq, _ = dbs
    _edition(iq, 1, None, "published")
    with pytest.raises(sqlite3.IntegrityError, match=error):
        iq.execute(
            """INSERT INTO review_events
               (event_id, lineage_root_id, origin_note_id, current_note_id, trigger_kind,
                idempotency_key, issuer_id, scope_level, status, reason_summary, evidence_json,
                opened_at, updated_at) VALUES (?, 1, 1, 1, 'signal_spread', 'k', 'acme', 'issuer',
                ?, 'Spread moved', '{}', 'open', 'update')""",
            (event, status),
        )


@pytest.mark.parametrize("raw", [None, "true", "false", '"true"', "1", "null", "{", "closed"])
def test_writes_flag(dbs: _Dbs, caplog: pytest.LogCaptureFixture, raw: str | None) -> None:
    _, host = dbs
    if raw == "closed":
        host.close()
    elif raw is not None:
        host.execute("PRAGMA ignore_check_constraints = ON")
        sql = "INSERT INTO adm_settings VALUES (?, ?, NULL, 'now')"
        host.execute(sql, (lineage.WRITES_ENABLED_KEY, raw))
    assert lineage.monitoring_writes_enabled(host) is (raw in (None, "true"))
    assert bool(caplog.records) is (raw not in (None, "true", "false"))


def test_pin_json_shape_and_fields() -> None:
    for raw in ("{", "{}", "[1]", "[{}]"):
        assert lineage.parse_frozen_doc_pins(raw) is None
    assert lineage.parse_frozen_doc_pins("[]") == ()
    assert lineage.parse_frozen_doc_pins(_frozen(_PIN)) == (_PIN,)
    bad_fields = [("extra", True), ("role", "other"), ("doc_id", 1), ("claim_id", "")]
    for key, value in [*bad_fields, ("issuer_id", "id:acme"), ("issuer_id", "ACME")]:
        assert lineage.parse_frozen_doc_pins(json.dumps([_PIN._asdict() | {key: value}])) is None


@pytest.mark.parametrize("second", ["pending", "withheld", "withdrawn", "delivered"])
def test_delivery_windows(dbs: _Dbs, second: str) -> None:
    iq, host = dbs
    _edition(iq, 1, None, "superseded")
    _edition(iq, 2, 1, "withdrawn" if second == "withdrawn" else "published")
    assert lineage.effective_delivered_edition(iq, host, 1) is None
    assert lineage.delivered_chain(iq, host, 1) == ()
    _receipt(host, 1)
    if second != "pending":
        _receipt(host, 2)
    _pub(iq, "delivery_withheld" if second == "withheld" else "committed_iq")
    first = lineage.DeliveredEdition(1, 7, "superseded", "2026-12-02", "2026-12-04")
    next_edition = lineage.DeliveredEdition(2, 7, "published", "2026-12-02", "2026-12-03")
    expected = (first, next_edition) if second == "delivered" else (first,)
    tip = None if second == "withdrawn" else expected[-1]
    assert lineage.effective_delivered_edition(iq, host, 1) == tip
    _edition(iq, 3, 2, "published")
    _receipt(host, 3)
    third = lineage.DeliveredEdition(3, 7, "published", "2026-12-02", "2026-12-04")
    assert lineage.delivered_chain(iq, host, 1) == (*expected, third)
    assert lineage.effective_delivered_edition(iq, host, 1) == third


def test_lineage_bounds(dbs: _Dbs, monkeypatch: pytest.MonkeyPatch) -> None:
    iq, host = dbs
    monkeypatch.setattr(lineage, "_MAX_HOPS", 4)
    for note in range(1, 7):
        _edition(iq, note, note - 1 if note > 1 else None, "published")
    assert not lineage.is_ancestor(iq, 1, 1)
    assert not lineage.is_ancestor(iq, 1, 99)
    assert lineage.lineage_root(iq, 5) == 1
    assert lineage.is_ancestor(iq, 1, 5)
    with pytest.raises(ValueError):
        lineage.lineage_root(iq, 99)
    for successor in (6, 2):
        if successor == 2:
            iq.execute("UPDATE research_notes SET supersedes_id = 2 WHERE idea_id = 1")
        with pytest.raises(ValueError):
            lineage.lineage_root(iq, successor)
        with pytest.raises(ValueError):
            lineage.is_ancestor(iq, 1, successor)
        check = replace(_CHECK, successor_id=successor)
        assert lineage.is_eligible_revised_successor(iq, host, check) == _INVALID


@pytest.mark.parametrize(
    "case",
    ("missing", "draft", "in_review", "withdrawn", "pending", "withheld", "empty")
    + ("oversized", "unrelated", "self", "old_tip", "no_tip", "non_author", "valid"),
)
def test_current_successor(dbs: _Dbs, case: str) -> None:
    iq, host = dbs
    _edition(iq, 1, None, "superseded")
    if case != "empty":
        _receipt(host, 1)
    if case not in ("missing", "oversized", "self"):
        status = case if case in ("draft", "in_review", "withdrawn") else "published"
        _edition(iq, 2, None if case == "unrelated" else 1, status)
        if case not in ("empty", "pending"):
            _receipt(host, 2)
    if case in ("old_tip", "no_tip"):
        iq.execute("UPDATE research_notes SET status = 'superseded' WHERE idea_id = 2")
        _edition(iq, 3, 2, "withdrawn" if case == "no_tip" else "published")
        _receipt(host, 3)
    if case in ("pending", "withheld"):
        _pub(iq, "delivery_withheld" if case == "withheld" else "committed_iq")
    successor = {"self": 1, "oversized": 2**63}.get(case, 2)
    check = replace(_CHECK, actor_id=8 if case == "non_author" else 7, successor_id=successor)
    expected = {"valid": (True, None), "non_author": (False, "author_confirmation_required")}
    assert "require_latest_tip" not in signature(lineage.RevisionCheck).parameters
    assert lineage.is_eligible_revised_successor(iq, host, check) == expected.get(case, _INVALID)


@pytest.mark.parametrize("broken", [0, 1], ids=["iq", "host"])
def test_storage_failure(dbs: _Dbs, caplog: pytest.LogCaptureFixture, broken: int) -> None:
    iq, host = dbs
    _edition(iq, 1, None, "superseded")
    dbs[broken].close()
    with pytest.raises(lineage.MonitoringStorageUnavailable, match="storage is unavailable"):
        lineage.is_eligible_revised_successor(iq, host, _CHECK)
    assert caplog.messages == ["Monitoring storage could not be read."]


def _frozen(*pins: lineage.FrozenDocPin) -> str:
    return json.dumps([pin._asdict() for pin in pins])


@pytest.mark.parametrize(
    ("snapshot", "issuer", "claim", "eligible"),
    [
        (None, "acme", "claim", False),
        ("[", "acme", "claim", False),
        ('[{"role":"historical_comparison",' + _frozen(_PIN)[2:], "acme", "claim", False),
        ('[{"issuer_id":"id:acme",' + _frozen(_PIN)[2:], "acme", "claim", False),
        (_frozen(_PIN._replace(issuer_id="id:acme")), "acme", "claim", False),
        (_frozen(_PIN._replace(issuer_id="other")), "acme", "claim", False),
        (_frozen(_PIN._replace(instrument_id="other")), "acme", "claim", False),
        (_frozen(_PIN._replace(role="historical_comparison")), "acme", "claim", False),
        (_frozen(_PIN, _PIN._replace(doc_id="pre")), "acme", "claim", False),
        ((_PIN, _PIN._replace(doc_id="other")), "acme", "claim", False),
        ((_PIN._replace(claim_id="other"), _PIN), "acme", "claim", False),
        ((_PIN, _PIN._replace(role="historical_comparison")), "acme", "claim", False),
        ((_PIN, _PIN._replace(doc_id="pre", role="historical_comparison")), "acme", "claim", True),
        (_frozen(_PIN), "acme", "other", False),
        (_frozen(_PIN), "acme", "claim", True),
        (_frozen(_PIN), "id:acme", "claim", True),
        (_frozen(_PIN), "ACME", None, True),
    ],
)
def test_frozen_basis(
    dbs: _Dbs, snapshot: str | _Pins | None, issuer: str, claim: str | None, eligible: bool
) -> None:
    iq, host = dbs
    _edition(iq, 1, None, "superseded")
    _edition(iq, 2, 1, "published")
    _receipt(host, 2)
    _doc(iq)
    sql = "INSERT INTO note_doc_pins VALUES (2,'exec','acme','bond','current_basis','claim','t')"
    iq.execute(sql)
    raw = _frozen(*snapshot) if isinstance(snapshot, tuple) else snapshot
    if raw is not None:
        iq.execute("PRAGMA ignore_check_constraints = ON")
        sql = """INSERT INTO monitoring_publish_ops VALUES (2,'op','["sig","terms"]',?,0,'c','u')"""
        iq.execute(sql, (raw,))
    check = replace(_CHECK, event_trigger="executed_terms", issuer_id=issuer, bound_claim_id=claim)
    expected = (True, None) if eligible else (False, "executed_basis_required")
    assert lineage.is_eligible_revised_successor(iq, host, check) == expected
    assert lineage.is_eligible_revised_successor(iq, host, _CHECK) == (True, None)
    if isinstance(snapshot, tuple):
        assert lineage.parse_frozen_doc_pins(_frozen(*snapshot)) == (snapshot if eligible else None)
