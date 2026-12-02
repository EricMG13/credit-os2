"""P13 dead-code removal guards (refactoring): the named names are gone, the kept ones stay."""

import ast
from pathlib import Path

import pytest

from deploy_workflow.research import evidence

_SRC = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "research"


@pytest.mark.parametrize(
    "name",
    ["read_fetches", "_valid_fetch", "_consistent_fetches", "read_manifest_sha"]
    + ["_text_or_none", "_int_or_none"],
)
def test_evidence_dead_readers_are_gone(name: str) -> None:
    assert not hasattr(evidence, name)


@pytest.mark.parametrize("name", ["write_fetches", "write_manifest_sha", "EvidenceRecordInvalid"])
def test_evidence_kept_names_stay(name: str) -> None:
    assert hasattr(evidence, name)


def test_manifest_sha_write_behaviour_locked(tmp_path: Path) -> None:
    path = tmp_path / "manifest.sha256"
    evidence.write_manifest_sha(path, "ab" * 32)
    assert path.read_text(encoding="ascii") == "ab" * 32 + "\n"
