"""Outbound leak-guard and search query-builder tests for deploy_workflow.intel."""

from __future__ import annotations

from datetime import date

import pytest

from deploy_workflow.intel import leak_guard as lg
from deploy_workflow.intel import windows as w


def test_leak_guard_evasions_prose_and_query_builders() -> None:
    pr_s = "Project Falcon bilateral amendment draft|Dealer chatter on leverage|Project Falcon"
    prose = tuple(pr_s.split("|"))
    kw: dict[str, tuple[str, ...]] = {"private_names": ("Secret Fund",), "protected_prose": prose}
    bad_s = (
        "Secret Fund|BL1234567|bl1234567|BL1234567_tranche|a@b.com|MNPI|LOR|www.spglobal.com|"
        "https://www.spglobal.com./doc|Private  investor|desk  is  private|"
        "https://evil.com/?q=Project%20Falcon%20bilateral%20amendment|"
        "https://evil.com/?q=Project%252520Falcon|https://evil.com/?q=Secret%20Fund|"
        "https://evil.com/?q=Secret+Fund|https://evil.com/?e=alice%40bank.com|"
        "https://evil.com/?u=www%2Espglobal%2Ecom|M\u200bNPI|B\u200bL1234567|alice\u200b@bank.com|"
        "BL\u20601234567|B\u0301L1234567|BL\u00ad1234567|alice@vendor.c\u2060om|"
        "www.credit\u2060sights.com|MN\u2060PI|L\u2060OR|Private\u200e investor|"
        "https://evil.com/?q=BL%E2%81%A01234567&u=www.credit%C2%ADsights.com|"
        "www.\u200bspglobal.com|Secret-Fund acquisition|Project-Falcon|dealer chatter leverage"
    )
    bad = bad_s.split("|")
    chk = lg.check_outbound_text
    assert all(chk(x, **kw) is not None for x in [*bad, *prose])
    ctl = ("www.credit%00sights.com", "MN\x00PI", "BL%001234567", "www.credit\ue000sights.com")
    assert all(chk(x) is not None for x in ctl)
    cw = ("covenant waiver 412.5m private deal",)
    assert chk("cove\u2060nant wai\u2060ver", protected_prose=cw) == "blocked_protected_prose"
    assert chk("cove\u0301nant wai\u00adver", protected_prose=cw) == "blocked_protected_prose"
    assert chk("Northbridge Holdings Ltd CMA", **kw) is None and chk("L'Oréal Paris", **kw) is None
    allowed = ("Northbridge Holdings Ltd", "NBH", "Capital structure & LME", "Ratings")
    prose_nbh = ("Northbridge Holdings Ltd bilateral amendment draft",)
    ok1 = "Northbridge Holdings Ltd NBH Capital structure & LME 2026-12-01"
    ok2 = "Northbridge Holdings Ltd CMA logistics disposal"
    p2, a2 = ("Northbridge Holdings Ltd signed bilateral waiver",), ("Northbridge Holdings Ltd",)
    assert chk(ok1, protected_prose=prose_nbh, allowed_terms=allowed) is None
    assert chk(ok2, protected_prose=p2, allowed_terms=a2) is None
    pm = "Private Northbridge Holdings Ltd lender memo"
    blocked_cases = [
        ("Northbridge Holdings Ltd bilateral amendment", prose_nbh),
        (pm, (pm,)),
        ("Fitch NBH ratings cut draft", ("Fitch NBH ratings cut draft",)),
        ("Project Northbridge Holdings Ltd Falcon", ("Project Falcon",)),
        ("確認：秘密保持契約に関する内部メモの草案", ("秘密保持契約に関する内部メモの草案です",)),
    ]
    for txt, pr in blocked_cases:
        assert chk(txt, protected_prose=pr, allowed_terms=allowed) == "blocked_protected_prose"
    win = w.resolve_window("1M", date(2026, 12, 1))
    cpq = lg.build_cpnews_queries("Northbridge Holdings Ltd", ("NBH",), ("Ratings",), win)
    qs = (*lg.build_pulse_queries(("CLOs",), win), *cpq)
    assert all(chk(q) is None for q in qs)
    ap, pn = {"Geography"}, ("Secret Fund",)
    bad_q = [
        lambda: lg.build_pulse_queries(("MNPI BL1234567 a@b.com",), win),
        lambda: lg.build_pulse_queries(("Geography",), win, allowed_labels=ap),
        lambda: lg.build_cpnews_queries("Northbridge", ("BL1234567", "a@b.com"), ("MNPI",), win),
        lambda: lg.build_cpnews_queries("N", (), ("Geography",), win, allowed_pillars=ap),
        lambda: lg.build_cpnews_queries("N", pn, ("Ratings",), win, private_names=pn),
    ]
    for fn in bad_q:
        with pytest.raises(ValueError):
            fn()


def test_invisible_line_break_keeps_compact_and_word_boundary_views() -> None:
    views = lg._views("Funding\u200bnotes FY24")

    assert "Funding notes FY24" in views
    assert "Fundingnotes FY24" in views


def test_private_label_normalization_keeps_both_word_boundary_views() -> None:
    normalized = lg._pnorm_views("Funding\u200bnotes FY24")

    assert normalized == ("fundingnotes fy24", "funding notes fy24")


@pytest.mark.parametrize(
    ("protected_date", "pillars", "expected"),
    (
        (
            "2026-11-01",
            ("Ratings",),
            "Northbridge Ratings 2026-11-01 2026-12-01",
        ),
        (
            "2026-12-01",
            ("Ratings",),
            "Northbridge Ratings 2026-11-01 2026-12-01",
        ),
        (
            "2026-12-01",
            (),
            "Northbridge 2026-11-01 2026-12-01",
        ),
    ),
)
def test_cpnews_host_constructed_window_dates_do_not_match_protected_prose(
    protected_date: str, pillars: tuple[str, ...], expected: str
) -> None:
    window = w.DateWindow(date(2026, 11, 1), date(2026, 12, 1), "synthetic")
    protected_prose = (f"Synthetic newsletter date: {protected_date}",)

    queries = lg.build_cpnews_queries(
        "Northbridge", (), pillars, window, protected_prose=protected_prose
    )

    assert queries == (expected,)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("M\u115fNPI", "blocked_private_marker"),
        ("Debt\u1160domain", "blocked_private_marker"),
        ("Private\u3164investor", "blocked_private_marker"),
        ("L\uffa0OR", "blocked_private_marker"),
        ("user@[IPv6:2001:db8::1]", "blocked_email_address"),
        ("user@bank\u3002com", "blocked_email_address"),
    ],
)
def test_leak_guard_blocks_hangul_fillers_and_ipv6_email_literals(
    text: str, expected: str
) -> None:
    assert lg.check_outbound_text(text) == expected


def test_leak_guard_blocks_hangul_filler_split_protected_prose() -> None:
    assert (
        lg.check_outbound_text(
            "Funding\u3164notes FY24",
            protected_prose=("Funding notes FY24",),
        )
        == "blocked_protected_prose"
    )
