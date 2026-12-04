"""Low batch item 6: a metered policy file with a duplicated JSON key is refused, because the
owner is shown the bytes while a parser keeps one value (here the last): a card reading
`"unmetered_authorised": false` must not be stored as an authorisation. Answer key: probe
AUD-Q38-duplicate-key-authorisation (scratchpad)."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

LEDGER = Path(__file__).resolve().parents[1] / "tools" / "dev_ledger.py"
HEAD = (
    b'{"admission": "responses-v1", "approved_data": "synthetic-only", "client": "openchamber", '
    b'"effort": "medium", "input_usd_per_million": 0, "max_input_tokens": 64000, '
    b'"max_output_tokens": 4000, "model": "gpt-6.2-sol", "output_usd_per_million": 0, '
    b'"provider": "openai", '
)


def register(tmp_path: Path, raw: bytes) -> subprocess.CompletedProcess[str]:
    db = tmp_path / "l.sqlite"

    def ledger(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(LEDGER), "--db", str(db), *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    assert ledger("start", "r", "s", "p", "1000", "1").returncode == 0
    path = tmp_path / "p.json"
    path.write_bytes(raw)
    shown = hashlib.sha256(raw).hexdigest()
    return ledger("metered-policy", "r", str(path), "--shown-policy", shown)


@pytest.mark.parametrize(
    "tail",
    [
        b'"unmetered_authorised": false, "unmetered_authorised": true}',
        b'"unmetered_authorised": true, "unmetered_authorised": true}',
        b'"unmetered_authorised": true, "model": "gpt-6.2-sol"}',
    ],
)
def test_a_duplicated_key_is_refused(tmp_path: Path, tail: bytes) -> None:
    result = register(tmp_path, HEAD + tail)
    assert result.returncode != 0
    assert "repeats a key" in result.stderr


def test_the_same_policy_without_a_duplicate_is_accepted(tmp_path: Path) -> None:
    result = register(tmp_path, HEAD + b'"unmetered_authorised": true}')
    assert result.returncode == 0, result.stderr
