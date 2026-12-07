"""Tests for 11-hostname vendor email parsers, 27-category LFI map, and EX-1 controls."""

from __future__ import annotations

import base64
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
        s = _p("creditsightsmail.com", f"[{cat}] N", b, "LFI")[0]
        assert s.publisher_family == "creditsights" and s.markets == mkts
        assert s.event_category == ecat and s.issuer_hints == ()
        assert s.calendar_dates == ()
    sub = _p("creditsightsmail.com", "[Bankruptcy] A", "Deadline: 2026-12-15T17:00:00Z", "LFI")[0]
    assert sub.event_category == "default_lme" and sub.markets == (dl,)
    assert sub.calendar_dates == ()
    unknown = _p("creditsightsmail.com", "[İnsight] A", "", "LFI")[0]
    assert (unknown.title, unknown.markets, unknown.event_category) == (
        "[İnsight] A",
        (ll,),
        "commentary",
    )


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
            "commentary",
        ),
        ("bloomberg.net", "bloomberg", "", "EU LEVFIN PIPELINE", bb_b, "primary_issuance"),
        ("rbccm.com", "rbc", "", "Morning Wrap", rb_b, "commentary"),
        ("morganstanley.com", "morgan_stanley", "", "EU SPG Weekly", mg_b, "commentary"),
        ("ubs.com", "ubs", "", "EMEA Leveraged Credit | Morning", ub_b, "commentary"),
        ("bnpparibas.com", "bnp_paribas", "", "Credit 360", bn_b, "commentary"),
        ("mail.marquee.gs.com", "goldman_sachs", "", "GS Weekend", gs_b, "commentary"),
    )
    for dom, fam, dn, subj, body, exp_ecat in cases:
        stories = _p(dom, subj, body, dn)
        assert stories and stories[0].publisher_family == fam and stories[0].sender_domain == dom
        assert stories[0].event_category == exp_ecat and len(stories[0].summary) <= 300
        assert all(s.event_category in fusion.CATEGORY_MULTIPLIER for s in stories)
        assert all(set(s.markets) <= set(ep.MARKETS) and s.markets for s in stories)
        without_permission = _p(dom, subj, body, dn, perm=False)
        assert all(s.summary == "" for s in without_permission)
        if dom != "bloomberg.net":
            assert [(s.title, s.summary, s.published_at_utc) for s in stories] == [
                (subj, "", "2026-12-01T12:00:00Z")
            ]
            assert without_permission == stories
    bb_s = _p("bloomberg.net", "EU LEVFIN PIPELINE", bb_b)
    assert len(bb_s) == 2 and bb_s[0].issuer_hints == ("Northbridge",)
    assert bb_s[0].calendar_dates == (("2026-12-12", "Deadline"),)
    assert bb_s[1].title == "Southbank USD 300m senior notes"
    assert bb_s[1].markets == ("High Yield Bonds", "Primary Issuance")
    moody = _p("moodys.com", ms_j, ms_b, perm=False)[0]
    assert moody.issuer_hints == ("Northbridge Holdings",) and moody.summary == ""
    assert "HIDDEN" not in moody.title and (moody.display_only_url or "").endswith("doc?id=7")
    ms_spg = _p("morganstanley.com", "EU SPG Weekly BL7654321", mg_b)[0]
    assert ms_spg.markets == ("CLOs",) and ms_spg.issuer_hints == ("BL7654321",)
    assert ms_spg.summary == ""
    assert _p("rbccm.com", "Wrap", rb_b)[0].markets == ("Investment Grade",)


def test_subject_card_keeps_a_sole_portal_link_and_replay_key() -> None:
    url = "https://www.spglobal.com/doc?docId=42"
    body = (
        "Issuer: Northbridge Ltd\nRating Type: Issuer Credit Rating\nAction: Upgraded to BB-\n"
        "Published: 2026-12-01T10:00:00Z\nSummary: FCF.\nIssuer: Northbridge Ltd\n"
        f"Rating Type: Senior Secured\nAction: Affirmed B+\nPublished: 2026-12-01T10:00:00Z\n{url}"
    )
    (story,) = _p("spglobal.com", "Ratings Alert", body, perm=False)
    assert (story.title, story.summary, story.display_only_url) == ("Ratings Alert", "", url)
    assert story.item_key == "urn:credit-os:email:9b5a8269f2bad327:0"

    def _g(b: str) -> ep.ParsedVendorStory:
        (card,) = ep.parse_vendor_envelope(_env(_eml("a@mail.marquee.gs.com", "GS", b, mid="")))
        return card

    gs_body = "1. First item\nAlpha note.\n2. Second item\nBeta note."
    gs_lf, gs_crlf = _g(gs_body), _g(gs_body.replace("\n", "\r\n"))
    assert (gs_lf.title, gs_lf.summary, gs_lf.display_only_url) == ("GS", "", None)
    assert gs_lf.item_key == gs_crlf.item_key
    assert _g("1. First\nDiff.").item_key != gs_lf.item_key


def test_rating_subject_metadata_survives_without_body_fields() -> None:
    fr_1 = _p("fitchratings.com", "Fitch Downgrades Acme Corp to B-", "Leverage rose.")[0]
    assert fr_1.event_category == "rating_action" and fr_1.issuer_hints == ("Acme Corp",)


def test_ex1_seven_negative_controls_and_loreal_positive() -> None:
    subject = "Research Update: L'Oréal"
    assert _p("spglobal.com", subject, "L'Oréal lore margin.")[0].title == subject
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
        ("EU LEVFIN PIPELINE", None, ""),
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
        ("EU LEVFIN PIPELINE", ("Leveraged Loans", "Primary Issuance")),
    ]
    assert [story.calendar_dates for story in stories] == [(), (), ()]
    assert [story.summary for story in stories] == (
        ["Northbridge EUR 500m TLB", "Southbank USD 300m senior notes", ""]
        if permitted
        else ["", "", ""]
    )


@pytest.mark.parametrize("permitted", [False, True])
def test_bloomberg_pipeline_accepts_only_a_complete_labelled_date(permitted: bool) -> None:
    loan = "Northbridge EUR 500m TLB (Deadline: 12 Dec 2026)"
    bond = "Southbank USD 300.5m SENIOR NOTES (Pricing Date: Dec 14, 2026)"
    tentative = "Northbridge EUR 500m TLB (Deadline: 12 Dec 2026 tentative)"
    impossible = "Northbridge EUR 500m TLB (Deadline: 31 Nov 2026)"
    stories = _p(
        "bloomberg.net",
        "EU LEVFIN PIPELINE",
        "LOANS IN MARKET\n"
        f"{tentative}\n"
        f"{impossible}\n"
        f"{loan}\n"
        "bonds in market :\n"
        "Southbank USD 300m notes are expected\n"
        "Southbank USD 300m notes (Market view: 2026-12-14)\n"
        f"{bond}",
        perm=permitted,
    )
    assert [(story.title, story.markets, story.calendar_dates) for story in stories] == [
        (impossible, ("Leveraged Loans", "Primary Issuance"), ()),
        (loan, ("Leveraged Loans", "Primary Issuance"), (("2026-12-12", "Deadline"),)),
        (bond, ("High Yield Bonds", "Primary Issuance"), (("2026-12-14", "Pricing Date"),)),
        ("EU LEVFIN PIPELINE", ("Leveraged Loans", "Primary Issuance"), ()),
    ]
    assert [story.summary for story in stories] == (
        [impossible, loan, bond, ""] if permitted else [""] * 4
    )


BBG_LISTING_ROWS = (
    "Acme Holdings EUR 500m TLB (Commitment Deadline: 2026-12-10)",
    "AT&T Inc. USD 800m TLB",
    "Smith & Nephew USD 300m TLB",
    "3i Group GBP 250m TLB",
    "iHeartMedia USD 600m TLB",
    "Foo Corp USD 1,250m TLB",
    "Bar Corp USD 500M TLB",
    "Baz Corp EUR 400m senior secured notes",
)


def bloomberg_listing_envelope() -> bytes:
    acme, att, *loans, bond = BBG_LISTING_ROWS
    body = "\n".join(
        (
            "LOANS IN MARKET:",
            "",
            acme,
            f"{att} https://www.bloomberg.com/news/articles/att",
            "The desk expects a lighter calendar. https://www.bloomberg.com/news/articles/outlook",
            "Wrong Market EUR 500m senior notes",
            *loans,
            "BONDS IN MARKET:",
            "The desk expects EUR 500m senior notes",
            "Wrong Market EUR 500m TLB",
            bond,
        )
    )
    return _env(_eml("a@bloomberg.net", "EU LEVFIN PIPELINE", body, mid="<fixed-listing@v>"))


def test_bloomberg_mixed_listing_has_one_subject_card() -> None:
    stories = ep.parse_vendor_envelope(bloomberg_listing_envelope())
    assert [(s.title, s.issuer_hints, s.calendar_dates) for s in stories] == [
        (BBG_LISTING_ROWS[0], ("Acme Holdings",), (("2026-12-10", "Commitment Deadline"),)),
        ("EU LEVFIN PIPELINE", (), ()),
    ]
    assert [s.markets for s in stories] == [
        ("Leveraged Loans", "Primary Issuance"),
    ] * 2
    assert [(s.event_category, s.summary) for s in stories] == [("primary_issuance", "")] * 2
    assert [s.display_only_url for s in stories] == [None, None]


def test_bloomberg_listing_without_strict_rows_uses_the_subject() -> None:
    (story,) = _p("bloomberg.net", "Pipeline", "LOANS IN MARKET:\n\nAT&T   Inc. USD 800m TLB")
    assert (story.title, story.issuer_hints, story.calendar_dates) == ("Pipeline", (), ())
    assert story.item_key.endswith(":0")


def test_bloomberg_relative_date_adds_subject_but_invalid_date_keeps_strict_row() -> None:
    rows = (
        "Northbridge USD 300m TLB (Commitment Deadline: 2026-02-29)",
        "Northbridge USD 300m TLB (Commitment Deadline: Friday)",
    )
    body = "\n".join(("LOANS IN MARKET:", BBG_LISTING_ROWS[0], *rows))
    stories = _p("bloomberg.net", "Pipeline", body)
    assert [(s.title, s.issuer_hints, s.calendar_dates) for s in stories] == [
        (BBG_LISTING_ROWS[0], ("Acme Holdings",), (("2026-12-10", "Commitment Deadline"),)),
        (rows[0], ("Northbridge",), ()),
        ("Pipeline", (), ()),
    ]


def test_bloomberg_fallback_bounds_the_matched_issuer_after_earlier_currency_token() -> None:
    issuer = "AT&T EUR " + "Northbridge " * 14 + "Holdings"
    (story,) = _p("bloomberg.net", "Pipeline", f"LOANS IN MARKET:\n{issuer} USD 800m TLB")
    assert story.title == "Pipeline"


@pytest.mark.parametrize("permitted", [False, True])
@pytest.mark.parametrize("subject_header", [b"Subject: https://www.spglobal.com/\r\n", b""])
def test_sp_blank_sanitized_subject_uses_the_publisher_title(
    permitted: bool, subject_header: bytes
) -> None:
    eml = _eml("a@spglobal.com", "placeholder", "Distinctive body commentary.")
    raw = _env(eml.replace(b"Subject: placeholder\r\n", subject_header))
    (story,) = ep.parse_vendor_envelope(raw, shared_excerpt_permitted=permitted)
    assert (story.title, story.summary, story.calendar_dates, story.published_at_utc) == (
        "sp_global update",
        "",
        (),
        "2026-12-01T12:00:00Z",
    )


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


def test_sp_ratings_alert_uses_header_date_and_message_key() -> None:
    stories = _p(
        "spglobal.com",
        "Ratings Alert",
        "Issuer: Northbridge Ltd\nRating Type: Issuer Credit Rating\n"
        "Action: Affirmed B+\nPublished: 2026-12-01T10:00:00Z\n"
        "Read the full research update for additional detail.",
    )
    assert len(stories) == 1
    assert stories[0].event_category == "rating_action"
    assert stories[0].published_at_utc == "2026-12-01T12:00:00Z"
    assert stories[0].item_key == "urn:credit-os:email:9b5a8269f2bad327:0"
    assert stories[0].issuer_hints == ()


def test_morgan_stanley_ignores_body_calendar_dates() -> None:
    body = "Global Lender Call: 08 Dec 2026, Commitment Deadline: 14 Dec 2026"
    stories = _p("morganstanley.com", "Loan Primary", body)
    assert stories[0].calendar_dates == ()
    assert stories[0].event_category == "primary_issuance"


def test_bnp_markets_360_uses_subject_and_header_date() -> None:
    body = (
        "NBH Alert\n01 Dec 2026 14·30 GMT\nLoan #Loans #Primary\n"
        "Macro Card\n01 Dec 2026 16:05 GMT\nRates note #Rates"
    )
    stories = _p("bnpparibas.com", "Markets 360", body, perm=False)
    assert [(story.title, story.published_at_utc) for story in stories] == [
        ("Markets 360", "2026-12-01T12:00:00Z"),
    ]
    assert all(story.summary == "" for story in stories)


@pytest.mark.parametrize(
    ("domain", "subject", "body", "display_name"),
    [
        (
            "creditsightsmail.com",
            "Covenant Review",
            "- {prose}\n\n- {recovery}",
            "",
        ),
        (
            "creditsightsmail.com",
            "Digest",
            "{prose}\nR: NBH\n{recovery}\nN: Acme",
            "",
        ),
        (
            "mail.marquee.gs.com",
            "Weekend Reading",
            "{prose}\n1. First\n{recovery}\n2. Second",
            "",
        ),
        (
            "creditsightsmail.com",
            "LFI",
            "[Insight]\n{prose}\nInsight: {recovery}",
            "LFI",
        ),
        (
            "creditsightsmail.com",
            "LFI",
            "[New Issue] {prose}\nBorrower: NBH Ltd\n{recovery}",
            "LFI",
        ),
        (
            "creditsightsmail.com",
            "LFI",
            "[New Issue]\nBorrower: {prose}\n{recovery}",
            "LFI",
        ),
        (
            "fitchsolutions.com",
            "Weekly Alert",
            "UK · Macro · 01 Dec 2026 · Fitch · Commentary\n{prose}\n{recovery}",
            "",
        ),
        (
            "fitchsolutions.com",
            "Weekly Alert",
            "{prose}\nUK · Macro · 01 Dec 2026 · Fitch · Commentary\n{recovery}",
            "",
        ),
        (
            "fitchratings.com",
            "Roundup",
            "Affirms the recovery forecast at the low end of the range.",
            "",
        ),
    ],
)
def test_vendor_card_uses_subject_even_with_recognizable_body_rows(
    domain: str,
    subject: str,
    body: str,
    display_name: str,
) -> None:
    prose = "The syndicate now expects EUR 500m of senior notes at 325 bps."
    recovery = "The desk forecasts downside recovery of 47 percent."
    bodies = body.format(prose=prose, recovery=recovery)
    stories = _p(domain, subject, bodies, display_name, perm=False)
    assert [(story.title, story.summary) for story in stories] == [(subject, "")]


def test_fitch_solutions_does_not_use_a_body_row_date() -> None:
    body = (
        "UK · Macro · 31 Nov 2026 · Fitch · Commentary\n"
        "UK · Macro · 01 Dec 2026 · Fitch · Commentary · Extra\n"
        "UK · Macro · commentary on 01 Dec 2026 · Fitch · Commentary\n"
        "UK · Macro · 02 Dec 2026 · Fitch · Commentary\n"
        "The desk forecasts downside recovery of 47 percent."
    )
    (story,) = _p("fitchsolutions.com", "Weekly Alert", body)
    assert (story.title, story.published_at_utc) == ("Weekly Alert", "2026-12-01T12:00:00Z")


def test_fitch_roundup_uses_subject_without_body_rating_metadata() -> None:
    headline = "Fitch Affirms NBH Ltd at B+"
    continuation = "The desk forecasts downside recovery of 47 percent."
    stories = _p(
        "fitchratings.com", "Roundup", f"Commentary follows.\n\n{headline}\n\n{continuation}"
    )
    assert [(s.title, s.summary, s.issuer_hints, s.event_category) for s in stories] == [
        ("Roundup", "", (), "commentary")
    ]


@pytest.mark.parametrize(
    ("domain", "subject", "body", "url"),
    [
        (
            "rbccm.com",
            "Morning Wrap",
            (
                "Hybrids\nMarket coverage. https://www.rbccm.com/news/outlook\n"
                "EUR Corps: Tighter 2 bps."
            ),
            "https://www.rbccm.com/news/outlook",
        ),
        (
            "fitchratings.com",
            "Roundup",
            (
                "Commentary. https://www.fitchratings.com/research/outlook\n\n"
                "Fitch Affirms NBH Ltd at B+"
            ),
            "https://www.fitchratings.com/research/outlook",
        ),
        (
            "mail.marquee.gs.com",
            "Weekend Reading",
            "Market overview. https://marquee.gs.com/news/outlook\n1. First item",
            "https://marquee.gs.com/news/outlook",
        ),
    ],
)
def test_vendor_subject_card_keeps_the_sole_approved_url(
    domain: str, subject: str, body: str, url: str
) -> None:
    stories = _p(domain, subject, body, perm=False)
    assert [(s.title, s.display_only_url) for s in stories] == [(subject, url)]


def test_vendor_subject_card_omits_multiple_approved_urls() -> None:
    commentary = "https://www.rbccm.com/news/outlook"
    article = "https://www.rbccm.com/news/eur-corps"
    body = (
        f"Hybrids\nMarket coverage. {commentary}\n"
        f"EUR Corps: Tighter 2 bps. {article}\nRates: Steady."
    )
    stories = _p("rbccm.com", "Morning Wrap", body, perm=False)
    assert [(s.title, s.display_only_url) for s in stories] == [("Morning Wrap", None)]


def test_sp_subject_card_ignores_labelled_and_unlabelled_body_prose() -> None:
    body = (
        "Issuer: Northbridge Ltd\nThe syndicate now expects EUR 500m of senior notes at 325 bps.\n"
        "Rating Type: Issuer Credit Rating\nAction: Affirmed B+\n"
        "The desk forecasts downside recovery of 47 percent.\n"
        "Published: 2026-12-01T10:00:00Z"
    )
    expected_title = "Ratings Alert"
    expected_key = "urn:credit-os:email:9b5a8269f2bad327:0"
    (story,) = _p("spglobal.com", "Ratings Alert", body, perm=False)
    assert (story.title, story.item_key, story.summary) == (expected_title, expected_key, "")
    (excerpt,) = _p("spglobal.com", "Ratings Alert", body)
    assert excerpt == story
