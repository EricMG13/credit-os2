"""ANALYTICAL-Q-001: zero-width characters must not hide URLs from the email sanitizer."""

from __future__ import annotations

import base64
import json

import pytest

from deploy_workflow.intel import email_parsers as ep
from deploy_workflow.intel import sanitize as s

SPLIT_FORMS = [
    "see ht\u200btps://evil.example/leak now",
    "see www\u200b.evil.example/leak now",
    "see https\u2060://evil.example/leak now",
]


def _eml(body: str, sender: str = "a@moodys.com", subject: str = "hi") -> bytes:
    return (
        f"From: {sender}\r\nTo: b@x.com\r\nSubject: {subject}\r\nMessage-ID: <1@m>\r\n"
        "Date: Mon, 1 Dec 2025 10:00:00 +0000\r\nMIME-Version: 1.0\r\n"
        f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n"
    ).encode()


@pytest.mark.parametrize("body", SPLIT_FORMS)
def test_sanitize_body_has_no_split_url(body: str) -> None:
    result = s.sanitize_eml_bytes(_eml(body))
    assert "evil.example" not in result.body_text


@pytest.mark.parametrize("split", ["ht\u200btps", "https\u2060", "ht\ufefftps"])
def test_bloomberg_summary_has_no_split_url(split: str) -> None:
    body = f"Acme Corp prices notes. Details {split}://evil.example/leak?token=abc end."
    eml = _eml(body, sender="alerts@bloomberg.net", subject="Acme prices notes")
    env = json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "1",
            "exported_at_utc": "2025-12-01T10:00:00+00:00",
            "mailbox_folder": "Bloomberg",
            "raw_eml_b64": base64.b64encode(eml).decode(),
        }
    ).encode()
    stories = ep.parse_vendor_envelope(env, shared_excerpt_permitted=True)
    assert stories
    for story in stories:
        assert "evil.example" not in story.summary
        assert "evil.example" not in story.title


def test_split_portal_url_harvested_like_unsplit() -> None:
    plain = "see https://app.creditsights.com/doc?id=1&utm=zz now"
    split = "see ht\u200btps://app.creditsights.com/doc?id=1&utm=zz now"
    expected = s.sanitize_eml_bytes(_eml(plain)).portal_urls
    assert expected
    assert s.sanitize_eml_bytes(_eml(split)).portal_urls == expected
