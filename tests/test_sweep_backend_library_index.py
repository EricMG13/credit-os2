"""Sweep backend lows: library index path refusal."""

from __future__ import annotations

from pathlib import Path

import pytest

from deploy_workflow.library_index import Refused, read_inside


def test_read_inside_refuses_nul_in_path(tmp_path: Path) -> None:
    with pytest.raises(Refused):
        read_inside(tmp_path, "a\x00b")


@pytest.mark.parametrize(
    "relative", [chr(0xD800), "x/" + chr(0xDBFF) + ".md", chr(0xDCFF), "a\x00b"]
)
def test_read_inside_refuses_lone_surrogates_and_nul(tmp_path: Path, relative: str) -> None:
    (tmp_path / "x").mkdir()
    with pytest.raises(Refused):
        read_inside(tmp_path, relative)
