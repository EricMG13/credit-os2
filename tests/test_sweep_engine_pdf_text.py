"""ENGINE-Q-002: ragged PDF table rows must not be padded under the wrong period."""

from __future__ import annotations

from deploy_vii.pdf_text import lines_to_markdown


def test_ragged_digit_row_leaves_whole_block_raw() -> None:
    src = "Item  2023  2024  2025\nRevenue  100  300\nCosts  10  20  30"
    out = lines_to_markdown(src).splitlines()
    assert not any(line.startswith("| Revenue |") for line in out)
    assert not any(line.startswith("|") for line in out)
    assert out == ["Item  2023  2024  2025", "Revenue  100  300", "Costs  10  20  30"]


def test_full_width_block_still_renders_table() -> None:
    src = "Item  2023  2024  2025\nRevenue  100  200  300\nCosts  10  20  30"
    assert lines_to_markdown(src).splitlines() == [
        "| Item | 2023 | 2024 | 2025 |",
        "| --- | --- | --- | --- |",
        "| Revenue | 100 | 200 | 300 |",
        "| Costs | 10 | 20 | 30 |",
    ]


def test_digitless_section_label_keeps_current_behaviour() -> None:
    src = "Item  2023  2024  2025\nOperating expenses\nRevenue  100  200  300\nCosts  10  20  30"
    out = lines_to_markdown(src).splitlines()
    assert out == [
        "Item  2023  2024  2025",
        "Operating expenses",
        "| Revenue | 100 | 200 | 300 |",
        "| --- | --- | --- | --- |",
        "| Costs | 10 | 20 | 30 |",
    ]


def test_blank_top_left_header_leaves_block_raw() -> None:
    src = "2023  2024\nRevenue  100  200\nCosts  10  20"
    out = lines_to_markdown(src).splitlines()
    assert out == ["2023  2024", "Revenue  100  200", "Costs  10  20"]


def test_data_row_wider_than_header_leaves_block_raw() -> None:
    src = "Item  2023  2024\nRevenue  100  200  300\nCosts  10  20"
    out = lines_to_markdown(src).splitlines()
    assert not any(line.startswith("|") for line in out)
    assert out == ["Item  2023  2024", "Revenue  100  200  300", "Costs  10  20"]
