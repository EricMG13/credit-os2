"""Hardened RFC 5322 / import_envelope/1 email sanitizer and portal URL hygiene."""

from __future__ import annotations

import base64
import email
import email.policy
import ipaddress
import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email import errors as _ee
from email.headerregistry import AddressHeader
from email.message import Message
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit, urlunsplit

IMPORT_MAX_BODY, MAX_RAW_EML_BYTES, SUMMARY_LIMIT = 2_097_152, 1_500_000, 300
_MAX_MIME_DEPTH = 50
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _ws(raw: str) -> frozenset[str]:
    return frozenset(raw.split())


ALLOWED_VENDOR_DOMAINS = _ws(
    "creditsightsmail.com spglobal.com moodys.com fitchsolutions.com fitchratings.com "
    "bloomberg.net rbccm.com morganstanley.com ubs.com bnpparibas.com mail.marquee.gs.com"
)
ALLOWED_MAILBOX_FOLDERS = _ws("Creditsight Bloomberg Moody's S&P Market Inbox")
APPROVED_PORTAL_HOSTS = _ws(
    "app.creditsights.com www.creditsights.com levfininsights.com www.capitaliq.spglobal.com "
    "www.spglobal.com www.moodys.com ratings.moodys.com www.fitchratings.com "
    "www.fitchsolutions.com blinks.bloomberg.com www.bloomberg.com www.rbccm.com "
    "ny.matrix.ms.com www.morganstanley.com neo.ubs.com www.ubs.com "
    "globalmarkets.bnpparibas.com marquee.gs.com"
)
REASON_CODES = _ws(
    "QUARANTINE_PRIVATE_MARKER QUARANTINE_SYNDTRAK QUARANTINE_INLINE_FORWARD "
    "QUARANTINE_NESTED_RFC822 QUARANTINE_DOMAIN_MISMATCH REJECT_MALFORMED_ENVELOPE "
    "REJECT_BINARY_MSG REJECT_UNATTESTED REJECT_OVERSIZE_ENVELOPE REJECT_OVERSIZE_EML "
    "REJECT_NESTING_DEPTH REJECT_SYMLINK REJECT_UNKNOWN_DOMAIN_DIR RECOVERED_INTERRUPTED_CLAIM"
)
_SAFE_PARAMS, _DOC_VAL_RE = frozenset({"docid", "id", "articleid"}), re.compile(r"[A-Za-z0-9_-]+")
_UNSAFE_PATH_RE = re.compile(r"""[@<>"'\x00-\x1f\x7f-\x9f]""")
_PRIV_RE = re.compile(
    r"(?i:\b(?:Debtdomain|desk\s*is\s*private|MNPI|Private\s*investor)\b)|\bLOR\b"
)
_FW_RE = re.compile(
    r"(?i)-----Original Message-----|Begin forwarded message:|"
    r"(?<!-)-{2,}+\s*Forwarded message\s*-{2,}"
)
_FW_LINE_RE = re.compile(
    r"(?i)^[ \t]*(?:(?P<start>From)|(?P<end>Sent|Date|Subject)|"
    r"(?P<address>Sender|To|Cc|Bcc|Reply-To)):"
)
_FW_HDR_RE = re.compile(r"(?im)^[ \t]*(From|Sender|Reply-To|To|Cc|Bcc):[ \t]*([^\r\n]*)\r?$")
_FW_SUBJ_RE = re.compile(r"(?i)\b(?:fw|fwd)\s*:")
_SPECIAL_SITS_RE = re.compile(r"(?i)\bspecial\s+(?:sits|situations)\b")
_DOM_RE = re.compile(
    r"(?i)@((?:[A-Za-z0-9-]+\.)+(?:[A-Za-z]{2,}|xn--[A-Za-z0-9-]{2,}))"
    r"(?![A-Za-z0-9-])"
)
_URL_RE = re.compile(r"(?i)(?:https?://|www\.)[^\s<>\"')\]]+")
_BLK_TAGS = _ws(
    "br p div tr td th li h1 h2 h3 h4 h5 h6 hr blockquote section article header footer "
    "table ul ol pre"
)
_HTML_ASCII_WHITESPACE = " \t\f\r\n"
_HTML_WHITESPACE_RUN_RE = re.compile(f"[{_HTML_ASCII_WHITESPACE}]+")
_UNICODE_SPACE_RE = re.compile("[\xa0\u1680\u2000-\u200a\u202f\u205f\u3000]")
_STUB_BODY_CHARS = 40
_STUB_BODY_RATIO = 4
_ZW_RE = re.compile(r"[\u200b-\u200d\u2060\ufeff]")

# Hangul default-ignorable fillers (Lo category, so Unicode C/M checks miss them).
HANGUL_FILLERS = frozenset("\u115f\u1160\u3164\uffa0")
_BODY_ZW_RE = re.compile(r"[\u200b-\u200d\u2060\ufeff\u115f\u1160\u3164\uffa0]")


def _decode_header_surrogates(text: str) -> str:
    """Decode ``surrogateescape`` bytes from raw non-ASCII headers as UTF-8."""
    if not any(0xDC80 <= ord(ch) <= 0xDCFF for ch in text):
        return text
    return text.encode("utf-8", errors="surrogateescape").decode("utf-8", errors="replace")


def strip_invisible(text: str, *, separator: str = "") -> str:
    """NFKC-fold and strip or replace combining marks, controls, format chars, and fillers."""
    nfkd = unicodedata.normalize("NFKD", text)
    kept = "".join(
        ch if (cat[0] != "C" or ch in "\t\n\r") and ch not in HANGUL_FILLERS else separator
        for ch in nfkd
        if (cat := unicodedata.category(ch))[0] != "M"
    )
    return unicodedata.normalize("NFKC", kept)


def _fold_for_screen(text: str) -> str:
    """NFKC-fold and strip invisible, combining, and filler characters (screen view only)."""
    return strip_invisible(text)


_BOIL_RE = re.compile(
    r"(?im)(?:\[EXTERNAL CONTENT(?:[^\[\]]|\[(?!EXTERNAL CONTENT))*+\]|"
    r"real time alert set for [^\n]+|"
    r"^[ \t]*Alert:[^\n]*?\bNEWS\b[ \t]*[-–—|:]?[ \t]*)"
)
_ROSTER_RE = re.compile(
    r"(?i)^[ \t]*(?:desk\s+roster|sales\s+contacts?|credit\s+sales|trading\s+desk)\s*:?\s*$"
)
_NAME_RE = re.compile(
    r"^[A-Z][A-Za-z'.]*(?:[\s,|/()-]+(?:of|and|the|for|in|at|de|van|von|[A-Z][A-Za-z'.]*)){1,6}$"
)
_DROP_LN_RE = re.compile(
    r"(?i)^(?:this (?:communication|message|e-?mail) is (?:intended|confidential)|"
    r"market abuse regulation|\bmar disclosure\b|please do not reply|unsubscribe|copyright|"
    r"desk\s+roster\b|(?:credit\s+sales|trading\s+desk)\s*:)"
)
_CONTACT_LABEL_PATTERN = r"(?:primary\s+)?(?:credit\s+)?(?:analyst|salesperson|contact)\s*:"
# A mid-line boundary requires punctuation. The underscore counts as punctuation.
_CONTACT_LABEL_RE = re.compile(rf"(?:^|(?<=[^\w\s]|_)\s*(?=[A-Z]))(?i:{_CONTACT_LABEL_PATTERN})")
_ROSTER_CONTACT_LABEL_RE = re.compile(_CONTACT_LABEL_PATTERN, re.IGNORECASE)
_ROSTER_ANNOTATION_RE = re.compile(r"\([^()]{0,40}\)")
_FOOTER_START_RE = re.compile(r"(?i)^(?:market abuse regulation|mar disclosure)\b")
_PHONE_RE = re.compile(
    r"(?i:(?<![\w-])(?:tel|telephone|phone|direct|mobile|cell|fax)\s*:\s*)"
    r"[+\d(][\d\s().-]{6,}"
)
_ROSTER_PHONE_RE = re.compile(
    r"(?i)(?<!\d)(?:\+\d{1,3}[\s.-])?(?:\(\d{2,4}\)[\s.-]?|"
    r"\d{2,4}[\s.-])[\d\s().-]{6,}(?!\d)"
)
# An address may use a fullwidth at-sign, a Unicode (IDN) domain or TLD, soft hyphens inside the
# domain, or an IP-literal domain; each is removed like the ASCII form (ANALYTICAL-Q-015).
_EMAIL_RE = re.compile(
    r"(?<![^\s@＠<>])[^\s@＠<>]+[@＠]"
    r"(?:(?:(?:[^\W_]|[-\u00ad])+[.\uff0e\u3002\u2024\uff61])+"
    r"(?:(?:[^\W\d_]|\u00ad){2,}|xn--[A-Za-z0-9-]{2,})(?![^\W_]|[-\u00ad])"
    r"|[\[\uff3b]\u00ad*(?:(?i:[I\uff29\uff49]\u00ad*[P\uff30\uff50]\u00ad*[v\uff36\uff56]\u00ad*"
    r"[6\uff16]\u00ad*[:\uff1a]))?"
    r"[0-9A-Fa-f\uff10-\uff19\uff21-\uff26\uff41-\uff46:.\uff1a\uff0e"
    r"\u3002\u2024\uff61\u00ad]+[\]\uff3d])"
)
_NORM_WS_RE = re.compile(r"[\s\xa0\u200b-\u200d\u2060\ufeff]+")
_FOLD_RE = re.compile(r"\r?\n([ \t])")
_WS_RE, _NL_RE = re.compile(r"[ \t]+"), re.compile(r"\n{3,}")
_NL_RAW_RE = re.compile(r"(?:\r?\n[ \t]*){3,}")
_BAD_D = (_ee.InvalidHeaderDefect, _ee.NonPrintableDefect, _ee.NonASCIILocalPartDefect)


class QuarantineError(ValueError):
    """Quarantined or rejected payload; never includes raw email prose."""

    def __init__(self, reason_code: str) -> None:
        if reason_code not in REASON_CODES:
            raise ValueError(f"Unknown quarantine reason_code: {reason_code}")
        self.reason_code = reason_code
        super().__init__(reason_code)


class _DepthLimitedMessage(Message):
    _depth = 0

    def attach(self, payload: Message | str) -> None:
        if isinstance(payload, _DepthLimitedMessage):
            # The parser attaches each child before descending into its contents.
            if self._depth >= _MAX_MIME_DEPTH:
                raise QuarantineError("REJECT_NESTING_DEPTH")
            payload._depth = self._depth + 1
        super().attach(payload)


_DEPTH_LIMITED_POLICY = email.policy.EmailPolicy(message_factory=_DepthLimitedMessage)


@dataclass(frozen=True)
class SanitizedEmail:
    """Sanitized vendor or run-local email ready for parsing or preview."""

    sender_domain: str
    mailbox_folder: str
    message_id: str
    date_utc: str
    subject: str
    body_text: str
    summary: str
    portal_urls: tuple[str, ...]
    attachments_omitted: int


def unwrap_and_validate_portal_url(url: str) -> str | None:
    """Unwrap Microsoft SafeLinks and enforce strict HTTPS + approved portal host."""
    cur, p, host, port = url.strip(" "), urlsplit(""), "", None
    for step in range(4):
        bad = not cur or len(cur) > 2048 or ";" in cur
        if bad or any(ord(c) < 0x20 or ord(c) == 0x7F or c.isspace() for c in cur):
            return None
        try:
            p = urlsplit(cur)
            port = p.port
        except ValueError:
            return None
        host = (p.hostname or "").lower()
        if p.scheme.lower() != "https" or "@" in p.netloc or port not in (None, 443):
            return None
        if step == 3 or not host.endswith(".safelinks.protection.outlook.com"):
            break
        cur = parse_qs(p.query, keep_blank_values=False).get("url", [""])[0].strip(" ")
    try:
        ipaddress.ip_address(host.strip("[]"))
        return None
    except ValueError:
        pass
    if (
        host not in APPROVED_PORTAL_HOSTS
        or ";" in p.path
        or _UNSAFE_PATH_RE.search(unquote(p.path))
    ):
        return None
    kept = [
        (k, v)
        for k, v in parse_qsl(p.query)
        if k.lower() in _SAFE_PARAMS and _DOC_VAL_RE.fullmatch(v)
    ]
    return urlunsplit(("https", f"{host}:{port}" if port else host, p.path, urlencode(kept), ""))


def _bad_d(obj: object) -> bool:
    return any(
        isinstance(d, _BAD_D)
        or (
            isinstance(d, _ee.ObsoleteHeaderDefect)
            and any(k in str(d) for k in ("route", "no content", "empty element"))
        )
        for d in getattr(obj, "defects", ())
    )


def _parse_hdr_doms(raw_msg: Message, msg: Message, hdr: str) -> list[str]:
    raw_vals: Sequence[object] = raw_msg.get_all(hdr, [])
    def_vals: Sequence[object] | None = None
    try:
        def_vals = msg.get_all(hdr, [])
    except ValueError:
        pass
    if def_vals is None or (hdr in ("Sender", "Return-Path") and len(raw_vals) > 1):
        raise QuarantineError("QUARANTINE_DOMAIN_MISMATCH")
    out: list[str] = []
    for raw_v, def_v in zip(raw_vals, def_vals, strict=True):
        unfolded = _FOLD_RE.sub(r"\1", str(raw_v))
        if not _bad_d(def_v) and hdr == "Return-Path" and unfolded.strip() == "<>":
            continue
        parsed: object = None
        try:
            parsed = email.policy.default.header_factory("From", unfolded)
        except ValueError:
            pass
        if _bad_d(def_v) or not isinstance(parsed, AddressHeader) or _bad_d(parsed):
            raise QuarantineError("QUARANTINE_DOMAIN_MISMATCH")
        addrs, ga = parsed.addresses, getaddresses([str(parsed)], strict=True)
        if (
            any(g.display_name is not None for g in parsed.groups)
            or not addrs
            or (hdr in ("Sender", "Return-Path") and len(addrs) != 1)
            or len(ga) != len(addrs)
            or any("@" not in a for _, a in ga)
            or any(not a.username or not a.domain or "@" not in a.addr_spec for a in addrs)
        ):
            raise QuarantineError("QUARANTINE_DOMAIN_MISMATCH")
        out.extend(a.domain.strip().lower() for a in addrs)
    return out


def _verify_domains(raw_msg: Message, msg: Message, expected: str | None, run_local: bool) -> str:
    f_doms = _parse_hdr_doms(raw_msg, msg, "From")
    if run_local:
        return f_doms[0] if f_doms else ""
    s_doms = _parse_hdr_doms(raw_msg, msg, "Sender")
    rp_doms = _parse_hdr_doms(raw_msg, msg, "Return-Path")
    exp = expected.lower() if expected is not None else None
    if len(set(f_doms)) != 1 or any(
        d not in ALLOWED_VENDOR_DOMAINS or d != f_doms[0] or (exp is not None and d != exp)
        for d in f_doms + s_doms + rp_doms
    ):
        raise QuarantineError("QUARANTINE_DOMAIN_MISMATCH")
    return f_doms[0]


def _collapse_source_wrap(data: str) -> str:
    """Source wrapping is whitespace within a rendered line: a run holding CR or LF is one space."""
    return _HTML_WHITESPACE_RUN_RE.sub(
        lambda run: " " if "\r" in run[0] or "\n" in run[0] else run[0], data
    )


class _HTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._forward_out: list[str] = []
        self._forward_fragments: list[str] = []
        self.links: list[str] = []
        self.skip: str = ""
        self._forward_boundary = ""
        self._forward_pre = False

    def _boundary(self, tag: str) -> None:
        if tag in _BLK_TAGS:
            self.out.append("\n")
        elif tag != "span":
            return
        self._flush_forward_fragments()
        if tag == "br":
            self._forward_out.append("\n")
            self._forward_boundary = ""
        elif tag in ("td", "th", "span"):
            if self._forward_boundary not in ("\n", "td", "th"):
                self._forward_boundary = tag
        elif tag in _BLK_TAGS:
            self._forward_boundary = "\n"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self.skip:
            return
        if t in ("script", "style"):
            self.skip = t
        elif t == "a":
            self.links.extend(v for k, v in attrs if k.lower() == "href" and v)
        else:
            self._boundary(t)
            if t == "pre":
                self._forward_pre = True

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self.skip or t in ("script", "style"):
            return
        if t == "pre":
            self._boundary(t)
        else:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self.skip:
            if t == self.skip:
                self.skip = ""
            return
        self._boundary(t)
        if t == "pre":
            self._forward_pre = False

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.out.append(data if self._forward_pre else _collapse_source_wrap(data))
            self._forward_fragments.append(data)

    def _flush_forward_fragments(self) -> None:
        if not self._forward_fragments:
            return
        data = "".join(self._forward_fragments)
        self._forward_fragments.clear()
        if not self._forward_pre:
            # Source wrapping is whitespace within a rendered line.
            data = _collapse_source_wrap(data)
            if self._forward_out and self._forward_out[-1] == "\n":
                data = data.lstrip(_HTML_ASCII_WHITESPACE)
                if not data:
                    return
        if boundary := self._forward_boundary:
            stripped = data.lstrip()
            if not stripped:
                return
            if _FW_LINE_RE.match(_fold_for_screen(stripped)):
                if not self._forward_out or not self._forward_out[-1].endswith("\n"):
                    self._forward_out.append("\n")
                data = stripped
            elif boundary == "\n":
                # Keep a paragraph boundary outside the forwarded header block.
                self._forward_out.append("\n\n")
            elif boundary in ("td", "th"):
                # A table row can put a header label and its value in separate cells.
                self._forward_out.append(" ")
            self._forward_boundary = ""
        self._forward_out.append(data)

    def forward_text(self) -> str:
        self._flush_forward_fragments()
        return "".join(self._forward_out)


def _decode_part(part: Message) -> str:
    raw = part.get_payload(decode=True)
    if not isinstance(raw, bytes):
        return str(raw or "")
    try:
        cs = part.get_content_charset() or "utf-8"
        return raw.decode(cs, errors="replace")
    except (LookupError, UnicodeError, ValueError):
        return raw.decode("utf-8", errors="replace")


def _extract_mime(msg: Message) -> tuple[str, str, str, list[str], int]:
    parts: dict[str, list[str]] = {"text/plain": [], "text/html": []}
    omitted = 0
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype.startswith("message/") or ctype == "text/rfc822-headers":
            raise QuarantineError("QUARANTINE_NESTED_RFC822")
        if part.is_multipart():
            continue
        if ctype not in parts or part.get_content_disposition() == "attachment":
            omitted += 1
        else:
            parts[ctype].append(_decode_part(part))
    html_out: list[str] = []
    forward_out: list[str] = []
    links: list[str] = []
    for chunk in parts["text/html"]:
        p = _HTML()
        p.feed(chunk)
        p.close()
        html_out.append("".join(p.out))
        forward_out.append(p.forward_text())
        links.extend(p.links)
    plain = "\n".join(p.strip() for p in parts["text/plain"] if p.strip())
    return plain, "\n".join(html_out), "\n".join(forward_out), links, omitted


def _strip_phone_tokens(
    line: str, in_roster: bool = False, *, masked_line: str | None = None
) -> str:
    matches = list(_PHONE_RE.finditer(line))
    if in_roster:
        matches.extend(_ROSTER_PHONE_RE.finditer(line))
    matches.sort(key=lambda match: (match.start(), -match.end()))
    if masked_line is not None:
        line = masked_line
    kept: list[str] = []
    cursor = 0
    for match in matches:
        if match.start() < cursor:
            continue
        kept.append(line[cursor : match.start()])
        cursor = match.end()
    if not kept:
        return line
    kept.append(line[cursor:])
    return "".join(kept)


def _is_roster_name(line: str, *, allow_single: bool = False) -> bool:
    if _NAME_RE.fullmatch(line):
        return True
    particles = {
        "and",
        "at",
        "da",
        "de",
        "del",
        "della",
        "der",
        "di",
        "du",
        "for",
        "in",
        "la",
        "le",
        "of",
        "st",
        "ten",
        "ter",
        "van",
        "von",
    }
    tokens = [token for token in re.split(r"[\s,|/()]+", line.strip()) if token]
    # A phone-like figure run can leave an opening parenthesis in the residual.
    min_tokens = 1 if allow_single and tokens == [line] else 2
    if not min_tokens <= len(tokens) <= 8:
        return False
    has_name = False
    for token in tokens:
        if token.casefold() in particles:
            continue
        pieces = re.split(r"[-'’.]+", token)
        if not all(piece and piece.isalpha() and piece[0].isupper() for piece in pieces):
            return False
        has_name = True
    return has_name


def _has_single_name_phone(line: str) -> bool:
    if _PHONE_RE.search(line):
        return True
    match = _ROSTER_PHONE_RE.search(line)
    if match is None:
        return False
    number = match[0]
    # Long, unmarked digit runs after one word can be forecast rows.
    return number.startswith(("+", "(")) or "-" in number or sum(map(str.isdecimal, number)) <= 11


def _is_roster_entry(line: str) -> bool:
    if _ROSTER_CONTACT_LABEL_RE.match(line) or _EMAIL_RE.search(line):
        return True
    # Mask annotations at their original offsets. Roster lines contain no newlines.
    masked_line = _ROSTER_ANNOTATION_RE.sub(
        lambda match: (
            match[0] if any(char.isdigit() for char in match[0]) else "\n" * len(match[0])
        ),
        line,
    )
    contact_removed = _strip_phone_tokens(line, True, masked_line=masked_line)
    residual = contact_removed.replace("\n", "").strip(" \t,;:<>.-—–|")
    if not residual:
        return True
    if len(residual) > 65:
        return False
    allow_single = masked_line != line or (contact_removed != line and _has_single_name_phone(line))
    return _is_roster_name(residual, allow_single=allow_single)


def _strip_contact_tail(line: str) -> str:
    if (label := _CONTACT_LABEL_RE.search(line)) is None:
        return line
    end = label.start()
    while end and (
        line[end - 1].isspace() or line[end - 1] in ",;|/(:—–" or line.endswith(" -", 0, end)
    ):
        end -= 1
    return line[:end]


def _clean_content_line(line: str, *, is_subject: bool) -> str:
    if _DROP_LN_RE.match(line):
        return ""
    phone_stripped = _strip_phone_tokens(_strip_contact_tail(line))
    email_stripped = _EMAIL_RE.sub("", phone_stripped)
    if not is_subject and email_stripped != phone_stripped:
        residual = email_stripped.strip(" \t,;:<>.-—–")
        if not residual or _is_roster_name(residual):
            return ""
    return _WS_RE.sub(" ", email_stripped).strip()


def _clean_body(raw_text: str, *, is_subject: bool = False) -> str:
    kept: list[str] = []
    in_roster, in_footer, blanks = False, False, 0
    spaced = _UNICODE_SPACE_RE.sub(" ", raw_text)
    cleaned = _URL_RE.sub("", _BOIL_RE.sub("", _BODY_ZW_RE.sub("", spaced)))
    for raw_ln in _NL_RAW_RE.sub("\n\n", cleaned).splitlines():
        if in_footer:
            continue
        if not (ln := _WS_RE.sub(" ", raw_ln).strip()):
            blanks = blanks + 1 if in_roster else 0
            in_roster = in_roster and blanks <= 1
            kept.append("")
        elif _ROSTER_RE.match(ln):
            in_roster, blanks = True, 0
        elif _FOOTER_START_RE.match(ln):
            if any(kept):
                in_footer = True
        else:
            blanks = 0
            if in_roster and _is_roster_entry(ln):
                continue
            in_roster = False
            if content := _clean_content_line(ln, is_subject=is_subject):
                kept.append(content)
    return _NL_RE.sub("\n\n", "\n".join(kept)).strip()


def _choose_body(plain_t: str, html_t: str) -> str:
    """Use the cleaned plain body unless it is empty or a stub beside a much longer HTML body."""
    plain = _clean_body(plain_t)
    if not plain_t or not plain:
        return _clean_body(html_t)
    html = _clean_body(html_t) if html_t else ""
    if len(_ws_free(plain)) < _STUB_BODY_CHARS and len(_ws_free(html)) >= _STUB_BODY_RATIO * len(
        _ws_free(plain)
    ):
        return html
    return plain


def _ws_free(text: str) -> str:
    return "".join(text.split())


def _clean_subject(raw_text: str) -> str:
    """Apply the body stripping rules to a subject while removing contact tokens in place."""
    return _clean_body(raw_text, is_subject=True)


def _inline_fwd_start(screen: str) -> int | None:
    separator = _FW_RE.search(screen)
    separator_start = separator.start() if separator else len(screen)
    # Keep the earliest active From line. Indented lines may fold into it
    # until an unindented address header starts the rest of the header block.
    candidate = None
    folding = False
    offset = 0
    for line in screen.splitlines(keepends=True):
        header = _FW_LINE_RE.match(line)
        if candidate is not None:
            if header and header.lastgroup == "end":
                return candidate
            if not (folding and line.startswith((" ", "\t")) and len(line.rstrip("\r\n")) > 1):
                folding = False
                if not (header and header.lastgroup == "address"):
                    candidate = None
        if candidate is None:
            if offset >= separator_start:
                break
            if header and header.lastgroup == "start":
                candidate, folding = offset, True
        offset += len(line)
    return separator_start if separator else None


def _check_inline_fwd_view(sender: str, subject: str, screen: str) -> None:
    start = _inline_fwd_start(screen)
    if start is None and not _FW_SUBJ_RE.search(subject):
        return
    tail, ms = screen[start or 0 :], "morganstanley.com"
    provenance = subject if start is None else screen[:start]
    pairs = _FW_HDR_RE.findall(tail)
    ff = [v for h, v in pairs if h.lower() == "from"]
    bm = re.search(r"(?ims)^[ \t]*From:.*?(?=\r?\n[ \t]*\r?\n|\Z)", tail)
    srcs = ([bm.group(0)] if bm else []) + [v for _, v in pairs]
    ok_f = bool(ff) and all({d.lower() for d in _DOM_RE.findall(ln)} == {ms} for ln in ff)
    hd = {d.lower() for s in srcs for d in _DOM_RE.findall(s)}
    if sender != ms or not _SPECIAL_SITS_RE.search(provenance) or not ok_f or not (hd <= {ms}):
        raise QuarantineError("QUARANTINE_INLINE_FORWARD")


def _check_inline_fwd(sender: str, raw_subj: str, raw_screen: str) -> None:
    views = (
        (_ZW_RE.sub("", raw_subj), _ZW_RE.sub("", raw_screen)),
        (_ZW_RE.sub(" ", raw_subj), _ZW_RE.sub(" ", raw_screen)),
        (_fold_for_screen(raw_subj), _fold_for_screen(raw_screen)),
        (
            strip_invisible(raw_subj, separator=" "),
            strip_invisible(raw_screen, separator=" "),
        ),
    )
    for subj, screen in dict.fromkeys(views):
        _check_inline_fwd_view(sender, subj, screen)


def sanitize_eml_bytes(
    raw_eml: bytes,
    *,
    mailbox_folder: str = "",
    expected_domain: str | None = None,
    run_local: bool = False,
) -> SanitizedEmail:
    """Sanitize raw RFC 5322 .eml bytes under strict quarantine and URL rules."""
    if raw_eml.startswith(OLE2_MAGIC):
        raise QuarantineError("REJECT_BINARY_MSG")
    if len(raw_eml) > MAX_RAW_EML_BYTES:
        raise QuarantineError("REJECT_OVERSIZE_EML")
    if mailbox_folder.strip().lower() == "syndtrak":
        raise QuarantineError("QUARANTINE_SYNDTRAK")
    raw_msg: Message | None = None
    msg: Message | None = None
    try:
        raw_msg = email.message_from_bytes(
            raw_eml, _DepthLimitedMessage, policy=email.policy.compat32
        )
        msg = email.message_from_bytes(raw_eml, policy=_DEPTH_LIMITED_POLICY)
    except QuarantineError:
        raise
    except (LookupError, UnicodeError, ValueError):
        raw_msg = msg = None
    if raw_msg is None or msg is None:
        raise QuarantineError("REJECT_MALFORMED_ENVELOPE")
    sender = _verify_domains(raw_msg, msg, expected_domain, run_local)
    plain_t, html_t, html_forward_t, links, omitted = _extract_mime(raw_msg)
    raw_subj = _decode_header_surrogates(str(msg.get("Subject") or ""))
    subject = _clean_subject(raw_subj)
    raw_screen = "\n".join(x for x in (raw_subj, plain_t, html_t) if x)
    views = (
        _NORM_WS_RE.sub(" ", raw_screen),
        _NORM_WS_RE.sub(" ", _ZW_RE.sub("", raw_screen)),
        _NORM_WS_RE.sub(" ", _fold_for_screen(raw_screen)),
        _NORM_WS_RE.sub(" ", strip_invisible(raw_screen, separator=" ")),
    )
    if any(_PRIV_RE.search(v) for v in views):
        raise QuarantineError("QUARANTINE_PRIVATE_MARKER")
    if not run_local:
        forward_screen = "\n".join(x for x in (raw_subj, plain_t, html_forward_t) if x)
        _check_inline_fwd(sender, raw_subj, forward_screen)
    body = _choose_body(plain_t, html_t)
    visible_text = _ZW_RE.sub("", f"{plain_t}\n{html_t}")
    text_urls = [url.rstrip(".,!?") for url in _URL_RE.findall(visible_text)]
    cands = links + text_urls
    urls = tuple(dict.fromkeys(u for u in map(unwrap_and_validate_portal_url, cands) if u))
    date_utc = ""
    if raw_date := msg.get("Date"):
        try:
            dt = parsedate_to_datetime(str(raw_date))
            utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
            date_utc = utc_dt.isoformat().replace("+00:00", "Z")
        except (TypeError, ValueError, OverflowError):
            pass
    mid = str(msg.get("Message-ID") or "").strip()
    return SanitizedEmail(
        sender, mailbox_folder, mid, date_utc, subject, body, body[:SUMMARY_LIMIT], urls, omitted
    )


def parse_import_envelope(
    raw: bytes, *, expected_domain: str | None = None, filename: str | None = None
) -> SanitizedEmail:
    """Validate an attested import_envelope/1 payload and sanitize its inner .eml."""
    if (filename and filename.lower().endswith(".msg")) or raw.startswith(OLE2_MAGIC):
        raise QuarantineError("REJECT_BINARY_MSG")
    if len(raw) > IMPORT_MAX_BODY:
        raise QuarantineError("REJECT_OVERSIZE_ENVELOPE")
    try:
        obj: object = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        obj = None
    if obj is None:
        bare = re.search(rb"(?im)^(?:From|Subject|MIME-Version|Return-Path|Date):", raw)
        raise QuarantineError("REJECT_UNATTESTED" if bare else "REJECT_MALFORMED_ENVELOPE")
    req = ("exporter_version", "exported_at_utc", "mailbox_folder", "raw_eml_b64")
    if (
        not isinstance(obj, dict)
        or obj.get("schema") != "import_envelope/1"
        or any(not isinstance(obj.get(k), str) or not obj[k] for k in req)
    ):
        raise QuarantineError("REJECT_MALFORMED_ENVELOPE")
    if (f := obj["mailbox_folder"]) not in ALLOWED_MAILBOX_FOLDERS:
        code = (
            "QUARANTINE_SYNDTRAK"
            if f.strip().lower() == "syndtrak"
            else "REJECT_MALFORMED_ENVELOPE"
        )
        raise QuarantineError(code)
    eml_bytes: bytes | None = None
    try:
        dt = datetime.fromisoformat(obj["exported_at_utc"])
        if dt.tzinfo is not None and dt.utcoffset() is not None:
            eml_bytes = base64.b64decode(obj["raw_eml_b64"].encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError):
        pass
    if eml_bytes is None:
        raise QuarantineError("REJECT_MALFORMED_ENVELOPE")
    return sanitize_eml_bytes(eml_bytes, mailbox_folder=f, expected_domain=expected_domain)
