"""V4 sweep guards: figure- and verdict-bearing behaviour no earlier test pinned (V4-Q-12/17/18/19).

Expected values are oracle literals (F-V4-14/20/26/30/36/37), never computed by production code.
"""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal as D

from deploy_vii import cp3_relative_value as rv
from deploy_vii.business_context import Quote
from deploy_vii.contracts import Citation, Claim, Fact, Input, Module, Run, Source, Span
from deploy_vii.cp1_workflow import is_qa_blocked, qa_blocked_issue
from deploy_vii.cp2_synthesis import (
    Assessment,
    CreditSynthesisSubmission,
    Finding,
    Thesis,
    validate_credit_synthesis,
)
from deploy_vii.cp2_synthesis import Upstream as Cp2Upstream
from deploy_vii.cp4_legal import headroom
from deploy_vii.cp5_integrity import ReviewScope, exact_value, python_checks, scale_disagrees
from deploy_vii.preparation import PreparedPack

AS_OF = date(2026, 6, 30)
INSUFFICIENT = "Insufficient Information"


# ---- V4-Q-12 ----
def test_v4_q12_headroom_equality_is_strict_only_for_strict_operators() -> None:
    assert headroom(D(4), "<=", D(4)).within is True
    assert headroom(D(4), "<", D(4)).within is False
    assert headroom(D(4), ">=", D(4)).within is True
    assert headroom(D(4), ">", D(4)).within is False


def test_v4_q12_headroom_share_is_over_absolute_threshold() -> None:
    assert headroom(D(4), "<=", D(3)).share == D("0.25")
    assert headroom(D(-2), ">=", D(-1)).share == D("0.5")


def test_v4_q12_exact_value_applies_scale() -> None:
    fact = Fact(
        fact_id="a", label="a", amount=D("1.1"), scale=D(1000), unit="THOUSANDS", period="FY2024"
    )
    assert exact_value(fact) == D(1100)


def test_v4_q12_scale_disagrees_flags_only_a_mismatched_scale() -> None:
    def fact(scale: int) -> Fact:
        return Fact(
            fact_id="b", label="b", amount=D(5), unit="MILLIONS", period="FY2024", scale=D(scale)
        )

    assert scale_disagrees(fact(1000)) is True
    assert scale_disagrees(fact(1000000)) is False


def test_v4_q12_qa_blocked_matches_the_whole_issue_text() -> None:
    issue = qa_blocked_issue(30, "Low")
    assert is_qa_blocked(issue) is True
    assert is_qa_blocked(issue + " extra") is False


# ---- V4-Q-17 ----
def _cp2_upstream() -> Cp2Upstream:
    def mk(mid: str) -> Module:
        return Module(run_id="r1", issuer_id="acme", as_of=AS_OF, module_id=mid)

    cp1, cp1a = mk("CP-1"), mk("CP-1A")
    inputs = (
        Input(input_id="CP-1", sha256=cp1.content_hash()),
        Input(input_id="CP-1A", sha256=cp1a.content_hash(), status="blocked"),
    )
    return Cp2Upstream(bound=inputs, current=inputs, cp1=cp1, cp1a=cp1a, inherited=())


def _cp2_issues(
    conf: str, a_lim: str | None = None, t_lim: str | None = "no evidence"
) -> list[str]:
    pack = PreparedPack(
        run=Run(
            run_id="r1", issuer_id="acme", issuer_name="Acme", as_of=AS_OF, case_kind="synthetic"
        ),
        sources=(),
    )
    sub = CreditSynthesisSubmission(
        assessment=Assessment(
            rationale="x", category=INSUFFICIENT, confidence=conf, cp1a_refs=(), limitation=a_lim
        ),
        thesis=Thesis(text="x", category=INSUFFICIENT, cp1a_refs=(), limitation=t_lim),
        strengths=(),
        weaknesses=(),
        key_findings=(Finding(text="x", cp1a_refs=()),),
        risks=(),
        gaps=(),
    )
    return list(validate_credit_synthesis(pack, sub, _cp2_upstream()))


def test_v4_q17_high_assessment_refused_under_blocked_cp1a() -> None:
    assert any("capped below High" in i for i in _cp2_issues("High", "why"))
    assert not any("capped below High" in i for i in _cp2_issues("Medium", "why"))


def test_v4_q17_insufficient_row_without_limitation_refused() -> None:
    assert any(
        i.startswith("thesis:") and "limitation" in i for i in _cp2_issues("Low", "why", t_lim=None)
    )
    assert not any("limitation" in i for i in _cp2_issues("Low", "why"))


def test_v4_q17_insufficient_confidence_without_limitation_refused() -> None:
    issues = _cp2_issues(INSUFFICIENT, None)
    assert any(
        i.startswith("assessment:") and "confidence states its limitation" in i for i in issues
    )


# ---- V4-Q-18 ----
OBS = "TLB bid 98.50 ask 99.00 dated 2026-06-25"
TALK = "TLB IPT 425 area dated 2026-06-25"


def _rv_pack() -> PreparedPack:
    sha = hashlib.sha256((OBS + "\n" + TALK).encode()).hexdigest()
    src = Source(
        source_id="mkt",
        name="mkt.txt",
        status="ready",
        sha256=sha,
        media_type="text/plain",
        spans=(Span(locator="line:1", text=OBS), Span(locator="line:2", text=TALK)),
        extraction_status="complete",
    )
    run = Run(run_id="r1", issuer_id="acme", issuer_name="Acme", as_of=AS_OF, case_kind="synthetic")
    return PreparedPack(run=run, sources=(src,))


def _rv_upstream() -> rv.Upstream:
    def mod(mid: str, facts: tuple[Fact, ...] = ()) -> Module:
        return Module(run_id="r1", issuer_id="acme", as_of=AS_OF, module_id=mid, facts=facts)

    def fact(field: str, text: str) -> Fact:
        return Fact(
            fact_id=f"T4.18.r1.{field}",
            label=field,
            table_id="T4.18",
            row_id="r1",
            field=field,
            text=text,
            period="FY2025",
        )

    cp0 = mod(
        "CP-0",
        (
            Fact(
                fact_id="T3.mkt.authority",
                label="a",
                table_id="T3",
                row_id="mkt",
                field="authority",
                text="third_party",
            ),
        ),
    )
    cp1 = mod("CP-1", (fact("facility_id", "TLB"), fact("facility_name", "Term Loan B")))
    mods = {"CP-0": cp0, "CP-1": cp1, "CP-2": mod("CP-2")}
    ins = tuple(
        Input(input_id=k, sha256=m.content_hash(), status="accepted") for k, m in mods.items()
    )
    return rv.Upstream(
        bound=ins, current=ins, cp0=cp0, cp1=cp1, cp2=mods["CP-2"], optional={}, inherited=()
    )


def _rv_issues(  # noqa: PLR0913
    evidence: tuple[rv.MarketEvidence, ...],
    basis: rv.Basis,
    conf: str,
    ordering: tuple[str, ...] = ("TLB",),
    rationale: str = "rank",
    limitation: str | None = None,
) -> list[str]:
    inst = rv.Instrument(
        facility_id="TLB",
        fundamental_view="v",
        market_observation="none",
        basis=rv.Basis(cp2_refs=(), quotes=()),
        limitation="none stated",
    )
    pref = rv.Preference(
        ordering=ordering, rationale=rationale, basis=basis, confidence=conf, limitation=limitation
    )
    sub = rv.RelativeValueSubmission(
        instruments=(inst,), market_evidence=evidence, preference=pref, risks=(), gaps=()
    )
    return list(rv.validate_relative_value(_rv_pack(), sub, _rv_upstream()))


def _quote(loc: str, text: str) -> Quote:
    return Quote(source_id="mkt", locator=loc, quote=text)


def test_v4_q18_talk_worded_as_market_level_refused() -> None:
    talk = rv.MarketEvidence(
        source_id="mkt",
        kind="indicative_talk",
        quote=_quote("line:2", TALK),
        as_of="2026-06-25",
        limitation=None,
    )
    basis = rv.Basis(cp2_refs=(), quotes=(_quote("line:2", TALK),))
    assert any(
        "worded as a market level" in i
        for i in _rv_issues((talk,), basis, "Low", rationale="The loan trades at par.")
    )
    assert not any(
        "worded as a market level" in i
        for i in _rv_issues((talk,), basis, "Low", rationale="Talk only, no level.")
    )


def test_v4_q18_insufficient_preference_with_ordering_refused() -> None:
    empty = rv.Basis(cp2_refs=(), quotes=())
    issues = _rv_issues((), empty, INSUFFICIENT, ("TLB",), limitation="no evidence")
    assert any("an Insufficient Information preference has an empty ordering" in i for i in issues)
    assert not any(
        "empty ordering" in i
        for i in _rv_issues((), empty, INSUFFICIENT, (), limitation="no evidence")
    )


def test_v4_q18_confidence_above_insufficient_without_market_evidence_refused() -> None:
    empty = rv.Basis(cp2_refs=(), quotes=())
    issues = _rv_issues((), empty, "Low")
    assert any(
        "Insufficient Information without observed or indicative market evidence" in i
        for i in issues
    )


# ---- V4-Q-19 ----
def _cp5_kinds(quote: str) -> set[str]:
    span = "Revenue was 100 million in FY2025."
    sha = hashlib.sha256(span.encode()).hexdigest()
    src = Source(
        source_id="s1",
        name="s1.txt",
        status="ready",
        sha256=sha,
        media_type="text/plain",
        spans=(Span(locator="line:1", text=span),),
        extraction_status="complete",
    )
    run = Run(run_id="r1", issuer_id="acme", issuer_name="Acme", as_of=AS_OF, case_kind="synthetic")
    pack = PreparedPack(run=run, sources=(src,))
    cit = Citation(source_id="s1", source_sha256=sha, locator="line:1", quote=quote)
    head = Module(
        run_id="r1",
        issuer_id="acme",
        as_of=AS_OF,
        module_id="CP-1",
        status="accepted",
        facts=(Fact(fact_id="f1", label="Revenue", text="x", citations=(cit,)),),
        claims=(Claim(claim_id="c1", text="A statement.", citations=(cit,)),),
    )
    inp = Input(input_id="CP-1", sha256=head.content_hash())
    return {
        f.kind
        for f in python_checks(ReviewScope(pack=pack, inputs=(inp,), heads=((inp, head),))).findings
    }


def test_v4_q19_altered_fact_citation_quote_is_reported() -> None:
    assert "fact_citation" in _cp5_kinds("Revenue was 110 million")
    assert "fact_citation" not in _cp5_kinds("Revenue was 100 million")


def test_v4_q19_altered_claim_citation_quote_is_reported() -> None:
    assert "claim_citation" in _cp5_kinds("Revenue was 110 million")
    assert "claim_citation" not in _cp5_kinds("Revenue was 100 million")
