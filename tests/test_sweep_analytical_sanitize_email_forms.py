"""ANALYTICAL-Q-015: vendor-mail addresses are stripped in non-ASCII, fullwidth and
soft-hyphenated forms exactly like the ASCII form."""

import pytest

from deploy_workflow.intel import sanitize as s


def _mail(body: str) -> bytes:
    return (
        "From: Alerts <alerts@moodys.com>\nTo: desk@example.org\nSubject: Rating Action\n"
        "Date: Mon, 01 Dec 2026 10:00:00 +0000\nMessage-ID: <a@b>\nMIME-Version: 1.0\n"
        "Content-Type: text/plain; charset=utf-8\nContent-Transfer-Encoding: 8bit\n\n"
        f"Issuer upgraded to B1 on the new term loan facility. {body}\n"
    ).encode()


def _body(text: str) -> str:
    return s.sanitize_eml_bytes(_mail(text), expected_domain="moodys.com").body_text


_TAIL = "Issuer upgraded to B1 on the new term loan facility."


@pytest.mark.parametrize(
    "address",
    [
        "bob.smith@bank.com",
        "bob@bücher.de",
        "bob＠bank.com",
        "bob@ba\u00adnk.com",
        "bo\u200eb@bank.com",
        "bob@bank.рф",
        "bob@[10.0.0.1]",
        "bob@[IPv6:2001:db8::1]",
        "bob@\uff3bIPv6:2001:db8::1\uff3d",
        "bob@[IP\u00adv6:2001:db8::1]",
        "bob@[\u00adIPv6:2001:db8::1]",
        "bob@[\u00ad\u00adIPv6:2001:db8::1]",
        "bob@[I\u00ad\u00adPv6:2001:db8::1]",
        "bob@[IPv6:2001:db8::192\u30020\u20242\uff611]",
        "bo\u3164b@bank.com",
        "bob@bank\uff0ecom",
        "bob@bank\u3002com",
        "bob@bank\u2024com",
        "bob@bank\uff61com",
    ],
)
def test_address_removed_like_ascii(address: str) -> None:
    out = _body(f"Contact {address} now")
    assert out.endswith("Contact now"), out
    assert "bob" not in out and "@" not in out and "＠" not in out


def test_text_without_address_unchanged() -> None:
    assert _body("Spread at 350 bp, see ＠ note and a@b").endswith("see ＠ note and a@b")
    assert _TAIL in _body("Nothing here")
