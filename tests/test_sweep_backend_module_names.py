"""BACKEND-Q-012: CP-MODEL has a reader name; the named CP-4x codes are not 'unnamed'."""

from __future__ import annotations

from deploy_workflow import credit_os_chips as chips
from deploy_workflow import credit_snapshot as snap


def test_cp_model_reads_by_name_not_code():
    text = snap.reader_text("See CP-MODEL for the cash flow.", chips.module_names(None))
    assert "CP-MODEL" not in text
    assert "Cash flow model" in text


def test_named_covenant_code_still_draws_its_name():
    assert snap.reader_text("CP-4A reads it.", chips.module_names(None)) == (
        "Covenant capacity reads it."
    )


def test_unnamed_codes_hold_no_named_module():
    assert not snap.UNNAMED_CODES & set(chips.MODULE_NAMES)
