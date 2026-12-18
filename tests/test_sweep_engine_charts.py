"""ENGINE-Q-005: a waterfall gap mark is an n/a slot, never a zero in later bars' base or total."""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from decimal import Decimal

from deploy_vii.charts import render_svg
from deploy_vii.display import format_value
from deploy_vii.report_view import Block, Cell, ChartMark, ChartSpec, Row

NS = "{http://www.w3.org/2000/svg}"


def _spec(b_value: Decimal | None) -> ChartSpec:
    steps: list[tuple[str, Decimal | None, str]] = [
        ("Class A", Decimal(100), "value"),
        ("Class B", b_value, "value"),
        ("Class C", Decimal(50), "value"),
        ("Residual", Decimal(20), "residual"),
        ("EV", Decimal(300), "total"),
    ]
    marks, cells = [], []
    for index, (label, value, role) in enumerate(steps):
        ref = f"K{index + 1}" if value is not None else "G1"
        text = (
            format_value(None, "amount", "gap", gap_id="G1")
            if value is None
            else format_value(value, "amount", "known")
        )
        marks.append(
            ChartMark(series="S", label=label, text=text, value=value, role=role, ref_id=ref)
        )
        cells.append(
            Cell(
                text=text,
                prov="calculated" if value is not None else "gap",
                ref_id=ref if value is not None else None,
                gap_ref=None if value is not None else "G1",
                unit_class="amount",
                state="known" if value is not None else "gap",
            )
        )
    twin = Block(
        block_id="t",
        title="t",
        owner="o",
        state="populated",
        kind="dense",
        row_header="r",
        columns=("c",),
        rows=tuple(
            Row(row_id=f"r{i}", label=m.label, cells=(c,))
            for i, (m, c) in enumerate(zip(marks, cells, strict=True))
        ),
    )
    return ChartSpec(
        kind="waterfall", series=("S",), table_twin=twin, marks=tuple(marks), unit_class="amount"
    )


def _svg(b_value: Decimal | None) -> ET.Element:
    return ET.fromstring(render_svg(_spec(b_value), chart_id="c", title="t"))


def _group(svg: ET.Element, ref: str) -> ET.Element:
    (group,) = [g for g in svg.iter(f"{NS}g") if g.attrib.get("data-ref") == ref]
    return group


def _label(svg: ET.Element, ref: str) -> str:
    return _group(svg, ref).attrib["aria-label"]


def _bar(svg: ET.Element, ref: str) -> tuple[float, float, float, float]:
    (rect,) = [
        r
        for r in _group(svg, ref).iter(f"{NS}rect")
        if "bar" in (r.attrib.get("class") or "").split()
    ]
    x, y, w, h = (float(rect.attrib[k]) for k in ("x", "y", "width", "height"))
    return x, y, w, h


def test_a_running_total_is_still_stated_before_the_gap():
    assert "running total 100" in _label(_svg(None), "K1")


def test_steps_after_a_gap_state_no_invented_running_total():
    svg = _svg(None)
    for ref in ("K3", "K4"):
        label = _label(svg, ref)
        assert "running total" not in label
        assert "150" not in label
        assert "170" not in label


def test_the_total_label_is_unchanged_by_a_gap():
    label = _label(_svg(None), "K5")
    assert "running total" not in label
    assert label.startswith("S, EV: ")


def test_a_step_after_a_gap_is_drawn_from_the_zero_baseline():
    svg = _svg(None)
    _, ev_y, _, ev_h = _bar(svg, "K5")  # the total is drawn from zero
    baseline = ev_y + ev_h
    _, c_y, _, c_h = _bar(svg, "K3")
    assert abs((c_y + c_h) - baseline) < 0.01
    assert abs(c_h - ev_h * 50 / 300) < 0.01
    _, r_y, _, r_h = _bar(svg, "K4")
    assert abs((r_y + r_h) - baseline) < 0.01
    assert abs(r_h - ev_h * 20 / 300) < 0.01


def test_no_connector_touches_a_step_after_a_gap():
    svg = _svg(None)
    touched: list[float] = []
    for ref in ("K3", "K4"):
        x, _, w, _ = _bar(svg, ref)
        touched += [x, x + w]
    for line in svg.iter(f"{NS}line"):
        if line.attrib.get("class") == "connector":
            for end in (float(line.attrib["x1"]), float(line.attrib["x2"])):
                assert all(abs(end - t) > 0.01 for t in touched)


def test_a_waterfall_without_a_gap_is_byte_identical_to_before():
    svg = render_svg(_spec(Decimal(30)), chart_id="c", title="t")
    assert "running total 180" in _label(ET.fromstring(svg), "K3")
    assert (
        hashlib.sha256(svg.encode()).hexdigest()
        == "adae7eecd005c4547f494e6cfbe8ebd1bdd5223299bebf898c1419c1c8f755e8"
    )
