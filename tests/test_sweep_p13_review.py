"""P13-Q26: each refusal of research_issues, one mutation of a valid submission apiece (oracle:
CP_DR_RESEARCH_BRIEF_V1.md, methods/cpdr.md: contrary evidence and uncertainty owed, no figure)."""

from datetime import date
from typing import Any

import pytest

from deploy_vii.contracts import Source, Span
from deploy_workflow.research.contracts import EvidenceItem, ResearchBrief
from deploy_workflow.research.review import ResearchSubmission, claim_states, research_issues

DAY = date(2026, 1, 31)
QS = ("q1", "q2", "q3")
Pair = tuple[str, str]
H = ["a" * 64, "b" * 64, "c" * 64]


def _cite(sid: str, n: int) -> dict[str, str]:
    return {"source_id": sid, "source_sha256": H[n], "locator": "p1", "quote": "Revenue rose"}


CITES = [_cite("ev-1", 0), _cite("ev-2", 1)]
CLAIM: dict[str, Any] = {
    "claim_id": "c1", "text": "Revenue grew", "citations": CITES,
    "independent_items": ["ev-1", "ev-2"],
}  # fmt: skip
CITED = {"kind": "cited", "item": "ev-2", "citation": CITES[1], "limitation": None, "text": "Less"}
NONE = {"kind": "none_found", "searched": ["ev-1"], "limitation": "Looked"}
Q1: dict[str, Any] = {
    "question_id": "q1", "answer_state": "answered", "claims": [CLAIM], "contrary": [CITED],
    "uncertainty": "Timing may differ", "limitation": None,
}  # fmt: skip
Q2: dict[str, Any] = {
    "question_id": "q2", "answer_state": "not_found", "claims": [], "contrary": [],
    "uncertainty": None, "limitation": "None found", "searched": ["ev-1"],
}  # fmt: skip
LONG = "x" * 150  # CLAIM_ID_MAX is 160 - len("TDR.2.") - len(".question_id") = 142


def _issues(
    answers: list[dict[str, Any]], fam: Pair = ("A", "B"), shas: Pair = (H[0], H[1]),
    peer_pack: bool = False,
) -> list[str]:  # fmt: skip
    span = Span(locator="p1", text="Revenue rose in the year")
    sources = tuple(
        Source(source_id=s, name=s, status="ready", sha256=H[n], spans=(span,))
        for n, s in enumerate(("ev-1", "ev-2", "pk-1"))
    )
    evidence = [
        EvidenceItem(item_id=f"ev-{i + 1}", origin="supplied", sha256=shas[i], locator="x",
                     published=None, family=fam[i])
        for i in range(2)
    ]  # fmt: skip
    got = research_issues(
        submission=ResearchSubmission.parse({"run_id": "r1", "answers": answers}),
        brief=_brief(peer_pack), evidence=evidence, sources=sources,
    )  # fmt: skip
    return [str(i) for i in got]


def _brief(peer_pack: bool = False) -> ResearchBrief:
    qs = [{"question_id": q, "text": q, "kind": "custom", "receivers": ("CP-1C",)} for q in QS]
    return ResearchBrief.build(
        issuer_id="i", run_id="r1", as_of=DAY, cutoff=DAY, questions=qs,
        anchor={"cp0_sha256": H[0], "cp1_sha256": H[1]}, peer_pack=peer_pack,
    )  # fmt: skip


def _claim(**over: Any) -> dict[str, Any]:
    return {**CLAIM, **over}


_CASES: list[tuple[str, int, dict[str, Any], str]] = [  # label, answer index (2 = repeat q2), edit
    ("R1", 0, {"claims": [_claim(text="we recommend it")]}, "q1: banned word: recommend"),
    ("R26", 0, {"claims": [_claim(text="We Recommend it")]}, "q1: banned word: recommend"),
    ("R27", 0, {"contrary": [{**CITED, "limitation": "recommend"}]}, "banned word"),
    ("R28", 0, {"uncertainty": "we recommend"}, "banned word"),
    ("R2", 0, {"claims": [_claim(text="Revenue grew 5%")]}, "q1: text must not contain a fig"),
    ("R3", 1, {"question_id": "q9"}, "q9: question is not in the locked brief"),
    ("R4", 2, {}, "q2: question_id appears twice"),
    ("R6", 0, {"claims": [_claim(citations=CITES[:1])]}, "item ev-2 is not cited by c1"),
    ("R7", 0, {"claims": [_claim(citations=[_cite("pk-1", 2)], independent_items=["pk-1"])]},
     "independent item pk-1 of c1 is not an ev-* item"),
    ("R25", 0, {"claims": [_claim(independent_items=["ev-1", "ev-1"])]},
     "independent items of c1 repeat an item"),
    ("R8", 0, {"claims": [_claim(claim_id=LONG)]}, f"claim_id {LONG} is longer than 142"),
    ("R21", 0, {"claims": [CLAIM, CLAIM]}, "claim_id c1 appears twice"),
    ("R9", 1, {"claims": [CLAIM]}, "q2: a not_found question carries no claim"),
    ("R10", 1, {"searched": []}, "q2: a not_found question names the items searched"),
    ("R12", 0, {"answer_state": "partly"}, "q1: a partly question states its limitation"),
    ("R13", 0, {"claims": [_claim(citations=[])]}, "claim c1 needs a citation"),
    ("R22", 0, {"uncertainty": None}, "q1: an answered claim needs an uncertainty"),
    ("R11", 0, {"contrary": [{**CITED, "item": "ev-1"}]}, "contrary item ev-1 is not its citation"),
    ("R14", 0, {"contrary": [{**NONE, "searched": ["zz"]}]}, "q1: searched item zz is not a held"),
    ("R23", 0, {"contrary": [{**NONE, "searched": []}]},
     "q1: a none_found contrary names the items searched"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("index", "edit", "expected"), [c[1:] for c in _CASES], ids=[c[0] for c in _CASES]
)
def test_each_refusal_names_its_issue(index: int, edit: dict[str, Any], expected: str) -> None:
    answers = [Q1, Q2] if index < 2 else [Q1, Q2, Q2]
    answers = [{**a, **edit} if i == index else a for i, a in enumerate(answers)]
    assert any(expected in text for text in _issues(answers))


def test_valid_submission_holds_and_states_follow_it() -> None:  # R18, R24, R20
    assert "peers: peer pack requested; peers missing" in _issues([Q1, Q2], peer_pack=True)
    assert _issues([Q1, Q2]) == ["q3: brief question has no answer"]
    states = claim_states(ResearchSubmission.parse({"run_id": "r1", "answers": [Q1, Q2]}), _brief())
    assert states == ("contrary", "missing", "blocked")


@pytest.mark.parametrize(
    ("fam", "shas", "why"),
    [
        (("Reuters", "Reuters"), (H[0], H[1]), "share family reuters"),  # R5
        (("Reuters", "Wire"), (H[0], H[0]), "hold identical content"),  # R5b
        (("Reuters", "REUTERS"), (H[0], H[1]), "share family reuters"),  # R16 case folded
        (("Reuters", "Ｒeuters"), (H[0], H[1]), "share family reuters"),  # R17 NFKC
        (("Reuters", "Reu\u200bters"), (H[0], H[1]), "share family reuters"),  # R15 Cf removed
    ],
)
def test_one_source_counts_once(fam: Pair, shas: Pair, why: str) -> None:
    got = _issues([Q1, Q2], fam, shas)
    assert f"q1: families not independent: ev-1 and ev-2 {why}" in got
