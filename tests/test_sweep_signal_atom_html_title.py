"""An Atom <title type="html"> is HTML text: its tags and entities read as plain text
(SIGNAL-Q-010). Untyped, text and xhtml Atom titles and RSS titles are unchanged."""

import pytest

from deploy_workflow.signal.feeds import parse_feed


def _title(attrs: str, text: str) -> str:
    body = (
        '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        f"<title{attrs}>{text}</title>"
        '<link href="https://x.test/a"/><updated>2026-01-01T00:00:00Z</updated>'
        "</entry></feed>"
    ).encode()
    return parse_feed(body)[0].title


@pytest.mark.parametrize("attrs", [' type="html"', ' type="HTML"'])
def test_html_title_reads_as_plain_text(attrs: str) -> None:
    assert _title(attrs, "Moody&amp;#8217;s &lt;b&gt;cuts&lt;/b&gt;") == "Moody\u2019s cuts"


@pytest.mark.parametrize("attrs", ["", ' type="text"'])
def test_untyped_and_text_titles_keep_their_characters(attrs: str) -> None:
    assert _title(attrs, "Spreads &lt;T+200 and AT&amp;T") == "Spreads <T+200 and AT&T"
