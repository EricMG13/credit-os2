"""Review regressions for S1 source-text staging and citation provenance."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from deploy_vii import preparation
from deploy_workflow import credit_os_chips as chips
from deploy_workflow.derived import Derived, reuse
from deploy_workflow.library_index import REPORT_KIND
from deploy_workflow.model import handoff
from tests import test_pdf_source_text_and_driver as s1
from tests.test_pdf_source_text_and_driver import NAME, _sha
from tools import host_codex_driver as driver

bundle_input, launch, sources = s1.bundle_input, s1.launch, s1.sources


def test_short_inventory_and_sources_rows() -> None:
    table = {
        "type": "table",
        "headers": ["Role", "Source ID", "File", "sha256"],
        "rows": [{"cells": ["Alternate"]}, {"cells": ["Alternate", "S1", "", "a"]}],
    }
    register = [{"heading": "Source register", "blocks": [table]}]
    assert list(chips.inventory_tables(register)) == [
        (table["headers"], [["Alternate"], ["Alternate", "S1", "", "a"]], 3)
    ]
    assert not chips.inventory(register)
    assert not chips.inventory_alternates(register)
    assert list(chips.sources_rows([{"heading": "Sources", "blocks": [table]}])) == [
        ("Alternate", ""),
        ("Alternate", "a"),
    ]


def test_backticked_row_alias_and_linked_source_text(tmp_path: Path) -> None:
    raw = b'{"page":1,"text":"Revenue"}\n'
    folder = tmp_path / "source-text"
    folder.mkdir()
    (folder / NAME).write_bytes(raw)
    inv = {"SRC-01": (NAME, _sha(raw))}
    row = chips.Row(1, ["Figure", "`SRC-01`", "page 1"], ["Finding", "`Source ID`", "Page"], True)
    (before,) = chips.chips_for_cells(row, "CP-1", chips.Pages(tmp_path, inv))
    assert (before["file"], before["excerpt"]) == (NAME, "Revenue")
    folder.symlink_to(folder.rename(tmp_path / "outside"), target_is_directory=True)
    (after,) = chips.chips_for_cells(row, "CP-1", chips.Pages(tmp_path, inv))
    assert after["excerpt"] is None and after["hash_matches_inventory"] is None


def test_driver_refuses_linked_workflow(
    bundle_input: tuple[Path, driver.BundleInput, driver.Request, bytes],
) -> None:
    run, item, request, raw = bundle_input
    extract = run / "source-text" / NAME
    extract.parent.mkdir()
    text = b'{"page":1,"text":"Revenue"}\n'
    extract.write_bytes(text)
    relative = f"source-text/{NAME}"
    outside = run.parent / "outside.json"
    workflow = {
        "sources": {NAME: {"sha256": item.digest}},
        "source_text_pins": {NAME: {"path": relative, "sha256": _sha(text)}},
    }
    outside.write_text(json.dumps(workflow), encoding="utf-8")
    (run / "workflow.json").symlink_to(outside)
    folder = run / "bundle"
    assert driver._bundle_file(item, {item.path}, folder, request, item.path.parent) == [
        (folder / NAME, False)
    ]
    assert (folder / NAME).read_bytes() == raw


def test_completion_disagrees_with_workflow(sources: Path, launch: s1.Launch) -> None:
    inventory = s1._sources_table({NAME: _sha(s1._write_pdf(sources, NAME))})
    run = launch().directory
    with reuse(Derived()):
        assert s1._published_chips(run, inventory, NAME)[0]["hash_matches_inventory"] is True
        completion = json.dumps({"kind": REPORT_KIND, "workflow_sha256": "0" * 64}).encode()
        (run / f"completed-{_sha(completion)}.json").write_bytes(completion)
        assert s1._published_chips(run, inventory, NAME)[0]["hash_matches_inventory"] is False


@pytest.mark.parametrize("damage", ["changed", "deleted"])
def test_interrupted_staging_then_cache_miss(
    sources: Path, launch: s1.Launch, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    raw = s1._write_pdf(sources, NAME)
    extract = sources.parent / "runs" / "pdf-run" / "source-text" / NAME
    extract.parent.mkdir(parents=True)
    extract.write_bytes(b"interrupted staging")
    workflow = launch().manifest.read_bytes()
    assert json.loads(workflow)["source_text_pins"][NAME]["sha256"] == _sha(extract.read_bytes())
    if damage == "changed":
        extract.write_bytes(b"changed")
    else:
        extract.unlink()
    handoff._PAGE_TEXT.clear()
    read = Mock(wraps=handoff.extract_pdf_pages)
    monkeypatch.setattr(handoff, "extract_pdf_pages", read)
    assert launch().manifest.read_bytes() == workflow
    read.assert_called_once_with(raw)


def test_missing_ocr_tools_leave_no_pin(
    sources: Path, launch: s1.Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = s1._write_pdf(sources, NAME)
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    workflow = launch().manifest.read_bytes()
    assert NAME not in json.loads(workflow).get("source_text_pins", {})
    handoff._PAGE_TEXT.clear()
    calls = s1._mock_ocr(monkeypatch, s1.OCR)
    assert launch().manifest.read_bytes() == workflow
    assert calls == [2]
    assert s1.OCR in handoff._pages(NAME, raw)[1]
