"""ANALYTICAL-Q-024: keyword-only guesses never yield a Tier-1 category."""

import base64
import json
from datetime import UTC, datetime

import pytest

from deploy_workflow.intel import email_parsers as ep
from deploy_workflow.intel import fusion


def _parse(dom: str, subject: str, body: str = "x") -> ep.ParsedVendorStory:
    eml = (
        f"From: a@{dom}\r\nSubject: {subject}\r\nDate: Tue, 01 Dec 2026 12:00:00 +0000\r\n"
        f"Message-ID: <m1@v>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{body}"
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
    return ep.parse_vendor_envelope(env, expected_domain=dom)[0]


@pytest.mark.parametrize(
    ("dom", "subject", "body"),
    [
        ("rbccm.com", "2027 Credit Outlook: spreads to grind tighter", "x"),
        ("rbccm.com", "Weekly: no downgrades expected this quarter", "x"),
        ("creditsightsmail.com", "Default rates edge lower in November", "x"),
        ("bloomberg.net", "EU LEVFIN DAILY", "Quiet session; default rates remain low at 1%."),
        (
            "bloomberg.net",
            "EU LEVFIN DAILY",
            "Primary slows ahead of holidays. Desk outlook: constructive into January.",
        ),
    ],
)
def test_keyword_only_guess_is_commentary_and_not_solid(dom: str, subject: str, body: str) -> None:
    story = _parse(dom, subject, body)
    assert story.event_category == "commentary"
    item = fusion.FusionItem(
        story.item_key,
        story.title,
        story.event_category,
        story.publisher_family,
        datetime(2026, 12, 1, tzinfo=UTC),
        (fusion.LaneHit("vendor_email", 1),),
    )
    assert fusion.score_item(item).confidence == "not_solid"


@pytest.mark.parametrize(
    ("subject", "category"),
    [
        ("Q3 earnings preview: downgrade risk", "earnings"),
        ("New issue pipeline amid default worries", "primary_issuance"),
        ("Covenant waiver talks as default risk rises", "covenant"),
        ("Default rates edge lower in November", "commentary"),
    ],
)
def test_a_tier1_keyword_does_not_mask_a_later_non_tier1_match(subject: str, category: str) -> None:
    assert _parse("rbccm.com", subject).event_category == category
