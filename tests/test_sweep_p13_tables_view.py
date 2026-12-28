"""P13-Q25: the TDR cell text, the limitations and the peer-pack refusal of tables.compose and
dossier_input. Expected strings are the ruled wording (AGENTS.md: missing versus zero, units)."""

from datetime import date
from typing import Any

import pytest

from deploy_workflow.research.contracts import Anchor, ResearchBrief, ResearchQuestion
from deploy_workflow.research.review import Answer, Counts, ResearchSubmission
from deploy_workflow.research.tables import Composed, TablesInvalid, compose, dossier_input

H = "a" * 64
LIMIT = "no filing in the supplied items reports this"
LOCAL = (
    "This research is LOCAL: it rests on the supplied evidence items and is not a full CP-OS run."
)
COUNTS = Counts(questions_total=1, answered=0, partly=0, not_found=1, contrary_items=0)


def _brief(*, peer_pack: bool = False) -> ResearchBrief:
    fields: dict[str, Any] = {
        "issuer_id": "acme",
        "run_id": "run-1",
        "as_of": date(2026, 6, 30),
        "cutoff": date(2026, 6, 30),
        "questions": (
            ResearchQuestion(
                question_id="q1", text="Is it rated?", kind="default_1", receivers=("CP-1C",)
            ),
        ),
        "anchor": Anchor(cp0_sha256=H, cp1_sha256=H),
        "peer_pack": peer_pack,
    }
    sha = ResearchBrief.model_construct(**fields, brief_sha256=H).expected_sha256()
    return ResearchBrief(**fields, brief_sha256=sha)


def _composed(brief: ResearchBrief) -> Composed:
    answer = Answer(
        question_id="q1",
        answer_state="not_found",
        claims=(),
        contrary=(),
        uncertainty=None,
        limitation=LIMIT,
    )
    submission = ResearchSubmission(run_id="run-1", answers=(answer,))
    return compose(brief, submission, [], COUNTS, ["missing"], "FY2026")


def _rows(table_id: str) -> dict[str, Any]:
    brief = _brief()
    given = dossier_input(_composed(brief), brief, ["missing"], [], [], H, brief.brief_sha256)
    return dict(given.tables[table_id]["rows"])


def test_limitations_name_the_local_ceiling_then_the_question_limitation() -> None:
    assert _composed(_brief()).limitations == (LOCAL, f"q1: {LIMIT}")


def test_a_count_is_shown_with_its_unit() -> None:
    rows = _rows("TDR.3")
    assert rows["q1"]["questions_total"]["shown"] == "1 questions"
    assert rows["q1"]["not_found"]["shown"] == "1 questions"
    assert rows["total"]["contrary_items"]["shown"] == "0 items"
    assert rows["total"]["contrary_items"]["state"] == "known"


def test_a_gap_is_shown_as_a_gap_and_not_as_not_applicable() -> None:
    answer = _rows("TDR.3")["q1"]["answer"]
    assert (answer["shown"], answer["state"]) == ("∅ G#", "gap")
    focus = _rows("TDR.1")["q1"]["focus_module"]
    assert (focus["shown"], focus["state"]) == ("not applicable", "not_applicable")


def test_a_requested_peer_pack_that_is_missing_is_refused() -> None:
    with pytest.raises(TablesInvalid, match="peer pack requested; peers missing"):
        _composed(_brief(peer_pack=True))
