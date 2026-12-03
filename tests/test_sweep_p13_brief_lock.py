"""P13-Q05/Q07: the brief lock is written atomically and its hash checks hold."""

import json
import os
from datetime import date
from pathlib import Path

import pytest

from deploy_workflow.research.brief import (
    TailoredQuestion,
    body_sha256,
    load_locked_brief,
    lock_brief,
)
from deploy_workflow.research.contracts import Anchor, BriefInvalid

ANCHOR = Anchor(cp0_sha256="a" * 64, cp1_sha256="b" * 64)


def _lock(path: Path) -> str:
    return lock_brief(
        issuer_id="issuer-1",
        run_id="run-1",
        as_of=date(2026, 9, 30),
        cutoff=date(2026, 9, 1),
        context_questions=[("What changed in leverage?", "")],
        tailored=[TailoredQuestion("q-1", "Is the covenant tested?", "custom")],
        anchor=ANCHOR,
        path=path,
    ).brief_sha256


def test_interrupted_write_leaves_no_torn_lock_and_retry_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "research" / "brief.json"
    real_replace = os.replace

    def cut_off(src: object, dst: object) -> None:
        raise OSError("interrupted")

    monkeypatch.setattr(os, "replace", cut_off)
    with pytest.raises(OSError, match="interrupted"):
        _lock(path)
    assert not path.exists()
    assert list(path.parent.iterdir()) == []  # temp file removed
    monkeypatch.setattr(os, "replace", real_replace)
    locked = _lock(path)
    assert load_locked_brief(path, locked).brief_sha256 == locked
    assert path.read_text(encoding="utf-8").endswith("}\n")


def test_write_keeps_the_hashed_bytes(tmp_path: Path) -> None:
    path = tmp_path / "brief.json"
    locked = _lock(path)
    body = json.loads(path.read_text(encoding="utf-8"))
    assert path.read_text(encoding="utf-8") == (
        json.dumps(body, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
    )
    assert body["brief_sha256"] == body_sha256(body) == locked


def test_edit_with_recomputed_stored_hash_is_refused_against_the_recorded_lock(
    tmp_path: Path,
) -> None:
    path = tmp_path / "brief.json"
    locked = _lock(path)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["questions"][0]["text"] = "edited"
    body["brief_sha256"] = body_sha256(body)
    path.write_text(json.dumps(body), encoding="utf-8")
    with pytest.raises(BriefInvalid, match="hash mismatch"):
        load_locked_brief(path, locked)


def test_edit_keeping_the_stored_hash_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "brief.json"
    locked = _lock(path)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["questions"][0]["text"] = "edited"
    path.write_text(json.dumps(body), encoding="utf-8")
    with pytest.raises(BriefInvalid, match="hash mismatch"):
        load_locked_brief(path, locked)


def test_stored_hash_differing_from_an_untouched_body_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "brief.json"
    locked = _lock(path)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["brief_sha256"] = "0" * 64
    path.write_text(json.dumps(body), encoding="utf-8")
    with pytest.raises(BriefInvalid, match="hash mismatch"):
        load_locked_brief(path, locked)


def test_a_lock_is_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "brief.json"
    _lock(path)
    before = path.read_bytes()
    with pytest.raises(BriefInvalid, match="already locked"):
        lock_brief(
            issuer_id="issuer-2",
            run_id="run-2",
            as_of=date(2026, 9, 30),
            cutoff=date(2026, 9, 1),
            context_questions=[("Other?", "")],
            tailored=[],
            anchor=ANCHOR,
            path=path,
        )
    assert path.read_bytes() == before
