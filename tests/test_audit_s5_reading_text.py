"""D188 / E-ST-14 server half: each reading row says whether the launcher read any text from it."""

from __future__ import annotations

import io
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_pdf_form_text import NO_FORM
from test_pdf_form_text import make as text_pdf

from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.run_start.submissions import add_file, new, reading

BIN_PDF = b"\x00\x01\x02"  # the audit probe's 3-byte "pdf": not a PDF, no readable characters


@pytest.fixture
def layout() -> Iterator[Layout]:
    with tempfile.TemporaryDirectory(prefix="ib", dir="/tmp") as short:
        yield ensure_layout(Path(short))


def _reply(layout: Layout, folder: Path) -> dict[str, object]:
    sid = new(layout)
    for path in sorted(folder.iterdir()):
        data = path.read_bytes()
        add_file(layout, sid, path.name, io.BytesIO(data), len(data))
    return reading(layout, sid)


def _folder(tmp_path: Path) -> Path:
    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "bin.pdf").write_bytes(BIN_PDF)
    (folder / "memo.txt").write_text("Net sales were 100.")
    (folder / "real.pdf").write_bytes(text_pdf(NO_FORM))
    return folder


def test_a_file_with_no_readable_text_is_named_and_readable_ones_are_not(layout, tmp_path):
    got = _reply(layout, _folder(tmp_path))
    assert got["error"] == ""
    assert got["unread"] == ["bin.pdf"]
    assert {row["source"] for row in got["documents"]} == {"bin.pdf", "memo.txt", "real.pdf"}


def test_a_folder_of_readable_files_names_none_and_rows_are_unchanged(layout, tmp_path):
    folder = _folder(tmp_path)
    (folder / "bin.pdf").unlink()
    got = _reply(layout, folder)
    assert got["unread"] == []
    memo = next(row for row in got["documents"] if row["source"] == "memo.txt")
    assert memo == {
        "source": "memo.txt",
        "kind": "unrecognised",
        "signal": "",
        "executed": None,
        "period_end": None,
    }
