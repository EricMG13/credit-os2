"""SIGNAL-Q-001 review: `sources add-vendor-email --by` meets the shared name check."""

import contextlib
import io
from pathlib import Path

from deploy_workflow.signal.cli import main


def test_add_vendor_email_refuses_a_zero_width_author_with_exit_2(tmp_path: Path) -> None:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(
            ["--root", str(tmp_path), "sources", "add-vendor-email",
             "--domain", "rbccm.com", "--name", "V", "--by", "\u200b"]
        )  # fmt: skip
    assert code == 2
    assert err.getvalue().startswith("error: ")
    assert "Traceback" not in err.getvalue()
