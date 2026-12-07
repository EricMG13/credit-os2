"""Deterministic vendor subject cards and Bloomberg deal parsing."""

from __future__ import annotations

import base64
import calendar
import email.policy
import hashlib
import json
import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.parser import BytesHeaderParser
from email.utils import getaddresses
from itertools import accumulate
from types import MappingProxyType

from . import sanitize


def _kv(raw: str) -> Mapping[str, str]:
    return MappingProxyType({k: v for p in raw.split() for k, v in [p.split("=")]})


def _lfi_map(raw: str) -> Mapping[str, tuple[tuple[str, ...], str]]:
    r = (x.split(":") for x in raw.split("|"))
    return MappingProxyType({c: (tuple(MARKETS[int(i)] for i in m.split(",")), e) for c, m, e in r})


def _sp(raw: str) -> tuple[str, ...]:
    return tuple(raw.split("|"))


VENDOR_FAMILY_BY_DOMAIN = _kv(
    "creditsightsmail.com=creditsights spglobal.com=sp_global moodys.com=moodys rbccm.com=rbc "
    "fitchsolutions.com=fitch fitchratings.com=fitch bloomberg.net=bloomberg ubs.com=ubs "
    "morganstanley.com=morgan_stanley bnpparibas.com=bnp_paribas mail.marquee.gs.com=goldman_sachs"
)
MARKETS = _sp(
    "Leveraged Loans|High Yield Bonds|Investment Grade|CLOs|"
    "Private Credit|Rates & Macro|Primary Issuance|Distressed & LME"
)
_LL, _HY, _IG, _CLO, _PC, _RM, _PI, _DL = MARKETS
LFI_CATEGORY_MAP = _lfi_map(
    "New Issue:6,0:primary_issuance|Priced:6,0:primary_issuance|Repricing:6,0:primary_issuance|"
    "Secondary:0:commentary|Free To Trade:0,6:primary_issuance|Ratings:0,1:rating_action|"
    "Pipeline:6,0:primary_issuance|M&A:0,1:m_and_a|Special Situations:7:default_lme|"
    "Earnings:0:earnings|Earnings Call:0:earnings|Market Commentary:0:commentary|"
    "Insight:0:commentary|Funds:0:commentary|People:0:commentary|Company News:0:commentary|"
    "CLO:3,6:primary_issuance|CLO Weekly:3:commentary|LL Data Snapshot:0:commentary|Preview:6,0:"
    "primary_issuance|HY Data Snapshot:1:commentary|HY/LL Week Ahead:1,0:commentary|SS Weekly:7:"
    "default_lme|SS Week Ahead:7:default_lme|Private Credit Weekly:4:commentary|Daily Insights:0:"
    "commentary|Bankruptcy:7:default_lme"
)
_LFI_LO = {k.lower(): k for k in LFI_CATEGORY_MAP}
_LFI_ALT = "|".join(re.escape(k) for k in sorted(LFI_CATEGORY_MAP, key=len, reverse=True))
_rc = re.compile
_WS_RE, _NL_RE, _BL_RE = _rc(r"\s+"), _rc(r"\r\n?"), _rc(r"\bBL\d{7}\b")
_ISO_RE = _rc(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_DMY_RE = _rc(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\b")
_MDY_RE = _rc(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b")
_DATE_LABELS = (
    r"(?:Commitment Deadline|Global Lender Call|Lender Call|Pricing(?: Date)?|Closing(?: Date)?|"
    r"Books Close|Deadline|Due Date)"
)
_DATE_LBL_RE = _rc(
    rf"(?i)\b({_DATE_LABELS})\b\s*[:\-]\s*([^\n;)]+?)"
    rf"(?=\s*,\s*{_DATE_LABELS}\b|[;)]|$)"
)
_ISSUER_WORD = r"[A-Z][A-Za-z0-9]*(?:[-'’][A-Za-z0-9]+)*"
_BBG_CURRENCY = r"(?:EUR|USD|GBP)"
_BBG_DEAL = (
    rf"(?P<issuer>{_ISSUER_WORD}(?:\s+{_ISSUER_WORD})*)\s+{_BBG_CURRENCY}\s+\d+(?:\.\d+)?m\s+"
)
_BBG_LISTING_WORD = r"(?:[A-Z0-9]|[a-z](?=[A-Z]))[A-Za-z0-9]*(?:[&.'’/-][A-Za-z0-9]+)*\.?"
_BBG_LISTING_ISSUER_LIMIT = 140
_BBG_LISTING = (
    rf"(?P<issuer>{_BBG_LISTING_WORD}(?:\s+(?:&\s+)?{_BBG_LISTING_WORD})*)"
    rf"\s+{_BBG_CURRENCY}\s+"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[mM]\s+"
)
_BBG_DATE_VALUE = "|".join(pat.pattern for pat in (_ISO_RE, _DMY_RE, _MDY_RE))
_BBG_DATE_FIELD = rf"(?:\s+\(\s*(?P<date>(?i:{_DATE_LABELS})\s*[:-]\s*(?:{_BBG_DATE_VALUE}))\s*\))?"
_BBG_LISTING_DATE = rf"(?:\s+\(\s*(?i:{_DATE_LABELS})\s*[:-]\s*[^()]+\))?"
_BBG_DOMAIN = "bloomberg.net"
_BBG_LOAN = r"TLB"
_BBG_NOTES = r"(?:senior\s+{})?notes"
_BBG_SECTIONS = {
    name: (
        markets,
        _rc(rf"{_BBG_DEAL}(?i:{strict}){_BBG_DATE_FIELD}"),
        _rc(rf"{_BBG_LISTING}(?i:{listing}){_BBG_LISTING_DATE}"),
    )
    for name, markets, strict, listing in (
        ("LOANS IN MARKET", (_LL, _PI), _BBG_LOAN, _BBG_LOAN),
        (
            "BONDS IN MARKET",
            (_HY, _PI),
            _BBG_NOTES.format(""),
            _BBG_NOTES.format(r"(?:secured\s+)?"),
        ),
    )
}
_MOODYS_RE = _rc(
    r"(?i)^(?:Rating\s+Action\s*:\s*)?Moody'?s\s+(?:Ratings\s+|Investors\s+Service\s+)?"
    r"(?:assigns\s+\S+\s+to\s+|places\s+on\s+review\s+|(?P<verb>[A-Za-z-]+)\s+)"
    r"(?P<issuer>[^;]+?)(?:'s|\u2019s|\s+(?:rating|CFR|senior|outlook)\b|;|$)"
)
_FITCH_RE = _rc(
    r"(?i)^(?:Fitch(?:\s+Ratings)?\s+)?(?:Affirms|Upgrades|Downgrades|Assigns|Revises|"
    r"Withdraws|Places)\s+([A-Z][A-Za-z0-9&.,'() -]{1,80}?)(?=\s+(?:at|to|on|'s|\u2019s)\b|$)"
)
_LFI_RE = _rc(
    rf"(?i)^(?:\[(?P<bcat>{_LFI_ALT})\]\s*[:|\-\u2013\u2014]?\s*(?P<brest>.*)|"
    rf"(?P<ccat>{_LFI_ALT})\s*[:|\-\u2013\u2014]\s+(?P<crest>\S.*)|(?P<scat>{_LFI_ALT})\s*)$"
)


def _lines(text: str) -> list[str]:
    return _NL_RE.sub("\n", text).split("\n")


_MONTHS = {
    m.lower(): i for i in range(1, 13) for m in (calendar.month_abbr[i], calendar.month_name[i])
} | {"sept": 9}


def _kw(pat: str) -> re.Pattern[str]:
    return _rc(rf"(?i)(?<!\w)(?:{pat.replace('_', r'\s+')})(?!\w)")


_ECATS = tuple(
    (k, _kw(p))
    for k, p in _kv(
        "covenant=covenants?|consent_solicitations?|amendments?|waivers? "
        "default_lme=bankruptcy|chapter_11|defaults?|restructurings?|lmes?|distressed "
        "rating_action=upgrade[sd]?|downgrade[sd]?|affirm(?:s|ed)?|rating_actions?|outlook "
        "m_and_a=m&a|acquisitions?|mergers?|buyouts?|takeovers? "
        "primary_issuance=new_issues?|launch(?:ed|es)?|priced|repricings?|pipelines?|bwics?|"
        "#primary earnings=earnings|q[1-4]|fy\\d{2,4}|results"
    ).items()
)
_MKTS = tuple(
    (MARKETS[int(i)], _kw(p))
    for i, p in _kv(
        "0=leveraged_loans?|tlb|term_loans?|levfin 1=high_yield|hy|senior_notes|subordinated "
        "2=investment_grade|ig|corps|snr_fins 3=clos?|bwics?|spg 4=private_credit|direct_lending "
        "5=rates|macro|central_banks?|ecb|boe|fed 6=new_issues?|pipelines?|priced|repricings?|"
        "primary 7=distressed|lmes?|special_sits|special_situations|bankruptcy"
    ).items()
)


@dataclass(frozen=True)
class ParsedVendorStory:
    """Atomic parsed vendor email story ready for Signal store or News Pack."""

    item_key: str
    sender_domain: str
    publisher_family: str
    title: str
    summary: str
    published_at_utc: str
    display_only_url: str | None
    markets: tuple[str, ...]
    event_category: str
    issuer_hints: tuple[str, ...]
    calendar_dates: tuple[tuple[str, str], ...]
    attachments_omitted: int


type _IssuerHints = tuple[str, ...]
type _CalendarDates = tuple[tuple[str, str], ...]
type _Draft = tuple[str, str, tuple[str, ...], str, _IssuerHints, _CalendarDates]


def canonical_vendor_url(domain: str) -> str:
    """Return canonical vendor-email://<domain> URL or raise ValueError."""
    if (dom := domain.strip().lower()) not in VENDOR_FAMILY_BY_DOMAIN:
        raise ValueError("Unknown vendor domain")
    return f"vendor-email://{dom}"


def _nws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _utc_sec(raw_ts: str) -> str:
    with suppress(ValueError):
        dt = datetime.fromisoformat(raw_ts.strip())
        if dt.tzinfo is not None and dt.utcoffset() is not None:
            return dt.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ""


def compute_msg_sha16(
    message_id: str,
    sender_domain: str = "",
    date_utc: str = "",
    subject: str = "",
    body_bytes: bytes = b"",
) -> str:
    """Compute 16-hex message SHA prefix using Message-ID or content-sensitive fallback."""
    if mid := message_id.strip().lower():
        return hashlib.sha256(mid.encode("utf-8")).hexdigest()[:16]
    norm = body_bytes.replace(b"\r\n", b"\n").replace(b"\r", b"\n").strip()
    bsha = hashlib.sha256(norm).hexdigest()
    dt, dom = _utc_sec(date_utc) or date_utc.strip(), sender_domain.strip().lower()
    return hashlib.sha256(f"{dom}\0{dt}\0{_nws(subject)}\0{bsha}".encode()).hexdigest()[:16]


def make_item_key(msg_sha16: str, item_idx: int | str) -> str:
    """Build deterministic urn:credit-os:email:<msg_sha16>:<item_idx> key."""
    return f"urn:credit-os:email:{msg_sha16}:{item_idx}"


def _parse_date(text: str) -> str:
    for pat, yi, mi, di in ((_ISO_RE, 1, 2, 3), (_DMY_RE, 3, 2, 1), (_MDY_RE, 3, 1, 2)):
        if (m := pat.search(text)) and (
            mo := int(m[2]) if pat is _ISO_RE else _MONTHS.get(m[mi].lower())
        ):
            with suppress(ValueError):
                return date(int(m[yi]), mo, int(m[di])).isoformat()
    return ""


def _cdates(text: str) -> tuple[tuple[str, str], ...]:
    ok = (
        (d, _nws(m[1]))
        for ln in _lines(text)
        for m in _DATE_LBL_RE.finditer(ln)
        if (d := _parse_date(m[2]))
    )
    return tuple(dict.fromkeys(ok))


def _ecat(text: str) -> str:
    return next((c for c, pat in _ECATS if pat.search(text)), "commentary")


def _mkts(text: str, default: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(lbl for lbl, pat in _MKTS if pat.search(text)) or default


class _BloombergHTML(sanitize._HTML):
    """Record which visible text each href covers in the sanitizer's HTML view."""

    def __init__(self) -> None:
        super().__init__()
        self.anchor: tuple[int, str] | None = None
        self.spans: list[tuple[int, int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        before = len(self.links)
        super().handle_starttag(tag, attrs)
        if tag == "a" and not self.skip:
            self.anchor = (len(self.out), self.links[-1]) if len(self.links) == before + 1 else None

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and not self.skip and self.anchor is not None:
            start, url = self.anchor
            self.spans.append((start, len(self.out), url))
            self.anchor = None
        super().handle_endtag(tag)


def _bloomberg_html(parts: list[str]) -> tuple[str, list[tuple[int, str]]]:
    texts: list[str] = []
    links: list[tuple[int, str]] = []
    offset = 0
    for part in parts:
        parser = _BloombergHTML()
        parser.feed(part)
        parser.close()
        text = "".join(parser.out)
        positions = list(accumulate(map(len, parser.out), initial=0))
        for start, end, url in parser.spans:
            label = text[positions[start] : positions[end]]
            if len(label.strip().splitlines()) == 1:
                links.append((offset + positions[start] + len(label) - len(label.lstrip()), url))
        texts.append(text)
        offset += len(text) + 1
    return "\n".join(texts), links


def _bloomberg_line_links(
    body: str, source: str, anchors: list[tuple[int, str]], approved: set[str]
) -> dict[int, str]:
    body_lines = _lines(body)
    source_lines = _lines(sanitize._clean_body(source))
    if list(filter(None, source_lines)) != list(filter(None, body_lines)) or any(
        len(m[0].splitlines()) > 1 for m in sanitize._BOIL_RE.finditer(source)
    ):
        return {}
    raw_lines = source.splitlines(keepends=True)
    line_ends = list(accumulate(map(len, raw_lines)))
    anchor_urls: dict[int, list[str]] = defaultdict(list)
    for offset, url in anchors:
        anchor_urls[bisect_right(line_ends, offset)].append(url)

    body_rows: dict[str, list[int]] = defaultdict(list)
    for index, line in enumerate(body_lines):
        if line:
            body_rows[line].append(index)
    source_urls: dict[str, list[str | None]] = defaultdict(list)
    for index, raw_line in enumerate(raw_lines):
        if (line := sanitize._clean_body(raw_line)) in body_rows:
            text_urls = [url.rstrip(".,!?") for url in sanitize._URL_RE.findall(raw_line)]
            candidates = anchor_urls.get(index, []) + text_urls
            urls = map(sanitize.unwrap_and_validate_portal_url, candidates)
            source_urls[line].append(next((url for url in urls if url and url in approved), None))

    # When cleanup removed a duplicate, its surviving occurrence is ambiguous.
    return {
        index: url
        for line, indexes in body_rows.items()
        if len(urls_at_line := source_urls.get(line, [])) == len(indexes)
        for index, url in zip(indexes, urls_at_line, strict=True)
        if url is not None
    }


def _bloomberg_has_detached_url(source: str, body: str, approved_url: str) -> bool:
    # Cleanup can hide footer or boilerplate lines, so check the raw shape too.
    lines = [line for line in map(str.strip, source.splitlines()) if line]
    if len(lines) != 2 or sanitize._clean_body(source) != body:
        return False
    first, second = lines
    return any(
        sanitize._URL_RE.fullmatch(url_line) is not None
        and sanitize.unwrap_and_validate_portal_url(url_line.rstrip(".,!?")) == approved_url
        and sanitize._clean_body(prose_line) == body
        for url_line, prose_line in ((first, second), (second, first))
    )


def _vendor_line_links(
    eml: bytes, san: sanitize.SanitizedEmail
) -> tuple[dict[int, str], str | None]:
    parts: dict[str, list[str]] = {"text/plain": [], "text/html": []}
    for part in email.message_from_bytes(eml, policy=email.policy.compat32).walk():
        kind = part.get_content_type()
        if kind in parts and part.get_content_disposition() != "attachment":
            parts[kind].append(sanitize._decode_part(part))
    approved = set(san.portal_urls)
    html, anchors = _bloomberg_html(parts["text/html"])
    plain = "\n".join(chunk.strip() for chunk in parts["text/plain"] if chunk.strip())
    # Only an equivalent HTML body can supply hyperlinks for plain-text rows.
    body = san.body_text
    row_links = _bloomberg_line_links(body, html, anchors, approved) | _bloomberg_line_links(
        body, plain, [], approved
    )
    if not body or len(_lines(body)) != 1 or len(approved) != 1:
        return row_links, None
    if inline_url := row_links.get(0):
        return row_links, inline_url
    (url,) = approved
    if any(_bloomberg_has_detached_url(source, body, url) for source in (plain, html)):
        return row_links, url
    return row_links, None


def _parse_bbg(
    subj: str, body: str, links: Mapping[int, str], subject_link: str | None
) -> tuple[tuple[int | str, _Draft, str | None], ...]:
    section = None
    out: list[tuple[int | str, _Draft, str | None]] = []
    strict_index = 0
    for index, line in enumerate(map(str.strip, _lines(body))):
        heading_text = line.removesuffix(":").rstrip().upper()
        heading = _BBG_SECTIONS.get(heading_text)
        if heading is not None:
            section = heading
            continue
        if section is None:
            continue
        draft: _Draft
        markets, strict_pattern, listing_pattern = section
        row = strict_pattern.fullmatch(line)
        if row is not None:
            date_field = row["date"]
            dates = _cdates(date_field or "")
            if not date_field or dates:
                draft = (
                    line[:140],
                    line,
                    markets,
                    "primary_issuance",
                    (_nws(row["issuer"]),),
                    dates,
                )
                out.append((strict_index, draft, links.get(index)))
                strict_index += 1
                continue
        title = _nws(line)
        listing = listing_pattern.fullmatch(title)
        if listing is not None and len(listing["issuer"]) <= _BBG_LISTING_ISSUER_LIMIT:
            draft = (title, title, markets, "primary_issuance", (), ())
            out.append((f"row-{index}", draft, links.get(index)))
    if out:
        return tuple(out)
    text = body or subj
    hints = tuple(dict.fromkeys(_BL_RE.findall(text)))
    url = subject_link if section is None else None
    return ((0, (subj, text, _mkts(text, (_LL, _HY)), _ecat(text), hints, _cdates(text)), url),)


_SUBJECT_DEFAULT_MARKETS = {
    "creditsightsmail.com": (_LL, _HY),
    "spglobal.com": (_IG, _HY),
    "moodys.com": (_HY, _LL),
    "fitchratings.com": (_IG, _HY),
    "rbccm.com": (_IG,),
    "morganstanley.com": (_LL, _HY),
}
_FIXED_SUBJECT_MARKETS = {
    "fitchsolutions.com": (_RM,),
    "ubs.com": (_LL, _HY),
    "bnpparibas.com": (_IG, _HY),
    "mail.marquee.gs.com": (_LL, _HY),
}
_MS_SUBJECT_RULES = (
    ("special sit", (_DL,), "default_lme"),
    ("loan primary", (_LL, _PI), "primary_issuance"),
    ("spg", (_CLO,), ""),
    ("pricing sheet", (_IG, _HY), "primary_issuance"),
)


def _creditsights_subject(
    subject: str, display_name: str, markets: tuple[str, ...], category: str
) -> tuple[tuple[str, ...], str]:
    name, lower_subject = display_name.lower(), subject.lower()
    if "levfininsights" in name or "lfi" in name or "levfininsights" in lower_subject:
        match = _LFI_RE.match(subject.strip())
        label = (match["bcat"] or match["ccat"] or match["scat"]) if match else "Insight"
        return LFI_CATEGORY_MAP[_LFI_LO.get(label.lower(), "Insight")]
    if "covenant review" in name or "covenant review" in lower_subject:
        return (_LL, _HY), "covenant"
    return markets, category


def _sp_subject(subject: str, markets: tuple[str, ...]) -> tuple[tuple[str, ...], str]:
    lower_subject = subject.lower()
    if "research update" in lower_subject or "full analysis" in lower_subject:
        return _mkts(subject, (_HY, _IG)), "commentary"
    if "ratings alert" in lower_subject:
        return _mkts(subject, (_HY, _IG)), "rating_action"
    return markets, "commentary"


def _subject_metadata(
    domain: str, subject: str, display_name: str
) -> tuple[tuple[str, ...], str, _IssuerHints]:
    if fixed_markets := _FIXED_SUBJECT_MARKETS.get(domain):
        return fixed_markets, "commentary", ()
    markets = _mkts(subject, _SUBJECT_DEFAULT_MARKETS[domain])
    category = _ecat(subject)
    hints: _IssuerHints = ()
    match: re.Match[str] | None
    if domain == "creditsightsmail.com":
        markets, category = _creditsights_subject(subject, display_name, markets, category)
    elif domain == "spglobal.com":
        markets, category = _sp_subject(subject, markets)
    elif domain == "moodys.com":
        match = _MOODYS_RE.match(subject.strip())
        hints = (_nws(match["issuer"]).rstrip(".,"),) if match else ()
        category = "rating_action"
    elif domain == "fitchratings.com":
        match = _FITCH_RE.match(_nws(subject))
        hints = (_nws(match[1]),) if match else ()
        category = "rating_action" if hints or category == "rating_action" else "commentary"
    elif domain == "morganstanley.com":
        hints = tuple(dict.fromkeys(_BL_RE.findall(subject)))
        lower_subject = subject.lower()
        for keyword, tagged_markets, tagged_category in _MS_SUBJECT_RULES:
            if keyword in lower_subject:
                markets, category = tagged_markets, tagged_category or category
                break
    return markets, category, hints


def parse_vendor_email(
    email: sanitize.SanitizedEmail,
    *,
    shared_excerpt_permitted: bool = False,
    display_name: str = "",
) -> tuple[ParsedVendorStory, ...]:
    """Parse a SanitizedEmail into deterministic atomic ParsedVendorStory records."""
    return _parse_vendor_email(email, shared_excerpt_permitted, display_name, {}, None)


def _parse_vendor_email(
    email: sanitize.SanitizedEmail,
    shared_excerpt_permitted: bool,
    display_name: str,
    line_links: Mapping[int, str],
    subject_link: str | None,
) -> tuple[ParsedVendorStory, ...]:
    dom = email.sender_domain.strip().lower()
    if dom not in VENDOR_FAMILY_BY_DOMAIN:
        raise ValueError("Unknown vendor domain")
    fam, pub = VENDOR_FAMILY_BY_DOMAIN[dom], _utc_sec(email.date_utc)
    sha16 = compute_msg_sha16(email.message_id, dom, pub, email.subject, email.body_text.encode())
    if dom != _BBG_DOMAIN:
        markets, category, hints = _subject_metadata(dom, email.subject, display_name)
        urls = email.portal_urls
        url = urls[0] if len(urls) == 1 else None
        return (
            ParsedVendorStory(
                make_item_key(sha16, 0),
                dom,
                fam,
                _nws(email.subject) or f"{fam} update",
                "",
                pub,
                url,
                markets,
                category,
                hints,
                (),
                email.attachments_omitted,
            ),
        )

    linked_drafts = _parse_bbg(email.subject, email.body_text, line_links, subject_link)
    out: list[ParsedVendorStory] = []
    for idx, (title, body, markets, category, hints, dates), url in linked_drafts:
        summary = _nws(body)[: sanitize.SUMMARY_LIMIT] if shared_excerpt_permitted else ""
        out.append(
            ParsedVendorStory(
                make_item_key(sha16, idx),
                dom,
                fam,
                _nws(title) or f"{fam} update",
                summary,
                pub,
                url,
                markets,
                category,
                hints,
                dates,
                email.attachments_omitted,
            )
        )
    return tuple(out)


def parse_vendor_envelope(
    raw: bytes,
    *,
    expected_domain: str | None = None,
    filename: str | None = None,
    shared_excerpt_permitted: bool = False,
) -> tuple[ParsedVendorStory, ...]:
    """Sanitize an import_envelope/1 payload and parse its vendor stories."""
    san = sanitize.parse_import_envelope(raw, expected_domain=expected_domain, filename=filename)
    display_name = ""
    line_links: dict[int, str] = {}
    subject_link = None
    is_bloomberg_with_links = san.sender_domain == _BBG_DOMAIN and bool(san.portal_urls)
    if is_bloomberg_with_links or san.sender_domain == "creditsightsmail.com":
        # The sanitizer already validated this envelope and its base64 value.
        eml = base64.b64decode(json.loads(raw)["raw_eml_b64"], validate=True)
        if is_bloomberg_with_links:
            line_links, subject_link = _vendor_line_links(eml, san)
        else:
            header = BytesHeaderParser(policy=email.policy.default).parsebytes(eml).get("From")
            if pairs := getaddresses([str(header or "")]):
                display_name = _nws(pairs[0][0])
    return _parse_vendor_email(
        san, shared_excerpt_permitted, display_name, line_links, subject_link
    )
