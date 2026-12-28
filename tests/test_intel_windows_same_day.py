"""D-PR-29 coverage of the full UTC day for a same-date prior."""

from datetime import UTC, date, datetime

from deploy_workflow.intel.windows import in_window, resolve_window


def test_a_same_date_prior_keeps_exactly_the_as_of_utc_day() -> None:
    day = date(2026, 12, 7)

    window = resolve_window("since_prior_run", day, prior_as_of=day)

    assert (window.from_date, window.to_date, window.label) == (day, day, "Since 2026-12-07")
    assert window.disclosure == "The prior run has the same as-of date. Includes the full UTC day."
    assert in_window(datetime(2026, 12, 7, tzinfo=UTC), window)
    assert in_window(datetime(2026, 12, 7, 23, 59, 59, 999999, tzinfo=UTC), window)
    assert not in_window(datetime(2026, 12, 6, 23, 59, 59, 999999, tzinfo=UTC), window)
    assert not in_window(datetime(2026, 12, 8, tzinfo=UTC), window)
