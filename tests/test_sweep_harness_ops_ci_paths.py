"""CI path coverage: the weekly whole-suite run must collect everything the fast run collects.

Answer keys: docs/QUALITY-GATE.md says weekly-tests.yml runs "the whole suite, slow files included";
web/scripts/proof-browsers.mjs says an unset CREDIT_OS_PROOF_BROWSER means both browsers, which a
release proof requires.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _pytest_paths(script: str) -> set[str]:
    """Positional path arguments of the last `pytest` invocation in a shell script."""
    joined = re.sub(r"\\\n", " ", script)
    lines = [
        ln
        for ln in joined.splitlines()
        if re.search(r"\bpytest\b", ln) and "#" not in ln.split("pytest")[0]
    ]
    assert lines, "no pytest invocation found"
    # Quoted values (markers, addopts, expansions) are options' arguments, never paths.
    tail = re.sub(r"\"[^\"]*\"|'[^']*'", "Q", lines[-1].split("pytest", 1)[1])
    tokens = tail.split()
    paths: set[str] = set()
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
        elif tok in {"-m", "-o", "-p"}:
            skip_next = True
        elif tok == "Q" or tok.startswith(("-", "$")):
            continue
        else:
            paths.add(tok)
    return paths


def _workflow_paths(name: str) -> set[str]:
    data = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
    runs = [
        step["run"]
        for job in data["jobs"].values()
        for step in job.get("steps", [])
        if "pytest" in step.get("run", "")
    ]
    assert runs, f"{name}: no pytest step"
    return _pytest_paths(runs[-1])


def test_weekly_whole_suite_collects_every_fast_path() -> None:
    weekly = _workflow_paths("weekly-tests.yml")
    fast = _workflow_paths("fast-tests.yml")
    script = _pytest_paths((ROOT / "tools" / "fast_tests.sh").read_text(encoding="utf-8"))
    assert fast and script
    assert (fast | script) - weekly == set()


def test_react_proof_wrapper_clears_inherited_browser_choice() -> None:
    raw = (ROOT / "Run-React-Proof.cmd").read_bytes()
    lines = raw.decode("utf-8").split("\r\n")
    clear = 'set "CREDIT_OS_PROOF_BROWSER="'
    assert clear in lines
    at = lines.index(clear)
    assert lines.index("setlocal") < at
    assert at < next(i for i, ln in enumerate(lines) if "proof:connected" in ln)
    assert b"\n" not in raw.replace(b"\r\n", b"")
