from datetime import date

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from deploy_workflow.iq.values import InvalidValue


@pytest.fixture
def recorded_results_dates() -> tuple[date, date]:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    return date(2026, 12, 3), date(2026, 12, 10)


def test_m1_to_m9_states(recorded_results_dates: tuple[date, date]) -> None:
    from deploy_workflow.iq.morning import CheckFailed, Listed, MorningRow, WatchName, morning_rows

    earlier, latest = recorded_results_dates
    november_30 = date(2026, 11, 30)
    december_1 = date(2026, 12, 1)
    december_10 = date(2026, 12, 10)
    december_12 = date(2026, 12, 12)
    names = (
        WatchName("id:p", True, november_30, "101"),
        WatchName("id:q", True, december_12, "102"),
        WatchName("id:n", True, december_10, "103"),
        WatchName("id:u", True, december_1, None),
        WatchName("id:m", True, december_1, "104"),
        WatchName("id:g", True, december_1, "105"),
        WatchName("id:p-no-run", True, None, "101"),
        WatchName("id:q-no-run", True, None, "106"),
        WatchName("id:n-no-results", True, december_1, "106"),
        WatchName("id:ambiguous", False, december_1, "101"),
    )
    checks = {
        "101": Listed((latest, earlier)),
        "102": Listed((latest,)),
        "103": Listed((latest,)),
        "104": CheckFailed("source_error"),
        "106": Listed(()),
    }

    rows = morning_rows(names, checks)

    assert isinstance(rows, tuple)
    assert len(rows) == 10
    assert rows[0] == MorningRow("id:p", november_30, december_10, "new_results", None)
    assert rows[1] == MorningRow("id:q", december_12, december_10, "up_to_date", None)
    assert rows[2] == MorningRow("id:n", december_10, december_10, "up_to_date", None)
    assert rows[3] == MorningRow("id:u", december_1, None, "could_not_check", "no_filer")
    assert rows[4] == MorningRow("id:m", december_1, None, "could_not_check", "fetch_failed")
    assert rows[5] == MorningRow("id:g", december_1, None, "could_not_check", "not_checked")
    assert rows[6] == MorningRow("id:p-no-run", None, december_10, "new_results", None)
    assert rows[7] == MorningRow("id:q-no-run", None, None, "could_not_check", "no_run")
    assert rows[8] == MorningRow("id:n-no-results", december_1, None, "up_to_date", None)
    assert rows[9] == MorningRow("id:ambiguous", december_1, None, "could_not_check", "unresolved")


def test_one_row_per_name_in_watchlist_order() -> None:
    from deploy_workflow.iq.morning import MorningRow, WatchName, morning_rows

    first = WatchName("id:q", True, date(2026, 12, 1), "101")
    second = WatchName("id:n", True, None, None)
    third = WatchName("id:p", False, None, "101")
    later_copy = WatchName("id:q", False, None, None)

    assert morning_rows((first, second, later_copy, third), {}) == (
        MorningRow("id:q", date(2026, 12, 1), None, "could_not_check", "not_checked"),
        MorningRow("id:n", None, None, "could_not_check", "no_filer"),
        MorningRow("id:p", None, None, "could_not_check", "unresolved"),
    )
    assert morning_rows((), {}) == ()


@settings(max_examples=199)
@given(
    dates_by_cik=st.dictionaries(
        st.text(alphabet="0123456789", max_size=10),
        st.one_of(st.none(), st.lists(st.dates(), max_size=4)),
    ),
    run_date=st.one_of(st.none(), st.dates()),
)
@example(dates_by_cik={"": [date(2026, 12, 10)]}, run_date=None)
def test_no_filer_is_never_up_to_date(
    dates_by_cik: dict[str, list[date] | None], run_date: date | None
) -> None:
    import datetime

    from deploy_workflow.iq.morning import CheckFailed, Listed, MorningRow, WatchName, morning_rows

    checks = {
        cik: CheckFailed("source_error") if dates is None else Listed(tuple(dates))
        for cik, dates in dates_by_cik.items()
    }
    names = (WatchName("id:u", True, run_date, None), WatchName("id:m", True, run_date, ""))

    assert morning_rows(names, checks) == (
        MorningRow("id:u", run_date, None, "could_not_check", "no_filer"),
        MorningRow("id:m", run_date, None, "could_not_check", "no_filer"),
    )

    control_run_date = datetime.date(2026, 11, 30)
    control_filing_date = datetime.date(2026, 12, 10)
    control = WatchName("id:p", True, control_run_date, "101")
    assert morning_rows((control,), {"101": Listed((control_filing_date,))}) == (
        MorningRow("id:p", control_run_date, control_filing_date, "new_results", None),
    )


def test_unresolved_precedes_every_other_reason(recorded_results_dates: tuple[date, date]) -> None:
    from deploy_workflow.iq.morning import CheckFailed, Listed, MorningRow, WatchName, morning_rows

    names = (
        WatchName("id:p", False, None, None),
        WatchName("id:q", False, None, "101"),
        WatchName("id:n", False, None, "102"),
        WatchName("id:u", False, None, "103"),
        WatchName("id:m", False, None, "104"),
        WatchName("id:g", False, date(2026, 12, 12), "103"),
    )
    checks = {
        "102": CheckFailed("source_error"),
        "103": Listed(recorded_results_dates),
        "104": Listed(()),
    }

    assert morning_rows(names, checks) == (
        MorningRow("id:p", None, None, "could_not_check", "unresolved"),
        MorningRow("id:q", None, None, "could_not_check", "unresolved"),
        MorningRow("id:n", None, None, "could_not_check", "unresolved"),
        MorningRow("id:u", None, None, "could_not_check", "unresolved"),
        MorningRow("id:m", None, None, "could_not_check", "unresolved"),
        MorningRow("id:g", date(2026, 12, 12), None, "could_not_check", "unresolved"),
    )
    assert morning_rows((WatchName("id:u", True, None, "103"),), checks) == (
        MorningRow("id:u", None, date(2026, 12, 10), "new_results", None),
    )


def test_ticked_names_keep_row_order_and_unknown_is_refused() -> None:
    from deploy_workflow.iq.morning import MorningRow, refresh_requests

    rows = (
        MorningRow("id:q", date(2026, 12, 12), date(2026, 12, 10), "up_to_date", None),
        MorningRow("id:n", None, date(2026, 12, 10), "new_results", None),
        MorningRow("id:p", None, None, "could_not_check", "unresolved"),
    )

    assert refresh_requests(rows, ["id:p", "id:q", "id:p"]) == ("id:q", "id:p")
    assert refresh_requests(rows, {"id:n"}) == ("id:n",)
    assert refresh_requests(rows, ()) == ()
    with pytest.raises(InvalidValue) as error:
        refresh_requests(rows, {"id:q", "id:unknown"})
    assert error.value.field == "ticked"
    assert "id:unknown" not in str(error.value)
