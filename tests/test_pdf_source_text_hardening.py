"""Review regressions for S1 source-text staging and citation provenance."""

import json
import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from deploy_vii import preparation
from deploy_workflow import credit_os_chips as chips
from deploy_workflow.derived import Derived, reuse
from deploy_workflow.handoff_contract import request_fingerprint
from deploy_workflow.library_index import REPORT_KIND, Refused
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos, cpos_launch, cpos_launch_host
from deploy_workflow.run_start import submissions
from tests import test_pdf_source_text_and_driver as s1
from tests.test_pdf_source_text_and_driver import NAME, Launch, _sha
from tools import host_codex_driver as driver

bundle_input, launch, sources = s1.bundle_input, s1.launch, s1.sources
INVENTORY = "### Input inventory\n\n| Key | File | sha256 |\n| --- | --- | --- |\n"
PAGE = b'{"page":1,"text":"Revenue"}\n'


@pytest.fixture
def pdf(sources: Path) -> bytes:
    return s1._write_pdf(sources, NAME)


def test_short_inventory_and_sources_rows() -> None:
    headers = ["Role", "Source ID", "File", "sha256"]
    expected = [["Alternate"], ["Alternate", "S1", "", "a"]]
    table = {"type": "table", "headers": headers, "rows": [{"cells": r.copy()} for r in expected]}
    register = [{"heading": "Source register", "blocks": [table]}]
    assert list(chips.inventory_tables(register)) == [(headers, expected, 3)]
    assert not chips.inventory(register) and not chips.inventory_alternates(register)
    sources_section = [{"heading": "Sources", "blocks": [table]}]
    assert list(chips.sources_rows(sources_section)) == [("Alternate", ""), ("Alternate", "a")]


def test_conflicting_hashed_register(pdf: bytes, launch: Launch) -> None:
    register = (
        "### T2 — Source register\n\n| Source ID | File | sha256 |\n| --- | --- | --- |\n"
        f"| SRC-01 | {NAME} | {_sha(pdf)} |\n| SRC-02 | {NAME} | {'0' * 64} |\n"
    )
    (chip,) = s1._published_chips(launch().directory, register, NAME)
    assert chip["kind"] == "gap" and "different hashes" in chip["reason"]


def test_two_column_register_conflict(sources: Path, launch: Launch) -> None:
    name = "annual0.pdf"
    digest = _sha(s1._write_pdf(sources, name))
    header = "### T2 — Source register\n\n| File | sha256 |\n| --- | --- |\n"
    valid = f"| {name} | {digest} |\n"
    conflict = f"| {name} | {'0' * 64} |\n"
    run = launch().directory
    with reuse(Derived()):
        (verified,) = s1._published_chips(run, header + valid, name)
        (gap,) = s1._published_chips(run, header + conflict + valid, name)
    assert verified["hash_matches_inventory"] is True
    assert gap["kind"] == "gap"
    assert gap["reason"] == "two inventory keys hold this file with different hashes"
    assert gap["excerpt"] is None and gap["hash_matches_inventory"] is None


def test_source_text_permission_error_type(tmp_path: Path) -> None:
    refusal = Refused(f"{NAME} is not a file")
    refusal.__cause__ = PermissionError(str(tmp_path / NAME))
    with patch("deploy_workflow.library_index.read_inside", side_effect=refusal):
        result = chips._source_text_bytes(tmp_path / "source-text", NAME)
    assert result == (None, None, "source text unreadable: PermissionError")


def test_overridden_pdf_reader(pdf: bytes, launch: Launch) -> None:
    with patch.object(cpos_launch, "_source_pages", return_value=[s1.NATIVE]) as read_pages:
        launch()
    read_pages.assert_called_once_with(NAME, pdf, is_html=False, cover_only=False)


def test_backticked_row_alias_and_linked_source_text(tmp_path: Path) -> None:
    folder = tmp_path / "source-text"
    folder.mkdir()
    (folder / NAME).write_bytes(PAGE)
    inv = {"SRC-01": (NAME, _sha(PAGE))}
    row = chips.Row(1, ["Figure", "`SRC-01`", "page 1"], ["Finding", "`Source ID`", "Page"], True)
    (before,) = chips.chips_for_cells(row, "CP-1", chips.Pages(tmp_path, inv))
    assert (before["file"], before["excerpt"]) == (NAME, "Revenue")
    folder.symlink_to(folder.rename(tmp_path / "outside"), target_is_directory=True)
    (after,) = chips.chips_for_cells(row, "CP-1", chips.Pages(tmp_path, inv))
    assert after["excerpt"] is None and after["hash_matches_inventory"] is None


def test_driver_refuses_linked_workflow(bundle_input) -> None:
    run, item, request, raw = bundle_input
    source_text = run / "source-text"
    source_text.mkdir()
    (source_text / NAME).write_bytes(PAGE)
    outside = run.parent / "outside.json"
    workflow = {
        "sources": {NAME: {"sha256": item.digest}},
        "source_text_pins": {NAME: {"path": f"source-text/{NAME}", "sha256": _sha(PAGE)}},
    }
    outside.write_text(json.dumps(workflow), encoding="utf-8")
    (run / "workflow.json").symlink_to(outside)
    folder = run / "bundle"
    bundled = driver._bundle_file(item, {item.path}, folder, request, item.path.parent)
    assert bundled == [(folder / NAME, False)] and (folder / NAME).read_bytes() == raw


@pytest.mark.parametrize("seal", [{}, {"workflow_sha256": "0" * 64}])
def test_completion_seal(pdf: bytes, launch: Launch, seal: dict[str, str]) -> None:
    inventory = s1._sources_table({NAME: _sha(pdf)})
    run = launch().directory
    with reuse(Derived()):
        assert s1._published_chips(run, inventory, NAME)[0]["hash_matches_inventory"] is True
        (run / "completed-notes.json").write_text("notes", encoding="utf-8")
        assert s1._published_chips(run, inventory, NAME)[0]["hash_matches_inventory"] is True
        completion = json.dumps({"kind": REPORT_KIND, **seal}).encode()
        (run / f"completed-{_sha(completion)}.json").write_bytes(completion)
        (after,) = s1._published_chips(run, inventory, NAME)
        assert after["hash_matches_inventory"] is False
        assert after["excerpt"] is None and after["quote_found"] is None and after["reason"]


@pytest.mark.parametrize("damage", ["changed", "deleted", "without-dir-fd"])
def test_pdf_extract_recovery(sources, pdf, launch, monkeypatch, damage) -> None:
    extract = sources.parent / "runs" / "pdf-run" / "source-text" / NAME
    without_dir_fd = damage == "without-dir-fd"
    if without_dir_fd:
        monkeypatch.setattr(os, "supports_dir_fd", set())
    else:
        extract.parent.mkdir(parents=True)
        extract.write_bytes(b"interrupted staging")
    prepared = launch()
    run, workflow = prepared.directory, prepared.manifest.read_bytes()
    original = extract.read_bytes()
    assert json.loads(workflow)["source_text_pins"][NAME]["sha256"] == _sha(original)
    with patch.object(handoff, "extract_pdf_pages", wraps=handoff.extract_pdf_pages) as read:
        if without_dir_fd:
            handoff._PAGE_TEXT.clear()
            launch()
            read.assert_not_called()
        if damage == "deleted":
            extract.unlink()
        else:
            extract.write_bytes(b"changed")
        handoff._PAGE_TEXT.clear()
        assert launch().manifest.read_bytes() == workflow
        read.assert_called_once_with(pdf)
        assert extract.read_bytes() == original
        handoff._PAGE_TEXT.clear()
        read.reset_mock()
        assert launch().directory == run
        read.assert_not_called()
    (chip,) = s1._published_chips(run, s1._sources_table({NAME: _sha(pdf)}), NAME)
    assert chip["hash_matches_inventory"] is True and s1.NATIVE in chip["excerpt"]
    if without_dir_fd:
        item = driver.BundleInput("Source", sources / NAME, NAME, _sha(pdf))
        (bundle,) = _bundle_paths(item, _host_request(prepared), run / "bundle", sources)
        assert bundle.name == f"{NAME}.jsonl" and bundle.read_bytes() == original
        outside = extract.rename(sources.parent / "outside.jsonl")
        extract.symlink_to(outside)
        with pytest.raises(cpos_launch.LaunchRefused, match="regular file"):
            launch()
        assert outside.read_bytes() == original


def _accepted_request(old: cpos_launch.Prepared, pdf: bytes) -> Path:
    inventory = s1._sources_table({NAME: _sha(pdf)})
    sections = (inventory if h == "Sources" else f"## {h}\n" for h in cpos.HEADINGS)
    reply = "\n".join(sections).encode()

    def execute(task: cpos.HandoffTask) -> bytes:
        return reply if task.module_id == "CP-0" else cpos_launch_host._ask_host(task)

    with pytest.raises(cpos_launch_host.HostAnswerNeeded):
        cpos.run_handoffs(old.manifest, old.directory, execute=execute, check=lambda *_: ())
    (request,) = old.directory.glob("requests/CP-0/*/1.request.json")
    assert json.loads(request.with_name("1.review.json").read_bytes())["issues"] == []
    return request


@pytest.mark.parametrize(
    ("origin", "ocr"),
    [
        ("workflow", "changed"),
        ("workflow", "incomplete"),
        ("staged", "changed"),
        ("staged", "legacy"),
        ("preview", "legacy"),
    ],
)
def test_resume_pdf_pins(sources, pdf, launch, origin, ocr) -> None:
    old = launch()
    held, pin = old.directory, old.plan.source_text_pins[NAME]
    out = held if origin == "workflow" else held.with_name("resumed")
    extract = held / pin.path
    legacy = ocr == "legacy"
    if legacy:
        plan = json.loads(old.manifest.read_bytes())
        del plan["source_text_pins"]
        old.manifest.write_text(json.dumps(plan), encoding="utf-8")
        extract.unlink()
    request = _accepted_request(old, pdf) if legacy or origin == "staged" else None
    if request is not None and origin == "staged":
        if not legacy:
            assert json.loads(request.read_bytes())["source_text_pins"] == {NAME: pin.sha256}
        target = out / request.relative_to(held)
        target.parent.mkdir(parents=True)
        target.write_bytes(request.read_bytes())
        assert not (out / "workflow.json").exists()
    args = (sources.parent / "context.json", sources, out)
    opts = {"config": "host", "cap": None, "prior": "none", "modules": ("CP-1",)}
    if not legacy:
        pages = [json.loads(row)["text"] for row in extract.read_bytes().splitlines()]
        if origin == "workflow":
            extract.unlink()
        status = (pages, True) if ocr == "incomplete" else (["Changed text"], False)
        refusal = pytest.raises(ValueError, match="staged PDF source text changed")
        with patch.object(cpos_launch, "pages_with_status", return_value=status), refusal:
            cpos_launch.prepare(*args, **opts)
        return
    unpinned = (NAME,) if origin == "preview" else ()
    prepared = cpos_launch.prepare(*args, unpinned_pdfs=unpinned, **opts)
    assert "source_text_pins" not in json.loads(prepared.manifest.read_bytes())
    plan = prepared.plan
    pinned = (cpos._pinned_inputs(out, plan.sources), cpos._pinned_inputs(out, plan.instructions))
    _, producers = submissions._task_plan(prepared)
    inputs = submissions._module_task_inputs(prepared, "CP-0", pinned, {}, producers)
    assert request is not None and inputs is not None and inputs[2] == request.parent.name


@pytest.mark.parametrize("case", ["keys", "filename-aliases", "shadowed-filename"])
def test_ambiguous_inventory_key(sources: Path, launch: Launch, case: str) -> None:
    shadowed = case == "shadowed-filename"
    names = ("other.pdf", "annual.pdf") if shadowed else ("Annual Report.pdf", "Annual  Report.pdf")
    digests = {name: _sha(s1._write_pdf(sources, name, name)) for name in names}
    inventory = s1._sources_table(digests)
    if case != "keys":
        keys = ("annual.pdf", "SRC-02") if shadowed else ("SRC-1", "SRC-2")
        inventory = INVENTORY + "".join(
            f"| {key} | {name} | {digests[name]} |\n" for key, name in zip(keys, names, strict=True)
        )
    citation = names[1] if shadowed else names[0]
    (chip,) = s1._published_chips(launch().directory, inventory, citation)
    assert chip["kind"] == "gap" and chip["reason"] == chips.HASH_CONFLICT
    assert chip["hash_matches_inventory"] is None and chip["excerpt"] is None


def test_missing_ocr_tools_leave_no_pin(pdf, launch, monkeypatch) -> None:
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    workflow = launch().manifest.read_bytes()
    assert NAME not in json.loads(workflow).get("source_text_pins", {})
    handoff._PAGE_TEXT.clear()
    calls = s1._mock_ocr(monkeypatch, s1.OCR)
    assert launch().manifest.read_bytes() == workflow
    assert calls == [2]
    assert s1.OCR in handoff._pages(NAME, pdf)[1]


def test_air_canada_combined_inventory(sources: Path, launch: Launch) -> None:
    name = "annual0.pdf"
    digest = _sha(s1._write_pdf(sources, name))
    columns = "".join(f" Field {n} |" for n in range(11))
    tail = " — |" * 11 + "\n"
    table = (
        f"#### P3 — Input inventory\n\n| Source ID | Exact file name | sha256 |{columns}\n"
        f"|{' --- |' * 14}\n| `SRC-01` | `{name}` | {digest} |{tail}"
    )
    md = table + "\n" + s1._sources_table({name: digest})
    assert chips.inventory(s1.sections_of(md)) == {"SRC-01": (name, digest)}
    run = launch().directory
    found = s1._published_chips(run, md, name, "SRC-01")
    assert [(chip["file"], chip["hash_matches_inventory"]) for chip in found] == [(name, True)] * 2
    (gap,) = s1._published_chips(run, table + f"| SRC-02 | {name} | {'0' * 64} |{tail}", name)
    assert gap["kind"] == "gap" and "different hashes" in gap["reason"]


def _bundle_paths(
    item: driver.BundleInput, request: driver.Request, folder: Path, sources: Path
) -> list[Path]:
    return [path for path, _ in driver._bundle_file(item, {item.path}, folder, request, sources)]


def _host_request(prepared: cpos_launch.Prepared) -> driver.Request:
    manifest, run = prepared.manifest, prepared.directory
    with pytest.raises(cpos_launch_host.HostAnswerNeeded):
        cpos.run_handoffs(manifest, run, execute=cpos_launch_host._ask_host, check=lambda *_: ())
    (path,) = run.glob("requests/*/*/1.request.json")
    record = json.loads(path.read_bytes())
    return driver.Request(record["module_id"], 1, path.with_name("1.response.md"), [], [], record)


def _fingerprint(data: dict[str, object]) -> str:
    return request_fingerprint({k: v for k, v in data.items() if k not in {"attempt", "feedback"}})


@pytest.mark.parametrize("changed", ["missing-pins", "changed-pins", "fingerprint", "identity"])
def test_pdf_pin_provenance(sources, pdf, launch, monkeypatch, changed) -> None:
    prepared = launch()
    run, pin = prepared.directory, prepared.plan.source_text_pins[NAME]
    item = driver.BundleInput("Source", sources / NAME, NAME, _sha(pdf))
    request = _host_request(prepared)
    assert request.record["source_text_pins"] == {NAME: pin.sha256}
    assert _fingerprint(request.record) == request.answer.parent.name
    identity = run / "identity.json"
    assert json.loads(identity.read_bytes())["source_text_pins"] == {NAME: pin.model_dump()}
    (before,) = _bundle_paths(item, request, run / "before", sources)
    assert before.read_bytes() == (run / pin.path).read_bytes()
    workflow = prepared.manifest.read_bytes()
    handoff._PAGE_TEXT.clear()
    read = Mock(wraps=handoff.extract_pdf_pages)
    monkeypatch.setattr(handoff, "extract_pdf_pages", read)
    assert launch().manifest.read_bytes() == workflow
    read.assert_not_called()

    record = dict(request.record)
    if changed == "identity":
        saved = {**json.loads(identity.read_bytes()), "source_text_pins": {}}
        identity.write_text(json.dumps(saved), encoding="utf-8")
    elif changed == "fingerprint":
        record["instructions"] = "Different input"
    else:
        if changed == "missing-pins":
            del record["source_text_pins"]
        else:
            record["source_text_pins"] = {NAME: "0" * 64}
        # A valid fingerprint alone cannot authorize a missing or different extract pin.
        folder = request.answer.parent
        moved = folder.rename(folder.with_name(_fingerprint(record)))
        request = replace(request, answer=moved / request.answer.name)
    request.answer.with_name("1.request.json").write_text(json.dumps(record), encoding="utf-8")
    (after,) = _bundle_paths(item, replace(request, record=record), run / "after", sources)
    assert after.name == NAME and after.read_bytes() == pdf
    handoff._PAGE_TEXT.clear()
    with patch.object(cpos_launch, "seed_page_cache", wraps=handoff.seed_page_cache) as seed:
        assert launch().manifest.read_bytes() == workflow
        seed.assert_not_called()
    read.assert_called_once_with(pdf)


@pytest.mark.parametrize("changed", ["extract", "workflow", "linked-workflow"])
def test_unverified_excerpt_reason(pdf: bytes, launch: Launch, changed: str) -> None:
    prepared = launch()
    run = prepared.directory
    if changed == "extract":
        (run / "source-text" / NAME).write_bytes(b'{"page":1,"text":"Altered"}\n')
    elif changed == "workflow":
        prepared.manifest.write_text("{}", encoding="utf-8")
    else:
        target = prepared.manifest.rename(run.parent / "held-workflow.json")
        prepared.manifest.symlink_to(target)
    pages = chips.Pages(run, {NAME: (NAME, _sha(pdf))})
    loc = chips.parse_locators(f"{NAME}, page 1", (NAME,))[0]
    chip = chips.issuer_chip(loc, 1, "Altered", pages)
    assert chip["hash_matches_inventory"] is False and chip["reason"]
    assert all(chip[key] is None for key in ("excerpt", "quote_found", "match", "match_at"))


def test_consistent_pdf_filename_rules(sources: Path, launch: Launch) -> None:
    name = "Annual..2025.pdf"
    digests = {file: _sha(s1._write_pdf(sources, file)) for file in (name, f"sub/{name}")}
    assert chips.is_file_name(name)
    prepared = launch()
    run = prepared.directory
    found = s1._published_chips(run, s1._sources_table(digests), *digests)
    assert [(c["file"], c["hash_matches_inventory"]) for c in found] == [(f, True) for f in digests]
    request = _host_request(prepared)
    for n, (file, digest) in enumerate(digests.items()):
        item = driver.BundleInput("Source", sources / file, file, digest)
        (bundled,) = _bundle_paths(item, request, run / f"bundle-{n}", sources)
        assert bundled.read_bytes() == (run / "source-text" / file).read_bytes()
    with pytest.raises(cpos_launch.LaunchRefused, match="inside source-text"):
        cpos_launch._put_source_text(run, "source-text/../doc.pdf", b"", restore_pinned=False)


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot create names with a colon")
def test_unsupported_filename_refused(sources: Path, launch: Launch) -> None:
    s1._write_pdf(sources, "Exhibit 99: Annual Results.pdf")
    with pytest.raises(cpos_launch.LaunchRefused, match="unsupported path character"):
        launch()
    assert not (sources.parent / "runs" / "pdf-run").exists()
