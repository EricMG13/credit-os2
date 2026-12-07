"""Contact redaction regressions from the independent D284 answer key."""

from __future__ import annotations

import pytest

from deploy_workflow.intel.sanitize import sanitize_eml_bytes


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(
            "Eastbridge held at BB-. Primary Credit Analyst: Maya Chen",
            "Eastbridge held at BB-.",
            id="R1",
        ),
        pytest.param(
            "Eastbridge held at BB-. | Contact: Jonah Reed |",
            "Eastbridge held at BB-.",
            id="R2",
        ),
        pytest.param(
            "Eastbridge held at BB-. Analyst: Elin Hart, 01 99 00 00 10",
            "Eastbridge held at BB-.",
            id="R3",
        ),
        pytest.param(
            "Eastbridge held at BB-. Contact: Avery Wells, 202 5550132",
            "Eastbridge held at BB-.",
            id="R4",
        ),
        pytest.param(
            "Revenue forecast from the lead analyst: 875 925 1000 1075",
            "Revenue forecast from the lead analyst: 875 925 1000 1075",
            id="R5",
        ),
        pytest.param(
            "Refinancing amounts from the lead analyst: 750 900 1200 (EUR m).",
            "Refinancing amounts from the lead analyst: 750 900 1200 (EUR m).",
            id="R6",
        ),
        pytest.param(
            "Credit forecast from the lead analyst: EBITDA (GBP m) 125 175 1050.",
            "Credit forecast from the lead analyst: EBITDA (GBP m) 125 175 1050.",
            id="R7",
        ),
        pytest.param(
            "FCF forecast from the lead analyst: +120 180 240 300 (EUR m).",
            "FCF forecast from the lead analyst: +120 180 240 300 (EUR m).",
            id="R8",
        ),
    ],
)
def test_d284_sanitizer_contact_clauses(line: str, expected: str) -> None:
    eml = (
        "From: Research <alerts@spglobal.com>\r\n"
        f"Subject: {line}\r\n"
        "Date: Tue, 01 Dec 2026 12:00:00 +0000\r\n"
        "Message-ID: <d284@example>\r\n\r\n"
        f"{line}"
    ).encode()
    result = sanitize_eml_bytes(eml)
    assert (result.body_text, result.subject) == (expected, expected)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param(
            "Northbridge rating affirmed.\n"
            "Desk roster:\n"
            "Jane Doe, +44 20 7000 0000 (desk lead)\n"
            "John Roe\n"
            "+1 202-555-0100\n"
            "Revenue target is EUR 12.5m.",
            "Northbridge rating affirmed.\nRevenue target is EUR 12.5m.",
            id="R9",
        ),
    ],
)
def test_d284_sanitizer_annotated_roster(body: str, expected: str) -> None:
    eml = (
        "From: Research <alerts@spglobal.com>\r\n"
        "Subject: Northbridge rating affirmed.\r\n"
        "Date: Tue, 01 Dec 2026 12:00:00 +0000\r\n"
        "Message-ID: <d284-r9@example>\r\n\r\n"
        f"{body}"
    ).encode()
    assert sanitize_eml_bytes(eml).body_text == expected
