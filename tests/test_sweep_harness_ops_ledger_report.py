"""HARNESS-Q-026: the ledger report counts tasks above the owner threshold of 2 fix rounds."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "tools" / "dev_ledger.py"
ROUTE = "route=claude-cloud/sonnet/medium/default"


def cli(db: Path, *args: str, as_json: bool = True):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db), *args],
        cwd=SCRIPT.parent.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout) if as_json else result.stdout


def seeded(tmp_path: Path) -> Path:
    source = tmp_path / "ledger-records.md"
    entries = [("T1", 3), ("T2", 3), ("T3", 2), ("T4", 0)]
    lines = [
        f"task={task} agent=mx-feature {ROUTE} fix-rounds={rounds} gates-first-pass=y"
        for task, rounds in entries
    ]
    source.write_text("## 2026-12-18 - threshold check\n\n" + "\n".join(lines) + "\n")
    db = tmp_path / "ledger.sqlite"
    cli(db, "import-records", "--files", str(source))
    return db


def test_report_counts_tasks_above_two_fix_rounds(tmp_path: Path) -> None:
    db = seeded(tmp_path)
    routes = cli(db, "report", "--json")["routes"]
    assert sum(row["tasks"] for row in routes) == 4
    assert sum(row["above_two"] for row in routes) == 2
    assert all("above_three" not in row for row in routes)


def test_report_text_header_names_threshold_two(tmp_path: Path) -> None:
    db = seeded(tmp_path)
    assert "Above 2 rounds" in cli(db, "report", as_json=False)
