"""Q-049: the 20-row listing must show rows on or before the cutoff first (ruling: the cutoff
applies to each filing and fact)."""

import datetime as dt
from datetime import date

from deploy_workflow.research import weblookup as w

CUTOFF = date(2023, 12, 31)
LATER = "[after the cutoff"


def _filings_doc() -> dict[str, object]:
    # 30 monthly 10-Ks, newest first: 2026-01-01 back by 30-day steps. Hand count: 2023-12-31 is
    # 732 days before 2026-01-01, so rows 25..29 (750..870 days back) are on or before the cutoff.
    days = [date(2026, 1, 1) - dt.timedelta(days=30 * i) for i in range(30)]
    return {
        "filings": {
            "recent": {
                "form": ["10-K"] * 30,
                "filingDate": [d.isoformat() for d in days],
                "accessionNumber": [f"0000000000-26-{i:06d}" for i in range(30)],
            }
        }
    }


def test_filing_list_shows_the_usable_rows_first() -> None:
    lines = w._filing_lines(_filings_doc(), CUTOFF)
    usable = [line for line in lines if LATER not in line]
    assert len(usable) == 5
    assert len(lines) == w.MAX_LISTED
    # usable rows precede the later ones; newest-first within the usable
    assert lines[:5] == usable
    assert [line.split()[1] for line in usable] == sorted(
        (line.split()[1] for line in usable), reverse=True
    )


def test_fact_list_shows_the_latest_usable_facts() -> None:
    rows = []
    year, month = 2020, 3
    for i in range(24):
        end = date(year, month, {3: 31, 6: 30, 9: 30, 12: 31}[month])
        rows.append(
            {
                "end": end.isoformat(),
                "val": 100 + i,
                "form": "10-Q",
                "filed": (end + dt.timedelta(days=40)).isoformat(),
            }
        )
        month += 3
        if month > 12:
            month, year = 3, year + 1
    lines = w._fact_lines({"units": {"USD": rows}}, CUTOFF)
    usable = [line for line in lines if LATER not in line]
    # facts filed on or before 2023-12-31: period ends 2020-03-31 .. 2023-09-30 = 15
    assert len(usable) == 15
    assert len(lines) == w.MAX_LISTED
    assert "val=114" in usable[-1]  # the latest usable fact (index 14)
