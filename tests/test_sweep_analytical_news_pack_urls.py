"""Q-053: scheme-less, backslash and protocol-relative URLs are scrubbed; plain figures are not."""

import pytest

from deploy_workflow.intel.news_pack import _scrub_urls


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("read at ft.com/content/abc now", "read at now"),
        ("see example.com/a/b?c=d later", "see later"),
        ("short bit.ly/3abc link", "short link"),
        ("go https:\\\\example.com\\a now", "go now"),
        ("img //cdn.example.com/x end", "img end"),
        ("host Www.Example.CO.UK/page tail", "host tail"),  # www. branch, any case
        ("host news.example.co.uk/page tail", "host tail"),  # scheme-less branch, lowercase TLD
    ],
)
def test_url_forms_without_standard_scheme_are_removed(text: str, kept: str) -> None:
    assert _scrub_urls(text) == kept


@pytest.mark.parametrize(
    "text",
    [
        "Leverage moved 1.5/2 turns",
        "Terms e.g./i.e. as defined",
        "Net debt/EBITDA of 3.5x/4.0x",
        "net.debt/EBITDA 4.1x",
        "Revenue and/or margin 12.5%/13%",
        "Q3 vs Q4/Q1 2026",
        "Spread 250bps/300bps",
    ],
)
def test_ordinary_ratios_and_abbreviations_are_untouched(text: str) -> None:
    assert _scrub_urls(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "SAP.DE/ADS.DE rallied",
        "BMW.DE/VOW3.DE spread",
        "Pair SAP.DE/ADS.DE rallied",
    ],
)
def test_reuters_ric_pairs_are_untouched(text: str) -> None:
    assert _scrub_urls(text) == text
