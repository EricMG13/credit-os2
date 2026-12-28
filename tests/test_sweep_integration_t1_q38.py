"""T1-Q38: a metered policy priced zero on both sides needs an explicit authorisation."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

LEDGER = Path(__file__).resolve().parents[1] / "tools" / "dev_ledger.py"
BASE = {
    "client": "openchamber",
    "provider": "openai",
    "model": "gpt-6.3-astra",
    "effort": "high",
    "input_usd_per_million": 0,
    "output_usd_per_million": 0,
    "max_output_tokens": 4000,
    "max_input_tokens": 64000,
    "approved_data": "synthetic-only",
    "admission": "responses-v1",
}


def run_ledger(db: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LEDGER), "--db", str(db), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def register(tmp_path: Path, **overrides: object) -> subprocess.CompletedProcess[str]:
    db = tmp_path / "l.sqlite"
    assert run_ledger(db, "start", "r", "s", "p", "1000", "1").returncode == 0
    path = tmp_path / "p.json"
    path.write_bytes(json.dumps({**BASE, **overrides}, sort_keys=True).encode())
    shown = hashlib.sha256(path.read_bytes()).hexdigest()
    return run_ledger(db, "metered-policy", "r", str(path), "--shown-policy", shown)


def test_zero_both_prices_without_authorisation_is_refused(tmp_path: Path) -> None:
    result = register(tmp_path)
    assert result.returncode != 0
    assert "unmetered" in result.stderr


def test_zero_both_prices_with_explicit_authorisation_is_accepted(tmp_path: Path) -> None:
    assert register(tmp_path, unmetered_authorised=True).returncode == 0


@pytest.mark.parametrize("value", [False, 1, "true", None])
def test_authorisation_must_be_exactly_true(tmp_path: Path, value: object) -> None:
    assert register(tmp_path, unmetered_authorised=value).returncode != 0


def test_authorisation_on_a_priced_policy_is_refused(tmp_path: Path) -> None:
    result = register(
        tmp_path,
        input_usd_per_million=1,
        output_usd_per_million=1,
        unmetered_authorised=True,
    )
    assert result.returncode != 0


@pytest.mark.parametrize("prices", [(0, 1), (1, 0), (1, 1)])
def test_priced_policy_needs_no_authorisation(tmp_path: Path, prices: tuple[int, int]) -> None:
    result = register(tmp_path, input_usd_per_million=prices[0], output_usd_per_million=prices[1])
    assert result.returncode == 0, result.stderr
