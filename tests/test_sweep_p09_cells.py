import pytest

from deploy_workflow import changes, credit_os_catalogue, reader_summary


def test_one_pipe_row_splitter_is_shared() -> None:
    assert credit_os_catalogue.cells is reader_summary.cells
    assert changes.cells is reader_summary.cells


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("| a | b |", ["a", "b"]),
        ("  | x |  ", ["x"]),
        ("| a \\| b | c |", ["a \\| b", "c"]),
        ("| | |", ["", ""]),
    ],
)
def test_cells_characterization(line: str, expected: list[str]) -> None:
    assert reader_summary.cells(line) == expected
