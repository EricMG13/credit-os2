"""ANALYTICAL-Q-029: Moody's and Fitch issuer hints are the issuer name only."""

import base64
import json

import pytest

from deploy_workflow.intel import email_parsers as ep


def _hints(dom: str, subject: str) -> tuple[str, ...]:
    eml = (
        f"From: a@{dom}\r\nSubject: {subject}\r\nDate: Tue, 01 Dec 2026 12:00:00 +0000\r\n"
        f"Message-ID: <m1@v>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nx"
    ).encode()
    env = json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "1",
            "mailbox_folder": "Inbox",
            "exported_at_utc": "2026-12-01T12:05:00Z",
            "raw_eml_b64": base64.b64encode(eml).decode(),
        }
    ).encode()
    return ep.parse_vendor_envelope(env, expected_domain=dom)[0].issuer_hints


@pytest.mark.parametrize(
    ("dom", "subject", "issuer"),
    [
        ("moodys.com", "Moody's places Altice France on review for downgrade", "Altice France"),
        ("moodys.com", "Moody's upgrades McDonald's Corporation to Baa1", "McDonald's Corporation"),
        ("moodys.com", "Moody's Ratings assigns B2 to Foo Holdings' new term loan", "Foo Holdings"),
        (
            "fitchratings.com",
            "Fitch Affirms Foo Group Holdings, Outlook Stable",
            "Foo Group Holdings",
        ),
        ("fitchratings.com", "Fitch Upgrades Foo S.A.'s IDR to 'BB'", "Foo S.A."),
        (
            "moodys.com",
            "Moody's affirms Telefonica's Baa3 ratings; outlook stable",
            "Telefonica",
        ),
        ("moodys.com", "Moody's affirms Banco Santander's A2 ratings", "Banco Santander"),
        ("moodys.com", "Moody's downgrades Foo's B3 CFR", "Foo"),
        ("moodys.com", "Moody's downgrades Foo Holdings' Caa1 CFR", "Foo Holdings"),
        ("fitchratings.com", "Fitch Affirms Foo's BBB+ IDR", "Foo"),
    ],
)
def test_issuer_hint_is_the_issuer(dom: str, subject: str, issuer: str) -> None:
    assert _hints(dom, subject) == (issuer,)
