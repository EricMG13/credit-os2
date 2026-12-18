"""Outbound search leak guard and host-constructed public query builders."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable, Sequence
from html import unescape
from typing import TypedDict, Unpack
from urllib.parse import unquote, unquote_plus

from deploy_workflow.intel.sanitize import APPROVED_PORTAL_HOSTS
from deploy_workflow.intel.windows import DateWindow

_PULSE_RAW = (
    "Leveraged Loans|High Yield Bonds|Investment Grade|CLOs|Private Credit|Rates & Macro|"
    "Primary Issuance|Distressed & LME|Aerospace and defence|Airlines|Autos|Banks|"
    "Building materials|Business services|Chemicals|Construction|Consumer goods|Energy|"
    "Food|Gaming|Healthcare|Industrials|Insurance|Leisure|Media|Metals and mining|"
    "Oil and gas|Packaging|Paper and forest|Pharma|Real estate|Retail|Shipping|Sovereigns|"
    "Technology|Telecoms|Transport|Utilities|SEC|FCA|ESMA|EBA|ECB|Federal Reserve|"
    "Bank of England|OCC|FDIC|FINRA|CFTC|DOJ|FTC|CMA"
)
_PILLARS_RAW = (
    "Ratings|Capital structure & LME|Liquidity & refinancing|M&A & disposals|"
    "Earnings & guidance|Covenants & legal|Regulatory & litigation|Management & governance"
)
_SW = "a|an|and|are|as|at|be|by|for|from|in|into|is|it|of|on|or|that|the|to|was|were|with"
PULSE_ALLOWED_LABELS: frozenset[str] = frozenset(_PULSE_RAW.split("|"))
CPNEWS_ALLOWED_PILLARS: frozenset[str] = frozenset(_PILLARS_RAW.split("|"))
BLOCKED_PORTAL_HOST = "blocked_portal_host"
_STOPWORDS: frozenset[str] = frozenset(_SW.split("|"))
_BL_RE = re.compile(r"(?i)(?<![a-z0-9])bl[\s_-]?\d{7}(?![a-z0-9])")
_NA_RE, _WS_RE = re.compile(r"[\W_]+"), re.compile(r"\s+")
_EMAIL_RE = re.compile(r"[^\s@<>]+@[^\s@<>]+\.[A-Za-z0-9-]{2,}")
_DOT_VARIANTS = str.maketrans({"\u3002": ".", "\uff61": ".", "\u2024": "."})
_PRIV_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:(?i:MNPI|Debtdomain|Private[\s_-]+investor|desk[\s_-]+is[\s_-]+private)|LOR)"
    r"(?![A-Za-z0-9])"
)


class _CpnewsOpts(TypedDict, total=False):
    allowed_pillars: Collection[str] | None
    private_names: Iterable[str]
    protected_prose: Iterable[str]


def _strip_invisible(text: str, *, separator: str = "") -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    kept = "".join(
        ch if category[0] != "C" or ch in "\t\n\r" else separator
        for ch in nfkd
        if (category := unicodedata.category(ch))[0] != "M"
    )
    return unicodedata.normalize("NFKC", kept)


def _pnorm(text: str) -> str:
    return _NA_RE.sub(" ", _strip_invisible(text).casefold()).strip()


def _pnorm_views(text: str) -> tuple[str, ...]:
    return tuple(
        p for p in dict.fromkeys((_pnorm(text), _pnorm(_strip_invisible(text, separator=" ")))) if p
    )


def _nfkc(text: str) -> str:
    """NFKC with the ideographic and halfwidth full stops read as the ASCII dot."""
    return unicodedata.normalize("NFKC", text).translate(_DOT_VARIANTS)


def _views(text: str) -> tuple[str, ...]:
    base = _nfkc(text)
    cur, raws, seen = [base], [base], {base}
    for _ in range(3):
        nxt = [_nfkc(fn(s)) for s in cur for fn in (unquote, unquote_plus, unescape)]
        if not (cur := [x for x in dict.fromkeys(nxt) if x not in seen]):
            break
        seen.update(cur)
        raws.extend(cur)
    ex = [
        x
        for v in raws
        for t in (v, _strip_invisible(v), _strip_invisible(v, separator=" "))
        for x in (t, _WS_RE.sub(" ", t).strip())
    ]
    return tuple(dict.fromkeys(x for x in ex if x))


def _match_pair(a: tuple[str, list[bool], str], b: tuple[str, list[bool], str]) -> bool:
    (st, ut, mt), (sp, up, mp) = a, b
    for i in range(max(0, len(st) - 11)) if len(sp) >= 12 else ():
        if any(ut[i : i + 12]) and (sub := st[i : i + 12]) in sp:
            idx = -1
            while (idx := sp.find(sub, idx + 1)) != -1:
                if any(up[idx : idx + 12]):
                    return True
    if len(mt) >= 12 and len(mp) >= 12 and any(mt[i : i + 12] in mp for i in range(len(mt) - 11)):
        return True
    t1, t2 = ([w for w in seg.split() if w not in _STOPWORDS] for seg in (mt, mp))
    return bool(set(zip(t1, t1[1:], t1[2:])) & set(zip(t2, t2[1:], t2[2:])))


def _has_prose(nvs: list[str], prose: Iterable[str], allowed_terms: Iterable[str]) -> bool:
    na = tuple(sorted({_pnorm(t) for t in allowed_terms if _pnorm(t)}, key=len, reverse=True))
    pat = re.compile(rf"(?<!\w)(?:{'|'.join(re.escape(a) for a in na)})(?!\w)") if na else None

    def uncov(s: str) -> tuple[str, list[bool], str]:
        cov = [ch != " " for ch in s]
        for m in pat.finditer(s) if pat else ():
            cov[m.start() : m.end()] = [False] * (m.end() - m.start())
        return s, cov, _WS_RE.sub(" ", pat.sub(" ", s)).strip() if pat else s

    ps = [uncov(p) for raw in prose for p in _pnorm_views(raw)]
    return bool(ps) and any(_match_pair(uncov(nv), p) for nv in nvs for p in ps)


def _portal_host_in(views: Iterable[str], portal_hosts: Iterable[str]) -> bool:
    hosts = [re.escape(h.strip().casefold()) for h in portal_hosts if h.strip()]
    if not hosts:
        return False
    pattern = re.compile(rf"(?<![a-z0-9-])(?:{'|'.join(hosts)})(?![a-z0-9-]|\.[a-z0-9])")
    return any(pattern.search(view.casefold()) for view in views)


def contains_portal_host(text: str) -> bool:
    """Apply the outbound guard's approved portal host boundary to a result field."""
    return _portal_host_in(_views(text), APPROVED_PORTAL_HOSTS)


def contains_protected_prose(
    text: str, protected_prose: tuple[str, ...], allowed_terms: Iterable[str] = ()
) -> bool:
    """Apply the shared prose screen to text returning from public research."""
    return bool(protected_prose) and _has_prose(
        list(dict.fromkeys(_pnorm(view) for view in _views(text))),
        protected_prose,
        allowed_terms,
    )


def check_outbound_text(
    text: str,
    *,
    private_names: Iterable[str] = (),
    protected_prose: Iterable[str] = (),
    portal_hosts: Iterable[str] = APPROVED_PORTAL_HOSTS,
    allowed_terms: Iterable[str] = (),
) -> str | None:
    """Return an explicit non-secret refusal reason if outbound text leaks protected data."""
    views = _views(text)
    nvs = list(dict.fromkeys(_pnorm(v) for v in views if _pnorm(v)))
    pn_hit = any(
        f" {pn} " in f" {nv} " for name in private_names for pn in _pnorm_views(name) for nv in nvs
    )
    checks = (
        (any(_BL_RE.search(v) for v in views), "blocked_bloomberg_loan_id"),
        (any(_EMAIL_RE.search(v) for v in views), "blocked_email_address"),
        (any(_PRIV_RE.search(v) for v in views), "blocked_private_marker"),
        (_portal_host_in(views, portal_hosts), BLOCKED_PORTAL_HOST),
        (pn_hit, "blocked_private_name"),
        (_has_prose(nvs, protected_prose, allowed_terms), "blocked_protected_prose"),
    )
    return next((reason for hit, reason in checks if hit), None)


def build_pulse_queries(
    labels: Sequence[str], window: DateWindow, *, allowed_labels: Collection[str] | None = None
) -> tuple[str, ...]:
    """Build host-constructed Pulse queries strictly from closed enum labels + ISO dates."""
    if window.from_date > window.to_date:
        raise ValueError("invalid date window")
    al, d, out = allowed_labels, f"{window.from_date.isoformat()} {window.to_date.isoformat()}", []
    vocab = PULSE_ALLOWED_LABELS if al is None else (PULSE_ALLOWED_LABELS & frozenset(al))
    for raw in labels:
        if not (lbl := _WS_RE.sub(" ", raw.strip())) or lbl not in vocab:
            raise ValueError("unapproved pulse label")
        if check_outbound_text(q := f"{lbl} {d}"):
            raise ValueError("outbound query blocked")
        out.append(q)
    return tuple(out)


def build_cpnews_queries(
    issuer_name: str,
    aliases: Sequence[str],
    pillars: Sequence[str],
    window: DateWindow,
    **opts: Unpack[_CpnewsOpts],
) -> tuple[str, ...]:
    """Build host-constructed CP-NEWS queries strictly from public issuer terms + dates."""
    if window.from_date > window.to_date or not (ci := _WS_RE.sub(" ", issuer_name.strip())):
        raise ValueError("invalid query window or empty issuer_name")
    ap = opts.get("allowed_pillars")
    vocab = CPNEWS_ALLOWED_PILLARS if ap is None else (CPNEWS_ALLOWED_PILLARS & frozenset(ap))
    ps = [_WS_RE.sub(" ", p.strip()) for p in pillars]
    if any(not p or p not in vocab for p in ps):
        raise ValueError("unapproved credit pillar")
    al = [_WS_RE.sub(" ", a.strip()) for a in aliases if a.strip()]
    terms = " ".join([ci, *al])
    date_suffix = f"{window.from_date.isoformat()} {window.to_date.isoformat()}"
    prefixes = tuple(f"{terms} {p}" for p in ps) if ps else (terms,)
    queries = tuple(f"{prefix} {date_suffix}" for prefix in prefixes)
    pn = tuple(opts.get("private_names", ()))
    pp = tuple(opts.get("protected_prose", ()))
    ok = (ci, *al, *ps)
    for prefix, query in zip(prefixes, queries, strict=True):
        if check_outbound_text(query, private_names=pn) or check_outbound_text(
            prefix, private_names=pn, protected_prose=pp, allowed_terms=ok
        ):
            raise ValueError("outbound query blocked")
    return queries
