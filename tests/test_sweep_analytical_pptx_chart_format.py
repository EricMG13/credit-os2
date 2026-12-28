"""ANALYTICAL-Q-007: chart number formats and value-axis titles reach the text."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from test_pptx_text import (
    NS_A,
    NS_C,
    TYPE_CHART,
    _build_pptx,
    _para_xml,
    _rels_xml,
    _run_xml,
    _slide_xml,
)

from deploy_workflow.pptx_text import pptx_slides


def _render(val_xml: str, axis: str = "") -> str:
    axis_xml = (
        f"<c:valAx><c:title><c:tx><c:rich><a:bodyPr/>{_para_xml(_run_xml(axis))}"
        "</c:rich></c:tx></c:title></c:valAx>"
        if axis
        else ""
    )
    chart = (
        f"<c:chartSpace {NS_C} {NS_A}><c:chart><c:title><c:tx><c:rich><a:bodyPr/>"
        f"{_para_xml(_run_xml('Margin'))}</c:rich></c:tx></c:title><c:plotArea><c:barChart>"
        "<c:ser><c:tx><c:v>EBITDA margin</c:v></c:tx><c:cat><c:strRef><c:strCache>"
        '<c:pt idx="0"><c:v>FY23</c:v></c:pt><c:pt idx="1"><c:v>FY24</c:v></c:pt>'
        f"</c:strCache></c:strRef></c:cat><c:val><c:numRef>{val_xml}</c:numRef></c:val></c:ser>"
        f"</c:barChart>{axis_xml}</c:plotArea></c:chart></c:chartSpace>"
    )
    rels = _rels_xml([("rId1", TYPE_CHART, "../charts/chart1.xml", None)])
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={"ppt/slides/_rels/slide1.xml.rels": rels, "ppt/charts/chart1.xml": chart},
    )
    return "\n".join(slide.text for slide in pptx_slides(raw))


def test_percent_format_and_axis_title_kept_value_exact() -> None:
    out = _render(
        "<c:numCache><c:formatCode>0.0%</c:formatCode>"
        '<c:pt idx="0"><c:v>0.253</c:v></c:pt></c:numCache>',
        "GBP millions",
    )
    assert "[Chart: Margin; value axis: GBP millions]" in out
    assert "Category | EBITDA margin (format 0.0%)" in out
    assert "FY23 | 0.253" in out


def test_general_format_without_axis_unchanged() -> None:
    out = _render(
        '<c:numCache><c:formatCode>General</c:formatCode><c:pt idx="0"><c:v>0.253</c:v></c:pt>'
        "</c:numCache>"
    )
    assert "[Chart: Margin]\nCategory | EBITDA margin\nFY23 | 0.253" in out


def test_point_format_differing_from_series_is_stated() -> None:
    out = _render(
        "<c:numCache><c:formatCode>0.0%</c:formatCode>"
        '<c:pt idx="0"><c:v>0.253</c:v></c:pt>'
        '<c:pt idx="1" formatCode="0.00"><c:v>2</c:v></c:pt></c:numCache>'
    )
    assert "FY23 | 0.253\n" in out
    assert "FY24 | 2 (format 0.00)" in out
