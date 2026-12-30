"""Render portable editions with embedded evidence and an offline checksum verifier."""

import hashlib
import html
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import cast

from deploy_workflow import credit_snapshot_html as snapshot
from deploy_workflow.iq import claims, claims_policy
from deploy_workflow.iq.edition_rights import ComponentRights, EditionContent
from deploy_workflow.iq.publication_service import Edition
from deploy_workflow.platform_io import runtime_asset_dir

_PRIVATE_TEXT = re.compile(
    r"/Users/|/tmp/|/home/|/private/var/|/var/folders/|host_private|accounts\.db|https?://|"
    r"(?:[A-Z]:[\\/](?:Users|Temp)[\\/])|"
    r"\\\\[^\\/\s]+\\[^\\/\s]+",
    re.IGNORECASE,
)
_QUOTED_PRIVATE_KEYS = {"spend", "authorization", "cookie", "nonce"}
_TECHNICAL_PRIVATE_KEYS = (snapshot._NON_PORTABLE_STATE_KEYS - _QUOTED_PRIVATE_KEYS) | {
    "session_id",
    "sessionid",
    "message_id",
    "messageid",
    "source_session_id",
    "sourcesessionid",
    "source_message_id",
    "sourcemessageid",
    "api_key",
    "api-key",
    "cost_usd",
    "spent_usd",
    "spend_usd",
    "csrf-token",
}
_PRIVATE_KEYS = _QUOTED_PRIVATE_KEYS | _TECHNICAL_PRIVATE_KEYS
_NON_PORTABLE_RE = re.compile(
    r"(?<![\w-])(?:"
    + "|".join(map(re.escape, sorted(_TECHNICAL_PRIVATE_KEYS)))
    + r""")(?:\\?["'])?\s*[:=]|\\?(?P<quote>["'])(?:"""
    + "|".join(sorted(_QUOTED_PRIVATE_KEYS))
    + r""")\\?(?P=quote)\s*[:=]""",
    re.IGNORECASE,
)
_ENTRY_FIELDS = {
    "id",
    "author_id",
    "source_label",
    "verification_state",
    "body",
    "created_at",
    "typed_result",
}
_UNCHECKED_PROSE = claims_policy.SHIPPED_V2.unchecked_prose_label
_CLAIM_LABELS = {"sourced": "Cited", "derived": "Derived"}
_CLAIM_CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
_DIMENSIONLESS_UNITS = frozenset({"x", "%", "bps", "pp", "multiple", "ratio", claims.RATIO_UNIT})
_BARE_CLAIM_NUMBER = re.compile(r"[+-]? *(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")
_STYLE = """
:root { color-scheme: light; font: 16px/1.55 Geist, system-ui, sans-serif;
  background: #f4f5f6; color: #182029; }
body { margin: 0; padding: clamp(1rem, 5vw, 4rem); }
main { max-width: 72ch; margin: auto; background: white; padding: clamp(1rem, 5vw, 4rem); }
header { border-bottom: 1px solid #d1d7de; padding-bottom: 1rem; }
h1 { font: 600 clamp(1.8rem, 4vw, 2.8rem)/1.1 "Schibsted Grotesk", Geist, sans-serif; }
h2 { font-size: 1.15rem; margin-top: 2rem; }
p { overflow-wrap: anywhere; }
.prose { white-space: pre-wrap; }
.advisory-badge, .claim-pill { width: fit-content; padding: .125rem .5rem;
  border: 1px solid; border-radius: .375rem; font-size: .875rem; font-weight: 600; }
.advisory-badge, .claim-pill.analyst { color: #713f12; background: #fff4db;
  border-color: #b78a47; }
.advisory-badge { margin: .75rem 0 .5rem; }
.claim-pill { display: inline-block; margin-inline-end: .25rem; color: #24384e;
  background: #eef3f8; border-color: #66798c; }
table { border-collapse: collapse; width: 100%; }
caption { text-align: left; font-weight: 600; }
.comparison-scope { margin: 1.5rem 0 .5rem; font-weight: 600; }
.comparison-scope + table caption {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
th, td { border-bottom: 1px solid #d1d7de; padding: .5rem; text-align: left; }
th[scope="col"] { background: #eef3f8; }
th:nth-last-child(2), td:nth-last-child(2) {
  text-align: right; font-variant-numeric: tabular-nums; }
tr.excluded { color: #495667; background: #f6f8fa; }
.recall { background: #eef3f8; padding: .75rem 1rem; }
.edition-verify { margin-top: 1.5rem; }
summary { cursor: pointer; width: fit-content; }
#edition-verify-button { margin: .75rem 0; padding: .4rem .75rem; font: inherit;
  color: #24384e; background: white; border: 1px solid #66798c; border-radius: .375rem;
  cursor: pointer; }
#edition-verify-button:hover { background: #eef3f8; }
#edition-verify-status { margin: 0; }
#edition-verify-status:not(:empty) { width: fit-content; padding: .4rem .75rem;
  color: #14532d; background: #ecf7ee; border: 1px solid #86b897; border-radius: .375rem;
  font-weight: 600; }
#edition-modified-copy { margin-bottom: 1.25rem; padding: .75rem 1rem; color: #8e2516;
  background: #fff1ee; border: 1px solid #b73a28; border-radius: .375rem; font-weight: 700; }
#edition-modified-copy:not([hidden]) { display: flex; align-items: flex-start; gap: .625rem; }
#edition-modified-copy svg { flex: none; width: 1.25rem; height: 1.25rem; margin-top: .15em; }
:focus-visible { outline: 2px solid #1d4ed8; outline-offset: 3px; }
@media print {
  :root { background: white; color: black; }
  body, main { margin: 0; padding: 0; max-width: none; }
  .edition-verify { display: none; }
  h1, h2 { break-after: avoid; }
  .advisory-badge + .prose { break-before: avoid; }
  tr, li { break-inside: avoid; }
}
"""

# SHA-256 compression and padding per FIPS 180-4. The verifier hashes the
# script element's UTF-8 text, including its JSON escapes.
_VERIFY = """
(() => {
  const constants = [
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
  ];
  const rotate = (word, count) => (word >>> count) | (word << (32 - count));
  const sha256 = (text) => {
    const input = new TextEncoder().encode(text);
    const bitLength = input.length * 8;
    const padded = new Uint8Array(Math.ceil((input.length + 9) / 64) * 64);
    padded.set(input);
    padded[input.length] = 0x80;
    const view = new DataView(padded.buffer);
    view.setUint32(padded.length - 8, Math.floor(bitLength / 0x100000000));
    view.setUint32(padded.length - 4, bitLength);
    const hash = new Uint32Array([
      0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19
    ]);
    const words = new Uint32Array(64);
    for (let block = 0; block < padded.length; block += 64) {
      for (let i = 0; i < 16; i++) words[i] = view.getUint32(block + i * 4);
      for (let i = 16; i < 64; i++) {
        const x = words[i - 15], y = words[i - 2];
        const s0 = rotate(x, 7) ^ rotate(x, 18) ^ (x >>> 3);
        const s1 = rotate(y, 17) ^ rotate(y, 19) ^ (y >>> 10);
        words[i] = words[i - 16] + s0 + words[i - 7] + s1;
      }
      let [a, b, c, d, e, f, g, h] = hash;
      for (let i = 0; i < 64; i++) {
        const sigma1 = rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25);
        const choose = (e & f) ^ (~e & g);
        const t1 = h + sigma1 + choose + constants[i] + words[i];
        const sigma0 = rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22);
        const majority = (a & b) ^ (a & c) ^ (b & c);
        const t2 = sigma0 + majority;
        [a, b, c, d, e, f, g, h] = [(t1 + t2) | 0, a, b, c, (d + t1) | 0, e, f, g];
      }
      [a, b, c, d, e, f, g, h].forEach((word, i) => { hash[i] += word; });
    }
    return Array.from(hash, (word) => word.toString(16).padStart(8, "0")).join("");
  };
  const payload = document.getElementById("edition-payload");
  const rendered = document.getElementById("edition-rendered");
  const status = document.getElementById("edition-verify-status");
  const modified = document.getElementById("edition-modified-copy");
  const verify = () => {
    const digest = (name) => document.querySelector(`meta[name="edition-${name}-sha256"]`)?.content;
    const matches = payload && rendered
      && sha256(payload.textContent) === digest("payload")
      && sha256(rendered.textContent) === digest("rendered");
    modified.hidden = matches;
    status.textContent = matches ? "Verified — embedded content matches recorded digest." : "";
  };
  document.getElementById("edition-verify-button").addEventListener("click", verify);
  verify();
})();
"""


@dataclass(frozen=True)
class OfflineHtml:
    html: str
    payload_sha256: str
    export_sha256: str


class NonPortableContent(ValueError):
    """An embedded value would disclose information outside the portable contract."""


def _portable(value: object) -> object:
    if isinstance(value, dict):
        result: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise NonPortableContent("Edition contains a non-portable field.")
            if key.casefold() not in _PRIVATE_KEYS:
                _portable(key)
                result[key] = _portable(item)
        return result
    if isinstance(value, (list, tuple)):
        return [_portable(item) for item in value]
    if isinstance(value, str) and (_PRIVATE_TEXT.search(value) or _NON_PORTABLE_RE.search(value)):
        raise NonPortableContent("Edition contains a non-portable value.")
    return value


def _payload(
    edition: Edition, content: EditionContent, trace: Mapping[str, object], rights: ComponentRights
) -> dict[str, object]:
    payload: dict[str, object] = {
        "noteId": edition.note.idea_id,
        "title": edition.idea.title,
        "authorLabel": content["authorLabel"],
        "publishedAt": trace["published_at"],
        "status": edition.note.status,
        "mnpiLabel": edition.note.mnpi_label,
        "eligibleRowsOnly": bool(trace["eligible_rows_only"]),
        "text": content["text"],
        "claims": content["claims"],
        "entries": [
            {key: value for key, value in entry.items() if key in _ENTRY_FIELDS}
            for entry in content["entries"]
        ],
        "omittedOperations": content["omittedOperations"],
        "pins": content["pins"],
        "policyDigest": trace["policy_digest"],
        "contentDigest": trace["content_digest"],
        "rights": rights,
    }
    revision_id = edition.note.snapshot_revision_id
    snapshot_sha256 = edition.note.snapshot_html_sha256
    if revision_id is not None and snapshot_sha256 is not None:
        payload["snapshotRevisionId"] = str(revision_id)
        payload["snapshotHtmlSha256"] = snapshot_sha256
    return payload


def _cell(value: object) -> str:
    return html.escape(str(value)) if value is not None else ""


def _humanize_metric(metric: str) -> str:
    label = metric.replace("_", " ")
    return label[:1].upper() + label[1:]


def _shared_value(rows: list[dict[str, object]], key: str) -> str:
    first = rows[0].get(key) if rows else None
    if isinstance(first, str) and all(row.get(key) == first for row in rows):
        return first
    return ""


def _comparison_row(row: dict[str, object], columns: list[tuple[str, str]]) -> str:
    reason = row.get("exclusionReason")
    exclusion = reason or "—"
    if reason == row.get("display") == "Not recorded":
        exclusion = "—"
    display = row | {
        "metric": _humanize_metric(str(row.get("metric") or "")),
        "exclusionReason": exclusion,
    }
    opening = '<tr class="excluded">' if reason else "<tr>"
    cells = "".join(f"<td>{_cell(display.get(key))}</td>" for key, _ in columns)
    return f"{opening}{cells}</tr>"


def _comparison_table(entry: dict[str, object]) -> str:
    typed = entry.get("typed_result")
    if not isinstance(typed, dict) or typed.get("kind") != "comparison":
        return ""
    structured = typed.get("structured")
    if not isinstance(structured, dict):
        return ""
    matrix = structured.get("comparison", structured)
    if not isinstance(matrix, dict) or not isinstance(matrix.get("rows"), list):
        return ""
    rows = cast(list[dict[str, object]], matrix["rows"])
    shared = {key: _shared_value(rows, key) for key in ("metric", "period")}
    scope = " · ".join(filter(None, (_humanize_metric(shared["metric"]), shared["period"])))
    subhead = f'<p class="comparison-scope">{_cell(scope)}</p>' if scope else ""
    columns = [
        (key, label)
        for key, label in (
            ("issuerName", "Issuer"),
            ("metric", "Metric"),
            ("period", "Period"),
            ("display", "Value"),
            ("exclusionReason", "Exclusion"),
        )
        if not shared.get(key)
    ]
    headings = "".join(f'<th scope="col">{label}</th>' for _, label in columns)
    body = "".join(_comparison_row(row, columns) for row in rows)
    return (
        f"{subhead}<table><caption>Kept comparison</caption><thead><tr>{headings}</tr></thead>"
        f"<tbody>{body}</tbody></table>"
    )


def _published_time(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return iso


def _reader_content(payload: Mapping[str, object]) -> str:
    edition_type = "Eligible rows only" if payload["eligibleRowsOnly"] else "Published edition"
    author = html.escape(str(payload["authorLabel"]))
    date = html.escape(_published_time(str(payload["publishedAt"])))
    title, text = str(payload["title"]), str(payload["text"])
    unchecked = any(
        claims.quantities_in(line, claims_policy.DRAFT_QUANTITY_WORDS)
        for prose in (title, text)
        for line in prose.splitlines()
    )
    badge = f'<p class="advisory-badge">{_UNCHECKED_PROSE}</p>' if unchecked else ""
    entries = cast(list[dict[str, object]], payload["entries"])
    comparisons = "".join(_comparison_table(entry) for entry in entries)
    revision = payload.get("snapshotRevisionId")
    linked_snapshot = (
        f"\n<p>Linked Snapshot revision: {_cell(revision)}</p>" if revision is not None else ""
    )
    return f"""<header><p>{edition_type} · {author} · <time>{date}</time></p>
<h1>{html.escape(title)}</h1></header>{linked_snapshot}
<p class="recall">Offline copies cannot be recalled after withdrawal or access revocation.</p>
{badge}<article class="prose">{html.escape(text)}</article>
{comparisons}
{_reader_claims(cast(list[dict[str, object]], payload["claims"]))}
{_reader_omissions(cast(list[dict[str, object]], payload["omittedOperations"]))}"""


def _claim_currency(unit: str, currency: str) -> str:
    if unit.casefold() in _DIMENSIONLESS_UNITS:
        return ""
    if currency:
        return currency
    first, _, _ = unit.partition(" ")
    code = claims._CURRENCY_CODES.get(first.casefold(), first).upper()
    return code if code in _CLAIM_CURRENCY_SYMBOLS or code == "CHF" else ""


def _has_claim_currency(text: str, currency: str) -> bool:
    code = currency.upper()
    symbol = _CLAIM_CURRENCY_SYMBOLS.get(code)
    if symbol and symbol in text:
        return True
    # A currency code can touch a digit, as in USD450m.
    return re.search(rf"(?<![A-Z]){re.escape(code)}(?![A-Z])", text.upper()) is not None


def _is_bare_display(text: str) -> bool:
    match = claims._V2_DISPLAY.fullmatch(text)
    if match is not None:
        return not match.group("currency") and not match.group("suffix")
    return _BARE_CLAIM_NUMBER.fullmatch(text) is not None


def _format_claim_value(claim: Mapping[str, object]) -> str:
    """Preserve the display's scale or append context to the exact recorded value."""
    kind = claim.get("kind")
    if kind == "sourced":
        raw = claim.get("value")
    elif kind == "derived":
        raw = claim.get("result")
    else:
        raw = claim.get("value", claim.get("result"))
    if raw is None:
        raise ValueError("Missing edition claim value.")

    unit = str(claim.get("unit") or "").strip()
    currency = _claim_currency(unit, str(claim.get("currency") or "").strip())
    display = claim.get("display_text")
    text = display.strip() if isinstance(display, str) else ""
    if text and not _is_bare_display(text):
        if currency and not _has_claim_currency(text, currency):
            return f"{text} ({currency})"
        return text
    if not text:
        text = str(raw)
    if currency and not _has_claim_currency(unit, currency):
        return " ".join(filter(None, (text, currency, unit)))
    return " ".join(filter(None, (text, unit)))


def _reader_claims(items: list[dict[str, object]]) -> str:
    if not items:
        return ""
    rows = []
    for claim in items:
        kind = claim["kind"]
        if kind == "accepted":
            rows.append(
                f'<li><span class="claim-pill analyst">Analyst</span> {_cell(claim["statement"])}'
                f'<p class="advisory-badge">{_UNCHECKED_PROSE} · advisory</p></li>'
            )
            continue
        label = _CLAIM_LABELS.get(str(kind))
        if label is None:
            raise ValueError("Unknown edition claim kind.")
        issuer = str(claim.get("issuer") or "").strip()
        periods = cast(list[str], claim.get("periods", []))
        period = claim.get("period") or ", ".join(periods)
        parts = (issuer, str(claim["metric"]), str(period), _format_claim_value(claim))
        details = " · ".join(_cell(part) for part in filter(None, parts))
        rows.append(f'<li><span class="claim-pill">{label}</span> {details}</li>')
    return f"<section><h2>Claims</h2><ul>{''.join(rows)}</ul></section>"


def _reader_omissions(omissions: list[dict[str, object]]) -> str:
    if not omissions:
        return ""
    rows = []
    for item in omissions:
        operation = str(item["operation"])
        label = _cell(_humanize_metric(operation))
        reason = " (outside v2 policy)" if operation == "median" else ""
        rows.append(f"<li>{label} — omitted{reason}</li>")
    return f"<section><h2>Omitted operations</h2><ul>{''.join(rows)}</ul></section>"


_VERIFY_CONTROLS = """<details class="edition-verify"><summary>Verify</summary>
<button id="edition-verify-button" type="button">Check embedded content</button>
<p id="edition-verify-status" role="status"></p>
</details>"""
_TAMPER_ALERT = """<div id="edition-modified-copy" role="alert" hidden>
<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
  stroke-linecap="round" stroke-linejoin="round">
  <path d="M12 3 2 21h20L12 3Z"/><path d="M12 9v5m0 3h.01"/>
</svg>
<strong>Modified copy — embedded content does not match the recorded digest.</strong>
</div>"""


class _RenderedText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _rendered_digest(fragment: str) -> str:
    parser = _RenderedText()
    # Match HTML input preprocessing before collecting the browser's text nodes.
    parser.feed(fragment.replace("\r\n", "\n").replace("\r", "\n").replace("\0", ""))
    parser.close()
    return hashlib.sha256("".join(parser.parts).encode("utf-8")).hexdigest()


def render(
    edition: Edition, content: EditionContent, trace: Mapping[str, object], rights: ComponentRights
) -> OfflineHtml:
    payload = cast(dict[str, object], _portable(_payload(edition, content, trace, rights)))
    escaped = snapshot.safe_json_for_script(payload, sort_keys=True)
    digest = hashlib.sha256(escaped.encode("utf-8")).hexdigest()
    rendered = _reader_content(payload)
    rendered_digest = _rendered_digest(rendered)
    public = runtime_asset_dir("web/public", root=snapshot.default_project_root())
    fonts = snapshot._font_faces(public)
    title = _cell(payload["title"])
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{snapshot.STANDALONE_CSP}">
<meta name="edition-payload-sha256" content="{digest}">
<meta name="edition-rendered-sha256" content="{rendered_digest}">
<title>{title}</title>
<style>{fonts}{_STYLE}</style>
</head>
<body><main>{_TAMPER_ALERT}
<div id="edition-rendered">{rendered}</div>{_VERIFY_CONTROLS}</main>
<script id="edition-payload" type="application/json">{escaped}</script>
<script>{_VERIFY}</script>
</body>
</html>"""
    return OfflineHtml(document, digest, hashlib.sha256(document.encode("utf-8")).hexdigest())
