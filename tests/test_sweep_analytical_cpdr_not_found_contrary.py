"""A CP-DR not_found answer must not carry cited contrary evidence the tables would drop."""

from deploy_vii.contracts import Citation
from deploy_workflow.research import review as r

CIT = Citation(source_id="ev-1", source_sha256="a" * 64, locator="p1", quote="a quote")


def _answer(contrary: tuple[r.CitedContrary | r.NoneFound, ...]) -> r.Answer:
    return r.Answer(
        question_id="q1",
        answer_state="not_found",
        claims=(),
        contrary=contrary,
        uncertainty=None,
        searched=("ev-1",),
        limitation="no supporting evidence located",
    )


def test_not_found_with_cited_contrary_is_refused() -> None:
    cited = r.CitedContrary(
        kind="cited", item="ev-1", citation=CIT, limitation=None, text="An outlet disagrees"
    )
    issues = r._completeness_issues(_answer((cited,)))
    assert [i.question_id for i in issues] == ["q1"]
    assert "carries contrary evidence" in issues[0].text


def test_not_found_without_contrary_is_clean() -> None:
    assert r._completeness_issues(_answer(())) == []
