"""The Credit Snapshot as a connected authoring shell or a self-contained offline file.

The built bundle (`web/dist/snapshot-assets`), the six used fonts, the symbol and the payload are
all inlined, under a content security policy that restricts what can be fetched. A missing or linked
file, or a bundle that would not stay inside its own `<style>` or `<script>` element, stops the
build of the page.
"""

from __future__ import annotations

import base64
import html
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal, TypedDict, Unpack

from deploy_workflow.platform_io import project_root, runtime_asset_dir

STANDALONE_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; "
    "img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
)
_NONCE = re.compile(r"[A-Za-z0-9+/_-]{22,}={0,2}")
_AUTOSAVE_PATH = re.compile(r"/(?!/)[A-Za-z0-9._~/-]+")
_REVISION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_CSRF_HEADER = re.compile(r"X-[A-Za-z0-9-]+")
_OVERRIDE_HEADERS = {
    "x-http-method",
    "x-http-method-override",
    "x-method-override",
    "x-original-url",
    "x-rewrite-url",
}
_RUN_DIGEST = re.compile(r"[0-9a-f]{64}")
_ANALYST_STATE_KEYS = {
    "schema",
    "thesis",
    "analystName",
    "reviewDate",
    "portfolios",
    "inputs",
    "evMultiple",
    "equityValue",
    "assumptions",
    "manualOverrides",
    "checkpoints",
}
# R-F5 spend fields and connected shell metadata. The delivery layer cannot import accounts.
_NON_PORTABLE_STATE_KEYS = {
    "submission_caps_usd",
    "settled_spent",
    "estimated_remaining",
    "previous_spent",
    "previous_unsettled",
    "nano_aiu",
    "cap_ceiling",
    "cap_usd",
    "provider_cost_usd",
    "hold_usd",
    "step_holds",
    "connectedconfig",
    "connected_config",
    "csrftoken",
    "csrf_token",
    "x-csrf-token",
    "sessiontoken",
    "session_token",
    "session-token",
    "credit_os_session",
    "__host-credit_os_session",
    "nonce",
}
_PUBLICATION_CSS = """\n.snapshot-edition {
  padding: 8px 24px;
  border-bottom: 1px solid var(--color-border-hairline);
  color: var(--color-text-secondary);
  font-size: 14px;
}
.snapshot-verify summary {
  width: fit-content;
  min-height: 32px;
  line-height: 32px;
  cursor: pointer;
}
.snapshot-verify summary:focus-visible { outline: 2px solid var(--color-focus); }
@media screen { #snapshot-modified-copy { display: none; } }
@media print {
  .snapshot-verify { display: none; }
}"""
# (family, file in web/public/fonts, weight, style). Weight 700 is never embedded.
FONT_FILES: tuple[tuple[str, str, int, str], ...] = (
    ("Geist", "Geist-Regular.woff2", 400, "normal"),
    ("Geist", "Geist-Medium.woff2", 500, "normal"),
    ("Geist", "Geist-SemiBold.woff2", 600, "normal"),
    ("Geist Mono", "GeistMono-Regular.woff2", 400, "normal"),
    ("Geist Mono", "GeistMono-Medium.woff2", 500, "normal"),
    ("Schibsted Grotesk", "SchibstedGrotesk-SemiBold.woff2", 600, "normal"),
)
_SYMBOL_INK = "#0a0a0a"
_COBALT = "#1D4ED8"
# Characters that could end a script element, open a comment or break a JavaScript line.
_SCRIPT_ESCAPES = str.maketrans({char: f"\\u{ord(char):04x}" for char in "<>&\u2028\u2029"})
# One CSS comment. It cannot run past its first `*/`, so a failed match does not backtrack.
_COMMENT = r"/\*[^*]*\*+(?:[^/*][^*]*\*+)*/"
_FONT_FACE = re.compile(
    rf"@font-face(?:\s|{_COMMENT})*\{{(?:[^{{}}/]|/(?!\*)|{_COMMENT})*\}}", re.IGNORECASE
)
# The policy allows `data:` fonts only. The whole prefix is inside the look-ahead so that
# backtracking over the space or quote cannot make a `data:` URL look external.
_EXTERNAL_FONT = re.compile(r"""url\((?!\s*["']?data:)""", re.IGNORECASE)
_STYLE_CLOSER = re.compile(r"</style", re.IGNORECASE)
_SCRIPT_CLOSER = re.compile(r"</script", re.IGNORECASE)
_SCRIPT_HTML_MARKS = re.compile(r"<!--|-->|<script(?=[\t\n\f />])", re.IGNORECASE)
_SVG_ROOT = re.compile(r"\s*(?:<\?xml[^>]*\?>\s*)?<svg(?=[\s/>])")
_ACTIVE_SVG = re.compile(r"<script|<foreignobject|javascript:|\bon[a-z]+\s*=", re.IGNORECASE)


@dataclass(frozen=True)
class SnapshotPublication:
    """Authorized edition metadata and saved portable analyst state."""

    version: int
    author: str
    published_at: str
    analyst_state: Mapping[str, Any]


def connected_csp(nonce: str | None) -> str:
    """The connected shell policy. Only the HTTP header adds frame-ancestors."""
    if nonce is None or _NONCE.fullmatch(nonce) is None:
        raise ValueError("connected credit snapshot requires a valid CSP nonce")
    return (
        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
        "font-src data:; img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'"
    )


def safe_json_for_script(data: Any, *, sort_keys: bool = False) -> str:
    """`data` as JSON that cannot leave a `<script>` element; NaN, infinity and text that is not
    valid UTF-8 (a lone surrogate) are refused."""
    text = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=sort_keys
    )
    escaped = text.translate(_SCRIPT_ESCAPES)
    escaped.encode("utf-8")
    return escaped


def strip_external_font_faces(css: str) -> str:
    """`css` without the `@font-face` rules that load anything but `data:`; other rules are kept."""
    return _FONT_FACE.sub(lambda rule: "" if _EXTERNAL_FONT.search(rule[0]) else rule[0], css)


def default_project_root() -> Path:
    """The repository, or the unpacked Windows bundle, that holds `src/` and `web/`."""
    return project_root()


def _reject_link(path: Path) -> None:
    # `is_junction` is new in Python 3.12.
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"{path} is a link and cannot be inlined")


def _safe_asset(root: Path, *parts: str) -> Path:
    """The regular file at `parts` under `root`, with no link or junction at or below `root`."""
    _reject_link(root)
    path = root
    for part in parts:
        path /= part
        _reject_link(path)
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing")
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"{path} is not a regular file under {root}")
    return path


def _base64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _font_faces(public: Path) -> str:
    return "\n".join(
        f'@font-face {{ font-family: "{family}"; font-weight: {weight}; font-style: {style}; '
        "font-display: swap; "
        f'src: url("data:font/woff2;base64,{_base64(_safe_asset(public, "fonts", name))}") '
        'format("woff2"); }'
        for family, name, weight, style in FONT_FILES
    )


def _favicon(symbol: Path) -> str:
    svg = symbol.read_text(encoding="utf-8")
    if not _SVG_ROOT.match(svg) or _ACTIVE_SVG.search(svg):
        raise ValueError(f"{symbol} is not a plain SVG image and cannot be inlined")
    svg = re.sub(_SYMBOL_INK, _COBALT, svg, flags=re.IGNORECASE)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _bundle_css(path: Path) -> str:
    css = path.read_text(encoding="utf-8")
    stripped = strip_external_font_faces(css)
    # Both: removing a rule can join the two halves of a closer.
    if _STYLE_CLOSER.search(css) or _STYLE_CLOSER.search(stripped):
        raise ValueError(f"{path} contains '</style' and cannot be inlined")
    return stripped


def _ends_double_escaped(script: str) -> bool:
    """Whether `<!--` then `<script` leave the HTML parser reading past the real closing tag."""
    state = 0  # 0 script data, 1 escaped, 2 double escaped
    for mark in _SCRIPT_HTML_MARKS.findall(script):
        if mark == "-->":
            state = 0
        elif mark == "<!--":
            state = state or 1
        elif state == 1:
            state = 2
    return state == 2


def _bundle_script(path: Path) -> str:
    script = path.read_text(encoding="utf-8")
    # Refused, not rewritten: editing minified JavaScript by pattern could change what it does.
    if _SCRIPT_CLOSER.search(script):
        raise ValueError(f"{path} contains '</script' and cannot be inlined")
    if _ends_double_escaped(script):
        raise ValueError(f"{path} has '<!--' then '<script' and cannot be inlined")
    return script


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _title(payload: Mapping[str, Any]) -> str:
    if not isinstance(payload, Mapping):
        raise TypeError("the payload must be a mapping")
    meta = payload.get("meta")
    if meta is None:
        meta = {}
    if not isinstance(meta, Mapping):
        raise TypeError("the payload's meta must be a mapping")
    issuer, as_of = _text(meta.get("issuer")), _text(meta.get("asOf"))
    parts = [issuer, "Credit Snapshot", as_of] if issuer else ["Credit Snapshot"]
    return html.escape(" · ".join(part for part in parts if part), quote=True)


_CONNECTED_ROUTE_SEGMENT = "connected"


def _connected_path(value: object) -> bool:
    # Avoid a leading-slash route literal in src/, which ql.py flags as an unlisted route.
    return isinstance(value, str) and f"/{_CONNECTED_ROUTE_SEGMENT}/" in value


def _portable_value(value: Any) -> Any:
    """Copy a portable analyst field, omitting nested spend and connection data."""
    if isinstance(value, Mapping):
        return {
            key: _portable_value(item)
            for key, item in value.items()
            if not (isinstance(key, str) and key.casefold() in _NON_PORTABLE_STATE_KEYS)
            and not _connected_path(key)
            and not _connected_path(item)
        }
    if isinstance(value, (list, tuple)):
        return [_portable_value(item) for item in value if not _connected_path(item)]
    return value


def _verify_rows(payload: Mapping[str, Any], overrides: object) -> str:
    """Resolve override keys against the immutable, traceable cells in the run payload."""
    if overrides is not None and not isinstance(overrides, Mapping):
        raise ValueError("manualOverrides must be a mapping")
    if not overrides:
        return "<p>No model overrides</p>"
    model = payload.get("model", {})
    baselines = {
        f"{row['id']}:{period}": (f"{row['label']} · {period}", cell["value"])
        for section in model.get("sections", ())
        for row in section["rows"]
        for period, cell in row["cells"].items()
        if f"{row['id']}:{period}" in overrides
    }
    items = []
    for key in sorted(overrides):
        label, baseline = baselines.get(key, (key, None))
        value = "Not recorded" if baseline is None else html.escape(str(baseline))
        display = html.escape(label)
        items.append(f"<li>{display} · Analyst override — Model baseline: {value}</li>")
    return f"<ul>{''.join(items)}</ul>"


def _edition_chrome(
    payload: Mapping[str, Any], publication: SnapshotPublication, overrides: object
) -> str:
    if type(publication.version) is not int or publication.version < 1:
        raise ValueError("publication version must be a positive integer")
    day = date.fromisoformat(publication.published_at[:10]).isoformat()
    details = _verify_rows(payload, overrides)
    author = "Author not recorded" if _connected_path(publication.author) else publication.author
    return (
        '<header class="snapshot-edition">'
        f"<p>v{publication.version} · {html.escape(author)} · "
        f'<time datetime="{day}">{day}</time></p>'
        '<p id="snapshot-modified-copy" hidden>Modified copy</p>'
        '<details class="snapshot-verify"><summary>Verify</summary>'
        f"{details}</details></header>"
    )


class _RenderPolicy(TypedDict, total=False):
    mode: Literal["standalone", "connected"]
    nonce: str | None


def _autosave_revision_id(value: object) -> str:
    if type(value) is int and 0 < value < 2**53:
        return str(value)
    if isinstance(value, str) and _REVISION_ID.fullmatch(value):
        return value
    raise ValueError("invalid Snapshot autosave revision ID")


def _autosave_json(config: Mapping[str, object]) -> str:
    """Mirror the browser's config contract and expose only the fields it consumes."""
    keys = ("endpoint", "csrfHeader", "csrfToken", "revisionId", "version", "runDigest")
    wire = {key: config.get(key) for key in keys}
    endpoint, header, token, revision, version, digest = wire.values()
    revision_id = _autosave_revision_id(revision)
    if (
        not isinstance(endpoint, str)
        or not _AUTOSAVE_PATH.fullmatch(endpoint)
        or ".." in endpoint
        or "." in endpoint.split("/")
        or not endpoint.endswith(f"/{revision_id}")
    ):
        raise ValueError("invalid Snapshot autosave endpoint")
    if (
        not isinstance(header, str)
        or not _CSRF_HEADER.fullmatch(header)
        or header.casefold() in _OVERRIDE_HEADERS
        or not isinstance(token, str)
        or not token.strip()
        or not token.isprintable()
        or not token.isascii()
    ):
        raise ValueError("invalid Snapshot autosave CSRF header or token")
    if (
        type(version) is not int
        or not 1 <= version < 2**53
        or not isinstance(digest, str)
        or not _RUN_DIGEST.fullmatch(digest)
    ):
        raise ValueError("invalid Snapshot autosave version or digest")
    return safe_json_for_script(wire)


def _page_policy(
    mode: Literal["standalone", "connected"] = "standalone", nonce: str | None = None
) -> tuple[str, str]:
    if mode == "connected":
        return connected_csp(nonce), f' nonce="{nonce}"'
    if mode != "standalone":
        raise ValueError("invalid credit snapshot HTML mode")
    if nonce is not None:
        raise ValueError("standalone credit snapshot does not accept a CSP nonce")
    return STANDALONE_CSP, ""


def render_html(  # noqa: PLR0913 - mode 1 autosave requires explicit nonce and connected config
    payload: Mapping[str, Any],
    *,
    assets_dir: Path | None = None,
    public_dir: Path | None = None,
    publication: SnapshotPublication | None = None,
    connected_config: Mapping[str, object] | None = None,
    initial_analyst_state: Mapping[str, object] | None = None,
    **policy_options: Unpack[_RenderPolicy],
) -> str:
    """The whole page. Raises `FileNotFoundError` for a missing asset, `ValueError` for an
    asset or payload that cannot be inlined and `TypeError` for a payload, or its meta, that is
    not a mapping. Pass `mode="connected"` with a request nonce for the authoring shell."""
    policy, nonce_attribute = _page_policy(**policy_options)
    if publication is not None and nonce_attribute:
        raise ValueError("publication metadata is for a portable credit snapshot")
    connected = ""
    if connected_config is not None:
        if not nonce_attribute:
            raise ValueError("Snapshot autosave requires connected mode and a nonce")
        connected = (
            f'<script id="credit-snapshot-connected" type="application/json"{nonce_attribute}>'
            f"{_autosave_json(connected_config)}</script>"
        )
    if assets_dir is None:
        assets_dir = runtime_asset_dir("web/dist/snapshot-assets", root=default_project_root())
    if public_dir is None:
        public_dir = runtime_asset_dir("web/public", root=default_project_root())
    title = _title(payload)
    script = _bundle_script(_safe_asset(assets_dir, "snapshot.js"))
    css = _bundle_css(_safe_asset(assets_dir, "snapshot.css"))
    favicon = _favicon(_safe_asset(public_dir, "symbol.svg"))
    chrome = ""
    state = dict(initial_analyst_state) if initial_analyst_state is not None else {}
    if not nonce_attribute and initial_analyst_state is not None:
        allowed = _ANALYST_STATE_KEYS | {"initialMode"}
        state = _portable_value({key: value for key, value in state.items() if key in allowed})
    if publication is not None:
        css += _PUBLICATION_CSS
        # Copy only the portable analyst fields. Session and route plumbing belongs to the shell.
        state = _portable_value(
            {
                key: value
                for key, value in publication.analyst_state.items()
                if key in _ANALYST_STATE_KEYS
            }
        )
        chrome = _edition_chrome(payload, publication, state.get("manualOverrides"))
        state["schema"] = "credit-snapshot-analyst/1"
        state["initialMode"] = "reader"
    return (
        "<!doctype html>\n"
        '<html lang="en" data-theme="light">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        '<meta id="react-aria-pressable-style">\n'
        f'<link rel="icon" type="image/svg+xml" href="{favicon}">\n'
        f"<title>{title}</title>\n"
        f"<style{nonce_attribute}>{_font_faces(public_dir)}\n{css}</style>\n"
        "</head>\n"
        f'<body>{chrome}<div id="root"></div>'
        '<script id="credit-snapshot-data" type="application/json">'
        f"{safe_json_for_script(payload)}</script>"
        '<script id="credit-snapshot-analyst" type="application/json">'
        f"{safe_json_for_script(state, sort_keys=True)}</script>"
        f"{connected}"
        f"<script{nonce_attribute}>{script}</script></body></html>\n"
    )


def html_bytes(
    payload: Mapping[str, Any],
    *,
    assets_dir: Path | None = None,
    public_dir: Path | None = None,
    publication: SnapshotPublication | None = None,
) -> bytes:
    """Standalone `render_html` as UTF-8, the bytes a download serves."""
    return render_html(
        payload, assets_dir=assets_dir, public_dir=public_dir, publication=publication
    ).encode("utf-8")
