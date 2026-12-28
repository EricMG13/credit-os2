"""D-ORC-008, owner decision D157: preparation refuses a context carrying pins the run cannot
enforce, naming each, before it writes anything."""

import json
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.owners.cpos_launch import LaunchRefused, main, prepare
from deploy_workflow.run_start.submissions import summary
from tests.test_cpos_launch import context_file, issuer_folder
from tests.test_run_start_submissions import answers_for, upload_issuer

# SYNTHETIC pins, valid by `context.py`'s own limits.
UNHELD = {
    "cp2d": {"horizon_months": "18", "minimum_cash_m": "50", "rationale": "r"},
    "cp2e": {
        "rate_shocks_bps": ["100"],
        "fx_shocks_pct": ["10"],
        "hedge_ratio_pct": "",
        "rationale": "r",
    },
    "cp3c": {"repricing_bps": "50", "rationale": "r"},
    "cp3d": {"recovery_pct": "65", "rationale": "r"},
    "cp4c": {"ev_multiple": "8.5", "rationale": "r"},
}
SCENARIOS = {
    "scenarios": [{"ebitda_decline_pct": "20", "interest_increase_pct": "10"}],
    "rationale": "r",
}
# The words an analyst reads for each pin, with the module's reader name.
WORDS = {
    "cp2d": ("the pinned liquidity horizon and minimum cash", "Liquidity"),
    "cp2e": ("the pinned rate shocks, FX shocks and hedge ratio", "Rates, FX & hedging"),
    "cp3c": ("the pinned repricing step-up", "Refinancing & LME"),
    "cp3d": ("the pinned recovery rate", "Market-implied risk"),
    "cp4c": ("the pinned EV multiple", "Recovery & fulcrum"),
}


def _context(tmp_path: Path, pins: dict[str, object], pathway: str) -> Path:
    path = context_file(tmp_path, pathway)
    data = json.loads(path.read_text())
    data["assumptions"].update(pins)
    path.write_text(json.dumps(data))
    return path


def _refusal(context: Path, sources: Path, out: Path, **change: object) -> str:
    with pytest.raises(LaunchRefused) as refused:
        prepare(context, sources, out, config="sol-medium", cap="20", **change)  # type: ignore[arg-type]
    return str(refused.value)


@pytest.mark.parametrize("key", sorted(UNHELD))
def test_a_pin_no_check_holds_is_refused_by_name_and_nothing_is_written(
    tmp_path: Path, key: str
) -> None:
    context = _context(tmp_path, {key: UNHELD[key]}, "lite_credit_assessment")
    message = _refusal(context, issuer_folder(tmp_path), tmp_path / "out")
    words, name = WORDS[key]
    assert message.startswith(f"assumptions.{key}: ")
    assert words in message and f"Untick Pin {name}" in message
    assert not (tmp_path / "out").exists()


def test_every_unheld_pin_is_named_and_the_held_scenarios_are_not(tmp_path: Path) -> None:
    context = _context(tmp_path, {**UNHELD, "cp2a": SCENARIOS}, "covenant_refinancing")
    message = _refusal(context, issuer_folder(tmp_path), tmp_path / "out")
    assert [key for key in UNHELD if f"assumptions.{key}: " in message] == list(UNHELD)
    assert "assumptions.cp2a" not in message
    assert message.count("; assumptions.") == len(UNHELD) - 1  # one problem each, as the form reads


@pytest.mark.parametrize(
    ("pathway", "modules"),
    [("earnings_update", None), ("lite_credit_assessment", ["CP-0", "CP-1"])],
    ids=["preset without the downside module", "chosen modules without it"],
)
def test_pinned_scenarios_on_a_run_without_cp_2a_are_refused(
    tmp_path: Path, pathway: str, modules: list[str] | None
) -> None:
    context = _context(tmp_path, {"cp2a": SCENARIOS}, pathway)
    message = _refusal(context, issuer_folder(tmp_path), tmp_path / "out", modules=modules)
    assert message.startswith("assumptions.cp2a: this run does not include Downside,")
    assert "pinned downside scenarios" in message
    assert not (tmp_path / "out").exists()


def test_an_existing_run_folder_is_left_as_it_was(tmp_path: Path) -> None:
    context = _context(tmp_path, {}, "lite_credit_assessment")
    sources, out = issuer_folder(tmp_path), tmp_path / "out"
    prepare(context, sources, out, config="sol-medium", cap="20")
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    _context(tmp_path, {"cp3c": UNHELD["cp3c"]}, "lite_credit_assessment")
    assert "assumptions.cp3c" in _refusal(context, sources, out)
    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before


def test_the_command_line_refuses_before_any_provider_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context = _context(tmp_path, {"cp4c": UNHELD["cp4c"]}, "lite_credit_assessment")
    argv = ["--context", str(context), "--sources", str(issuer_folder(tmp_path))]
    argv += ["--out", str(tmp_path / "out"), "--config", "sol-medium", "--cap", "20"]
    assert main(argv) == 2
    assert "the pinned EV multiple" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.fixture
def layout() -> Iterator[Layout]:
    # pytest's tmp_path is longer than the 80-character root limit on macOS.
    with tempfile.TemporaryDirectory(prefix="ib", dir="/tmp") as short:
        yield ensure_layout(Path(short))


def test_the_run_start_summary_refuses_and_issues_no_approval(
    layout: Layout, tmp_path: Path
) -> None:
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    answers["context"]["assumptions"]["cp3d"] = UNHELD["cp3d"]  # type: ignore[index]
    result = summary(layout, sid, answers)
    assert result["error"].startswith("assumptions.cp3d: this run cannot enforce")
    assert "the pinned recovery rate" in result["error"]
    assert not result.get("digest")
