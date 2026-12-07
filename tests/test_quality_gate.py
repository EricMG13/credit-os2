"""tools/quality_gate.py: which files it takes into scope."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import quality_gate


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def test_changed_files_keeps_names_with_spaces_and_accents(tmp_path):
    # Dropped silently, such a file would pass the gate without being checked.
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    _git(tmp_path, "config", "user.name", "test")
    names = ["a b.py", "café.py", "plain.py"]
    for name in names:
        (tmp_path / name).write_text("x = 1\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    for name in names:
        (tmp_path / name).write_text("x = 2\n", encoding="utf-8")
    (tmp_path / "new file.py").write_text("y = 1\n", encoding="utf-8")
    assert quality_gate.changed_files(tmp_path, "HEAD") == sorted([*names, "new file.py"])
    assert quality_gate.changed_lines(tmp_path, "HEAD", "a b.py") == {1}
    assert quality_gate.changed_lines(tmp_path, "HEAD", "new file.py") is None


def test_the_method_archive_is_not_changed_code(tmp_path):
    """Archived method scripts are byte copies pinned by sha256; the gate never asks to edit
    them. Code beside the archive is still in scope."""
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "test")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "base")
    archived = tmp_path / quality_gate.ARCHIVE / "skills/cp-x/scripts/calc.py"
    archived.parent.mkdir(parents=True)
    archived.write_text("import os\n", encoding="utf-8")  # an unused import: F401 elsewhere
    (tmp_path / "docs/reuse/other.py").write_text("x = 1\n", encoding="utf-8")
    assert quality_gate.changed_files(tmp_path, "HEAD") == ["docs/reuse/other.py"]


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    _git(tmp_path, "config", "user.name", "test")
    return tmp_path


def test_a_moved_file_is_compared_with_the_file_it_was_moved_from(tmp_path):
    # Moving a legacy file down a layer must not put all of its old code in scope.
    repo = _repo(tmp_path)
    # git breaks (-B) only files of 400 bytes or more; each of these is about 600.
    body = "".join(f"value_number_{n} = {n}  # line {n}\n" for n in range(1, 21))
    kept = body.replace("value_number", "kept_number")
    (repo / "old.py").write_text(body, encoding="utf-8")
    (repo / "kept.py").write_text(kept, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "mv", "old.py", "new.py")
    (repo / "old.py").write_text("from new import *\n", encoding="utf-8")  # the alias left behind
    (repo / "new.py").write_text(body.replace("_7 = 7 ", "_7 = 70 "), encoding="utf-8")
    (repo / "copy.py").write_text(kept, encoding="utf-8")  # a copy of a file that stays as it was
    _git(repo, "add", ".")
    assert quality_gate.moved_sources(repo, "HEAD") == {"new.py": "old.py"}
    assert quality_gate.moved_lines(repo, "HEAD", "old.py", "new.py") == {7}
    assert quality_gate.changed_lines(repo, "HEAD", "new.py") == set(range(1, 21))
    assert quality_gate.changed_lines(repo, "HEAD", "copy.py") == set(range(1, 21))


def test_lines_split_out_of_a_file_are_not_changed_lines(tmp_path):
    # Splitting a legacy file must not put the code that only moved in scope; an edit must.
    repo = _repo(tmp_path)
    one = "def one():\n    first = 1\n    second = 2\n    return first + second\n"
    two = "def two():\n    third = 3\n    fourth = 4\n    return third + fourth\n"
    stays = "def stays():\n    return 0\n"
    (repo / "big.py").write_text(f"{one}\n\n{two}\n\n{stays}", encoding="utf-8")
    (repo / "other.py").write_text("def other():\n    return 9\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "big.py").write_text(f"from part import one, two\n\n\n{stays}", encoding="utf-8")
    edited = two.replace("fourth = 4", "fourth = 40")
    part = f'"""Moved."""\n\n\n{one}\n\n{edited}\n\ndef added():\n    return 5\n'
    (repo / "part.py").write_text(part, encoding="utf-8")
    # The same moved function pasted into a file that already existed is an edit of that file.
    (repo / "other.py").write_text(f"def other():\n    return 9\n\n\n{one}", encoding="utf-8")
    lost = quality_gate.removed_blocks(repo, "HEAD")
    assert sorted(lost) == ["big.py"]
    # big.py lost lines 1-10: one(), two blank lines, two(). The blank lines after two() stay.
    assert sorted(lost["big.py"]) == list(range(1, 11))
    every = set(range(1, part.count("\n") + 2))
    places = quality_gate.lost_places(lost["big.py"])
    changed = quality_gate.split_lines(part, every, places)
    # part.py: 1 docstring, 4-7 one(), 10-13 two() with line 12 edited, 16-17 added().
    # Lines 4-11 stand in big.py's lost lines 1-8 and moved; 12 is the edit, which ends the run,
    # so 13 (one line after it) is not a block either.
    assert changed == {1, 2, 3, 12, 13, 14, 15, 16, 17, 18}
    # The same text against a file that lost nothing is new code: nothing is taken out.
    assert quality_gate.split_lines(part, every, {}) == every
    assert quality_gate.added_files(repo, "HEAD") == {"part.py"}
    owned, context = quality_gate.scopes(repo, "HEAD", ["big.py", "other.py", "part.py"])
    assert owned["part.py"] == {1, 2, 3, *range(10, 19)}  # the edited two() whole; one() moved
    assert context["part.py"] == every  # one() still answers for its names
    # other.py gained lines 3-8: two blank lines and one()'s four.
    assert owned["other.py"] == context["other.py"] == {3, 4, 5, 6, 7, 8}
    assert owned["big.py"] == context["big.py"] == {1}  # its new import line


def test_a_short_run_or_lines_out_of_order_are_not_a_moved_block():
    places = quality_gate.lost_places({1: "a = 1", 2: "b = 2", 3: "c = 3", 9: "d = 4"})
    assert quality_gate.split_lines("a = 1\nb = 2\n", {1, 2}, places) == {1, 2}  # two lines
    assert quality_gate.split_lines("c = 3\nb = 2\na = 1\n", {1, 2, 3}, places) == {1, 2, 3}
    assert quality_gate.split_lines("b = 2\nc = 3\nd = 4\n", {1, 2, 3}, places) == {1, 2, 3}  # gap
    assert quality_gate.split_lines("a = 1\nb = 2\nc = 3\n", {1, 2, 3}, places) == set()
    assert quality_gate.split_lines("a = 1\nb = 2\nc = 3\n", {1, 3}, places) == {1, 3}


def test_code_that_only_moved_still_answers_for_names_that_do_not_resolve():
    # A function moved without the import it needs has no changed line, and is still reported.
    owned, context = {"part.py": {1}}, {"part.py": {1, 4, 5}}
    finding = quality_gate.Finding
    assert quality_gate.in_scope(finding("ruff", "part.py", 5, "F821", "undefined"), owned, context)
    assert quality_gate.in_scope(finding("ruff", "part.py", 1, "C901", "complex"), owned, context)
    assert not quality_gate.in_scope(
        finding("ruff", "part.py", 5, "C901", "complex"), owned, context
    )
    assert not quality_gate.in_scope(finding("ruff", "part.py", 5, "E501", "long"), owned, context)
    assert not quality_gate.in_scope(finding("mypy", "part.py", 5, "F821", "x"), owned, context)
    assert not quality_gate.in_scope(finding("ruff", "part.py", 9, "F821", "x"), owned, context)
    assert not quality_gate.in_scope(finding("ruff", "gone.py", 5, "F821", "x"), owned, context)


REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
REACT_FRONTEND = REPO / "react_frontend"
CONTRACTS = REPO / ".importlinter"
ENGINE_CONTRACT = "deploy_vii, the engine, imports nothing from deploy_workflow"
LAYERS_CONTRACT = "deploy_workflow: services, orchestration, delivery, analytical, engine"
OWNERS_CONTRACT = "every deploy_workflow.owners module is listed"
SIGNAL_IDENTITY_CONTRACT = "accounts never depends on Signal identity or services"
REACT_FRONTEND_CONTRACT = "deploy_vii and deploy_workflow never import react_frontend"


def _tree(tmp_path: Path, monkeypatch) -> Path:
    """A copy of the repository's packages and import contracts, imported ahead of the real ones."""
    shutil.copytree(SRC, tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(
        REACT_FRONTEND,
        tmp_path / "react_frontend",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copy(CONTRACTS, tmp_path / ".importlinter")
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path / 'src'}{os.pathsep}{tmp_path}")
    return tmp_path


def _broken(root: Path) -> list[tuple[str, str, str, str]]:
    result = quality_gate.run_gate(root, "HEAD", checks="imports")
    lines = (root / ".importlinter").read_text(encoding="utf-8").splitlines()
    return [(f.tool, f.path, f.code, lines[f.line - 1]) for f in result.findings]


def test_the_import_contracts_hold_on_the_repository_as_it_is(tmp_path, monkeypatch):
    assert _broken(_tree(tmp_path, monkeypatch)) == []


def test_an_engine_import_of_deploy_workflow_breaks_the_gate(tmp_path, monkeypatch):
    root = _tree(tmp_path, monkeypatch)
    reverse = root / "src/deploy_vii/display.py"
    lazy = "\n\ndef _late():\n    from deploy_workflow import confidence\n\n    return confidence\n"
    reverse.write_text(reverse.read_text(encoding="utf-8") + lazy, encoding="utf-8")
    assert _broken(root) == [("imports", ".importlinter", "BROKEN", f"name = {ENGINE_CONTRACT}")]
    assert quality_gate.main(["--root", str(root), "--checks", "imports"]) == 1


def test_a_lower_layer_import_of_a_higher_one_breaks_the_gate(tmp_path, monkeypatch):
    root = _tree(tmp_path, monkeypatch)
    low = root / "src/deploy_workflow/run_scopes.py"
    low.write_text(low.read_text(encoding="utf-8") + "\nimport deploy_workflow.library_index\n")
    assert _broken(root) == [("imports", ".importlinter", "BROKEN", f"name = {LAYERS_CONTRACT}")]


def test_an_accounts_import_of_signal_breaks_the_gate(tmp_path, monkeypatch):
    root = _tree(tmp_path, monkeypatch)
    package = root / "src/deploy_workflow/accounts/__init__.py"
    package.write_text(
        package.read_text(encoding="utf-8") + "\nfrom deploy_workflow.signal import service\n",
        encoding="utf-8",
    )
    assert _broken(root) == [
        ("imports", ".importlinter", "BROKEN", f"name = {SIGNAL_IDENTITY_CONTRACT}")
    ]
    assert quality_gate.main(["--root", str(root), "--checks", "imports"]) == 1


def test_a_new_module_fails_until_it_is_placed_in_a_layer(tmp_path, monkeypatch):
    root = _tree(tmp_path, monkeypatch)
    (root / "src/deploy_workflow/owners/one_step.py").write_text("X = 1\n", encoding="utf-8")
    (root / "src/deploy_workflow/owner_steps.py").write_text("X = 1\n", encoding="utf-8")
    assert _broken(root) == [
        ("imports", ".importlinter", "BROKEN", f"name = {LAYERS_CONTRACT}"),
        ("imports", ".importlinter", "BROKEN", f"name = {OWNERS_CONTRACT}"),
    ]


def test_a_deploy_workflow_import_of_react_frontend_breaks_the_gate(tmp_path, monkeypatch):
    root = _tree(tmp_path, monkeypatch)
    top = root / "src/deploy_workflow/run_start/__init__.py"
    top.write_text(top.read_text(encoding="utf-8") + "\nimport react_frontend\n", encoding="utf-8")
    assert _broken(root) == [
        ("imports", ".importlinter", "BROKEN", f"name = {REACT_FRONTEND_CONTRACT}")
    ]
    assert quality_gate.main(["--root", str(root), "--checks", "imports"]) == 1


def test_importlinter_has_zero_ignored_imports():
    text = CONTRACTS.read_text(encoding="utf-8")
    assert "ignore_imports" not in text
    cmd = [
        sys.executable,
        "-c",
        quality_gate.LINT_IMPORTS,
        "--config",
        ".importlinter",
        "--no-cache",
    ]
    done = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "5 kept, 0 broken" in done.stdout
    assert "ignored import" not in done.stdout


def test_handoff_contract_and_method_specs_parity():
    from deploy_workflow import handoff_contract, method_specs
    from deploy_workflow.owners import cpos, cpos_reader

    assert method_specs.ROOT == REPO
    assert (method_specs.ROOT / "docs/reuse/selected-methods").is_dir()
    sample = {"module_id": "CP-1", "instructions": "Check.", "sources": {"a": "b"}}
    assert handoff_contract.request_fingerprint(sample) == cpos.request_fingerprint(sample)
    block = "### Section\nBody.\nFirst-pass reading notes. A separate reader went through each doc."
    assert method_specs.without_notes(block) == cpos_reader.without_notes(block)


def _layer_members(section: str) -> set[str]:
    layers = section.split("layers =\n", 1)[1]
    return {
        name.strip()
        for line in layers.splitlines()
        if line.strip() and not line.lstrip().startswith(";")
        for name in line.split(":")
        if name.strip()
    }


def test_both_contracts_name_the_same_owners_modules():
    # The owners contract makes the list exhaustive; the layers contract must place each of them.
    text = CONTRACTS.read_text(encoding="utf-8")
    layers = text.split("[importlinter:contract:deploy-workflow-layers]")[1].split("\n[")[0]
    owners = text.split("[importlinter:contract:owners-listed]")[1]
    in_layers = {m.removeprefix("owners.") for m in _layer_members(layers) if "owners." in m}
    assert in_layers == _layer_members(owners)
    assert "cpos_launch" in in_layers and "pins" in in_layers


def test_layer5_handoff_schemas_importing_higher_layer_breaks_the_gate(tmp_path, monkeypatch):
    root = _tree(tmp_path, monkeypatch)
    low = root / "src/deploy_workflow/handoff_schemas.py"
    low.write_text(
        low.read_text(encoding="utf-8") + "\nimport deploy_workflow.credit_os.handoff_fields\n",
        encoding="utf-8",
    )
    assert _broken(root) == [("imports", ".importlinter", "BROKEN", f"name = {LAYERS_CONTRACT}")]


def test_code_gate_uses_merge_base_when_base_branch_advances(tmp_path):
    repo = _repo(tmp_path)
    (repo / "shared.py").write_text("import os\ny = 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "ancestor")
    _git(repo, "branch", "-M", "main")
    _git(repo, "checkout", "-q", "-b", "feature")
    _git(repo, "checkout", "-q", "main")
    (repo / "shared.py").write_text("y = 2\n", encoding="utf-8")
    _git(repo, "add", "shared.py")
    _git(repo, "commit", "-q", "-m", "main advances")
    _git(repo, "checkout", "-q", "feature")

    result = quality_gate.code_gate(repo, "main")
    assert result.files == []
    assert result.findings == []

    # Invalid ref raises GateError, while valid commit with no common ancestor falls back.
    import pytest

    with pytest.raises(quality_gate.GateError):
        quality_gate.resolve_base(repo, "no-such-ref")
    base_sha = subprocess.run(
        ["git", "rev-parse", "main"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()
    _git(repo, "checkout", "--orphan", "unrelated")
    (repo / "other.py").write_text("z = 1\n", encoding="utf-8")
    _git(repo, "add", "other.py")
    _git(repo, "commit", "-q", "-m", "orphan")
    assert quality_gate.resolve_base(repo, base_sha) == base_sha


def test_syntax_error_returns_ruff_finding_without_crashing(tmp_path):
    repo = _repo(tmp_path)
    (repo / "bad.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "bad.py").write_text("x = 1\ndef bad(:\n    pass\n", encoding="utf-8")

    result = quality_gate.code_gate(repo, "HEAD")
    assert any(f.tool == "ruff" and f.path == "bad.py" for f in result.findings)
    assert quality_gate.main(["--root", str(repo), "--base", "HEAD", "--checks", "code"]) == 1


def test_deleting_decorator_pulls_function_into_scope_unlike_blank_line(tmp_path):
    repo = _repo(tmp_path)
    base_src = (
        "def dec(fn):\n"
        "    return fn\n\n\n"
        "def bar():\n"
        "    unused_bar = 1\n"
        "    return 2\n\n\n"
        "@dec\n"
        "def foo():\n"
        "    unused_foo = 1\n"
        "    return 3\n"
    )
    (repo / "sample.py").write_text(base_src, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")

    # Deleting @dec pulls foo() into owned without pulling bar().
    (repo / "sample.py").write_text(base_src.replace("@dec\n", ""), encoding="utf-8")
    result = quality_gate.code_gate(repo, "HEAD")
    codes = [(f.line, f.code, f.message) for f in result.findings]
    assert any(code == "F841" and "unused_foo" in msg for _, code, msg in codes)
    assert not any("unused_bar" in msg for _, _, msg in codes)

    # Deleting a blank line between bar() and @dec/foo() does NOT pull foo() into owned.
    (repo / "sample.py").write_text(base_src.replace("\n\n\n@dec", "\n\n@dec"), encoding="utf-8")
    blank_result = quality_gate.code_gate(repo, "HEAD")
    assert blank_result.findings == []

    # Multi-line decorator deletion also pulls foo() into owned.
    multi_base = (
        "def dec(**_kw):\n"
        "    return lambda fn: fn\n\n\n"
        "@dec(\n"
        "    flag=True,\n"
        ")\n"
        "def foo():\n"
        "    unused_multi = 1\n"
        "    return 3\n"
    )
    (repo / "multi.py").write_text(multi_base, encoding="utf-8")
    _git(repo, "add", "multi.py")
    _git(repo, "commit", "-q", "-m", "multi")
    (repo / "multi.py").write_text(
        multi_base.replace("@dec(\n    flag=True,\n)\n", ""), encoding="utf-8"
    )
    multi_result = quality_gate.code_gate(repo, "HEAD")
    assert any(
        f.path == "multi.py" and f.code == "F841" and "unused_multi" in f.message
        for f in multi_result.findings
    )


def test_moved_run_requires_non_blank_lines_and_line_zero_in_scope():
    places = quality_gate.lost_places({1: "", 2: "", 3: "import os"})
    assert quality_gate.split_lines("\n\nimport os\n", {1, 2, 3}, places) == {1, 2, 3}

    moved_fn = quality_gate.lost_places({1: "def f():", 2: "", 3: "    a = 1", 4: "    return a"})
    assert (
        quality_gate.split_lines("def f():\n\n    a = 1\n    return a\n", {1, 2, 3, 4}, moved_fn)
        == set()
    )

    finding = quality_gate.Finding("ruff", "a.py", 0, "E902", "module error")
    assert quality_gate.in_scope(finding, {"a.py": {1}}, {"a.py": {1}})
    assert not quality_gate.in_scope(finding, {"a.py": set()}, {"a.py": {1}})


def test_imported_syntax_error_does_not_abort_mypy_or_format(tmp_path):
    repo = _repo(tmp_path)
    (repo / "pkg").mkdir()
    (repo / "pkg/__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg/b.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "c.py").write_text("z = 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")

    (repo / "pkg/__init__.py").write_text("def bad(:\n    pass\n", encoding="utf-8")
    (repo / "pkg/b.py").write_text("def f(x: int) -> int:\n  return x\n", encoding="utf-8")
    (repo / "c.py").write_text("def g() -> int:\n  return 'wrong'\n", encoding="utf-8")

    assert quality_gate.main(["--root", str(repo), "--base", "HEAD", "--checks", "code"]) == 1
    result = quality_gate.code_gate(repo, "HEAD")
    assert any(f.tool == "ruff" and f.path == "pkg/__init__.py" for f in result.findings)
    assert any(f.tool == "mypy" and f.path == "c.py" for f in result.findings)
    assert any(f.tool == "format" and f.path == "pkg/b.py" for f in result.findings)
    assert any(f.tool == "format" and f.path == "c.py" for f in result.findings)


def test_function_deletion_does_not_overreach_and_decorator_removal_tracks_def(tmp_path):
    repo = _repo(tmp_path)
    whole_base = (
        "def keep():\n    return 1\n\n\n"
        "def removed():\n    return 2\n\n\n"
        "def untouched():\n    unused_whole = 1\n    return 3\n"
    )
    tail_base = (
        "def edited():\n    x = 1\n    y = 2\ndef untouched():\n    unused_tail = 1\n    return 3\n"
    )
    comment_base = "@dec\n# note\ndef foo():\n    unused_comment = 1\n    return 2\n"
    blank_base = (
        "def bar():\n    return 1\n\n@dec\ndef foo():\n    unused_blank = 1\n    return 2\n"
    )
    (repo / "whole.py").write_text(whole_base, encoding="utf-8")
    (repo / "tail.py").write_text(tail_base, encoding="utf-8")
    (repo / "comment.py").write_text(comment_base, encoding="utf-8")
    (repo / "blank.py").write_text(blank_base, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")

    (repo / "whole.py").write_text(whole_base.replace("def removed():\n    return 2\n\n\n", ""))
    (repo / "tail.py").write_text(tail_base.replace("    y = 2\n", ""))
    (repo / "comment.py").write_text(comment_base.replace("@dec\n", ""))
    (repo / "blank.py").write_text(blank_base.replace("@dec\n", "\n"))

    result = quality_gate.code_gate(repo, "HEAD")
    msgs = [(f.path, f.code, f.message) for f in result.findings]
    assert not any("unused_whole" in m or "unused_tail" in m for _, _, m in msgs)
    assert any(p == "comment.py" and c == "F841" and "unused_comment" in m for p, c, m in msgs)
    assert any(p == "blank.py" and c == "F841" and "unused_blank" in m for p, c, m in msgs)


def test_non_utf8_bytes_in_diff_do_not_crash_run(tmp_path):
    repo = _repo(tmp_path)
    (repo / "latin.py").write_bytes(b"# -*- coding: latin-1 -*-\ndef f():\n    return 'caf\xe9'\n")
    _git(repo, "add", "latin.py")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "latin.py").write_bytes(b"# -*- coding: latin-1 -*-\ndef f():\n    return 'caf\xe92'\n")
    assert quality_gate.changed_lines(repo, "HEAD", "latin.py") == {3}
    owned, _ = quality_gate.scopes(repo, "HEAD", ["latin.py"])
    assert owned["latin.py"] == {2, 3}


def test_unmodified_syntax_error_fails_closed(tmp_path):
    import pytest

    # Case 1: unmodified broken pkg/__init__.py
    (tmp_path / "r1").mkdir()
    r1 = _repo(tmp_path / "r1")
    (r1 / "pkg").mkdir()
    (r1 / "pkg/__init__.py").write_text("def broken(:\n", encoding="utf-8")
    (r1 / "pkg/b.py").write_text("x = 1\n", encoding="utf-8")
    _git(r1, "add", ".")
    _git(r1, "commit", "-q", "-m", "base")
    (r1 / "pkg/b.py").write_text('def f() -> int:\n    return "wrong"\n', encoding="utf-8")
    with pytest.raises(quality_gate.GateError):
        quality_gate.code_gate(r1, "HEAD")
    assert quality_gate.main(["--root", str(r1), "--base", "HEAD", "--checks", "code"]) == 2

    # Case 2: unmodified broken imported module + another modified unparsable file
    (tmp_path / "r2").mkdir()
    r2 = _repo(tmp_path / "r2")
    (r2 / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    (r2 / "caller.py").write_text("x = 1\n", encoding="utf-8")
    (r2 / "other_bad.py").write_text("x = 1\n", encoding="utf-8")
    _git(r2, "add", ".")
    _git(r2, "commit", "-q", "-m", "base")
    (r2 / "other_bad.py").write_text("def still_broken(:\n", encoding="utf-8")
    (r2 / "caller.py").write_text(
        'import bad\n\n\ndef f() -> int:\n    _ = bad\n    return "wrong"\n', encoding="utf-8"
    )
    with pytest.raises(quality_gate.GateError):
        quality_gate.code_gate(r2, "HEAD")
    assert quality_gate.main(["--root", str(r2), "--base", "HEAD", "--checks", "code"]) == 2


def test_non_utf8_file_reports_ruff_e902_instead_of_format_gate_error(tmp_path):
    repo = _repo(tmp_path)
    _git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    (repo / "bad_utf8.py").write_bytes(b'x = "\xff"\n')

    assert quality_gate.main(["--root", str(repo), "--base", "HEAD", "--checks", "code"]) == 1
    result = quality_gate.code_gate(repo, "HEAD")
    assert any(
        f.tool == "ruff" and f.path == "bad_utf8.py" and f.code == "E902" for f in result.findings
    )


def test_unparsable_and_bom_edits_fail_closed(tmp_path):
    repo = _repo(tmp_path)
    (repo / "foo.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    (repo / "latin.py").write_bytes(b"# -*- coding: latin-1 -*-\ndef f():\n    return 'caf\xe9'\n")
    (repo / "bom.py").write_bytes(b"\xef\xbb\xbfx = 1\n")
    (repo / "deep.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "foo.py").write_bytes(
        b"def ok() -> int:\n    return 1\n\n\ndef bad():\n    return 'caf\xe9'\n"
    )
    (repo / "latin.py").write_bytes(
        b"# -*- coding: latin-1 -*-\ndef f() -> int:\n    return 'caf\xe92'\n"
    )
    (repo / "bom.py").write_bytes(b"\xef\xbb\xbfx = 1\n\n\ndef f() -> int:\n  return 'bad'\n")
    (repo / "deep.py").write_bytes(b"x = (\n" + b"[\n" * 250 + b"1\n" + b"]\n" * 250 + b")\n")
    assert quality_gate.main(["--root", str(repo), "--base", "HEAD", "--checks", "code"]) == 1
    found = {(f.path, f.tool, f.code) for f in quality_gate.code_gate(repo, "HEAD").findings}
    assert {("foo.py", "ruff", "E902"), ("latin.py", "ruff", "E902")} <= found
    assert {("bom.py", "mypy", "return-value"), ("bom.py", "format", "FMT")} <= found
    assert ("deep.py", "python", "syntax") in found
    assert not quality_gate.in_scope(
        quality_gate.Finding("ruff", "a.py", 1, "E902", "x"), {"a.py": set()}, {"a.py": {1}}
    )


def test_ruff_replacements_touch_only_removed_input_lines(tmp_path):
    path = tmp_path / "input.py"
    for body, expected in [
        ("x=1\ny = 2\n", {1}),
        ("x=1\ny=2\nz = 3\n", {1, 2}),
        ("x = 1\ny=2", {2}),
        ("def f():\n    pass\ndef g():\n    pass\n", {3}),
        ("x = 1\n\n\n\ny = 2\n", {4}),
    ]:
        path.write_text(body, encoding="utf-8")
        assert quality_gate.format_lines(tmp_path, sys.executable, path.name) == expected


def test_unchanged_ruff_defect_beside_clean_edit_stays_out_of_gate(tmp_path):
    repo = _repo(tmp_path)
    source = repo / "input.py"
    source.write_text("x=1\ny = 2\n")
    _git(repo, "add", "input.py")
    _git(repo, "commit", "-qm", "base")
    source.write_text("x=1\ny = 3\n")
    assert quality_gate.code_gate(repo, "HEAD").findings == []


def test_ruff_pure_inserts_anchor_to_an_input_line(tmp_path, monkeypatch):
    diff = "@@ -0,0 +1 @@\n+line\n@@ -7,1 +8,2 @@\n context\n+line\n"
    monkeypatch.setattr(
        quality_gate, "_run", lambda *args: subprocess.CompletedProcess([], 1, stdout=diff)
    )
    assert quality_gate.format_lines(tmp_path, sys.executable, "input.py") == {1, 7}


# --- security check: answer key from the plan, hand-written (not produced by bandit or the gate)
REPO = Path(__file__).resolve().parents[1]
TARGETS = ["src/a.py", "src/b.py"]
BASE_RESULTS = [("src/a.py", "B101", 3), ("src/a.py", "B608", 9)]
TEST_IDS = ["B101", "B105", "B608"]
BASELINE = {
    "nosec": 0,
    "skipped_tests": 0,
    "tests": TEST_IDS,
    "counts": {"src/a.py": {"B101": 1, "B608": 1}},
}
HELP = "options:\n  -h\n\nThe following tests were discovered and loaded:\n" + "".join(
    f"\t{test}\tname_{test}\n" for test in TEST_IDS
)
BANDIT_JSON = "tools/bandit-baseline.json"
GONE = [("src/a.py", "B101", 3)]
SYNTAX = [{"filename": "src/b.py", "reason": "syntax error while parsing AST from file"}]


def bandit_doc(results, errors=(), nosec=0, skipped=0, scanned=("src/a.py", "src/b.py")):
    rows = [{"filename": f, "test_id": t, "line_number": n} for f, t, n in results]
    return {
        "errors": list(errors),
        "metrics": {
            "_totals": {"nosec": nosec, "skipped_tests": skipped},
            **{f: {"nosec": 0} for f in scanned},
        },
        "results": rows,
        "tests": TEST_IDS,
    }


def keyed(findings):
    return [(f.tool, f.path, f.line, f.code) for f in findings]


@pytest.mark.parametrize(
    ("doc", "baseline", "expected", "words"),
    [
        (bandit_doc(BASE_RESULTS), BASELINE, [], ()),
        (
            bandit_doc([*BASE_RESULTS, ("src/a.py", "B608", 20)]),
            BASELINE,
            [("bandit", "src/a.py", 0, "B608")],
            ("new", "9", "20"),
        ),
        (
            bandit_doc([*BASE_RESULTS, ("src/b.py", "B105", 4)]),
            BASELINE,
            [("bandit", "src/b.py", 0, "B105")],
            ("new",),
        ),
        (
            bandit_doc(GONE),
            BASELINE,
            [("bandit", "src/a.py", 0, "B608")],
            ("stale", "--write-bandit-baseline"),
        ),
        (
            bandit_doc(BASE_RESULTS, scanned=("src/a.py",)),
            BASELINE,
            [("bandit", "src/b.py", 0, "FLOOR")],
            ("not scanned",),
        ),
        (
            bandit_doc(BASE_RESULTS, scanned=("src/a.py", "src/b.py", "src/c.py")),
            BASELINE,
            [("bandit", "src/c.py", 0, "FLOOR")],
            ("not a tracked target",),
        ),
        (
            bandit_doc(BASE_RESULTS, errors=SYNTAX),
            BASELINE,
            [("bandit", "src/b.py", 0, "ERROR")],
            ("syntax error while parsing",),
        ),
        (
            bandit_doc(BASE_RESULTS, nosec=1),
            BASELINE,
            [("bandit", BANDIT_JSON, 0, "NOSEC")],
            ("new",),
        ),
        (
            bandit_doc(BASE_RESULTS, skipped=1),
            BASELINE,
            [("bandit", BANDIT_JSON, 0, "SKIPPED")],
            ("new",),
        ),
        (
            bandit_doc(BASE_RESULTS),
            {**BASELINE, "nosec": 1},
            [("bandit", BANDIT_JSON, 0, "NOSEC")],
            ("stale",),
        ),
    ],
    ids=[
        "clean",
        "more",
        "new-file",
        "stale",
        "unscanned",
        "stray",
        "error",
        "nosec",
        "skipped",
        "nosec-stale",
    ],
)
def test_bandit_findings(doc, baseline, expected, words):
    found = quality_gate.bandit_findings(doc, baseline, TARGETS)
    assert keyed(found) == expected
    assert all(word in found[0].message for word in words)


def test_baseline_counts_and_text_round_trip():
    doc = bandit_doc([*BASE_RESULTS, ("src/a.py", "B101", 7)])
    expected = {**BASELINE, "counts": {"src/a.py": {"B101": 2, "B608": 1}}}
    baseline = quality_gate.bandit_baseline(doc, TEST_IDS)
    assert baseline == expected
    text = quality_gate.render_baseline(baseline)
    assert json.loads(text) == baseline
    assert sum('"src/a.py"' in line for line in text.splitlines()) == 1


def test_bandit_paths_are_normalised_in_one_place():
    doc = bandit_doc(BASE_RESULTS, errors=[{"filename": "src/b.py", "reason": "r"}])
    dotted = {
        **doc,
        "metrics": {(k if k == "_totals" else f"./{k}"): v for k, v in doc["metrics"].items()},
        "results": [{**r, "filename": f"./{r['filename']}"} for r in doc["results"]],
        "errors": [{"filename": "./src/b.py", "reason": "r"}],
    }
    out = quality_gate.normalise_bandit(dotted)
    assert set(out["metrics"]) == {"_totals", "src/a.py", "src/b.py"}
    assert keyed(quality_gate.bandit_findings(out, BASELINE, TARGETS)) == [
        ("bandit", "src/b.py", 0, "ERROR")
    ]


def test_real_bandit_reports_normalised_paths(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("assert 1\n", encoding="utf-8")
    (tmp_path / "src/b.py").write_text("x = 1\n", encoding="utf-8")
    out = quality_gate.bandit_report(tmp_path, sys.executable, TARGETS)
    assert set(out["metrics"]) - {"_totals"} == {"src/a.py", "src/b.py"}
    assert [(r["filename"], r["test_id"]) for r in out["results"]] == [("src/a.py", "B101")]
    assert out["errors"] == []
    assert "B101" in out["tests"]


PINS = {("pypdf", "6.21.2"), ("ok", "1.0")}
VULN = {"id": "CVE-2026-119203", "fix_versions": ["6.21.4"], "aliases": ["GHSA-5849-834g-hvw5"]}
AUDIT = {
    "dependencies": [
        {"name": "pypdf", "version": "6.21.2", "vulns": [VULN]},
        {"name": "ok", "version": "1.0", "vulns": []},
    ],
    "fixes": [],
}
CVE_ROW = ("pip-audit", "uv.lock", 0, "CVE-2026-119203")
FLOOR_ROW = ("pip-audit", "uv.lock", 0, "FLOOR")
EXPORT = "colorama==0.4.6 ; sys_platform == 'win32' \\\n    --hash=sha256:ab\n"
EXPORT += "plain==1.0 \\\n    --hash=sha256:cd\n# via x\n"
NO_PROD = {"auditReportVersion": 2, "vulnerabilities": {}, "metadata": {}}
NPM_AUDIT = {**NO_PROD, "metadata": {"dependencies": {"prod": 61, "dev": 539, "total": 599}}}
LOCKED = 60  # npm counts the root project in `prod`; the lockfile's non-dev entries exclude it
NPM_OK = {**NPM_AUDIT, "lockfilePackages": LOCKED}
NPM_HIGH = {**NPM_OK, "vulnerabilities": {"lodash": {"severity": "high", "range": "<4.17.21"}}}
NPM_ROW = ("npm-audit", "web/package-lock.json", 0)


def test_audit_findings_report_vulnerabilities_with_their_fix():
    found = quality_gate.audit_findings(AUDIT, PINS)
    assert keyed(found) == [CVE_ROW]
    assert "pypdf 6.21.2" in found[0].message
    assert "6.21.4" in found[0].message


@pytest.mark.parametrize(
    ("doc", "pins", "rows", "words"),
    [
        (
            {
                "dependencies": [
                    {"name": "pypdf", "version": "6.21.2", "vulns": []},
                    {"name": "ok", "skip_reason": "could not resolve"},
                ],
                "fixes": [],
            },
            PINS,
            [("pip-audit", "uv.lock", 0, "SKIPPED"), FLOOR_ROW],
            ("could not resolve", "ok==1.0"),
        ),
        (
            {"dependencies": [], "fixes": []},
            PINS,
            [FLOOR_ROW, FLOOR_ROW],
            ("pypdf==6.21.2", "ok==1.0"),
        ),
        (
            {"dependencies": AUDIT["dependencies"][:1]},
            PINS,
            [CVE_ROW, FLOOR_ROW],
            ("ok==1.0 not audited",),
        ),
        (AUDIT, {("pypdf", "6.21.2")}, [CVE_ROW, FLOOR_ROW], ("ok==1.0 not in the export",)),
    ],
    ids=["skipped", "empty", "missing", "extra"],
)
def test_audit_floor_and_skips(doc, pins, rows, words):
    found = quality_gate.audit_findings(doc, pins)
    assert sorted(keyed(found)) == sorted(rows)
    assert all(any(word in f.message for f in found) for word in words)


def test_markers_are_stripped_and_pins_read():
    stripped = EXPORT.replace(" ; sys_platform == 'win32'", "")
    assert quality_gate.strip_markers(EXPORT) == stripped
    pins = quality_gate.export_pins(EXPORT + "Typing_Extensions==4.16.0 \\\n")
    assert pins == {("colorama", "0.4.6"), ("plain", "1.0"), ("typing-extensions", "4.16.0")}


def audited(locked, **deps):
    return {**NPM_OK, "metadata": {"dependencies": deps}, "lockfilePackages": locked}


@pytest.mark.parametrize(
    ("doc", "expected", "words"),
    [
        (NPM_OK, [], ()),
        (audited(LOCKED, prod=1, dev=599, total=599), [(*NPM_ROW, "FLOOR")], ("0 non-dev",)),
        ({**NO_PROD, "lockfilePackages": LOCKED}, [(*NPM_ROW, "FLOOR")], ()),
        (NPM_HIGH, [(*NPM_ROW, "high")], ("lodash", "<4.17.21")),
        (audited(0, prod=1, dev=0, total=0), [(*NPM_ROW, "FLOOR")], ("has 0",)),
        (audited(0, prod=1, dev=1, total=1), [(*NPM_ROW, "FLOOR")], ("has 0",)),
        (audited(1, prod=1, dev=1, total=1), [(*NPM_ROW, "FLOOR")], ("0 non-dev",)),
        (audited(59, prod=61, dev=539, total=599), [(*NPM_ROW, "FLOOR")], ("60", "59")),
        (audited(3, prod=2, dev=0, optional=2, total=3), [], ()),
        (audited(5, prod=5, dev=0, peer=1, total=5), [], ()),
        (audited(15, prod=15, dev=0, optional=1, total=15), [], ()),
    ],
    ids=[
        "clean",
        "no-prod",
        "no-metadata",
        "high",
        "root-only",
        "all-dev",
        "out-of-sync",
        "mismatch",
        "optional",
        "peer",
        "transitive-optional",
    ],
)
def test_npm_findings(doc, expected, words):
    found = quality_gate.npm_findings(doc)
    assert keyed(found) == expected
    assert all(word in found[0].message for word in words)


@pytest.mark.parametrize(
    "call",
    [
        lambda: quality_gate.npm_findings(
            {"metadata": {"dependencies": {"total": 3, "dev": 2}}, "lockfilePackages": 1}
        ),
        lambda: quality_gate.npm_findings({"metadata": [], "vulnerabilities": {}}),
        lambda: quality_gate.npm_findings({"metadata": NPM_AUDIT["metadata"]}),
        lambda: quality_gate.audit_findings({"dependencies": [{"name": "x"}]}, set()),
        lambda: quality_gate.bandit_findings(
            {"metrics": {}, "results": [], "errors": []}, BASELINE, TARGETS
        ),
    ],
    ids=[
        "npm-no-vulnerabilities",
        "npm-metadata-list",
        "npm-no-lock-count",
        "audit-no-version",
        "bandit-no-totals",
    ],
)
def test_a_malformed_report_is_a_gate_error(call):
    with pytest.raises(quality_gate.GateError):
        call()


def test_audit_findings_are_sorted():
    rows = quality_gate.audit_findings(
        {
            "dependencies": [
                {"name": "b", "version": "1", "vulns": [{**VULN, "id": "Z"}]},
                {"name": "a", "version": "1", "vulns": [{**VULN, "id": "Y"}]},
            ]
        },
        {("a", "1"), ("b", "1")},
    )
    assert [f.code for f in rows] == ["Y", "Z"]


def test_a_security_summary_names_no_changed_files(monkeypatch, capsys):
    monkeypatch.setattr(quality_gate, "security_findings", lambda *_: [])
    assert quality_gate.main(["--checks", "security"]) == 0
    assert capsys.readouterr().out.strip() == "quality gate: 0 finding(s)"


def test_an_npm_error_report_is_a_gate_error():
    with pytest.raises(quality_gate.GateError):
        quality_gate.npm_findings({"error": {"code": "ENOLOCK", "summary": "x"}})


@pytest.mark.parametrize("content", [None, "not json", "[1]"])
def test_an_unreadable_report_is_a_gate_error(tmp_path, content):
    path = tmp_path / "r.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(quality_gate.GateError):
        quality_gate.load_report(path, "bandit")


def test_a_gate_without_uv_exits_2(monkeypatch, capsys):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    assert quality_gate.main(["--root", str(REPO), "--checks", "security"]) == 2
    assert "uv" in capsys.readouterr().err


def test_a_missing_interpreter_is_a_gate_error(tmp_path):
    with pytest.raises(quality_gate.GateError):
        quality_gate.run_gate(REPO, "HEAD", python=str(tmp_path / "no-python"), checks="security")


def test_an_unknown_check_exits_2():
    with pytest.raises(SystemExit) as stop:
        quality_gate.main(["--checks", "nonsense"])
    assert stop.value.code == 2


class Tools:
    """A stand-in for ``_run``: records each argv and answers by tool, writing the canned report
    to the path after ``-o`` and capturing the file after ``-r`` while it exists."""

    def __init__(self, monkeypatch, replies):
        self.argvs, self.req, self.replies = [], None, replies
        self.real = quality_gate._run
        monkeypatch.setattr(quality_gate, "_run", self)
        monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")

    def __call__(self, argv, cwd, env=None):
        if argv[0] == "git":  # the repository is real; only the tools are canned
            return self.real(argv, cwd, env)
        self.argvs.append(argv)
        key = next((k for k in ("bandit", "pip_audit", "export") if k in argv), argv[0][-3:])
        quiet = (0, "", "", None)  # a `--version` probe always succeeds
        if "--help" in argv:  # bandit's list of loaded tests
            return subprocess.CompletedProcess(argv, 0, self.replies.get("help", HELP), "")
        rc, stdout, stderr, payload = quiet if "--version" in argv else self.replies.get(key, quiet)
        if payload is not None and "-o" in argv:
            body = payload if isinstance(payload, str) else json.dumps(payload)
            Path(argv[argv.index("-o") + 1]).write_text(body, encoding="utf-8")
        if "-r" in argv:
            self.req = Path(argv[argv.index("-r") + 1]).read_text(encoding="utf-8")
        return subprocess.CompletedProcess(argv, rc, stdout, stderr)

    def scans(self):
        return [a for a in self.argvs if "--version" not in a and "--help" not in a]


EXPORT_RAW = "pypdf==6.21.2 ; python_version >= '3.9' \\\n    --hash=sha256:ab\n"
AUDIT_OK = {"dependencies": [{"name": "pypdf", "version": "6.21.2", "vulns": []}], "fixes": []}


def test_bandit_argv_and_exit_codes(monkeypatch):
    tools = Tools(monkeypatch, {"bandit": (0, "", "", bandit_doc(BASE_RESULTS))})
    quality_gate.bandit_report(REPO, "py", TARGETS)
    argv = tools.argvs[0]
    assert argv == ["py", "-P", "-m", "bandit", "-q", "-f", "json", "-o", argv[8], *TARGETS]
    assert argv[8].endswith(".json")


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        ((2, "", "x", bandit_doc(BASE_RESULTS)), "exit 2"),
        ((0, "", "Bandit internal error: plugin B101", bandit_doc(BASE_RESULTS)), "internal error"),
        ((1, "", "WARNING no tests", bandit_doc(BASE_RESULTS)), "WARNING no tests"),
    ],
    ids=["exit-2", "stderr-on-exit-0", "stderr-on-exit-1"],
)
def test_a_bandit_failure_or_stderr_is_a_gate_error(monkeypatch, reply, words):
    Tools(monkeypatch, {"bandit": reply})
    with pytest.raises(quality_gate.GateError, match=words):
        quality_gate.bandit_report(REPO, "py", TARGETS)


def test_pip_audit_argv_and_stripped_requirements(monkeypatch):
    tools = Tools(
        monkeypatch, {"export": (0, "", "", EXPORT_RAW), "pip_audit": (0, "", "", AUDIT_OK)}
    )
    report, pins = quality_gate.pip_audit_report(REPO, "py")
    export, audit = tools.argvs
    flags = ["--locked", "--all-extras", "--all-groups", "--no-emit-project"]
    assert export == [
        "/bin/uv",
        "export",
        *flags,
        "--format",
        "requirements-txt",
        "-q",
        "-o",
        export[10],
    ]
    assert audit == [
        *["py", "-P", "-m", "pip_audit", "--strict", "--disable-pip", "--require-hashes"],
        *["--progress-spinner", "off", "-f", "json", "-o", audit[12], "-r", audit[14]],
    ]
    assert " ; " not in tools.req
    assert (report, pins) == (AUDIT_OK, {("pypdf", "6.21.2")})


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        ((1, "", "boom", None), "boom"),
        ((2, "", "bad", AUDIT_OK), "exit 2"),
        ((1, "", "quiet", AUDIT_OK), "nothing to report"),
    ],
    ids=["no-report", "exit-2", "empty-exit-1"],
)
def test_pip_audit_failures_carry_the_reason(monkeypatch, reply, words):
    Tools(monkeypatch, {"export": (0, "", "", EXPORT_RAW), "pip_audit": reply})
    with pytest.raises(quality_gate.GateError, match=words):
        quality_gate.pip_audit_report(REPO, "py")


@pytest.mark.parametrize(
    ("rc", "doc", "ok"),
    [(0, NPM_AUDIT, True), (1, NPM_AUDIT, False), (3, NPM_AUDIT, False), (0, [1], False)],
    ids=["clean", "exit-1-empty", "exit-3", "not-an-object"],
)
def test_npm_argv_and_exit_codes(monkeypatch, rc, doc, ok):
    tools = Tools(monkeypatch, {"npm": (rc, json.dumps(doc), "", None)})
    if ok:
        assert quality_gate.npm_report(REPO) == {
            **NPM_AUDIT,
            "lockfilePackages": quality_gate.npm_lock_count(REPO),
        }
        assert tools.argvs[0] == [
            "/bin/npm",
            "--prefix",
            "web",
            "audit",
            "--omit=dev",
            "--offline=false",
            "--package-lock=true",
            "--json",
        ]
    else:
        with pytest.raises(quality_gate.GateError):
            quality_gate.npm_report(REPO)


def _tracked_repo(tmp_path, names):
    repo = _repo(tmp_path)
    for name in names:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    return repo


def test_no_tracked_python_file_is_a_gate_error(tmp_path):
    with pytest.raises(quality_gate.GateError):
        quality_gate.bandit_targets(_repo(tmp_path))
    assert quality_gate.bandit_targets(_tracked_repo(tmp_path, ["src/b.py", "src/a.py"])) == TARGETS


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        (bandit_doc(BASE_RESULTS, scanned=("src/a.py",)), [("bandit", "src/b.py", 0, "FLOOR")]),
        (bandit_doc(BASE_RESULTS, errors=SYNTAX), [("bandit", "src/b.py", 0, "ERROR")]),
    ],
    ids=["unscanned", "error"],
)
def test_a_broken_scan_writes_no_baseline(monkeypatch, tmp_path, doc, expected):
    repo = _tracked_repo(tmp_path, TARGETS)
    Tools(monkeypatch, {"bandit": (1, "", "", doc)})
    assert keyed(quality_gate.write_bandit_baseline(repo, "py")) == expected
    assert not (repo / BANDIT_JSON).exists()


def test_a_sound_scan_writes_the_baseline(monkeypatch, tmp_path):
    repo = _tracked_repo(tmp_path, [*TARGETS, "tools/x.py"])
    Tools(
        monkeypatch,
        {"bandit": (1, "", "", bandit_doc(BASE_RESULTS, scanned=(*TARGETS, "tools/x.py")))},
    )
    assert quality_gate.write_bandit_baseline(repo, "py") == []
    assert json.loads((repo / BANDIT_JSON).read_text(encoding="utf-8")) == BASELINE


RUNTIME = "apps/issuer-library/packaging/runtime.py"
LOCK_JSON = {
    "packages": {
        "": {"name": "w"},
        "node_modules/a": {"version": "1"},
        "node_modules/b": {"version": "1", "dev": True},
        "node_modules/c": {"version": "1", "dev": False},
    }
}


def _runtime(repo, source):
    (repo / RUNTIME).parent.mkdir(parents=True, exist_ok=True)
    (repo / RUNTIME).write_text(source, encoding="utf-8")


def test_security_findings_run_every_tool_and_keep_every_finding(monkeypatch, tmp_path):
    repo = _tracked_repo(tmp_path, TARGETS)
    (repo / "tools").mkdir()
    (repo / "web").mkdir()
    (repo / BANDIT_JSON).write_text(quality_gate.render_baseline(BASELINE), encoding="utf-8")
    (repo / "web/package-lock.json").write_text(json.dumps(LOCK_JSON), encoding="utf-8")
    _runtime(repo, 'PINS = {"pypdf": "6.21.2", "stale": "9"}\n')
    npm = {**NPM_HIGH, "metadata": {"dependencies": {"total": 3, "dev": 1}}}
    new = bandit_doc([*BASE_RESULTS, ("src/a.py", "B608", 20)])
    tools = Tools(
        monkeypatch,
        {
            "bandit": (1, "", "", new),
            "export": (0, "", "", "pypdf==6.21.2 \\\n    --hash=sha256:ab\nok==1.0 \\\n"),
            "pip_audit": (1, "", "", AUDIT),
            "npm": (1, json.dumps(npm), "", None),
        },
    )
    found = quality_gate.security_findings(repo, "py")
    assert [
        next(a for a in argv if a in ("bandit", "export", "pip_audit") or "npm" in a)
        for argv in tools.scans()
    ] == ["bandit", "export", "pip_audit", "/bin/npm"]
    assert sorted(keyed(found)) == sorted(
        [
            ("bandit", "src/a.py", 0, "B608"),
            CVE_ROW,
            (*NPM_ROW, "high"),
            ("pip-audit", RUNTIME, 0, "FLOOR"),
        ]
    )
    assert "stale==9" in next(f.message for f in found if f.path == RUNTIME)


@pytest.mark.parametrize(
    ("ids", "words"),
    [
        (TEST_IDS, ()),
        ([*TEST_IDS[:2]], ("missing", "B608")),
        ([*TEST_IDS, "B999"], ("extra", "B999")),
    ],
    ids=["same", "missing", "extra"],
)
def test_the_loaded_bandit_tests_equal_the_baseline_list(ids, words):
    found = quality_gate.bandit_findings(
        {**bandit_doc(BASE_RESULTS), "tests": ids}, BASELINE, TARGETS
    )
    assert keyed(found) == ([] if not words else [("bandit", BANDIT_JSON, 0, "FLOOR")])
    assert all(word in found[0].message for word in words)


def test_bandit_test_ids_come_from_the_scanning_interpreter(monkeypatch):
    tools = Tools(monkeypatch, {})
    assert quality_gate.bandit_test_ids(REPO, "py") == TEST_IDS
    assert tools.argvs == [["py", "-P", "-m", "bandit", "--help"]]
    Tools(monkeypatch, {"help": "no tests listed"})
    with pytest.raises(quality_gate.GateError):
        quality_gate.bandit_test_ids(REPO, "py")


def test_real_bandit_lists_its_loaded_tests():
    assert {"B101", "B501"} <= set(quality_gate.bandit_test_ids(REPO, sys.executable))


def test_the_preflight_runs_each_tool_without_the_working_directory_on_the_path(monkeypatch):
    tools = Tools(monkeypatch, {})
    quality_gate.security_preflight(REPO, "py")
    assert tools.argvs == [["py", "-P", "-m", m, "--version"] for m in ("bandit", "pip_audit")]


@pytest.mark.parametrize(
    "text",
    [
        None,
        "not json",
        '{"nosec": 0, "nosec": 1, "skipped_tests": 0, "tests": [], "counts": {}}',
        json.dumps(BASELINE),  # the same data, not in the committed form
        quality_gate.render_baseline(BASELINE).replace('"B101": 1', '"B101": 1, "B101": 2'),
    ],
    ids=["missing", "not-json", "duplicate-top", "not-rendered", "duplicate-nested"],
)
def test_a_baseline_is_read_only_in_its_committed_form(tmp_path, text):
    (tmp_path / "tools").mkdir()
    if text is not None:
        (tmp_path / BANDIT_JSON).write_text(text, encoding="utf-8")
    with pytest.raises(quality_gate.GateError):
        quality_gate.load_baseline(tmp_path)
    (tmp_path / "tools").joinpath("bandit-baseline.json").write_text(
        quality_gate.render_baseline(BASELINE), encoding="utf-8"
    )
    assert quality_gate.load_baseline(tmp_path) == BASELINE


@pytest.mark.parametrize(
    ("source", "pins"),
    [
        ('PINS = {"Py_PDF": "1.0", "b": "2"}\n', {("py-pdf", "1.0"), ("b", "2")}),
        ('X = 1\nPINS: dict = {"a": "1"}\n', {("a", "1")}),
        ("X = 1\n", None),
        ("PINS = dict(a='1')\n", None),
        ('PINS = {"a": 1}\n', None),
        ("PINS = (\n", None),
    ],
    ids=["assign", "annotated", "missing", "not-literal", "not-strings", "syntax"],
)
def test_the_packaged_runtime_pins_are_read_without_running_the_file(tmp_path, source, pins):
    _runtime(tmp_path, source)
    if pins is None:
        with pytest.raises(quality_gate.GateError):
            quality_gate.runtime_pins(tmp_path)
    else:
        assert quality_gate.runtime_pins(tmp_path) == pins


@pytest.mark.parametrize(
    ("runtime", "words"),
    [
        ({("pypdf", "6.21.2")}, ()),
        (set(), ()),
        ({("pypdf", "6.21.1")}, ("pypdf==6.21.1",)),
    ],
    ids=["subset", "empty", "stale"],
)
def test_a_runtime_pin_outside_the_export_is_a_floor_finding(runtime, words):
    found = quality_gate.runtime_findings(runtime, {("pypdf", "6.21.2"), ("ok", "1.0")})
    assert keyed(found) == ([("pip-audit", RUNTIME, 0, "FLOOR")] if words else [])
    assert all(word in found[0].message for word in words)


@pytest.mark.parametrize(
    ("lock", "count"),
    [(LOCK_JSON, 2), ({"packages": {"": {}}}, 0), ({"packages": {}}, 0)],
    ids=["mixed", "root-only", "empty"],
)
def test_the_lockfile_counts_its_non_dev_packages_without_the_root(tmp_path, lock, count):
    (tmp_path / "web").mkdir()
    (tmp_path / "web/package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    assert quality_gate.npm_lock_count(tmp_path) == count


@pytest.mark.parametrize("content", [None, "[1]", '{"packages": []}', '{"name": "w"}'])
def test_an_unusable_lockfile_is_a_gate_error(tmp_path, content):
    (tmp_path / "web").mkdir()
    if content is not None:
        (tmp_path / "web/package-lock.json").write_text(content, encoding="utf-8")
    with pytest.raises(quality_gate.GateError):
        quality_gate.npm_lock_count(tmp_path)


_SORTED_IMPORT = "from os import (\n    getcwd,\n    path,\n)\n\nprint(getcwd, path)\n"


def _import_findings(repo: Path, after: str, before: str = _SORTED_IMPORT) -> list[str]:
    (repo / "m.py").write_text(before, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "m.py").write_text(after, encoding="utf-8")
    result = quality_gate.code_gate(repo, "HEAD")
    return [f"{f.line}:{f.code}" for f in result.findings if f.code == "I001"]


def test_a_name_added_inside_an_import_block_reports_the_block_finding(tmp_path):
    # Ruff reports I001 at the block's first line; the changed line is inside its range.
    after = _SORTED_IMPORT.replace("    getcwd,\n", "    getcwd,\n    environ,\n")
    assert _import_findings(_repo(tmp_path), after) == ["1:I001"]


def test_an_unsorted_import_block_with_no_changed_line_in_it_stays_out_of_scope(tmp_path):
    unsorted = "from os import (\n    path,\n    getcwd,\n)\n\nprint(getcwd, path)\n"
    after = unsorted + "print(1)\n"
    assert _import_findings(_repo(tmp_path), after, before=unsorted) == []


def test_a_ruff_row_without_an_end_row_fails_loudly() -> None:
    with pytest.raises(quality_gate.GateError, match="ruff"):
        quality_gate._range_end({"filename": "x.py"})
