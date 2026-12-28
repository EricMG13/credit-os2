import pytest

from deploy_workflow import changes, changes_check, credit_os_catalogue, reader_summary


@pytest.mark.parametrize(
    ("text", "expected"),
    [("a\r\nb\rc\n", ["a", "b\rc", ""]), ("", [""]), ("x\ny", ["x", "y"])],
)
def test_crlf_lines(text, expected):
    assert reader_summary.crlf_lines(text) == expected


@pytest.mark.parametrize("mod", [changes, changes_check, credit_os_catalogue])
def test_modules_share_helper(mod):
    assert mod.crlf_lines is reader_summary.crlf_lines
