"""P13 Q10/Q08: cutoff rule and reserved source ids (docs/rulings/2026-11-13-cpdr-web-lookup.md)."""

from datetime import date
from pathlib import Path

import pytest

from deploy_workflow.research.intake import effective_cutoff, intake, parse_rows


@pytest.mark.parametrize(
    ("as_of", "context", "expected"),
    [
        (date(2026, 6, 30), "", date(2026, 6, 30)),
        (date(2026, 6, 30), "2026-06-01", date(2026, 6, 1)),
        (date(2026, 6, 30), "2026-07-15", date(2026, 6, 30)),
        (date(2026, 6, 30), "2026-06-30", date(2026, 6, 30)),
    ],
)
def test_effective_cutoff_is_the_earlier_date(as_of: date, context: str, expected: date) -> None:
    assert effective_cutoff(as_of, context) == expected


@pytest.mark.parametrize(
    ("published", "admitted"),
    [("2026-06-29", True), ("2026-06-30", True), ("2026-07-01", False)],
)
def test_item_dated_on_or_before_cutoff_only(
    tmp_path: Path, published: str, admitted: bool
) -> None:
    (tmp_path / "a.txt").write_bytes(b"Revenue grew 4 percent.")
    rows = parse_rows(
        [
            {
                "tag": "research",
                "path": "a.txt",
                "family": "news",
                "locator": "item",
                "published": published,
            }
        ]
    )
    as_of = date(2026, 7, 31)
    result = intake(
        rows,
        base_dir=tmp_path,
        dest_dir=None,
        as_of=as_of,
        cutoff=effective_cutoff(as_of, "2026-06-30"),
        today=as_of,
    )
    assert [i.locator for i in result.accepted] == (["item"] if admitted else [])
    assert [r.locator for r in result.refused] == ([] if admitted else ["item"])
