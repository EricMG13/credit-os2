"""Memory bound of the shared workbook parser (`xlsx_content`, `xml_part`) and of the handoff
reader's comment-sheet lookup: one budget per upload, charged before work, refused at the limit.
Each probe patches the budget down and checks the traced peak; `raising=False` keeps a missing
constant from failing a test for another cause."""

from __future__ import annotations

import hashlib
import io
import tracemalloc
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from deploy_vii import preparation
from deploy_vii.preparation import xlsx_content
from deploy_workflow.model import handoff
from tests.test_handoff_workbook_pages import _two_sheet_book
from tests.test_preparation_caps import MAIN, workbook

BUDGET = 2 * 1024 * 1024
SLACK = 1024 * 1024
WIDE = "\U0001f600"
REPO = Path(__file__).resolve().parents[1]


def traced(call: Callable[[], object]) -> tuple[int, BaseException | None]:
    tracemalloc.start()
    try:
        call()
        error: BaseException | None = None
    except Exception as caught:  # noqa: BLE001 - returned for the test to assert on
        error = caught
    finally:
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    return peak, error


def refused_within_budget(monkeypatch: pytest.MonkeyPatch, raw: bytes) -> None:
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", BUDGET, raising=False)
    peak, error = traced(lambda: xlsx_content(raw))
    assert isinstance(error, ValueError) and "memory limit" in str(error), error
    assert peak <= BUDGET + SLACK, peak


def with_part(raw: bytes, name: str, body: str) -> bytes:
    buffer = io.BytesIO(raw)
    with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as parts:
        parts.writestr(name, body)
    return buffer.getvalue()


def test_one_wide_character_widening_a_part_is_refused_within_the_budget(monkeypatch):
    refused_within_budget(monkeypatch, workbook("", tail=f"<x>{'a' * 1_000_000}{WIDE}</x>"))


def test_distinct_names_under_a_long_namespace_are_refused_within_the_budget(monkeypatch):
    names = "".join(f"<a{n}/>" for n in range(5_000))
    refused_within_budget(monkeypatch, workbook("", tail=f"<x xmlns='{'u' * 255}'>{names}</x>"))


def test_a_namespace_uri_over_255_characters_is_refused():
    assert xlsx_content(workbook("", tail=f"<x xmlns='{'u' * 255}'/>")).spans == ()
    with pytest.raises(ValueError, match="structure exceeds"):
        xlsx_content(workbook("", tail=f"<x xmlns='{'u' * 256}'/>"))


def test_more_than_256_attributes_on_one_tag_are_refused():
    def tag(count: int) -> str:
        return "<x " + " ".join(f"a{n}=''" for n in range(count)) + "/>"

    assert xlsx_content(workbook("", tail=tag(256))).spans == ()
    with pytest.raises(ValueError, match="structure exceeds"):
        xlsx_content(workbook("", tail=tag(257)))


def test_wide_merged_range_references_are_refused_within_the_budget(monkeypatch):
    merged = "".join(f"<mergeCell ref='A{n}{WIDE * 300}'/>" for n in range(2_000))
    refused_within_budget(monkeypatch, workbook("", tail=f"<mergeCells>{merged}</mergeCells>"))


def test_comment_locators_quoting_a_wide_member_name_are_refused_within_the_budget(monkeypatch):
    items = "".join(f"<comment ref='A{n}'><text><t>x</t></text></comment>" for n in range(3_000))
    body = f"<comments {MAIN}><authors/><commentList>{items}</commentList></comments>"
    refused_within_budget(
        monkeypatch, with_part(workbook(""), "xl/comments/" + WIDE * 60 + ".xml", body)
    )


def test_elements_with_attributes_under_the_count_caps_are_refused_within_the_budget(monkeypatch):
    elements = "".join(f"<a b='{n}'/>" for n in range(50_000))
    refused_within_budget(monkeypatch, workbook("", tail=f"<x>{elements}</x>"))


def test_unclosed_nesting_is_refused_within_the_budget(monkeypatch):
    refused_within_budget(monkeypatch, workbook("", tail="<a>xy" * 20_000))


def test_one_long_element_name_is_refused_within_the_budget(monkeypatch):
    refused_within_budget(monkeypatch, workbook("", tail=f"<{'a' * 1_000_000}/>"))


def test_nested_namespace_declarations_are_refused_within_the_budget(monkeypatch):
    declarations = " ".join(f"xmlns:p{n}='u'" for n in range(200))
    refused_within_budget(monkeypatch, workbook("", tail=f"<a {declarations}>" * 300))


def test_many_cells_are_refused_within_the_budget(monkeypatch):
    rows = "".join(
        f"<row r='{r}'>" + "".join(f"<c r='{c}{r}'><v>{r}</v></c>" for c in "ABCDEFGHIJ") + "</row>"
        for r in range(1, 2_001)
    )
    refused_within_budget(monkeypatch, workbook(rows))


def test_too_many_zip_members_are_refused_before_the_archive_is_read(monkeypatch):
    monkeypatch.setattr(preparation, "MAX_MEMBERS", 20, raising=False)
    raw = workbook("<row r='1'/>")
    for n in range(20):
        raw = with_part(raw, f"xl/media/m{n}.bin", "")
    opened: list[object] = []
    real = preparation.ZipFile
    monkeypatch.setattr(preparation, "ZipFile", lambda *a, **k: opened.append(a) or real(*a, **k))
    with pytest.raises(ValueError, match="member count"):
        xlsx_content(raw)
    assert opened == []


def test_a_part_over_the_element_count_is_never_fed_to_the_parser(monkeypatch):
    monkeypatch.setattr(preparation, "MAX_ELEMENTS", 40)
    fed: list[bytes] = []
    real = preparation.ET.XMLPullParser.feed
    monkeypatch.setattr(
        preparation.ET.XMLPullParser,
        "feed",
        lambda self, data: fed.append(bytes(data)) or real(self, data),
    )
    with pytest.raises(ValueError, match="structure exceeds"):
        xlsx_content(workbook("<row r='1'/>" * 60))
    assert fed and all(b"<row" not in data for data in fed)


@pytest.mark.parametrize(
    ("path", "digest"),
    [
        (
            "docs/templates/portfolio.template.xlsx",
            "5871b7f6da4fea36e77dc45720dc0d4ab80f28c029c06d1b7faba768baffc08e",
        ),
        (
            "proof/northbridge-portfolio.xlsx",
            "72a933b0f13d831b0ff28c72bdc8f52cdace851ecfad2d84e5d0a460bf89d8a1",
        ),
    ],
)
def test_tracked_real_workbooks_read_exactly_as_before(path: str, digest: str):
    extraction = xlsx_content((REPO / path).read_bytes())
    assert hashlib.sha256(extraction.model_dump_json().encode()).hexdigest() == digest


def test_the_handoff_reader_charges_one_budget_for_the_whole_upload(monkeypatch):
    seen: list[object] = []

    def spy(real: Callable[..., object]) -> Callable[..., object]:
        def call(*args: object, **kwargs: object) -> object:
            seen.append(args[2] if len(args) > 2 else kwargs.get("budget"))
            return real(*args, **kwargs)

        return call

    monkeypatch.setattr(preparation, "xml_part", spy(preparation.xml_part))
    monkeypatch.setattr(handoff, "xml_part", spy(handoff.xml_part))
    handoff._workbook_pages(_two_sheet_book())
    assert len(seen) > 6 and seen[0] is not None
    assert all(item is seen[0] for item in seen)


def test_an_oversized_sheet_relationship_part_is_refused_like_a_damaged_one(monkeypatch):
    member = "xl/worksheets/_rels/sheet1.xml.rels"
    source = zipfile.ZipFile(io.BytesIO(_two_sheet_book()))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            body = source.read(name)
            if name == member:
                body = body.replace(b"</Relationships>", b"<x/>" * 200_000 + b"</Relationships>")
            target.writestr(name, body)
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", 1024 * 1024, raising=False)
    pages: list[str] = []
    peak, error = traced(lambda: pages.extend(handoff._workbook_pages(buffer.getvalue())))
    assert error is None
    assert pages[-1] == (
        "Cell comments\nxl/comments1.xml B2 by A: 'annual note'\n"
        "Quarterly B2 by B: 'quarterly restated'"
    )
    assert peak <= 1024 * 1024 + SLACK, peak


def test_a_workbook_over_the_cell_cap_names_the_limit_and_the_count(monkeypatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    rows = "".join(f"<row r='{r}'><c r='A{r}'><v>{r}</v></c></row>" for r in range(1, 8))
    with pytest.raises(ValueError, match="cell count exceeds") as caught:
        xlsx_content(workbook(rows))
    message = str(caught.value)
    assert "5" in message and "memory" not in message
