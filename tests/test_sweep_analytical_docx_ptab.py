"""ANALYTICAL-Q-014: an absolute-position tab separates text like a tab."""

import io
import zipfile

from deploy_workflow.docx_text import docx_text

_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _docx(body: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "word/document.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><w:document {_NS}><w:body>{body}</w:body>'
            "</w:document>",
        )
    return buf.getvalue()


def test_ptab_is_a_tab() -> None:
    body = "<w:p><w:r><w:t>a</w:t><w:ptab/><w:t>b</w:t></w:r></w:p>"
    assert docx_text(_docx(body)).strip() == "a\tb"


def test_tab_unchanged() -> None:
    body = "<w:p><w:r><w:t>a</w:t><w:tab/><w:t>b</w:t></w:r></w:p>"
    assert docx_text(_docx(body)).strip() == "a\tb"
