"""Q-056: addresses with a Unicode TLD are blocked; plain text is not."""

import pytest

from deploy_workflow.intel.leak_guard import check_outbound_text


@pytest.mark.parametrize(
    "text", ["ivan@\u043f\u043e\u0447\u0442\u0430.\u0440\u0444", "a@b.\u4e2d\u56fd", "a.b@corp.com"]
)
def test_email_with_unicode_tld_is_blocked(text: str) -> None:
    assert check_outbound_text(text) == "blocked_email_address"


@pytest.mark.parametrize(
    "text",
    [
        "\u0418\u0432\u0430\u043d \u043f\u043e\u0447\u0442\u0430.\u0440\u0444",
        "a.b @ corp.com",
        "a.b@corp",
        "call at 3 @ 4.5x",
    ],
)
def test_text_without_an_address_is_not_blocked(text: str) -> None:
    assert check_outbound_text(text) is None
