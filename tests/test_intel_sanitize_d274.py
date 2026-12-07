"""Contact redaction regressions from the independent D274 answer key."""

from __future__ import annotations

import pytest

from deploy_workflow.intel.sanitize import sanitize_eml_bytes


@pytest.mark.parametrize(
    ("body", "expected", "check_subject"),
    [
        pytest.param(
            "Rating affirmed at BB. Primary Credit Analyst: Jane Doe | +44 20 7000 0000",
            "Rating affirmed at BB.",
            False,
            id="K1",
        ),
        pytest.param(
            "Northbridge rating affirmed. Primary Credit Analyst: Jane Doe | +1 202-555-0100"
            " | jane.doe@spglobal.com",
            "Northbridge rating affirmed.",
            True,
            id="K2",
        ),
        pytest.param(
            "Northbridge rating affirmed. Primary Credit Analyst: Jane Doe; +1 202-555-0100;"
            " Revenue target is EUR 12.5m.",
            "Northbridge rating affirmed.",
            False,
            id="K3",
        ),
        pytest.param(
            "Northbridge rating affirmed. Primary Credit Analyst: Jane Doe (lead analyst),"
            " +1 202-555-0100; Revenue target is EUR 12.5m.",
            "Northbridge rating affirmed.",
            False,
            id="K4",
        ),
        pytest.param(
            "Northbridge rating affirmed.\nDesk roster:\nAnalyst: Jane Doe\nJohn Roe\n"
            "+1 202-555-0100\nRevenue target is EUR 12.5m.",
            "Northbridge rating affirmed.\nRevenue target is EUR 12.5m.",
            False,
            id="K5",
        ),
        pytest.param(
            "Northbridge rating affirmed.\nDesk roster:\nJane Doe, lead analyst,"
            " jane.doe@spglobal.com\nJohn Roe\n+1 202-555-0100\nRevenue target is EUR 12.5m.",
            "Northbridge rating affirmed.\nRevenue target is EUR 12.5m.",
            False,
            id="K6",
        ),
        pytest.param(
            "Desk roster:\nAnalyst: Jane Doe\nJohn Roe\n212-555-0100\nLeverage remains at 4.1x.",
            "Leverage remains at 4.1x.",
            False,
            id="K7",
        ),
        pytest.param(
            "Revenue forecast from the lead analyst: 950 1025 1100 1180",
            "Revenue forecast from the lead analyst: 950 1025 1100 1180",
            False,
            id="K8",
        ),
    ],
)
def test_d274_sanitizer_contact_records(body: str, expected: str, check_subject: bool) -> None:
    subject = body if check_subject else "Synthetic update"
    eml = (
        "From: Research <alerts@spglobal.com>\r\n"
        f"Subject: {subject}\r\n"
        "Date: Tue, 01 Dec 2026 12:00:00 +0000\r\n"
        "Message-ID: <d274@example>\r\n\r\n"
        f"{body}"
    ).encode()
    result = sanitize_eml_bytes(eml)
    expected_subject = "Northbridge rating affirmed." if check_subject else "Synthetic update"
    assert (result.body_text, result.subject) == (expected, expected_subject)
