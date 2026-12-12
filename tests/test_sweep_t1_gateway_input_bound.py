"""T1-Q04: the non-Sol input bound counts every forwarded field (spec: Metered API routes)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_dev_meter_gateway import add_policy, call, cfg, ledgers, policy_file
from tools.dev_meter_gateway import handle_responses


def _extra(field: str, size: int) -> dict[str, object]:
    blob = "x" * size
    if field == "text":
        return {"text": {"format": {"type": "json_schema", "name": "s", "schema": {"d": blob}}}}
    return {"metadata": {"k": blob}}


# Oracle: the spec's "enforces the per-attempt bound" with max_input_tokens = 100_000 from
# policy_file. 400_000 bytes of one forwarded field alone exceed 100_000 - 512 (refused);
# 50_000 bytes plus well under 1_000 bytes of the rest stay below it (admitted).
@pytest.mark.parametrize("field", ["text", "metadata"])
@pytest.mark.parametrize(("size", "status"), [(400_000, 403), (50_000, 200)])
def test_every_forwarded_field_counts_toward_the_input_bound(
    tmp_path: Path, field: str, size: int, status: int
) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0
    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 0}}

    body = {"model": "gpt-test", "input": "hi", **_extra(field, size)}
    got, data = handle_responses(cfg(db), body, forward=forward)
    assert got == status
    if status == 403:
        assert data == {"error": "request context exceeds the approved data bound"}
        assert not called  # nothing forwarded upstream
        assert ledgers(db) == []  # nothing reserved
    else:
        assert len(called) == 1
        assert len(ledgers(db)) == 1
