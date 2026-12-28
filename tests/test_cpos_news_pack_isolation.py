"""Tests for S2.1b CP-OS News Pack isolation, news_pack_view.json wiring, and revocation."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from inbox_fixtures import CONTEXT
from test_cp8_comparison import ALL_DIMENSIONS
from test_cp8_comparison import answer as cp8_answer
from test_cpos_signal_history_and_comparison import _make_bundle
from test_run_start_news_pack import AS_OF, ENT, P_IN, PORTAL, VE, _eml, _seed

from deploy_vii import registry as _reg
from deploy_vii.contracts import Run
from deploy_workflow import markdown_delivery
from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.intel import news_pack as np
from deploy_workflow.owners import cpos, cpos_launch

_MD = (
    b"## Request\nNorthbridge Holdings Ltd.\n\n"
    b"## Sources\n| N | D |\n|---|---|\n| A | 2026-12-01 |\n\n"
    b"## Findings\nB.\n\n## Calculations\nNone.\n\n"
    b"## Gaps\nNone.\n\n## Next module\nGo.\n"
)


def _ctx_json() -> str:
    ctx = json.loads(json.dumps(CONTEXT))
    ctx["run"]["pathway"] = "credit_snapshot"
    ctx["run"]["case_kind"] = "public"
    ctx["run"]["as_of"] = "2026-12-01"
    ctx["run"]["cutoff"] = "2026-12-01"
    ctx["identity"]["issuer_id"] = ENT.issuer_id
    ctx["identity"]["issuer_name"] = ENT.canonical_name
    return json.dumps(ctx)


def _seed_matrix(root: Path) -> tuple[dict[str, int], str]:
    rows = [
        f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}|NBH cut|Vendor 4.85x|{PORTAL}",
        f"vd|{VE}|vendor-email://moodys.com|approved|1|1|{P_IN}|NBH drop|Drop body|{PORTAL}",
        f"n1|news|https://ft.com/rss|approved|1|1|{P_IN}|NBH RSS|Open summary|",
        f"f1|filing|https://sec.gov/1|approved|0|1|{P_IN}|NBH 8-K|Ignored|",
    ]
    return _seed(root, rows)


def _make_sealed(sig_root: Path) -> tuple[dict[str, int], str, bytes, dict[str, str]]:
    ids, sid = _seed_matrix(sig_root)
    pv = np.preview_news_pack(sig_root, ENT, AS_OF)
    by_title = {it.title: it.id for it in pv.items}
    loc = np.parse_run_local_email(
        _eml(body="Project Falcon bilateral amendment draft"), filename="f.eml"
    )
    sealed = np.build_sealed_news_pack(
        pv, deselected_item_ids=[by_title["NBH drop"]], run_local_attachments=[loc]
    )
    return ids, sid, sealed, by_title


def _prepare_with_pack(tmp_path: Path, sig_root: Path, sealed: bytes) -> cpos_launch.Prepared:
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    (src / "annual.txt").write_bytes(b"Annual report revenue 100.")
    (src / "_news_pack.json").write_bytes(sealed)
    ctx = tmp_path / "context.json"
    ctx.write_text(_ctx_json(), encoding="utf-8")
    return cpos_launch.prepare(
        ctx, src, tmp_path / "run_out", config="sol-medium", cap="30", signal_root=sig_root
    )


def test_cpos_launch_pins_sealed_pack_and_blocks_reserved_or_empty(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _, _, sealed, _ = _make_sealed(sig_root)
    prepared = _prepare_with_pack(tmp_path, sig_root, sealed)
    pinned_path = prepared.directory / "inputs" / "news_pack_sealed.json"
    assert pinned_path.is_file() and pinned_path.read_bytes() == sealed
    assert (
        prepared.plan.sources["news_pack_sealed.json"].sha256 == hashlib.sha256(sealed).hexdigest()
    )

    reading = cpos_launch.read_documents(tmp_path / "src")
    assert all("news_pack" not in d["source"] for d in reading.documents)
    assert "_news_pack.json" not in reading.ignored

    # Only _news_pack.json (no readable issuer document) is refused
    only_pack = tmp_path / "only_pack"
    only_pack.mkdir()
    (only_pack / "_news_pack.json").write_bytes(sealed)
    with pytest.raises(cpos_launch.LaunchRefused, match="no readable issuer file"):
        cpos_launch.read_documents(only_pack)

    # Reserved user-named files or symlinks are refused
    for bad in ("news_pack_sealed.json", "news_pack_view.json", "sub/_news_pack.json"):
        bad_dir = tmp_path / bad.replace("/", "_")
        bad_dir.mkdir(parents=True)
        (bad_dir / "annual.txt").write_bytes(b"Annual.")
        target = bad_dir / bad
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"{}")
        with pytest.raises(cpos_launch.LaunchRefused, match="reserved"):
            cpos_launch.read_documents(bad_dir)


def test_cp0_cpdr_never_receive_news_pack_on_fresh_or_resume(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _, _, sealed, _ = _make_sealed(sig_root)
    prepared = _prepare_with_pack(tmp_path, sig_root, sealed)
    # Build a synthetic-mode manifest with the same pinned sources (incl. news_pack_sealed.json)
    plan_obj = json.loads(prepared.manifest.read_text(encoding="utf-8"))
    plan_obj["execution"] = "synthetic"
    plan_obj["provider_cap_usd"] = "0"
    plan_obj["max_attempts"] = 1
    plan_obj["publish_forecast"] = False
    plan_obj["layout"] = {
        "blocks": ["key-findings"],
        "routes": [
            {
                "module_id": "CP-0",
                "heading": "Findings",
                "kind": "prose",
                "block_id": "key-findings",
            }
        ],
        "scope": "Test scope.",
    }
    synth_manifest = prepared.directory / "synth.workflow.json"
    synth_manifest.write_text(json.dumps(plan_obj), encoding="utf-8")

    seen_sources: dict[str, set[str]] = {}

    def fake_exec(task: cpos.HandoffTask) -> bytes:
        seen_sources[task.module_id] = set(task.sources)
        return _MD

    out_dir = tmp_path / "exec_run"
    cpos.run_handoffs(
        synth_manifest,
        out_dir,
        execute=fake_exec,
        check=lambda _t, _r: (),
        signal_root=sig_root,
    )
    assert "CP-0" in seen_sources and "CP-DR" in seen_sources and "CP-NEWS" in seen_sources
    for mod, srcs in seen_sources.items():
        if mod == "CP-NEWS":
            assert "news_pack_view.json" in srcs
            assert not (srcs & (np.NEWS_PACK_RESERVED_NAMES - {"news_pack_view.json"}))
        else:
            assert not (srcs & np.NEWS_PACK_RESERVED_NAMES)
    assert (out_dir / "inputs" / "news_pack_sealed.json").read_bytes() == sealed
    view_path = out_dir / "inputs" / "news_pack_view.json"
    assert view_path.exists()
    assert b"display_only_url" not in view_path.read_bytes()


def _cpnews_manifest(tmp_path: Path, sealed: bytes) -> Path:
    base = tmp_path / "cpnews_in"
    base.mkdir(exist_ok=True)
    (base / "i.md").write_bytes(b"Do.\n<!-- METHOD_MARK -->\nRules.")
    (base / "annual.txt").write_bytes(b"Annual.")
    (base / "inputs").mkdir(exist_ok=True)
    (base / "inputs" / "news_pack_sealed.json").write_bytes(sealed)
    ih = hashlib.sha256((base / "i.md").read_bytes()).hexdigest()
    ah = hashlib.sha256(b"Annual.").hexdigest()
    sh = hashlib.sha256(sealed).hexdigest()
    obj = {
        "execution": "synthetic",
        "run": {
            "run_id": "r1",
            "issuer_id": ENT.issuer_id,
            "issuer_name": ENT.canonical_name,
            "as_of": "2026-12-01",
            "case_kind": "public",
            "pathway": "credit_snapshot",
            "requested_modules": ["CP-0", "CP-NEWS"],
        },
        "instructions": {
            "CP-0": {"path": "i.md", "sha256": ih},
            "CP-NEWS": {"path": "i.md", "sha256": ih},
        },
        "sources": {
            "annual.txt": {"path": "annual.txt", "sha256": ah},
            "news_pack_sealed.json": {"path": "inputs/news_pack_sealed.json", "sha256": sh},
        },
        "layout": {
            "blocks": ["key-findings"],
            "routes": [
                {
                    "module_id": "CP-0",
                    "heading": "Findings",
                    "kind": "prose",
                    "block_id": "key-findings",
                }
            ],
            "scope": "Test scope.",
        },
        "provider_cap_usd": "0",
        "max_attempts": 1,
    }
    mf = base / "workflow.json"
    mf.write_text(json.dumps(obj), encoding="utf-8")
    return mf


def _patch_cpnews_plan(monkeypatch: pytest.MonkeyPatch, *, news_first: bool = False) -> None:
    orig_plan = _reg.plan
    orig_deps = _reg.dependencies
    orig_mods = _reg.modules

    def p_fn(mods: Any, **kw: Any) -> tuple[str, ...]:
        if tuple(mods) == ("CP-0", "CP-NEWS"):
            return ("CP-NEWS", "CP-0") if news_first else ("CP-0", "CP-NEWS")
        return orig_plan(mods, **kw)

    def d_fn(mods: Any) -> dict[str, set[str]]:
        if set(mods) == {"CP-0", "CP-NEWS"}:
            return {"CP-0": {"CP-NEWS"} if news_first else set(), "CP-NEWS": set()}
        return orig_deps(mods)

    cpnews_desc = _reg.Responsibility(
        module_id="CP-NEWS",
        title="Issuer news",
        aliases=("news",),
        required=(),
        optional=(),
        purpose="Synthesize admitted news.",
        table_ids=(),
    )

    def m_fn() -> tuple[_reg.Responsibility, ...]:
        return (*orig_mods(), cpnews_desc)

    monkeypatch.setattr(cpos, "plan", p_fn)
    monkeypatch.setattr(cpos, "dependencies", d_fn)
    monkeypatch.setattr(markdown_delivery, "modules", m_fn)


def test_cpnews_view_wiring_store_matrix_and_resume_rebuilds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_cpnews_plan(monkeypatch)
    sig_a = tmp_path / "storeA"
    ids, sid_a, sealed, by_title = _make_sealed(sig_a)
    mf = _cpnews_manifest(tmp_path, sealed)

    # 1. Fresh dispatch builds news_pack_view.json, isolates CP-0, seeds 1.signal_authority.json
    seen: dict[str, dict[str, bytes]] = {}
    calls: list[str] = []

    def exec_fn(task: cpos.HandoffTask) -> bytes:

        if task.module_id == "CP-NEWS":
            assert task.admitted_signal.signal_store_id == (
                sid_a if task.admitted_signal.items else None
            )
        calls.append(task.module_id)
        seen[task.module_id] = dict(task.sources)
        return _MD

    out_dir = tmp_path / "run_a"
    receipt_p = cpos.run_handoffs(
        mf, out_dir, execute=exec_fn, check=lambda _t, _r: (), signal_root=sig_a
    )
    assert set(seen["CP-0"]) == {"annual.txt"}
    assert set(seen["CP-NEWS"]) == {"annual.txt", "news_pack_view.json"}
    assert (out_dir / "inputs" / "news_pack_sealed.json").read_bytes() == sealed
    view_b = (out_dir / "inputs" / "news_pack_view.json").read_bytes()
    assert seen["CP-NEWS"]["news_pack_view.json"] == view_b
    assert PORTAL.encode() not in view_b and by_title["NBH drop"].encode() not in view_b
    view_obj = json.loads(view_b.decode("utf-8"))
    assert {it["title"] for it in view_obj["items"]} == {
        "NBH cut",
        "NBH RSS",
        "NBH 8-K",
        "NBH Update",
    }

    (fp_news,) = (out_dir / "requests" / "CP-NEWS").iterdir()
    sig_auth = json.loads((fp_news / "1.signal_authority.json").read_text(encoding="utf-8"))
    assert sig_auth["signal_store_id"] == sid_a and len(sig_auth["items"]) == 3
    deliv = json.loads(receipt_p.read_text(encoding="utf-8"))
    assert deliv["signal_authority"]["signal_store_id"] == sid_a

    # 2. Excerpt revocation -> resume rebuilds news_pack_view.json (summary==""), keeps CP-0 reused
    with closing(sqlite3.connect(sig_a / "signal" / "signal.db")) as db, db:
        db.execute(
            "UPDATE sources SET shared_excerpt_permitted=0, excerpt_epoch=2 WHERE id=?",
            (ids["v1"],),
        )
    calls.clear()
    shutil.rmtree(out_dir / "deliveries")
    for f in out_dir.glob("completed-*.json"):
        f.unlink()
    cpos.run_handoffs(mf, out_dir, execute=exec_fn, check=lambda _t, _r: (), signal_root=sig_a)
    assert calls == ["CP-NEWS"]
    v_ex = json.loads((out_dir / "inputs" / "news_pack_view.json").read_text(encoding="utf-8"))
    assert v_ex["redacted_excerpt_counts"] == {"vendor_excerpt_disabled": 1}
    assert next(i for i in v_ex["items"] if i["title"] == "NBH cut")["summary"] == ""
    assert (out_dir / "inputs" / "news_pack_sealed.json").read_bytes() == sealed

    # 3. AI disabled on vendor -> fresh dispatch strips vendor item
    with closing(sqlite3.connect(sig_a / "signal" / "signal.db")) as db, db:
        db.execute("UPDATE sources SET ai_permitted=0, ai_epoch=2 WHERE id=?", (ids["v1"],))
    out_ai = tmp_path / "run_ai0"
    cpos.run_handoffs(mf, out_ai, execute=exec_fn, check=lambda _t, _r: (), signal_root=sig_a)
    v_ai = json.loads((out_ai / "inputs" / "news_pack_view.json").read_text(encoding="utf-8"))
    assert v_ai["omitted_counts"] == {"vendor_ai_disabled": 1}
    assert "NBH cut" not in {i["title"] for i in v_ai["items"]}

    # 4. Replacement storeB (colliding id=1) & missing signal.db retain ONLY run_local_email
    _seed(
        tmp_path / "storeB",
        [f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}|NBH cut|V|{PORTAL}"],
    )
    for sub, exp_omitted in (
        ("storeB", {"vendor_store_mismatch": 1, "signal_store_mismatch": 2}),
        ("missing_db", {"vendor_db_unavailable": 1, "signal_db_unavailable": 2}),
    ):
        out_sub = tmp_path / f"run_{sub}"
        cpos.run_handoffs(
            mf, out_sub, execute=exec_fn, check=lambda _t, _r: (), signal_root=tmp_path / sub
        )
        v_sub = json.loads((out_sub / "inputs" / "news_pack_view.json").read_text(encoding="utf-8"))
        assert v_sub["omitted_counts"] == exp_omitted
        assert [i["title"] for i in v_sub["items"]] == ["NBH Update"]


def test_cpnews_mid_run_proceed_revocation_and_comparison_sanitization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_cpnews_plan(monkeypatch)
    sig_root = tmp_path / "sig"
    ids, _, sealed, _ = _make_sealed(sig_root)
    mf = _cpnews_manifest(tmp_path, sealed)

    def revoke_on_proceed(task: cpos.HandoffTask) -> bytes:
        if task.module_id == "CP-NEWS":
            with closing(sqlite3.connect(sig_root / "signal" / "signal.db")) as db, db:
                db.execute("UPDATE sources SET ai_permitted=0, ai_epoch=2 WHERE id=?", (ids["v1"],))
            task.proceed()
        return _MD

    out_rev = tmp_path / "run_rev"
    with pytest.raises(cpos.SignalAuthorityRevoked):
        cpos.run_handoffs(
            mf, out_rev, execute=revoke_on_proceed, check=lambda _t, _r: (), signal_root=sig_root
        )
    assert list(out_rev.glob("requests/CP-0/*/1.response.md"))
    assert not list(out_rev.glob("requests/CP-NEWS/*/1.response.md"))
    assert (out_rev / "inputs" / "news_pack_sealed.json").read_bytes() == sealed
    assert not (out_rev / "inputs" / "news_pack_view.json").exists()

    # Comparison sanitization excludes all news pack files, raw .eml, and display_only_url
    dirty = {
        "CP-0.md": b"# Clean",
        "_news_pack.json": sealed,
        "news_pack_sealed.json": sealed,
        "inputs/news_pack_view.json": b'{"schema":"news_pack_model_view/1","items":[]}',
        "private.eml": b"From: a@b.com\r\n\r\nSecret",
        "local.json": b'{"item_kind":"run_local_email","subject":"Private"}',
        "meta.json": json.dumps({"ok": 1, "display_only_url": PORTAL}).encode(),
    }
    cleaned = cpos._sanitize_comparison_files(dirty)
    assert set(cleaned) == {"CP-0.md", "meta.json"}
    assert PORTAL.encode() not in cleaned["meta.json"]


@pytest.mark.parametrize("module", ["CP-0", "CP-NEWS"])
def test_module_sources_exclude_unverified_artifacts(module: str) -> None:
    given = {
        "annual.txt": b"Annual.",
        "inputs/_NEWS_PACK.JSON/annual.txt": b"Private pack content.",
        "news_pack_sealed.json": b"Sealed.",
        "news_pack_view.json": b"Unverified view.",
    }
    assert np.module_sources(given, module) == {"annual.txt": b"Annual."}
    assert np.module_sources(given, module, news_pack_view=b"Verified.") == (
        {"annual.txt": b"Annual.", "news_pack_view.json": b"Verified."}
        if module == "CP-NEWS"
        else {"annual.txt": b"Annual."}
    )


def test_cpnews_ignores_unpinned_pack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_cpnews_plan(monkeypatch)
    sig_root = tmp_path / "sig"
    _, _, sealed, _ = _make_sealed(sig_root)
    manifest = _cpnews_manifest(tmp_path, sealed)
    data = json.loads(manifest.read_bytes())
    del data["sources"]["news_pack_sealed.json"]
    manifest.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "out"
    (out / "inputs").mkdir(parents=True)
    (out / "inputs" / "news_pack_sealed.json").write_bytes(sealed)

    def execute(task: cpos.HandoffTask) -> bytes:
        assert set(task.sources) == {"annual.txt"}
        return _MD

    cpos.run_handoffs(manifest, out, execute=execute, check=lambda _t, _r: (), signal_root=sig_root)
    assert not (out / "inputs" / "news_pack_view.json").exists()


@pytest.mark.parametrize("changed", ["issuer", "date"])
def test_prepare_refuses_pack_mismatched_to_run(tmp_path: Path, changed: str) -> None:
    pv = np.preview_news_pack(None, ENT, AS_OF)
    sealed = json.loads(np.build_sealed_news_pack(pv))
    if changed == "issuer":
        sealed.update(issuer_id="another", issuer_name="Another Issuer")
    else:
        sealed["as_of"] = "2026-12-02"
    with pytest.raises(cpos_launch.LaunchRefused, match="news pack"):
        _prepare_with_pack(tmp_path, tmp_path / "signal_root", json.dumps(sealed).encode())


def test_prepare_refuses_foreign_pack_with_run_issuer_alias(tmp_path: Path) -> None:
    foreign = np.IssuerEntity("other-issuer", "Other Issuer", aliases=(ENT.canonical_name,))
    sealed = np.build_sealed_news_pack(np.preview_news_pack(None, foreign, AS_OF))
    with pytest.raises(cpos_launch.LaunchRefused, match="different issuer"):
        _prepare_with_pack(tmp_path, tmp_path / "signal_root", sealed)


def test_launch_rejects_punctuation_collision() -> None:
    entity = np.IssuerEntity("a-b", "Alpha Bank")
    sealed = np.build_sealed_news_pack(np.preview_news_pack(None, entity, AS_OF))
    run = Run(
        run_id="r1", issuer_id="A-B", issuer_name="Alpha Bank", as_of=AS_OF, case_kind="public"
    )
    cpos_launch._validate_news_pack_for_run(sealed, run)
    other = Run(
        run_id="r2", issuer_id="ab", issuer_name="Arc Brokerage", as_of=AS_OF, case_kind="public"
    )
    with pytest.raises(cpos_launch.LaunchRefused, match="different issuer"):
        cpos_launch._validate_news_pack_for_run(sealed, other)


@pytest.mark.parametrize("same_inode", [False, True])
def test_read_documents_refuses_pack_symlink_alias(tmp_path: Path, same_inode: bool) -> None:
    import os

    canonical = tmp_path / "_news_pack.json"
    canonical.write_bytes(np.build_sealed_news_pack(np.preview_news_pack(None, ENT, AS_OF)))
    target = canonical
    if same_inode:
        target = tmp_path / "ordinary.txt"
        os.link(canonical, target)
    (tmp_path / "alias.txt").symlink_to(target)
    with pytest.raises(cpos_launch.LaunchRefused, match="reserved"):
        cpos_launch.read_documents(tmp_path)


def test_failed_sector_rv_requires_issuer_documents() -> None:
    from deploy_workflow import sector_rv_refresh as srv

    spec = cpos.HandoffInput(path="inputs/example", sha256="0" * 64)
    pinned = {"sector_rv.xlsx": spec, "news_pack_sealed.json": spec}
    covers = {"sector_rv.xlsx": ("sector_rv.xlsx", (), False)}
    check = srv.SectorRvCheck(workbooks=(srv.RefreshReceipt("failed", "sector_rv.xlsx", "0" * 64),))
    with pytest.raises(cpos_launch.LaunchRefused, match="no other issuer source"):
        cpos_launch._apply_sector_rv(pinned, covers, check)


def test_comparison_sanitizes_nested_and_unreadable_json() -> None:
    for name, raw in {
        "unreadable.JSON": b"unreadable",
        "duplicate.json": b'{"outer":{"item_kind":"run_local_email"},"outer":{}}',
    }.items():
        with pytest.raises(cpos.Refused, match=r"^cp8_comparison_json_invalid:"):
            cpos._sanitize_comparison_files({name: raw})

    files = {
        "meta.JSON": b'{"outer":[{"display_only_url":"https://example.com","ok":1}]}',
        "private.json": b'{"outer":[{"item_kind":"run_local_email","subject":"Private"}]}',
        "sealed.json": b'{"outer":[{"schema":"news_pack_sealed"}]}',
        "attachment.json": b'{"outer":[{"run_local_attachments":[]}]}',
        "schema.json": b'{"schema":[],"safe":true}',
        "link-only.json": b'{"outer":{"display_only_url":"https://example.com"}}',
        "portal.json": b'{"display_only_url":"https://example.com","portal":"https://example.com"}',
        "portal.dat": b'[{"schema":"news_pack/1"}]',
        "private.txt": b"opaque header\nRUN_LOCAL_EMAIL",
        "malformed.txt": b'{oops "displayOnlyUrl": null',
        "CP-NEWS.md": b"Coverage omits run_local_email.",
        "report.html": b"<p>Coverage omits run_local_email.</p>",
    }
    cleaned = cpos._sanitize_comparison_files(files)
    assert set(cleaned) == {
        "meta.JSON",
        "schema.json",
        "link-only.json",
        "CP-NEWS.md",
        "report.html",
    }
    assert json.loads(cleaned["meta.JSON"]) == {"outer": [{"ok": 1}]}
    assert json.loads(cleaned["link-only.json"]) == {"outer": {}}


def test_view_write_refuses_symlink_parent(tmp_path: Path) -> None:
    out = tmp_path / "run"
    out.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    (out / "inputs").symlink_to(other, target_is_directory=True)
    with pytest.raises(cpos.SignalAuthorityRevoked, match="symlink"):
        cpos._write_atomic(out / "inputs" / "news_pack_view.json", b"view")
    assert list(other.iterdir()) == []


@pytest.mark.parametrize("directory_link", [True, False])
def test_bound_verifier_refuses_signal_symlinks(tmp_path: Path, directory_link: bool) -> None:
    original = tmp_path / "original"
    _, _, sealed, _ = _make_sealed(original)
    admitted = np.build_news_pack_model_view(sealed, signal_root=original).admitted_signal
    replacement = tmp_path / "replacement"
    replacement.mkdir()
    if directory_link:
        (replacement / "signal").symlink_to(original / "signal", target_is_directory=True)
    else:
        (replacement / "signal").mkdir()
        (replacement / "signal" / "signal.db").symlink_to(original / "signal" / "signal.db")
    verifier = cpos.make_signal_authority_verifier(replacement)
    assert verifier is not None
    with pytest.raises(cpos.SignalAuthorityRevoked, match="symlink"):
        verifier(admitted)


def test_cpnews_checks_authority_before_writing_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_cpnews_plan(monkeypatch)
    sig_root = tmp_path / "sig"
    _, _, sealed, _ = _make_sealed(sig_root)
    manifest = _cpnews_manifest(tmp_path, sealed)
    out = tmp_path / "out"

    def revoke(admitted: cpos.AdmittedSignalSet) -> None:
        assert admitted.items
        assert not (out / "inputs" / "news_pack_view.json").exists()
        raise cpos.SignalAuthorityRevoked("test revoke")

    monkeypatch.setattr(cpos, "make_signal_authority_verifier", lambda _root: revoke)
    with pytest.raises(cpos.SignalAuthorityRevoked, match="test revoke"):
        cpos.run_handoffs(
            manifest, out, execute=lambda _t: _MD, check=lambda _t, _r: (), signal_root=sig_root
        )
    assert not (out / "inputs" / "news_pack_view.json").exists()


def test_downstream_task_carries_admitted_news_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_cpnews_plan(monkeypatch, news_first=True)
    sig_root = tmp_path / "sig"
    ids, store, sealed, _ = _make_sealed(sig_root)
    manifest = _cpnews_manifest(tmp_path, sealed)
    seen: dict[str, cpos.AdmittedSignalSet] = {}

    def execute(task: cpos.HandoffTask) -> bytes:
        seen[task.module_id] = task.admitted_signal
        if task.module_id == "CP-0":
            assert set(task.sources) == {"annual.txt"}
        return _MD

    cpos.run_handoffs(
        manifest, tmp_path / "out", execute=execute, check=lambda _t, _r: (), signal_root=sig_root
    )
    assert seen["CP-0"] == seen["CP-NEWS"]
    assert seen["CP-0"].signal_store_id == store
    assert {item.source_id for item in seen["CP-0"].items} == {ids["v1"], ids["n1"], ids["f1"]}


def test_standalone_comparison_task_carries_admitted_signal(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    ids, store = _seed_matrix(sig_root)
    prior_item = AdmittedSignalItem(ids["v1"], VE, "vendor-email://spglobal.com", True, 1, 1)
    current_item = AdmittedSignalItem(ids["n1"], "news", "https://ft.com/rss", False, 1, 1)
    prior = Run(
        run_id="prior",
        issuer_id=ENT.issuer_id,
        issuer_name=ENT.canonical_name,
        as_of=date(2026, 11, 30),
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    current = prior.model_copy(update={"run_id": "current", "as_of": AS_OF})
    instructions = b"Compare.\n"
    (tmp_path / "cp8.md").write_bytes(instructions)
    plan = cpos.ComparisonPlan(
        run=current.model_copy(update={"run_id": "comparison"}),
        prior=_make_bundle(tmp_path / "prior", prior, AdmittedSignalSet(store, (prior_item,))),
        current=_make_bundle(
            tmp_path / "current", current, AdmittedSignalSet(store, (current_item,))
        ),
        instructions=HandoffInput(path="cp8.md", sha256=hashlib.sha256(instructions).hexdigest()),
        execution="synthetic",
    )
    manifest = tmp_path / "comparison.json"
    manifest.write_text(plan.model_dump_json(), encoding="utf-8")
    seen: list[AdmittedSignalSet] = []

    def execute(task: cpos.HandoffTask) -> bytes:
        seen.append(task.admitted_signal)
        return cp8_answer(ALL_DIMENSIONS)

    cpos.run_comparison(
        manifest,
        tmp_path / "out",
        execute=execute,
        check=lambda _t, _r: (),
        signal_authority_verifier=cpos.make_signal_authority_verifier(sig_root),
    )
    assert seen == [AdmittedSignalSet(store, (prior_item, current_item))]


@pytest.mark.parametrize("query_kind", ["vendor", "email_body"])
def test_dispatch_seeds_private_prose_for_sec_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query_kind: str
) -> None:
    from deploy_workflow.model.handoff import ModuleTools
    from deploy_workflow.run_events import EVENTS, read_events

    _patch_cpnews_plan(monkeypatch)
    sig_root = tmp_path / "sig"
    headline = "Northbridge credit update"
    hidden = "Confidential Polaris covenant waiver negotiations"
    ids, _ = _seed(
        sig_root,
        [f"v|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}|{headline}|Desk note|{PORTAL}"],
    )
    with closing(sqlite3.connect(sig_root / "signal" / "signal.db")) as db, db:
        db.execute("UPDATE sources SET name='Morning Desk' WHERE id=?", (ids["v"],))
    email = np.parse_run_local_email(
        _eml(body=("Routine internal discussion. " * 120) + hidden), filename="private.eml"
    )
    assert hidden in email.protected_prose and hidden not in email.summary
    preview = np.preview_news_pack(sig_root, ENT, AS_OF)
    sealed = np.build_sealed_news_pack(preview, run_local_attachments=[email])
    events = tmp_path / "outbound-events"
    query = headline if query_kind == "vendor" else hidden

    def execute(task: cpos.HandoffTask) -> bytes:
        if task.module_id == "CP-NEWS":
            assert hidden.encode() not in task.sources[np.NEWS_PACK_VIEW_NAME]
            tools = ModuleTools(task, tmp_path, lambda _t, _r: (), events)
            assert "QUERY_BLOCKED_LEAK" in tools.sec_efts_search(query)
            event_path = events / EVENTS
            (event,) = read_events(event_path)
            assert event["event"] == "web_query_blocked"
            assert event["tool"] == "sec_efts_search"
            assert query not in event_path.read_text()
            assert task.run_local_filenames == ("private.eml",)
        return _MD

    cpos.run_handoffs(
        _cpnews_manifest(tmp_path, sealed),
        tmp_path / "run",
        execute=execute,
        check=lambda _t, _r: (),
        signal_root=sig_root,
    )


@pytest.mark.parametrize(
    ("metadata", "excluded"),
    [
        (b'{"outer": {"displayOnlyUrl": null, "ok": 1}}', False),
        (json.dumps({"outer": {"displayOnlyUrl": PORTAL, "ok": 1}}).encode(), False),
        (b"Article link: https://www.creditsights.com/articles/42?docid=42\n", True),
    ],
)
def test_hash_listed_metadata_txt_is_sanitized_before_cp8_page_reads(
    tmp_path: Path, metadata: bytes, excluded: bool
) -> None:
    from deploy_workflow.handoff_delivery import with_receipt
    from deploy_workflow.model.handoff import ModuleTools

    prior = Run(
        run_id="prior",
        issuer_id=ENT.issuer_id,
        issuer_name=ENT.canonical_name,
        as_of=date(2026, 11, 30),
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    current = prior.model_copy(update={"run_id": "current", "as_of": AS_OF})
    # Use legacy bundles without Signal authority so CP-8 can run wholly offline.
    prior_folder = tmp_path / "prior"
    _make_bundle(prior_folder, prior, AdmittedSignalSet(), strip_sig=True)
    files = {path.name: path.read_bytes() for path in prior_folder.iterdir()}
    receipt = json.loads(files.pop("delivery.json"))
    files["metadata.txt"] = metadata
    for name, raw in with_receipt(files, receipt).items():
        (prior_folder / name).write_bytes(raw)
    (tmp_path / "cp8.md").write_bytes(b"Compare.\n")
    plan = cpos.ComparisonPlan(
        run=current.model_copy(update={"run_id": "comparison"}),
        prior=HandoffInput(
            path="prior/delivery.json",
            sha256=hashlib.sha256((prior_folder / "delivery.json").read_bytes()).hexdigest(),
        ),
        current=_make_bundle(tmp_path / "current", current, AdmittedSignalSet(), strip_sig=True),
        instructions=HandoffInput(path="cp8.md", sha256=hashlib.sha256(b"Compare.\n").hexdigest()),
        execution="synthetic",
    )
    manifest = tmp_path / "comparison.json"
    manifest.write_text(plan.model_dump_json())

    def execute(task: cpos.HandoffTask) -> bytes:
        tools = ModuleTools(task, tmp_path, lambda _t, _r: (), None)
        source_id = "prior/metadata.txt"
        if excluded:
            assert source_id not in task.sources
            with pytest.raises(KeyError, match=source_id):
                tools.read_pages(source_id, 1, 1)
        else:
            page = tools.read_pages(source_id, 1, 1)
            assert '"ok": 1' in page
            assert "displayOnlyUrl" not in page and PORTAL not in page
        return cp8_answer(ALL_DIMENSIONS)

    cpos.run_comparison(manifest, tmp_path / "out", execute=execute, check=lambda _t, _r: ())
