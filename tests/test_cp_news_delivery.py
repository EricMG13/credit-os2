"""Tests for S2.4a: CP-NEWS Delivery Evidence Link Resolver and handoff_fields verification."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import pytest
from library_fixtures import make_run

from deploy_workflow import credit_snapshot, update_library
from deploy_workflow.credit_os import evidence, handoff_fields, source, store
from tests.test_cp_news_registration import GOLDEN_CP_NEWS_HANDOFF


def _valid_sealed_pack(*, extra_selected: list[dict] | None = None) -> dict:
    selected = [
        {
            "ai_epoch": 1,
            "ai_permitted": True,
            "display_only_url": "https://www.creditsights.com/articles/42?utm_source=mail&docid=42",
            "excerpt_epoch": 1,
            "id": "np-002",
            "item_kind": "signal_vendor_email",
            "matched_fields": ["title"],
            "published_at": "2026-11-24T09:30:00Z",
            "source_id": 10,
            "source_kind": "vendor_email",
            "source_name": "CreditSights",
            "source_url": "vendor-email://creditsightsmail.com",
            "story_id": 202,
            "summary": "TLB amend-and-extend launched.",
            "title": "Northbridge launches EUR 450m TLB amend-and-extend",
            "used_excerpt": True,
        },
        {
            "ai_epoch": 1,
            "ai_permitted": True,
            "display_only_url": "https://www.gov.uk/cma-cases/northbridge-logistics-disposal",
            "excerpt_epoch": 1,
            "id": "np-pub",
            "item_kind": "signal_public",
            "matched_fields": ["title"],
            "published_at": "2026-10-09T12:00:00Z",
            "source_id": 11,
            "source_kind": "regulator",
            "source_name": "CMA",
            "source_url": "https://www.gov.uk/cma-cases/northbridge-logistics-disposal",
            "story_id": 203,
            "summary": "Phase 1 clearance.",
            "title": "CMA clearance",
            "used_excerpt": False,
        },
        *(extra_selected or []),
    ]
    return {
        "as_of": "2026-12-01",
        "deselected_item_ids": ["np-secret-deselected"],
        "issuer_id": "nbg",
        "issuer_name": "Northbridge Holdings Ltd",
        "lookback_preset": "1Y",
        "run_local_attachments": [
            {
                "date_utc": "2026-11-20T08:00:00Z",
                "display_only_url": "https://www.creditsights.com/should-not-resolve",
                "filename": "private_note.eml",
                "id": "rl-001",
                "item_kind": "run_local_email",
                "protected_prose": "CONFIDENTIAL PRIVATE LENDER NOTE DO NOT LEAK",
                "sha256": "a" * 64,
                "subject": "Private call notes",
                "summary": "Confidential summary",
            }
        ],
        "schema": "news_pack/1",
        "selected_items": selected,
        "signal_store_id": "sig-store-1",
        "window_disclosure": "Trailing 1Y through 2026-12-01",
        "window_from": "2025-12-01",
        "window_label": "Trailing 1Y",
        "window_to": "2026-12-01",
    }


def _catalogue_row(run_dir: Path) -> dict:
    (delivery,) = (run_dir / "deliveries").iterdir()
    folder = f"runs/{run_dir.name}/deliveries/{delivery.name}"
    (report,) = delivery.glob("report.html")
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    return {
        "id": run_dir.name,
        "name": run_dir.name,
        "sector": "",
        "period": "",
        "artifacts": [
            {
                "folder": folder,
                "label": "Synthetic report",
                "state": "final",
                "available": True,
                "href": f"/files/{folder}/report.html?sha256={digest}",
            }
        ],
    }


def test_workspace_store_resolves_news_pack_evidence_and_excludes_pack_files(
    tmp_path: Path,
) -> None:
    run_dir = make_run(
        tmp_path,
        "run-cpnews",
        modules=("CP-0", "CP-1", "CP-NEWS"),
        answers={"CP-NEWS": "# CP-NEWS handoff\n\n" + GOLDEN_CP_NEWS_HANDOFF},
        supplied=(
            "A_report.pdf",
            "_news_pack.json",
            "news_pack_view.json",
            "news_pack_sealed.json",
            "inputs/news_pack_sealed.json",
            "submission/files/_news_pack.json",
        ),
    )
    inputs_dir = run_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    (inputs_dir / "news_pack_sealed.json").write_text(
        json.dumps(_valid_sealed_pack()), encoding="utf-8"
    )

    result = store.workspace_store(tmp_path, {"real": [_catalogue_row(run_dir)], "issues": []})
    assert result["issues"] == []

    ev = result["runs"]["run-cpnews"]["evidence"]
    uploaded_names = [row["name"] for row in ev["sources"] + ev["unused"] + ev["unrecorded"]]
    assert uploaded_names == ["A_report.pdf"]

    pack = ev["newsPack"]
    assert pack is not None
    assert pack["windowLabel"] == "Trailing 1Y"
    assert pack["windowFrom"] == "2025-12-01"
    assert pack["windowTo"] == "2026-12-01"
    assert pack["asOf"] == "2026-12-01"
    assert pack["lookbackPreset"] == "1Y"
    assert set(pack["links"]) == {"news_pack:np-002"}

    link = pack["links"]["news_pack:np-002"]
    assert link == {
        "citationId": "news_pack:np-002",
        "displayOnlyUrl": "https://www.creditsights.com/articles/42?docid=42",
        "badge": "Vendor login",
        "fetchEligible": False,
        "sourceName": "CreditSights",
        "title": "Northbridge launches EUR 450m TLB amend-and-extend",
        "publishedAt": "2026-11-24T09:30:00Z",
    }

    serialized = json.dumps(pack)
    assert "CONFIDENTIAL PRIVATE LENDER NOTE DO NOT LEAK" not in serialized
    assert "run_local_attachments" not in pack
    assert "deselected_item_ids" not in pack
    assert "np-secret-deselected" not in serialized
    assert "rl-001" not in serialized


def test_news_pack_evidence_absent_returns_none_without_issues(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "run-empty"
    run_dir.mkdir(parents=True)
    issues: list[str] = []
    assert store.news_pack_evidence(run_dir, issues) is None
    assert issues == []


@pytest.mark.parametrize(
    ("citation", "recognised"),
    [("news_pack:np-002", True), ("news_pack:np-999", False)],
)
def test_published_cp_news_basis_recognition(
    tmp_path: Path, citation: str, recognised: bool
) -> None:
    handoff = "# CP-NEWS handoff\n\n" + GOLDEN_CP_NEWS_HANDOFF.replace(
        "Basis: news_pack:np-002.", f"Basis: {citation}."
    )
    run_dir = make_run(
        tmp_path,
        "run-cpnews",
        as_of="2026-12-01",
        modules=("CP-0", "CP-1", "CP-NEWS"),
        answers={"CP-NEWS": handoff},
    )
    inputs_dir = run_dir / "inputs"
    inputs_dir.mkdir(exist_ok=True)
    (inputs_dir / "news_pack_sealed.json").write_text(
        json.dumps(_valid_sealed_pack()), encoding="utf-8"
    )

    update_library.update_library(tmp_path, write_legacy_data_js=True)
    script = (tmp_path / "library" / "data.js").read_text(encoding="utf-8")
    snapshot = json.loads(script.removeprefix("window.CREDIT_OS_DATA=").strip().removesuffix(";"))
    workspace = snapshot["workspace"]
    (output_id,) = [
        key for key, output in workspace["outputs"].items() if output["module"] == "CP-NEWS"
    ]
    line = next(
        number
        for number, text in enumerate(handoff.splitlines(), 1)
        if text.startswith("- Lead: Management launched an amend-and-extend")
    )

    assert "news_pack:np-002" in workspace["runs"]["run-cpnews"]["evidence"]["newsPack"]["links"]
    labels = {c["label"] for c in snapshot["chips"].get(f"{output_id}:{line}", [])}
    assert ("Basis item not recognised" in labels) == (not recognised)


def test_news_pack_evidence_rejects_unapproved_schemes_hosts_and_kinds(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "run-reject"
    (run_dir / "inputs").mkdir(parents=True)
    bad_items = [
        {
            "id": "np-js",
            "item_kind": "signal_vendor_email",
            "source_kind": "vendor_email",
            "display_only_url": "javascript:alert(1)",
        },
        {
            "id": "np-http",
            "item_kind": "signal_vendor_email",
            "source_kind": "vendor_email",
            "display_only_url": "http://www.creditsights.com/articles/1",
        },
        {
            "id": "np-evil",
            "item_kind": "signal_vendor_email",
            "source_kind": "vendor_email",
            "display_only_url": "https://evil.example/x",
        },
        {
            "id": "np-mkt",
            "item_kind": "signal_vendor_email",
            "source_kind": "market",
            "display_only_url": "https://www.creditsights.com/articles/2",
        },
        {
            "id": "np-local",
            "item_kind": "run_local_email",
            "source_kind": "run_local_email",
            "display_only_url": "https://www.creditsights.com/articles/3",
        },
        {
            "id": "np-news",
            "item_kind": "signal_public",
            "source_kind": "news",
            "display_only_url": "https://www.creditsights.com/articles/4",
        },
        {
            "id": "np-safelink",
            "item_kind": "signal_vendor_email",
            "source_kind": "vendor_email",
            "source_name": "Moody's",
            "title": "Moody's action",
            "published_at": "2026-11-28T10:00:00Z",
            "display_only_url": (
                "https://eur01.safelinks.protection.outlook.com/"
                "?url=https%3A%2F%2Fwww.moodys.com%2Fresearch%2F99%3Futm%3D1%26docid%3D99"
            ),
        },
    ]
    pack = _valid_sealed_pack(extra_selected=bad_items)
    (run_dir / "inputs" / "news_pack_sealed.json").write_text(json.dumps(pack), encoding="utf-8")

    issues: list[str] = []
    parsed = evidence.news_pack_evidence(run_dir, issues)
    assert issues == []
    assert parsed is not None
    assert set(parsed["links"]) == {"news_pack:np-002", "news_pack:np-safelink"}
    assert (
        parsed["links"]["news_pack:np-safelink"]["displayOnlyUrl"]
        == "https://www.moodys.com/research/99?docid=99"
    )
    raw_dump = json.dumps(parsed)
    assert "javascript:" not in raw_dump
    assert "evil.example" not in raw_dump
    assert "http://" not in raw_dump


def test_news_pack_evidence_fails_closed_on_symlinks_corrupt_and_oversize(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "news_pack_sealed.json").write_text(
        json.dumps(_valid_sealed_pack()), encoding="utf-8"
    )

    # 1. Symlinked inputs directory
    run_sym_dir = tmp_path / "runs" / "run-sym-dir"
    run_sym_dir.mkdir(parents=True)
    os.symlink(outside, run_sym_dir / "inputs", target_is_directory=True)
    issues_dir: list[str] = []
    assert evidence.news_pack_evidence(run_sym_dir, issues_dir) is None
    assert len(issues_dir) == 1
    assert "inputs" in issues_dir[0]

    # 2. Symlinked news_pack_sealed.json file
    run_sym_file = tmp_path / "runs" / "run-sym-file"
    (run_sym_file / "inputs").mkdir(parents=True)
    os.symlink(outside / "news_pack_sealed.json", run_sym_file / "inputs" / "news_pack_sealed.json")
    issues_file: list[str] = []
    assert evidence.news_pack_evidence(run_sym_file, issues_file) is None
    assert len(issues_file) == 1
    assert "news_pack_sealed.json" in issues_file[0]

    # 3. Corrupt JSON
    run_bad_json = tmp_path / "runs" / "run-bad-json"
    (run_bad_json / "inputs").mkdir(parents=True)
    (run_bad_json / "inputs" / "news_pack_sealed.json").write_text("{not json", encoding="utf-8")
    issues_json: list[str] = []
    assert evidence.news_pack_evidence(run_bad_json, issues_json) is None
    assert len(issues_json) == 1

    # 4. Wrong schema
    run_bad_schema = tmp_path / "runs" / "run-bad-schema"
    (run_bad_schema / "inputs").mkdir(parents=True)
    bad_schema = _valid_sealed_pack()
    bad_schema["schema"] = "news_pack/0"
    (run_bad_schema / "inputs" / "news_pack_sealed.json").write_text(
        json.dumps(bad_schema), encoding="utf-8"
    )
    issues_schema: list[str] = []
    assert evidence.news_pack_evidence(run_bad_schema, issues_schema) is None
    assert len(issues_schema) == 1

    # 5. Oversize (> 10 MiB)
    run_big = tmp_path / "runs" / "run-big"
    (run_big / "inputs").mkdir(parents=True)
    with (run_big / "inputs" / "news_pack_sealed.json").open("wb") as handle:
        handle.truncate(10 * 1024 * 1024 + 1)
    issues_big: list[str] = []
    assert evidence.news_pack_evidence(run_big, issues_big) is None
    assert len(issues_big) == 1


def test_news_pack_evidence_fails_closed_on_symlink_run_dir_dirfile_and_dangling(
    tmp_path: Path,
) -> None:
    outside_run = tmp_path / "outside-run"
    (outside_run / "inputs").mkdir(parents=True)
    (outside_run / "inputs" / "news_pack_sealed.json").write_text(
        json.dumps(_valid_sealed_pack()), encoding="utf-8"
    )
    sym_run = tmp_path / "runs" / "run-sym-root"
    sym_run.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(outside_run, sym_run, target_is_directory=True)
    issues_sym_root: list[str] = []
    assert evidence.news_pack_evidence(sym_run, issues_sym_root) is None
    assert len(issues_sym_root) == 1

    # Directory or dangling symlink at news_pack_sealed.json
    run_dirfile = tmp_path / "runs" / "run-dirfile"
    (run_dirfile / "inputs" / "news_pack_sealed.json").mkdir(parents=True)
    issues_dirfile: list[str] = []
    assert evidence.news_pack_evidence(run_dirfile, issues_dirfile) is None
    assert len(issues_dirfile) == 1

    run_dangle = tmp_path / "runs" / "run-dangle"
    (run_dangle / "inputs").mkdir(parents=True)
    os.symlink(outside_run / "missing.json", run_dangle / "inputs" / "news_pack_sealed.json")
    issues_dangle: list[str] = []
    assert evidence.news_pack_evidence(run_dangle, issues_dangle) is None
    assert len(issues_dangle) == 1


def test_news_pack_evidence_prevents_inputs_dir_toctou_swap(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    (outside / "inputs").mkdir(parents=True)
    (outside / "inputs" / "news_pack_sealed.json").write_text(
        json.dumps(_valid_sealed_pack()), encoding="utf-8"
    )
    run_toctou = tmp_path / "runs" / "run-toctou"
    (run_toctou / "inputs").mkdir(parents=True)

    orig_leaves = evidence.leaves_run

    def swap_inputs(folder: Path, rdir: Path) -> bool:
        res = orig_leaves(folder, rdir)
        if folder == run_toctou / "inputs" and not res:
            folder.rmdir()
            os.symlink(outside / "inputs", folder, target_is_directory=True)
        return res

    evidence.leaves_run = swap_inputs
    try:
        issues: list[str] = []
        assert evidence.news_pack_evidence(run_toctou, issues) is None
        assert len(issues) == 1
    finally:
        evidence.leaves_run = orig_leaves


def test_news_pack_evidence_rejects_dup_json_keys_bad_ids_dups_and_deselected(
    tmp_path: Path,
) -> None:
    # 1. Duplicate JSON keys
    run_dup_json = tmp_path / "runs" / "run-dup-json"
    (run_dup_json / "inputs").mkdir(parents=True)
    dup_json = (
        '{"schema":"evil/0","schema":"news_pack/1","window_label":"Trailing 1Y",'
        '"selected_items":[{"id":"np-002","item_kind":"signal_vendor_email",'
        '"source_kind":"vendor_email","display_only_url":"https://www.creditsights.com/a"}]}'
    )
    (run_dup_json / "inputs" / "news_pack_sealed.json").write_text(dup_json, encoding="utf-8")
    issues_dup_json: list[str] = []
    assert evidence.news_pack_evidence(run_dup_json, issues_dup_json) is None
    assert len(issues_dup_json) == 1

    # 2. Bad item IDs
    for idx, bad_id in enumerate(
        (
            "NEWS_PACK:np-upper",
            "../../etc/passwd",
            "np-ctrl\n\x00",
            "np-space https://evil.example",
            "-",
            "..",
            " np-002 ",
            "np..bad",
        )
    ):
        run_bad = tmp_path / "runs" / f"run-bad-id-{idx}"
        (run_bad / "inputs").mkdir(parents=True)
        pack = _valid_sealed_pack(
            extra_selected=[
                {
                    "id": bad_id,
                    "item_kind": "signal_vendor_email",
                    "source_kind": "vendor_email",
                    "display_only_url": "https://www.creditsights.com/a",
                }
            ]
        )
        (run_bad / "inputs" / "news_pack_sealed.json").write_text(
            json.dumps(pack), encoding="utf-8"
        )
        issues_bad: list[str] = []
        assert evidence.news_pack_evidence(run_bad, issues_bad) is None, bad_id
        assert len(issues_bad) == 1

    # 3. Duplicate citation IDs across selected_items
    run_dup_id = tmp_path / "runs" / "run-dup-id"
    (run_dup_id / "inputs").mkdir(parents=True)
    dup_pack = _valid_sealed_pack(
        extra_selected=[
            {
                "id": "np-002",
                "item_kind": "signal_vendor_email",
                "source_kind": "vendor_email",
                "display_only_url": "https://www.moodys.com/other",
            }
        ]
    )
    (run_dup_id / "inputs" / "news_pack_sealed.json").write_text(
        json.dumps(dup_pack), encoding="utf-8"
    )
    issues_dup_id: list[str] = []
    assert evidence.news_pack_evidence(run_dup_id, issues_dup_id) is None
    assert len(issues_dup_id) == 1

    # 4. Overlap with deselected_item_ids
    run_desel = tmp_path / "runs" / "run-desel"
    (run_desel / "inputs").mkdir(parents=True)
    desel_pack = _valid_sealed_pack()
    desel_pack["deselected_item_ids"] = ["np-002"]
    (run_desel / "inputs" / "news_pack_sealed.json").write_text(
        json.dumps(desel_pack), encoding="utf-8"
    )
    issues_desel: list[str] = []
    assert evidence.news_pack_evidence(run_desel, issues_desel) is None
    assert len(issues_desel) == 1


def test_credit_snapshot_contains_reference_parity_for_cp_news() -> None:
    for ref in (
        "See news_pack:np-002 for details.",
        "ref_news_pack:np-002",
        "news_pack:",
        "news_pack: np-002",
        "Corroborated by web-4b753bc16daf.",
        "web-4b753b",
        "See url_www.evil.example/x",
        "app.creditsights.com/articles/42",
        "app.creditsights.com:443/articles/42",
        "app.creditsights.com:443",
        "app.creditsights.com",
        "1-s3://bucket",
        ".https://evil.com",
        "ny.matrix.ms.com/articles/42",
        "ny.matrix.ms.com",
        "levfininsights.com",
        "marquee.gs.com",
        "eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fwww.creditsights.com%2Fa",
        "javascript:alert(1)",
        "vbscript:msgbox(1)",
        "data:text/html,<script>alert(1)</script>",
        "mailto:desk@creditsights.com",
        "blob:foo",
    ):
        assert credit_snapshot.contains_reference(ref) is True, ref
    for clean in (
        "Web-based refinancing analysis stays clean.",
        "Chart data: debt maturities",
        "1a://foo",
    ):
        assert credit_snapshot.contains_reference(clean) is False, clean


def test_credit_snapshot_contains_reference_linear_on_adversarial_inputs() -> None:
    for payload in (
        "a-" * 10000 + "!",
        "a." * 10000 + "!",
        "1a-" * 10000 + "!",
    ):
        t0 = time.perf_counter()
        assert credit_snapshot.contains_reference(payload) is False
        assert time.perf_counter() - t0 < 0.5


def test_handoff_fields_parses_golden_cp_news_and_stated_gap_variant() -> None:
    sections = source.sections_of(GOLDEN_CP_NEWS_HANDOFF)
    rf = handoff_fields.reader_fields(sections)
    assert rf["issue"] is None
    assert len(rf["events"]) == 1
    assert rf["events"][0]["lane"] == "Issuer news catalysts"
    assert rf["events"][0]["gap"] is None
    assert isinstance(rf["events"][0]["table"], int)

    rep = handoff_fields.report_fields(sections, rf["summary"])
    by_heading = {s["heading"]: p for s, p in zip(sections, rep["placement"], strict=True)}
    assert by_heading["Sources"] == "audit"
    assert by_heading["Gaps"] == "limits"
    assert by_heading["Calculations"] == "calculations"
    assert by_heading["Next module"] == "audit"
    assert by_heading["Events: Issuer news catalysts"] == "reference"

    # Stated-gap zero-catalyst variant
    stated_gap_md = (
        "## Findings\n\n"
        "### Events: Issuer news catalysts\n\n"
        "| Event date | Date precision | Published | Event | Status | Source | Credit relevance |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Not supplied: no dated catalysts | Not supplied: no dated catalysts | "
        "Not supplied: no dated catalysts | Not supplied: no dated catalysts | "
        "Not supplied: no dated catalysts | Not supplied: no dated catalysts | "
        "Not supplied: no dated catalysts |\n"
    )
    gap_sections = source.sections_of(stated_gap_md)
    gap_rf = handoff_fields.reader_fields(gap_sections)
    assert gap_rf["issue"] is None
    assert gap_rf["events"] == [
        {
            "lane": "Issuer news catalysts",
            "table": gap_rf["events"][0]["table"],
            "gap": "no dated catalysts",
        }
    ]
