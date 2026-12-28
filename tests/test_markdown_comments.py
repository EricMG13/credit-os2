"""The shared comment scan gives the column of the comment it leaves open."""

import pytest

from deploy_vii.markdown_comments import inline_comments, open_comment_scan


@pytest.mark.parametrize(
    ("line", "kept", "column"),
    [
        ("<!-- one <!-- two", "", 0),
        ("a <!-- x --> b <!-- y", "a  b ", 15),
        ("a <!-- x `<!--`", "a ", 2),
        ("a <!-- x --> b", "a  b", None),
        ("no comment", "no comment", None),
        ("a <!--> b <!---> c <!-- z", "a  b  c ", 19),
    ],
)
def test_open_comment_scan_gives_the_column_of_the_comment_left_open(line, kept, column):
    assert open_comment_scan(line) == (kept, column)
    assert inline_comments(line) == (kept, column is not None)
