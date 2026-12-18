"""Q-055: dot look-alikes do not hide a portal host."""

import pytest

from deploy_workflow.intel.leak_guard import (
    BLOCKED_PORTAL_HOST,
    check_outbound_text,
    contains_portal_host,
)


@pytest.mark.parametrize(
    "text",
    [
        "www\u3002bloomberg\u3002com",
        "www\uff61bloomberg\uff61com",
        "www\u2024bloomberg\u2024com",
        "www%E3%80%82bloomberg%E3%80%82com",
    ],
)
def test_dot_lookalikes_do_not_hide_a_portal_host(text: str) -> None:
    assert contains_portal_host(text)
    assert check_outbound_text(text) == BLOCKED_PORTAL_HOST


def test_unrelated_ideographic_full_stop_text_is_not_blocked() -> None:
    assert check_outbound_text("\u4fe1\u7528\u8bc4\u7ea7\u3002\u5df2\u786e\u8ba4\u3002") is None
