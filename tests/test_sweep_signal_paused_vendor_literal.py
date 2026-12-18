"""The paused-vendor condition is a literal; it names the vendor-email kind (SIGNAL-Q-018)."""

from __future__ import annotations

from deploy_workflow.signal import feedview
from deploy_workflow.signal.store import VENDOR_EMAIL


def test_paused_vendor_condition_names_the_vendor_email_kind() -> None:
    assert f"kind = '{VENDOR_EMAIL}' AND state <> 'approved'" in feedview._PAUSED_VENDOR
