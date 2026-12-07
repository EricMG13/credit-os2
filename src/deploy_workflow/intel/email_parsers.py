"""Deterministic 11-hostname vendor email parsers and 27-category LFI lookup."""

from __future__ import annotations

import base64
import calendar
import email.policy
import hashlib
import json
import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Mapping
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
_TAG_RE = _rc(r"#([A-Za-z][A-Za-z0-9_]{1,30})")
_ISO_RE = _rc(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_DMY_RE = _rc(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\b")
_MDY_RE = _rc(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b")
_BORR_RE = _rc(r"(?im)^[ \t]*Borrower\s*:\s*([^\n]+)$")
_RCNB_RE = _rc(r"^(?:\[[RCNB]\]|[RCNB]\s*[:|\-\u2013])\s*\S")
_NUM_RE = _rc(r"^\d+\.\s+\S")
_BNP_RE = _rc(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\s+(\d{2})[·:.](\d{2})\s+(?:GMT|UTC)\b")
_BNP_DIGEST_RE = _rc(r"\b(?:credit|markets)\s*360\b", re.IGNORECASE)
_DATE_LABELS = (
    r"(?:Commitment Deadline|Global Lender Call|Lender Call|Pricing(?: Date)?|Closing(?: Date)?|"
    r"Books Close|Deadline|Due Date)"
)
_DATE_LBL_RE = _rc(
    rf"(?i)\b({_DATE_LABELS})\b\s*[:\-]\s*([^\n;)]+?)"
    rf"(?=\s*,\s*{_DATE_LABELS}\b|[;)]|$)"
)
_ISSUER_WORD = r"[A-Z][A-Za-z0-9]*(?:[-'’][A-Za-z0-9]+)*"
_ISSUER_NAME = rf"{_ISSUER_WORD}(?: (?:{_ISSUER_WORD}|&|of|the))*"
_ISSUER_NAME_RE = _rc(_ISSUER_NAME)
_BBG_DEAL = (
    rf"(?P<issuer>{_ISSUER_WORD}(?:\s+{_ISSUER_WORD})*)\s+(?:EUR|USD|GBP)\s+\d+(?:\.\d+)?m\s+"
)
_BBG_DATE_VALUE = "|".join(pat.pattern for pat in (_ISO_RE, _DMY_RE, _MDY_RE))
_BBG_DATE_FIELD = rf"(?:\s+\(\s*(?P<date>(?i:{_DATE_LABELS})\s*[:-]\s*(?:{_BBG_DATE_VALUE}))\s*\))?"
_BBG_DOMAIN = "bloomberg.net"
_BBG_SECTIONS = {
    "LOANS IN MARKET": ((_LL, _PI), _rc(rf"{_BBG_DEAL}(?i:TLB){_BBG_DATE_FIELD}")),
    "BONDS IN MARKET": ((_HY, _PI), _rc(rf"{_BBG_DEAL}(?i:(?:senior\s+)?notes){_BBG_DATE_FIELD}")),
}
_AXE_RE = _rc(
    r"(?i)(?:\b(?:bid\s*/\s*ask(?:\s*/\s*size)?|bid\s*\|\s*ask|axe\s*:|axe\s+sheet|"
    r"bid\s*:\s*\d|ask\s*:\s*\d)|\b\d{2,3}\.\d{1,4}\s*/\s*\d{2,3}\.\d{1,4}\b|"
    r"\b\d{2,3}\s*/\s*\d{2,3}\s*\|\s*\d+(?:\.\d+)?\s*(?:mm|m|k)\b)"
)
_MOODYS_RE = _rc(
    r"(?i)^(?:Rating\s+Action\s*:\s*)?Moody'?s\s+(?:Ratings\s+|Investors\s+Service\s+)?"
    r"(?:assigns\s+\S+\s+to\s+|places\s+on\s+review\s+|(?P<verb>[A-Za-z-]+)\s+)"
    r"(?P<issuer>[^;]+?)(?:'s|\u2019s|\s+(?:rating|CFR|senior|outlook)\b|;|$)"
)
_FITCH_RE = _rc(
    r"(?i)^(?:Fitch(?:\s+Ratings)?\s+)?(?:Affirms|Upgrades|Downgrades|Assigns|Revises|"
    r"Withdraws|Places)\s+([A-Z][A-Za-z0-9&.,'() -]{1,80}?)(?=\s+(?:at|to|on|'s|\u2019s)\b|$)"
)
_FITCH_HEADING_RE = _rc(
    r"^(?i:Fitch(?: Ratings)? (?:Affirms|Upgrades|Downgrades|Assigns|Revises)) "
    rf"(?P<issuer>{_ISSUER_NAME}) "
    r"(?i:at|to) ['‘]?(?:AAA|AA|A|BBB|BB|B|CCC|CC|C|RD|D)[+-]?['’]?$"
)
_LFI_RE = _rc(
    rf"(?i)^(?:\[(?P<bcat>{_LFI_ALT})\]\s*[:|\-\u2013\u2014]?\s*(?P<brest>.*)|"
    rf"(?P<ccat>{_LFI_ALT})\s*[:|\-\u2013\u2014]\s+(?P<crest>\S.*)|(?P<scat>{_LFI_ALT})\s*)$"
)
_SECTION_REST = r"\b(?:\s*[:-]\s*(?P<rest>\S.*)?)?$"
_RBC_RE = _rc(
    r"(?i)^(?P<sec>\u20ac\s*Corps|EUR\s*Corps|Hybrids|\u20ac\s*Snr\s*Fins|EUR\s*Snr\s*Fins|"
    r"\u20ac\s*T2/AT1|T2/AT1|\u00a3\s*Corps|GBP\s*Corps|\u00a3\s*Fins|GBP\s*Fins|"
    r"Loans|Rates)" + _SECTION_REST
)
_UBS_RE = _rc(
    r"(?i)^(?P<sec>Market\s+KPIs|KPIs|Rating\s+Actions|Primary|Secondary|"
    r"Headlines|Credit\s+News|Restructuring)" + _SECTION_REST
)
_SP_RE = _rc(
    r"(?im)^(?P<k>Issuer|Entity|Company|Obligor|Rating\s+Type|Type|Rating\s+Action|"
    r"Action|Published|Date|Rating|Outlook|Sector|Summary|Rationale)\s*:\s*(?P<v>[^\r\n]*)$"
)
_SP_CARD_RE = _rc(
    r"(?im)^[ \t]*(?:Issuer|Entity|Company|Obligor|Rating\s+Type|Rating\s+Action)\s*:"
)
_SP_START = frozenset({"issuer", "entity", "company", "obligor"})


def _lines(text: str) -> list[str]:
    return _NL_RE.sub("\n", text).split("\n")


_MONTHS = {
    m.lower(): i for i in range(1, 13) for m in (calendar.month_abbr[i], calendar.month_name[i])
} | {"sept": 9}
_TAG_MKTS = {
    k: MARKETS[int(v)]
    for k, v in _kv(
        "leveragedloans=0 loans=0 ll=0 highyield=1 hy=1 investmentgrade=2 ig=2 corps=2 clo=3 "
        "clos=3 privatecredit=4 directlending=4 rates=5 macro=5 primary=6 primaryissuance=6 "
        "newissue=6 distressed=7 lme=7 specialsits=7"
    ).items()
}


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
_RBC_R = (
    (("hybrid", "t2", "at1"), (_HY, _IG), ""),
    (("loan",), (_LL,), ""),
    (("rate",), (_RM,), ""),
)
_UBS_R = (
    (("rating",), (_LL, _HY), "rating_action"),
    (("primary",), (_LL, _PI), "primary_issuance"),
    (("restruct",), (_LL, _HY), "default_lme"),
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


type _Meta = tuple[tuple[str, ...], tuple[tuple[str, str], ...], str, str | None]
type _Draft = tuple[str, str, tuple[str, ...], str, _Meta]
type _Rules = tuple[tuple[tuple[str, ...], tuple[str, ...], str], ...]
_EMPTY: _Meta = ((), (), "", None)


def _d(t: str, b: str, m: tuple[str, ...], c: str = "commentary", x: _Meta = _EMPTY) -> _Draft:
    return (t, b, m, c, x)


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


def _parse_dt(text: str, *, date_only: bool = False) -> str:
    if not date_only and (iso_ts := _utc_sec(text)):
        return iso_ts
    if not date_only and (m := _BNP_RE.search(text)) and (mo := _MONTHS.get(m[2].lower())):
        with suppress(ValueError):
            dt = datetime(int(m[3]), mo, int(m[1]), int(m[4]), int(m[5]), tzinfo=UTC)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    for pat, yi, mi, di in ((_ISO_RE, 1, 2, 3), (_DMY_RE, 3, 2, 1), (_MDY_RE, 3, 1, 2)):
        if (m := pat.search(text)) and (
            mo := int(m[2]) if pat is _ISO_RE else _MONTHS.get(m[mi].lower())
        ):
            with suppress(ValueError):
                iso = date(int(m[yi]), mo, int(m[di])).isoformat()
                return iso if date_only else f"{iso}T00:00:00Z"
    return ""


def _cdates(text: str) -> tuple[tuple[str, str], ...]:
    ok = (
        (d, _nws(m[1]))
        for ln in _lines(text)
        for m in _DATE_LBL_RE.finditer(ln)
        if (d := _parse_dt(m[2], date_only=True))
    )
    return tuple(dict.fromkeys(ok))


def _ecat(text: str) -> str:
    return next((c for c, pat in _ECATS if pat.search(text)), "commentary")


def _mkts(text: str, default: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(lbl for lbl, pat in _MKTS if pat.search(text)) or default


def _group_by(text: str, pat: re.Pattern[str]) -> list[list[str]]:
    groups: list[list[str]] = []
    for s in filter(None, map(str.strip, _lines(text))):
        if pat.match(s):
            groups.append([s])
        elif groups:
            groups[-1].append(s)
    return groups


def _sec_d(
    text: str, pat: re.Pattern[str], rules: _Rules, dm: tuple[str, ...]
) -> tuple[_Draft, ...]:
    secs: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    for s in filter(None, map(str.strip, _lines(text))):
        if m := pat.match(s):
            current = None
            if rest := m["rest"]:
                current = [rest]
                secs.append((_nws(m["sec"]), current))
        elif current is not None:
            current.append(s)
    out: list[_Draft] = []
    for sec, lns in secs:
        lo, txt = sec.lower(), "\n".join(lns)
        mk, ec = next(((mk, ec) for kws, mk, ec in rules if any(k in lo for k in kws)), (dm, ""))
        out.append(_d(sec, txt, mk, ec or _ecat(txt)))
    return tuple(out)


def _lfi_cat(m: re.Match[str] | None) -> str:
    raw = (m["bcat"] or m["ccat"] or m["scat"] or "Insight").lower() if m else "insight"
    return _LFI_LO.get(raw, "Insight")


def _parse_lfi(subj: str, body: str) -> tuple[_Draft, ...]:
    def borrower_hints(text: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys(filter(None, map(_nws, _BORR_RE.findall(text)))))

    def draft(title: str, category: str, text: str, hints: tuple[str, ...]) -> _Draft:
        mkts, ecat = LFI_CATEGORY_MAP[category]
        return _d(title, text or subj, mkts, ecat, (hints, _cdates(text), "", None))

    groups = _group_by(body, _LFI_RE)
    out: list[_Draft] = []
    for group in groups:
        text = "\n".join(group)
        hints = borrower_hints(text)
        if len(hints) == 1 and _ISSUER_NAME_RE.fullmatch(hints[0]):
            category = _lfi_cat(_LFI_RE.match(group[0]))
            out.append(draft(f"{category}: {hints[0]}", category, text, hints))
    if out:
        return tuple(out)
    category_match = _LFI_RE.match(subj.strip()) or (
        _LFI_RE.match(groups[0][0]) if groups else None
    )
    return (draft(subj, _lfi_cat(category_match), body, borrower_hints(body)),)


def _parse_cs(subj: str, body: str, dn: str, _pub: str) -> tuple[_Draft, ...]:
    dn_lo, sj_lo = dn.lower(), subj.lower()
    if "levfininsights" in dn_lo or "lfi" in dn_lo or "levfininsights" in sj_lo:
        return _parse_lfi(subj, body)
    if "covenant review" in dn_lo or "covenant review" in sj_lo:
        return (_d(subj, body or subj, (_LL, _HY), "covenant"),)
    if groups := _group_by(body, _RCNB_RE):
        return tuple(
            _d(g[0][:140], t := "\n".join(g), _mkts(t, (_LL, _HY)), _ecat(t)) for g in groups
        )
    full = f"{subj}\n{body}"
    return (_d(subj, body or subj, _mkts(full, (_LL, _HY)), _ecat(full)),)


def _parse_sp(subj: str, body: str, _dn: str, epub: str) -> tuple[_Draft, ...]:
    sj_lo = subj.lower()
    if "research update" in sj_lo or "full analysis" in sj_lo:
        return (_d(subj, body or subj, _mkts(f"{subj}\n{body}", (_HY, _IG)), "commentary"),)
    if "ratings alert" not in sj_lo and not _SP_CARD_RE.search(body):
        return (_d(subj, body or subj, _mkts(f"{subj}\n{body}", (_IG, _HY))),)
    cards, cur, lk = list[dict[str, str]](), dict[str, str](), ""
    for s in filter(None, map(str.strip, _lines(body))):
        if s == "---" and cur:
            cards, cur, lk = [*cards, cur], {}, ""
        elif m := _SP_RE.match(s):
            if (k := _nws(m["k"]).lower()) in _SP_START and cur:
                cards, cur = [*cards, cur], {}
            cur[k], lk = _nws(m["v"]), k
        elif cur:
            field = lk if lk in {"summary", "rationale"} else "continuation"
            cur[field] = _nws(f"{cur.get(field, '')} {s}")
    out: list[_Draft] = []
    for c in [*cards, cur] if cur else cards:
        g = c.get
        iss = next((c[k] for k in _SP_START if g(k)), "")
        rt, act = g("rating type") or g("type") or "", g("action") or g("rating action") or ""
        pub = _parse_dt(g("published") or g("date") or "") or epub
        comp = f"{_nws(iss).lower()}\0{pub}\0{_nws(rt).lower()}\0{_nws(act).lower()}".encode()
        src = g("summary") or g("rationale") or f"{iss} {rt} {act}".strip()
        src = _nws(f"{src} {g('continuation', '')}")
        ttl = f"{iss}: {act}" if iss and act else (iss or subj)
        mk = _mkts(f"{g('sector', '')} {src}", (_HY, _IG))
        meta: _Meta = ((iss,) if iss else (), (), pub, hashlib.sha256(comp).hexdigest()[:12])
        out.append(_d(ttl, src, mk, "rating_action", meta))
    return tuple(out) or (_d(subj, body or subj, (_HY,)),)


def _parse_moodys(subj: str, _body: str, _dn: str, _pub: str) -> tuple[_Draft, ...]:
    m = _MOODYS_RE.match(subj.strip())
    meta: _Meta = ((_nws(m["issuer"]).rstrip(".,"),) if m else (), (), "", None)
    return (_d(subj, subj, _mkts(subj, (_HY, _LL)), "rating_action", meta),)


def _parse_fitch_sol(subj: str, body: str, _dn: str, epub: str) -> tuple[_Draft, ...]:
    rows: list[tuple[str, str]] = []
    for line in _lines(body):
        fields = [field.strip() for field in line.split("\u00b7")]
        if len(fields) != 5 or not all(fields):
            continue
        _, category, raw_date, _, kind = fields
        if any(pat.fullmatch(raw_date) for pat in (_ISO_RE, _DMY_RE, _MDY_RE)) and (
            pub := _parse_dt(raw_date)
        ):
            rows.append((f"{category} {kind}", pub))
    context = " ".join(category for category, _ in rows)
    pub = rows[0][1] if len(rows) == 1 else epub
    markets = _mkts(context, (_RM, _HY) if rows else (_RM,))
    return (_d(subj, body or subj, markets, _ecat(context), ((), (), pub, None)),)


def _parse_fitch_rat(subj: str, body: str, _dn: str, _pub: str) -> tuple[_Draft, ...]:
    out: list[_Draft] = []
    for group in _group_by(body, _FITCH_HEADING_RE):
        title, text = group[0], "\n".join(group)
        if heading := _FITCH_HEADING_RE.fullmatch(title):
            meta: _Meta = ((heading["issuer"],), (), "", None)
            out.append(_d(title, text, _mkts(text, (_IG, _HY)), "rating_action", meta))
    if out:
        return tuple(out)
    ctx = f"{subj}\n{body}"
    issuer = (_nws(m[1]),) if (m := _FITCH_RE.match(_nws(subj))) else ()
    ec = "rating_action" if (issuer or _ecat(ctx) == "rating_action") else "commentary"
    return (_d(subj, body or subj, _mkts(ctx, (_IG, _HY)), ec, (issuer, (), "", None)),)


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
) -> tuple[tuple[_Draft, str | None], ...]:
    section = None
    out: list[tuple[_Draft, str | None]] = []
    for index, line in enumerate(map(str.strip, _lines(body))):
        heading_text = line.removesuffix(":").rstrip().upper()
        heading = _BBG_SECTIONS.get(heading_text)
        if heading is not None:
            section = heading
            continue
        if section is None:
            continue
        markets, row_pattern = section
        row = row_pattern.fullmatch(line)
        if row is None:
            continue
        date_field = row["date"]
        dates = _cdates(date_field or "")
        if date_field and not dates:
            continue
        meta: _Meta = ((_nws(row["issuer"]),), dates, "", None)
        out.append((_d(line[:140], line, markets, "primary_issuance", meta), links.get(index)))
    if out:
        return tuple(out)
    text = body or subj
    meta = (tuple(dict.fromkeys(_BL_RE.findall(text))), _cdates(text), "", None)
    url = subject_link if section is None else None
    return ((_d(subj, text, _mkts(text, (_LL, _HY)), _ecat(text), meta), url),)


def _parse_rbc(subj: str, body: str, _dn: str, _pub: str) -> tuple[_Draft, ...]:
    fb = _d(subj, body or subj, _mkts(f"{subj}\n{body}", (_IG,)), _ecat(f"{subj}\n{body}"))
    return _sec_d(body, _RBC_RE, _RBC_R, (_IG,)) or (fb,)


def _strip_axe(body: str) -> str:
    return "\n".join(ln for ln in _lines(body) if not _AXE_RE.search(ln))


def _parse_ms(subj: str, body: str, _dn: str, _pub: str) -> tuple[_Draft, ...]:
    clean, sj_lo = _strip_axe(body), subj.lower()
    hints = tuple(dict.fromkeys(_BL_RE.findall(f"{subj}\n{body}")))
    meta: _Meta = (hints, _cdates(clean), "", None)
    for kw, mk, ec in (
        ("special sit", (_DL,), "default_lme"),
        ("loan primary", (_LL, _PI), "primary_issuance"),
        ("spg", (_CLO,), _ecat(clean)),
        ("pricing sheet", (_IG, _HY), "primary_issuance"),
    ):
        if kw in sj_lo:
            return (_d(subj, clean or subj, mk, ec, meta),)
    text = clean or subj
    return (_d(subj, text, _mkts(text, (_LL, _HY)), _ecat(text), meta),)


def _parse_ubs(subj: str, body: str, _dn: str, _pub: str) -> tuple[_Draft, ...]:
    c = _strip_axe(body)
    return _sec_d(c, _UBS_RE, _UBS_R, (_LL, _HY)) or (_d(subj, c or subj, (_LL, _HY), _ecat(c)),)


def _parse_bnp(subj: str, body: str, _dn: str, epub: str) -> tuple[_Draft, ...]:
    cards, ct, cts, clns = list[_Draft](), "", "", list[str]()
    is_digest = _BNP_DIGEST_RE.search(subj) is not None

    def flush(title: str, pub: str) -> None:
        txt = "\n".join(clns) or title or subj
        tags = [_TAG_MKTS[t.lower()] for t in _TAG_RE.findall(txt) if t.lower() in _TAG_MKTS]
        mk = tuple(dict.fromkeys(tags)) or _mkts(txt, (_IG, _HY))
        cards.append(_d(title or subj, txt, mk, _ecat(txt), ((), (), pub, None)))

    for s in map(str.strip, _lines(body)):
        if not s:
            if cts and clns:
                flush(ct or subj, cts)
                ct, cts, clns = "", "", []
        elif is_digest and _BNP_RE.fullmatch(s) and (ts := _parse_dt(s)):
            nxt = clns.pop() if cts and len(clns) > 1 and "#" not in clns[-1] else ""
            if cts:
                flush(ct, cts)
            ct, cts, clns = (nxt if cts else (clns[-1] if clns else "")), ts, []
        else:
            clns.append(s)
    if cts:
        flush(ct or subj, cts)
    elif clns:
        # Unstructured body prose can supply an excerpt, but is not a dated card's headline.
        flush(subj, epub)
    return tuple(cards) or (_d(subj, body or subj, (_IG, _HY)),)


def _parse_gs(subj: str, body: str, _dn: str, _pub: str) -> tuple[_Draft, ...]:
    if secs := _group_by(body, _NUM_RE):
        return tuple(
            _d(_nws(g[0])[:140], t := "\n".join(g), _mkts(t, (_LL, _HY)), _ecat(t)) for g in secs
        )
    return (_d(subj, body or subj, (_LL, _HY), _ecat(body)),)


_HANDLERS: Mapping[str, Callable[[str, str, str, str], tuple[_Draft, ...]]] = {
    "creditsightsmail.com": _parse_cs,
    "spglobal.com": _parse_sp,
    "moodys.com": _parse_moodys,
    "fitchsolutions.com": _parse_fitch_sol,
    "fitchratings.com": _parse_fitch_rat,
    "rbccm.com": _parse_rbc,
    "morganstanley.com": _parse_ms,
    "ubs.com": _parse_ubs,
    "bnpparibas.com": _parse_bnp,
    "mail.marquee.gs.com": _parse_gs,
}
_LINE_LINK_DOMAINS = frozenset(
    {
        _BBG_DOMAIN,
        "creditsightsmail.com",
        "fitchratings.com",
        "fitchsolutions.com",
        "mail.marquee.gs.com",
        "morganstanley.com",
        "rbccm.com",
        "ubs.com",
    }
)
_SECTION_PATTERNS = {"rbccm.com": _RBC_RE, "ubs.com": _UBS_RE}


def _filtered_vendor_links(
    drafts: tuple[_Draft, ...],
    email: sanitize.SanitizedEmail,
    line_links: Mapping[int, str],
    subject_link: str | None,
) -> tuple[tuple[_Draft, str | None], ...]:
    if not line_links and subject_link is None:
        return tuple((draft, None) for draft in drafts)
    rows: dict[tuple[str, str], list[int]] = defaultdict(list)
    section = _SECTION_PATTERNS.get(email.sender_domain)
    for index, line in enumerate(_lines(email.body_text)):
        if section and (match := section.fullmatch(line)) and match["rest"]:
            rows[(_nws(match["sec"]), match["rest"])].append(index)
        else:
            rows[(line[:140], line)].append(index)
    linked: list[tuple[_Draft, str | None]] = []
    for draft in drafts:
        title, text = draft[:2]
        if title == email.subject and text == email.body_text:
            url = subject_link
        else:
            # An identical row elsewhere in the body makes the association ambiguous.
            matches = rows.get((title, _lines(text)[0]), [])
            url = line_links.get(matches[0]) if len(matches) == 1 else None
        linked.append((draft, url))
    return tuple(linked)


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
    urls, ao, out = email.portal_urls, email.attachments_omitted, list[ParsedVendorStory]()
    if dom == _BBG_DOMAIN:
        linked_drafts = _parse_bbg(email.subject, email.body_text, line_links, subject_link)
    else:
        drafts = _HANDLERS[dom](email.subject, email.body_text, display_name, pub)
        if dom in _LINE_LINK_DOMAINS:
            linked_drafts = _filtered_vendor_links(drafts, email, line_links, subject_link)
        else:
            linked_drafts = tuple(
                (draft, urls[idx] if idx < len(urls) else (urls[0] if len(urls) == 1 else None))
                for idx, draft in enumerate(drafts)
            )
    for idx, ((ttl, bdy, mk, ec, (h, cd, dp, kidx)), u) in enumerate(linked_drafts):
        s = _nws(bdy)[: sanitize.SUMMARY_LIMIT] if shared_excerpt_permitted else ""
        k = make_item_key(sha16, kidx if kidx is not None else idx)
        t, p = _nws(ttl) or f"{fam} update", dp or pub
        out.append(ParsedVendorStory(k, dom, fam, t, s, p, u, mk, ec, h, cd, ao))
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
    d = ""
    eml = b""
    with suppress(ValueError, LookupError, UnicodeError):
        # Optional display-name lookup; sanitize already validated payload.
        obj: object = json.loads(raw.decode("utf-8"))
        if isinstance(obj, dict) and isinstance(b64 := obj.get("raw_eml_b64"), str):
            eml = base64.b64decode(b64.encode("ascii"), validate=True)
            hdr = BytesHeaderParser(policy=email.policy.default).parsebytes(eml).get("From")
            if pairs := getaddresses([str(hdr or "")]):
                d = _nws(pairs[0][0])
    links, subject_link = (
        _vendor_line_links(eml, san)
        if san.sender_domain in _LINE_LINK_DOMAINS and san.portal_urls
        else ({}, None)
    )
    return _parse_vendor_email(san, shared_excerpt_permitted, d, links, subject_link)
