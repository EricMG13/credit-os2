"""Causal verification for CP-DR peer pack valuation (TDR.6 operands and TDR.7 precedent M&A)."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pytest

from deploy_workflow.owners import cpos_launch
from deploy_workflow.research import weblookup
from deploy_workflow.research.weblookup import (
    STATUS_LATER,
    STATUS_USABLE,
    TRUST_TIER_OPEN,
    TRUST_TIER_PRIMARY,
    KnownPages,
    Retained,
    web_handoff_issues,
)

ROOT = Path(__file__).resolve().parents[1]
PRIMARY_URL = "https://www.sec.gov/Archives/edgar/data/1234/0001234-25-000001.htm"
PRESS_URL = "https://www.reuters.com/markets/deals/peerco-acquired-2025-04-10/"
LATER_PRESS_URL = "https://www.reuters.com/markets/deals/later-deal-2025-09-01/"

PRIMARY_TEXT = (
    "PeerCo Holdings Q1 2025 Form 10-Q. Cash and cash equivalents were USD 412 million "
    "as of March 31, 2025. Market capitalization stood at USD 3,250 million with "
    "enterprise value of USD 4,890 million and EV/EBITDA of 9.4x. Consolidated balance "
    "sheet omits subsidiary breakdown."
)
PRESS_TEXT = (
    "TargetCo was acquired by BuyerCo on 2025-04-10 at an implied enterprise value of "
    "EUR 1,850 million, representing 10.5x EV/EBITDA on LTM earnings. "
    "DealBeta closed at 10.5 times EBITDA on LTM earnings. "
    "Separately, PrivateCo was sold by SponsorX on 2025-03-15; financial terms and "
    "valuation multiple were not disclosed."
)
LATER_PRESS_TEXT = (
    "LateTargetCo agreed to be acquired by LateBuyer on 2025-09-01 for USD 2,400 million "
    "at 12.0x EV/EBITDA."
)


def _retained(
    url: str,
    text: str,
    *,
    status: str = STATUS_USABLE,
    trust_tier: str = TRUST_TIER_PRIMARY,
    page_date: str = "2025-05-01",
) -> tuple[Retained, str]:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    sid = f"web-{digest[:12]}"
    item = Retained(
        source_id=sid,
        url=url,
        final_url=url,
        fetched_at="2025-05-15T12:00:00Z",
        sha256=digest,
        bytes=len(text.encode("utf-8")),
        content_type="text/html; charset=utf-8",
        page_date=page_date,
        page_date_source="meta:date",
        cutoff="2025-06-30",
        status=status,
        tool="fetch_page",
        module="CP-DR",
        trust_tier=trust_tier,
    )
    return item, text


def _known_pages() -> tuple[KnownPages, dict[str, tuple[Retained, str]]]:
    primary = _retained(PRIMARY_URL, PRIMARY_TEXT, trust_tier=TRUST_TIER_PRIMARY)
    press = _retained(PRESS_URL, PRESS_TEXT, trust_tier=TRUST_TIER_OPEN, page_date="2025-04-11")
    later = _retained(
        LATER_PRESS_URL,
        LATER_PRESS_TEXT,
        status=STATUS_LATER,
        trust_tier=TRUST_TIER_OPEN,
        page_date="2025-09-01",
    )
    pages = {item.source_id: (item, text) for item, text in (primary, press, later)}
    rows = [item for item, _text in pages.values()]
    named = {
        "primary": primary,
        "press": press,
        "later": later,
    }
    return KnownPages(pages, rows), named


def _source_row(item: Retained, note: str = "") -> str:
    return (
        f"| {item.source_id} | {item.url} | Example Publisher | "
        f"{item.page_date or 'Undated'}{note} | Primary filing |"
    )


def _handoff(sources_rows: str, findings: str, gaps: str = "None.") -> str:
    return (
        "## Request\nEvaluate PeerCo and precedent M&A multiples.\n"
        "## Sources\n"
        "| Source | URL | Publisher | Stated date | Source type |\n"
        "|---|---|---|---|---|\n"
        f"{sources_rows}\n"
        f"## Findings\n{findings}\n"
        "## Calculations\nNone\n"
        f"## Gaps\n{gaps}\n"
        "## Next module\nThe orchestrator selects the next module.\n"
    )


def _tdr6_table(rows: str, heading: str = "### TDR.6 Located peer figures") -> str:
    return (
        f"{heading}\n"
        "| peer_id.operand | amount | unit | currency | period_end | "
        "evidence_id | locator | quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        f"{rows}"
    )


def _tdr7_table(
    rows: str,
    *,
    heading: str = "### TDR.7 Precedent M&A",
    include_tier: bool = True,
) -> str:
    if include_tier:
        header = (
            "| txn_id | target | acquirer | date | deal_ev | multiple_metric | multiple_value | "
            "basis_note | source_type | trust_tier | evidence_id | locator | quote |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
        )
    else:
        header = (
            "| txn_id | target | acquirer | date | deal_ev | multiple_metric | multiple_value | "
            "basis_note | source_type | evidence_id | locator | quote |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
        )
    return f"{heading}\n{header}{rows}"


# 1. Public TDR.6 valuation operands ------------------------------------------------------------


@pytest.mark.parametrize(
    ("operand", "amount", "quote"),
    [
        ("cash", "412", "Cash and cash equivalents were USD 412 million as of March 31, 2025"),
        ("market_cap", "3,250", "Market capitalization stood at USD 3,250 million"),
        ("enterprise_value", "4,890", "enterprise value of USD 4,890 million"),
        ("ev_ebitda", "9.4x", "EV/EBITDA of 9.4x"),
    ],
)
def test_tdr6_valuation_operands_valid_accepted(operand: str, amount: str, quote: str) -> None:
    known, named = _known_pages()
    item, _ = named["primary"]
    row = (
        f"| peerco.{operand} | {amount} | millions | USD | 2025-03-31 | "
        f"{item.source_id} | p.4 | {quote} |\n"
    )
    md = _handoff(_source_row(item), _tdr6_table(row))
    assert web_handoff_issues(md, known) == []


@pytest.mark.parametrize(
    ("operand", "bad_amount", "quote"),
    [
        ("market_cap", "9,999", "Market capitalization stood at USD 3,250 million"),
        ("ev_ebitda", "14.2x", "EV/EBITDA of 9.4x"),
        ("cash", "0", "Cash and cash equivalents were USD 412 million as of March 31, 2025"),
    ],
)
def test_tdr6_valuation_operands_mismatched_or_zero_rejected(
    operand: str, bad_amount: str, quote: str
) -> None:
    known, named = _known_pages()
    item, _ = named["primary"]
    row = (
        f"| peerco.{operand} | {bad_amount} | millions | USD | 2025-03-31 | "
        f"{item.source_id} | p.4 | {quote} |\n"
    )
    md = _handoff(_source_row(item), _tdr6_table(row))
    issues = web_handoff_issues(md, known)
    assert any("TDR.6" in i and f"peerco.{operand}" in i for i in issues), issues


def test_tdr6_enterprise_value_later_event_rejected() -> None:
    known, named = _known_pages()
    later, _ = named["later"]
    row = (
        f"| peerco.enterprise_value | 2,400 | millions | USD | 2025-09-01 | {later.source_id} | "
        "p.1 | for USD 2,400 million at 12.0x EV/EBITDA |\n"
    )
    md = _handoff(_source_row(later, "; Later event"), _tdr6_table(row))
    issues = web_handoff_issues(md, known)
    assert any("TDR.6" in i and "after the cutoff" in i for i in issues), issues


@pytest.mark.parametrize(
    "gap_phrase",
    [
        "Not supplied: cash not disclosed",
        "Not provided: balance sheet omits subsidiary breakdown",
        "Not available: private company filing",
        "Not disclosed: consolidated balance sheet omits breakdown",
    ],
)
def test_tdr6_explicit_gap_phrase_accepted_without_quote_match(gap_phrase: str) -> None:
    known, named = _known_pages()
    item, _ = named["primary"]
    row = (
        f"| peerco.cash | {gap_phrase} | millions | USD | 2025-03-31 | {item.source_id} | "
        "p.4 | Consolidated balance sheet omits subsidiary breakdown |\n"
    )
    md = _handoff(_source_row(item), _tdr6_table(row))
    assert web_handoff_issues(md, known) == []


# 2. Private / Precedent M&A TDR.7 validation ---------------------------------------------------


def test_tdr7_valid_tier2_deal_accepted_and_not_double_flagged() -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    quote = (
        "TargetCo was acquired by BuyerCo on 2025-04-10 at an implied enterprise value of "
        "EUR 1,850 million, representing 10.5x EV/EBITDA"
    )
    row = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | EUR 1,850 million | EV/EBITDA | 10.5x | "
        f'LTM | news | tier2_open | {press.source_id} | para 1 | "{quote}" |\n'
    )
    md = _handoff(_source_row(press), _tdr7_table(row))
    assert web_handoff_issues(md, known) == []


def test_tdr7_times_multiple_stem_accepted_when_quote_spells_times() -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    quote_times = "DealBeta closed at 10.5 times EBITDA on LTM earnings"
    row_times = (
        f"| TXN-1 | DealBeta | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
        f"10.5x | LTM | news | tier2_open | {press.source_id} | para 1 | {quote_times} |\n"
    )
    md = _handoff(_source_row(press), _tdr7_table(row_times))
    assert web_handoff_issues(md, known) == []

    row_mult_sign = row_times.replace("| 10.5x |", "| 10.5× |")
    md_sign = _handoff(_source_row(press), _tdr7_table(row_mult_sign))
    assert web_handoff_issues(md_sign, known) == []


def test_tdr7_trust_tier_spoofing_and_missing_rejected() -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    primary, _ = named["primary"]
    quote = "representing 10.5x EV/EBITDA on LTM earnings"

    # Claims tier1_primary on tier2_open press page
    spoof = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
        f"10.5x | LTM | news | tier1_primary | {press.source_id} | para 1 | {quote} |\n"
    )
    issues = web_handoff_issues(_handoff(_source_row(press), _tdr7_table(spoof)), known)
    assert any("TDR.7" in i and "tier2_open" in i for i in issues), issues

    # Omits trust_tier column while citing tier2_open page
    no_col = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
        f"10.5x | LTM | news | {press.source_id} | para 1 | {quote} |\n"
    )
    issues_no_col = web_handoff_issues(
        _handoff(_source_row(press), _tdr7_table(no_col, include_tier=False)), known
    )
    assert any("TDR.7" in i and "tier2_open" in i for i in issues_no_col), issues_no_col

    # Leaves trust_tier blank
    blank = spoof.replace("| tier1_primary |", "|  |")
    issues_blank = web_handoff_issues(_handoff(_source_row(press), _tdr7_table(blank)), known)
    assert any("TDR.7" in i and "tier2_open" in i for i in issues_blank), issues_blank

    # Invalid trust_tier value
    invalid_tier = spoof.replace("| tier1_primary |", "| tier3_rumor |")
    issues_bad = web_handoff_issues(_handoff(_source_row(press), _tdr7_table(invalid_tier)), known)
    assert any("TDR.7" in i and "tier3_rumor" in i for i in issues_bad), issues_bad

    # Mixed tier1_primary + tier2_open pages cannot claim tier1_primary (weakest-link rule)
    mixed = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
        f"10.5x | LTM | news | tier1_primary | {primary.source_id}; {press.source_id} | p.1 | "
        f"{quote} |\n"
    )
    sources = _source_row(primary) + "\n" + _source_row(press)
    issues_mixed = web_handoff_issues(_handoff(sources, _tdr7_table(mixed)), known)
    assert any("TDR.7" in i and "tier2_open" in i for i in issues_mixed), issues_mixed


@pytest.mark.parametrize("cite_mode", ["id", "url", "tdr2"])
def test_tdr7_later_event_rejected_via_id_url_or_tdr2(cite_mode: str) -> None:
    known, named = _known_pages()
    later, _ = named["later"]
    quote = (
        "agreed to be acquired by LateBuyer on 2025-09-01 for USD 2,400 million at 12.0x EV/EBITDA"
    )
    prefix = ""
    if cite_mode == "id":
        cite = later.source_id
    elif cite_mode == "url":
        cite = later.url
    else:
        cite = "E7"
        prefix = (
            "### TDR.2 Evidence\n| evidence_id | claim | source |\n|---|---|---|\n"
            f"| E7 | Precedent deal | {later.source_id} |\n\n"
        )
    row = (
        f"| TXN-2 | LateTargetCo | LateBuyer | 2025-09-01 | USD 2,400 million | EV/EBITDA | "
        f"12.0x | LTM | news | tier2_open | {cite} | para 1 | {quote} |\n"
    )
    md = _handoff(_source_row(later, "; Later event"), prefix + _tdr7_table(row))
    issues = web_handoff_issues(md, known)
    assert any("TDR.7" in i and "after the cutoff" in i for i in issues), issues


def test_tdr7_explicit_gap_multiple_accepted_and_fabricated_rejected() -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    gap_quote = (
        "PrivateCo was sold by SponsorX on 2025-03-15; financial terms and "
        "valuation multiple were not disclosed"
    )
    gap_row = (
        f"| TXN-3 | PrivateCo | SponsorX | 2025-03-15 | Not disclosed: terms private | EV/EBITDA | "
        f"Not supplied: valuation undisclosed | LTM | news | tier2_open | {press.source_id} | "
        f"para 2 | {gap_quote} |\n"
    )
    assert web_handoff_issues(_handoff(_source_row(press), _tdr7_table(gap_row)), known) == []

    # Fabricated "0x" and wrong "14.2x" rejected; wrong deal_ev also rejected
    deal_quote = "representing 10.5x EV/EBITDA on LTM earnings"
    for bad_mult in ("0x", "14.2x"):
        bad_row = (
            f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
            f"{bad_mult} | LTM | news | tier2_open | {press.source_id} | para 1 | {deal_quote} |\n"
        )
        issues = web_handoff_issues(_handoff(_source_row(press), _tdr7_table(bad_row)), known)
        assert any("TDR.7" in i and bad_mult in i for i in issues), (bad_mult, issues)

    bad_ev_row = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | EUR 9,999 million | EV/EBITDA | "
        f"10.5x | LTM | news | tier2_open | {press.source_id} | para 1 | {deal_quote} |\n"
    )
    ev_issues = web_handoff_issues(_handoff(_source_row(press), _tdr7_table(bad_ev_row)), known)
    assert any("TDR.7" in i and "deal_ev" in i and "9,999" in i for i in ev_issues), ev_issues


def test_tdr7_unfetched_url_respects_hosted_search_flag() -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    unfetched = "https://www.ft.com/content/unfetched-deal"
    row = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
        f"Not supplied: unverified | LTM | news | tier2_open | E9 | {unfetched} | |\n"
    )
    md = _handoff(_source_row(press), _tdr7_table(row))
    issues_local = web_handoff_issues(md, known, hosted_search=False)
    assert any("not fetched" in i for i in issues_local), issues_local
    issues_hosted = web_handoff_issues(md, known, hosted_search=True)
    assert not any("not fetched" in i for i in issues_hosted), issues_hosted


def test_tdr7_placeholder_none_row_and_header_separator_ignored() -> None:
    known, named = _known_pages()
    primary, _ = named["primary"]
    tdr2 = (
        "### TDR.2 Gaps\n| evidence_id | claim | source |\n|---|---|---|\n"
        "| G-MNA | Searched press/SEC; no precedent M&A found | Not supplied |\n\n"
    )
    none_row = (
        "| none | none | none | Not supplied | Not supplied | EV/EBITDA | "
        "Not supplied: no precedent M&A found | Searched news and filings | none | "
        "Not supplied | G-MNA | none | Not supplied |\n"
    )
    md = _handoff(_source_row(primary), tdr2 + _tdr7_table(none_row))
    assert web_handoff_issues(md, known) == []


def test_tdr7_heading_nesting_tag_and_reset_boundaries() -> None:
    known, named = _known_pages()
    later, _ = named["later"]
    # Subheading #### under ### TDR.7 stays in TDR.7, then ### Next resets scope.
    body = (
        "### Precedent M&A (TDR-7)\n"
        "#### European Deals\n"
        "| txn_id | deal | source | quote |\n|---|---|---|---|\n"
        f"| TXN-1 | LateTargetCo | {later.source_id} | LateTargetCo agreed |\n\n"
        "### Next Section\n"
        "| item | detail | source |\n|---|---|---|\n"
        f"| note | unrelated row | {later.source_id} |\n"
    )
    md = _handoff(_source_row(later, "; Later event"), body)
    issues = web_handoff_issues(md, known)
    assert any('TDR.7 row "TXN-1"' in i and "after the cutoff" in i for i in issues), issues
    assert not any('TDR.7 row "note"' in i for i in issues), issues

    # <!-- table-id: cpdr.TDR.7 --> tag also identifies TDR.7 rows
    tagged = (
        "### Precedent transactions\n"
        "<!-- table-id: cpdr.TDR.7 -->\n"
        "| deal_key | target | source | quote |\n|---|---|---|---|\n"
        f"| TXN-9 | LateTargetCo | {later.source_id} | LateTargetCo agreed |\n"
    )
    md_tag = _handoff(_source_row(later, "; Later event"), tagged)
    issues_tag = web_handoff_issues(md_tag, known)
    assert any('TDR.7 row "TXN-9"' in i and "after the cutoff" in i for i in issues_tag), issues_tag


@pytest.mark.parametrize("gap_tier", ["Not supplied", "Not disclosed: source omitted"])
def test_tdr7_trust_tier_gap_value_rejected_when_page_cited(gap_tier: str) -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    quote = "representing 10.5x EV/EBITDA on LTM earnings"
    row = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
        f"10.5x | LTM | news | {gap_tier} | {press.source_id} | para 1 | {quote} |\n"
    )
    issues = web_handoff_issues(_handoff(_source_row(press), _tdr7_table(row)), known)
    assert any("TDR.7" in i and "trust_tier" in i for i in issues), issues


def test_tdr7_scope_respects_fences_comments_table_ids_and_piped_headings() -> None:
    known, named = _known_pages()
    primary, _ = named["primary"]
    later, _ = named["later"]
    sources = _source_row(primary) + "\n" + _source_row(later, "; Later event")

    # (a) Fenced blocks (``` / ~~~ / ```` containing ```) do not open scope or add tdr7 rows
    fenced_body = (
        "### Precedent notes\n"
        "```markdown\n"
        "### TDR.7 Decoy\n"
        "| txn_id | target | source | quote |\n|---|---|---|---|\n"
        f"| TXN-F1 | LateTargetCo | {later.source_id} | LateTargetCo agreed |\n"
        "```\n\n"
        "~~~\n"
        "<!-- table-id: cpdr.TDR.7 -->\n"
        "| deal_key | target | source | quote |\n|---|---|---|---|\n"
        f"| TXN-F2 | LateTargetCo | {later.source_id} | LateTargetCo agreed |\n"
        "~~~\n\n"
        "````markdown\n"
        "```\n"
        "### TDR.7 Nested Decoy\n"
        f"| TXN-F3 | LateTargetCo | {later.source_id} | LateTargetCo agreed |\n"
        "````\n"
    )
    doc_fenced = weblookup._Handoff.read(_handoff(sources, fenced_body), known)
    assert doc_fenced.tdr7_rows == set()
    fenced_issues = web_handoff_issues(_handoff(sources, fenced_body), known)
    assert not any("TDR.7 row" in i for i in fenced_issues), fenced_issues

    # (b) Non-TDR.7 table-id clears TDR.7 scope under ### TDR.7
    tdr6_under_tdr7 = (
        "### TDR.7 Precedent M&A\n"
        "<!-- table-id: cpdr.TDR.6 -->\n"
        "| peer_id.operand | amount | unit | currency | period_end | "
        "evidence_id | locator | quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        f"| peerco.cash | 412 | millions | USD | 2025-03-31 | {primary.source_id} | p.4 | "
        "Cash and cash equivalents were USD 412 million as of March 31, 2025 |\n"
    )
    doc_retagged = weblookup._Handoff.read(_handoff(sources, tdr6_under_tdr7), known)
    assert doc_retagged.tdr7_rows == set()
    assert web_handoff_issues(_handoff(sources, tdr6_under_tdr7), known) == []

    # (c) Multi-line and single-line non-table-id HTML comments do not open scope or add rows
    commented = (
        "### Notes\n"
        "<!--\n"
        "### TDR.7 Commented\n"
        "| txn_id | target | source | quote |\n|---|---|---|---|\n"
        f"| TXN-C1 | LateTargetCo | {later.source_id} | LateTargetCo agreed |\n"
        "-->\n"
        "<!-- ### TDR.7 Inline Comment -->\n"
        "| item | detail | source |\n|---|---|---|\n"
        f"| note | ok | {later.source_id} |\n"
    )
    doc_comment = weblookup._Handoff.read(_handoff(sources, commented), known)
    assert doc_comment.tdr7_rows == set()
    comment_issues = web_handoff_issues(_handoff(sources, commented), known)
    assert not any("TDR.7 row" in i for i in comment_issues), comment_issues

    # (d) Heading containing '|' opens TDR.7 scope and resets header instead of acting as table row
    piped_heading = (
        "### TDR.7 | Precedent M&A\n"
        "| deal_key | target | source | quote |\n|---|---|---|---|\n"
        f"| TXN-H1 | LateTargetCo | {later.source_id} | LateTargetCo agreed |\n\n"
        "### Next | Summary\n"
        "| item | detail | source |\n|---|---|---|\n"
        f"| note | ok | {later.source_id} |\n"
    )
    piped_issues = web_handoff_issues(_handoff(sources, piped_heading), known)
    assert any('TDR.7 row "TXN-H1"' in i and "after the cutoff" in i for i in piped_issues), (
        piped_issues
    )
    assert not any('TDR.7 row "note"' in i for i in piped_issues), piped_issues


def test_tdr7_row_with_tdr6_like_txn_id_not_checked_as_tdr6() -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    later, _ = named["later"]
    quote = "representing 10.5x EV/EBITDA on LTM earnings"
    valid_row = (
        f"| target.ev_ebitda | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | "
        f"EV/EBITDA | 10.5x | LTM | news | tier2_open | {press.source_id} | para 1 | {quote} |\n"
    )
    assert web_handoff_issues(_handoff(_source_row(press), _tdr7_table(valid_row)), known) == []

    bad_row = (
        f"| target.ev_ebitda | LateTargetCo | LateBuyer | 2025-09-01 | USD 2,400 million | "
        f"EV/EBITDA | 14.2x | LTM | news | tier2_open | {later.source_id} | para 1 | "
        "agreed to be acquired by LateBuyer on 2025-09-01 for USD 2,400 million at "
        "12.0x EV/EBITDA |\n"
    )
    issues = web_handoff_issues(
        _handoff(_source_row(later, "; Later event"), _tdr7_table(bad_row)), known
    )
    assert any('TDR.7 row "target.ev_ebitda"' in i for i in issues), issues
    assert not any('TDR.6 row "target.ev_ebitda"' in i for i in issues), issues


def test_tdr7_table_id_regex_linear_time() -> None:
    adversarial = "<!-- table-id: " + "TDR.7 " * 30_000
    t0 = time.perf_counter()
    assert weblookup._TDR7_TABLE_ID.search(adversarial) is None
    assert weblookup._ANY_TABLE_ID.search(adversarial) is None
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.05, f"Regex took {elapsed:.3f}s"
    assert weblookup._TDR7_TABLE_ID.search("  <!-- table-id: cpdr.TDR.7 -->  ") is not None
    assert weblookup._TDR7_TABLE_ID.search("<!-- table-id: cpdr.TDR.6 -->") is None
    assert weblookup._ANY_TABLE_ID.search("<!-- table-id: cpdr.TDR.6 -->") is not None


def test_tdr7_multiple_stem_requires_multiple_unit_and_digits() -> None:
    assert not weblookup._figure_in_quote("multiple_value", "10.5x", "TargetCo had 10.5% margin")
    assert not weblookup._figure_in_quote(
        "multiple_value", "10.5x", "TargetCo paid USD 10.5 million"
    )
    assert not weblookup._figure_in_quote("multiple_value", "x", "TargetCo plans an exit")
    assert weblookup._figure_in_quote("multiple_value", "10.5x", "DealBeta closed at 10.5 times")
    assert weblookup._figure_in_quote("multiple_value", "10.5x", "DealBeta closed at 10.5 turns")
    assert weblookup._figure_in_quote("multiple_value", "10.5x", "DealBeta closed at 10.5× EBITDA")

    custom_text = "TargetCo had 10.5% margin and paid USD 10.5 million before an exit."
    custom, _ = _retained(PRESS_URL, custom_text, trust_tier=TRUST_TIER_OPEN)
    known = KnownPages({custom.source_id: (custom, custom_text)}, [custom])
    for val, quote in (
        ("10.5x", "TargetCo had 10.5% margin"),
        ("10.5x", "TargetCo paid USD 10.5 million"),
        ("x", "before an exit"),
    ):
        row = (
            f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
            f"{val} | LTM | news | tier2_open | {custom.source_id} | para 1 | {quote} |\n"
        )
        issues = web_handoff_issues(_handoff(_source_row(custom), _tdr7_table(row)), known)
        assert any("TDR.7" in i and "multiple_value" in i for i in issues), (val, quote, issues)


# 3. Prompt & private-issuer wiring -------------------------------------------------------------


def _prepare_with(
    tmp_path: Path,
    *,
    case_kind: str,
    pathway: str,
    peer_source: str,
    modules: tuple[str, ...] | None = None,
) -> dict[str, str]:
    ctx_data = json.loads((ROOT / "cases/cpdr-context-cutoff/context.json").read_text())
    ctx_data["run"].update(pathway=pathway, case_kind=case_kind, as_of="2025-03-31", cutoff="")
    ctx_data["identity"].update(issuer_name="Northbridge Group", issuer_id="nbg")
    ctx_data["valuation"].update(peer_source=peer_source, peers=[])
    ctx_path = tmp_path / "context.json"
    ctx_path.write_text(json.dumps(ctx_data))

    issuer = tmp_path / "issuer"
    issuer.mkdir(parents=True, exist_ok=True)
    (issuer / "annual.txt").write_text("Revenue was 100 million.")

    prepared = cpos_launch.prepare(
        ctx_path,
        issuer,
        tmp_path / "out",
        config="sol-medium",
        cap="10" if pathway == "credit_screening" else "20",
        modules=modules,
    )
    return {
        m: (tmp_path / "out" / spec.path).read_text()
        for m, spec in prepared.plan.instructions.items()
    }


def test_public_run_cpdr_and_cp1c_prompts(tmp_path: Path) -> None:
    texts = _prepare_with(
        tmp_path,
        case_kind="public",
        pathway="relative_value",
        peer_source="cp_dr_public",
    )
    cpdr_head = texts["CP-DR"].partition(cpos_launch.METHOD_MARK)[0]
    for operand in (
        "revenue",
        "ebitda",
        "debt",
        "interest",
        "ffo",
        "cash",
        "market_cap",
        "enterprise_value",
        "ev_ebitda",
    ):
        assert f"`{operand}`" in cpdr_head, operand
    assert "TDR.7" in cpdr_head
    assert cpos_launch.CPDR_PRIVATE_PEERS_BLOCK not in cpdr_head

    cp1c_head = texts["CP-1C"].partition(cpos_launch.METHOD_MARK)[0]
    assert "TDR.7" in cp1c_head
    assert "TDR.4" in cp1c_head and "TDR.6" in cp1c_head


def test_private_run_with_cp1c_injects_private_peers_block(tmp_path: Path) -> None:
    texts = _prepare_with(
        tmp_path,
        case_kind="private",
        pathway="credit_snapshot",
        peer_source="cp_dr_public",
    )
    cpdr_head = texts["CP-DR"].partition(cpos_launch.METHOD_MARK)[0]
    assert cpos_launch.PEER_PACK_BLOCK in cpdr_head
    assert cpos_launch.CPDR_PRIVATE_PEERS_BLOCK in cpdr_head
    assert "TDR.6" in cpdr_head  # DepthTracker require_peers condition holds
    assert "write_research_plan" in cpdr_head
    assert "when two-pass research is offered" in cpdr_head


@pytest.mark.parametrize(
    ("pathway", "peer_source"),
    [
        ("credit_screening", "cp_dr_public"),
        ("credit_snapshot", "none"),
    ],
)
def test_private_run_without_cp1c_or_peer_source_omits_peer_blocks(
    tmp_path: Path, pathway: str, peer_source: str
) -> None:
    texts = _prepare_with(
        tmp_path,
        case_kind="private",
        pathway=pathway,
        peer_source=peer_source,
    )
    cpdr_head = texts["CP-DR"].partition(cpos_launch.METHOD_MARK)[0]
    assert cpos_launch.PEER_PACK_BLOCK not in cpdr_head
    assert cpos_launch.CPDR_PRIVATE_PEERS_BLOCK not in cpdr_head


# 4. Confidence-review regressions (#10, #11, #14) -----------------------------------------------


def test_tdr7_table_id_prose_clears_scope_and_descriptive_heading_preserves_it() -> None:
    known, named = _known_pages()
    primary, _ = named["primary"]
    press, _ = named["press"]

    # md_poison: prose after <!-- table-id: cpdr.TDR.7 --> must clear scope; peer_id.operand never
    # treated as TDR.7.
    md_poison = _handoff(
        _source_row(primary),
        (
            "<!-- table-id: cpdr.TDR.7 -->\n"
            "No precedent transactions.\n\n"
            "| peer_id.operand | amount | unit | currency | period_end | "
            "evidence_id | locator | quote |\n"
            "|---|---|---|---|---|---|---|---|\n"
            f"| peerco.ebitda | 999 | millions | USD | 2025-03-31 | {primary.source_id} | "
            "p.4 | real ebitda 100 |\n"
        ),
    )
    poison_issues = web_handoff_issues(md_poison, known)
    assert any('TDR.6 row "peerco.ebitda"' in i and "999" in i for i in poison_issues), (
        poison_issues
    )

    # md_hdr: single descriptive heading after <!-- table-id: cpdr.TDR.7 --> keeps TDR.7 scope.
    md_hdr = _handoff(
        _source_row(press),
        (
            "<!-- table-id: cpdr.TDR.7 -->\n"
            "### Precedent M&A\n"
            "| deal_key | target | multiple_value | trust_tier | source | quote |\n"
            "|---|---|---|---|---|---|\n"
            f"| TXN-1 | TargetCo | 15.0x | tier2_open | {press.source_id} | "
            "TargetCo was acquired by BuyerCo on 2025-04-10 at an implied enterprise value of "
            "EUR 1,850 million, representing 10.5x EV/EBITDA |\n"
        ),
    )
    hdr_issues = web_handoff_issues(md_hdr, known)
    assert any('TDR.7 row "TXN-1"' in i and "15.0x" in i for i in hdr_issues), hdr_issues


def test_tdr7_none_placeholder_citing_tdr2_gap_with_web_id_accepted() -> None:
    known, named = _known_pages()
    primary, _ = named["primary"]
    pid = primary.source_id
    tdr2 = (
        "### TDR.2 Gaps\n| evidence_id | claim | source |\n|---|---|---|\n"
        f"| G-MNA | Searched {pid}; no precedent M&A found | {pid} |\n\n"
    )
    none_row = (
        "| none | none | none | Not supplied | Not supplied | EV/EBITDA | "
        "Not supplied: no precedent M&A found | Searched news and filings | none | "
        "Not supplied | G-MNA | none | Not supplied |\n"
    )
    md = _handoff(_source_row(primary), tdr2 + _tdr7_table(none_row))
    assert web_handoff_issues(md, known) == []


def test_tdr7_trust_tier_space_header_and_bounded_match_sentence_period() -> None:
    known, named = _known_pages()
    press, _ = named["press"]
    quote = "representing 10.5x EV/EBITDA on LTM earnings"
    header = (
        "### TDR.7 Precedent M&A\n"
        "| txn_id | target | acquirer | date | deal_ev | multiple_metric | multiple_value | "
        "basis_note | source_type | trust tier | evidence_id | locator | quote |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    )
    spoof = (
        f"| TXN-1 | TargetCo | BuyerCo | 2025-04-10 | Not supplied: EV omitted | EV/EBITDA | "
        f"10.5x | LTM | news | tier1_primary | {press.source_id} | para 1 | {quote} |\n"
    )
    issues = web_handoff_issues(_handoff(_source_row(press), header + spoof), known)
    assert any('claims trust_tier "tier1_primary"' in i and "tier2_open" in i for i in issues), (
        issues
    )
    valid_space_tier = spoof.replace("| tier1_primary |", "| tier2_open |")
    assert web_handoff_issues(_handoff(_source_row(press), header + valid_space_tier), known) == []

    assert weblookup._bounded_match("500", "Deal valued at 500.")
    assert weblookup._bounded_match("10.5", "sold at 10.5.")
    assert not weblookup._bounded_match("10.5", "sold at 10.50")
    assert not weblookup._bounded_match("10.5", "sold at 10.55")
    assert not weblookup._bounded_match("10.5", "sold at 210.5")


def test_tdr7_none_placeholder_with_real_figures_runs_full_checks() -> None:
    known, named = _known_pages()
    later, _ = named["later"]
    tdr2 = (
        "### TDR.2 Gaps\n| evidence_id | claim | source |\n|---|---|---|\n"
        f"| E7 | Deal details | {later.source_id} |\n\n"
    )
    spoofed_none = (
        "| none | LateTargetCo | LateBuyer | 2025-09-01 | USD 2,400 million | EV/EBITDA | "
        "12.0x | LTM | news | tier1_primary | E7 | para 1 | "
        "LateTargetCo agreed to be acquired by LateBuyer on 2025-09-01 for USD 2,400 million "
        "at 12.0x EV/EBITDA. |\n"
    )
    md = _handoff(_source_row(later, " (Later event)"), tdr2 + _tdr7_table(spoofed_none))
    issues = web_handoff_issues(md, known)
    assert issues
    assert any(later.source_id in i and "after the cutoff" in i for i in issues), issues
    assert any('claims trust_tier "tier1_primary"' in i and "tier2_open" in i for i in issues), (
        issues
    )
