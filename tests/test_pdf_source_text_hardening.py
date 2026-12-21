"""Review regressions for S1 source-text staging and citation provenance."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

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


def test_conflicting_hashed_source_register_rejects_inline_filename(
    sources: Path, launch: s1.Launch
) -> None:
    digest = _sha(s1._write_pdf(sources, NAME))
    register = (
        "### T2 — Source register\n\n"
        "| Source ID | File | sha256 |\n"
        "| --- | --- | --- |\n"
        f"| SRC-01 | {NAME} | {digest} |\n"
        f"| SRC-02 | {NAME} | {'0' * 64} |\n"
    )
    (chip,) = s1._published_chips(launch().directory, register, NAME)
    assert chip["kind"] == "gap" and "different hashes" in chip["reason"]


def test_two_column_conflicting_hashed_source_register_rejects_inline_filename(
    sources: Path, launch: s1.Launch
) -> None:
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
    assert gap["excerpt"] is None
    assert gap["hash_matches_inventory"] is None


def test_source_text_reason_keeps_permission_error_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_folder: Path, relative: str) -> bytes:
        cause = PermissionError(str(tmp_path / relative))
        raise Refused(f"{relative} is not a file") from cause

    monkeypatch.setattr("deploy_workflow.library_index.read_inside", refuse)
    assert chips._source_text_bytes(tmp_path / "source-text", NAME) == (
        None,
        None,
        "source text unreadable: PermissionError",
    )


def test_prepare_uses_overridden_pdf_page_reader(
    sources: Path, launch: s1.Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = s1._write_pdf(sources, NAME)
    read_pages = Mock(return_value=[s1.NATIVE])
    monkeypatch.setattr(cpos_launch, "_source_pages", read_pages)
    launch()
    read_pages.assert_called_once_with(NAME, raw, is_html=False, cover_only=False)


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


@pytest.mark.parametrize("seal", [{}, {"workflow_sha256": "0" * 64}])
def test_completion_disagrees_with_workflow(
    sources: Path, launch: s1.Launch, seal: dict[str, str]
) -> None:
    inventory = s1._sources_table({NAME: _sha(s1._write_pdf(sources, NAME))})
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


@pytest.mark.parametrize("damage", ["changed", "deleted"])
def test_interrupted_staging_then_cache_miss(
    sources: Path, launch: s1.Launch, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    raw = s1._write_pdf(sources, NAME)
    extract = sources.parent / "runs" / "pdf-run" / "source-text" / NAME
    extract.parent.mkdir(parents=True)
    extract.write_bytes(b"interrupted staging")
    workflow = launch().manifest.read_bytes()
    original = extract.read_bytes()
    assert json.loads(workflow)["source_text_pins"][NAME]["sha256"] == _sha(original)
    if damage == "changed":
        extract.write_bytes(b"changed")
    else:
        extract.unlink()
    handoff._PAGE_TEXT.clear()
    read = Mock(wraps=handoff.extract_pdf_pages)
    monkeypatch.setattr(handoff, "extract_pdf_pages", read)
    assert launch().manifest.read_bytes() == workflow
    read.assert_called_once_with(raw)
    assert extract.read_bytes() == original
    handoff._PAGE_TEXT.clear()
    read.reset_mock()
    run = launch().directory
    read.assert_not_called()
    (chip,) = s1._published_chips(run, s1._sources_table({NAME: _sha(raw)}), NAME)
    assert chip["hash_matches_inventory"] is True and s1.NATIVE in chip["excerpt"]


@pytest.mark.parametrize("incomplete", [False, True])
def test_missing_pinned_pdf_refuses_unreproducible_text(
    sources: Path, launch: s1.Launch, monkeypatch: pytest.MonkeyPatch, incomplete: bool
) -> None:
    s1._write_pdf(sources, NAME)
    extract = launch().directory / "source-text" / NAME
    original = [json.loads(row)["text"] for row in extract.read_bytes().splitlines()]
    extract.unlink()
    pages = original if incomplete else ["Changed text"]
    monkeypatch.setattr(cpos_launch, "pages_with_status", Mock(return_value=(pages, incomplete)))
    with pytest.raises(ValueError, match="staged PDF source text changed"):
        launch()


@pytest.mark.parametrize("staged", [False, True], ids=["preview", "resumed-launch"])
def test_pre_s1_pdf_resume_preserves_accepted_fingerprint(
    sources: Path, launch: s1.Launch, staged: bool
) -> None:
    inventory = s1._sources_table({NAME: _sha(s1._write_pdf(sources, NAME))})
    reply = "\n".join(
        inventory if heading == "Sources" else f"## {heading}\n" for heading in cpos.HEADINGS
    ).encode()
    old = launch()
    plan = json.loads(old.manifest.read_bytes())
    del plan["source_text_pins"]
    old.manifest.write_text(json.dumps(plan), encoding="utf-8")
    (old.directory / "source-text" / NAME).unlink()

    def execute(task: cpos.HandoffTask) -> bytes:
        return reply if task.module_id == "CP-0" else cpos_launch_host._ask_host(task)

    with pytest.raises(cpos_launch_host.HostAnswerNeeded):
        cpos.run_handoffs(old.manifest, old.directory, execute=execute, check=lambda *_: ())
    (request,) = old.directory.glob("requests/CP-0/*/1.request.json")
    assert json.loads(request.with_name("1.review.json").read_bytes())["issues"] == []
    out = old.directory.with_name("resumed")
    if staged:
        target = out / request.relative_to(old.directory)
        target.parent.mkdir(parents=True)
        target.write_bytes(request.read_bytes())
    prepared = cpos_launch.prepare(
        sources.parent / "context.json",
        sources,
        out,
        config="host",
        cap=None,
        prior="none",
        modules=("CP-1",),
        unpinned_pdfs=() if staged else (NAME,),
    )
    assert "source_text_pins" not in json.loads(prepared.manifest.read_bytes())
    pinned = (
        cpos._pinned_inputs(out, prepared.plan.sources),
        cpos._pinned_inputs(out, prepared.plan.instructions),
    )
    _, producers = submissions._task_plan(prepared)
    inputs = submissions._module_task_inputs(prepared, "CP-0", pinned, {}, producers)
    assert inputs is not None and inputs[2] == request.parent.name


@pytest.mark.parametrize("aliases", [False, True], ids=["keys", "filename-aliases"])
def test_whitespace_collision_withholds_pdf_excerpt(
    sources: Path, launch: s1.Launch, aliases: bool
) -> None:
    names = ("Annual Report.pdf", "Annual  Report.pdf")
    digests = {name: _sha(s1._write_pdf(sources, name, name)) for name in names}
    inventory = s1._sources_table(digests)
    if aliases:
        inventory = "### Input inventory\n\n| Key | File | sha256 |\n| --- | --- | --- |\n"
        inventory += "".join(
            f"| SRC-{n} | {name} | {sha} |\n" for n, (name, sha) in enumerate(digests.items(), 1)
        )
    (chip,) = s1._published_chips(launch().directory, inventory, names[0])
    assert chip["kind"] == "gap" and chip["reason"] == chips.HASH_CONFLICT
    assert chip["hash_matches_inventory"] is None and chip["excerpt"] is None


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


def test_air_canada_combined_sources_and_input_inventory_resolves_both(
    sources: Path, launch: s1.Launch
) -> None:
    name = "annual0.pdf"
    digest = _sha(s1._write_pdf(sources, name))
    columns = ["Source ID", "Exact file name", "sha256", *[f"Field {n}" for n in range(11)]]

    def row(*cells: str) -> str:
        return "| " + " | ".join(cells) + " |\n"

    table = (
        "#### P3 — Input inventory\n\n"
        + row(*columns)
        + row(*(["---"] * 14))
        + row("`SRC-01`", f"`{name}`", digest, *(["—"] * 11))
    )
    md = table + "\n" + s1._sources_table({name: digest})
    assert chips.inventory(s1.sections_of(md)) == {"SRC-01": (name, digest)}
    run = launch().directory
    found = s1._published_chips(run, md, name, "SRC-01")
    assert [(chip["file"], chip["hash_matches_inventory"]) for chip in found] == [(name, True)] * 2
    competing = table + row("SRC-02", name, "0" * 64, *(["—"] * 11))
    (gap,) = s1._published_chips(run, competing, name)
    assert gap["kind"] == "gap" and "different hashes" in gap["reason"]


def _bundle_paths(
    item: driver.BundleInput, request: driver.Request, folder: Path, sources: Path
) -> list[Path]:
    return [path for path, _ in driver._bundle_file(item, {item.path}, folder, request, sources)]


def _host_request(prepared: cpos_launch.Prepared) -> driver.Request:
    with pytest.raises(cpos_launch_host.HostAnswerNeeded):
        cpos.run_handoffs(
            prepared.manifest,
            prepared.directory,
            execute=cpos_launch_host._ask_host,
            check=lambda *_: (),
        )
    (path,) = prepared.directory.glob("requests/*/*/1.request.json")
    record = json.loads(path.read_bytes())
    return driver.Request(record["module_id"], 1, path.with_name("1.response.md"), [], [], record)


def _fingerprint(record: dict[str, object]) -> str:
    inputs = {k: v for k, v in record.items() if k not in {"attempt", "feedback"}}
    return request_fingerprint(inputs)


@pytest.mark.parametrize("changed", ["missing-pins", "changed-pins", "fingerprint", "identity"])
def test_request_fingerprint_and_resume_provenance_bind_pdf_pins(
    sources: Path, launch: s1.Launch, monkeypatch: pytest.MonkeyPatch, changed: str
) -> None:
    raw = s1._write_pdf(sources, NAME)
    prepared = launch()
    run, pin = prepared.directory, prepared.plan.source_text_pins[NAME]
    item = driver.BundleInput("Source", sources / NAME, NAME, _sha(raw))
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
    if changed == "missing-pins":
        del record["source_text_pins"]
    elif changed == "changed-pins":
        record["source_text_pins"] = {NAME: "0" * 64}
    elif changed == "fingerprint":
        record["instructions"] = "Different input"
    else:
        saved_identity = json.loads(identity.read_bytes())
        saved_identity["source_text_pins"] = {}
        identity.write_text(json.dumps(saved_identity), encoding="utf-8")
    if changed in {"missing-pins", "changed-pins"}:
        # A valid fingerprint alone cannot authorize a missing or different extract pin.
        folder = request.answer.parent
        moved = folder.rename(folder.with_name(_fingerprint(record)))
        request = replace(request, answer=moved / request.answer.name)
    request.answer.with_name("1.request.json").write_text(json.dumps(record), encoding="utf-8")
    (after,) = _bundle_paths(item, replace(request, record=record), run / "after", sources)
    assert after.name == NAME and after.read_bytes() == raw
    handoff._PAGE_TEXT.clear()
    seed = Mock(wraps=handoff.seed_page_cache)
    monkeypatch.setattr(cpos_launch, "seed_page_cache", seed)
    assert launch().manifest.read_bytes() == workflow
    seed.assert_not_called()
    read.assert_called_once_with(raw)


@pytest.mark.parametrize("changed", ["extract", "workflow", "linked-workflow"])
def test_unverified_pdf_excerpt_is_withheld_with_reason(
    sources: Path, launch: s1.Launch, changed: str
) -> None:
    digest = _sha(s1._write_pdf(sources, NAME))
    prepared = launch()
    run = prepared.directory
    if changed == "extract":
        (run / "source-text" / NAME).write_bytes(b'{"page":1,"text":"Altered"}\n')
    elif changed == "workflow":
        prepared.manifest.write_text("{}", encoding="utf-8")
    else:
        target = prepared.manifest.rename(run.parent / "held-workflow.json")
        prepared.manifest.symlink_to(target)
    pages = chips.Pages(run, {NAME: (NAME, digest)})
    loc = chips.parse_locators(f"{NAME}, page 1", (NAME,))[0]
    chip = chips.issuer_chip(loc, 1, "Altered", pages)
    assert chip["hash_matches_inventory"] is False
    assert all(chip[key] is None for key in ("excerpt", "quote_found", "match", "match_at"))
    assert chip["reason"]


def test_windows_without_dir_fd_still_stages_reads_and_bundles_pdf(
    sources: Path, launch: s1.Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "supports_dir_fd", set())
    raw = s1._write_pdf(sources, NAME)
    prepared = launch()
    extract = prepared.directory / "source-text" / NAME
    text = extract.read_bytes()
    read = Mock(wraps=handoff.extract_pdf_pages)
    monkeypatch.setattr(handoff, "extract_pdf_pages", read)
    handoff._PAGE_TEXT.clear()
    launch()
    read.assert_not_called()
    extract.write_bytes(b"damaged")
    handoff._PAGE_TEXT.clear()
    launch()
    read.assert_called_once_with(raw)
    assert extract.read_bytes() == text
    (chip,) = s1._published_chips(prepared.directory, s1._sources_table({NAME: _sha(raw)}), NAME)
    assert chip["hash_matches_inventory"] is True and s1.NATIVE in chip["excerpt"]
    item = driver.BundleInput("Source", sources / NAME, NAME, _sha(raw))
    request = _host_request(prepared)
    (bundle,) = _bundle_paths(item, request, prepared.directory / "bundle", sources)
    assert bundle.name == f"{NAME}.jsonl" and bundle.read_bytes() == text
    outside = extract.rename(sources.parent / "outside.jsonl")
    extract.symlink_to(outside)
    with pytest.raises(cpos_launch.LaunchRefused, match="regular file"):
        launch()
    assert outside.read_bytes() == text


def test_consistent_filename_rules_across_admission_staging_and_chips(
    sources: Path, launch: s1.Launch
) -> None:
    name = "Annual..2025.pdf"
    digests = {file: _sha(s1._write_pdf(sources, file)) for file in (name, f"sub/{name}")}
    assert chips.is_file_name(name)
    prepared = launch()
    resolved = s1._published_chips(prepared.directory, s1._sources_table(digests), *digests)
    assert [(chip["file"], chip["hash_matches_inventory"]) for chip in resolved] == [
        (file, True) for file in digests
    ]
    request = _host_request(prepared)
    for n, (file, digest) in enumerate(digests.items()):
        item = driver.BundleInput("Source", sources / file, file, digest)
        folder = prepared.directory / f"bundle-{n}"
        (bundled,) = _bundle_paths(item, request, folder, sources)
        assert bundled.read_bytes() == (prepared.directory / "source-text" / file).read_bytes()
    with pytest.raises(cpos_launch.LaunchRefused, match="inside source-text"):
        cpos_launch._put_source_text(
            prepared.directory, "source-text/../doc.pdf", b"", restore_pinned=False
        )


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot create names with a colon")
def test_unsupported_source_filename_is_refused_before_writing(
    sources: Path, launch: s1.Launch
) -> None:
    s1._write_pdf(sources, "Exhibit 99: Annual Results.pdf")
    with pytest.raises(cpos_launch.LaunchRefused, match="unsupported path character"):
        launch()
    assert not (sources.parent / "runs" / "pdf-run").exists()
