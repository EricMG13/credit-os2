"""Credit-text fidelity regressions from the independent D272 answer key."""

from __future__ import annotations

import pytest

from deploy_workflow.intel.sanitize import sanitize_eml_bytes


def _eml(body: str, subject: str = "Synthetic update") -> bytes:
    return (
        "From: Research <alerts@spglobal.com>\r\n"
        f"Subject: {subject}\r\n"
        "Date: Tue, 01 Dec 2026 12:00:00 +0000\r\n"
        "Message-ID: <d272@example>\r\n\r\n"
        f"{body}"
    ).encode()


# (case id, field, subject, body, expected text of that field)
CASES: list[tuple[str, str, str, str, str]] = [
    # ---- Failure 1: a standalone notice line after a headline drops what follows ----
    (
        "F1a-notice-midbody-same-paragraph",
        "body",
        "Synthetic update",
        (
            "Northbridge priced EUR 500m TLB.\n"
            "This message is intended for institutional investors only.\n"
            "Northbridge refinanced the term loan."
        ),
        "Northbridge priced EUR 500m TLB.\nNorthbridge refinanced the term loan.",
    ),
    (
        "F1b-notice-midbody-own-paragraph",
        "body",
        "Synthetic update",
        (
            "Northbridge priced EUR 500m TLB.\n\n"
            "This message is intended for institutional investors only.\n\n"
            "Northbridge refinanced the term loan."
        ),
        "Northbridge priced EUR 500m TLB.\n\nNorthbridge refinanced the term loan.",
    ),
    (
        "F1c-unsubscribe-midbody",
        "body",
        "Synthetic update",
        (
            "Northbridge priced EUR 500m TLB.\n"
            "Unsubscribe from this alert in your preferences.\n"
            "Northbridge refinanced the term loan."
        ),
        "Northbridge priced EUR 500m TLB.\nNorthbridge refinanced the term loan.",
    ),
    # ---- Failure 2: a contact roster strips prices from the credit line after it ----
    (
        "F2a-quote-after-roster",
        "body",
        "Synthetic update",
        "Desk roster:\nJane Doe\n+44 20 7000 0000\nTrade quote 99.875 100.125",
        "Trade quote 99.875 100.125",
    ),
    (
        "F2b-figures-after-roster-entry-with-phone",
        "body",
        "Synthetic update",
        "Desk roster:\nJane Doe 212-555-0100\nRevenue 950 1025 1100 1180",
        "Revenue 950 1025 1100 1180",
    ),
    (
        "F2c-quote-sentence-after-roster-and-blank",
        "body",
        "Synthetic update",
        (
            "Desk roster:\nJane Doe 212-555-0100\n\n"
            "Northbridge 2029 notes quoted 99.875 100.125 after the EUR 500m tap."
        ),
        "Northbridge 2029 notes quoted 99.875 100.125 after the EUR 500m tap.",
    ),
    # ---- Failure 3: a contact word inside an analytical sentence drops the sentence ----
    (
        "F3a-analyst-colon-midsentence",
        "body",
        "Synthetic update",
        "Rating view from the lead analyst: Northbridge leverage falls to 4.1x by 2027.",
        "Rating view from the lead analyst: Northbridge leverage falls to 4.1x by 2027.",
    ),
    (
        "F3b-contact-colon-midsentence",
        "body",
        "Synthetic update",
        "Lenders should contact: the agent bank by 12 March to commit to the EUR 500m TLB.",
        "Lenders should contact: the agent bank by 12 March to commit to the EUR 500m TLB.",
    ),
    (
        "F3c-desk-roster-phrase-midsentence",
        "body",
        "Synthetic update",
        "Northbridge said the desk roster change at its lenders did not affect TLB pricing.",
        "Northbridge said the desk roster change at its lenders did not affect TLB pricing.",
    ),
    (
        "F3d-midline-analyst-contact-clause-removed-sentence-kept",
        "body",
        "Synthetic update",
        (
            "Northbridge rating affirmed at BB. Primary Credit Analyst: Jane Doe, London "
            "+44 20 7000 0000"
        ),
        "Northbridge rating affirmed at BB.",
    ),
    (
        "F3e-subject-analyst-colon-midsentence",
        "subject",
        "Northbridge cut to B+; lead analyst: weaker FCF drives the action",
        "Northbridge cut to B+.",
        "Northbridge cut to B+; lead analyst: weaker FCF drives the action",
    ),
    (
        "F3f-call-and-price-run-in-sentence",
        "body",
        "Synthetic update",
        "Northbridge will call the 2027 notes at 101.5; bonds traded 99.875 100.125.",
        "Northbridge will call the 2027 notes at 101.5; bonds traded 99.875 100.125.",
    ),
    (
        "F3g-contact-the-desk-sentence",
        "body",
        "Synthetic update",
        "Contact the desk for the full EUR 500m TLB allocation; spreads 325 350 375.",
        "Contact the desk for the full EUR 500m TLB allocation; spreads 325 350 375.",
    ),
    # ---- Controls: required stripping (spec W2, owner D-PR-11) must still happen ----
    (
        "C1-sp-real-time-alert",
        "body",
        "Synthetic update",
        "Real time alert set for Northbridge Holdings.\nNorthbridge was lowered to B+ from BB-.",
        "Northbridge was lowered to B+ from BB-.",
    ),
    (
        "C2-bloomberg-alert-banner",
        "body",
        "Synthetic update",
        "Alert: NBH NEWS\nNorthbridge priced EUR 500m TLB.",
        "Northbridge priced EUR 500m TLB.",
    ),
    (
        "C3-external-content-tag",
        "body",
        "Synthetic update",
        (
            "[EXTERNAL CONTENT: This message came from outside the organisation]\n"
            "Revenue 950 1025 1100 1180"
        ),
        "Revenue 950 1025 1100 1180",
    ),
    (
        "C4-desk-roster-with-phones-and-email",
        "body",
        "Synthetic update",
        (
            "Northbridge priced EUR 500m TLB.\n\n"
            "Desk roster:\nJane Doe\n+44 20 7000 0000\n"
            "John Roe | +1 212 555 0100 | john.roe@spglobal.com"
        ),
        "Northbridge priced EUR 500m TLB.",
    ),
    (
        "C5-mar-legal-footer-block",
        "body",
        "Synthetic update",
        (
            "Northbridge priced EUR 500m TLB.\n\n"
            "Market Abuse Regulation disclosure:\n"
            "This communication is intended for the named recipient only.\n"
            "Unauthorised distribution is prohibited.\n\n"
            "Copyright 2026 Example Research Ltd."
        ),
        "Northbridge priced EUR 500m TLB.",
    ),
    (
        "C6-terminal-notice-then-contact-line",
        "body",
        "Synthetic update",
        (
            "Northbridge refinanced the term loan.\n"
            "This message is intended for institutional investors only.\n"
            "Analyst: Jane Doe, +44 20 7000 0000, jane.doe@spglobal.com"
        ),
        "Northbridge refinanced the term loan.",
    ),
    (
        "C7-primary-credit-analyst-record-line",
        "body",
        "Synthetic update",
        (
            "Northbridge debt is EUR 500m.\n"
            "Primary Credit Analyst: Jane Doe, London +44 20 7000 0000; jane.doe@spglobal.com\n"
            "The term loan matures in 2029."
        ),
        "Northbridge debt is EUR 500m.\nThe term loan matures in 2029.",
    ),
    (
        "C8-labelled-phone-midsentence",
        "body",
        "Synthetic update",
        "Northbridge rating affirmed. Phone: +44 7700 900000. Revenue target is EUR 12.5m.",
        "Northbridge rating affirmed. Revenue target is EUR 12.5m.",
    ),
]


@pytest.mark.parametrize(
    ("field", "subject", "body", "expected"),
    [
        pytest.param(field, subject, body, expected, id=case_id)
        for case_id, field, subject, body, expected in CASES
    ],
)
def test_d272_sanitizer_fidelity(field: str, subject: str, body: str, expected: str) -> None:
    result = sanitize_eml_bytes(_eml(body, subject))
    actual = result.body_text if field == "body" else result.subject
    assert actual == expected
