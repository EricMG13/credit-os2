"""ENGINE-P-001: the narrative catalogue is built once per distinct ledger.

`validate_narrative_review` re-parses its inputs and compares the catalogue with a rebuild;
`narrative_inputs` builds it too. Equal ledgers must share one build, different ledgers must
never share a result, and outputs stay byte-identical.
"""

import json

import pytest

from deploy_vii import narrative
from deploy_vii.narrative import (
    NarrativeInputs,
    NarrativeReview,
    narrative_inputs,
    validate_narrative_review,
)
from tests.test_financial_workflow import before_financials, financial_reads, financials


@pytest.fixture
def count_adds(monkeypatch):
    """Rows added by `_catalogue` (one `EvidenceRecord` per row), whatever the code path."""
    calls = []
    real = narrative.EvidenceRecord

    def counting(**kwargs):
        calls.append(kwargs["evidence_id"])
        return real(**kwargs)

    monkeypatch.setattr(narrative, "EvidenceRecord", counting)
    return calls


def _inputs(tmp_path, monkeypatch, gap=False):
    """Real `narrative_inputs` arguments, captured from the CP-1 workflow's financials step."""
    from deploy_vii import cp1_workflow

    captured = []
    real = cp1_workflow.narrative_inputs

    def spy(*args):
        captured.append(args)
        return real(*args)

    monkeypatch.setattr(cp1_workflow, "narrative_inputs", spy)
    workflow, pack = before_financials(tmp_path)
    financial_reads(workflow)
    outcome = workflow.submit_review(json.dumps(financials(pack)))
    assert outcome["status"] == "valid", outcome
    monkeypatch.setattr(cp1_workflow, "narrative_inputs", real)
    return narrative_inputs(*captured[-1])


def _empty_review(inputs):
    return NarrativeReview.model_validate_json(
        json.dumps(
            {
                "inputs_sha256": inputs.content_hash(),
                "funding": {
                    "status": "unassessed",
                    "reviewed_statement_ids": [],
                    "material_statement_ids": [],
                    "rationale": [{"kind": "issuer"}, {"kind": "prose", "text": "Not reviewed"}],
                },
            }
        )
    )


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    return _inputs(tmp_path, monkeypatch)


def _other_ledger(inputs):
    """A second, different ledger: the same one with its last statement cell dropped."""
    audit = inputs.ledger.audit
    statements = audit.statements.model_copy(update={"cells": audit.statements.cells[:-1]})
    audit = audit.model_copy(update={"statements": statements})
    return inputs.ledger.model_copy(update={"audit": audit})


def test_catalogue_built_once_per_ledger(inputs, count_adds):
    rows = len(inputs.catalogue)
    assert rows > 100
    review = _empty_review(inputs)
    del count_adds[:]
    for _ in range(5):
        validate_narrative_review(inputs, review)
    # Each call re-parses `inputs` (a new ledger object) but the ledger value is unchanged.
    assert len(count_adds) <= rows


def test_outputs_identical_and_no_stale_hit(inputs):
    review = _empty_review(inputs)
    first = validate_narrative_review(inputs, review)
    assert validate_narrative_review(inputs, review) == first
    # A changed catalogue row is reported even right after the same ledger was cached.
    tampered = inputs.catalogue[0].model_copy(update={"record_json": '{"x":1}'})
    bad = NarrativeInputs.model_construct(
        schema_version=inputs.schema_version,
        ledger=inputs.ledger,
        catalogue=(tampered, *inputs.catalogue[1:]),
        scope=inputs.scope,
    )
    assert validate_narrative_review(bad, review) == (
        "Narrative catalogue differs from its prior registers",
    )
    assert validate_narrative_review(inputs, review) == first


def test_two_ledgers_interleaved_never_share_a_result(inputs):
    other = _other_ledger(inputs)
    cat_a, cat_b = narrative._catalogue(inputs.ledger), narrative._catalogue(other)
    assert cat_a == inputs.catalogue
    assert cat_b != cat_a
    assert len(cat_b) == len(cat_a) - 1
    for _ in range(2):
        assert narrative._catalogue(inputs.ledger) == cat_a
        assert narrative._catalogue(other) == cat_b
    # The other ledger's own catalogue validates against it and not against the first.
    mixed = NarrativeInputs.model_construct(
        schema_version=inputs.schema_version, ledger=other, catalogue=cat_a, scope=inputs.scope
    )
    review = _empty_review(inputs)
    assert validate_narrative_review(mixed, review) == (
        "Narrative catalogue differs from its prior registers",
    )


def test_catalogue_cache_evicts_by_byte_budget_and_clears(inputs, count_adds, monkeypatch):
    other = _other_ledger(inputs)
    narrative.clear_catalogue_cache()
    assert len(narrative._catalogue_cache) == 0

    first = narrative._catalogue(inputs.ledger)
    first_size = narrative._catalogue_entry_bytes(inputs.ledger.model_dump_json(), first)
    monkeypatch.setattr(narrative, "_CATALOGUE_CACHE_MAX_BYTES", first_size + 1)

    narrative.clear_catalogue_cache()
    assert narrative._catalogue(inputs.ledger) == first
    assert len(narrative._catalogue_cache) == 1

    second = narrative._catalogue(other)
    assert len(narrative._catalogue_cache) == 1
    assert narrative._catalogue_cache[other.model_dump_json()][0] == second

    del count_adds[:]
    assert narrative._catalogue(inputs.ledger) == first
    assert len(count_adds) == len(first)

    narrative.clear_catalogue_cache()
    assert len(narrative._catalogue_cache) == 0
