"""Sanitizer, HTML parser, quarantine, and URL hygiene tests for deploy_workflow.intel."""

from __future__ import annotations

import base64
import json
import time

import pytest

from deploy_workflow.intel import sanitize as s


def _eml(
    fa: str = "a@spglobal.com", subj: str = "U", b: str = "NBH.", h: str = "", m: str = "p"
) -> bytes:
    d = "Date: Tue, 01 Dec 2026 12:00:00 +0000\r\nMessage-ID: <m@s>\r\n"
    hd = f"From: {fa}\r\nSubject: {subj}\r\n{d}{h}"
    if m == "p":
        return f"{hd}\r\n{b}".encode()
    bnd = "MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=x\r\n\r\n"
    if m == "nest":
        msg = "--x\r\nContent-Type: message/rfc822\r\n\r\nSubject: i\r\n\r\nx\r\n--x--\r\n"
        return f"{hd}{bnd}{msg}".encode()
    ct = "Content-Type: application/pdf\r\nContent-Disposition: attachment; filename=r.pdf"
    p2 = f"--x\r\n{ct}\r\n\r\n%P\r\n" if m == "att" else ""
    return f"{hd}{bnd}--x\r\nContent-Type: text/html\r\n\r\n{b}\r\n{p2}--x--\r\n".encode()


def _env(eml: bytes, folder: str = "S&P", exported_at: str = "2026-12-01T12:05:00Z") -> bytes:
    d = {"schema": "import_envelope/1", "exporter_version": "1", "exported_at_utc": exported_at}
    return json.dumps(
        {**d, "mailbox_folder": folder, "raw_eml_b64": base64.b64encode(eml).decode()}
    ).encode()


def test_sanitize_envelope_limits_quarantine_and_urls() -> None:
    big = "Real time alert set for Northbridge.\n[EXTERNAL CONTENT]\n" + ("A" * 98_000)
    hdr = "To: x@b.com\r\nReply-To: y@b.com\r\n"
    res = s.parse_import_envelope(_env(_eml(b=big, h=hdr)), expected_domain="spglobal.com")
    assert res.sender_domain == "spglobal.com" and len(res.summary) == 300
    assert "EXTERNAL" not in res.body_text and "x@b.com" not in res.body_text
    bad_cases = [
        (b"{}" + b" " * s.IMPORT_MAX_BODY, "REJECT_OVERSIZE_ENVELOPE"),
        (_env(_eml(b="X" * (s.MAX_RAW_EML_BYTES + 1))), "REJECT_OVERSIZE_EML"),
        (s.OLE2_MAGIC + b"abc", "REJECT_BINARY_MSG"),
        (_env(s.OLE2_MAGIC + b"abc"), "REJECT_BINARY_MSG"),
        (_eml(), "REJECT_UNATTESTED"),
        (b"not-json", "REJECT_MALFORMED_ENVELOPE"),
        (_env(_eml(), "SyndTrak"), "QUARANTINE_SYNDTRAK"),
        (_env(_eml(b="Secret MNPI")), "QUARANTINE_PRIVATE_MARKER"),
        (_env(_eml(b="Debtdomain")), "QUARANTINE_PRIVATE_MARKER"),
        (_env(_eml(b="LOR notice")), "QUARANTINE_PRIVATE_MARKER"),
        (_env(_eml(m="nest")), "QUARANTINE_NESTED_RFC822"),
        (_env(_eml(b="-----Original Message-----\nFrom: x@evil.com")), "QUARANTINE_INLINE_FORWARD"),
        (_env(_eml(h="Return-Path: <b@evil.com>\r\n")), "QUARANTINE_DOMAIN_MISMATCH"),
    ]
    for bad, code in bad_cases:
        with pytest.raises(s.QuarantineError) as exc:
            s.parse_import_envelope(bad)
        assert exc.value.reason_code == code and str(exc.value) == code
    with pytest.raises(s.QuarantineError) as mm:
        s.parse_import_envelope(_env(_eml()), expected_domain="moodys.com")
    assert mm.value.reason_code == "QUARANTINE_DOMAIN_MISMATCH"
    benign = s.parse_import_envelope(_env(_eml(b="<p>L'Oréal lore</p>", m="att")))
    assert benign.attachments_omitted == 1 and "L'Oréal" in benign.body_text
    ms_b = "-----Original Message-----\nFrom: b@morganstanley.com"
    ms_e = _env(_eml("a@morganstanley.com", "FW: Special Sits - NBH", ms_b))
    assert s.parse_import_envelope(ms_e).sender_domain == "morganstanley.com"
    loc = s.sanitize_eml_bytes(_eml("p@client.local"), run_local=True)
    assert loc.sender_domain == "client.local"
    sl = (
        "https://eur01.safelinks.protection.outlook.com/?url="
        "https%3A%2F%2Fwww.spglobal.com%2Fdoc%3FdocId%3D99%26utm_source%3Dx%26token%3Ds"
    )
    assert s.unwrap_and_validate_portal_url(sl) == "https://www.spglobal.com/doc?docId=99"
    bad_u_s = (
        "http://www.spglobal.com/d https://u@www.spglobal.com/d https://127.0.0.1/d "
        "https://[::1]/d https://evil.example/d"
    )
    assert all(s.unwrap_and_validate_portal_url(bu) is None for bu in bad_u_s.split())


def test_sanitize_header_spoofing_and_return_path() -> None:
    spoofs = [
        b"From: <a@spglobal.com> <b@evil.com>\r\n\r\nhi",
        b"From: a@spglobal.com; b@evil.com\r\n\r\nhi",
        b"From: Group: a@spglobal.com; b@evil.com\r\n\r\nhi",
        b"From: a@spglobal.com\r\nSender: <a@spglobal.com> <b@evil.com>\r\n\r\nhi",
        b"From: a@spglobal.com\r\nReturn-Path: <b@evil.com> <a@spglobal.com>\r\n\r\nhi",
        b"From: a@spglobal.com\r\nReturn-Path: b@evil.com <a@spglobal.com>\r\n\r\nhi",
        b'From: "attacker@spglobal.com"\r\n\r\nhi',
        b"From: =?utf-8?Q?a=40spglobal.com?=\r\n\r\nhi",
        b"From: a@spglobal.com\r\nReturn-Path: =?utf-8?Q?a=40spglobal.com?=\r\n\r\nhi",
        b"From: a@spglobal.com\r\nSender: b@moodys.com\r\n\r\nhi",
        b"From: =?utf-8?q?a=0Ab?= <a@spglobal.com>\r\n\r\nhi",
        b"From: a@spglobal.com\r\nSender: =?utf-8?q?a=0Db?= <a@spglobal.com>\r\n\r\nhi",
        b"From: a@spglobal.com\r\nReturn-Path: =?utf-8?q?a=0Ab?= <a@spglobal.com>\r\n\r\nhi",
        b"From: <@evil.com:a@spglobal.com>\r\n\r\nhi",
        b"From: a@spglobal.com, \r\n\r\nhi",
        b"From: , a@spglobal.com\r\n\r\nhi",
        b'From: "a\x00b" <a@spglobal.com>\r\n\r\nhi',
        "From: café@spglobal.com\r\n\r\nhi".encode(),
        b"From: a@spglobal.com\r\nReturn-Path: <a@spglobal.com>, <b@spglobal.com>\r\n\r\nhi",
        b"From: a@spglobal.com\r\nSender: <a@spglobal.com>, <b@spglobal.com>\r\n\r\nhi",
    ]
    for raw in spoofs:
        with pytest.raises(s.QuarantineError) as exc:
            s.sanitize_eml_bytes(raw)
        e = exc.value
        assert e.reason_code == "QUARANTINE_DOMAIN_MISMATCH"
        assert e.__cause__ is None and e.__context__ is None
    ok = s.sanitize_eml_bytes(
        b"From: S&P Global Inc. <a@spglobal.com>\r\nReturn-Path: <>\r\n\r\nClean"
    )
    assert ok.sender_domain == "spglobal.com"


def test_sanitize_mime_html_nested_charset_and_attachments() -> None:
    alt_mnpi = (
        b"From: a@spglobal.com\r\nSubject: Benign\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/alternative; boundary=alt\r\n\r\n"
        b"--alt\r\nContent-Type: text/plain\r\n\r\nView in browser.\r\n"
        b"--alt\r\nContent-Type: text/html\r\n\r\n<p>Confidential MNPI</p>"
        b"<a href='https://www.spglobal.com/doc?docId=42'>link</a>\r\n--alt--\r\n"
    )
    with pytest.raises(s.QuarantineError, match="QUARANTINE_PRIVATE_MARKER"):
        s.sanitize_eml_bytes(alt_mnpi)
    for mt in ("message/global", "message/news", "message/delivery-status", "text/rfc822-headers"):
        nested = (
            f"From: a@spglobal.com\r\nMIME-Version: 1.0\r\n"
            f"Content-Type: multipart/mixed; boundary=m\r\n\r\n"
            f"--m\r\nContent-Type: {mt}\r\n\r\nHidden\r\n--m--\r\n"
        ).encode()
        with pytest.raises(s.QuarantineError, match="QUARANTINE_NESTED_RFC822"):
            s.sanitize_eml_bytes(nested)
    html_eml = (
        b"From: a@spglobal.com\r\nMIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=x"
        b"\r\n\r\n--x\r\nContent-Type: text/html; charset=unknown-8bit\r\n\r\n"
        b'<p>Hello <a href="">empty</a> <a href="https://www.spglobal.com/doc?docId=7">ok</a></p>'
        b"\r\n--x\r\nContent-Type: application/octet-stream\r\n\r\nBIN\r\n--x--\r\n"
    )
    res = s.sanitize_eml_bytes(html_eml, mailbox_folder="S&P")
    assert res.attachments_omitted == 1 and "Hello" in res.body_text
    assert res.portal_urls == ("https://www.spglobal.com/doc?docId=7",)
    for cs in ("idna", "undefined", '"utf-8\x00x"'):
        cs_eml = f"From: a@spglobal.com\r\nContent-Type: text/plain; charset={cs}\r\n\r\nhi"
        assert "hi" in s.sanitize_eml_bytes(cs_eml.encode()).body_text
    scr_eml = (
        b"From: a@spglobal.com\r\nContent-Type: text/html\r\n\r\n<span>North</span>"
        b'<span>bridge</span><script></style><a href="https://www.spglobal.com/doc?docId=9">x</a>'
    )
    scr_res = s.sanitize_eml_bytes(scr_eml)
    assert scr_res.body_text == "Northbridge" and scr_res.portal_urls == ()


def test_sanitize_whitespace_html_priv_fwd_and_ms_special_sits() -> None:
    ht = b"From: a@spglobal.com\r\nContent-Type: text/html\r\n\r\n"
    priv_cases = [
        b"From: a@spglobal.com\r\n\r\nThis desk  is  private.",
        b"From: a@spglobal.com\r\n\r\nFor Private\ninvestor only.",
        ht + b"<p>desk&nbsp;is&nbsp;private</p>",
        ht + b'<p>Private<b title=">"> </b>investor</p>',
        "From: a@spglobal.com\r\n\r\nThis\u200bdesk\u200bis\u200bprivate.".encode(),
        "From: a@spglobal.com\r\nSubject: This\u200bdesk\u200bis\u200bprivate\r\n\r\nhi".encode(),
        b"From: a@spglobal.com\r\nSubject: =?utf-8?q?Private=E2=80=8Binvestor?=\r\n\r\nhi",
        "From: a@spglobal.com\r\n\r\nM\u200bNPI memo".encode(),
        ht + b"<p>M&#8203;NPI memo</p>",
        ht + b'<p>M<span title="5 > 3">N</span>PI leak</p>',
        ht + b'<p>M<span title="a>b">N</span>PI leak</p>',
        ht + b"<p>Debt<span data-x='>'>domain</span></p>",
        ht + b"<p>Debt<!-- x -->domain</p>",
    ]
    for raw in priv_cases:
        with pytest.raises(s.QuarantineError, match="QUARANTINE_PRIVATE_MARKER"):
            s.sanitize_eml_bytes(raw)
    ms, sp = b"From: a@morganstanley.com\r\nSubject: FW: ", b"From: a@spglobal.com\r\n"
    fwd_cases = [
        sp + b"Subject: Re: Fwd: X\r\n\r\n---------- Forwarded message ---------\n"
        b"From: B <b@evil.com>\nDate: Mon\n\nhi",
        sp + b"\r\nFrom: Bob <b@evil.com>\nTo: a@spglobal.com\nSent: Mon\n\nhi",
        sp + b"\r\nFrom: Ext\nSubject: Deal\n\nBody",
        sp + b"\r\nFrom: Ext\nReply-To: Ext\nDate: Mon\n\nBody",
        sp + b"Subject: =?utf-8?q?F=E2=80=8BW:_S?=\r\n\r\nhi",
        sp + "Subject: Re\u200bFW: S\r\n\r\nhi".encode(),
        sp + "\r\nFr\u200bom: Ext\nSubject: Deal\n\nBody".encode(),
        ms + b"Special Sits\r\n\r\nFrom:\nTo: a@morganstanley.com\nSubject: Deal",
        ms + b"Special Sits\r\n\r\nFrom: Alice\r\n <a@evil.com>\r\nSubject: Deal",
        ms + b"Special Sits\r\n\r\nFrom: a@morganstanley.com\nSender: b@evil.com\nSubject: Deal",
        ms + b"Info\r\n\r\n-----Original Message-----\nFrom: External Client\nSent: Mon\n\nhi",
        ms + b"Special Sits\r\n\r\n-----Original Message-----\n"
        b"From: External Client\nSent: Mon\n\n@morganstanley.com",
        ms + b"S\r\n\r\n-----Original Message-----\nFrom: b@morganstanley.com",
        ms + b"Special Sits\r\n\r\n-----Original Message-----\nFrom: b@evil.xn--p1ai",
    ]
    for raw in fwd_cases:
        with pytest.raises(s.QuarantineError, match="QUARANTINE_INLINE_FORWARD"):
            s.sanitize_eml_bytes(raw)


def test_sanitize_strips_contacts_urls_and_hardens_urls_and_exceptions() -> None:
    body = (
        "Alert: NBH NEWS\nNorthbridge priced EUR 500m TLB.\nSpreads moved +125 bps.\n"
        "Read https://eur01.safelinks.protection.outlook.com/?url="
        "https%3A%2F%2Fwww.spglobal.com%2Fdoc%3FdocId%3D5%26token%3Dsecret\n"
        "Tel: +44 20 7425 1234\nDirect: +1 (212) 555-0199\n"
        "Desk roster:\nJane Doe\n212-555-0199\n\nwww.evil.com/x\n"
        "Desk Roster: John Smith | john.smith@spglobal.com\nHello\u200bworld\n"
    )
    res = s.sanitize_eml_bytes(_eml(b=body))
    bad_ts = (
        "safelinks|token=secret|spglobal.com|www.evil.com|\u200b|7425|555-0199|Jane Doe|john.smith"
    )
    assert not any(x in res.body_text for x in bad_ts.split("|")) and "safelinks" not in res.summary
    assert "Jane Doe" not in res.summary and "Northbridge priced EUR 500m TLB." in res.body_text
    assert "Spreads moved +125 bps." in res.body_text and "Spreads moved +125 bps." in res.summary
    assert res.portal_urls == ("https://www.spglobal.com/doc?docId=5",)
    html_roster = (
        b"From: a@spglobal.com\r\nContent-Type: text/html\r\n\r\n"
        b"<p>Desk roster:</p><p>Alex Example</p><p>212-555-0199</p><p>Spreads moved +125 bps.</p>"
    )
    hr = s.sanitize_eml_bytes(html_roster)
    assert "Alex Example" not in hr.body_text and "212-555-0199" not in hr.body_text
    assert "Spreads moved +125 bps." in hr.body_text
    times = []
    for n in (128, 256, 512, 960):
        t0 = time.perf_counter()
        s.sanitize_eml_bytes(_eml(b=("a" * n) + " @ par"))
        times.append(time.perf_counter() - t0)
    assert times[3] < 0.05 and times[2] <= max(times[0] * 10, 0.005)


def test_sanitize_rfc2231_date_overflow_and_envelope_errors() -> None:
    ct = b"From: a@spglobal.com\r\nContent-Type: "
    rfc2231_cases = [
        ct + b"text/plain; charset*=idna''utf-8\r\n\r\nhi",
        ct + b"text/plain; charset*=undefined''utf-8\r\n\r\nhi",
        ct + b"text/plain; charset*=utf-8\x00x''utf-8\r\n\r\nhi",
        ct + b"text/plain; name*=idna''foo\r\n\r\nhi",
        ct + b"multipart/mixed; boundary*=undefined''bnd\r\n\r\n--bnd--\r\n",
        b"From: a@spglobal.com\r\nContent-Disposition: inline; filename*=idna''foo\r\n\r\nhi",
    ]
    for raw in rfc2231_cases:
        try:
            s.sanitize_eml_bytes(raw)
        except s.QuarantineError as exc:
            assert exc.__cause__ is None and exc.__context__ is None
    d_hdr = b"From: a@spglobal.com\r\nDate: Fri, 31 Dec 9999 23:59:59 -1200\r\n\r\nhi"
    d9999 = s.sanitize_eml_bytes(d_hdr)
    assert d9999.date_utc == "" and d9999.body_text == "hi"
    bad_us = (
        "https://www.spglobal.com:abc/doc|https://www.spglobal.com:99999/doc|"
        "https://www.spglobal.com:0/doc|https://www.spglobal.com:8443/doc|"
        "https://[not-ipv6/doc|https://www.spglobal.com/doc\x00x|"
        "https://www.spglobal.com/doc;jsessionid=1|https://www.spglobal.com/doc extra"
    )
    assert all(s.unwrap_and_validate_portal_url(u) is None for u in bad_us.split("|"))
    for bad_raw, exp_code in (
        (b'{"secret_field": invalid}', "REJECT_MALFORMED_ENVELOPE"),
        (_env(_eml(), exported_at="2026-12-01"), "REJECT_MALFORMED_ENVELOPE"),
    ):
        with pytest.raises(s.QuarantineError) as bad_e:
            s.parse_import_envelope(bad_raw)
        assert bad_e.value.reason_code == exp_code
        assert bad_e.value.__cause__ is None and bad_e.value.__context__ is None
    long_hdr = b"X-Pad: " + (b"z" * 5000) + b"\r\nFrom: a@spglobal.com\r\n\r\nhi"
    with pytest.raises(s.QuarantineError, match="REJECT_UNATTESTED"):
        s.parse_import_envelope(long_hdr)


def test_sanitize_crlf_ms_special_sits_forward() -> None:
    hdr = b"From: a@morganstanley.com\r\nSubject: FW: Special Sits\r\n\r\n"
    ok = hdr + b"From: b@morganstanley.com\r\nTo: a@morganstanley.com\r\nSubject: Deal\r\n\r\nHi"
    assert s.sanitize_eml_bytes(ok).sender_domain == "morganstanley.com"
    empty_from = hdr + b"From:\r\nTo: a@morganstanley.com\r\nSubject: Deal"
    with pytest.raises(s.QuarantineError, match="QUARANTINE_INLINE_FORWARD"):
        s.sanitize_eml_bytes(empty_from)


def test_ms_special_sits_forward_accepts_quoted_address_and_financial_at_value() -> None:
    raw = (
        b"From: a@morganstanley.com\r\nSubject: FW: Special Sits - 10mm@98.50\r\n\r\n"
        b"-----Original Message-----\nFrom: 'Jane Doe' <jane@morganstanley.com>\n"
        b"Sent: Mon\nSubject: Northbridge trade quote 10mm@98.50\n\nCredit note."
    )
    result = s.sanitize_eml_bytes(raw)
    assert result.sender_domain == "morganstanley.com"


def test_sanitize_html_selfclosing_br_inline_forward() -> None:
    ht = b"From: a@spglobal.com\r\nContent-Type: text/html\r\n\r\n"
    for body in (
        b"<p>From: External Client<br />Sent: Mon, 1 Dec 2026<br />Subject: Secret deal</p>",
        b"<div>From: b@evil.com<br/>Subject: Secret</div>",
    ):
        with pytest.raises(s.QuarantineError, match="QUARANTINE_INLINE_FORWARD"):
            s.sanitize_eml_bytes(ht + body)
    scr = ht + b"<script/><span>North</span><br/><span>bridge</span>"
    assert s.sanitize_eml_bytes(scr).body_text == "North\nbridge"


def test_credit_numeric_rows_survive_phone_stripping() -> None:
    spreads = s.sanitize_eml_bytes(_eml(b="325 350 375")).body_text
    maturities = s.sanitize_eml_bytes(_eml(b="2027 2028 2029")).body_text
    assert spreads == "325 350 375"
    assert maturities == "2027 2028 2029"


@pytest.mark.parametrize(
    "line",
    [
        "Revenues 950 1025 1100 1180",
        "Net income 85 120 140",
        "Trade quote 99.875 100.125",
        "T-Mobile 2029 2031 notes",
    ],
)
def test_unframed_numeric_text_and_issuer_names_are_preserved(line: str) -> None:
    assert s.sanitize_eml_bytes(_eml(b=line)).body_text == line


def test_rating_alert_sentence_survives_without_bloomberg_banner() -> None:
    sentence = (
        "S&P Rating Alert: Northbridge was lowered from BB- to B+ on 2026-02-10, "
        "with the news citing weaker free cash flow."
    )
    assert s.sanitize_eml_bytes(_eml(b=sentence)).body_text == sentence


def test_portal_document_id_survives_sentence_period() -> None:
    url = "https://www.spglobal.com/ratings/en/research/articles/261118?docid=RATING-2026-0042."
    result = s.sanitize_eml_bytes(_eml(b=f"Read the rating action notice: {url}"))
    assert result.portal_urls == (
        "https://www.spglobal.com/ratings/en/research/articles/261118?docid=RATING-2026-0042",
    )


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        (
            "[EXTERNAL CONTENT] Northbridge rating BBB; spreads 325 350 375",
            "Northbridge rating BBB; spreads 325 350 375",
        ),
        (
            "Northbridge rating BBB; contact analyst@spglobal.com; spreads 325 350 375",
            "Northbridge rating BBB; contact ; spreads 325 350 375",
        ),
        (
            "Northbridge rating BBB; spreads 325 350 375",
            "Northbridge rating BBB; spreads 325 350 375",
        ),
    ],
)
def test_subject_stripping_preserves_credit_content(subject: str, expected: str) -> None:
    result = s.sanitize_eml_bytes(_eml(subj=subject))
    assert result.subject == expected


def test_body_removes_incidental_contact_email_from_financial_sentence() -> None:
    body = "Northbridge debt is EUR 500m; analyst@spglobal.com confirmed the 2027 maturity."
    result = s.sanitize_eml_bytes(_eml(b=body))
    assert result.body_text == "Northbridge debt is EUR 500m; confirmed the 2027 maturity."


def test_contact_footer_line_with_name_location_phone_and_email_is_removed() -> None:
    body = (
        "Northbridge debt is EUR 500m.\n"
        "Primary Credit Analyst: Jane Doe, London +44 20 7176 0000; jane.doe@spglobal.com\n"
        "The term loan matures in 2029."
    )
    result = s.sanitize_eml_bytes(_eml(b=body))
    assert result.body_text.splitlines() == [
        "Northbridge debt is EUR 500m.",
        "The term loan matures in 2029.",
    ]


def test_unicode_names_are_removed_inside_a_desk_roster_only() -> None:
    body = "Desk roster:\nJürgen Müller\nSpreads moved +125 bps."
    result = s.sanitize_eml_bytes(_eml(b=body))
    assert result.body_text == "Spreads moved +125 bps."


@pytest.mark.parametrize(
    ("phone", "expected"),
    [
        (
            "+44 7700 900123",
            "Northbridge rating affirmed. Revenue target is EUR 12.5m.",
        ),
        (
            "+33 1 42 98 12 34",
            "Northbridge rating affirmed. Revenue target is EUR 12.5m.",
        ),
    ],
)
def test_labeled_international_phone_is_removed_without_losing_financial_prose(
    phone: str, expected: str
) -> None:
    body = f"Northbridge rating affirmed. Phone: {phone}. Revenue target is EUR 12.5m."
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == expected


def test_terminal_mar_disclaimer_block_is_removed_after_financial_content() -> None:
    body = (
        "Northbridge debt is EUR 500m.\n\n"
        "Market Abuse Regulation disclosure:\n"
        "This communication is intended for the named recipient only.\n"
        "Unauthorised distribution is prohibited."
    )
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == "Northbridge debt is EUR 500m."


def test_standalone_intended_for_notice_keeps_following_credit_sentence() -> None:
    sentence = "Northbridge refinanced the term loan."
    body = f"This message is intended for institutional investors only.\n{sentence}"
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == sentence


def test_financial_amounts_and_operating_values_survive() -> None:
    body = "Revenue 950 1025 1100 1180\nFinancing amount EUR 12 500 000\nTrade quote 10mm@98.50"
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == body


def test_external_notice_preserves_following_financial_lines() -> None:
    body = (
        "[EXTERNAL CONTENT: This message came from outside the organisation]\n"
        "Revenue 950 1025 1100 1180\nFinancing amount EUR 12 500 000\n"
        "Trade quote 10mm@98.50"
    )
    result = s.sanitize_eml_bytes(_eml(b=body))
    assert "EXTERNAL CONTENT" not in result.body_text
    assert "Revenue 950 1025 1100 1180" in result.body_text
    assert "EUR 12 500 000" in result.body_text
    assert "10mm@98.50" in result.body_text


def test_early_copyright_line_preserves_following_financial_lines() -> None:
    body = (
        "Copyright 2026 Synthetic Market Service. All rights reserved.\n"
        "Revenue 950 1025 1100 1180\nFinancing amount EUR 12 500 000\n"
        "Trade quote 10mm@98.50"
    )
    result = s.sanitize_eml_bytes(_eml(b=body))
    assert "Revenue 950 1025 1100 1180" in result.body_text
    assert "EUR 12 500 000" in result.body_text
    assert "10mm@98.50" in result.body_text


def test_bloomberg_banner_prefix_keeps_same_line_headline() -> None:
    body = "Alert: NBH NEWS — Northbridge priced EUR 500m TLB."
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == "Northbridge priced EUR 500m TLB."


@pytest.mark.parametrize(
    "body",
    [
        "  Alert: NBH NEWS Northbridge priced EUR 500m TLB.",
        "Alert: NBH NEWS — Northbridge priced EUR 500m TLB.",
    ],
)
def test_indented_or_plain_space_bloomberg_prefix_keeps_headline(body: str) -> None:
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == "Northbridge priced EUR 500m TLB."


def test_roster_contact_with_inline_details_does_not_drop_following_financial_prose() -> None:
    body = (
        "Desk roster:\nJürgen Müller — analyst@spglobal.com; Phone: +44 7700 900123\n"
        "Northbridge spreads moved +125 bps."
    )
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == "Northbridge spreads moved +125 bps."


def test_roster_name_with_parenthetical_location_and_phone_is_removed() -> None:
    body = "Desk roster:\nJane Doe (London) 212-555-0100\nNorthbridge term loan refinanced."
    assert s.sanitize_eml_bytes(_eml(b=body)).body_text == "Northbridge term loan refinanced."


@pytest.mark.parametrize(
    "body",
    [" From:a\n" * 4_000, "[EXTERNAL CONTENT" * 40_000],
    ids=["indented-from-lines", "unclosed-external-notice"],
)
def test_sanitize_long_near_matches_in_under_one_second(body: str) -> None:
    raw = _eml(b=body)
    started = time.perf_counter()
    s.sanitize_eml_bytes(raw)
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    "body",
    [
        "<div>From: x@evil.com</div><div>Sent: Monday</div>",
        "<p>From: x@evil.com</p>\n<p>Sent: Monday</p>",
        (
            "<table><tr><td>From:</td><td>x@evil.com</td></tr>"
            "<tr><td>Sent:</td><td>Monday</td></tr></table>"
        ),
        "<table><tr><td>From: x@evil.com</td><td>Sent: Monday</td></tr></table>",
        "<span>From: x@evil.com </span><span>Sent: Monday</span>",
        "<span>From: x@evil.com </span><span>Se<b>nt:</b> Monday</span>",
        "<span>From: x@evil.com </span><span>S&#8203;ent: Monday</span>",
        "<div>From: x@evil.com</div><br><div>Sent: Monday</div>",
    ],
    ids=[
        "div",
        "paragraph",
        "split-table-values",
        "table-cells",
        "span",
        "formatted-span",
        "zero-width-span",
        "break-between-blocks",
    ],
)
def test_sanitize_html_block_inline_forward(body: str) -> None:
    raw = _eml(b=body, h="Content-Type: text/html; charset=utf-8\r\n")
    with pytest.raises(s.QuarantineError, match="^QUARANTINE_INLINE_FORWARD$"):
        s.parse_import_envelope(_env(raw), expected_domain="spglobal.com")


_WRAPPED_HTML_FORWARD = (
    "<p>Note</p><p class=MsoNormal><b>From:</b> John Smith &lt;x@evil.com&gt; <br>\n"
    "<b>Sent:</b> Monday, December 7, 2026 10:00 AM<br>\n"
    "<b>To:</b> y@fund.com<br>\n<b>Subject:</b> colour</p><p>Private colour 4.5x</p>"
)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(_WRAPPED_HTML_FORWARD.replace("<br>\n", "<br>"), id="compact-br"),
        pytest.param(_WRAPPED_HTML_FORWARD, id="lf-after-br"),
        pytest.param(
            _WRAPPED_HTML_FORWARD.replace("<br>\n", "<br>\r\n    "), id="crlf-indent-after-br"
        ),
        pytest.param(
            "<div><div style='border:none;border-top:solid #E1E1E1 1.0pt'><p class=MsoNormal><b>"
            "<span style='font-size:11pt'>From:</span></b><span style='font-size:11pt'> John Smith "
            "&lt;x@evil.com&gt; <br>\n<b>Sent:</b> Monday, December 7, 2026 10:00 AM<br>\n"
            "<b>To:</b> y@fund.com<br>\n<b>Subject:</b> colour</span></p></div></div>"
            "<p>Private colour 4.5x</p>",
            id="outlook-spans",
        ),
        pytest.param(
            "<p>Note</p><p><b>From:</b> John Smith\n&lt;x@evil.com&gt;<br><b>Sent:</b> Monday<br>"
            "<b>To:</b> y@fund.com</p><p>Private colour 4.5x</p>",
            id="wrapped-header-value",
        ),
        pytest.param(
            "<p>Note</p><div>From: John Smith\n&lt;x@evil.com&gt;</div><div>Sent: Monday</div>"
            "<p>Private colour 4.5x</p>",
            id="wrapped-div-header-value",
        ),
    ],
)
def test_sanitize_html_forward_ignores_source_wrapping(body: str) -> None:
    raw = _eml(subj="Rating note", b=body, h="Content-Type: text/html; charset=utf-8\r\n")
    with pytest.raises(s.QuarantineError) as exc:
        s.parse_import_envelope(_env(raw))
    assert exc.value.reason_code == "QUARANTINE_INLINE_FORWARD"


def _html_eml(body: str, fa: str = "a@spglobal.com", subj: str = "Rating note") -> bytes:
    return _eml(fa=fa, subj=subj, b=body, h="Content-Type: text/html; charset=utf-8\r\n")


def test_sanitize_html_forward_keeps_explicit_blank_line_between_fields() -> None:
    body = "<p>Note</p><p><b>From:</b> John Smith<br><br><b>Sent:</b> Monday</p><p>Colour 4.5x</p>"
    assert "Colour 4.5x" in s.sanitize_eml_bytes(_html_eml(body)).body_text


def test_sanitize_html_forward_pre_lines_still_screen_as_real_lines() -> None:
    body = "<p>Note</p><pre>From: John Smith <x@evil.com>\nSent: Monday\nTo: y@fund.com</pre>"
    with pytest.raises(s.QuarantineError) as exc:
        s.sanitize_eml_bytes(_html_eml(body))
    assert exc.value.reason_code == "QUARANTINE_INLINE_FORWARD"


def test_sanitize_accepts_wrapped_html_special_sits_with_separate_paragraph_address() -> None:
    body = (
        "<p>From: b@mor<span>ganstanley.com</span><br>\n  Sent: Monday</p>\n"
        "<p>A separate note to\n x@fund.com about the 2029 debt.</p>"
    )
    result = s.sanitize_eml_bytes(
        _html_eml(body, fa="a@morganstanley.com", subj="FW: Special Sits")
    )
    assert result.sender_domain == "morganstanley.com"
    assert "about the 2029 debt." in result.body_text


def test_sanitize_html_article_keeps_source_wrapped_sentence_text() -> None:
    body = "<p>Revenue grew\nby 5%.</p><p>Net leverage is 4.1x.</p>"
    assert s.sanitize_eml_bytes(_html_eml(body)).body_text == (
        "Revenue grew by 5%.\n\nNet leverage is 4.1x."
    )


def test_sanitize_uses_the_first_forward_boundary_for_special_sits() -> None:
    raw = _eml(
        fa="a@morganstanley.com",
        b=(
            "From: b@morganstanley.com\n"
            "To: c@morganstanley.com (Special Sits -----Original Message-----)\n"
            "Subject: Desk\n\n"
            "From: d@morganstanley.com\nSubject: Report\n\nCredit."
        ),
    )
    with pytest.raises(s.QuarantineError, match="^QUARANTINE_INLINE_FORWARD$"):
        s.sanitize_eml_bytes(raw)


def test_sanitize_accepts_html_special_sits_with_addresses_outside_forward_headers() -> None:
    raw = _eml(
        fa="a@morganstanley.com",
        subj="FW: Special Sits",
        b=(
            "<p>From: b@mor<span>ganstanley.com</span><br>Sent: Monday</p>"
            "<p>A separate note to x@fund.com about the 2029 debt.</p>"
        ),
        h="Content-Type: text/html; charset=utf-8\r\n",
    )
    result = s.sanitize_eml_bytes(raw)
    assert result.sender_domain == "morganstanley.com"
    assert "about the 2029 debt." in result.body_text


@pytest.mark.parametrize(
    "path",
    [
        "/u/john.doe@fund.com/doc",
        "/u/john.doe%40fund.com/doc",
        "/doc\x85value",
        "/doc'",
        '/doc"',
        "/doc<fragment>",
        "/doc/%0d%0Avalue",
    ],
)
def test_sanitize_refuses_unsafe_portal_paths(path: str) -> None:
    assert s.unwrap_and_validate_portal_url(f"https://www.spglobal.com{path}?id=1") is None


def test_sanitize_stores_only_the_safe_portal_href() -> None:
    raw = _eml(
        b=(
            '<a href="https://www.spglobal.com/&quot;&gt;&lt;tag&gt;?id=1">Other</a> '
            '<a href="https://www.spglobal.com/news/research-note?id=2&amp;token=x">Read</a>'
        ),
        h="Content-Type: text/html; charset=utf-8\r\n",
    )
    assert s.sanitize_eml_bytes(raw).portal_urls == (
        "https://www.spglobal.com/news/research-note?id=2",
    )


def _nested_multipart(depth: int) -> bytes:
    starts = "".join(
        f"Content-Type: multipart/mixed; boundary=b{i}\r\n\r\n--b{i}\r\n" for i in range(depth)
    )
    ends = "".join(f"--b{i}--\r\n" for i in reversed(range(depth)))
    return (
        "From: a@spglobal.com\r\nMIME-Version: 1.0\r\n"
        f"{starts}Content-Type: text/plain\r\n\r\nCredit note.\r\n{ends}"
    ).encode()


def test_sanitize_refuses_excessive_multipart_nesting() -> None:
    with pytest.raises(s.QuarantineError, match="^REJECT_NESTING_DEPTH$") as exc:
        s.parse_import_envelope(_env(_nested_multipart(51)), expected_domain="spglobal.com")
    assert exc.value.reason_code == "REJECT_NESTING_DEPTH"


def test_sanitize_accepts_multipart_at_depth_limit() -> None:
    result = s.parse_import_envelope(_env(_nested_multipart(50)), expected_domain="spglobal.com")
    assert result.body_text == "Credit note."


_FULLWIDTH_FROM_RAW = (
    "From: a@spglobal.com\r\n\r\n\uff26\uff32\uff2f\uff2d: b@evil.com\nSent: Mon\n\nhi".encode()
)


@pytest.mark.parametrize(
    "raw",
    [
        "From: a@spglobal.com\r\n\r\nFr\u3164om: b@evil.com\nSent: Mon\n\nhi".encode(),
        _FULLWIDTH_FROM_RAW,
        "From: a@spglobal.com\r\n\r\nF\u00adrom: b@evil.com\nSent: Mon\n\nhi".encode(),
        "From: a@spglobal.com\r\nSubject: \uff26\uff37: S\r\n\r\nhi".encode(),
        b"From: a@spglobal.com\r\nSubject: =?utf-8?q?=EF=BC=A6=EF=BC=B7:_S?=\r\n\r\nhi",
        (
            b"From: a@spglobal.com\r\nContent-Type: text/html\r\n\r\n"
            b"<span>Fr&#12644;om: b@evil.com</span><span>Sent: Mon</span>"
        ),
    ],
)
def test_sanitize_folded_inline_forward_evasions_quarantined(raw: bytes) -> None:
    with pytest.raises(s.QuarantineError, match="^QUARANTINE_INLINE_FORWARD$"):
        s.sanitize_eml_bytes(raw)


def test_sanitize_decodes_raw_utf8_subject_without_surrogates() -> None:
    res = s.sanitize_eml_bytes("From: a@spglobal.com\r\nSubject: Q2 \u2014 Note\r\n\r\nhi".encode())
    assert res.subject == "Q2 \u2014 Note"
