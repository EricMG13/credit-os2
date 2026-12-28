"""CP-8 ExtraGap text fields: the validator, the T7.8 extra row and `_gap_row` share one order.

Expected values are literals. Seams: the `_Checker.run` rules before the extra_gaps loop are
replaced by no-ops, and the `_Composer._gaps` inputs are stubs that record no absence."""

from types import SimpleNamespace

from deploy_workflow.owners import cp8

_FIELDS = ("gap", "missing_item", "why_it_matters", "impact_on_output", "follow_up")
_TEXTS = ("a", "b", "c", "d", "e")


def test_validator_reports_each_gap_field_in_order() -> None:
    checker = object.__new__(cp8._Checker)
    checker.found = []
    checker.submitted, checker.as_of = set(), {"expected": {}, "realized": {}}
    for name in ("_decision", "_thesis", "_sizes", "_observations", "_outcome"):
        setattr(checker, name, lambda: None)
    for name in ("_confidence", "_attributions", "_lessons"):
        setattr(checker, name, lambda compared: None)
    gap = cp8.ExtraGap(
        gap="We recommend it",
        missing_item="We should have sold",
        why_it_matters="an overweight stance",
        impact_on_output="in hindsight it moved",
        follow_up="go underweight",
    )
    checker.sub = SimpleNamespace(extra_gaps=(gap,), synthesis=SimpleNamespace(text="Calm"))
    assert checker.run() == (
        "extra_gaps[0].gap: prohibited conclusion: recommend",
        "extra_gaps[0].missing_item: prohibited conclusion: should have",
        "extra_gaps[0].why_it_matters: prohibited conclusion: overweight",
        "extra_gaps[0].impact_on_output: prohibited conclusion: in hindsight",
        "extra_gaps[0].follow_up: prohibited conclusion: underweight",
    )


def _composer(extra: tuple[cp8.ExtraGap, ...]) -> cp8._Composer:
    composer = object.__new__(cp8._Composer)
    item = SimpleNamespace(absence=None)
    composer.sub = SimpleNamespace(
        decision=SimpleNamespace(posture=item, size=item),
        thesis=SimpleNamespace(
            expected_spread_return=item,
            expected_rating_path=item,
            expected_hold=item,
            exit_trigger=item,
        ),
        extra_gaps=extra,
    )
    composer.d = SimpleNamespace(compared=cp8.METRICS)
    composer.absent = None
    composer.up = SimpleNamespace(cp6="CP-6 decided")
    composer.cells = cp8._Cells({})
    return composer


_Cells = tuple[list[tuple[str, str | None]], list[str | None]]  # (field, value_class), text


def _row(composer: cp8._Composer, row_id: str) -> _Cells:
    ids = next(ids for rid, _, ids in composer.cells.rows["T7.8"] if rid == row_id)
    by_id = {f.fact_id: f for f in composer.cells.facts}
    return [(by_id[i].field, by_id[i].value_class) for i in ids], [by_id[i].text for i in ids]


def test_t78_extra_row_and_gap_row_cells() -> None:
    composer = _composer((cp8.ExtraGap(**dict(zip(_FIELDS, _TEXTS, strict=True))),))
    composer._gaps()
    fields, texts = _row(composer, "extra_01")
    assert fields == [(f, "analyst_judgment") for f in _FIELDS]
    assert texts == ["a", "b", "c", "d", "e"]
    fields, texts = _row(composer, "calibration_gate")
    assert fields == [(f, None) for f in _FIELDS]
    assert texts == [
        "Calibration gate not met",
        "Comparable decisions",
        "A single decision cannot show a pattern",
        "No calibration recommendation is produced",
        "Supply further comparable Prior Case records",
    ]
