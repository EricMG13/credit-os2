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


def _has_name(module: str, cls: str | None, name: str) -> bool:
    tree = ast.parse((_SRC / module).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if cls and isinstance(node, ast.ClassDef) and node.name == cls:
            return any(isinstance(n, ast.FunctionDef) and n.name == name for n in node.body)
        if (not cls and isinstance(node, ast.Assign)) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return True
    return False


@pytest.mark.parametrize(
    ("module", "cls", "name"),
    [
        ("intake.py", "AcceptedItem", "evidence_item"),
        ("webfetch.py", None, "FetchOutcome"),
        ("weblookup.py", "KnownPages", "tdr6_pages"),
        ("plan.py", None, "_DepthTracker"),
    ],
)
def test_dead_aliases_and_methods_are_gone(module: str, cls: str | None, name: str) -> None:
    assert not _has_name(module, cls, name)


def test_write_error_has_no_code_parameter() -> None:
    tree = ast.parse((_SRC / "pdf_extract.py").read_text(encoding="utf-8"))
    (fn,) = [
        n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_write_error"
    ]
    assert [a.arg for a in fn.args.args] == ["out_path", "reason"]
