"""One series whose CSV is dated year 0001 is that series' row only; the market post still goes out
(docs/superpowers/specs/2026-11-25-signal-issuers-filings-market.md section 5)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from deploy_workflow.signal import market, store
from deploy_workflow.signal.fetch import Fetched


@pytest.mark.parametrize("first_day", ["0001-01-05", "0001-01-20"])
def test_year_one_series_is_its_own_row_and_the_post_goes_out(
    tmp_path: Path, first_day: str
) -> None:
    db = store.open_db(tmp_path)
    market.propose(db, "test")
    source = db.execute("SELECT id FROM sources WHERE kind='market'").fetchone()["id"]
    store.set_source_state(db, source, "approved")
    ids = [one.id for one in market.series(db)]
    for extra in ids[2:]:
        market.remove_series(db, extra)
    bad, good = ids[0], ids[1]

    def fetch_fn(url: str, etag: str | None, modified: str | None) -> Fetched:
        if f"={bad}" in url:
            return Fetched(f"observation_date,{bad}\n{first_day},4.5\n".encode(), None, None)
        return Fetched(
            f"observation_date,{good}\n2026-12-01,4.0\n2026-12-02,4.1\n".encode(), None, None
        )

    out = market.post_now(db, datetime(2026, 12, 2, 9, tzinfo=UTC), fetch_fn)

    assert out.story_id is not None
    now = datetime(2026, 12, 2, 9, tzinfo=UTC)
    rows = {r.series.id: r for r in market._fetch_rows(db, fetch_fn, now)}
    assert rows[bad].problem is not None
    assert rows[bad].problem.startswith("Could not be read: ")
    assert rows[good].problem is None
    assert rows[good].latest is not None
    assert str(rows[good].latest.value) == "4.1"
