"""T-DLV3-036-S02 (D-DLV3-001): a source-text file that cannot be read must not publish its
absolute path, in a chip's reason or anywhere in `data.js`.

Inputs: the synthetic run of tests/test_credit_os_chips.py (`library_fixtures.make_run`, its CP-0
inventory and cited rows), published by `update_library`. The source file's read permission is
removed, so the operating system raises the real `PermissionError` carrying its path; nothing in
the reader is patched.
"""

import hashlib
import json
import os
from pathlib import Path

import pytest
from library_fixtures import CITED, SOURCE_NAME, SOURCE_PAGES, inventory_text, make_run, method

from deploy_workflow import update_library


AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # no geteuid on Windows


@pytest.mark.skipif(AS_ROOT, reason="root reads any file")
def test_chip_reason_names_no_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # As tests/test_credit_os_chips.py: the fixture runs were made by the stand-in method.
    monkeypatch.setattr("deploy_workflow.library_index.current_method", method)
    workspace = tmp_path.resolve()
    digest = hashlib.sha256(SOURCE_PAGES).hexdigest()
    run = make_run(workspace, "run-a", cp0_extra=inventory_text(digest), cp1_extra=CITED)
    source = run / "source-text" / SOURCE_NAME
    source.parent.mkdir()
    source.write_bytes(SOURCE_PAGES)
    source.chmod(0)
    try:
        assert not os.access(source, os.R_OK), "this user ignores file permissions"
        update_library.update_library(workspace, write_legacy_data_js=True)
    finally:
        source.chmod(0o644)

    text = (workspace / "library" / "data.js").read_text(encoding="utf-8")
    data = json.loads(text.removeprefix("window.CREDIT_OS_DATA=").rstrip().removesuffix(";"))
    reasons = {
        chip["reason"]
        for chips in data["chips"].values()
        for chip in chips
        if chip["file"] == SOURCE_NAME
    }
    assert reasons, "no chip cites the unreadable file"
    assert all("PermissionError" in reason for reason in reasons), reasons
    assert not [reason for reason in reasons if str(workspace) in reason], reasons
    assert str(workspace) not in text
