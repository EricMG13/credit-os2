"""CP-8 derive/_measure/_level hand values and `_Checker` rule boundaries (strength tests).

Expected values are hand-computed literals. `_Checker` instances are built with `object.__new__`
and only the attributes each rule reads. Seams replaced, and only these: `_observation` (citation
and page lookup plus quote parsing) for the observation-loop rules; `_observation_source` and
`_page` (citation lookup) for the realized-date rule. Every rule under test is the real method."""

from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from deploy_workflow.owners import cp8

D0 = date(2026, 3, 31)


def _inputs(expected, realized, *, e_as_of=None, r_as_of=None, label="Thesis Confirmed"):
    return cp8.LedgerInputs(
        expected={k: D(v) for k, v in expected.items()},
        expected_as_of=e_as_of or {},
        realized={k: D(v) for k, v in realized.items()},
        realized_as_of=r_as_of or {},
        decision_date=D0,
        downside_sizes={},
        overall_label=label,
        metric_labels=(),
        pack_source_ids=("prior_case", "update"),
    )


def test_measure_variance_direction_magnitude() -> None:
    inputs = _inputs(
        {"total_leverage": "5.00", "interest_cover": "3.00"},
        {"total_leverage": "6.50", "interest_cover": "1.80"},
    )
    lev, cover = cp8._measure("total_leverage", inputs), cp8._measure("interest_cover", inputs)
    assert (lev.variance, lev.direction, lev.magnitude) == (D("1.50"), "Higher", D("1.50"))
    assert (cover.variance, cover.direction, cover.magnitude) == (D("-1.20"), "Lower", D("1.20"))


def test_zero_variance_unchanged_and_missing_side_is_none() -> None:
    same = cp8._measure(
        "total_leverage", _inputs({"total_leverage": "5.00"}, {"total_leverage": "5.00"})
    )
    assert (same.variance, same.direction, same.magnitude) == (D("0.00"), "Unchanged", D("0.00"))
    gone = cp8._measure("total_leverage", _inputs({"total_leverage": "5.00"}, {}))
    assert (gone.variance, gone.direction, gone.magnitude, gone.realized) == (
        None,
        None,
        None,
        None,
    )


def test_loan_mid_is_fraction_of_par_and_variance_in_bp() -> None:
    # expected mid (98.00 + 98.50) / 2 / 100 = 0.98250; realized (96.00 + 97.00) / 2 / 100 = 0.96500
    inputs = _inputs(
        {"loan_bid": "98.00", "loan_offer": "98.50"},
        {"loan_bid": "96.00", "loan_offer": "97.00"},
    )
    mid = cp8._measure("loan_mid", inputs)
    assert (mid.expected, mid.realized) == (D("0.98250"), D("0.96500"))
    assert (mid.variance, mid.direction) == (D("-0.01750"), "Lower")
    derived = cp8.derive(inputs=inputs)
    assert derived.loan_mid_magnitude_bp == D(175)  # 0.0175 x 10000 bp of par


def test_loan_mid_needs_both_quotes_on_one_date() -> None:
    assert cp8._level("loan_mid", {"loan_bid": D("98.00")}, {}) is None
    split = {"loan_bid": date(2026, 1, 1), "loan_offer": date(2026, 1, 2)}
    assert cp8._level("loan_mid", {"loan_bid": D("98.00"), "loan_offer": D("99.00")}, split) is None


def test_derive_window_days_and_compared_and_insufficient_guard() -> None:
    inputs = _inputs(
        {"total_leverage": "5.00"},
        {"total_leverage": "6.50"},
        r_as_of={"total_leverage": date(2026, 4, 10)},
    )
    derived = cp8.derive(inputs=inputs)
    assert (derived.window_days, derived.window_end) == (10, date(2026, 4, 10))
    assert derived.compared == ("total_leverage",)
    assert (derived.labelled, derived.confirmed, derived.hit_rate) == (1, 1, D(1))
    assert (derived.decisions_recorded, derived.decisions_required) == (1, 3)
    empty = cp8.derive(inputs=_inputs({}, {}, label=cp8.INSUFFICIENT))
    assert (empty.window_days, empty.by_direction, empty.distribution) == (None, None, None)
    assert (empty.labelled, empty.hit_rate) == (0, None)
    with pytest.raises(ValueError, match="Not an attribution label"):
        cp8.derive(inputs=_inputs({}, {}, label="Maybe"))


# --- _Checker rules --------------------------------------------------------------------------


def _obs(side, metric, value="6.50", at="April 1, 2026", quote=None):
    ref = cp8.QuoteRef(
        source_id="update", locator="p1", quote=quote or f"{metric} {value} as of {at}"
    )
    return cp8.ObservationEntry(
        side=side, metric=metric, value_text=value, as_of_text=at, quote=ref
    )


def _checker(**attrs):
    checker = object.__new__(cp8._Checker)
    checker.found, checker.submitted, checker.values = [], set(), {}
    checker.as_of = {side: {} for side in cp8.SIDES}
    checker.decision_date = D0
    checker.sub = SimpleNamespace(observations=(), lessons=())
    checker.__dict__.update(attrs)
    return checker


def _run_observations(observations):
    checker = _checker(sub=SimpleNamespace(observations=tuple(observations)))
    checker._observation = lambda path, obs: []  # seam: citation/page/quote parsing
    checker._observations()
    return checker.found


def _pair(side, bid, offer):
    return [_obs(side, "loan_bid", bid), _obs(side, "loan_offer", offer)]


def test_bid_above_offer_refused_equal_accepted() -> None:
    assert _run_observations(_pair("expected", "98.50", "98.00")) == [
        "observations: expected bid exceeds offer"
    ]
    assert _run_observations(_pair("expected", "98.00", "98.00")) == []
    assert _run_observations(_pair("expected", "97.50", "98.00")) == []


def test_bid_and_offer_must_come_together() -> None:
    assert _run_observations([_obs("realized", "loan_bid", "98.00")]) == [
        "observations: realized loan_bid and loan_offer must be given together"
    ]


def test_duplicate_side_metric_refused() -> None:
    twice = [_obs("expected", "total_leverage", "5.00"), _obs("expected", "total_leverage", "5.10")]
    assert _run_observations(twice) == [
        "observations: (expected, total_leverage) appears more than once"
    ]
    other_side = [
        _obs("expected", "total_leverage", "5.00"),
        _obs("realized", "total_leverage", "5.10"),
    ]
    assert _run_observations(other_side) == []


@pytest.mark.parametrize(("count", "issues"), [(2, []), (3, ["lessons: at most 2 lessons"])])
def test_max_lessons_boundary(count: int, issues: list[str]) -> None:
    lesson = SimpleNamespace(lesson="Watch the covenant", metric_ids=("total_leverage",))
    checker = _checker(sub=SimpleNamespace(lessons=(lesson,) * count))
    checker._lessons(("total_leverage",))
    assert checker.found == issues


@pytest.mark.parametrize(("at", "refused"), [("March 31, 2026", True), ("April 1, 2026", False)])
def test_realized_as_of_must_be_after_decision_date(at: str, refused: bool) -> None:
    obs = _obs("realized", "total_leverage", "6.50", at, f"Total leverage 6.50x as of {at}")
    checker = _checker()
    checker._observation_source = lambda path, o: []  # seam: citation lookup
    checker._page = lambda ref: ref.quote  # seam: page text is the quote itself
    expected = [f"p: realized as_of {at} is not after the decision date"] if refused else []
    assert checker._observation("p", obs) == expected


def test_decision_count_rule() -> None:
    def calibrate(recorded: int, required: int = 3) -> None:
        composer = object.__new__(cp8._Composer)
        composer.d = SimpleNamespace(decisions_recorded=recorded, decisions_required=required)
        composer._calibration()

    for recorded in (0, 2):
        with pytest.raises(ValueError, match="invariant: the calibration gate reads one record"):
            calibrate(recorded)
    with pytest.raises(ValueError, match="invariant"):
        calibrate(1, 4)


def test_flagged_size_must_be_breached() -> None:
    size = cp8.RecordedSize("above", D("6.00"))
    item = SimpleNamespace(label=cp8.FLAGGED, metric_id="total_leverage")

    def issues(real: str) -> list[str]:
        checker = _checker(
            sizes={"total_leverage": size},
            values={("realized", "total_leverage"): D(real)},
            sub=SimpleNamespace(attributions=(item,)),
        )
        checker._flag_size("a", item, ("total_leverage",))
        return checker.found

    assert issues("6.01") == []
    assert len(issues("6.00")) == 1 and "not above 6.00x" in issues("6.00")[0]
    overall = SimpleNamespace(label=cp8.FLAGGED, metric_id=cp8.OVERALL)
    for real, count in (("6.01", 0), ("6.00", 1)):
        checker = _checker(
            sizes={"total_leverage": size},
            values={("realized", "total_leverage"): D(real)},
            sub=SimpleNamespace(attributions=(item, overall)),
        )
        checker._flag_size("a", overall, ("total_leverage",))
        assert len(checker.found) == count


def test_overall_flag_not_satisfied_by_unsized_or_unrealized_metric() -> None:
    """`breached` is None without a size or a realized value; that is not a breach."""
    overall = SimpleNamespace(label=cp8.FLAGGED, metric_id=cp8.OVERALL)
    metric = SimpleNamespace(label=cp8.FLAGGED, metric_id="total_leverage")
    for sizes, values in (
        ({}, {("realized", "total_leverage"): D("9.00")}),  # no recorded size
        ({"total_leverage": cp8.RecordedSize("above", D("6.00"))}, {}),  # no realized value
    ):
        checker = _checker(
            sizes=sizes, values=values, sub=SimpleNamespace(attributions=(metric, overall))
        )
        assert checker._breached_flag(metric) is False
        checker._flag_size("a", overall, ("total_leverage",))
        assert len(checker.found) == 1
