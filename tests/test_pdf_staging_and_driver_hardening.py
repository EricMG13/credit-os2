import hashlib
import json
import os
from dataclasses import replace
from functools import partial
from shutil import copytree
from unittest.mock import patch

import pytest

from deploy_vii import preparation
from deploy_workflow import credit_os_chips as chips
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos, cpos_launch, cpos_launch_host
from deploy_workflow.run_start import submissions
from tests.test_cpos_cash_bridge_record import workspace
from tests.test_pdf_text import _make_pdf, _mock_ocr, _text_stream
from tools import host_codex_driver as driver

NAME = "doc.pdf"
NATIVE = "Revenue 1,234"
OCR = "Net debt 567"
PAGE = b'{"page":1,"text":"Revenue"}\n'
_RESUME_CASES = (
    "workflow:changed workflow:incomplete staged:changed staged:incomplete staged:legacy "
    "preview:changed preview:incomplete preview:legacy"
)


class TestPdfStagingAndDriver:
    def _sha(self, raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    def _write_pdf(self, folder, name: str, text: str = NATIVE) -> bytes:
        (path := folder / name).parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw := _make_pdf([_text_stream(text), b""]))
        return raw

    def _accepted_request(self, prepared):
        return self._host_request(prepared, accept=True).answer.with_name("1.request.json")

    def _bundle_paths(self, item, request, name="bundle"):
        parts = driver._bundle_file(item, {item.path}, request.answer.parents[3] / name, request)
        return [path for path, _ in parts]

    def _host_request(self, prepared, *, accept=False) -> driver.Request:
        run = prepared.directory
        reply = "\n".join(f"## {h}" for h in cpos.HEADINGS).encode() if accept else b""

        def execute(task):
            return reply if reply and task.module_id == "CP-0" else cpos_launch_host._ask_host(task)

        with pytest.raises(cpos_launch_host.HostAnswerNeeded):
            cpos.run_handoffs(prepared.manifest, run, execute=execute, check=lambda *_: ())
        (doc,) = run.glob("requests/CP-0/*/1.request.json")
        answer = cpos_launch_host._answer_of(doc)
        return driver.Request("CP-0", 1, answer, [], [], json.loads(doc.read_bytes()))

    def _fingerprint(self, data: dict[str, object]) -> str:
        return cpos.request_fingerprint({k: data[k] for k in data.keys() - {"attempt", "feedback"}})

    @pytest.fixture
    def sources(self, tmp_path):
        return tmp_path / "pdfs"

    @pytest.fixture
    def launch(self, tmp_path, sources, monkeypatch):
        context, _ = workspace(tmp_path)
        monkeypatch.setattr(handoff, "_PAGE_TEXT", handoff._PageTextCache())
        monkeypatch.setattr(handoff, "_OCR_TRANSIENT_FAILURES", {})
        _mock_ocr(monkeypatch, OCR)
        opts = {"config": "host", "cap": None, "prior": "none", "modules": ("CP-1",)}
        return partial(cpos_launch.prepare, context, sources, out=tmp_path / "runs/pdf-run", **opts)

    @pytest.fixture
    def pdf(self, sources):
        return self._write_pdf(sources, NAME)

    @pytest.fixture
    def bundle_input(self, sources, pdf, launch):
        item = driver.BundleInput("Source", sources / NAME, NAME, self._sha(pdf))
        return (old := launch()), self._host_request(old), item

    def test_overridden_pdf_reader(self, pdf, launch) -> None:
        with patch.object(cpos_launch, "_source_pages", return_value=[NATIVE]) as read:
            launch()
        read.assert_called_once_with(NAME, pdf, is_html=False, cover_only=False)

    def test_driver_refuses_linked_workflow(self, bundle_input, pdf) -> None:
        old, request, item = bundle_input
        (path := old.manifest).symlink_to(path.rename(path.parent.parent / "outside.json"))
        (bundle,) = self._bundle_paths(item, request)
        assert (bundle.name, bundle.read_bytes()) == (NAME, pdf)

    @pytest.mark.parametrize("damage", ["changed", "deleted", "without-dir-fd"])
    def test_pdf_extract_recovery(self, pdf, launch, monkeypatch, damage) -> None:
        extract = launch.keywords["out"] / "source-text" / NAME
        dir_fd = set() if damage == "without-dir-fd" else os.supports_dir_fd
        monkeypatch.setattr(os, "supports_dir_fd", dir_fd)
        extract.parent.mkdir(parents=True)
        extract.write_bytes(PAGE)
        old = launch()
        workflow = old.manifest.read_bytes()
        original = extract.read_bytes()
        handoff._PAGE_TEXT.clear()
        with patch.object(handoff, "extract_pdf_pages") as read:
            launch()
        read.assert_not_called()
        mutate = extract.unlink if damage == "deleted" else partial(extract.write_bytes, PAGE)
        mutate()
        handoff._PAGE_TEXT.clear()
        assert launch().manifest.read_bytes() == workflow
        assert extract.read_bytes() == original != PAGE
        if damage == "without-dir-fd":
            item = driver.BundleInput("Source", launch.args[1] / NAME, NAME, self._sha(pdf))
            (bundle,) = self._bundle_paths(item, self._host_request(old))
            assert (bundle.name, bundle.read_bytes()) == (f"{NAME}.jsonl", original)
            extract.symlink_to(extract.rename(old.directory.parent / "outside.jsonl"))
            with pytest.raises(cpos_launch.LaunchRefused, match="regular file"):
                launch()
            assert (old.directory.parent / "outside.jsonl").read_bytes() == original

    @pytest.mark.parametrize("case", _RESUME_CASES.split())
    def test_resume_pdf_pins(self, pdf, launch, case) -> None:
        origin, ocr = case.split(":")
        old = launch(unpinned_pdfs=(NAME,) if ocr == "legacy" else ())
        held = old.directory
        out = held if origin == "workflow" else held.with_name("resumed")
        request = self._accepted_request(old)
        if origin == "staged":
            copytree(request.parent, out / request.parent.relative_to(held))
        if ocr != "legacy":
            pin = old.plan.source_text_pins[NAME]
            if origin == "workflow":
                (held / pin.path).unlink()
            status = (handoff._pages(NAME, pdf), True) if ocr == "incomplete" else (["New"], False)
            refuse = pytest.raises(ValueError, match="staged PDF source text changed")
            with patch.object(cpos_launch, "pages_with_status", return_value=status), refuse:
                launch(out=out, pinned_pdfs={NAME: pin.sha256} if origin == "preview" else None)
            assert origin == "workflow" or not (out / "workflow.json").exists()
            return
        resumed = launch(out=out, unpinned_pdfs=(NAME,) if origin == "preview" else ())
        load = partial(cpos._pinned_inputs, out)
        pinned = load(resumed.plan.sources), load(resumed.plan.instructions)
        inputs = submissions._module_task_inputs(resumed, "CP-0", pinned, {}, {"CP-0": set()})
        assert inputs is not None and inputs[2] == request.parent.name

    def test_missing_ocr_tools_leave_no_pin(self, pdf, launch, monkeypatch) -> None:
        monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
        workflow = launch().manifest.read_bytes()
        assert not json.loads(workflow).get("source_text_pins")
        handoff._PAGE_TEXT.clear()
        calls = _mock_ocr(monkeypatch, OCR)
        assert launch().manifest.read_bytes() == workflow
        assert OCR in handoff._pages(NAME, pdf)[1] and calls == [2]

    @pytest.mark.parametrize("changed", ["missing-pins", "changed-pins", "fingerprint", "identity"])
    @patch.object(handoff, "extract_pdf_pages", wraps=handoff.extract_pdf_pages)
    def test_pdf_pin_provenance(self, read, bundle_input, launch, changed) -> None:
        old, req, item = bundle_input
        run, pin = old.directory, old.plan.source_text_pins[NAME]
        record, parent, pin_field = dict(req.record), req.answer.parent, "source_text_pins"
        assert record[pin_field] == {NAME: pin.sha256}
        assert self._fingerprint(record) == parent.name
        saved = json.loads((identity := run / "identity.json").read_bytes())
        assert saved["source_text_pins"] == {NAME: pin.model_dump()}
        (bundle,) = self._bundle_paths(item, req, "before")
        assert bundle.read_bytes() == (run / pin.path).read_bytes()
        handoff._PAGE_TEXT.clear()
        launch()
        read.assert_not_called()
        if changed == "identity":
            identity.write_text(json.dumps({**saved, "source_text_pins": {}}), encoding="utf-8")
        elif changed == "fingerprint":
            record["instructions"] = "Different input"
        else:
            del record[pin_field]
            record.update({pin_field: {NAME: "0" * 64}} if changed == "changed-pins" else {})
            parent = parent.rename(parent.with_name(self._fingerprint(record)))
        path = parent / "1.request.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        updated = replace(req, answer=parent / "1.response.md", record=record)
        (bundle,) = self._bundle_paths(item, updated, "after")
        assert (bundle.name, bundle.read_bytes()) == (NAME, item.path.read_bytes())
        handoff._PAGE_TEXT.clear()
        with patch.object(cpos_launch, "seed_page_cache", side_effect=AssertionError):
            launch()
        read.assert_called_once_with(item.path.read_bytes())
        record[pin_field] = {NAME: pin.sha256, "extra.pdf": pin.sha256}
        path.write_text(json.dumps(record), encoding="utf-8")
        with pytest.raises(cpos_launch.LaunchRefused, match="invalid staged request"):
            cpos_launch._staged_pdf_pins(run)

    @pytest.mark.parametrize("name", ["Annual..2025.pdf", "sub/Annual..2025.pdf"])
    def test_consistent_pdf_filename_rules(self, sources, launch, name) -> None:
        digest = self._sha(self._write_pdf(sources, name))
        item = driver.BundleInput("Source", sources / name, name, digest)
        assert chips.is_file_name(name) == ("/" not in name)
        old = launch()
        run = old.directory
        (bundle,) = self._bundle_paths(item, self._host_request(old))
        assert bundle.read_bytes() == (run / "source-text" / name).read_bytes()
        with pytest.raises(cpos_launch.LaunchRefused, match="inside source-text"):
            cpos_launch._put_source_text(run, "source-text/../doc.pdf", b"", restore_pinned=False)

    @pytest.mark.skipif(os.name == "nt", reason="Windows cannot create names with a colon")
    def test_unsupported_filename_refused(self, sources, launch) -> None:
        self._write_pdf(sources, "Exhibit 99: Annual Results.pdf")
        with pytest.raises(cpos_launch.LaunchRefused, match="unsupported path character"):
            launch()
        assert not launch.keywords["out"].exists()
