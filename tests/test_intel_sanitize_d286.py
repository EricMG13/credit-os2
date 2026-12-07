"""Contact and credit-text regressions from the frozen D286 review probe."""

from __future__ import annotations

import base64
import json
from email.message import EmailMessage
from email.policy import SMTP

import pytest

from deploy_workflow.intel.sanitize import parse_import_envelope

HEADLINE = "Oakmere remains at BB."
SUBJECT = "Synthetic credit update"
CREDIT = "Maturities begin in FY28."
ROSTER = "Desk roster:"


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(
            HEADLINE + " (Analyst: Lina Moss, 020 7946 0945)",
            HEADLINE,
            id="parenthetical-contact-clause",
        ),
        pytest.param(
            HEADLINE + " |Analyst: Nia Price | +44 20 7946 0941",
            HEADLINE,
            id="pipe-no-space",
        ),
        pytest.param(
            "Oakmere remains at BB;Analyst: Teo Shah; +44 20 7946 0946",
            "Oakmere remains at BB",
            id="semicolon-no-space",
        ),
        pytest.param(
            HEADLINE + " — Analyst: Nia Price, 020 7946 0941",
            HEADLINE,
            id="em-dash-before-label",
        ),
        pytest.param(
            HEADLINE + " / Contact: Teo Shah, 020 7946 0946",
            HEADLINE,
            id="slash-before-label",
        ),
        pytest.param(
            HEADLINE + " |\u00a0Analyst: Orla Banks, +44 20 7946 0947",
            HEADLINE,
            id="nbsp-after-pipe",
        ),
        pytest.param(
            "Summary: Analyst: Nia Price | +44 20 7946 0941",
            "Summary",
            id="label-after-summary-heading",
        ),
        pytest.param(
            "analyst: Nia Price, +44 20 7946 0941",
            "",
            id="lowercase-label-at-line-start",
        ),
    ],
)
def test_d286_contact_clauses(line: str, expected: str) -> None:
    assert _sanitize(line, line) == (expected, expected, expected)


@pytest.mark.parametrize(
    ("entries", "credit"),
    [
        pytest.param(
            ("Nia (CFA), +44 20 7946 0941", "Caleb Moss", "+1 202-555-0141"),
            (),
            id="first-name-with-credential-and-phone",
        ),
        pytest.param(
            ("Lina Moss", "020 7946 0945"),
            ("Net Leverage (4.1x 3.8x 3.5x)",),
            id="credit-multiples-in-parentheses",
        ),
        pytest.param(
            ("Lina Moss", "020 7946 0945"),
            ("Liquidity Coverage (USD 125m 150m 175m)",),
            id="credit-amounts-in-parentheses",
        ),
        pytest.param(
            ("Lina Moss", "020 7946 0945"),
            ("Revenue (125 150 175 200)",),
            id="single-word-credit-heading-with-figures",
        ),
    ],
)
def test_d286_roster(entries: tuple[str, ...], credit: tuple[str, ...]) -> None:
    body = "\n".join((HEADLINE, ROSTER, *entries, *credit, CREDIT))
    expected = "\n".join((HEADLINE, *credit, CREDIT))
    assert _sanitize(SUBJECT, body) == (SUBJECT, expected, expected)


def _sanitize(subject: str, body: str) -> tuple[str, str, str]:
    message = EmailMessage(policy=SMTP)
    message["From"] = "Research <alerts@spglobal.com>"
    message["Subject"] = subject
    message["Date"] = "Tue, 01 Dec 2026 12:00:00 +0000"
    message["Message-ID"] = "<synthetic-d284-review@example.com>"
    message.set_content(body, cte="quoted-printable")
    raw = json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "rereview2",
            "exported_at_utc": "2026-12-01T12:00:00+00:00",
            "mailbox_folder": "S&P",
            "raw_eml_b64": base64.b64encode(message.as_bytes()).decode(),
        }
    ).encode()
    result = parse_import_envelope(raw, expected_domain="spglobal.com")
    return result.subject, result.body_text, result.summary
