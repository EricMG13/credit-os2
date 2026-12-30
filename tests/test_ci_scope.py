"""`tools/ci_scope.py`: which suites a pull request can skip in `checks.yml`.

The answer keys are literal: each case names the changed files and whether the Python shards and
the web suite must run. Anything the allow-list does not name runs both.
"""

from __future__ import annotations

import ast
import io
import json
import re
import shutil
import subprocess  # nosec B404
import sys
from collections.abc import Hashable, Iterator, Sequence
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ci_scope

BOTH = (True, True)  # (Python shards, web suite)
WEB_ONLY = (False, True)
NEITHER = (False, False)
IQ_ONLY = (True, False)


def modified(*paths: str) -> list[tuple[str, str]]:
    return [("M", path) for path in paths]


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (("web/src/pages/Kit.tsx", "web/scripts/kit-chrome.mjs"), WEB_ONLY),
        (("web/src/pages/Kit.tsx", "VERIFICATION.md"), WEB_ONLY),
        (("web/src/pages/Kit.tsx", "src/deploy_vii/render.py"), BOTH),
        (("web/src/pages/Kit.tsx", "web/src/fixtures/build_fixtures.py"), BOTH),
        # rulings that are configuration
        (("docs/rulings/2026-11-11-run-start-submit.md",), BOTH),
        (("docs/rulings/2026-12-20-signal-ai-pass.md",), BOTH),
        ((".github/workflows/checks.yml",), BOTH),
        ((), BOTH),
        # docs only
        (("VERIFICATION.md", "docs/rulings/2026-12-02-pr-manager.md"), NEITHER),
        (("docs/superpowers/plans/new-plan.md", "docs/audit/2026-12-20/report.md"), NEITHER),
        (("README.md", "PRODUCT.md", "docs/QUALITY-GATE.md"), NEITHER),
        # docs plus one source file
        (("VERIFICATION.md", "src/deploy_workflow/changes.py"), BOTH),
        # method, prompt, product and instruction Markdown is product content
        (("docs/reuse/selected-methods/CANON_SHARED.md",), BOTH),
        (("docs/methodology/portfolio-recommendation.md",), BOTH),
        (("prompts/CP-1.md",), BOTH),
        (("src/deploy_vii/methods/cp1a.md",), BOTH),
        (("src/deploy_workflow/prompts/texts/step.md",), BOTH),
        (("proof/handoffs/CP-5.md",), BOTH),
        (("AGENTS.md",), BOTH),
        (("CLAUDE.md",), BOTH),
        ((".claude/agents/mx-feature.md",), BOTH),
        ((".agents/skills/pr-manager/SKILL.md",), BOTH),
        # the web tests read these
        (("DESIGN.md",), BOTH),
        (("docs/design/design-system.md",), BOTH),
        # unknown, and not Markdown under docs
        (("docs/templates/context-form.html",), BOTH),
        (("docs/audit/2026-12-20/probe.py",), BOTH),
        (("web/package-lock.json",), BOTH),
        (("web/vitest.config.ts",), BOTH),
        (("something-new.txt",), BOTH),
    ],
)
def test_scope_of_changed_files(paths, expected):
    assert ci_scope.scope(modified(*paths)) == expected


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (("src/deploy_workflow/iq/store.py", "tests/test_iq_store.py"), IQ_ONLY),
        (
            (
                "src/deploy_workflow/iq/store.py",
                "tests/iq_1b_fixtures.py",
                ".importlinter",
                "docs/superpowers/plans/2026-12-14-iq-slice-1b.md",
            ),
            IQ_ONLY,
        ),
        (("tests/test_iq_store.py",), IQ_ONLY),
        ((".importlinter",), IQ_ONLY),
        (("src/deploy_workflow/iq/store.py", "src/deploy_workflow/changes.py"), BOTH),
        (("src/deploy_workflow/iq/store.py", "web/src/pages/Kit.tsx"), BOTH),
        (("src/deploy_workflow/iq_other.py",), BOTH),
        (("tests/test_iqfoo.py",), BOTH),
        (("tests/iq_fixture.json",), BOTH),
        (("src/deploy_workflow/iq/store.py", ".github/workflows/checks.yml"), BOTH),
    ],
)
def test_iq_only_changes_skip_the_web_suite(paths, expected):
    assert ci_scope.scope(modified(*paths)) == expected


@pytest.mark.parametrize("status", ["A", "D"])
def test_iq_adds_and_deletes_skip_the_web_suite(status):
    assert ci_scope.scope([(status, "src/deploy_workflow/iq/store.py")]) == IQ_ONLY


def test_a_rename_inside_iq_runs_everything():
    assert ci_scope.scope([("R100", "src/deploy_workflow/iq/new.py")]) == BOTH


def test_iq_changes_run_everything_once_iq_is_imported():
    paths = ("src/deploy_workflow/iq/store.py", "tests/test_iq_store.py")
    assert ci_scope.scope(modified(*paths), exempt_iq=False) == BOTH
    assert ci_scope.scope(modified(".importlinter"), exempt_iq=False) == IQ_ONLY


@pytest.mark.parametrize(
    ("path", "text", "imports"),
    [
        ("src/deploy_workflow/server.py", "from deploy_workflow import accounts, iq\n", True),
        ("src/deploy_workflow/a.py", "from deploy_workflow import (\n    iq,\n)\n", True),
        ("src/deploy_workflow/b.py", "from . import changes, iq\n", True),
        ("src/deploy_workflow/c.py", "from .iq.store import open_store\n", True),
        ("src/deploy_workflow/sub/d.py", "from ..iq import store\n", True),
        ("react_frontend/e.py", "import deploy_workflow.iq.store\n", True),
        ("apps/f.py", 'import importlib\nimportlib.import_module("deploy_workflow.iq")\n', True),
        ("proof/serve.py", "from deploy_workflow.iq.runtime import Runtime\n", True),
        ("src/deploy_workflow/g.py", "iq = (\n", True),
        (
            "src/deploy_workflow/h.py",
            "from deploy_workflow import iq_other\nimport deploy_workflow.iqx\n",
            False,
        ),
        ("src/deploy_workflow/iq/store.py", "from deploy_workflow.iq import schema\n", False),
        ("proof/iq_scripted_runtime.py", "import deploy_workflow.iq.runtime\n", False),
        ("tests/test_x.py", "import deploy_workflow.iq\n", False),
        ("src/deploy_workflow/k.py", "import deploy_workflow.changes\n", False),
        (
            "src/deploy_workflow/m.py",
            'import importlib\nimportlib.import_module(".iq", "deploy_workflow")\n',
            True,
        ),
        ("react_frontend/n.py", "import deploy_workflow\ndeploy_workflow.iq.store.open()\n", True),
        ("react_frontend/o.py", "from deploy_workflow import *\niq.store.open()\n", True),
        ("apps/p.py", 'name = "liquidity"\nunique = 1\n', False),
    ],
)
def test_iq_importers(tmp_path, path, text, imports):
    (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / path).write_text(text)
    assert ci_scope.iq_importers(tmp_path) == ([path] if imports else [])


@pytest.mark.parametrize(
    "path",
    [
        "web/src/pages/signal/slice.ts",
        "web/src/pages/signal/logo-data.ts",
        "web/src/pages/signal/live/snapshot.sample.json",
        "web/src/pages/connected/api.ts",
        "web/src/pages/connected/publishedReport.ts",
        "web/src/pages/connected/reportView.ts",
        "web/src/pages/connected/report/Downside.tsx",
        "web/src/pages/connected/report/overview/stressData.ts",
        "web/src/pages/connected/report/leads/fixtures/cp2e_tdg_replay.md",
        "web/src/pages/connected/report/leads/fixtures/cp4c_tdg_replay.md",
        "web/src/pages/connected/coverage/direction.ts",
        "web/src/pages/connected/start/StartPage.tsx",
        "web/scripts/reporting-currency-pages.mjs",
        "web/public/data.js",
    ],
)
def test_a_web_file_a_python_test_reads_runs_the_shards(path):
    assert ci_scope.scope(modified(path)) == BOTH


def test_the_quality_loop_anchor_files_run_the_shards():
    """`test_quality_loop_tools.py::test_real_repository_anchors` reads each of these."""
    sources = json.loads(
        (ROOT / "docs/audit/2026-12-04-quality-loop/tools/anchor-sources.json").read_text()
    )
    anchored = [s["file"] for s in sources if s.get("file", "").startswith("web/")]
    assert anchored
    assert [p for p in anchored if not ci_scope.scope(modified(p))[0]] == []


def test_the_signal_reader_bundle_runs_the_shards():
    """`signal_reader_check` bundles slice.ts: every file it imports, however far, counts."""
    seen: set[Path] = set()
    queue = [ROOT / "web/src/pages/signal/slice.ts"]
    while queue:
        source = queue.pop()
        if source in seen:
            continue
        seen.add(source)
        # `import type` is erased by esbuild, so it brings nothing into the bundle.
        imported = r"""(?m)^(?:import|export)\b(?!\s+type\b)[^;"']*?["'](\.[^"']+)["']"""
        for name in re.findall(imported, source.read_text()):
            found = [
                candidate
                for suffix in ("", ".ts", ".tsx")
                if (candidate := (source.parent / f"{name}{suffix}").resolve()).is_file()
            ]
            assert found, f"{source}: {name}"
            queue.append(found[0])
    assert len(seen) > 1
    names = [path.relative_to(ROOT).as_posix() for path in seen]
    assert [p for p in names if not ci_scope.scope(modified(p))[0]] == []


@pytest.mark.parametrize("status", ["R100", "R087", "C100", "T", "U", "X"])
def test_any_status_but_add_modify_delete_runs_everything(status):
    assert ci_scope.scope([(status, "web/src/pages/Kit.tsx")]) == BOTH


@pytest.mark.parametrize("status", ["A", "M", "D"])
def test_add_modify_delete_follow_the_allow_list(status):
    assert ci_scope.scope([(status, "web/src/pages/Kit.tsx")]) == WEB_ONLY


def _git(repo: Path, *args: str) -> str:
    git = shutil.which("git")
    assert git is not None
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false"]
    return subprocess.run(  # nosec B603
        [git, *identity, *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _repo(tmp_path: Path) -> tuple[Path, str]:
    """A repository holding the two scripts, as a checkout on the runner does."""
    _git(tmp_path, "init", "-q")
    for folder in ("src", "tools"):
        (tmp_path / folder).mkdir()
    for script in ("ci_scope.py", "ci_scope.sh"):
        shutil.copy(ROOT / "tools" / script, tmp_path / "tools" / script)
    (tmp_path / "src/moved.ts").write_text("export const a = 1;\n" * 20)
    return tmp_path, _commit(tmp_path, "base")


def _step(repo: Path, base: str) -> subprocess.CompletedProcess[str]:
    """What the workflow's detection step runs."""
    bash = shutil.which("bash")
    assert bash is not None
    return subprocess.run(  # nosec B603
        [bash, "tools/ci_scope.sh", base], cwd=repo, check=True, capture_output=True, text=True
    )


EVERYTHING = "python=true\nweb=true\n"


def _pull_request(repo: Path) -> None:
    """Check out what the runner does: a merge commit whose first parent is the base tip and
    whose second is the pull request's head."""
    _git(repo, "branch", "-f", "pr", "HEAD")
    _git(repo, "reset", "-q", "--hard", "HEAD~1")
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "pr")


def test_a_rename_from_src_to_web_runs_everything(tmp_path):
    repo, base = _repo(tmp_path)
    (repo / "web/src").mkdir(parents=True)
    (repo / "src/moved.ts").rename(repo / "web/src/moved.ts")
    _commit(repo, "move")
    _pull_request(repo)
    done = _step(repo, base)
    assert "ci_scope: R100 'web/src/moved.ts'" in done.stderr
    assert done.stdout == EVERYTHING


@pytest.mark.parametrize(
    ("path", "outputs"),
    [
        ("web/src/new é file.tsx", "python=false\nweb=true\n"),
        ("VERIFICATION.md", "python=false\nweb=false\n"),
        ("src/a.py", EVERYTHING),
    ],
)
def test_the_step_outputs_for_a_pull_request(tmp_path, path, outputs):
    repo, base = _repo(tmp_path)
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text("x\n")
    _commit(repo, "change")
    _pull_request(repo)
    assert _step(repo, base).stdout == outputs


def test_a_stale_event_base_cannot_hide_a_change(tmp_path):
    """The base branch moved after the event's base commit, and the pull request merged it and
    dropped its source change: against that commit only the document differs."""
    repo, stale = _repo(tmp_path)
    main = _git(repo, "symbolic-ref", "--short", "HEAD")
    _git(repo, "checkout", "-q", "-b", "pr")
    (repo / "VERIFICATION.md").write_text("x\n")
    _commit(repo, "docs")
    _git(repo, "checkout", "-q", main)
    (repo / "src/moved.ts").write_text("export const a = 2;\n")
    _commit(repo, "main moves on")
    _git(repo, "checkout", "-q", "pr")
    _git(repo, "merge", "-q", "--no-ff", "--no-commit", main)
    _git(repo, "checkout", stale, "--", "src/moved.ts")
    _commit(repo, "merge main, dropping its change")
    _git(repo, "checkout", "-q", main)
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "pr")
    assert _step(repo, stale).stdout == EVERYTHING


def test_an_empty_diff_runs_everything(tmp_path):
    repo, base = _repo(tmp_path)
    _git(repo, "commit", "-q", "--allow-empty", "-m", "nothing")
    _pull_request(repo)
    assert _step(repo, base).stdout == EVERYTHING


def _iq_pull_request(tmp_path: Path, *base_files: tuple[str, str]) -> tuple[Path, str]:
    """A pull request changing only an IQ module, on a base that also holds `base_files`."""
    repo, _ = _repo(tmp_path)
    for path, text in (("src/deploy_workflow/iq/store.py", "X = 1\n"), *base_files):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    base = _commit(repo, "base with IQ")
    (repo / "src/deploy_workflow/iq/store.py").write_text("X = 2\n")
    _commit(repo, "IQ change")
    _pull_request(repo)
    return repo, base


def test_an_iq_only_pull_request_skips_the_web_suite(tmp_path):
    repo, base = _iq_pull_request(tmp_path)
    assert _step(repo, base).stdout == "python=true\nweb=false\n"


def test_an_iq_only_pull_request_runs_everything_once_iq_is_imported(tmp_path):
    importer = ("src/deploy_workflow/app.py", "from deploy_workflow import accounts, iq\n")
    repo, base = _iq_pull_request(tmp_path, importer)
    done = _step(repo, base)
    assert "ci_scope: 'src/deploy_workflow/app.py' mentions IQ" in done.stderr
    assert done.stdout == EVERYTHING


def test_a_pull_request_without_iq_paths_does_not_scan(tmp_path, monkeypatch):
    def fail(root: Path) -> list[str]:
        raise AssertionError("scanned")

    monkeypatch.setattr(ci_scope, "iq_importers", fail)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"M\0web/src/pages/Kit.tsx\0")))
    assert ci_scope.main([]) == 0


def _docs_commit(repo: Path) -> None:
    (repo / "VERIFICATION.md").write_text("x\n")
    _commit(repo, "docs")


def test_no_base_runs_everything(tmp_path):
    """A merge group and a manual run pass no base."""
    repo, _ = _repo(tmp_path)
    _docs_commit(repo)
    _pull_request(repo)
    done = _step(repo, "")
    assert done.stdout == EVERYTHING
    assert "everything runs" in done.stderr


def test_a_head_that_is_not_a_merge_runs_everything(tmp_path):
    repo, base = _repo(tmp_path)
    _docs_commit(repo)
    done = _step(repo, base)
    assert done.stdout == EVERYTHING
    assert "everything runs" in done.stderr


def test_a_merge_of_more_than_two_commits_runs_everything(tmp_path):
    repo, base = _repo(tmp_path)
    for name in ("one", "two"):
        _git(repo, "checkout", "-q", "-b", name, base)
        (repo / f"{name}.md").write_text("x\n")
        _commit(repo, name)
    _git(repo, "checkout", "-q", "-b", "octopus", base)
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "one", "two")
    assert _step(repo, base).stdout == EVERYTHING


def test_a_shallow_clone_without_the_parent_runs_everything(tmp_path):
    (tmp_path / "full").mkdir()
    repo, base = _repo(tmp_path / "full")
    _docs_commit(repo)
    _pull_request(repo)
    _git(tmp_path, "clone", "-q", "--depth", "1", repo.as_uri(), "shallow")
    done = _step(tmp_path / "shallow", base)
    assert done.stdout == EVERYTHING
    assert "everything runs" in done.stderr


def test_the_listed_tests_exist_and_include_the_repo_rules():
    assert "tests/test_repo_rules.py" in ci_scope.TESTS_WHEN_SKIPPED
    assert [p for p in ci_scope.TESTS_WHEN_SKIPPED if not (ROOT / p).is_file()] == []


def test_list_tests_prints_one_path_per_line(capsys):
    assert ci_scope.main(["--list-tests"]) == 0
    assert capsys.readouterr().out.splitlines() == list(ci_scope.TESTS_WHEN_SKIPPED)


# Files that name a documentation path without reading the repository's copy.
NAMES_ONLY = frozenset(
    {
        "apps/issuer-library/packaging/build.py",  # its own README.md
        "tests/test_dev_done_gate.py",  # a fixture repository's
        "tests/test_dev_ledger.py",  # a fixture repository's, and git history
        "tests/test_gemini_hooks.py",  # a path in a hook payload
        "tests/test_inbox_teams.py",  # docs/design/teams-cards/README.md
        "tests/test_issuer_library_packaging.py",  # a fixture tree's
        "tests/test_signal_ai_ruling.py",  # a temporary rulings folder's
        "tools/package_react_windows.py",  # the list test_package_react_windows.py checks
        "tools/synthetic_market_data.py",  # writes its own README.md
        "tools/windows_release_rehearsal.py",  # starts its browser half on a hosted runner
        "tests/test_ci_scope.py",
        "tools/ci_scope.py",
    }
)

# Production modules that read a skippable documentation path at run time, where a listed test
# in `ci_scope.TESTS_WHEN_SKIPPED` exercises that documentation surface.
COVERED_BY_SKIPPED_TESTS = frozenset(
    {
        # reads docs/rulings at run time; tests/model/test_gate.py (listed) covers every ruling
        "src/deploy_workflow/model/adapter.py",
    }
)


def _strings(nodes: Sequence[ast.expr]) -> list[str]:
    return [n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _is_str_constant(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _is_path_join_call(node: ast.Call) -> bool:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in ("join", "joinpath", "Path", "PurePath", "PosixPath")
    if isinstance(func, ast.Attribute):
        if func.attr in ("joinpath", "Path", "PurePath", "PosixPath"):
            return True
        return func.attr == "join" and not isinstance(func.value, ast.Constant)
    return False


def _path_items(node: ast.expr) -> list[ast.expr]:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return [*_path_items(node.left), *_path_items(node.right)]
    if isinstance(node, ast.Call) and _is_path_join_call(node):
        func = node.func
        arg_items = [item for arg in node.args for item in _path_items(arg)]
        if isinstance(func, ast.Attribute) and func.attr == "joinpath":
            return [*_path_items(func.value), *arg_items]
        return arg_items
    return [node]


def _chain_paths(items: Sequence[ast.expr]) -> list[str]:
    index = 0
    while index < len(items) and not _is_str_constant(items[index]):
        index += 1
    parts: list[str] = []
    while index < len(items):
        item = items[index]
        if isinstance(item, ast.Constant) and isinstance(item.value, str):
            parts.append(item.value)
            index += 1
        else:
            break
    if not parts:
        return []
    joined = "/".join(parts)
    if index < len(items):
        return [f"{joined}/"]
    if len(parts) >= 2 or not _is_str_constant(items[0]):
        return [joined]
    return []


def _named_paths(node: ast.AST) -> list[str]:
    """Strings a node names as a path: a constant; a call joining string arguments
    (`_read("docs", "x.md")`, `os.path.join(ROOT, "docs", ...)`, `Path(ROOT, "docs", ...)`,
    `ROOT.joinpath("docs", ...)`); or a `/` chain's string operands
    (`ROOT / "docs" / "x"`, `ROOT / "docs" / var`, `(ROOT / "docs").joinpath(var)`)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Call):
        if _is_path_join_call(node):
            return _chain_paths(_path_items(node))
        parts = _strings(node.args)
        if len(parts) >= 2 and len(parts) == len(node.args):
            return ["/".join(parts)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _chain_paths(_path_items(node))
    return []


def _unlisted_doc_refs(source: str, docs: dict[str, str]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for node in ast.walk(ast.parse((ROOT / source).read_text(encoding="utf-8"))):
        for candidate in _named_paths(node):
            named = candidate.split(" § ")[0]
            if named in docs:
                found.append((source, docs[named]))
                continue
            prefix = named.rstrip("/") + "/"
            if (
                not isinstance(node, ast.Constant)
                and "/" in named
                and any(path.startswith(prefix) for path in docs if "/" in path)
            ):
                found.append((source, prefix))
    return found


def test_every_file_naming_a_skippable_doc_is_listed():
    """A Python file that names a documentation path the allow-list skips is a reader, so it
    must be a test that still runs, or be declared above as not reading it."""
    git = shutil.which("git")
    assert git is not None
    tracked = _git(ROOT, "ls-files").splitlines()
    docs = {path: path for path in tracked if ci_scope.scope(modified(path)) == NEITHER}
    for path in list(docs):
        name = path.rsplit("/", 1)[-1]
        if name.startswith("2026-"):
            docs.setdefault(name, path)
    exempt = set(ci_scope.TESTS_WHEN_SKIPPED) | NAMES_ONLY | COVERED_BY_SKIPPED_TESTS
    unlisted: list[tuple[str, str]] = []
    for source in tracked:
        top = source.split("/")[0]
        if (
            source.endswith(".py")
            and top in {"apps", "proof", "react_frontend", "src", "tests", "tools"}
            and source not in exempt
        ):
            unlisted.extend(_unlisted_doc_refs(source, docs))
    assert unlisted == []


def test_every_web_file_a_python_file_names_runs_the_shards():
    """A literal `web/...` path to a real file is a reader unless declared above."""
    tracked = set(_git(ROOT, "ls-files").splitlines())
    exempt = set(ci_scope.TESTS_WHEN_SKIPPED) | NAMES_ONLY
    unlisted = []
    for source in sorted(tracked):
        top = source.split("/")[0]
        if not source.endswith(".py") or top not in ("react_frontend", "src", "tests", "tools"):
            continue
        if source in exempt:
            continue
        for node in ast.walk(ast.parse((ROOT / source).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                named = node.value
                if named in tracked and ci_scope.scope(modified(named)) == WEB_ONLY:
                    unlisted.append((source, named))
    assert unlisted == []


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ('os.path.join(ROOT, "docs", "rulings", "x.md")', ["docs/rulings/x.md"]),
        ('os.path.join(ROOT, "docs", var)', ["docs/"]),
        ('Path(ROOT, "docs", "rulings", "x.md")', ["docs/rulings/x.md"]),
        ('Path(ROOT, "docs", var)', ["docs/"]),
        ('pathlib.Path(ROOT, "docs", var)', ["docs/"]),
        ('ROOT.joinpath("docs", "rulings", "x.md")', ["docs/rulings/x.md"]),
        ('ROOT.joinpath("docs", var)', ["docs/"]),
        ('(ROOT / "docs").joinpath(var)', ["docs/"]),
        ('(ROOT / "docs").joinpath("rulings", "x.md")', ["docs/rulings/x.md"]),
        ('Path("docs").joinpath(var)', ["docs/"]),
        ('Path(ROOT, "docs") / var', ["docs/"]),
        ('ROOT / "docs" / var', ["docs/"]),
        ('ROOT / "docs" / "rulings" / var', ["docs/rulings/"]),
        ('repo / "docs"', ["docs"]),
        ('",".join(["docs", "x.md"])', []),
    ],
)
def test_named_paths_detects_join_and_slash_doc_expressions(expr: str, expected: list[str]) -> None:
    tree = ast.parse(expr, mode="eval")
    assert _named_paths(tree.body) == expected


def _jobs() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/checks.yml").read_text())["jobs"]


@pytest.mark.parametrize(
    ("job", "output"),
    [
        ("web-static", "web"),
        ("web-browser", "web"),
        ("web-tests", "web"),
        ("web", "web"),
    ],
)
def test_each_gated_job_detects_for_itself(job, output):
    """No job-level condition, so every check name is reported and a failed detection step fails
    that check; only the pull request's base can lead to a skip."""
    definition = _jobs()[job]
    assert definition.get("if") in (None, "${{ always() }}")
    (checkout,) = [s for s in definition["steps"] if "actions/checkout@" in s.get("uses", "")]
    assert checkout["with"]["fetch-depth"] == 0  # HEAD^1 is compared
    (detect,) = [s for s in definition["steps"] if s.get("id") == "scope"]
    assert "if" not in detect and "continue-on-error" not in detect
    assert detect["env"] == {"BASE": "${{ github.event.pull_request.base.sha }}"}
    assert detect["run"] == 'bash tools/ci_scope.sh "$BASE" >> "$GITHUB_OUTPUT"'
    assert any(f"steps.scope.outputs.{output}" in s.get("if", "") for s in definition["steps"])


def test_the_browser_proofs_run_one_browser_per_job_under_the_same_limit():
    job = _jobs()["web-browser"]
    assert job["name"] == "connected browser proof (${{ matrix.browser }} ${{ matrix.shard }}/4)"
    assert job["timeout-minutes"] == 45
    assert job["strategy"]["fail-fast"] is False
    matrix = job["strategy"]["matrix"]
    assert "include" not in matrix
    # pull requests prove Chrome only; the merge queue and dispatch add Edge
    assert matrix["browser"] == (
        "${{ fromJSON(github.event_name == 'pull_request' && '[\"chrome\"]' "
        '|| \'["chrome","msedge"]\') }}'
    )
    assert matrix["shard"] == [1, 2, 3, 4]
    assert "continue-on-error" not in job
    commands = (
        "run proof:connected",
        "run proof:snapshot",
        "node web/scripts/dev-dashboard-proof.mjs",
    )
    proofs = [s for s in job["steps"] if any(c in s.get("run", "") for c in commands)]
    assert len(proofs) == 3  # connected application, Credit Snapshot and development dashboard
    for step in proofs:
        assert step["env"]["CREDIT_OS_PROOF_BROWSER"] == "${{ matrix.browser }}"
    (connected,) = [s for s in proofs if "run proof:connected" in s.get("run", "")]
    assert connected["env"]["CREDIT_OS_PROOF_SHARD"] == "${{ matrix.shard }}/4"
    (snapshot,) = [s for s in proofs if "run proof:snapshot" in s.get("run", "")]
    assert snapshot.get("if") == "matrix.shard == 1 && steps.browser.outputs.connected == 'true'"
    (dashboard,) = [s for s in proofs if "dev-dashboard-proof.mjs" in s.get("run", "")]
    assert dashboard.get("if") == "matrix.shard == 1 && steps.browser.outputs.dashboard == 'true'"
    (front,) = [s for s in job["steps"] if "run proof:front" in s.get("run", "")]
    assert "--channel ${{ matrix.browser }}" in front["run"]
    assert front.get("if") == "matrix.shard == 1 && steps.browser.outputs.connected == 'true'"
    (upload,) = [s for s in job["steps"] if "actions/upload-artifact@" in s.get("uses", "")]
    assert upload["with"]["name"] == (
        "connected-browser-proof-${{ matrix.browser }}-${{ matrix.shard }}-${{ github.sha }}"
    )


def test_a_browser_job_that_does_not_succeed_fails_the_connected_application_checks():
    """`result` is failure, cancelled or skipped for anything but success, a timeout included."""
    jobs = _jobs()
    checks = jobs["web-checks"]
    assert checks["name"] == "connected application checks (lint, types, build, browser)"
    assert checks["needs"] == ["web-static", "web-browser"]
    assert checks["if"] == "${{ always() }}"
    (step,) = checks["steps"]
    assert step["env"] == {
        "STATIC": "${{ needs.web-static.result }}",
        "BROWSERS": "${{ needs.web-browser.result }}",
    }
    assert step["run"].rstrip().endswith('[[ "$STATIC" == "success" && "$BROWSERS" == "success" ]]')
    aggregator = jobs["web"]
    assert aggregator["name"] == "connected application (lint, types, tests, build)"
    assert aggregator["needs"] == ["web-checks", "web-tests"]
    assert aggregator["if"] == "${{ always() }}"
    gate = aggregator["steps"][0]
    assert "if" not in gate and "continue-on-error" not in gate
    assert gate["run"].rstrip().endswith('[[ "$CHECKS" == "success" && "$SHARDS" == "success" ]]')


CHECKS_WORKFLOW = ROOT / ".github/workflows/checks.yml"


def _trigger_names(triggers: object) -> set[str]:
    if isinstance(triggers, str):
        return {triggers}
    if isinstance(triggers, list):
        names = [item for item in triggers if isinstance(item, str)]
        assert len(names) == len(triggers), triggers
        return set(names)
    if isinstance(triggers, dict):
        names = [key for key in triggers if isinstance(key, str)]
        assert len(names) == len(triggers), triggers
        return set(names)
    raise AssertionError(f"unexpected workflow triggers: {triggers!r}")


def _walk_strings(node: object) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from _walk_strings(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _walk_strings(key)
            yield from _walk_strings(value)


def _job_strings(jobs: dict[object, object], expected: str) -> Iterator[str]:
    for job_name, job_def in jobs.items():
        yield from _walk_strings(job_name)
        if not isinstance(job_def, dict):
            yield from _walk_strings(job_def)
            continue
        for field, value in job_def.items():
            yield from _walk_strings(field)
            if field == "runs-on" and value == expected:
                continue
            yield from _walk_strings(value)


def _strings_without_allowed_runs_on(doc: dict[object, object], expected: str) -> Iterator[str]:
    for key, value in doc.items():
        yield from _walk_strings(key)
        if key == "jobs" and isinstance(value, dict):
            yield from _job_strings(value, expected)
        else:
            yield from _walk_strings(value)


def test_the_runner_override_is_an_allowlist_that_excludes_fork_code() -> None:
    """vars.CI_RUNNER (possibly self-hosted) is read only for workflow_dispatch and same-repository
    pull requests. merge_group (a queue branch can hold a fork PR's code) and any other event,
    pull_request_target included, run on a hosted runner."""
    expected = (
        "${{ (github.event_name == 'workflow_dispatch' || (github.event_name == 'pull_request' "
        "&& github.event.pull_request.head.repo.full_name == github.repository)) "
        "&& vars.CI_RUNNER || 'ubuntu-latest' }}"
    )
    doc = yaml.safe_load(CHECKS_WORKFLOW.read_text())
    assert isinstance(doc, dict)
    triggers = doc.get("on", doc.get(True))
    trigger_names = _trigger_names(triggers)
    assert trigger_names
    assert trigger_names <= {"pull_request", "merge_group", "workflow_dispatch"}, trigger_names
    assert "jobs" in doc
    jobs = doc["jobs"]
    assert isinstance(jobs, dict) and jobs
    runs_on_values: list[object] = []
    for name, job in jobs.items():
        assert isinstance(job, dict), name
        runs_on = job.get("runs-on")
        assert runs_on in (expected, "ubuntu-latest"), (name, runs_on)
        runs_on_values.append(runs_on)
    assert expected in runs_on_values
    for text in _strings_without_allowed_runs_on(doc, expected):
        assert "ci_runner" not in text.lower(), text
    for path in _workflow_paths():
        if path.name == "checks.yml":
            continue
        for text in _walk_strings(_load_workflow_yaml(path)):
            assert "ci_runner" not in text.lower(), (path.name, text)


WORKFLOWS_DIR = ROOT / ".github/workflows"


class _UniqueKeySafeLoader(yaml.SafeLoader):
    def construct_mapping(
        self,
        node: yaml.MappingNode,
        deep: bool = False,
    ) -> dict[object, object]:
        self.flatten_mapping(node)
        seen: set[object] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            assert isinstance(key, Hashable), f"unhashable YAML key: {key!r}"
            assert key not in seen, f"duplicate YAML key: {key!r}"
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _load_workflow_yaml(path: Path) -> dict[object, object]:
    loader = _UniqueKeySafeLoader(path.read_text(encoding="utf-8"))
    try:
        doc = loader.get_single_data()
    finally:
        loader.dispose()
    assert isinstance(doc, dict), path.name
    return doc


def _workflow_triggers(doc: dict[object, object], label: str = "workflow") -> object:
    on_keys = [key for key in doc if key is True or (isinstance(key, str) and key.lower() == "on")]
    assert len(on_keys) == 1, (label, on_keys)
    assert on_keys[0] in ("on", True), (label, on_keys[0])
    return doc[on_keys[0]]


def _lower_keys(mapping: dict[object, object], label: str) -> dict[str, object]:
    lowered: dict[str, object] = {}
    for key, value in mapping.items():
        assert isinstance(key, str), (label, key)
        low = key.lower()
        assert low not in lowered, (label, key)
        lowered[low] = value
    return lowered


def _lower_workflow_keys(doc: dict[object, object], label: str) -> dict[str, object]:
    _workflow_triggers(doc, label)
    normalized = {("on" if key is True else key): value for key, value in doc.items()}
    return _lower_keys(normalized, label)


def _assert_job_permissions(
    workflow_name: str,
    job_name: str,
    job: dict[str, object],
) -> None:
    is_iq_preflight = (workflow_name, job_name) == ("iq-tests.yml", "preflight")
    if is_iq_preflight:
        assert job.get("if") == "github.event_name == 'workflow_dispatch'", job
        assert job.get("runs-on") == "ubuntu-latest", job
    if "permissions" not in job:
        return
    raw_perms = job["permissions"]
    context = (workflow_name, job_name, raw_perms)
    assert isinstance(raw_perms, dict), context
    job_perms = _lower_keys(raw_perms, f"{workflow_name}:{job_name}:permissions")
    assert all(value == "read" for value in job_perms.values()), context
    assert workflow_name not in {"checks.yml", "weekly-tests.yml"}, context
    if workflow_name == "fast-tests.yml" or is_iq_preflight:
        assert job_name == "preflight", context
        assert job_perms == {"contents": "read", "pull-requests": "read"}, context
        assert raw_perms == {"contents": "read", "pull-requests": "read"}, context
    else:
        assert job_perms in ({"contents": "read"}, {}), context
        assert raw_perms in ({"contents": "read"}, {}), context


def _assert_job_checkouts(workflow_name: str, job_name: str, job: dict[str, object]) -> None:
    steps = job.get("steps")
    if steps is None:
        return
    assert isinstance(steps, list), (workflow_name, job_name, steps)
    for step in steps:
        if not isinstance(step, dict):
            continue
        step_lower = _lower_keys(step, f"{workflow_name}:{job_name}:step")
        uses = step_lower.get("uses", "")
        if not str(uses).strip().lower().startswith("actions/checkout"):
            continue
        context = (workflow_name, job_name, step)
        assert (workflow_name, job_name) != ("iq-tests.yml", "preflight"), context
        step_with = step_lower.get("with")
        assert isinstance(step_with, dict), context
        step_with_lower = _lower_keys(step_with, f"{workflow_name}:{job_name}:checkout.with")
        assert step_with_lower.get("persist-credentials") is False, context


def _workflow_paths() -> list[Path]:
    paths = sorted([*WORKFLOWS_DIR.glob("*.yml"), *WORKFLOWS_DIR.glob("*.yaml")])
    assert paths
    required = {"checks.yml", "weekly-tests.yml", "fast-tests.yml", "iq-tests.yml"}
    assert required <= {p.name for p in paths}
    return paths


def test_workflows_declare_least_privilege_permissions_and_no_persisted_credentials() -> None:
    for path in _workflow_paths():
        doc = _load_workflow_yaml(path)
        trigger_names = _trigger_names(_workflow_triggers(doc, path.name))
        assert trigger_names, path.name
        if path.name == "iq-tests.yml":
            assert trigger_names <= {"workflow_dispatch", "pull_request"}, trigger_names
        doc_lower = _lower_workflow_keys(doc, path.name)
        perms = doc_lower.get("permissions")
        assert perms == {"contents": "read"}, (path.name, perms)
        assert doc.get("permissions") == {"contents": "read"}, (path.name, doc.get("permissions"))
        jobs = doc_lower.get("jobs")
        assert isinstance(jobs, dict) and jobs, path.name
        if path.name == "iq-tests.yml":
            assert "preflight" in jobs, path.name
        _lower_keys(jobs, f"{path.name}:jobs")
        for job_name, job in jobs.items():
            assert isinstance(job_name, str), (path.name, job_name)
            assert isinstance(job, dict), (path.name, job_name)
            job_lower = _lower_keys(job, f"{path.name}:{job_name}")
            _assert_job_permissions(path.name, job_name, job_lower)
            _assert_job_checkouts(path.name, job_name, job_lower)


def _check_fast_tests_workflow(path: Path, expected: str) -> None:
    doc = _load_workflow_yaml(path)
    triggers = _workflow_triggers(doc, path.name)
    assert _trigger_names(triggers) == {"workflow_dispatch"}
    assert isinstance(triggers, dict), path.name
    hosted = triggers["workflow_dispatch"]["inputs"]["hosted"]
    assert hosted["type"] == "boolean", hosted
    assert hosted["default"] is False, hosted
    assert hosted.get("required", False) is False, hosted
    doc_lower = _lower_workflow_keys(doc, path.name)
    jobs = doc_lower.get("jobs")
    assert isinstance(jobs, dict) and jobs
    _lower_keys(jobs, f"{path.name}:jobs")
    assert {"preflight", "shard", "fast-tests"} <= set(jobs)
    normalized_jobs: dict[object, object] = {}
    for name, job in jobs.items():
        assert isinstance(name, str), name
        assert isinstance(job, dict), name
        job_lower = _lower_keys(job, f"{path.name}:{name}")
        expected_runner = expected if name == "shard" else "ubuntu-latest"
        assert job_lower.get("runs-on") == expected_runner, (name, job_lower.get("runs-on"))
        assert job.get("runs-on") == expected_runner, (name, job.get("runs-on"))
        normalized_jobs[name] = job_lower
    normalized_doc: dict[object, object] = {**doc_lower, "jobs": normalized_jobs}
    for text in _strings_without_allowed_runs_on(normalized_doc, expected):
        assert "fast_tests_runner" not in text.lower(), text


def test_fast_tests_runner_override_is_restricted_to_workflow_dispatch() -> None:
    expected = (
        "${{ github.event_name == 'workflow_dispatch' && !inputs.hosted && vars.FAST_TESTS_RUNNER "
        "|| 'ubuntu-latest' }}"
    )
    for path in _workflow_paths():
        if path.name == "fast-tests.yml":
            _check_fast_tests_workflow(path, expected)
            continue
        doc = _load_workflow_yaml(path)
        for text in _walk_strings(doc):
            assert "fast_tests_runner" not in text.lower(), (path.name, text)
