"""Tests for 11-hostname vendor email parsers, 27-category LFI map, and EX-1 controls."""

from __future__ import annotations

import base64
import hashlib
import json
from email.message import EmailMessage

import pytest

from deploy_workflow.intel import email_parsers as ep
from deploy_workflow.intel import fusion, sanitize


def _eml(fa: str, subj: str, body: str, *, dn: str = "", mid: str = "<m1@v>") -> bytes:
    frm = f'"{dn}" <{fa}>' if dn else fa
    m = f"Message-ID: {mid}\r\n" if mid else ""
    h = f"From: {frm}\r\nSubject: {subj}\r\nDate: Tue, 01 Dec 2026 12:00:00 +0000\r\n{m}"
    return f"{h}Content-Type: text/plain; charset=utf-8\r\n\r\n{body}".encode()


def _env(eml: bytes, folder: str = "Inbox") -> bytes:
    return (
        f'{{"schema":"import_envelope/1","exporter_version":"1","mailbox_folder":'
        f'{json.dumps(folder)},"exported_at_utc":"2026-12-01T12:05:00Z",'
        f'"raw_eml_b64":"{base64.b64encode(eml).decode()}"}}'
    ).encode()


def _p(
    dom: str, subj: str, body: str, dn: str = "", *, perm: bool = True
) -> tuple[ep.ParsedVendorStory, ...]:
    raw = _env(_eml(f"a@{dom}", subj, body, dn=dn))
    return ep.parse_vendor_envelope(raw, expected_domain=dom, shared_excerpt_permitted=perm)


def test_metadata_canonical_url_and_all_27_lfi_categories() -> None:
    assert len(ep.VENDOR_FAMILY_BY_DOMAIN) == 11
    assert len(ep.MARKETS) == 8 and len(ep.LFI_CATEGORY_MAP) == 27
    for dom in ep.VENDOR_FAMILY_BY_DOMAIN:
        assert ep.canonical_vendor_url(dom.upper()) == f"vendor-email://{dom}"
    with pytest.raises(ValueError, match="Unknown vendor domain"):
        ep.canonical_vendor_url("unknown.example")
    ll, hy, clo = "Leveraged Loans", "High Yield Bonds", "CLOs"
    pc, pi, dl = "Private Credit", "Primary Issuance", "Distressed & LME"
    exp_lfi: dict[str, tuple[tuple[str, ...], str]] = {
        "New Issue": ((pi, ll), "primary_issuance"),
        "Priced": ((pi, ll), "primary_issuance"),
        "Repricing": ((pi, ll), "primary_issuance"),
        "Secondary": ((ll,), "commentary"),
        "Free To Trade": ((ll, pi), "primary_issuance"),
        "Ratings": ((ll, hy), "rating_action"),
        "Pipeline": ((pi, ll), "primary_issuance"),
        "M&A": ((ll, hy), "m_and_a"),
        "Special Situations": ((dl,), "default_lme"),
        "Earnings": ((ll,), "earnings"),
        "Earnings Call": ((ll,), "earnings"),
        "Market Commentary": ((ll,), "commentary"),
        "Insight": ((ll,), "commentary"),
        "Funds": ((ll,), "commentary"),
        "People": ((ll,), "commentary"),
        "Company News": ((ll,), "commentary"),
        "CLO": ((clo, pi), "primary_issuance"),
        "CLO Weekly": ((clo,), "commentary"),
        "LL Data Snapshot": ((ll,), "commentary"),
        "HY Data Snapshot": ((hy,), "commentary"),
        "HY/LL Week Ahead": ((hy, ll), "commentary"),
        "SS Weekly": ((dl,), "default_lme"),
        "SS Week Ahead": ((dl,), "default_lme"),
        "Private Credit Weekly": ((pc,), "commentary"),
        "Daily Insights": ((ll,), "commentary"),
        "Bankruptcy": ((dl,), "default_lme"),
        "Preview": ((pi, ll), "primary_issuance"),
    }
    assert len(exp_lfi) == 27 and set(ep.LFI_CATEGORY_MAP) == set(exp_lfi)
    for cat, (mkts, ecat) in exp_lfi.items():
        b = f"[{cat}] N\nBorrower: N\nCommitment Deadline: 15 Dec 2026\n"
        s = _p("creditsightsmail.com", "LFI", b, "LFI")[0]
        assert s.publisher_family == "creditsights" and s.markets == mkts
        assert s.event_category == ecat and s.issuer_hints == ("N",)
        assert s.calendar_dates == (("2026-12-15", "Commitment Deadline"),)
    sub = _p("creditsightsmail.com", "[Bankruptcy] A", "Deadline: 2026-12-15T17:00:00Z", "LFI")[0]
    assert sub.event_category == "default_lme" and sub.markets == (dl,)
    assert sub.calendar_dates == (("2026-12-15", "Deadline"),)


def test_all_11_hostnames_and_vendor_specific_parsers() -> None:
    ms_j = "Rating Action: Moody's upgrades Northbridge Holdings's CFR to Ba3; outlook stable"
    ms_b = "HIDDEN BODY PROSE\nhttps://www.moodys.com/doc?id=7"
    fs_b = (
        "Macro\nUK · Macro · 01 Dec 2026 · Fitch · Commentary\nRates.\n\n"
        "HY\nDE · Credit · 01 Dec 2026 · Fitch · Rating\nDowngrade."
    )
    bb_b = (
        "LOANS IN MARKET\nNorthbridge EUR 500m TLB (Deadline: 12 Dec 2026)\n"
        "BONDS IN MARKET\nSouthbank USD 300m senior notes"
    )
    rb_b = "€ Corps: Tighter 2 bps.\nHybrids: Subordinated bid.\n£ Fins: Senior steady."
    mg_b = "CLO +15 bps BL1234567.\nBid / Ask / Size\n98.50 / 99.00 | 10mm\nAXE: Secret grid"
    ub_b = "Market KPIs: +20 bps.\nBid / Ask: 99.00/99.50\nRating Actions: Up.\nPrimary: Launch."
    bn_b = (
        "NBH\n01 Dec 2026 14·30 GMT\nLoan #Loans #Primary\n\nMacro\n01 Dec 2026 16:05 GMT\n#Rates"
    )
    gs_b = "1. First Observation\nLeveraged loan inflows rose.\n2. Second\nM&A pipeline builds."
    cs, cr = "creditsightsmail.com", "Covenant Review"
    cases = (
        (cs, "creditsights", cr, f"{cr}: NBH", "Waiver", "covenant"),
        (cs, "creditsights", "CreditSights", "Digest", "R: NBH\nBixby 5x\nN: Acme", "commentary"),
        ("spglobal.com", "sp_global", "", "Research Update: NBH", "Note.", "commentary"),
        ("moodys.com", "moodys", "", ms_j, ms_b, "rating_action"),
        ("fitchsolutions.com", "fitch", "", "Weekly Alert", fs_b, "commentary"),
        (
            "fitchratings.com",
            "fitch",
            "",
            "Roundup",
            "Fitch Affirms NBH Ltd at B+\n\nN.",
            "rating_action",
        ),
        ("bloomberg.net", "bloomberg", "", "EU LEVFIN PIPELINE", bb_b, "primary_issuance"),
        ("rbccm.com", "rbc", "", "Morning Wrap", rb_b, "commentary"),
        ("morganstanley.com", "morgan_stanley", "", "EU SPG Weekly", mg_b, "commentary"),
        ("ubs.com", "ubs", "", "EMEA Leveraged Credit | Morning", ub_b, "commentary"),
        ("bnpparibas.com", "bnp_paribas", "", "Credit 360", bn_b, "primary_issuance"),
        ("mail.marquee.gs.com", "goldman_sachs", "", "GS Weekend", gs_b, "commentary"),
    )
    for dom, fam, dn, subj, body, exp_ecat in cases:
        stories = _p(dom, subj, body, dn)
        assert stories and stories[0].publisher_family == fam and stories[0].sender_domain == dom
        assert stories[0].event_category == exp_ecat and len(stories[0].summary) <= 300
        assert all(s.event_category in fusion.CATEGORY_MULTIPLIER for s in stories)
        assert all(set(s.markets) <= set(ep.MARKETS) and s.markets for s in stories)
        assert all(s.summary == "" for s in _p(dom, subj, body, dn, perm=False))
    bb_s = _p("bloomberg.net", "EU LEVFIN PIPELINE", bb_b)
    assert len(bb_s) == 2 and bb_s[0].issuer_hints == ("Northbridge",)
    assert bb_s[0].calendar_dates == (("2026-12-12", "Deadline"),)
    assert bb_s[1].title == "Southbank USD 300m senior notes"
    assert bb_s[1].markets == ("High Yield Bonds", "Primary Issuance")
    moody = _p("moodys.com", ms_j, ms_b, perm=False)[0]
    assert moody.issuer_hints == ("Northbridge Holdings",) and moody.summary == ""
    assert "HIDDEN" not in moody.title and (moody.display_only_url or "").endswith("doc?id=7")
    ms_spg = _p("morganstanley.com", "EU SPG Weekly", mg_b)[0]
    assert ms_spg.markets == ("CLOs",) and ms_spg.issuer_hints == ("BL1234567",)
    assert not any(x in ms_spg.summary for x in ("98.50", "AXE:", "Bid / Ask"))
    lp_b = "Global Lender Call: 08 Dec 2026\nCommitment Deadline: 14 Dec 2026"
    exp_d = (("2026-12-08", "Global Lender Call"), ("2026-12-14", "Commitment Deadline"))
    assert _p("morganstanley.com", "Loan Primary", lp_b)[0].calendar_dates == exp_d
    ubs_s = _p("ubs.com", "EMEA Leveraged Credit | The Morning Bullet", ub_b)
    assert [u.event_category for u in ubs_s] == ["commentary", "rating_action", "primary_issuance"]
    assert all("99.00/99.50" not in u.summary for u in ubs_s)
    bnp_s = _p("bnpparibas.com", "Credit 360", bn_b)
    assert [b.published_at_utc for b in bnp_s] == ["2026-12-01T14:30:00Z", "2026-12-01T16:05:00Z"]
    assert bnp_s[0].markets == ("Leveraged Loans", "Primary Issuance")
    assert bnp_s[1].markets == ("Rates & Macro",)
    ig, hy_ig = ("Investment Grade",), ("High Yield Bonds", "Investment Grade")
    assert [r.markets for r in _p("rbccm.com", "Wrap", rb_b)] == [ig, hy_ig, ig]


def test_sp_composite_key_shared_portal_linkless_replay_and_no_mid_collision() -> None:
    u = "https://www.spglobal.com/doc?docId=42"
    sp_b = (
        "Issuer: Northbridge Ltd\nRating Type: Issuer Credit Rating\nAction: Upgraded to BB-\n"
        "Published: 2026-12-01T10:00:00Z\nSummary: FCF.\nIssuer: Northbridge Ltd\n"
        f"Rating Type: Senior Secured\nAction: Affirmed B+\nPublished: 2026-12-01T10:00:00Z\n{u}"
    )
    sp_s = _p("spglobal.com", "Ratings Alert", sp_b, perm=False)
    assert len(sp_s) == 2 and sp_s[0].summary == "" == sp_s[1].summary
    assert sp_s[0].display_only_url == u == sp_s[1].display_only_url
    assert sp_s[0].item_key != sp_s[1].item_key
    raw_idx = b"northbridge ltd\x002026-12-01T10:00:00Z\x00issuer credit rating\x00upgraded to bb-"
    assert sp_s[0].item_key.endswith(f":{hashlib.sha256(raw_idx).hexdigest()[:12]}")

    def _g(b: str) -> tuple[ep.ParsedVendorStory, ...]:
        return ep.parse_vendor_envelope(_env(_eml("a@mail.marquee.gs.com", "GS", b, mid="")))

    gs_b = "1. First item\nAlpha note.\n2. Second item\nBeta note."
    gs_lf, gs_cr = _g(gs_b), _g(gs_b.replace("\n", "\r\n"))
    assert len(gs_lf) == 2 and gs_lf[0].display_only_url is None
    assert gs_lf[0].item_key != gs_lf[1].item_key
    assert [x.item_key for x in gs_lf] == [x.item_key for x in gs_cr]
    assert _g("1. First\nDiff.")[0].item_key != gs_lf[0].item_key
    assert _p("spglobal.com", "Research Update", "A" * 450, perm=False)[0].summary == ""
    assert len(_p("spglobal.com", "Research Update", "A" * 450, perm=True)[0].summary) == 300
    sp, ru = "spglobal.com", "Research Update: A"
    sp_ml = (
        "Note\nIssuer: Acme Corp\nRating Type: ICR\nAction: Downgraded to B-\n"
        "Published: 2026-12-01T10:00:00Z\nSummary: Tight."
    )
    sp_a = _p(sp, "S&P Alert: Acme Corp", sp_ml)[0]
    assert sp_a.event_category == "rating_action" and sp_a.issuer_hints == ("Acme Corp",)
    assert _p(sp, ru, "Summary: Recovery.")[0].event_category == "commentary"
    assert _p(sp, ru, "Sector: Auto\nDate: 2026-12-01")[0].event_category == "commentary"
    bh = (
        "<p>NBH Alert</p><p>01 Dec 2026 14·30 GMT</p><p>Loan #Loans #Primary</p>"
        "<p>Macro Card</p><p>01 Dec 2026 16:05 GMT</p><p>Rates note #Rates</p>"
    )
    bh_raw = _env(_eml("a@bnpparibas.com", "Credit 360", bh).replace(b"text/plain", b"text/html"))
    bh_s = ep.parse_vendor_envelope(bh_raw, shared_excerpt_permitted=True)
    assert len(bh_s) == 2 and bh_s[0].event_category == "primary_issuance"
    assert bh_s[0].markets == ("Leveraged Loans", "Primary Issuance")
    assert bh_s[1].title == "Macro Card" and bh_s[1].markets == ("Rates & Macro",)
    fp_b = "R: Boeing\nHealthy demand before closing.\nN: Acme\nBig disclosure; overwhelmed filmed."
    lh = ("Leveraged Loans", "High Yield Bonds")
    fp_s = _p("creditsightsmail.com", "Digest", fp_b, "CreditSights")
    assert len(fp_s) == 2 and fp_s[0].markets == lh == fp_s[1].markets
    assert fp_s[1].event_category == "commentary"
    fr_1 = _p("fitchratings.com", "Fitch Downgrades Acme Corp to B-", "Leverage rose.")[0]
    assert fr_1.event_category == "rating_action" and fr_1.issuer_hints == ("Acme Corp",)


def test_ex1_seven_negative_controls_and_loreal_positive() -> None:
    assert "L'Oréal" in _p("spglobal.com", "Research Update", "L'Oréal lore margin.")[0].summary
    nested = (
        b"From: a@spglobal.com\r\nSubject: N\r\nDate: Tue, 01 Dec 2026 12:00:00 +0000\r\n"
        b"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=m\r\n\r\n--m\r\n"
        b"Content-Type: message/rfc822\r\n\r\nSubject: i\r\n\r\nx\r\n--m--\r\n"
    )

    def _sp(b: str) -> bytes:
        return _env(_eml("a@spglobal.com", "U", b))

    neg: tuple[tuple[bytes, str | None, str], ...] = (
        (_sp("Secret MNPI"), None, "QUARANTINE_PRIVATE_MARKER"),
        (_sp("On Debtdomain"), None, "QUARANTINE_PRIVATE_MARKER"),
        (_sp("LOR notice"), None, "QUARANTINE_PRIVATE_MARKER"),
        (_sp("-----Original Message-----\nFrom: x@e.com"), None, "QUARANTINE_INLINE_FORWARD"),
        (_env(nested), None, "QUARANTINE_NESTED_RFC822"),
        (_eml("a@spglobal.com", "U", "Bare"), None, "REJECT_UNATTESTED"),
        (sanitize.OLE2_MAGIC + b"ole", None, "REJECT_BINARY_MSG"),
        (_sp("Cross"), "moodys.com", "QUARANTINE_DOMAIN_MISMATCH"),
        (b"{}" + b" " * sanitize.IMPORT_MAX_BODY, None, "REJECT_OVERSIZE_ENVELOPE"),
        (_sp("X" * (sanitize.MAX_RAW_EML_BYTES + 1)), None, "REJECT_OVERSIZE_EML"),
    )
    for raw, exp_dom, code in neg:
        with pytest.raises(sanitize.QuarantineError) as exc:
            ep.parse_vendor_envelope(raw, expected_domain=exp_dom)
        assert exc.value.reason_code == code and str(exc.value) == code
    bad = sanitize.SanitizedEmail("x.example", "I", "<m>", "", "S", "s", "", (), 0)
    with pytest.raises(ValueError, match="Unknown vendor domain"):
        ep.parse_vendor_email(bad)


def test_bloomberg_daily_prose_about_deals_in_market_stays_commentary() -> None:
    body = (
        "European leveraged finance: several deals in market as investors assess funding "
        "conditions."
    )
    stories = _p(
        "bloomberg.net",
        "EU LEVFIN DAILY",
        body,
    )
    assert len(stories) == 1
    assert stories[0].title == "EU LEVFIN DAILY"
    assert stories[0].event_category == "commentary"
    assert stories[0].issuer_hints == ()


def test_bloomberg_pipeline_preserves_hyphenated_issuer_name() -> None:
    stories = _p(
        "bloomberg.net",
        "EU LEVFIN PIPELINE",
        "LOANS IN MARKET\nRolls-Royce EUR 500m TLB\n",
    )
    assert len(stories) == 1
    assert stories[0].event_category == "primary_issuance"
    assert stories[0].issuer_hints == ("Rolls-Royce",)


def test_bloomberg_pipeline_uses_listing_headlines_without_the_intro() -> None:
    stories = _p(
        "bloomberg.net",
        "EU LEVFIN PIPELINE",
        "The desk will send further commentary after the close.\n\n"
        "LOANS IN MARKET\nRolls-Royce EUR 500m TLB\n"
        "BONDS IN MARKET\nNorthbridge USD 300m notes",
        perm=False,
    )
    assert [(story.title, story.summary) for story in stories] == [
        ("Rolls-Royce EUR 500m TLB", ""),
        ("Northbridge USD 300m notes", ""),
    ]


@pytest.mark.parametrize("as_html", [False, True], ids=["plain", "html"])
def test_bloomberg_pipeline_does_not_lend_links_to_linkless_deals(as_html: bool) -> None:
    loan = "Northbridge EUR 500m TLB"
    bond = "Southbank USD 300m senior notes"
    outlook_url = "https://www.bloomberg.com/news/articles/levfin-outlook"
    bond_url = "https://www.bloomberg.com/news/articles/southbank"
    body = (
        "LOANS IN MARKET\n"
        f"{loan}\n"
        f"The desk expects a lighter calendar. {outlook_url}\n"
        "BONDS IN MARKET:\n"
        f"{bond} {bond_url}?utm_source=mail"
    )
    mime = b"text/plain"
    if as_html:
        body = (
            f"<p>LOANS IN MARKET</p><p>{loan}</p>"
            f'<p><a href="{outlook_url}">The desk expects a lighter calendar.</a></p>'
            f'<p>BONDS IN MARKET:</p><p><a href="{bond_url}?utm_source=mail">Southbank</a>'
            " USD 300m senior notes</p>"
        )
        mime = b"text/html"
    raw = _env(_eml("a@bloomberg.net", "EU LEVFIN PIPELINE", body).replace(b"text/plain", mime, 1))
    stories = ep.parse_vendor_envelope(raw, shared_excerpt_permitted=True)
    assert [(story.title, story.display_only_url, story.summary) for story in stories] == [
        (loan, None, loan),
        (bond, bond_url, bond),
    ]


@pytest.mark.parametrize("heading", ["", "LOANS IN MARKET\n"])
def test_bloomberg_subject_story_only_links_its_own_body(heading: str) -> None:
    url = "https://www.bloomberg.com/news/articles/levfin-outlook"
    stories = _p(
        "bloomberg.net", "EU LEVFIN DAILY", f"{heading}The desk expects a lighter calendar. {url}"
    )
    assert [(story.title, story.display_only_url) for story in stories] == [
        ("EU LEVFIN DAILY", None if heading else url)
    ]


def test_bloomberg_repeated_deal_text_keeps_each_rows_link() -> None:
    title = "Northbridge EUR 500m TLB"
    url = "https://www.bloomberg.com/news/articles/northbridge"
    stories = _p("bloomberg.net", "Pipeline", f"LOANS IN MARKET\n{title}\n{title} {url}")
    assert [(story.title, story.display_only_url) for story in stories] == [
        (title, None),
        (title, url),
    ]


def test_bloomberg_equivalent_html_alternative_can_supply_the_row_link() -> None:
    loan = "Northbridge EUR 500m TLB"
    other = "Eastbank GBP 100m TLB"
    url = "https://www.bloomberg.com/news/articles/northbridge"
    msg = EmailMessage()
    msg["From"] = "a@bloomberg.net"
    msg["Subject"] = "Pipeline"
    msg.set_content(f"LOANS IN MARKET\n{loan}\n{other}")
    msg.add_alternative(
        f'<p>LOANS IN MARKET</p><p><a href="{url}">{loan}</a></p><p>{other}</p>',
        subtype="html",
    )
    stories = ep.parse_vendor_envelope(_env(msg.as_bytes()))
    assert [(story.title, story.display_only_url) for story in stories] == [
        (loan, url),
        (other, None),
    ]


@pytest.mark.parametrize("permitted", [False, True])
def test_bloomberg_pipeline_requires_complete_rows_in_each_section(permitted: bool) -> None:
    stories = _p(
        "bloomberg.net",
        "EU LEVFIN PIPELINE",
        "LOANS IN MARKET\n"
        "Northbridge EUR 500m TLB\n"
        "The desk will publish commentary later.\n"
        "BONDS IN MARKET:\n"
        "A\n"
        "The desk expects EUR 500m senior notes\n"
        "Eastbank GBP 100m TLB\n"
        "Southbank USD 300m senior notes",
        perm=permitted,
    )
    assert [(story.title, story.markets) for story in stories] == [
        ("Northbridge EUR 500m TLB", ("Leveraged Loans", "Primary Issuance")),
        ("Southbank USD 300m senior notes", ("High Yield Bonds", "Primary Issuance")),
    ]
    assert [story.calendar_dates for story in stories] == [(), ()]
    assert [story.summary for story in stories] == (
        ["Northbridge EUR 500m TLB", "Southbank USD 300m senior notes"] if permitted else ["", ""]
    )


@pytest.mark.parametrize("permitted", [False, True])
def test_bloomberg_pipeline_accepts_only_a_complete_labelled_date(permitted: bool) -> None:
    loan = "Northbridge EUR 500m TLB (Deadline: 12 Dec 2026)"
    bond = "Southbank USD 300.5m SENIOR NOTES (Pricing Date: Dec 14, 2026)"
    stories = _p(
        "bloomberg.net",
        "EU LEVFIN PIPELINE",
        "LOANS IN MARKET\n"
        "Northbridge EUR 500m TLB (Deadline: 12 Dec 2026 tentative)\n"
        "Northbridge EUR 500m TLB (Deadline: 31 Nov 2026)\n"
        f"{loan}\n"
        "bonds in market :\n"
        "Southbank USD 300m notes are expected\n"
        "Southbank USD 300m notes (Market view: 2026-12-14)\n"
        f"{bond}",
        perm=permitted,
    )
    assert [(story.title, story.markets, story.calendar_dates) for story in stories] == [
        (loan, ("Leveraged Loans", "Primary Issuance"), (("2026-12-12", "Deadline"),)),
        (bond, ("High Yield Bonds", "Primary Issuance"), (("2026-12-14", "Pricing Date"),)),
    ]
    assert [story.summary for story in stories] == ([loan, bond] if permitted else ["", ""])


def test_sp_research_update_fields_do_not_turn_narrative_into_rating_card() -> None:
    stories = _p(
        "spglobal.com",
        "Research Update",
        "Issuer: Northbridge Ltd\nRating Type: ICR\nAction: Affirmed B+\n"
        "Published: 2026-12-01T10:00:00Z\nSummary: The issuer outlook remains stable.",
    )
    assert len(stories) == 1
    assert stories[0].title == "Research Update"
    assert stories[0].event_category == "commentary"
    assert stories[0].issuer_hints == ()


def test_sp_ratings_alert_keeps_published_time_before_call_to_action() -> None:
    stories = _p(
        "spglobal.com",
        "Ratings Alert",
        "Issuer: Northbridge Ltd\nRating Type: Issuer Credit Rating\n"
        "Action: Affirmed B+\nPublished: 2026-12-01T10:00:00Z\n"
        "Read the full research update for additional detail.",
    )
    assert len(stories) == 1
    assert stories[0].event_category == "rating_action"
    assert stories[0].published_at_utc == "2026-12-01T10:00:00Z"
    assert stories[0].item_key == "urn:credit-os:email:9b5a8269f2bad327:3d95fec14bc7"
    assert stories[0].issuer_hints == ("Northbridge Ltd",)


def test_morgan_stanley_keeps_two_labelled_dates_on_one_line() -> None:
    body = "Global Lender Call: 08 Dec 2026, Commitment Deadline: 14 Dec 2026"
    stories = _p("morganstanley.com", "Loan Primary", body)
    assert stories[0].calendar_dates == (
        ("2026-12-08", "Global Lender Call"),
        ("2026-12-14", "Commitment Deadline"),
    )


def test_bnp_markets_360_preserves_dated_card_headlines() -> None:
    body = (
        "NBH Alert\n01 Dec 2026 14·30 GMT\nLoan #Loans #Primary\n"
        "Macro Card\n01 Dec 2026 16:05 GMT\nRates note #Rates"
    )
    stories = _p("bnpparibas.com", "Markets 360", body, perm=False)
    assert [(story.title, story.published_at_utc) for story in stories] == [
        ("NBH Alert", "2026-12-01T14:30:00Z"),
        ("Macro Card", "2026-12-01T16:05:00Z"),
    ]
    assert all(story.summary == "" for story in stories)


@pytest.mark.parametrize(
    ("domain", "subject", "body", "display_name", "headlines"),
    [
        (
            "creditsightsmail.com",
            "Covenant Review",
            "- {prose}\n\n- {recovery}",
            "",
            ["Covenant Review"],
        ),
        (
            "creditsightsmail.com",
            "Digest",
            "{prose}\nR: NBH\n{recovery}\nN: Acme",
            "",
            ["R: NBH", "N: Acme"],
        ),
        (
            "mail.marquee.gs.com",
            "Weekend Reading",
            "{prose}\n1. First\n{recovery}\n2. Second",
            "",
            ["1. First", "2. Second"],
        ),
        (
            "creditsightsmail.com",
            "LFI",
            "[Insight]\n{prose}\nInsight: {recovery}",
            "LFI",
            ["LFI"],
        ),
        (
            "creditsightsmail.com",
            "LFI",
            "[New Issue] {prose}\nBorrower: NBH Ltd\n{recovery}",
            "LFI",
            ["New Issue: NBH Ltd"],
        ),
        (
            "creditsightsmail.com",
            "LFI",
            "[New Issue]\nBorrower: {prose}\n{recovery}",
            "LFI",
            ["LFI"],
        ),
        (
            "fitchsolutions.com",
            "Weekly Alert",
            "UK · Macro · 01 Dec 2026 · Fitch · Commentary\n{prose}\n{recovery}",
            "",
            ["Weekly Alert"],
        ),
        (
            "fitchsolutions.com",
            "Weekly Alert",
            "{prose}\nUK · Macro · 01 Dec 2026 · Fitch · Commentary\n{recovery}",
            "",
            ["Weekly Alert"],
        ),
        (
            "fitchratings.com",
            "Roundup",
            "Affirms the recovery forecast at the low end of the range.",
            "",
            ["Roundup"],
        ),
    ],
)
def test_vendor_headline_admission_uses_identifying_structure(
    domain: str, subject: str, body: str, display_name: str, headlines: list[str]
) -> None:
    prose = "The syndicate now expects EUR 500m of senior notes at 325 bps."
    recovery = "The desk forecasts downside recovery of 47 percent."
    bodies = body.format(prose=prose, recovery=recovery)
    stories = _p(domain, subject, bodies, display_name, perm=False)
    assert [(story.title, story.summary) for story in stories] == [
        (title, "") for title in headlines
    ]


def test_fitch_solutions_requires_a_five_field_row_and_valid_date() -> None:
    body = (
        "UK · Macro · 31 Nov 2026 · Fitch · Commentary\n"
        "UK · Macro · 01 Dec 2026 · Fitch · Commentary · Extra\n"
        "UK · Macro · commentary on 01 Dec 2026 · Fitch · Commentary\n"
        "UK · Macro · 02 Dec 2026 · Fitch · Commentary\n"
        "The desk forecasts downside recovery of 47 percent."
    )
    (story,) = _p("fitchsolutions.com", "Weekly Alert", body)
    assert (story.title, story.published_at_utc) == ("Weekly Alert", "2026-12-02T00:00:00Z")


def test_fitch_roundup_keeps_actual_headline_and_continuation() -> None:
    headline = "Fitch Affirms NBH Ltd at B+"
    continuation = "The desk forecasts downside recovery of 47 percent."
    stories = _p(
        "fitchratings.com", "Roundup", f"Commentary follows.\n\n{headline}\n\n{continuation}"
    )
    assert [(s.title, s.summary, s.issuer_hints, s.event_category) for s in stories] == [
        (headline, f"{headline} {continuation}", ("NBH Ltd",), "rating_action")
    ]


@pytest.mark.parametrize(
    ("domain", "subject", "body", "title"),
    [
        (
            "rbccm.com",
            "Morning Wrap",
            (
                "Hybrids\nMarket coverage. https://www.rbccm.com/news/outlook\n"
                "EUR Corps: Tighter 2 bps."
            ),
            "EUR Corps",
        ),
        (
            "fitchratings.com",
            "Roundup",
            (
                "Commentary. https://www.fitchratings.com/research/outlook\n\n"
                "Fitch Affirms NBH Ltd at B+"
            ),
            "Fitch Affirms NBH Ltd at B+",
        ),
        (
            "mail.marquee.gs.com",
            "Weekend Reading",
            "Market overview. https://marquee.gs.com/news/outlook\n1. First item",
            "1. First item",
        ),
    ],
)
def test_vendor_filtering_does_not_move_commentary_links_to_surviving_cards(
    domain: str, subject: str, body: str, title: str
) -> None:
    stories = _p(domain, subject, body, perm=False)
    assert [(s.title, s.display_only_url) for s in stories] == [(title, None)]


def test_vendor_filtering_keeps_a_link_on_its_recognized_row() -> None:
    commentary = "https://www.rbccm.com/news/outlook"
    article = "https://www.rbccm.com/news/eur-corps"
    body = (
        f"Hybrids\nMarket coverage. {commentary}\n"
        f"EUR Corps: Tighter 2 bps. {article}\nRates: Steady."
    )
    stories = _p("rbccm.com", "Morning Wrap", body, perm=False)
    assert [(s.title, s.display_only_url) for s in stories] == [
        ("EUR Corps", article),
        ("Rates", None),
    ]


def test_sp_rating_key_and_title_ignore_unlabelled_continuations() -> None:
    body = (
        "Issuer: Northbridge Ltd\nThe syndicate now expects EUR 500m of senior notes at 325 bps.\n"
        "Rating Type: Issuer Credit Rating\nAction: Affirmed B+\n"
        "The desk forecasts downside recovery of 47 percent.\n"
        "Published: 2026-12-01T10:00:00Z"
    )
    expected_title = "Northbridge Ltd: Affirmed B+"
    expected_key = "urn:credit-os:email:9b5a8269f2bad327:3d95fec14bc7"
    (story,) = _p("spglobal.com", "Ratings Alert", body, perm=False)
    assert (story.title, story.item_key, story.summary) == (expected_title, expected_key, "")
    (excerpt,) = _p("spglobal.com", "Ratings Alert", body)
    assert "325 bps" in excerpt.summary and "47 percent" in excerpt.summary
