"""P13-Q02 (whole_figure window) and P13-Q06 (repeated peer name at CP-DR review)."""

import hashlib
import re
from datetime import date

import pytest

from deploy_vii.contracts import Citation, Source, Span
from deploy_workflow.research import peers
from deploy_workflow.research.contracts import Anchor, EvidenceItem, ResearchBrief, ResearchQuestion
from deploy_workflow.research.peers import CandidatePeer, PeerPack, peer_issues

# (quote, text, whole): expected from the S16 A01/C01 rule written beside _CUT_BEFORE.
WHOLE = [
    ("12", "12 of them", True),  # quote at the text start
    ("12", "see 12 now", True),
    ("12", "a 123 12 b", False),  # after " 123 " a grouped thousands digit group cuts it
    ("12", "x -12", False),  # after a sign
    ("12", "x (12) y", False),  # after a bracket
    ("12", "x - 12.3", False),  # after a sign and one space
    ("2", "12.3 m", False),  # inside 12.3
    ("200", "200 000", False),  # space-grouped thousands after it
    ("12", "12 months", False),  # a count of time
    ("5", "5%", False),  # percent sign after it
    ("1", "1" * 50, False),
]


@pytest.mark.parametrize(("quote", "text", "whole"), WHOLE)
def test_whole_figure_table(quote: str, text: str, whole: bool) -> None:
    assert peers.whole_figure(quote, text) is whole


def test_cut_before_looks_back_a_bounded_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The look-behind never scans the whole prefix: it starts at most 8 characters back."""
    real = peers._CUT_BEFORE
    seen: list[tuple[int, int]] = []

    class Spy:
        def search(self, text: str, pos: int, endpos: int) -> "re.Match[str] | None":
            seen.append((pos, endpos))
            return real.search(text, pos, endpos)

    monkeypatch.setattr(peers, "_CUT_BEFORE", Spy())
    assert peers.whole_figure("1", "1" * 200) is False
    assert seen
    assert all(end - pos <= 8 for pos, end in seen)


TEXT = "Alpha Co and Beta Co are listed peers."
SHA = hashlib.sha256(TEXT.encode()).hexdigest()
SOURCE = Source(
    source_id="ev-1",
    name="ev-1",
    status="ready",
    sha256=SHA,
    media_type="text/plain",
    spans=(Span(locator="line:1", text=TEXT),),
)
ITEM = EvidenceItem(
    item_id="ev-1",
    origin="supplied",
    sha256=SHA,
    locator="a.txt",
    published=date(2024, 1, 1),
    family="Outlet",
)
HASH = "a" * 64
BRIEF = ResearchBrief.build(
    issuer_id="iss",
    run_id="r1",
    as_of=date(2024, 9, 30),
    cutoff=date(2024, 9, 30),
    questions=[
        ResearchQuestion(
            question_id="q0", text="a question", kind="custom", receivers=("CP-1C", "CP-2")
        )
    ],
    anchor=Anchor(cp0_sha256=HASH, cp1_sha256=HASH),
    peer_pack=True,
)


def _pack(first: str, second: str) -> PeerPack:
    def peer(peer_id: str, name: str, quote: str) -> CandidatePeer:
        cite = Citation(source_id="ev-1", source_sha256=SHA, locator="line:1", quote=quote)
        return CandidatePeer(peer_id=peer_id, name=name, basis_note="listed peer", citation=cite)

    return PeerPack(
        candidates=(peer("alpha", first, "Alpha Co"), peer("beta", second, "Beta Co")),
        observations=(),
        figures=(),
    )


def test_repeated_peer_name_is_a_review_issue() -> None:
    issues = [str(i) for i in peer_issues(_pack("Same Corp", "Same Corp"), BRIEF, [ITEM], [SOURCE])]
    assert any("beta" in i and "name appears twice in TDR.4" in i for i in issues)
    assert not any("alpha" in i and "twice" in i for i in issues)


def test_distinct_peer_names_raise_no_name_issue() -> None:
    issues = [str(i) for i in peer_issues(_pack("Same Corp", "same corp"), BRIEF, [ITEM], [SOURCE])]
    assert not any("twice" in i for i in issues)
