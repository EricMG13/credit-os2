"""S16 (D194): Coverage's run state reads "Unverified" where the Library does. Expected words are
written from the ruling, not from `run_state`."""

from __future__ import annotations

from typing import Any

import pytest

from react_frontend import coverage

LEAD = {"module": "CP-2", "output": "o1", "sha256": "a" * 64, "line": 3, "text": "Credit view."}


@pytest.mark.parametrize(
    ("record", "preview", "word"),
    [
        ({"pathway": "credit_snapshot"}, False, "Unverified"),
        ({"publicationVerified": False, "assessmentScope": "standard"}, False, "Unverified"),
        ({"publicationVerified": True, "assessmentScope": "unverified"}, False, "Unverified"),
        ({"publicationVerified": False}, True, "Test preview"),
        ({"publicationVerified": True, "assessmentScope": "partial"}, False, "Partial"),
    ],
)
def test_unverified_publication_reads_unverified(
    monkeypatch: pytest.MonkeyPatch, record: dict[str, Any], preview: bool, word: str
) -> None:
    monkeypatch.setattr(coverage, "lead_summary", lambda *_: LEAD)
    assert coverage.run_state({}, record, "k", preview=preview) == word
