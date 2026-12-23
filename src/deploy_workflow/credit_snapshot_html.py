"""The Credit Snapshot as one standalone HTML file that opens from disk, offline.

The built bundle (`web/dist/snapshot-assets`), the six used fonts, the symbol and the payload are
all inlined, under a content security policy that allows nothing to be fetched. A missing or linked
file, or a bundle that would not stay inside its own `<style>` or `<script>` element, stops the
build of the page.
"""

from __future__ import annotations

import base64
import html
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from deploy_workflow.platform_io import project_root, runtime_asset_dir

STANDALONE_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; "
    "img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
)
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


def safe_json_for_script(data: Any) -> str:
    """`data` as JSON that cannot leave a `<script>` element; NaN, infinity and text that is not
    valid UTF-8 (a lone surrogate) are refused."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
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


def render_html(
    payload: Mapping[str, Any], *, assets_dir: Path | None = None, public_dir: Path | None = None
) -> str:
    """The whole page. Raises `FileNotFoundError` for a missing asset, `ValueError` for an
    asset or payload that cannot be inlined and `TypeError` for a payload, or its meta, that is
    not a mapping."""
    if assets_dir is None:
        assets_dir = runtime_asset_dir("web/dist/snapshot-assets", root=default_project_root())
    if public_dir is None:
        public_dir = runtime_asset_dir("web/public", root=default_project_root())
    title = _title(payload)
    script = _bundle_script(_safe_asset(assets_dir, "snapshot.js"))
    css = _bundle_css(_safe_asset(assets_dir, "snapshot.css"))
    favicon = _favicon(_safe_asset(public_dir, "symbol.svg"))
    return (
        "<!doctype html>\n"
        '<html lang="en" data-theme="light">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{STANDALONE_CSP}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        '<meta id="react-aria-pressable-style">\n'
        f'<link rel="icon" type="image/svg+xml" href="{favicon}">\n'
        f"<title>{title}</title>\n"
        f"<style>{_font_faces(public_dir)}\n{css}</style>\n"
        "</head>\n"
        '<body><div id="root"></div>'
        '<script id="credit-snapshot-data" type="application/json">'
        f"{safe_json_for_script(payload)}</script>"
        '<script id="credit-snapshot-analyst" type="application/json">{}</script>'
        f"<script>{script}</script></body></html>\n"
    )


def html_bytes(
    payload: Mapping[str, Any], *, assets_dir: Path | None = None, public_dir: Path | None = None
) -> bytes:
    """`render_html` as UTF-8, the bytes a download serves."""
    return render_html(payload, assets_dir=assets_dir, public_dir=public_dir).encode("utf-8")
