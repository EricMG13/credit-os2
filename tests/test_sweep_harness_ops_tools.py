"""Harness-ops sweep fixes: work_pc_delta pack handling and cp1_check_proof exit codes."""

import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import cp1_check_proof
import work_pc_delta


def test_prune_leaves_symlinked_pack_alone_and_removes_real_expired(tmp_path: Path) -> None:
    syncs = tmp_path / work_pc_delta.PACK_DIR / "syncs"
    syncs.mkdir(parents=True)
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.txt").write_text("x")
    link = syncs / "002_2020-01-01_aaaaaaa-bbbbbbb"
    link.symlink_to(victim, target_is_directory=True)
    old = syncs / "001_2020-01-01_aaaaaaa-bbbbbbb"
    old.mkdir()
    newest = syncs / "003_2026-12-17_aaaaaaa-bbbbbbb"
    newest.mkdir()

    report = work_pc_delta.prune(tmp_path, 30, date(2026, 12, 18), dry_run=False)

    assert not old.exists()
    assert link.is_symlink()
    assert (victim / "keep.txt").exists()
    assert newest.exists()
    assert f"left alone (symlink): {link.name}" in report


def test_commit_utc_date_converts_offset() -> None:
    assert work_pc_delta.commit_utc_date("2026-12-18T00:30:00+14:00") == "2026-12-17"
    assert work_pc_delta.commit_utc_date("2026-12-18T23:30:00-05:00") == "2026-12-19"


def _run_proof(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools/cp1_check_proof.py"), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )


def test_cp1_check_proof_without_arguments_is_a_usage_error() -> None:
    done = _run_proof()
    assert done.returncode == 2
    assert "HANDOFF" in done.stderr


def test_cp1_check_proof_missing_path_is_one_line_error(tmp_path: Path) -> None:
    missing = tmp_path / "nope.md"
    done = _run_proof(str(missing))
    assert done.returncode != 0
    assert "Traceback" not in done.stderr
    assert done.stderr.strip().startswith(f"{missing}:")
    assert len(done.stderr.strip().splitlines()) == 1


def test_cp1_check_proof_instructions_file_path_is_one_line_error(tmp_path: Path) -> None:
    not_a_dir = tmp_path / "file.txt"
    not_a_dir.write_text("x", encoding="utf-8")
    done = _run_proof("--instructions", str(not_a_dir))
    assert done.returncode == 2
    assert "Traceback" not in done.stderr
    assert len(done.stderr.strip().splitlines()) == 1


@pytest.mark.parametrize(
    ("pathway", "expected_config", "expected_cap"),
    [
        ("covenant_refinancing", "sol-medium", Decimal(20)),
        ("credit_screening", "sol-medium", Decimal(10)),
        ("credit_snapshot", "sol-medium", Decimal(30)),
        ("deep_credit_assessment", "sol-medium", Decimal(50)),
        ("custom", "copilot-sol-medium", None),
    ],
)
def test_prepare_pathway_uses_ruled_config_and_cap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pathway: str,
    expected_config: str,
    expected_cap: Decimal | None,
) -> None:
    recorded: dict[str, object] = {}
    sentinel = cast(
        cp1_check_proof.cpos_launch.Prepared,
        SimpleNamespace(plan=SimpleNamespace(instructions={})),
    )

    def fake_prepare(
        context: Path,
        sources: Path,
        out: Path | None,
        *,
        config: str,
        cap: Decimal | str | None,
    ) -> cp1_check_proof.cpos_launch.Prepared:
        recorded.update(
            context=context,
            sources=sources,
            out=out,
            config=config,
            cap=cap,
        )
        return sentinel

    monkeypatch.setattr(cp1_check_proof.cpos_launch, "prepare", fake_prepare)

    work, prepared = cp1_check_proof.prepare_pathway(tmp_path, pathway)

    assert work == tmp_path / pathway
    assert prepared is sentinel
    assert recorded["config"] == expected_config
    assert recorded["cap"] == expected_cap


def test_prepare_pathway_rejects_unknown_pathway(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="^unknown pathway: not_a_pathway$"):
        cp1_check_proof.prepare_pathway(tmp_path, "not_a_pathway")
