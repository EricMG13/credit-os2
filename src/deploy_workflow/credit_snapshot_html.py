"""The Credit Snapshot as one standalone HTML file that opens from disk, offline.

The built bundle (`web/dist/snapshot-assets`), the six used fonts, the symbol and the payload are
all inlined, under a content security policy that allows nothing to be fetched. A missing file, or
a bundle that would close its own `<script>` element, stops the build of the page.
"""

from __future__ import annotations

import base64
import html
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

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
_SCRIPT_ESCAPES = str.maketrans({char: f"\\u{ord(char):04x}" for char in "<>&  "})
_FONT_FACE = re.compile(r"@font-face\s*\{[^{}]*\}", re.IGNORECASE)
_EXTERNAL_FONT = re.compile(r"""url\(\s*["']?/fonts/""", re.IGNORECASE)
_SCRIPT_CLOSER = re.compile(r"</script", re.IGNORECASE)


def safe_json_for_script(data: Any) -> str:
    """`data` as JSON that cannot leave a `<script>` element; NaN and infinity are refused."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return text.translate(_SCRIPT_ESCAPES)


def strip_external_font_faces(css: str) -> str:
    """`css` without the `@font-face` rules that load from `/fonts/`; every other rule is kept."""
    return _FONT_FACE.sub(lambda rule: "" if _EXTERNAL_FONT.search(rule[0]) else rule[0], css)


def default_project_root() -> Path:
    """The repository, or the unpacked Windows bundle, that holds `src/` and `web/`."""
    return Path(__file__).resolve().parents[2]


def _base64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _font_faces(fonts_dir: Path) -> str:
    return "\n".join(
        f'@font-face {{ font-family: "{family}"; font-weight: {weight}; font-style: {style}; '
        "font-display: swap; "
        f'src: url("data:font/woff2;base64,{_base64(fonts_dir / name)}") format("woff2"); }}'
        for family, name, weight, style in FONT_FILES
    )


def _favicon(symbol: Path) -> str:
    svg = symbol.read_text(encoding="utf-8").replace(_SYMBOL_INK, _COBALT)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _bundle_script(path: Path) -> str:
    script = path.read_text(encoding="utf-8")
    # Refused, not rewritten: editing minified JavaScript by pattern could change what it does.
    if _SCRIPT_CLOSER.search(script):
        raise ValueError(f"{path} contains '</script' and cannot be inlined")
    return script


def _title(payload: Mapping[str, Any]) -> str:
    meta = payload.get("meta", {})
    issuer, as_of = meta.get("issuer"), meta.get("asOf")
    parts = [issuer, "Credit Snapshot", as_of] if issuer else ["Credit Snapshot"]
    return html.escape(" · ".join(str(part) for part in parts if part), quote=True)


def render_html(
    payload: Mapping[str, Any], *, assets_dir: Path | None = None, public_dir: Path | None = None
) -> str:
    """The whole page. Raises `FileNotFoundError` for a missing asset and `ValueError` for a
    bundle or payload that cannot be inlined."""
    assets = assets_dir or default_project_root() / "web" / "dist" / "snapshot-assets"
    public = public_dir or default_project_root() / "web" / "public"
    script = _bundle_script(assets / "snapshot.js")
    css = strip_external_font_faces((assets / "snapshot.css").read_text(encoding="utf-8"))
    return (
        "<!doctype html>\n"
        '<html lang="en" data-theme="light">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{STANDALONE_CSP}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        '<meta id="react-aria-pressable-style">\n'
        f'<link rel="icon" type="image/svg+xml" href="{_favicon(public / "symbol.svg")}">\n'
        f"<title>{_title(payload)}</title>\n"
        f"<style>{_font_faces(public / 'fonts')}\n{css}</style>\n"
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
