"""D299 /code-review findings: body choice, source-wrapped redaction, NBSP boilerplate."""

from __future__ import annotations

from deploy_workflow.intel import sanitize as s
from tests.test_intel_sanitize import _eml, _env


def _alt(plain: str, html: str) -> bytes:
    body = (
        "MIME-Version: 1.0\r\nContent-Type: multipart/alternative; boundary=y\r\n\r\n"
        f"--y\r\nContent-Type: text/plain\r\n\r\n{plain}\r\n"
        f"--y\r\nContent-Type: text/html\r\n\r\n{html}\r\n--y--\r\n"
    )
    return _eml(b=body, m="p").replace(b"\r\n\r\nMIME-Version", b"\r\nMIME-Version", 1)


def _html(html: str) -> bytes:
    return _eml(b=html, h="Content-Type: text/html; charset=utf-8\r\n")


def _body(eml: bytes) -> str:
    return s.parse_import_envelope(_env(eml), expected_domain="spglobal.com").body_text


def test_a1_stub_plain_part_yields_to_html() -> None:
    html = "<p>Eastbridge held at BB-. Leverage remains at 4.1x and liquidity is ample.</p>"
    assert _body(_alt("View in browser", html)) == (
        "Eastbridge held at BB-. Leverage remains at 4.1x and liquidity is ample."
    )


def test_a2_plain_part_used_when_not_a_stub() -> None:
    text = "Eastbridge held at BB-. Leverage 4.1x."
    assert _body(_alt(text, f"<p>{text}</p>")) == text


def test_a3_split_contact_label_and_value_are_redacted() -> None:
    body = _body(
        _html("<p>Eastbridge held at BB-.</p><p>Analyst: John\n Smith, +1 212-555-1234</p>")
    )
    assert body == "Eastbridge held at BB-."


def test_a4_source_newlines_collapse_inside_paragraph() -> None:
    assert _body(_html("<p>Revenue grew\nby 5%.</p><p>Net leverage is 4.1x.</p>")) == (
        "Revenue grew by 5%.\n\nNet leverage is 4.1x."
    )


def test_a5_nbsp_footer_is_dropped() -> None:
    html = (
        "<p>Eastbridge held at BB-.</p>"
        "<p>Market&nbsp;Abuse&nbsp;Regulation: disclosure text</p><p>more</p>"
    )
    assert _body(_html(html)) == "Eastbridge held at BB-."
