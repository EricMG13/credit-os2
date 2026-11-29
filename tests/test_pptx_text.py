"""PowerPoint decks (.pptx) in an issuer folder: streaming ZIP/XML text extraction."""

from __future__ import annotations

import hashlib
import io
import json
import tracemalloc
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import IO, Literal

import pytest

import deploy_workflow.pptx_text as pptx_mod
from deploy_workflow.model.handoff import _pages
from deploy_workflow.owners import cpos_launch
from deploy_workflow.pptx_text import SlideText, pptx_slides, pptx_text
from deploy_workflow.run_expectations import guess_kind

NS_P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
NS_A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
NS_R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
NS_REL = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
NS_C = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"'
NS_MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'

TYPE_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
TYPE_CHART = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"
TYPE_NOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
TYPE_HYPERLINK = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"


def _rels_xml(rels: Sequence[tuple[str, str, str, str | None]]) -> str:
    items: list[str] = []
    for rel_id, rel_type, target, mode in rels:
        mode_attr = f' TargetMode="{mode}"' if mode is not None else ""
        items.append(
            f'<Relationship Id="{rel_id}" Type="{rel_type}" Target="{target}"{mode_attr}/>'
        )
    return f"<Relationships {NS_REL}>{''.join(items)}</Relationships>"


def _slide_xml(sp_tree_inner: str, *, show: str | None = None) -> str:
    show_attr = f' show="{show}"' if show is not None else ""
    return (
        f"<p:sld {NS_P} {NS_A} {NS_R} {NS_MC}{show_attr}>"
        f"<p:cSld><p:spTree>{sp_tree_inner}</p:spTree></p:cSld>"
        "</p:sld>"
    )


def _sp_xml(paragraphs: str, *, ph_type: str | None = None) -> str:
    ph = f'<p:ph type="{ph_type}"/>' if ph_type else ""
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="1" name="s"/><p:cNvSpPr/>'
        f"<p:nvPr>{ph}</p:nvPr></p:nvSpPr>"
        f"<p:txBody><a:bodyPr/>{paragraphs}</p:txBody></p:sp>"
    )


def _para_xml(*runs: str) -> str:
    return f"<a:p>{''.join(runs)}</a:p>"


def _run_xml(text: str) -> str:
    return f'<a:r><a:rPr lang="en-US"/><a:t>{text}</a:t></a:r>'


def _build_pptx(
    slides: list[tuple[str, str, str]],
    *,
    extra: dict[str, str | bytes] | None = None,
    compress_type: int = zipfile.ZIP_STORED,
) -> bytes:
    """Build a minimal .pptx from ``(rId, target, slide_xml)`` entries in deck order."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=compress_type) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        sld_ids = "".join(
            f'<p:sldId id="{256 + idx}" r:id="{rel_id}"/>'
            for idx, (rel_id, _target, _xml) in enumerate(slides)
        )
        pres = f"<p:presentation {NS_P} {NS_R}><p:sldIdLst>{sld_ids}</p:sldIdLst></p:presentation>"
        archive.writestr("ppt/presentation.xml", pres)
        pres_rels = [(rel_id, TYPE_SLIDE, target, None) for rel_id, target, _xml in slides]
        archive.writestr("ppt/_rels/presentation.xml.rels", _rels_xml(pres_rels))
        for _rel_id, target, xml in slides:
            member_path = target.lstrip("/") if target.startswith("/") else f"ppt/{target}"
            archive.writestr(member_path, xml)
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return out.getvalue()


def test_deck_order_differs_from_filename_order_and_supports_root_relative_targets() -> None:
    slide1 = _slide_xml(_sp_xml(_para_xml(_run_xml("Second in deck"))))
    slide2 = _slide_xml(_sp_xml(_para_xml(_run_xml("First in deck"))))
    raw = _build_pptx(
        [
            ("rId2", "slides/slide2.xml", slide2),
            ("rId1", "/ppt/slides/slide1.xml", slide1),
        ]
    )
    assert pptx_slides(raw) == [
        SlideText(number=1, text="First in deck", hidden=False),
        SlideText(number=2, text="Second in deck", hidden=False),
    ]
    assert pptx_text(raw) == "Slide 1\nFirst in deck\n\nSlide 2\nSecond in deck"


def test_shapes_fields_tabs_breaks_properties_and_sldnum_skipped() -> None:
    p_props = '<a:pPr algn="l"><a:tabLst><a:tab pos="720"/></a:tabLst></a:pPr>'
    para = (
        f"<a:p>{p_props}"
        + _run_xml("Revenue")
        + "<a:r><a:t>\t</a:t></a:r>"
        + '<a:r><a:t>1,200</a:t></a:r><a:br/><a:fld type="datetime"><a:t>FY25</a:t></a:fld>'
        + "<a:r><a:tab/><a:t>OK</a:t></a:r>"
        + '<a:endParaRPr lang="en-US"/></a:p>'
    )
    slide_num_shape = _sp_xml(_para_xml(_run_xml("99")), ph_type="sldNum")
    raw = _build_pptx([("rId1", "slides/slide1.xml", _slide_xml(_sp_xml(para) + slide_num_shape))])
    assert pptx_slides(raw) == [SlideText(number=1, text="Revenue\t1,200\nFY25\tOK")]


def test_grouped_shapes_and_nesting_depth_limit() -> None:
    grouped = f"<p:grpSp>{_sp_xml(_para_xml(_run_xml('Inside group')))}</p:grpSp>"
    raw = _build_pptx([("rId1", "slides/slide1.xml", _slide_xml(grouped))])
    assert pptx_slides(raw) == [SlideText(number=1, text="Inside group")]

    deep_inner = _sp_xml(_para_xml(_run_xml("Too deep")))
    for _ in range(pptx_mod.MAX_XML_DEPTH + 1):
        deep_inner = f"<p:grpSp>{deep_inner}</p:grpSp>"
    deep_raw = _build_pptx([("rId1", "slides/slide1.xml", _slide_xml(deep_inner))])
    with pytest.raises(ValueError, match="depth limit"):
        pptx_slides(deep_raw)


def test_tables_with_multi_paragraph_cells() -> None:
    cell_a1 = f"<a:tc><a:txBody>{_para_xml(_run_xml('Facility'))}</a:txBody></a:tc>"
    cell_b1 = f"<a:tc><a:txBody>{_para_xml(_run_xml('USD m'))}</a:txBody></a:tc>"
    cell_a2 = (
        f"<a:tc><a:txBody>{_para_xml(_run_xml('Term Loan'))}"
        f"{_para_xml(_run_xml('Tranche B'))}</a:txBody></a:tc>"
    )
    cell_b2 = f"<a:tc><a:txBody>{_para_xml(_run_xml('7,250'))}</a:txBody></a:tc>"
    tbl = (
        "<p:graphicFrame><a:graphic><a:graphicData><a:tbl>"
        f"<a:tr>{cell_a1}{cell_b1}</a:tr>"
        f"<a:tr>{cell_a2}{cell_b2}</a:tr>"
        "</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )
    raw = _build_pptx([("rId1", "slides/slide1.xml", _slide_xml(tbl))])
    assert pptx_slides(raw) == [
        SlideText(number=1, text="Facility | USD m\nTerm Loan Tranche B | 7,250")
    ]


def test_mc_alternate_content_prefers_nonempty_choice_and_falls_back() -> None:
    shape_alt = (
        "<mc:AlternateContent>"
        f'<mc:Choice Requires="x">{_sp_xml(_para_xml(_run_xml("Modern choice")))}</mc:Choice>'
        f"<mc:Fallback>{_sp_xml(_para_xml(_run_xml('Legacy fallback')))}</mc:Fallback>"
        "</mc:AlternateContent>"
    )
    empty_choice_alt = (
        "<mc:AlternateContent>"
        f'<mc:Choice Requires="x">{_sp_xml(_para_xml(_run_xml("   ")))}</mc:Choice>'
        f"<mc:Fallback>{_sp_xml(_para_xml(_run_xml('Used fallback')))}</mc:Fallback>"
        "</mc:AlternateContent>"
    )
    inline_alt = _sp_xml(
        "<a:p><mc:AlternateContent>"
        f'<mc:Choice Requires="y">{_run_xml("Inline choice")}</mc:Choice>'
        f"<mc:Fallback>{_run_xml('Inline fallback')}</mc:Fallback>"
        "</mc:AlternateContent></a:p>"
    )
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(shape_alt + empty_choice_alt + inline_alt))]
    )
    assert pptx_slides(raw) == [
        SlideText(number=1, text="Modern choice\nUsed fallback\nInline choice")
    ]


def test_hidden_slides_and_empty_slide_omission_in_pptx_text() -> None:
    s1 = _slide_xml(_sp_xml(_para_xml(_run_xml("Visible"))), show="1")
    s2 = _slide_xml(_sp_xml(_para_xml(_run_xml("  "))))
    s3 = _slide_xml(_sp_xml(_para_xml(_run_xml("Hidden zero"))), show="0")
    s4 = _slide_xml(_sp_xml(_para_xml(_run_xml("Hidden false"))), show="False")
    raw = _build_pptx(
        [
            ("rId1", "slides/slide1.xml", s1),
            ("rId2", "slides/slide2.xml", s2),
            ("rId3", "slides/slide3.xml", s3),
            ("rId4", "slides/slide4.xml", s4),
        ]
    )
    assert pptx_slides(raw) == [
        SlideText(number=1, text="Visible", hidden=False),
        SlideText(number=2, text="", hidden=False),
        SlideText(number=3, text="Hidden zero", hidden=True),
        SlideText(number=4, text="Hidden false", hidden=True),
    ]
    assert pptx_text(raw) == (
        "Slide 1\nVisible\n\nSlide 3 [hidden]\nHidden zero\n\nSlide 4 [hidden]\nHidden false"
    )


def test_embedded_ole_object_notice() -> None:
    ole = (
        "<p:graphicFrame><a:graphic><a:graphicData>"
        '<p:oleObj name="Workbook"/>'
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )
    raw = _build_pptx([("rId1", "slides/slide1.xml", _slide_xml(ole))])
    assert pptx_slides(raw) == [SlideText(number=1, text="[Embedded object not extracted]")]


def test_speaker_notes_and_external_hyperlink_ignored() -> None:
    slide = _slide_xml(_sp_xml(_para_xml(_run_xml("Main deck point"))))
    notes = _slide_xml(
        _sp_xml(_para_xml(_run_xml("1")), ph_type="sldNum")
        + _sp_xml("", ph_type="sldImg")
        + _sp_xml(_para_xml(_run_xml("Talk track: leverage fell.")), ph_type="body")
    )
    slide_rels = _rels_xml(
        [
            ("rId1", TYPE_HYPERLINK, "https://example.com/report", "External"),
            ("rId2", TYPE_NOTES, "../notesSlides/notesSlide1.xml", None),
        ]
    )
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", slide)],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": slide_rels,
            "ppt/notesSlides/notesSlide1.xml": notes,
        },
    )
    assert pptx_slides(raw) == [
        SlideText(number=1, text="Main deck point\nNotes:\nTalk track: leverage fell.")
    ]


def test_chart_sparse_index_alignment_and_formats() -> None:
    chart_sparse = (
        f"<c:chartSpace {NS_C} {NS_A}><c:chart>"
        "<c:title><c:tx><c:rich><a:bodyPr/>"
        f"{_para_xml(_run_xml('EBITDA'))}"
        "</c:rich></c:tx></c:title>"
        "<c:plotArea><c:barChart>"
        "<c:ser>"
        '<c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>Adj EBITDA</c:v></c:pt>'
        "</c:strCache></c:strRef></c:tx>"
        "<c:cat><c:strRef><c:strCache>"
        '<c:pt idx="0"><c:v>FY2022</c:v></c:pt>'
        '<c:pt idx="1"><c:v>FY2023</c:v></c:pt>'
        '<c:pt idx="2"><c:v>FY2024</c:v></c:pt>'
        "</c:strCache></c:strRef></c:cat>"
        "<c:val><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>100</c:v></c:pt>'
        '<c:pt idx="2"><c:v>140</c:v></c:pt>'
        "</c:numCache></c:numRef></c:val>"
        "</c:ser>"
        "</c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    chart_multi_scatter = (
        f"<c:chartSpace {NS_C} {NS_A}><c:chart>"
        '<c:title><c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>Yield Curve</c:v></c:pt>'
        "</c:strCache></c:strRef></c:tx></c:title>"
        "<c:plotArea><c:scatterChart><c:ser>"
        "<c:tx><c:v>Spread</c:v></c:tx>"
        "<c:xVal><c:multiLvlStrRef><c:multiLvlStrCache>"
        '<c:lvl><c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt></c:lvl>'
        '<c:lvl><c:pt idx="0"><c:v>2025</c:v></c:pt><c:pt idx="1"><c:v>2025</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:xVal>"
        "<c:yVal><c:numLit>"
        '<c:pt idx="0"><c:v>325</c:v></c:pt><c:pt idx="1"><c:v>310</c:v></c:pt>'
        "</c:numLit></c:yVal>"
        "</c:ser></c:scatterChart></c:plotArea></c:chart></c:chartSpace>"
    )
    chart_formula_only = (
        f"<c:chartSpace {NS_C} {NS_A}><c:chart>"
        "<c:title><c:tx><c:rich><a:bodyPr/>"
        f"{_para_xml(_run_xml('Unpopulated'))}"
        "</c:rich></c:tx></c:title>"
        "<c:plotArea><c:lineChart><c:ser>"
        "<c:val><c:numRef><c:f>Sheet1!$B$2:$B$5</c:f></c:numRef></c:val>"
        "</c:ser></c:lineChart></c:plotArea></c:chart></c:chartSpace>"
    )
    slide_rels = _rels_xml(
        [
            ("rId1", TYPE_CHART, "../charts/chart1.xml", None),
            ("rId2", TYPE_CHART, "../charts/chart1.xml", None),
            ("rId3", TYPE_CHART, "../charts/chart2.xml", None),
            ("rId4", TYPE_CHART, "../charts/chart3.xml", None),
        ]
    )
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": slide_rels,
            "ppt/charts/chart1.xml": chart_sparse,
            "ppt/charts/chart2.xml": chart_multi_scatter,
            "ppt/charts/chart3.xml": chart_formula_only,
        },
    )
    expected = (
        "[Chart: EBITDA]\n"
        "Category | Adj EBITDA\n"
        "FY2022 | 100\n"
        "FY2023 | \n"
        "FY2024 | 140\n"
        "[Chart: Yield Curve]\n"
        "Category | Spread\n"
        "Q1 / 2025 | 325\n"
        "Q2 / 2025 | 310\n"
        "[Chart: Unpopulated (no cached data)]"
    )
    assert pptx_slides(raw) == [SlideText(number=1, text=expected)]


def test_chart_str_lit_and_absurd_idx_rejected() -> None:
    chart_lit = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        '<c:cat><c:strLit><c:pt idx="0"><c:v>A</c:v></c:pt></c:strLit></c:cat>'
        '<c:val><c:numLit><c:pt idx="0"><c:v>42</c:v></c:pt></c:numLit></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_lit = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": chart_lit,
        },
    )
    assert pptx_slides(raw_lit) == [
        SlideText(number=1, text="[Chart]\nCategory | Series 1\nA | 42")
    ]

    absurd = pptx_mod.MAX_CHART_POINTS + 1
    for bad_idx in (str(absurd), "-1", "not-int"):
        chart_bad = chart_lit.replace('idx="0"', f'idx="{bad_idx}"', 1)
        raw_bad = _build_pptx(
            [("rId1", "slides/slide1.xml", _slide_xml(""))],
            extra={
                "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                    [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
                ),
                "ppt/charts/chart1.xml": chart_bad,
            },
        )
        with pytest.raises(ValueError, match="chart point idx"):
            pptx_slides(raw_bad)


def test_streaming_zip_bomb_never_calls_read_and_aborts_mid_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    big_text = "A" * 4096
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(_sp_xml(_para_xml(_run_xml(big_text)))))],
        compress_type=zipfile.ZIP_DEFLATED,
    )

    def _forbid_read(self: zipfile.ZipFile, name: str | zipfile.ZipInfo) -> bytes:
        raise AssertionError("archive.read() must not be called")

    monkeypatch.setattr(zipfile.ZipFile, "read", _forbid_read)
    monkeypatch.setattr(pptx_mod, "MAX_EXPANDED_BYTES", 1024)
    monkeypatch.setattr(pptx_mod, "READ_CHUNK_BYTES", 256)

    # First verify the header check blocks oversized declared members.
    with pytest.raises(ValueError, match="extraction limit"):
        pptx_slides(raw)

    # Now simulate a spoofed-header archive where ZipFile.infolist() reports tiny file_size
    # (16 bytes) while archive.open() still yields the real 4 KiB decompressed stream.
    orig_infolist = zipfile.ZipFile.infolist
    orig_open = zipfile.ZipFile.open
    real_sizes: dict[str, int] = {}
    stream_bytes_pulled = 0

    def _spoofed_infolist(self: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
        infos = orig_infolist(self)
        for info in infos:
            real_sizes.setdefault(info.filename, info.file_size)
            info.file_size = 16
        return infos

    def _real_open(
        self: zipfile.ZipFile,
        name: str | zipfile.ZipInfo,
        mode: Literal["r", "w"] = "r",
    ) -> IO[bytes]:
        nonlocal stream_bytes_pulled
        info = name if isinstance(name, zipfile.ZipInfo) else self.getinfo(name)
        info.file_size = real_sizes.get(info.filename, info.file_size)
        stream = orig_open(self, info, mode)
        orig_stream_read = stream.read

        def _counting_read(n: int = -1) -> bytes:
            nonlocal stream_bytes_pulled
            chunk = orig_stream_read(n)
            stream_bytes_pulled += len(chunk)
            return chunk

        monkeypatch.setattr(stream, "read", _counting_read)
        return stream

    monkeypatch.setattr(zipfile.ZipFile, "infolist", _spoofed_infolist)
    monkeypatch.setattr(zipfile.ZipFile, "open", _real_open)

    with pytest.raises(ValueError, match="extraction limit"):
        pptx_slides(raw)
    assert stream_bytes_pulled <= 1024 + 256


def test_duplicate_and_case_insensitive_zip_entries_rejected() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("ppt/presentation.xml", f"<p:presentation {NS_P}/>")
        archive.writestr("PPT/presentation.xml", f"<p:presentation {NS_P}/>")
    with pytest.raises(ValueError, match="duplicate ZIP members"):
        pptx_slides(out.getvalue())

    out_exact = io.BytesIO()
    with zipfile.ZipFile(out_exact, "w") as archive:
        archive.writestr("ppt/presentation.xml", f"<p:presentation {NS_P}/>")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("ppt/presentation.xml", f"<p:presentation {NS_P}/>")
    with pytest.raises(ValueError, match="duplicate ZIP members"):
        pptx_slides(out_exact.getvalue())


@pytest.mark.parametrize(
    "bad_name",
    ["../evil.xml", "ppt\\slide1.xml", "/ppt/slide1.xml"],
)
def test_unsafe_zip_filenames_rejected(bad_name: str) -> None:
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={bad_name: "<x/>"},
    )
    with pytest.raises(ValueError, match="unsafe ZIP member path"):
        pptx_slides(raw)


@pytest.mark.parametrize(
    ("target", "mode", "expected_msg"),
    [
        ("../../outside.xml", None, "escapes ppt/"),
        ("https://evil.example/chart.xml", None, "unsafe relationship target"),
        ("charts/chart1.xml", "External", "external relationship target"),
    ],
)
def test_unsafe_chart_notes_and_slide_rels_rejected(
    target: str, mode: str | None, expected_msg: str
) -> None:
    raw_chart_rel = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml([("rId1", TYPE_CHART, target, mode)]),
        },
    )
    with pytest.raises(ValueError, match=expected_msg):
        pptx_slides(raw_chart_rel)

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "ppt/presentation.xml",
            (
                f"<p:presentation {NS_P} {NS_R}>"
                '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'
            ),
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            _rels_xml([("rId1", TYPE_SLIDE, target, mode)]),
        )
        archive.writestr("ppt/slides/slide1.xml", _slide_xml(""))
    with pytest.raises(ValueError, match=expected_msg):
        pptx_slides(out.getvalue())


def test_dtd_entity_and_utf16_nul_rejected() -> None:
    dtd_slide = _slide_xml("").replace("<p:sld", "<!DOCTYPE foo><p:sld")
    with pytest.raises(ValueError, match="DTD/entity"):
        pptx_slides(_build_pptx([("rId1", "slides/slide1.xml", dtd_slide)]))

    entity_slide = _slide_xml("").replace("<p:sld", "<!ENTITY x 'y'><p:sld")
    with pytest.raises(ValueError, match="DTD/entity"):
        pptx_slides(_build_pptx([("rId1", "slides/slide1.xml", entity_slide)]))

    nul_slide = f"{_slide_xml('')}\x00"
    with pytest.raises(ValueError, match="DTD/entity"):
        pptx_slides(_build_pptx([("rId1", "slides/slide1.xml", nul_slide)]))

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "ppt/presentation.xml",
            (
                f"<p:presentation {NS_P} {NS_R}>"
                '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'
            ),
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            _rels_xml([("rId1", TYPE_SLIDE, "slides/slide1.xml", None)]),
        )
        archive.writestr("ppt/slides/slide1.xml", _slide_xml("").encode("utf-16-le"))
    with pytest.raises(ValueError, match="invalid UTF-8|DTD/entity"):
        pptx_slides(out.getvalue())


def test_member_and_slide_limits_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _build_pptx(
        [
            ("rId1", "slides/slide1.xml", _slide_xml("")),
            ("rId2", "slides/slide2.xml", _slide_xml("")),
        ]
    )
    monkeypatch.setattr(pptx_mod, "MAX_SLIDES", 1)
    with pytest.raises(ValueError, match="slide limit"):
        pptx_slides(raw)

    monkeypatch.setattr(pptx_mod, "MAX_SLIDES", 1_000)
    monkeypatch.setattr(pptx_mod, "MAX_ZIP_MEMBERS", 3)
    with pytest.raises(ValueError, match="too many ZIP members"):
        pptx_slides(raw)


def test_structural_errors_rejected() -> None:
    with pytest.raises(zipfile.BadZipFile):
        pptx_slides(b"not a zip")

    no_pres = io.BytesIO()
    with zipfile.ZipFile(no_pres, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
    with pytest.raises(ValueError, match="missing ppt/presentation.xml"):
        pptx_slides(no_pres.getvalue())

    empty_slides = io.BytesIO()
    with zipfile.ZipFile(empty_slides, "w") as archive:
        archive.writestr(
            "ppt/presentation.xml",
            f"<p:presentation {NS_P}><p:sldIdLst/></p:presentation>",
        )
    with pytest.raises(ValueError, match="no slides"):
        pptx_slides(empty_slides.getvalue())

    dup_out = io.BytesIO()
    with zipfile.ZipFile(dup_out, "w") as archive:
        archive.writestr(
            "ppt/presentation.xml",
            (
                f"<p:presentation {NS_P} {NS_R}><p:sldIdLst>"
                '<p:sldId id="256" r:id="rId1"/><p:sldId id="257" r:id="rId2"/>'
                "</p:sldIdLst></p:presentation>"
            ),
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            _rels_xml(
                [
                    ("rId1", TYPE_SLIDE, "slides/slide1.xml", None),
                    ("rId2", TYPE_SLIDE, "/ppt/slides/slide1.xml", None),
                ]
            ),
        )
        archive.writestr("ppt/slides/slide1.xml", _slide_xml(""))
    with pytest.raises(ValueError, match="duplicate slide reference"):
        pptx_slides(dup_out.getvalue())


@pytest.mark.parametrize("compress_type", [zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2])
def test_non_opc_zip_compression_rejected_without_decompressing(
    monkeypatch: pytest.MonkeyPatch,
    compress_type: int,
) -> None:
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(_sp_xml(_para_xml(_run_xml("Secret")))))],
        compress_type=compress_type,
    )

    def _forbid_open(
        self: zipfile.ZipFile,
        name: str | zipfile.ZipInfo,
        mode: Literal["r", "w"] = "r",
    ) -> IO[bytes]:
        raise AssertionError("archive.open() must not be called for unsupported compression")

    monkeypatch.setattr(zipfile.ZipFile, "open", _forbid_open)
    with pytest.raises(ValueError, match="unsupported ZIP compression method"):
        pptx_slides(raw)

    # Also verify spoofed tiny file_size headers are rejected before opening.
    orig_infolist = zipfile.ZipFile.infolist

    def _spoofed_infolist(self: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
        infos = orig_infolist(self)
        for info in infos:
            info.file_size = 16
        return infos

    monkeypatch.setattr(zipfile.ZipFile, "infolist", _spoofed_infolist)
    with pytest.raises(ValueError, match="unsupported ZIP compression method"):
        pptx_slides(raw)


def test_chart_series_and_cell_limits_and_output_char_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    too_many_series = "".join(
        "<c:ser><c:tx><c:v>S</c:v></c:tx>"
        '<c:val><c:numLit><c:pt idx="0"><c:v>1</c:v></c:pt></c:numLit></c:val></c:ser>'
        for _ in range(pptx_mod.MAX_CHART_SERIES + 1)
    )
    chart_series_overflow = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart>"
        f"{too_many_series}"
        "</c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_series = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": chart_series_overflow,
        },
    )
    with pytest.raises(ValueError, match="chart exceeds series limit"):
        pptx_slides(raw_series)

    # 10 series x 5,001 points = 50,010 cells > MAX_CHART_CELLS (50,000).
    pts_5001 = "".join(f'<c:pt idx="{idx}"><c:v>1</c:v></c:pt>' for idx in range(5_001))
    ten_series = "".join(
        f"<c:ser><c:tx><c:v>S{n}</c:v></c:tx><c:val><c:numLit>{pts_5001}</c:numLit></c:val></c:ser>"
        for n in range(10)
    )
    chart_cell_overflow = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart>"
        f"{ten_series}"
        "</c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_cells = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": chart_cell_overflow,
        },
    )
    with pytest.raises(ValueError, match="chart exceeds cell limit"):
        pptx_slides(raw_cells)

    # Shared chart referenced across 10 slides amplifies output past MAX_OUTPUT_CHARS,
    # while chart XML is only opened/parsed once and slide XML DOMs are not retained.
    pts_500 = "".join(f'<c:pt idx="{idx}"><c:v>123456</c:v></c:pt>' for idx in range(500))
    shared_chart = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        "<c:tx><c:v>Metric</c:v></c:tx>"
        f"<c:val><c:numLit>{pts_500}</c:numLit></c:val>"
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    slides_10 = [(f"rId{n}", f"slides/slide{n}.xml", _slide_xml("")) for n in range(1, 11)]
    extra_shared: dict[str, str | bytes] = {"ppt/charts/chart1.xml": shared_chart}
    for n in range(1, 11):
        extra_shared[f"ppt/slides/_rels/slide{n}.xml.rels"] = _rels_xml(
            [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
        )
    raw_amplified = _build_pptx(slides_10, extra=extra_shared)

    opened_paths: list[str] = []
    orig_open = zipfile.ZipFile.open

    def _tracking_open(
        self: zipfile.ZipFile,
        name: str | zipfile.ZipInfo,
        mode: Literal["r", "w"] = "r",
    ) -> IO[bytes]:
        path = name.filename if isinstance(name, zipfile.ZipInfo) else name
        opened_paths.append(path)
        return orig_open(self, name, mode)

    monkeypatch.setattr(zipfile.ZipFile, "open", _tracking_open)
    result_ok = pptx_slides(raw_amplified)
    assert len(result_ok) == 10
    assert opened_paths.count("ppt/charts/chart1.xml") == 1

    monkeypatch.setattr(pptx_mod, "MAX_OUTPUT_CHARS", 20_000)
    with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
        pptx_slides(raw_amplified)


def test_combo_and_scatter_charts_keep_distinct_category_groups_separate() -> None:
    combo_chart = (
        f"<c:chartSpace {NS_C}><c:chart>"
        "<c:title><c:tx><c:v>Revenue vs Guidance</c:v></c:tx></c:title>"
        "<c:plotArea><c:barChart>"
        "<c:ser><c:tx><c:v>Revenue</c:v></c:tx>"
        "<c:cat><c:strRef><c:strCache>"
        '<c:pt idx="0"><c:v>FY2022</c:v></c:pt><c:pt idx="1"><c:v>FY2023</c:v></c:pt>'
        "</c:strCache></c:strRef></c:cat>"
        "<c:val><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>100</c:v></c:pt><c:pt idx="1"><c:v>120</c:v></c:pt>'
        "</c:numCache></c:numRef></c:val></c:ser>"
        "</c:barChart><c:lineChart>"
        "<c:ser><c:tx><c:v>Guidance</c:v></c:tx>"
        "<c:cat><c:strRef><c:strCache>"
        '<c:pt idx="0"><c:v>FY2024E</c:v></c:pt><c:pt idx="1"><c:v>FY2025E</c:v></c:pt>'
        "</c:strCache></c:strRef></c:cat>"
        "<c:val><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>140</c:v></c:pt><c:pt idx="1"><c:v>160</c:v></c:pt>'
        "</c:numCache></c:numRef></c:val></c:ser>"
        "</c:lineChart></c:plotArea></c:chart></c:chartSpace>"
    )
    scatter_chart = (
        f"<c:chartSpace {NS_C}><c:chart>"
        "<c:title><c:tx><c:v>Leverage vs Spread</c:v></c:tx></c:title>"
        "<c:plotArea><c:scatterChart>"
        "<c:ser><c:tx><c:v>Peers</c:v></c:tx>"
        "<c:xVal><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>1.5</c:v></c:pt><c:pt idx="1"><c:v>2.5</c:v></c:pt>'
        "</c:numCache></c:numRef></c:xVal>"
        "<c:yVal><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>210</c:v></c:pt><c:pt idx="1"><c:v>240</c:v></c:pt>'
        "</c:numCache></c:numRef></c:yVal></c:ser>"
        "<c:ser><c:tx><c:v>Issuer</c:v></c:tx>"
        "<c:xVal><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>4.0</c:v></c:pt>'
        "</c:numCache></c:numRef></c:xVal>"
        "<c:yVal><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>350</c:v></c:pt>'
        "</c:numCache></c:numRef></c:yVal></c:ser>"
        "</c:scatterChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [
                    ("rId1", TYPE_CHART, "../charts/chart1.xml", None),
                    ("rId2", TYPE_CHART, "../charts/chart2.xml", None),
                ]
            ),
            "ppt/charts/chart1.xml": combo_chart,
            "ppt/charts/chart2.xml": scatter_chart,
        },
    )
    expected = (
        "[Chart: Revenue vs Guidance]\n"
        "Category | Revenue\n"
        "FY2022 | 100\n"
        "FY2023 | 120\n"
        "Category | Guidance\n"
        "FY2024E | 140\n"
        "FY2025E | 160\n"
        "[Chart: Leverage vs Spread]\n"
        "Category | Peers\n"
        "1.5 | 210\n"
        "2.5 | 240\n"
        "Category | Issuer\n"
        "4.0 | 350"
    )
    assert pptx_slides(raw) == [SlideText(number=1, text=expected)]


def test_ole_in_mc_choice_or_sibling_does_not_drop_table() -> None:
    tbl_xml = (
        "<a:tbl><a:tr>"
        f"<a:tc><a:txBody>{_para_xml(_run_xml('Facility'))}</a:txBody></a:tc>"
        f"<a:tc><a:txBody>{_para_xml(_run_xml('500'))}</a:txBody></a:tc>"
        "</a:tr></a:tbl>"
    )
    alt_frame = (
        "<p:graphicFrame><a:graphic><a:graphicData>"
        "<mc:AlternateContent>"
        '<mc:Choice Requires="x"><p:oleObj name="Workbook"/></mc:Choice>'
        f"<mc:Fallback>{tbl_xml}</mc:Fallback>"
        "</mc:AlternateContent>"
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )
    sibling_frame = (
        "<p:graphicFrame><a:graphic><a:graphicData>"
        f'{tbl_xml}<p:oleObj name="Attachment"/>'
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )
    raw = _build_pptx([("rId1", "slides/slide1.xml", _slide_xml(alt_frame + sibling_frame))])
    assert pptx_slides(raw) == [
        SlideText(
            number=1,
            text="Facility | 500\nFacility | 500\n[Embedded object not extracted]",
        )
    ]


def test_duplicate_pt_idx_rejected_and_sparse_multi_lvl_forward_filled() -> None:
    dup_chart = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        "<c:cat><c:strRef><c:strCache>"
        '<c:pt idx="0"><c:v>A</c:v></c:pt><c:pt idx="0"><c:v>B</c:v></c:pt>'
        "</c:strCache></c:strRef></c:cat>"
        '<c:val><c:numLit><c:pt idx="0"><c:v>10</c:v></c:pt></c:numLit></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_dup = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": dup_chart,
        },
    )
    with pytest.raises(ValueError, match="duplicate chart point index"):
        pptx_slides(raw_dup)

    dup_lvl_chart = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        "<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>"
        '<c:lvl><c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt></c:lvl>'
        '<c:lvl><c:pt idx="0"><c:v>2024</c:v></c:pt><c:pt idx="0"><c:v>2025</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:cat>"
        '<c:val><c:numLit><c:pt idx="0"><c:v>10</c:v></c:pt></c:numLit></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_dup_lvl = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": dup_lvl_chart,
        },
    )
    with pytest.raises(ValueError, match="duplicate chart point index"):
        pptx_slides(raw_dup_lvl)

    sparse_multi_chart = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        "<c:tx><c:v>EBITDA</c:v></c:tx>"
        "<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>"
        "<c:lvl>"
        '<c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt>'
        '<c:pt idx="2"><c:v>Q1</c:v></c:pt><c:pt idx="3"><c:v>Q2</c:v></c:pt>'
        "</c:lvl>"
        "<c:lvl>"
        '<c:pt idx="0"><c:v>2024</c:v></c:pt><c:pt idx="2"><c:v>2025</c:v></c:pt>'
        "</c:lvl>"
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:cat>"
        "<c:val><c:numLit>"
        '<c:pt idx="0"><c:v>10</c:v></c:pt><c:pt idx="1"><c:v>12</c:v></c:pt>'
        '<c:pt idx="2"><c:v>14</c:v></c:pt><c:pt idx="3"><c:v>16</c:v></c:pt>'
        "</c:numLit></c:val>"
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_multi = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": sparse_multi_chart,
        },
    )
    expected = (
        "[Chart]\nCategory | EBITDA\nQ1 / 2024 | 10\nQ2 / 2024 | 12\nQ1 / 2025 | 14\nQ2 / 2025 | 16"
    )
    assert pptx_slides(raw_multi) == [SlideText(number=1, text=expected)]


def test_case_insensitive_slide_rels_and_part_lookup() -> None:
    slide = _slide_xml(_sp_xml(_para_xml(_run_xml("Main point"))))
    notes = _slide_xml(_sp_xml(_para_xml(_run_xml("Note body")), ph_type="body"))
    chart = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        '<c:cat><c:strLit><c:pt idx="0"><c:v>FY24</c:v></c:pt></c:strLit></c:cat>'
        '<c:val><c:numLit><c:pt idx="0"><c:v>99</c:v></c:pt></c:numLit></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    slide_rels = _rels_xml(
        [
            ("rId1", TYPE_CHART, "../charts/chart1.xml", None),
            ("rId2", TYPE_NOTES, "../notesSlides/notesSlide1.xml", None),
        ]
    )
    raw = _build_pptx(
        [("rId1", "slides/slide1.xml", slide)],
        extra={
            "ppt/slides/_rels/Slide1.xml.rels": slide_rels,
            "ppt/charts/Chart1.xml": chart,
            "ppt/notesSlides/NotesSlide1.xml": notes,
        },
    )
    assert pptx_slides(raw) == [
        SlideText(
            number=1,
            text="Main point\n[Chart]\nCategory | Series 1\nFY24 | 99\nNotes:\nNote body",
        )
    ]


def test_multilvl_forward_fill_amplification_bounded_and_depth_capped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lvl0 = "".join(f'<c:pt idx="{idx}"><c:v>Q{idx}</c:v></c:pt>' for idx in range(1_000))
    vals = "".join(f'<c:pt idx="{idx}"><c:v>1</c:v></c:pt>' for idx in range(1_000))
    chart_2lvl = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        "<c:tx><c:v>S</c:v></c:tx>"
        "<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>"
        f'<c:lvl>{lvl0}</c:lvl><c:lvl><c:pt idx="0"><c:v>{"Y" * 25_000}</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:cat>"
        f"<c:val><c:numLit>{vals}</c:numLit></c:val>"
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_2lvl = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": chart_2lvl,
        },
        compress_type=zipfile.ZIP_DEFLATED,
    )

    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
            pptx_slides(raw_2lvl)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < pptx_mod.MAX_OUTPUT_CHARS // 4

    too_many_lvls = "".join(
        '<c:lvl><c:pt idx="0"><c:v>L</c:v></c:pt></c:lvl>'
        for _ in range(pptx_mod.MAX_MULTI_LVL_DEPTH + 1)
    )
    chart_deep_lvl = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        "<c:tx><c:v>S</c:v></c:tx>"
        f"<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>{too_many_lvls}</c:multiLvlStrCache>"
        "</c:multiLvlStrRef></c:cat>"
        '<c:val><c:numLit><c:pt idx="0"><c:v>1</c:v></c:pt></c:numLit></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_deep = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": chart_deep_lvl,
        },
    )
    with pytest.raises(ValueError, match="multi-level category exceeds depth limit"):
        pptx_slides(raw_deep)

    # Cached chart on slide 1 must still reject slide 2 when remaining budget is smaller.
    small_chart = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
        "<c:tx><c:v>Rev</c:v></c:tx>"
        '<c:cat><c:strLit><c:pt idx="0"><c:v>FY24</c:v></c:pt></c:strLit></c:cat>'
        '<c:val><c:numLit><c:pt idx="0"><c:v>100</c:v></c:pt></c:numLit></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    slide_rels = _rels_xml([("rId1", TYPE_CHART, "../charts/chart1.xml", None)])
    raw_cached = _build_pptx(
        [
            ("rId1", "slides/slide1.xml", _slide_xml("")),
            ("rId2", "slides/slide2.xml", _slide_xml(_sp_xml(_para_xml(_run_xml("Pad"))))),
        ],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": slide_rels,
            "ppt/slides/_rels/slide2.xml.rels": slide_rels,
            "ppt/charts/chart1.xml": small_chart,
        },
    )
    chart_text_len = len("[Chart]\nCategory | Rev\nFY24 | 100")
    monkeypatch.setattr(pptx_mod, "MAX_OUTPUT_CHARS", chart_text_len + 10)
    with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
        pptx_slides(raw_cached)


def test_multiseries_and_cat_val_multilvl_amplification_bounded() -> None:
    lvl0 = "".join(f'<c:pt idx="{idx}"><c:v>Q{idx}</c:v></c:pt>' for idx in range(500))
    vals = "".join(f'<c:pt idx="{idx}"><c:v>1</c:v></c:pt>' for idx in range(500))

    # 1. 10 series, no <c:val>, 500 leaf pts x 38k outer label -> no cached data, bounded peak.
    ser_no_val = "".join(
        "<c:ser>"
        f"<c:tx><c:v>S{s}</c:v></c:tx>"
        "<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>"
        f"<c:lvl>{lvl0}</c:lvl>"
        f'<c:lvl><c:pt idx="0"><c:v>{"A" * 38_000}</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:cat>"
        "</c:ser>"
        for s in range(10)
    )
    raw_no_val = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": (
                f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart>"
                f"{ser_no_val}</c:barChart></c:plotArea></c:chart></c:chartSpace>"
            ),
        },
        compress_type=zipfile.ZIP_DEFLATED,
    )
    tracemalloc.start()
    try:
        slides_no_val = pptx_slides(raw_no_val)
        _cur, peak_no_val = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert slides_no_val == [SlideText(number=1, text="[Chart (no cached data)]")]
    assert peak_no_val < pptx_mod.MAX_OUTPUT_CHARS // 2

    # 2. 10 series with <c:val> (500 pts), distinct 38k-char outer labels -> rejects bounded.
    ser_with_val = "".join(
        "<c:ser>"
        f"<c:tx><c:v>S{s}</c:v></c:tx>"
        "<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>"
        f"<c:lvl>{lvl0}</c:lvl>"
        f'<c:lvl><c:pt idx="0"><c:v>{chr(65 + s) * 38_000}</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:cat>"
        f"<c:val><c:numLit>{vals}</c:numLit></c:val>"
        "</c:ser>"
        for s in range(10)
    )
    raw_with_val = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": (
                f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart>"
                f"{ser_with_val}</c:barChart></c:plotArea></c:chart></c:chartSpace>"
            ),
        },
        compress_type=zipfile.ZIP_DEFLATED,
    )
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
            pptx_slides(raw_with_val)
        _cur, peak_with_val = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak_with_val < pptx_mod.MAX_OUTPUT_CHARS // 2

    # 3. 1 series, multiLvlStrCache on BOTH <c:cat> and <c:val> (500 pts x 38k) -> rejects bounded.
    multi_z = (
        "<c:multiLvlStrRef><c:multiLvlStrCache>"
        f"<c:lvl>{lvl0}</c:lvl>"
        f'<c:lvl><c:pt idx="0"><c:v>{"Z" * 38_000}</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef>"
    )
    raw_cat_val = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": (
                f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart><c:ser>"
                "<c:tx><c:v>S0</c:v></c:tx>"
                f"<c:cat>{multi_z}</c:cat>"
                f"<c:val>{multi_z}</c:val>"
                "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
            ),
        },
        compress_type=zipfile.ZIP_DEFLATED,
    )
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
            pptx_slides(raw_cat_val)
        _cur, peak_cat_val = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak_cat_val < pptx_mod.MAX_OUTPUT_CHARS // 4

    # 4. 10 series, tiny shared <c:cat> + multiLvlStrCache on <c:val> (500 pts x 38k) -> bounded.
    ser_multi_val = "".join(
        "<c:ser>"
        f"<c:tx><c:v>S{s}</c:v></c:tx>"
        f"<c:cat><c:strLit>{lvl0}</c:strLit></c:cat>"
        "<c:val><c:multiLvlStrRef><c:multiLvlStrCache>"
        f"<c:lvl>{lvl0}</c:lvl>"
        f'<c:lvl><c:pt idx="0"><c:v>{chr(75 + s) * 38_000}</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:val>"
        "</c:ser>"
        for s in range(10)
    )
    raw_multi_val = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": (
                f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart>"
                f"{ser_multi_val}</c:barChart></c:plotArea></c:chart></c:chartSpace>"
            ),
        },
        compress_type=zipfile.ZIP_DEFLATED,
    )
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
            pptx_slides(raw_multi_val)
        _cur, peak_multi_val = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak_multi_val < pptx_mod.MAX_OUTPUT_CHARS // 2

    # 5. Shared identical multiLvlStrCache across 2 series (sparse vs explicit) -> one table.
    equiv_chart = (
        f"<c:chartSpace {NS_C}><c:chart><c:plotArea><c:barChart>"
        "<c:ser><c:tx><c:v>S1</c:v></c:tx>"
        "<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>"
        '<c:lvl><c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt></c:lvl>'
        '<c:lvl><c:pt idx="0"><c:v>2024</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:cat>"
        '<c:val><c:numLit><c:pt idx="0"><c:v>10</c:v></c:pt>'
        '<c:pt idx="1"><c:v>20</c:v></c:pt></c:numLit></c:val></c:ser>'
        "<c:ser><c:tx><c:v>S2</c:v></c:tx>"
        "<c:cat><c:multiLvlStrRef><c:multiLvlStrCache>"
        '<c:lvl><c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt></c:lvl>'
        '<c:lvl><c:pt idx="0"><c:v>2024</c:v></c:pt>'
        '<c:pt idx="1"><c:v>2024</c:v></c:pt></c:lvl>'
        "</c:multiLvlStrCache></c:multiLvlStrRef></c:cat>"
        '<c:val><c:numLit><c:pt idx="0"><c:v>30</c:v></c:pt>'
        '<c:pt idx="1"><c:v>40</c:v></c:pt></c:numLit></c:val></c:ser>'
        "</c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    raw_equiv = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(""))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_CHART, "../charts/chart1.xml", None)]
            ),
            "ppt/charts/chart1.xml": equiv_chart,
        },
    )
    assert pptx_slides(raw_equiv) == [
        SlideText(
            number=1,
            text="[Chart]\nCategory | S1 | S2\nQ1 / 2024 | 10 | 30\nQ2 / 2024 | 20 | 40",
        )
    ]


def test_notes_lines_respects_remaining_output_char_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    note_a = _slide_xml(_sp_xml(_para_xml(_run_xml("A" * 80)), ph_type="body"))
    note_b = _slide_xml(_sp_xml(_para_xml(_run_xml("B" * 80)), ph_type="body"))
    note_c = _slide_xml(_sp_xml(_para_xml(_run_xml("C" * 80)), ph_type="body"))

    # 1. Cached notesSlide1.xml reused on Slide 2 rejects before reading Slide 2's second note.
    raw_cached_notes = _build_pptx(
        [
            ("rId1", "slides/slide1.xml", _slide_xml("")),
            ("rId2", "slides/slide2.xml", _slide_xml(_sp_xml(_para_xml(_run_xml("Slide2Pad"))))),
        ],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [("rId1", TYPE_NOTES, "../notesSlides/notesSlide1.xml", None)]
            ),
            "ppt/slides/_rels/slide2.xml.rels": _rels_xml(
                [
                    ("rId1", TYPE_NOTES, "../notesSlides/notesSlide1.xml", None),
                    ("rId2", TYPE_NOTES, "../notesSlides/notesSlide2.xml", None),
                ]
            ),
            "ppt/notesSlides/notesSlide1.xml": note_a,
            "ppt/notesSlides/notesSlide2.xml": note_b,
        },
    )
    opened_cached: list[str] = []
    orig_open = zipfile.ZipFile.open

    def _track_open_cached(
        self: zipfile.ZipFile,
        name: str | zipfile.ZipInfo,
        mode: Literal["r", "w"] = "r",
    ) -> IO[bytes]:
        opened_cached.append(name.filename if isinstance(name, zipfile.ZipInfo) else name)
        return orig_open(self, name, mode)

    monkeypatch.setattr(zipfile.ZipFile, "open", _track_open_cached)
    monkeypatch.setattr(pptx_mod, "MAX_OUTPUT_CHARS", 140)
    with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
        pptx_slides(raw_cached_notes)
    assert "ppt/notesSlides/notesSlide2.xml" not in opened_cached

    # 2. Multiple notesSlide rels on one slide reject incrementally before joining "Notes:\n...".
    raw_multi_notes = _build_pptx(
        [("rId1", "slides/slide1.xml", _slide_xml(_sp_xml(_para_xml(_run_xml("Header")))))],
        extra={
            "ppt/slides/_rels/slide1.xml.rels": _rels_xml(
                [
                    ("rId1", TYPE_NOTES, "../notesSlides/notesSlide1.xml", None),
                    ("rId2", TYPE_NOTES, "../notesSlides/notesSlide2.xml", None),
                    ("rId3", TYPE_NOTES, "../notesSlides/notesSlide3.xml", None),
                ]
            ),
            "ppt/notesSlides/notesSlide1.xml": note_a,
            "ppt/notesSlides/notesSlide2.xml": note_b,
            "ppt/notesSlides/notesSlide3.xml": note_c,
        },
    )
    opened_multi: list[str] = []

    def _track_open_multi(
        self: zipfile.ZipFile,
        name: str | zipfile.ZipInfo,
        mode: Literal["r", "w"] = "r",
    ) -> IO[bytes]:
        opened_multi.append(name.filename if isinstance(name, zipfile.ZipInfo) else name)
        return orig_open(self, name, mode)

    monkeypatch.setattr(zipfile.ZipFile, "open", _track_open_multi)
    monkeypatch.setattr(pptx_mod, "MAX_OUTPUT_CHARS", 140)
    with pytest.raises(ValueError, match="extracted presentation text exceeds limit"):
        pptx_slides(raw_multi_notes)
    assert "ppt/notesSlides/notesSlide3.xml" not in opened_multi


def _table_xml(rows: Sequence[Sequence[str]]) -> str:
    row_xml = []
    for row in rows:
        cells = "".join(
            f"<a:tc><a:txBody><a:bodyPr/>{_para_xml(_run_xml(cell))}</a:txBody></a:tc>"
            for cell in row
        )
        row_xml.append(f'<a:tr h="100">{cells}</a:tr>')
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="2" name="tbl"/>'
        "<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>"
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f"<a:tbl>{''.join(row_xml)}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )


def _sample_context(tmp_path: Path) -> Path:
    ctx_path = tmp_path / "context.json"
    sample = Path(__file__).resolve().parents[1] / "cases/cpdr-context-cutoff/context.json"
    ctx_path.write_text(sample.read_text())
    return ctx_path


def test_pptx_read_documents_and_prepare_pin_one_page_per_slide(tmp_path: Path) -> None:
    slide1 = _slide_xml(_sp_xml(_para_xml(_run_xml("Lender Presentation"))))
    slide2 = _slide_xml(_table_xml([["Metric", "FY2025"], ["EBITDA", "120"]]))
    slide3 = _slide_xml(_sp_xml(_para_xml(_run_xml("Confidential bridge note"))), show="0")
    original = _build_pptx(
        [
            ("rId1", "slides/slide1.xml", slide1),
            ("rId2", "slides/slide2.xml", slide2),
            ("rId3", "slides/slide3.xml", slide3),
        ]
    )
    folder = tmp_path / "issuer"
    folder.mkdir()
    filename = "ACME_FORM 10-K_Lender Presentation.pptx"
    (folder / filename).write_bytes(original)
    context_path = _sample_context(tmp_path)

    reading = cpos_launch.read_documents(folder)
    prepared = cpos_launch.prepare(
        context_path, folder, tmp_path / "out", config="sol-medium", cap="25"
    )
    assert reading.ignored == ()
    assert reading.documents == prepared.documents
    key = f"{filename}.jsonl"
    assert prepared.documents[0]["source"] == key
    assert prepared.documents[0]["kind"] == "lender_presentation"

    pinned = (tmp_path / "out" / prepared.plan.sources[key].path).read_bytes()
    assert prepared.plan.sources[key].sha256 == hashlib.sha256(pinned).hexdigest()
    rows = [json.loads(line) for line in pinned.decode("utf-8").splitlines()]
    assert [row["page"] for row in rows] == [1, 2, 3]
    pages = _pages(key, pinned)
    assert pages == [row["text"] for row in rows]
    assert f"Text of {filename}, sha256 {hashlib.sha256(original).hexdigest()}." in pages[0]
    assert "Slide 1\nLender Presentation" in pages[0]
    assert pages[1] == "Slide 2\nMetric | FY2025\nEBITDA | 120"
    assert pages[2] == "Slide 3 [hidden]\nConfidential bridge note"


def test_guess_kind_ignores_pptx_file_header_and_slide_header() -> None:
    first_page = (
        "Text of ACME_FORM 10-K_Lender Presentation.pptx, sha256 abc.\nSlide 1\nLender Presentation"
    )
    assert guess_kind("ACME_FORM 10-K_Lender Presentation.pptx", [first_page]).kind == (
        "lender_presentation"
    )
    assert guess_kind("deck.pptx", ["Slide 1 [hidden]\nLender Presentation"]).kind == (
        "lender_presentation"
    )


def test_pptx_with_no_extractable_text_refuses_launch(tmp_path: Path) -> None:
    empty_slide = _slide_xml(_sp_xml(_para_xml(_run_xml("42")), ph_type="sldNum"))
    raw = _build_pptx([("rId1", "slides/slide1.xml", empty_slide)])
    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "scanned.pptx").write_bytes(raw)

    with pytest.raises(cpos_launch.LaunchRefused, match="no extractable text"):
        cpos_launch.read_documents(folder)
    with pytest.raises(cpos_launch.LaunchRefused, match="no extractable text"):
        cpos_launch.prepare(
            _sample_context(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="25"
        )


def test_pptx_oversized_single_slide_truncates_without_splitting_pages(tmp_path: Path) -> None:
    long_text = "A" * (cpos_launch.MAX_SLIDE_CHARS + 250)
    slide1 = _slide_xml(_sp_xml(_para_xml(_run_xml(long_text))))
    slide2 = _slide_xml(_sp_xml(_para_xml(_run_xml("Second slide"))))
    original = _build_pptx(
        [
            ("rId1", "slides/slide1.xml", slide1),
            ("rId2", "slides/slide2.xml", slide2),
        ]
    )
    folder = tmp_path / "issuer"
    folder.mkdir()
    filename = "huge.pptx"
    (folder / filename).write_bytes(original)

    prepared = cpos_launch.prepare(
        _sample_context(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="25"
    )
    key = f"{filename}.jsonl"
    pinned = (tmp_path / "out" / prepared.plan.sources[key].path).read_bytes()
    rows = [json.loads(line) for line in pinned.decode("utf-8").splitlines()]
    assert [row["page"] for row in rows] == [1, 2]
    assert rows[0]["text"].startswith(
        f"Text of {filename}, sha256 {hashlib.sha256(original).hexdigest()}.\nSlide 1\n"
    )
    assert "[Truncated: 250 chars omitted]" in rows[0]["text"]
    assert rows[1]["text"] == "Slide 2\nSecond slide"
