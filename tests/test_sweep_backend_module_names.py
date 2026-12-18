"""BACKEND-Q-012: no code is both named and listed as unnamed."""

from __future__ import annotations

from deploy_workflow import credit_os_chips as chips
from deploy_workflow import credit_snapshot as snap


def test_named_covenant_code_still_draws_its_name():
    assert snap.reader_text("CP-4A reads it.", chips.module_names(None)) == (
        "Covenant capacity reads it."
    )


def test_unnamed_codes_hold_no_named_module():
    assert not snap.UNNAMED_CODES & set(chips.MODULE_NAMES)
