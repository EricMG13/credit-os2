"""S7-T1 review fixes (G-29): the period sentence, the Free Cash Flow wording, units, precision."""

import hashlib
import json
import logging
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from cash_bridge_helper import A, C, one
from test_cpos_cash_bridge_record import Launch, accepted, answer_of, fresh, notes

from deploy_workflow.owners import cpos, cpos_launch
from deploy_workflow.owners.cpos import HandoffTask
from deploy_workflow.owners.cpos_launch_review import _review_lines
from deploy_workflow.owners.cpos_launch_tables import cash_bridge_flags
from deploy_workflow.run_start import submissions as sub

BRIDGE_KEYS = ("interest", "taxes", "wc", "other", "ocf", "capex", "fcf")


def _times_1000(value: str) -> str:
    if value.startswith("Not supplied"):
        return value
    negative = value.startswith("(")
    figure = Decimal(value.strip("()").replace(",", "")) * 1000
    text = f"{figure:,.0f}"
    return f"({text})" if negative else text


def _in_thousands(case: dict[str, str]) -> dict[str, str]:
    return {**case, **{key: _times_1000(case[key]) for key in BRIDGE_KEYS}}


def _unit(text: str, unit: str, rows: int | None = None) -> str:
    return text.replace("| USD millions |", f"| {unit} |", rows or -1)


def test_the_period_sentence_keeps_ltm_out_of_statement_headers_only():  # M1
    text = cpos_launch.coverage_instructions("CP-1")
    assert "only in the Period table" not in text
    assert "only in the `FY2024`, `Q1 2025`, `H1 2025` or `9M 2025` forms" in text
    assert "do not head a statement column with an LTM period" in text
    assert "an LTM period included, in the Period table and in Coverage data" in text


def test_the_free_cash_flow_flag_names_its_own_basis():  # M2
    (flag,) = cash_bridge_flags(one({**A, "fcf": "186"}))
    assert "Adjusted EBITDA" not in flag.text
    assert flag.text == (
        "FY2024: Free Cash Flow is written as 186 USD millions but Net Cash from Operating "
        "Activities and Capital Expenditures as written give 185 US$m."
    )


def test_the_operating_cash_flow_flag_keeps_the_adjusted_ebitda_wording():  # M2
    (flag,) = cash_bridge_flags(one(C))
    assert "Adjusted EBITDA and the written steps give 275" in flag.text


def test_a_reconciling_bridge_in_thousands_is_not_flagged():  # W1
    thousands = _unit(one(_in_thousands(A)), "USD thousands")
    assert cash_bridge_flags(thousands) == ()


def test_a_bridge_with_one_row_in_another_currency_is_not_checked():  # W1
    text = _unit(one(_in_thousands(A)), "USD thousands")
    text = text.replace(
        "| Net Cash from Operating Activities | 275,000 | USD thousands |",
        "| Net Cash from Operating Activities | 275,000 | EUR millions |",
    )
    assert "EUR millions" in text
    assert cash_bridge_flags(text.replace("275,000", "9999")) == ()


def test_a_row_in_an_unreadable_unit_leaves_the_period_unchecked():  # W1
    text = one({**A, "ocf": "300"}).replace(
        "| Capital Expenditures | (90) | USD millions |",
        "| Capital Expenditures | (90) | USD bn |",
    )
    assert "USD bn" in text
    assert cash_bridge_flags(text) == ()


def test_a_statement_currency_unlike_the_coverage_money_unit_is_not_checked():  # W1
    text = _unit(one({**A, "ocf": "300"}), "EUR millions")
    assert cash_bridge_flags(text) == ()


def test_a_thousands_bridge_that_does_not_follow_is_flagged_in_millions():  # W1
    thousands = _unit(one(_in_thousands(C)), "USD thousands")
    (flag,) = cash_bridge_flags(thousands)
    assert flag.text == (
        "FY2024: Net Cash from Operating Activities is written as 300,000 USD thousands "
        "(300 US$m) but Adjusted EBITDA and the written steps give 275 US$m."
    )
    assert "300,000" in flag.text and "USD thousands" in flag.text
    assert (flag.written_cell, flag.unit, f"{flag.written:f}", f"{flag.computed:f}") == (
        "300,000",
        "USD thousands",
        "300",
        "275",
    )


def test_a_difference_just_above_the_tolerance_survives_28_digit_rounding():  # N1
    case = {
        "reported": "1",
        "adjusted": "1234567890123",
        "interest": "0",
        "taxes": "0",
        "wc": "0",
        "other": "0.00000000000000000001",
        "ocf": "1234567890122.5",
        "capex": "0",
        "fcf": "1234567890122.5",
    }
    flags = cash_bridge_flags(one(case))
    assert [f.total for f in flags] == ["Net Cash from Operating Activities"]


@pytest.fixture(scope="module")
def launch(tmp_path_factory) -> Launch:
    return Launch(tmp_path_factory.mktemp("fixes"), pinned=True)


def test_a_fault_in_the_flag_code_is_logged_and_never_loses_the_response(  # W3
    launch, monkeypatch, caplog
):
    def boom(_text: str):
        raise RuntimeError("injected fault in the flag code")

    monkeypatch.setattr(cpos, "cash_bridge_flags", boom)
    with caplog.at_level(logging.ERROR):
        out = launch.run(fresh(), answer_of(C))
    assert notes(out) == []
    assert "cash_bridge" not in accepted(out)
    assert list((out / "requests/CP-1").glob("*/1.response.md"))
    errors = [r for r in caplog.records if r.levelno == logging.ERROR and r.exc_info]
    assert errors and "cash bridge" in errors[0].getMessage()


def test_a_replayed_response_is_not_a_fresh_execution(launch, caplog):  # W4
    done = launch.run(fresh(), answer_of(C))
    plan = json.loads(launch.manifest.read_text())
    base = launch.manifest.parent / "replay"
    base.mkdir(exist_ok=True)
    entries = {}
    for module in plan["instructions"]:
        (response,) = sorted((done / "requests" / module).glob("*/1.response.md"))
        raw = response.read_bytes()
        (base / f"{module}.md").write_bytes(raw)
        entries[module] = {"path": f"{module}.md", "sha256": hashlib.sha256(raw).hexdigest()}
    responses = base / "responses.json"
    responses.write_text(json.dumps(entries))
    plan["execution"] = "retained-response-replay"
    manifest = launch.manifest.with_name("replay-plan.json")
    manifest.write_text(json.dumps(plan))
    state = launch.root / fresh()
    caplog.clear()  # the fresh launch above rightly warned
    with caplog.at_level(logging.WARNING):
        cpos.replay_handoffs(manifest, state, responses)
    assert notes(state) == []
    assert not [r for r in caplog.records if "cash bridge" in r.getMessage()]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"flags": [{"text": None}]}, id="null-text"),
        pytest.param({"flags": [{"text": 5}]}, id="number-text"),
    ],
)
def test_a_note_entry_without_string_text_is_skipped_and_logged(tmp_path, caplog, body):  # N2
    response = tmp_path / "1.response.md"
    (tmp_path / "1.cash-bridge.json").write_text(json.dumps(body))
    with caplog.at_level(logging.WARNING):
        assert cpos._cash_bridge_flag(response) == {}
    assert any("without text" in r.getMessage() for r in caplog.records)


def test_a_deeply_nested_note_is_unreadable_not_a_crash(tmp_path, caplog):  # N2
    response = tmp_path / "1.response.md"
    (tmp_path / "1.cash-bridge.json").write_text("[" * 100_000)
    with caplog.at_level(logging.WARNING):
        assert cpos._cash_bridge_flag(response) == {}
    assert any("unreadable" in r.getMessage() for r in caplog.records)


def test_a_valid_text_is_kept_beside_a_skipped_one(tmp_path):  # N2
    response = tmp_path / "1.response.md"
    body = {"flags": [{"text": "kept"}, {"text": None}]}
    (tmp_path / "1.cash-bridge.json").write_text(json.dumps(body))
    assert cpos._cash_bridge_flag(response) == {"cash_bridge": ["kept"]}


def _accepted_prefix(run: Path) -> tuple["sub.AcceptedHandoff", ...]:
    """The run's accepted modules as run_start's resume reads them (`_read_accepted_fp`)."""
    found = []
    for module_dir in sorted((run / "requests").iterdir()):
        (fp,) = list(module_dir.iterdir())
        request = (fp / "1.request.json").read_bytes()
        loaded = sub._read_accepted_fp(fp, request)
        assert loaded is not None, module_dir.name
        req, resp, review, compaction, checks, bridge, sig_auth, _ = loaded
        found.append(
            sub.AcceptedHandoff(
                module_id=module_dir.name,
                fingerprint=fp.name,
                folder=fp,
                request_sha256=sub._sha256_bytes(req),
                response_sha256=sub._sha256_bytes(resp),
                review_sha256=sub._sha256_bytes(review),
                compaction_sha256=compaction,
                method_checks_sha256=checks,
                cash_bridge_sha256=bridge,
                signal_authority_sha256=sig_auth,
            )
        )
    return tuple(found)


def test_a_resumed_run_carries_the_recorded_cash_bridge_flag(launch):  # W2
    original = launch.run(fresh(), answer_of(C))
    first = accepted(original)["cash_bridge"]
    resumed = launch.root / fresh()
    resumed.mkdir()
    sub._stage_accepted_handoffs(resumed, _accepted_prefix(original))

    def never(task: HandoffTask) -> bytes:
        pytest.fail(f"{task.module_id} was asked again")

    cpos.run_handoffs(
        launch.manifest, resumed, execute=never, check=lambda t, r: (), events=resumed
    )
    assert accepted(resumed)["cash_bridge"] == first
    assert len(notes(resumed)) == 1
    wanted = [line for line in _review_lines(original) if "cash conversion" in line]
    assert wanted
    assert [line for line in _review_lines(resumed) if "cash conversion" in line] == wanted
    sub._read_staged_handoff(resumed / "requests", "CP-1")  # the staged folder is accepted


def _digest_of(bridge_sha: str) -> str:
    from deploy_workflow.run_start import submissions

    accepted = ("CP-1", "fp", "a" * 64, "b" * 64, "c" * 64, "", "d" * 64, bridge_sha)
    return submissions._resume_digest(
        submissions._ResumeDigestInput(
            "run-1",
            "e" * 64,
            (("a.pdf", "f" * 64),),
            ("CP-1", "CP-2"),
            30,
            "m",
            "high",
            "cfg",
            "none",
            "20",
            "2025-01-01",
            (accepted,),
            (("w", "1" * 64),),
            (("r.json", "2" * 64),),
            (("prior/x", "3" * 64),),
        )
    )


def test_a_staged_folder_without_a_note_hashes_as_before_the_change():  # W2, G-29
    # Computed once by origin/design/base's _resume_digest over the same inputs, 7 fields each.
    assert _digest_of("") == "aa5158b44864924a6ad996e3bda3c8de6452572772c8b3785082378062750907"


def test_a_planted_note_changes_the_resume_digest():  # W2, G-29
    assert _digest_of("9" * 64) != _digest_of("")
    assert _digest_of("9" * 64) != _digest_of("8" * 64)
