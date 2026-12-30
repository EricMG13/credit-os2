"""The standalone HTML Credit Snapshot assembler (slice P2, answer key AK-6).

SYNTHETIC: `snapshot.js` and `snapshot.css` are invented stand-ins for the built bundle. The six
font files and `symbol.svg` are the repository's own, read independently of the module under test.
Every expected string is written here by hand from the P2 brief, never read back from production
constants.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow import credit_snapshot_html as page

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "web" / "public"

CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; "
    "img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
)
FACES = (
    ("Geist", "Geist-Regular.woff2", 400),
    ("Geist", "Geist-Medium.woff2", 500),
    ("Geist", "Geist-SemiBold.woff2", 600),
    ("Geist Mono", "GeistMono-Regular.woff2", 400),
    ("Geist Mono", "GeistMono-Medium.woff2", 500),
    ("Schibsted Grotesk", "SchibstedGrotesk-SemiBold.woff2", 600),
)
HOSTILE = "</script><script>alert(1)</script><!--\u2028\u2029&<title>\"'"

JS = '(function(){"use strict";var a="<div>";window.ran=1&&2>0})();'
CSS = (
    ":root{--a:1}\n"
    '@font-face {\n  font-family: "Geist";\n  src: url("/fonts/Geist-Regular.woff2") '
    'format("woff2");\n}\n'
    "@FONT-FACE{font-family:x;src:url('/FONTS/x.woff2')}\n"
    "@font-face{font-family:y;src:url(/fonts/y.woff2)format('woff2')}\n"
    ".b{color:red}\n"
)


def assets(tmp_path: Path, js: str = JS, css: str = CSS) -> Path:
    directory = tmp_path / "snapshot-assets"
    directory.mkdir(parents=True)
    (directory / "snapshot.js").write_text(js, encoding="utf-8")
    (directory / "snapshot.css").write_text(css, encoding="utf-8")
    return directory


def render(tmp_path: Path, payload: dict[str, Any], **bundle: str) -> str:
    return page.render_html(payload, assets_dir=assets(tmp_path, **bundle), public_dir=PUBLIC)


def data_script(document: str) -> str:
    found = re.search(
        r'<script id="credit-snapshot-data" type="application/json">(.*?)</script>',
        document,
        re.DOTALL,
    )
    assert found is not None
    return found.group(1)


def hostile_payload() -> dict[str, Any]:
    return {
        "meta": {"issuer": HOSTILE, "asOf": "2026-09-30"},
        "narrative": {"strengths": [HOSTILE, {HOSTILE: HOSTILE}]},
    }


def test_hostile_strings_cannot_leave_the_data_script(tmp_path: Path) -> None:
    payload = hostile_payload()
    document = render(tmp_path, payload)
    raw = data_script(document)

    for forbidden in ("<", ">", "&", "\u2028", "\u2029"):
        assert forbidden not in raw
    assert json.loads(raw) == payload
    assert document.count("</script>") == 3
    assert "<script>alert(1)" not in document


def test_hostile_issuer_is_escaped_in_the_title(tmp_path: Path) -> None:
    document = render(tmp_path, hostile_payload())
    title = re.findall(r"<title>(.*?)</title>", document, re.DOTALL)

    assert len(title) == 1
    assert "&lt;/script&gt;&lt;script&gt;alert(1)" in title[0]
    assert "&amp;&lt;title&gt;&quot;&#x27;" in title[0]
    assert "<" not in title[0]


@pytest.mark.parametrize(
    ("meta", "title"),
    [
        (
            {"issuer": "Northbridge", "asOf": "2026-09-30"},
            "Northbridge · Credit Snapshot · 2026-09-30",
        ),
        ({"issuer": "Northbridge"}, "Northbridge · Credit Snapshot"),
        ({"asOf": "2026-09-30"}, "Credit Snapshot"),
        ({}, "Credit Snapshot"),
    ],
)
def test_title(tmp_path: Path, meta: dict[str, str], title: str) -> None:
    assert f"<title>{title}</title>" in render(tmp_path, {"meta": meta})


def test_title_without_meta(tmp_path: Path) -> None:
    assert "<title>Credit Snapshot</title>" in render(tmp_path, {})


def test_safe_json_is_compact_keeps_unicode_and_escapes_each_character() -> None:
    assert page.safe_json_for_script({"a": ["é€", "<>&\u2028\u2029"]}) == (
        '{"a":["é€","\\u003c\\u003e\\u0026\\u2028\\u2029"]}'
    )


@pytest.mark.parametrize("number", [float("nan"), float("inf")])
def test_safe_json_refuses_a_number_the_browser_cannot_parse(number: float) -> None:
    with pytest.raises(ValueError, match="JSON"):
        page.safe_json_for_script({"a": number})


def test_document_shell(tmp_path: Path) -> None:
    document = render(tmp_path, {})

    assert document.startswith('<!doctype html>\n<html lang="en" data-theme="light">')
    assert document.endswith("</body></html>\n")
    assert page.STANDALONE_CSP == CSP
    for piece in (
        '<meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        '<meta id="react-aria-pressable-style">',
    ):
        assert document.count(piece) == 1
    assert (
        '<body><div id="root"></div>'
        '<script id="credit-snapshot-data" type="application/json">{}</script>'
        '<script id="credit-snapshot-analyst" type="application/json">{}</script>'
        f"<script>{JS}</script></body></html>\n"
    ) in document


@pytest.mark.parametrize("nonce", [None, "", "short", "a" * 32 + '"\r\n'])
def test_connected_shell_refuses_an_invalid_nonce(tmp_path: Path, nonce: str | None) -> None:
    with pytest.raises(ValueError, match="valid CSP nonce"):
        page.render_html({}, assets_dir=tmp_path, mode="connected", nonce=nonce)


def test_fonts_are_the_six_used_files_inlined(tmp_path: Path) -> None:
    document = render(tmp_path, {})
    faces = re.findall(r"@font-face\s*\{([^}]*)\}", document)

    assert page.FONT_FILES == tuple((*face, "normal") for face in FACES)
    assert len(faces) == 6
    for body, (family, name, weight) in zip(faces, FACES, strict=True):
        encoded = base64.b64encode((PUBLIC / "fonts" / name).read_bytes()).decode("ascii")
        assert f'font-family: "{family}";' in body
        assert f"font-weight: {weight};" in body
        assert "font-style: normal;" in body
        assert "font-display: swap;" in body
        assert f'src: url("data:font/woff2;base64,{encoded}") format("woff2");' in body
    assert "SchibstedGrotesk-Bold" not in document
    assert "font-weight: 700" not in document
    bold = base64.b64encode((PUBLIC / "fonts" / "SchibstedGrotesk-Bold.woff2").read_bytes())
    assert bold.decode("ascii") not in document


def test_favicon_is_the_symbol_in_cobalt_blue(tmp_path: Path) -> None:
    document = render(tmp_path, {})
    found = re.search(
        r'<link rel="icon" type="image/svg\+xml" href="data:image/svg\+xml;base64,([^"]+)">',
        document,
    )
    assert found is not None
    svg = base64.b64decode(found.group(1)).decode("utf-8")
    source = (PUBLIC / "symbol.svg").read_text(encoding="utf-8")

    assert 'fill="#1D4ED8"' in svg
    assert "#0a0a0a" not in svg
    assert svg == source.replace("#0a0a0a", "#1D4ED8")


def test_external_font_faces_are_removed_and_other_rules_kept() -> None:
    inline = '@font-face{font-family:z;src:url("data:font/woff2;base64,AA==")}'

    stripped = page.strip_external_font_faces(CSS + inline)

    assert "fonts/" not in stripped.lower()
    assert ":root{--a:1}" in stripped
    assert ".b{color:red}" in stripped
    assert inline in stripped


def test_document_has_no_external_url(tmp_path: Path) -> None:
    document = render(tmp_path, {})

    for forbidden in ('url("/fonts/', "url('/fonts/", "url(/fonts/", "http://", "https://"):
        assert forbidden not in document
    assert ".b{color:red}" in document


@pytest.mark.parametrize("missing", ["snapshot.js", "snapshot.css"])
def test_missing_bundle_file_fails_closed(tmp_path: Path, missing: str) -> None:
    directory = assets(tmp_path)
    (directory / missing).unlink()

    with pytest.raises(FileNotFoundError, match=re.escape(missing)):
        page.render_html({}, assets_dir=directory, public_dir=PUBLIC)


@pytest.mark.parametrize("missing", ["symbol.svg", *(f"fonts/{name}" for _, name, _ in FACES)])
def test_missing_public_file_fails_closed(tmp_path: Path, missing: str) -> None:
    public = tmp_path / "public"
    shutil.copytree(PUBLIC, public)
    (public / missing).unlink()

    with pytest.raises(FileNotFoundError, match=re.escape(Path(missing).name)):
        page.render_html({}, assets_dir=assets(tmp_path), public_dir=public)


@pytest.mark.parametrize("closer", ["</script>", "</SCRIPT>", "</ScRiPt >"])
def test_a_script_closer_in_the_bundle_fails_closed(tmp_path: Path, closer: str) -> None:
    with pytest.raises(ValueError, match=r"snapshot\.js"):
        render(tmp_path, {}, js=f'var a="{closer}";')


def test_html_bytes_is_the_utf8_of_render_html(tmp_path: Path) -> None:
    directory = assets(tmp_path)
    payload = {"meta": {"issuer": "Société €"}}
    expected = page.render_html(payload, assets_dir=directory, public_dir=PUBLIC)

    assert page.html_bytes(payload, assets_dir=directory, public_dir=PUBLIC) == expected.encode(
        "utf-8"
    )


def test_default_directories_sit_under_the_project_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert page.default_project_root() == ROOT

    shutil.copytree(PUBLIC, tmp_path / "web" / "public")
    assets(tmp_path / "web" / "dist")
    monkeypatch.setattr(page, "default_project_root", lambda: tmp_path)

    assert f"<script>{JS}</script>" in page.render_html({})


# Fix round 1 (security review): every expected value below is written by hand.


@pytest.mark.parametrize(
    "rule",
    [
        '@font-face{font-family:Geist;src:url(../fonts/Geist-Regular.woff2)format("woff2")}',
        '@font-face{font-family:Geist;src:url("../fonts/a.woff2")}',
        "@font-face{font-family:Geist;src:url('./fonts/a.woff2')}",
        "@font-face{font-family:Geist;src:url(fonts/a.woff2)}",
        "@font-face{font-family:Geist;src:url(https://cdn.example/f.woff2)}",
        '@font-face{font-family:Geist;src:url( "../fonts/a.woff2" )}',
        '@font-face{src:url("data:font/woff2;base64,AA=="),url(../fonts/a.woff2)}',
        "@font-face /* c */ { /* } */ src: url(../fonts/a.woff2); }",
        "@font-face/* a */\n/* { */{font-family:q;/* x */src:url(../fonts/a.woff2)}",
    ],
)
def test_every_non_data_font_face_is_stripped(rule: str) -> None:
    assert page.strip_external_font_faces(f".a{{x:1}}{rule}.b{{y:2}}") == ".a{x:1}.b{y:2}"


@pytest.mark.parametrize(
    "rule",
    [
        "@font-face{src:url(data:font/woff2;base64,AA//BB==)}",
        '@font-face{src:url("data:font/woff2;base64,AA==")}',
        "@font-face{src:url( 'DATA:font/woff2;base64,AA==' )}",
        "@font-face{font-family:l;src:local(Arial)}",
    ],
)
def test_a_data_or_local_font_face_is_kept(rule: str) -> None:
    css = f".a{{background:url(../img/a.png)}}{rule}"

    assert page.strip_external_font_faces(css) == css


def test_unterminated_commented_font_face_does_not_backtrack() -> None:
    css = "@font-face{" + "/**/" * 5000 + "{"

    assert page.strip_external_font_faces(css) == css


def test_vite_relative_fonts_do_not_reach_the_page(tmp_path: Path) -> None:
    css = (
        '@font-face{font-family:Geist;src:url(../fonts/Geist-Regular.woff2)format("woff2")}'
        "@font-face{font-family:Geist;src:url(./fonts/Geist-Medium.woff2)}.b{color:red}"
    )
    document = render(tmp_path, {}, css=css)

    assert "../fonts/" not in document
    assert "./fonts/" not in document
    assert ".b{color:red}" in document


@pytest.mark.parametrize(
    "css",
    [
        ".a{}</style>",
        ".a{}</STYLE><img src=x>",
        '.a{content:"</StYlE\n>"}',
        "</sty@font-face{src:url(/fonts/a.woff2)}le>",
    ],
)
def test_a_style_closer_in_the_css_fails_closed(tmp_path: Path, css: str) -> None:
    with pytest.raises(ValueError, match=r"snapshot\.css"):
        render(tmp_path, {}, css=css)


@pytest.mark.parametrize(
    "js",
    [
        'var a="<!--",b="<script>";',
        'var a="<!--<SCRIPT/x>";',
        'var a="<!--",b="<script\t>";',
        'var a="<!--",b="<script ";',
        'var a="<!--",b="<script\n";',
    ],
)
def test_a_double_escaped_script_state_fails_closed(tmp_path: Path, js: str) -> None:
    with pytest.raises(ValueError, match=r"snapshot\.js"):
        render(tmp_path, {}, js=js)


@pytest.mark.parametrize(
    "js",
    [
        'var a="<!-- -->",b="<script>";',
        'var a="<!--",b="<script>",c="-->";',
        'var a="<script>",b="<!--";',
        'var a="<!--",b="<scripts>";',
    ],
)
def test_a_script_that_ends_outside_double_escape_is_inlined(tmp_path: Path, js: str) -> None:
    assert f"<script>{js}</script></body>" in render(tmp_path, {}, js=js)


def public_copy(tmp_path: Path) -> Path:
    public = tmp_path / "public"
    shutil.copytree(PUBLIC, public)
    return public


@pytest.mark.parametrize(
    "linked",
    [
        "snapshot-assets/snapshot.js",
        "snapshot-assets/snapshot.css",
        "public/symbol.svg",
        "public/fonts",
        "public/fonts/Geist-Regular.woff2",
    ],
)
def test_a_symlinked_asset_fails_closed(tmp_path: Path, linked: str) -> None:
    directory, public = assets(tmp_path), public_copy(tmp_path)
    target = tmp_path / "elsewhere"
    (tmp_path / linked).rename(target)
    (tmp_path / linked).symlink_to(target)

    with pytest.raises(ValueError, match="link"):
        page.render_html({}, assets_dir=directory, public_dir=public)


@pytest.mark.parametrize("root_name", ["snapshot-assets", "public"])
def test_a_symlinked_asset_root_fails_closed(tmp_path: Path, root_name: str) -> None:
    directory, public = assets(tmp_path), public_copy(tmp_path)
    target = tmp_path / "elsewhere"
    (tmp_path / root_name).rename(target)
    (tmp_path / root_name).symlink_to(target)

    with pytest.raises(ValueError, match="link"):
        page.render_html({}, assets_dir=directory, public_dir=public)


def test_a_symlink_above_the_asset_roots_is_allowed(tmp_path: Path) -> None:
    real = tmp_path / "real"
    assets(real)
    public_copy(real)
    (tmp_path / "alias").symlink_to(real)

    document = page.render_html(
        {},
        assets_dir=tmp_path / "alias" / "snapshot-assets",
        public_dir=tmp_path / "alias" / "public",
    )

    assert f"<script>{JS}</script>" in document


def test_a_directory_in_place_of_an_asset_fails_closed(tmp_path: Path) -> None:
    directory = assets(tmp_path)
    (directory / "snapshot.js").unlink()
    (directory / "snapshot.js").mkdir()

    with pytest.raises(ValueError, match=r"snapshot\.js"):
        page.render_html({}, assets_dir=directory, public_dir=PUBLIC)


@pytest.mark.parametrize(
    ("payload", "title"),
    [
        ({"meta": None}, "Credit Snapshot"),
        ({"meta": {"issuer": "   ", "asOf": "2026-09-30"}}, "Credit Snapshot"),
        ({"meta": {"issuer": True}}, "Credit Snapshot"),
        ({"meta": {"issuer": "Northbridge", "asOf": 20260930}}, "Northbridge · Credit Snapshot"),
        ({"meta": {"issuer": "Northbridge", "asOf": " "}}, "Northbridge · Credit Snapshot"),
    ],
)
def test_title_ignores_blank_or_non_text_values(
    tmp_path: Path, payload: dict[str, Any], title: str
) -> None:
    assert f"<title>{title}</title>" in render(tmp_path, payload)


def test_title_trims_surrounding_whitespace(tmp_path: Path) -> None:
    meta = {"issuer": "  Northbridge \n", "asOf": "\t2026-09-30 "}
    assert "<title>Northbridge · Credit Snapshot · 2026-09-30</title>" in render(
        tmp_path, {"meta": meta}
    )


@pytest.mark.parametrize("meta", ["bad", [], 0])
def test_meta_that_is_not_an_object_fails_closed(tmp_path: Path, meta: object) -> None:
    with pytest.raises(TypeError, match="meta"):
        render(tmp_path, {"meta": meta})


def test_a_payload_that_is_not_an_object_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="payload"):
        page.render_html([], assets_dir=assets(tmp_path), public_dir=PUBLIC)  # type: ignore[arg-type]


def test_a_lone_surrogate_fails_closed_in_both_entry_points(tmp_path: Path) -> None:
    directory = assets(tmp_path)
    payload = {"meta": {"issuer": "\ud800"}}

    for build in (page.render_html, page.html_bytes):
        with pytest.raises(UnicodeEncodeError):
            build(payload, assets_dir=directory, public_dir=PUBLIC)


def public_with_symbol(tmp_path: Path, svg: str) -> Path:
    public = public_copy(tmp_path)
    (public / "symbol.svg").write_text(svg, encoding="utf-8")
    return public


@pytest.mark.parametrize(
    "svg",
    [
        "<html><svg/></html>",
        "<!-- c --><svg/>",
        "<svgx/>",
        "<svg><script>alert(1)</script></svg>",
        "<svg><SCRIPT/></svg>",
        "<svg><foreignObject/></svg>",
        '<svg><a href="JavaScript:alert(1)"/></svg>',
        '<svg onload="alert(1)"/>',
        "<svg><g ONCLICK ='x'/></svg>",
    ],
)
def test_an_unsafe_symbol_fails_closed(tmp_path: Path, svg: str) -> None:
    with pytest.raises(ValueError, match=r"symbol\.svg"):
        page.render_html(
            {}, assets_dir=assets(tmp_path), public_dir=public_with_symbol(tmp_path, svg)
        )


def test_symbol_may_open_with_a_declaration_and_is_recoloured_in_any_case(tmp_path: Path) -> None:
    svg = (
        '\n<?xml version="1.0" encoding="UTF-8"?>\n<svg version="1.1"><path fill="#0A0A0A"/></svg>'
    )
    document = page.render_html(
        {}, assets_dir=assets(tmp_path), public_dir=public_with_symbol(tmp_path, svg)
    )
    found = re.search(r'href="data:image/svg\+xml;base64,([^"]+)"', document)
    assert found is not None

    assert base64.b64decode(found.group(1)).decode("utf-8") == svg.replace("#0A0A0A", "#1D4ED8")


@pytest.mark.parametrize("directory", ["assets_dir", "public_dir"])
def test_a_falsy_directory_is_not_replaced_by_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, directory: str
) -> None:
    class Empty(type(tmp_path)):  # type: ignore[misc]
        def __bool__(self) -> bool:
            return False

    given = {"assets_dir": assets(tmp_path / "given"), "public_dir": PUBLIC}
    given[directory] = Empty(given[directory])
    monkeypatch.setattr(page, "default_project_root", lambda: tmp_path / "absent")

    assert f"<script>{JS}</script>" in page.render_html({}, **given)
