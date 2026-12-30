"""Which suites a pull request can skip in `.github/workflows/checks.yml`.

Reads `git diff --name-status -z` on stdin (`tools/ci_scope.sh` runs it) and prints two step
outputs, `python=` (the Python test shards) and `web=` (the web test shards, the web checks, the
build and the browser proofs). A suite is skipped only when every changed file is in its
allow-list below (for `web=`, documentation and `WEB_UNREAD_*`). Anything else runs both: an
unnamed path, a rename or copy, an empty diff, which is also what the shell script passes on any
event but a pull request and when the checkout is not the request's merge commit with both
parents.

The workflow no longer runs Python tests (docs/rulings/2026-12-15-fast-tests-outside-ci.md), so it
reads only `web=`.

Standard library only: the workflow runs it with the runner's python3, before any install.
"""

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Markdown documentation. Not here: docs/reuse, docs/methodology, docs/templates and
# docs/visualisations (the product reads them), docs/design and DESIGN.md (the web tests read
# them), AGENTS.md, CLAUDE.md, GEMINI.md and the agent folders (instructions).
DOC_FOLDERS = (
    "docs/audit/",
    "docs/reviews/",
    "docs/rulings/",
    "docs/superpowers/",
    "docs/sweeps/",
    "docs/work-pc/",
)
DOC_FILES = frozenset(
    {
        "METHODOLOGY-REVIEW.md",
        "PRODUCT.md",
        "README.md",
        "VERIFICATION.md",
        "docs/COPILOT.md",
        "docs/QUALITY-GATE.md",
        "docs/TODO.md",
        "docs/react-workflow.md",
    }
)

# Web sources that no Python test reads. Everything else under web/ (package files, configs,
# public/, fixtures) runs the shards.
WEB_FOLDERS = ("web/scripts/", "web/src/")
# The exceptions: web/src and web/scripts paths a Python test does read.
WEB_READ_BY_PYTHON_FOLDERS = (
    # The Signal tests bundle slice.ts with its imports and read live/snapshot.sample.json.
    "web/src/pages/signal/",
    # test_custom_selection_web.py
    "web/src/pages/connected/start/",
    # test_cpos_launch_tables.py
    "web/src/pages/connected/report/leads/fixtures/",
)
WEB_READ_BY_PYTHON_FILES = frozenset(
    {
        # test_reporting_currency_proof.py
        "web/scripts/reporting-currency-pages.mjs",
        # tests that compare a TypeScript list with the Python one
        "web/src/pages/connected/api.ts",
        "web/src/pages/connected/coverage/direction.ts",
        "web/src/pages/connected/export/reportExport.css",  # test_purpose_print_hierarchy.py
        "web/src/pages/connected/publishedReport.ts",
        "web/src/pages/connected/reportView.ts",
        "web/src/pages/connected/report/Downside.tsx",
        "web/src/pages/connected/report/overview/stressData.ts",
        # test_credit_snapshot_payload.py
        "web/src/snapshot/types.ts",
        # the quality-loop anchor sources (test_quality_loop_tools.py)
        "web/src/App.tsx",
        "web/src/pages/connected/connectedRoutes.ts",
        "web/src/pages/connected/coverage/coverageMath.ts",
        "web/src/pages/library/routes.tsx",
        "web/src/pages/model/routes.tsx",
        "web/src/pages/run/routes.tsx",
    }
)

# Test files that read an allow-listed path, run where the shards are skipped.
TESTS_WHEN_SKIPPED: tuple[str, ...] = (
    "tests/model/test_gate.py",  # every file under docs/rulings
    "tests/model/test_o5_done_when.py",
    "tests/test_cpos_register_scope.py",  # docs/sweeps inventory
    "tests/test_final_audit_tools.py",  # docs/audit outputs
    "tests/test_instruction_trial.py",
    "tests/test_library_tooling_review.py",  # docs files the packaging copies
    "tests/test_merged_repairs_records_answer_key.py",  # the host-mode-parallel ruling
    "tests/test_methodology_selection.py",  # METHODOLOGY-REVIEW.md
    "tests/test_package_react_windows.py",  # root and docs files in the Windows package
    "tests/test_windows_release_guide.py",  # docs/windows-release.md
    "tests/test_quality_loop_tools.py",  # the quality-loop audit folder
    "tests/test_repo_rules.py",  # every tracked file name, VERIFICATION.md, the PR manager ruling
    "tests/test_signal_market_sources.py",
    # COPILOT.md, TODO.md, react-workflow.md, work-PC init checklist
    "tests/test_sweep_docs_no_ui_cost.py",
    "tests/test_sweep_docs_retired_workbook.py",  # the work-PC init checklist and methodology
    "tests/test_sweep_docs_stale_refs.py",  # QUALITY-GATE.md and react-workflow.md
    "tests/test_sweep_harness_ops_repo_docs.py",  # README.md and the interactive-HTML ruling
    "tests/test_verify_react_windows.py",  # web/scripts/source-provenance.mjs
)
# Rulings that are configuration: they lift live models or set run caps, and product code or
# large test files read them. A change to one runs everything, as does any Signal AI pass ruling.
CONFIG_RULINGS = frozenset(
    {
        "docs/rulings/2026-11-05-launcher-live-test.md",
        "docs/rulings/2026-11-05-live-loop-tests.md",
        "docs/rulings/2026-11-09-inbox-automation.md",
        "docs/rulings/2026-11-09-tdg-sol-high-test.md",
        "docs/rulings/2026-11-11-run-start-submit.md",
        "docs/rulings/2026-11-16-tdg-subset-copilot-sol.md",
        "docs/rulings/2026-11-25-deliverables-and-recommendations.md",
        "docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md",
        "docs/rulings/2026-11-26-custom-routing.md",
        "docs/rulings/2026-12-18-iq-live-provider-pause.md",
    }
)

# Paths no web test or browser proof checks: IQ (docs/superpowers/specs/2026-12-14-iq.md) and the
# Python import contracts. A change made only of these and documentation skips the web suite
# (D1332), IQ only while no module outside it mentions IQ: main() checks when an IQ path changes
# and, once one does, IQ changes run everything. The application's digests (source provenance, the
# publisher digest, the Coverage extractor version) hash IQ files, but no skipped job tests them
# (D1336).
WEB_UNREAD_FOLDERS = ("src/deploy_workflow/iq/",)
WEB_UNREAD_TEST_PREFIXES = ("tests/test_iq_", "tests/iq_")
WEB_UNREAD_FILES = frozenset({".importlinter"})
# Where a module could import IQ, and the IQ-owned files there.
IQ_IMPORT_ROOTS = ("src", "apps", "react_frontend", "proof")
IQ_OWNED_PREFIXES = ("src/deploy_workflow/iq/", "proof/iq_")


def _is_doc(path: str) -> bool:
    if path in CONFIG_RULINGS or "signal-ai-pass" in path:
        return False
    return path in DOC_FILES or (path.startswith(DOC_FOLDERS) and path.endswith(".md"))


def _is_web_only(path: str) -> bool:
    return (
        path.startswith(WEB_FOLDERS)
        and not path.endswith(".py")
        and not path.startswith(WEB_READ_BY_PYTHON_FOLDERS)
        and path not in WEB_READ_BY_PYTHON_FILES
    )


def _is_web_unread(path: str, *, iq: bool) -> bool:
    if path in WEB_UNREAD_FILES:
        return True
    return iq and (
        path.startswith(WEB_UNREAD_FOLDERS)
        or (path.startswith(WEB_UNREAD_TEST_PREFIXES) and path.endswith(".py"))
    )


def scope(changes: Iterable[tuple[str, str]], *, exempt_iq: bool = True) -> tuple[bool, bool]:
    """(run the Python shards, run the web suite) for `git diff --name-status` entries.
    `exempt_iq` False (IQ is imported by the application) leaves IQ paths out of the web skip."""
    listed = list(changes)
    if not listed or any(status not in ("A", "M", "D") for status, _ in listed):
        return True, True
    docs = [_is_doc(path) for _, path in listed]
    python = not all(doc or _is_web_only(path) for doc, (_, path) in zip(docs, listed, strict=True))
    web = not all(
        doc or _is_web_unread(path, iq=exempt_iq)
        for doc, (_, path) in zip(docs, listed, strict=True)
    )
    return python, web


def _parts(node: ast.AST) -> list[str]:
    """The dot-separated parts of the name, imported name or string a node holds."""
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, ast.alias):
        return [*node.name.split("."), node.asname or ""]
    if isinstance(node, ast.ImportFrom):
        return (node.module or "").split(".")
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.split(".")
    return []


def _mentions_iq(path: Path, name: str) -> bool:
    """Whether the module names IQ anywhere: an identifier, attribute or imported name `iq`, or a
    string with a dot-separated part `iq` (so `".iq"` for a relative `import_module`). Broad on
    purpose: a false match only runs the web suite. A file that mentions "iq" in its text but
    cannot be read or parsed counts too."""
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=name) if "iq" in text else None
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        print(f"ci_scope: cannot parse {name!a}; IQ changes run everything", file=sys.stderr)
        return True
    return tree is not None and any("iq" in _parts(node) for node in ast.walk(tree))


def iq_importers(root: Path) -> list[str]:
    """Files under IQ_IMPORT_ROOTS, outside IQ, that mention IQ (see `_mentions_iq`)."""
    names = [
        path.relative_to(root).as_posix()
        for top in IQ_IMPORT_ROOTS
        if (root / top).is_dir()
        for path in sorted((root / top).rglob("*.py"))
    ]
    return [n for n in names if not n.startswith(IQ_OWNED_PREFIXES) and _mentions_iq(root / n, n)]


def parse(diff: str) -> list[tuple[str, str]]:
    """The (status, path) entries of `git diff --name-status -z`. A rename or copy is one entry,
    under its new name."""
    fields = iter(diff.split("\0")[:-1])
    entries = []
    for status in fields:
        path = next(fields)
        if status.startswith(("R", "C")):
            path = next(fields)
        entries.append((status, path))
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list-tests", action="store_true", help="print TESTS_WHEN_SKIPPED")
    if parser.parse_args(argv).list_tests:
        print("\n".join(TESTS_WHEN_SKIPPED))
        return 0
    changes = parse(sys.stdin.buffer.read().decode("utf-8", "surrogateescape"))
    for status, path in changes:
        print(f"ci_scope: {status} {path!a}", file=sys.stderr)
    iq_changed = any(
        _is_web_unread(path, iq=True) and path not in WEB_UNREAD_FILES for _, path in changes
    )
    importers = iq_importers(ROOT) if iq_changed else []
    for name in importers:
        print(f"ci_scope: {name!a} mentions IQ; IQ changes run the web suite", file=sys.stderr)
    python, web = scope(changes, exempt_iq=not importers)
    print(f"python={str(python).lower()}\nweb={str(web).lower()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
