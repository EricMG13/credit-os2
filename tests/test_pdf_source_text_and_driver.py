"""Independent S1 answer key for PDF staging, citation provenance and host bundles."""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from deploy_vii import preparation
from deploy_workflow import credit_os_chips
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.derived import Derived, reuse
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_cpos_cash_bridge_record import workspace
from tests.test_pdf_text import _make_pdf, _mock_ocr, _text_stream
from tools import host_codex_driver as driver

NAME = "doc.pdf"
NATIVE = "Revenue 1,234"
OCR = "Net debt 567"
type Launch = Callable[[], cpos_launch.Prepared]


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _write_pdf(folder: Path, name: str, text: str = NATIVE) -> bytes:
    raw = _make_pdf([_text_stream(text), b""])
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    folder = tmp_path / "pdfs"
    folder.mkdir()
    return folder


@pytest.fixture
def launch(tmp_path: Path, sources: Path, monkeypatch: pytest.MonkeyPatch) -> Launch:
    context, _ = workspace(tmp_path)
    out = tmp_path / "runs" / "pdf-run"
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    monkeypatch.setattr(handoff, "_OCR_TRANSIENT_FAILURES", {})
    _mock_ocr(monkeypatch, OCR)

    def prepare() -> cpos_launch.Prepared:
        return cpos_launch.prepare(
            context, sources, out, config="host", cap=None, prior="none", modules=("CP-1",)
        )

    return prepare


def _sources_table(digests: dict[str, str]) -> str:
    rows = "".join(f"| `{name}` | `{digest}` | Primary |\n" for name, digest in digests.items())
    return "## Sources\n\n| File | sha256 | Role |\n| --- | --- | --- |\n" + rows


def _published_chips(run: Path, inventory: str, *names: str) -> list[dict[str, Any]]:
    citations = "## Findings\n\n| Finding | Source |\n| --- | --- |\n" + "".join(
        f"| Reported figure | {name}, page 1 |\n" for name in names
    )
    handoffs = {"CP-0": inventory, "CP-1": citations}
    outputs = {
        f"{run.name}/{module}.md": {"module": module, "sha256": _sha(text.encode())}
        for module, text in handoffs.items()
    }
    sections = {_sha(text.encode()): sections_of(text) for text in handoffs.values()}
    chips = credit_os_chips.chips(run.parent.parent, {"outputs": outputs, "handoffs": sections})
    prefix = f"{run.name}/CP-1.md:"
    return [chip for key, row in chips.items() if key.startswith(prefix) for chip in row]


def test_prepare_stages_pdf_text_and_pins_both_digests(sources: Path, launch: Launch) -> None:
    raw = _write_pdf(sources, NAME)
    prepared = launch()
    workflow = json.loads(prepared.manifest.read_bytes())
    extract = prepared.directory / "source-text" / NAME
    assert workflow["sources"][NAME]["sha256"] == _sha(raw)
    assert extract.is_file()
    assert list(extract.parent.iterdir()) == [extract]
    raw_text = extract.read_bytes()
    assert workflow.get("source_text_pins") == {
        NAME: {"path": f"source-text/{NAME}", "sha256": _sha(raw_text)}
    }
    first, second = map(json.loads, raw_text.decode("utf-8").splitlines())
    assert (first["page"], second["page"]) == (1, 2)
    assert NATIVE in first["text"]
    assert OCR in second["text"]


@pytest.mark.parametrize("changed", ["extract", "workflow", "linked-workflow"])
def test_pdf_chip_verdict_invalidates_on_changed_evidence(
    sources: Path, launch: Launch, changed: str
) -> None:
    inventory = _sources_table({NAME: _sha(_write_pdf(sources, NAME))})
    prepared = launch()
    with reuse(Derived()):
        (first,) = _published_chips(prepared.directory, inventory, NAME)
        assert first["kind"] == "issuer_page"
        assert NATIVE in first["excerpt"]
        assert first["hash_matches_inventory"] is True

        if changed == "extract":
            extract = prepared.directory / "source-text" / NAME
            extract.write_bytes(extract.read_bytes() + b"\n")
        elif changed == "workflow":
            workflow = json.loads(prepared.manifest.read_bytes())
            del workflow["source_text_pins"]
            prepared.manifest.write_text(json.dumps(workflow), encoding="utf-8")
        else:
            original = prepared.directory.parent / "original-workflow.json"
            prepared.manifest.rename(original)
            prepared.manifest.symlink_to(original)

        (after,) = _published_chips(prepared.directory, inventory, NAME)
        assert after["hash_matches_inventory"] is False


def test_nested_pdf_citations_keep_distinct_files_and_refuse_linked_parent(
    sources: Path, launch: Launch
) -> None:
    pdfs = {"dir_a/report.pdf": NATIVE, "dir_b/report.pdf": "Revenue 9,876"}
    digests = {name: _sha(_write_pdf(sources, name, text)) for name, text in pdfs.items()}
    inventory = _sources_table(digests)
    prepared = launch()
    workflow = json.loads(prepared.manifest.read_bytes())
    for name in pdfs:
        relative = f"source-text/{name}"
        extract = prepared.directory / relative
        assert extract.is_file()
        assert workflow.get("source_text_pins", {}).get(name) == {
            "path": relative,
            "sha256": _sha(extract.read_bytes()),
        }
    before = _published_chips(prepared.directory, inventory, *pdfs)
    assert [chip["file"] for chip in before] == list(pdfs)
    for chip in before:
        assert chip["hash_matches_inventory"] is True
        assert pdfs[chip["file"]] in chip["excerpt"]

    parent = prepared.directory / "source-text" / "dir_a"
    moved = parent.rename(prepared.directory.parent / "moved")
    parent.symlink_to(moved, target_is_directory=True)
    linked, regular = _published_chips(prepared.directory, inventory, *pdfs)
    assert linked["excerpt"] is None
    assert linked["hash_matches_inventory"] is not True
    assert regular["hash_matches_inventory"] is True


@pytest.mark.parametrize(
    ("heading", "headers"),
    [
        ("T2 — Source register", ("File", "Document", "Source ID", "sha256", "Role")),
        ("T2 — Source register", ("Source ID", "Document", "File", "sha256", "Role")),
        ("Input sources", ("Source ID", "Document", "File", "sha256", "Role")),
    ],
    ids=["filename-first", "alias-first", "input-sources"],
)
def test_hashed_register_resolves_filename_and_alternate_alias(
    sources: Path, launch: Launch, heading: str, headers: tuple[str, ...]
) -> None:
    digest = _sha(_write_pdf(sources, NAME))
    cells = {
        "Source ID": "`SRC-01`",
        "Document": "Annual filing",
        "File": f"` {NAME} `",
        "sha256": f"`{digest}`",
        "Role": "`Alternate`",
    }
    header = " | ".join(headers)
    divider = " | ".join("---" for _ in headers)
    row = " | ".join(cells[key] for key in headers)
    markdown = f"### {heading}\n\n| {header} |\n| {divider} |\n| {row} |\n"
    sections = sections_of(markdown)
    inventory = credit_os_chips.inventory(sections)
    assert inventory.get("SRC-01") == (NAME, digest)
    assert inventory.get(NAME) == (NAME, digest)
    assert "SRC-01" in credit_os_chips.inventory_alternates(sections)
    chips = _published_chips(launch().directory, markdown, NAME, "SRC-01")
    assert [(chip["file"], chip["hash_matches_inventory"]) for chip in chips] == [
        (NAME, True),
        (NAME, True),
    ]


def test_hashless_register_defers_to_backticked_sources() -> None:
    digest = "ab" * 32
    markdown = (
        "### T2 — Source register\n\n| Source ID | File | Role |\n| --- | --- | --- |\n"
        f"| `SRC-01` | `{NAME}` | Alternate |\n\n" + _sources_table({NAME: digest})
    )
    assert credit_os_chips.inventory(sections_of(markdown), available={NAME}) == {
        NAME: (NAME, digest)
    }


def test_cold_relaunch_reuses_pdf_extract_and_seeds_ocr_checker(
    sources: Path, launch: Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = _write_pdf(sources, NAME)
    extract = Mock(wraps=handoff.extract_pdf_pages)
    ocr = Mock(wraps=handoff.ocr_pdf_pages)
    monkeypatch.setattr(handoff, "extract_pdf_pages", extract)
    monkeypatch.setattr(handoff, "ocr_pdf_pages", ocr)
    launch()
    extract.assert_called_once_with(raw)
    assert ocr.call_count == 1

    handoff._PAGE_TEXT.clear()
    resumed = launch()
    assert extract.call_count == ocr.call_count == 1
    task = HandoffTask(resumed.plan.run, "CP-1", b"", {NAME: raw}, {}, 1, ())
    assert cpos_launch._ocr_pages(task) == {NAME: frozenset({2})}
    assert extract.call_count == ocr.call_count == 1


def test_transient_ocr_failure_retries_without_repinning_workflow(
    sources: Path, launch: Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    flaky = _write_pdf(sources, "flaky.pdf")
    good = _write_pdf(sources, "good.pdf", "Revenue 6,789")
    extract = Mock(wraps=handoff.extract_pdf_pages)
    monkeypatch.setattr(handoff, "extract_pdf_pages", extract)

    def ocr_page(path: Path, _page: int, _dpi: int) -> str:
        if path.read_bytes() == flaky:
            raise TimeoutError("simulated transient OCR failure")
        return OCR

    monkeypatch.setattr(preparation, "_ocr_page", ocr_page)
    prepared = launch()
    held = prepared.manifest.read_bytes()
    assert set(json.loads(held).get("source_text_pins", {})) == {"good.pdf"}
    assert extract.call_count == 2
    assert {call.args for call in extract.call_args_list} == {(flaky,), (good,)}

    handoff._PAGE_TEXT.clear()
    extract.reset_mock()
    calls = _mock_ocr(monkeypatch, OCR)
    resumed = launch()
    assert resumed.manifest.read_bytes() == held
    extract.assert_called_once_with(flaky)
    assert calls == [2]
    assert OCR in handoff._pages("flaky.pdf", flaky)[1]
    assert calls == [2]


def test_cover_read_skips_full_pdf_extraction_and_staging(
    tmp_path: Path, sources: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pdf(sources, NAME)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    extract, ocr = Mock(), Mock()
    monkeypatch.setattr(handoff, "extract_pdf_pages", extract)
    monkeypatch.setattr(handoff, "ocr_pdf_pages", ocr)
    assert [item["source"] for item in cpos_launch.read_documents(sources).documents] == [NAME]
    extract.assert_not_called()
    ocr.assert_not_called()
    assert not (tmp_path / "source-text").exists()


@pytest.fixture
def bundle_input(tmp_path: Path) -> tuple[Path, driver.BundleInput, driver.Request, bytes]:
    raw = _make_pdf([_text_stream(NATIVE) + b"\n%" + b"x" * 11_000])
    assert len(raw) > 10 * 1024
    path = tmp_path.resolve() / NAME
    path.write_bytes(raw)
    run = path.parent / "run"
    run.mkdir()
    item = driver.BundleInput("Source", path, NAME, _sha(raw))
    answer = run / "requests" / "CP-1" / ("a" * 64) / "1.response.md"
    request = driver.Request("CP-1", 1, answer, [item], [], {"sources": {NAME: item.digest}})
    return run, item, request, raw


@pytest.mark.parametrize(
    "case", ["small", "split", "changed-text", "missing-pin", "wrong-raw-hash", "linked-text"]
)
def test_driver_bundles_only_verified_pdf_text_or_an_intact_original(
    bundle_input: tuple[Path, driver.BundleInput, driver.Request, bytes], case: str
) -> None:
    run, item, request, raw = bundle_input
    text = "Café" if case == "small" else "é" * 4500
    jsonl = (json.dumps({"page": 1, "text": text}, ensure_ascii=False) + "\n").encode()
    relative = f"source-text/{NAME}"
    extract = run / relative
    extract.parent.mkdir()
    extract.write_bytes(jsonl)
    workflow = {
        "sources": {NAME: {"path": f"../{NAME}", "sha256": item.digest}},
        "source_text_pins": {NAME: {"path": relative, "sha256": _sha(jsonl)}},
    }
    if case == "changed-text":
        extract.write_bytes(jsonl + b"\n")
    elif case == "missing-pin":
        del workflow["source_text_pins"]
    elif case == "wrong-raw-hash":
        workflow["sources"][NAME]["sha256"] = "0" * 64
    elif case == "linked-text":
        moved = extract.rename(run.parent / "moved.jsonl")
        extract.symlink_to(moved)
    (run / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")

    folder = run / "bundle"
    parts = driver._bundle_file(item, {item.path}, folder, request, item.path.parent)
    if case not in {"small", "split"}:
        assert parts == [(folder / NAME, False)]
        assert (folder / NAME).read_bytes() == raw
        return
    filenames = ["doc.pdf.jsonl"] if case == "small" else ["doc.pdf.p01.jsonl", "doc.pdf.p02.jsonl"]
    assert [path.name for path, _ in parts] == filenames
    chunks = [path.read_bytes() for path, _ in parts]
    assert b"".join(chunks) == jsonl
    assert all(chunk.decode("utf-8") and b"%PDF" not in chunk for chunk in chunks)
    assert all(len(chunk) <= 8192 for chunk in chunks)


def test_driver_still_refuses_unpinned_original_and_preserves_converted_suffixes(
    bundle_input: tuple[Path, driver.BundleInput, driver.Request, bytes],
) -> None:
    run, item, request, _ = bundle_input
    with pytest.raises(ValueError, match="outside pinned files"):
        driver._bundle_file(item, set(), run / "bundle", request, item.path.parent)
    assert driver.CONVERTED_SUFFIXES == cpos_launch.CONVERTED_SUFFIXES
    assert driver.CONVERTED_SUFFIXES == {".htm", ".html", ".docx", ".pptx"}
