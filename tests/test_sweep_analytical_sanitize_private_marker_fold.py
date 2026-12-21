"""ANALYTICAL-Q-005: private-marker quarantine must see through invisible/compat characters."""

from __future__ import annotations

import pytest

from deploy_workflow.intel import sanitize as s


def _mk(body: str) -> bytes:
    return (
        "From: Alerts <alerts@moodys.com>\nTo: desk@example.org\nSubject: Rating Action\n"
        "Date: Mon, 01 Dec 2026 10:00:00 +0000\nMessage-ID: <a@b>\nMIME-Version: 1.0\n"
        "Content-Type: text/plain; charset=utf-8\nContent-Transfer-Encoding: 8bit\n\n"
        f"Issuer upgraded to B1 on the new term loan facility. {body}\n"
    ).encode()


@pytest.mark.parametrize(
    "text",
    [
        "MNPI attached",
        "MN\u00adPI attached",
        "MN\u200ePI attached",
        "MN\u200fPI attached",
        "MN\u202bPI attached",
        "MN\u202aPI\u202c attached",
        "MN\u2061PI attached",
        "MN\u2064PI attached",
        "\uff2d\uff2e\uff30\uff29 attached",
        "Debt\u00addomain",
        "Private inv\u00adestor note",
        "\uff2c\uff2f\uff32 note",
        "L\u00adOR note",
        "M\u115fNPI attached",
        "Debt\u1160domain",
        "Private\u3164investor note",
        "L\uffa0OR note",
        "see\u3164MNPI",
    ],
)
def test_private_marker_variants_quarantined(text: str) -> None:
    with pytest.raises(s.QuarantineError) as exc:
        s.sanitize_eml_bytes(_mk(text), expected_domain="moodys.com")
    assert "QUARANTINE_PRIVATE_MARKER" in str(exc.value)


@pytest.mark.parametrize(
    "text",
    ["The colour is blue", "lor ipsum", "Lor ipsum", "l\u00ador note", "Florence and dolor"],
)
def test_lor_case_sensitivity_preserved(text: str) -> None:
    r = s.sanitize_eml_bytes(_mk(text), expected_domain="moodys.com")
    assert "Issuer upgraded to B1" in r.body_text
