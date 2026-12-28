"""Causal regression tests for S1.3a-2b audit hardening (H1-H7, M1, Lows)."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from inbox_fixtures import layout as make_lay
from pydantic import ValidationError
from test_cp8_comparison import ALL_DIMENSIONS
from test_cp8_comparison import answer as cp8_answer
from test_cpos_launch import (
    ROOT,
    context_file,
    issuer_folder,
)
from test_cpos_signal_authority_runtime import CUTOFF, _Ad, _rt, _seed, _upd
from test_cpos_signal_provenance_purge import _dr_handler, _manifest, _md, _run_live
from test_run_fault_resume import _make_stopped_run

from deploy_vii.contracts import ModuleView, Run, View
from deploy_workflow import handoff_contract as hc
from deploy_workflow.changes import PRIOR_PREFIX, PriorRun
from deploy_workflow.handoff_delivery import HandoffInput, comparison_files
from deploy_workflow.model import handoff as hm
from deploy_workflow.owners import cpos, cpos_history, cpos_launch
from deploy_workflow.run_events import read_events
from deploy_workflow.run_start import submissions

pytest_plugins = ["inbox_fixtures"]


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _mk_prior(r1_dir: Path) -> PriorRun:
    comp = json.loads(next(r1_dir.glob("completed-*.json")).read_text())
    man = json.loads((r1_dir / f"delivery-{comp['delivery_manifest_sha256']}.json").read_text())
    return PriorRun(
        folder="r1",
        run_id="r1",
        earlier_format=False,
        methods_changed=(),
        started_at="2025-05-10T00:00:00Z",
        issuer_id="NBH",
        case_kind="public",
        pathway="credit_snapshot",
        as_of="2025-05-10",
        modules=("CP-0", "CP-DR"),
        handoff_sha256={m: man["handoffs"][m]["sha256"] for m in ("CP-0", "CP-DR")},
        workflow_sha256=comp["workflow_sha256"],
        manifest_sha256=comp["delivery_manifest_sha256"],
    )


def _wire_cp8_manifest(in_dir: Path, r1_dir: Path, prior: PriorRun) -> Path:
    mf = _manifest(in_dir, ("CP-0",))
    plan = cpos.HandoffPlan.model_validate_json(mf.read_bytes())
    man = json.loads((r1_dir / f"delivery-{prior.manifest_sha256}.json").read_text())
    src = dict(plan.sources)
    (in_dir / "prior").mkdir(parents=True, exist_ok=True)
    for mod in ("CP-0", "CP-DR"):
        raw = (r1_dir / man["handoffs"][mod]["path"]).read_bytes()
        (in_dir / "prior" / f"{mod}.md").write_bytes(raw)
        src[f"{PRIOR_PREFIX}{mod}.md"] = HandoffInput(path=f"prior/{mod}.md", sha256=_sha(raw))
    mf.write_text(
        plan.model_copy(
            update={
                "run": plan.run.model_copy(update={"requested_modules": ("CP-8",)}),
                "instructions": {**plan.instructions, "CP-8": plan.instructions["CP-0"]},
                "prior": prior,
                "sources": src,
            }
        ).model_dump_json()
    )
    return mf


def test_h1_invocation_text_key_corrupt_calls_and_low_purge_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    _run_live(tmp_path, "r1", sig_root, ("CP-0",), _dr_handler(None, lambda _m: "R1"))
    (fp0,) = (tmp_path / "r1" / "requests" / "CP-0").iterdir()
    ret0 = (fp0 / "1.response.md").read_bytes()
    req0 = (fp0 / "1.request.json").read_bytes()
    rev0 = (fp0 / "1.review.json").read_bytes()
    auth0 = (fp0 / "1.signal_authority.json").read_bytes()
    in2 = tmp_path / "in2"
    in2.mkdir()
    for n, b in (("r0.md", ret0), ("req0.json", req0), ("rev0.json", rev0), ("sa0.json", auth0)):
        (in2 / n).write_bytes(b)
    pin0 = cpos.RetainedHandoff(
        path="r0.md",
        sha256=_sha(ret0),
        source_hashes={"s.txt": _sha(b"Src.")},
        upstream={},
        origin_request=HandoffInput(path="req0.json", sha256=_sha(req0)),
        review=HandoffInput(path="rev0.json", sha256=_sha(rev0)),
        signal_authority=HandoffInput(path="sa0.json", sha256=_sha(auth0)),
    )
    mf2 = _manifest(in2, ("CP-0", "CP-DR"), {"CP-0": pin0})
    out2 = tmp_path / "r2"
    _, rt2 = _rt(sig_root)
    secret = "TURN1_SECRET_TEXT"
    ex2 = hm.HandoffExecutor(
        out2 / "live",
        adapter=_Ad(_dr_handler("Desk", lambda m: secret if m == "CP-DR" else "Clean")),
        cap_usd=10,
        check=lambda _t, _r: (),
        events=out2,
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt2,
        signal_authority_verifier=cpos.make_signal_authority_verifier(sig_root),
    )
    orig_vf = cpos.verify_delivery

    def corrupt_calls_and_revoke(m_path: Path, st_dir: Path) -> Path:
        res = orig_vf(m_path, st_dir)
        if "pending-deliveries" in st_dir.parts:
            calls_p = out2 / "live" / "calls.jsonl"
            calls_p.write_text("{corrupt\n" + calls_p.read_text())
            _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
        return res

    monkeypatch.setattr(cpos, "verify_delivery", corrupt_calls_and_revoke)
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(mf2, out2, execute=ex2, check=lambda _t, _r: (), events=out2)
    leaked = [
        p
        for p in out2.rglob("*")
        if p.is_file() and p.name != "calls.jsonl" and secret in p.read_text(errors="ignore")
    ]
    assert leaked == []
    assert not any((out2 / "requests" / "CP-DR").rglob("*.request.json"))
    assert (out2 / "inputs" / _sha(ret0)).is_file()


def test_h2_existing_review_without_signal_authority_fails_closed(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    ver = cpos.make_signal_authority_verifier(sig_root)
    _run_live(tmp_path, "seed", sig_root, ("CP-DR",), _dr_handler("Desk", lambda _m: "Vendor"))
    (fp_s,) = (tmp_path / "seed" / "requests" / "CP-DR").iterdir()
    rev_obj = json.loads((fp_s / "1.review.json").read_text())
    del rev_obj["signal_authority_sha256"]
    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
    out = tmp_path / "out"
    fp_dst = out / "requests" / "CP-DR" / fp_s.name
    fp_dst.mkdir(parents=True)
    for fn in ("1.request.json", "1.response.md"):
        (fp_dst / fn).write_bytes((fp_s / fn).read_bytes())
    (fp_dst / "1.review.json").write_bytes(json.dumps(rev_obj, sort_keys=True, indent=2).encode())
    mf = _manifest(tmp_path / "in", ("CP-DR",))
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_missing"):
        cpos.run_handoffs(
            mf,
            out,
            execute=lambda _t: _md("Vendor"),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )


def test_h3_historical_cp8_sealed_revoked_at_tpublish_and_outside_runs_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    ver = cpos.make_signal_authority_verifier(sig_root)
    runs_dir = tmp_path / "ws" / "runs"
    _run_live(runs_dir, "r1", sig_root, ("CP-DR",), _dr_handler("Desk", lambda _m: "R1Quote"))
    r1_dir = runs_dir / "r1"
    (r1_dir / "workflow.json").write_bytes((runs_dir / "in_r1" / "workflow.json").read_bytes())
    prior = _mk_prior(r1_dir)
    mf2 = _wire_cp8_manifest(tmp_path / "in2", r1_dir, prior)

    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_prior_unverifiable"):
        cpos.run_handoffs(
            mf2,
            tmp_path / "custom_out",
            execute=lambda _t: _md(),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )

    rec2 = cpos.run_handoffs(
        mf2,
        runs_dir / "r2_ok",
        execute=lambda _t: _md("Clean"),
        check=lambda _t, _r: (),
        signal_authority_verifier=ver,
    )
    deliv2 = json.loads(rec2.read_bytes())
    assert deliv2["signal_authority"]["items"][0]["source_id"] == ids["v_ok"]

    orig_vd = cpos.verify_delivery

    def revoke_on_publish(m_path: Path, st_dir: Path) -> Path:
        res = orig_vd(m_path, st_dir)
        if "pending-deliveries" in st_dir.parts:
            _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
        return res

    monkeypatch.setattr(cpos, "verify_delivery", revoke_on_publish)
    out2 = runs_dir / "r2_rev"
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(
            mf2,
            out2,
            execute=lambda _t: _md("CP8_REV"),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )
    assert not any((out2 / "requests" / "CP-8").rglob("*.response.md"))
    assert not any((out2 / "deliveries").glob("*"))


def test_h4_parallel_width_prioritizes_signal_authority_revoked(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _seed(sig_root)
    ver = cpos.make_signal_authority_verifier(sig_root)
    mf = _manifest(tmp_path / "in", ("CP-1B", "CP-DR"))
    plan = cpos.HandoffPlan.model_validate_json(mf.read_bytes())
    mf.write_text(plan.model_copy(update={"max_attempts": 1}).model_dump_json())
    barrier = threading.Barrier(2)

    def ex_fn(t: hc.HandoffTask) -> bytes:
        if t.module_id == "CP-1B":
            barrier.wait(5)
            return b"BAD_1B"
        if t.module_id == "CP-DR":
            barrier.wait(5)
            raise hc.SignalAuthorityRevoked("signal_ai_revoked")
        return _md("Clean")

    out = tmp_path / "par_out"
    with pytest.raises(hc.SignalAuthorityRevoked) as ei:
        cpos.run_handoffs(
            mf,
            out,
            width=2,
            execute=ex_fn,
            check=lambda t, _r: ("bad",) if t.module_id == "CP-1B" else (),
            signal_authority_verifier=ver,
        )
    assert any("CP-1B also stopped" in n for n in getattr(ei.value, "__notes__", ()))


def test_h5_comparison_snapshot_unicode_escape_purge_and_existing_dest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sig_root = tmp_path / "sig"
    db, ids, sid = _seed(sig_root)
    ver = cpos.make_signal_authority_verifier(sig_root)
    admitted = hc.AdmittedSignalSet(
        sid,
        (
            hc.AdmittedSignalItem(
                ids["v_ok"], "vendor_email", "vendor-email://csmail.com", True, 1, 1
            ),
        ),
    )
    run_p = Run(
        run_id="p",
        issuer_id="NBH",
        issuer_name="Northbridge",
        as_of=date(2025, 4, 1),
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    run_c = run_p.model_copy(update={"run_id": "c", "as_of": date(2025, 5, 10)})
    snap_dir = tmp_path / "run_snap" / "deliveries" / "d1"
    snap_dir.mkdir(parents=True)
    fs_p = comparison_files(
        run_p,
        cp8_answer(ALL_DIMENSIONS),
        {},
        signal_authority_schema="signal_authority/1",
        signal_authority=admitted.to_dict(),
    )
    for k, v in fs_p.items():
        (snap_dir / k).write_bytes(v)
    comp_snap = json.dumps(
        {"kind": "cpos-handoff-snapshot/1", "delivery_manifest_sha256": "a" * 64}
    ).encode()
    (tmp_path / "run_snap" / f"completed-{_sha(comp_snap)}.json").write_bytes(comp_snap)

    curr_dir = tmp_path / "curr_esc"
    curr_dir.mkdir()
    fs_c = comparison_files(
        run_c,
        cp8_answer(ALL_DIMENSIONS),
        {},
        signal_authority_schema="signal_authority/1",
        signal_authority=admitted.to_dict(),
    )
    # Build trace.json with \u0075 escape
    fs_c["trace.json"] = b'{"display_only_\\u0075rl": "https://portal.example/secret", "ok": 1}'
    deliv_c = json.loads(fs_c["delivery.json"].decode())
    deliv_c["files"]["trace.json"] = _sha(fs_c["trace.json"])
    fs_c["delivery.json"] = (json.dumps(deliv_c, indent=2) + "\n").encode()
    for k, v in fs_c.items():
        (curr_dir / k).write_bytes(v)

    (tmp_path / "cp8.md").write_bytes(b"Compare.\n")
    man = tmp_path / "cmp.json"
    man.write_text(
        cpos.ComparisonPlan(
            run=run_c.model_copy(update={"run_id": "cmp1"}),
            prior=HandoffInput(
                path="run_snap/deliveries/d1/delivery.json", sha256=_sha(fs_p["delivery.json"])
            ),
            current=HandoffInput(path="curr_esc/delivery.json", sha256=_sha(fs_c["delivery.json"])),
            instructions=HandoffInput(path="cp8.md", sha256=_sha(b"Compare.\n")),
            execution="synthetic",
        ).model_dump_json()
    )
    seen: list[dict[str, bytes]] = []
    cmp_out = tmp_path / "cmp_out"
    cpos.run_comparison(
        man,
        cmp_out,
        execute=lambda t: (seen.append(dict(t.sources)), cp8_answer(ALL_DIMENSIONS))[1],
        check=lambda _t, _r: (),
        signal_authority_verifier=ver,
    )
    assert b"display_only_url" not in seen[0]["current/trace.json"]
    assert b"portal.example" not in seen[0]["current/trace.json"]

    (dest_dir,) = (cmp_out / "deliveries").iterdir()
    cmp_rev2 = tmp_path / "cmp_rev2"
    (cmp_rev2 / "deliveries" / dest_dir.name).mkdir(parents=True)

    def revoke_during_exec(_t: hc.HandoffTask) -> bytes:
        _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
        return cp8_answer(ALL_DIMENSIONS)

    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_comparison(
            man,
            cmp_rev2,
            execute=revoke_during_exec,
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )
    assert not any((cmp_rev2 / "requests").rglob("*.response.md"))
    assert not any((cmp_rev2 / "inputs").glob("*"))


def test_h6_cpos_history_partial_downgrade_and_delivery_sha_crosscheck(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _seed(sig_root)
    r_dir = tmp_path / "r1"
    _run_live(tmp_path, "r1", sig_root, ("CP-0", "CP-DR"), _dr_handler("Desk", lambda _m: "R1"))
    comp_p = next(r_dir.glob("completed-*.json"))
    comp = json.loads(comp_p.read_text())
    man_p = r_dir / f"delivery-{comp['delivery_manifest_sha256']}.json"
    deliv_dir = next((r_dir / "deliveries").iterdir())
    deliv_p = deliv_dir / "delivery.json"

    # Strip signal_authority from delivery.json while keeping completed-*.json (delivery_sha256)
    tampered_d = json.loads(deliv_p.read_text())
    tampered_d.pop("signal_authority", None)
    deliv_p.write_bytes((json.dumps(tampered_d) + "\n").encode())
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos_history.run_signal_authority(r_dir)

    # Restore delivery.json, now downgrade manifest & CP-DR while leaving CP-0 sidecar intact
    deliv_p.write_bytes(
        (
            json.dumps(
                {
                    **tampered_d,
                    "signal_authority": json.loads(man_p.read_text())["signal_authority"],
                }
            )
            + "\n"
        ).encode()
    )
    (fp_dr,) = (r_dir / "requests" / "CP-DR").iterdir()
    rev_dr = json.loads((fp_dr / "1.review.json").read_text())
    del rev_dr["signal_authority_sha256"]
    (fp_dr / "1.review.json").write_bytes(json.dumps(rev_dr).encode())
    (fp_dr / "1.signal_authority.json").unlink()
    man_obj = json.loads(man_p.read_text())
    man_obj.pop("signal_authority", None)
    man_obj.pop("signal_authority_schema", None)
    man_raw = json.dumps(man_obj).encode()
    new_sha = _sha(man_raw)
    (r_dir / f"delivery-{new_sha}.json").write_bytes(man_raw)
    comp["delivery_manifest_sha256"] = new_sha
    comp_raw = json.dumps(comp).encode()
    comp_p.unlink()
    (r_dir / f"completed-{_sha(comp_raw)}.json").write_bytes(comp_raw)
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos_history.run_signal_authority(r_dir)


def test_h7_legacy_origin_forged_symlink_post_run_and_schema_shape(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _seed(sig_root)
    _run_live(tmp_path, "r1", sig_root, ("CP-DR",), _dr_handler("Desk", lambda _m: "V1"))
    (fp1,) = (tmp_path / "r1" / "requests" / "CP-DR").iterdir()
    resp_b = (fp1 / "1.response.md").read_bytes()
    r_sha = _sha(resp_b)

    with pytest.raises(ValidationError):
        cpos.RetainedHandoff(path="r.md", sha256=r_sha, provenance_schema="signal_authority/1")

    forged = tmp_path / "forged"
    forged.mkdir()
    (forged / "CP-DR.md").write_bytes(resp_b)
    forged_raw = json.dumps({"files": {"CP-DR.md": r_sha}}).encode()
    (forged / "delivery.json").write_bytes(forged_raw)
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_legacy_origin_invalid"):
        cpos._verify_legacy_origin_delivery(
            tmp_path,
            HandoffInput(path="forged/delivery.json", sha256=_sha(forged_raw)),
            "CP-DR",
            r_sha,
        )

    sym_base = tmp_path / "sym_base"
    sym_base.mkdir()
    os.symlink(forged, sym_base / "leg")
    with pytest.raises((hc.SignalAuthorityRevoked, ValueError)):
        cpos._verify_legacy_origin_delivery(
            sym_base,
            HandoffInput(path="leg/delivery.json", sha256=_sha(forged_raw)),
            "CP-DR",
            r_sha,
        )

    post_run = tmp_path / "post_run"
    (post_run / "deliveries" / ("0" * 64)).mkdir(parents=True)
    (post_run / "requests" / "CP-DR" / fp1.name).mkdir(parents=True)
    (post_run / "requests" / "CP-DR" / fp1.name / "1.signal_authority.json").write_bytes(
        (fp1 / "1.signal_authority.json").read_bytes()
    )
    leg_view = View(
        run=Run(
            run_id="p",
            issuer_id="NBH",
            issuer_name="Northbridge",
            as_of=date(2025, 5, 10),
            case_kind="public",
            pathway="credit_snapshot",
            requested_modules=("CP-DR",),
        ),
        mode="accepted",
        modules=(
            ModuleView(
                module_id="CP-DR",
                title="Direct",
                aliases=(),
                status="accepted",
                artifact_sha256=r_sha,
            ),
        ),
    )
    vw_b = leg_view.__pydantic_serializer__.to_json(leg_view, indent=2)
    rv_b = b"{}"
    d_post = post_run / "deliveries" / ("0" * 64)
    (d_post / "CP-DR.md").write_bytes(resp_b)
    (d_post / "view.json").write_bytes(vw_b)
    (d_post / "report-view.json").write_bytes(rv_b)
    post_deliv = json.dumps(
        {
            "kind": "literal_handoff_delivery",
            "files": {"CP-DR.md": r_sha, "view.json": _sha(vw_b), "report-view.json": _sha(rv_b)},
        }
    ).encode()
    (d_post / "delivery.json").write_bytes(post_deliv)
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_legacy_origin_invalid"):
        cpos._verify_legacy_origin_delivery(
            post_run,
            HandoffInput(path=f"deliveries/{'0' * 64}/delivery.json", sha256=_sha(post_deliv)),
            "CP-DR",
            r_sha,
        )


def test_m1_submissions_refused_conversions_and_corrupt_sibling_review(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lay = make_lay(root)
    _seed(lay.root)
    with pytest.raises(submissions.Refused):
        submissions._verify_signal_sets(
            (hc.AdmittedSignalSet("store-a", ()), hc.AdmittedSignalSet("store-b", ())), lay.root
        )

    run_dir = tmp_path / "corrupt_run"
    (run_dir / "requests" / "CP-0" / ("a" * 64)).mkdir(parents=True)
    (run_dir / "requests" / "CP-1" / ("b" * 64)).mkdir(parents=True)
    (run_dir / "requests" / "CP-1" / ("b" * 64) / "1.review.json").write_bytes(b"{corrupt")
    assert submissions._run_requires_signal_seal(run_dir / "requests") is True

    with tempfile.TemporaryDirectory(dir="/tmp") as short_td:
        app2 = Path(short_td) / "app"
        _, old = _make_stopped_run(app2, tmp_path / "work2", monkeypatch, fail_on="CP-1")
        lay2 = make_lay(app2)
        _seed(lay2.root)
        _run_live(lay2.runs, "r1", lay2.root, ("CP-DR",), _dr_handler("Desk", lambda _m: "R1"))
        r1_dir = lay2.runs / "r1"
        (r1_dir / "workflow.json").write_bytes((lay2.runs / "in_r1" / "workflow.json").read_bytes())
        prior = _mk_prior(r1_dir)
        old_wf = cpos.HandoffPlan.model_validate_json(
            (lay2.runs / old.id / "workflow.json").read_bytes()
        )
        man = json.loads((r1_dir / f"delivery-{prior.manifest_sha256}.json").read_text())
        src = dict(old_wf.sources)
        (lay2.runs / old.id / "prior").mkdir(exist_ok=True)
        for m in ("CP-0", "CP-DR"):
            b = (r1_dir / man["handoffs"][m]["path"]).read_bytes()
            (lay2.runs / old.id / "prior" / f"{m}.md").write_bytes(b)
            src[f"{PRIOR_PREFIX}{m}.md"] = HandoffInput(path=f"prior/{m}.md", sha256=_sha(b))
        (lay2.runs / old.id / "workflow.json").write_text(
            old_wf.model_copy(
                update={
                    "run": old_wf.run.model_copy(
                        update={"requested_modules": (*old_wf.run.requested_modules, "CP-8")}
                    ),
                    "instructions": {**old_wf.instructions, "CP-8": old_wf.instructions["CP-0"]},
                    "prior": prior,
                    "sources": src,
                }
            ).model_dump_json()
        )
        db2 = lay2.root / "signal" / "signal.db"
        _upd(db2, "UPDATE sources SET ai_permitted=0")
        with pytest.raises(submissions.Refused):
            submissions.resume_preview(lay2, old.id)


def test_round2_historical_signal_authority_cannot_bypass_prior_check(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _seed(sig_root)
    ver = cpos.make_signal_authority_verifier(sig_root)
    runs_dir = tmp_path / "ws" / "runs"
    _run_live(runs_dir, "r1", sig_root, ("CP-DR",), _dr_handler("Desk", lambda _m: "R1"))
    r1_dir = runs_dir / "r1"
    (r1_dir / "workflow.json").write_bytes((runs_dir / "in_r1" / "workflow.json").read_bytes())
    prior = _mk_prior(r1_dir)
    mf = _wire_cp8_manifest(tmp_path / "in2", r1_dir, prior)
    plan = cpos.HandoffPlan.model_validate_json(mf.read_bytes())
    mf.write_text(
        plan.model_copy(
            update={
                "historical_signal_authority": {
                    "schema": "signal_authority/1",
                    "signal_store_id": None,
                    "items": [],
                }
            }
        ).model_dump_json()
    )
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_prior_unverifiable"):
        cpos.run_handoffs(
            mf,
            tmp_path / "custom_out",
            execute=lambda _t: _md(),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )
    sym_runs = tmp_path / "sym_ws" / "runs"
    sym_runs.mkdir(parents=True)
    os.symlink(r1_dir, sym_runs / "r1")
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_prior_unverifiable"):
        cpos.run_handoffs(
            mf,
            sym_runs / "r2",
            execute=lambda _t: _md(),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )


def _seal_made_run(r1_dir: Path, admitted: hc.AdmittedSignalSet, sid: str | None) -> None:
    comp_p = next(r1_dir.glob("completed-*.json"))
    comp = json.loads(comp_p.read_text())
    man_sha = comp["delivery_manifest_sha256"]
    man_p = r1_dir / f"delivery-{man_sha}.json"
    man = json.loads(man_p.read_text())
    man["signal_authority_schema"] = "signal_authority/1"
    man["signal_authority"] = admitted.to_dict()
    empty_sa = hc.AdmittedSignalSet(sid, ()).to_bytes()
    for mod_k, entry in man["handoffs"].items():
        resp_p = r1_dir / entry["path"]
        sa_b = admitted.to_bytes() if mod_k == "CP-0" else empty_sa
        resp_p.with_name("1.signal_authority.json").write_bytes(sa_b)
        rev_p = resp_p.with_name("1.review.json")
        rev_o = (
            json.loads(rev_p.read_text())
            if rev_p.is_file()
            else {"response_sha256": _sha(resp_p.read_bytes()), "issues": ()}
        )
        rev_o["signal_authority_sha256"] = _sha(sa_b)
        rev_p.write_bytes(json.dumps(rev_o).encode())
    man_raw = json.dumps(man, indent=2).encode()
    new_man_sha = _sha(man_raw)
    (r1_dir / f"delivery-{new_man_sha}.json").write_bytes(man_raw)
    deliv_p = next((r1_dir / "deliveries").iterdir()) / "delivery.json"
    deliv_obj = json.loads(deliv_p.read_text())
    deliv_obj["signal_authority_schema"] = "signal_authority/1"
    deliv_obj["signal_authority"] = admitted.to_dict()
    deliv_raw = (json.dumps(deliv_obj, indent=2) + "\n").encode()
    deliv_p.write_bytes(deliv_raw)
    comp["delivery_manifest_sha256"] = new_man_sha
    comp["delivery_sha256"] = _sha(deliv_raw)
    comp_p.unlink()
    comp_raw = json.dumps(comp, indent=2).encode()
    (r1_dir / f"completed-{_sha(comp_raw)}.json").write_bytes(comp_raw)


def test_round2_launch_prepare_main_summarise_and_run_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from library_fixtures import make_run

    app = tmp_path / "app"
    ws = app / "_engine"
    lay = make_lay(app)
    db, ids, sid = _seed(lay.root)
    make_run(ws, "r1", as_of="2024-12-31")
    r1_dir = ws / "runs" / "r1"
    admitted = hc.AdmittedSignalSet(
        sid,
        (
            hc.AdmittedSignalItem(
                ids["v_ok"], "vendor_email", "vendor-email://csmail.com", True, 1, 1
            ),
        ),
    )
    _seal_made_run(r1_dir, admitted, sid)

    ctx = context_file(tmp_path, "credit_snapshot")
    src_dir = issuer_folder(tmp_path)
    out_ok = ws / "runs" / "cur_ok"
    prep = cpos_launch.prepare(
        ctx,
        src_dir,
        out_ok,
        config="sol-medium",
        cap="30",
        workspace=ws,
        signal_root=lay.root,
    )
    assert prep.plan.historical_signal_authority == admitted.to_dict()

    # Revoke v_ok: ModuleLoop.run() preflights before dispatching CP-0
    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
    cp0_calls: list[str] = []
    syn_manifest = out_ok / "syn_workflow.json"
    syn_manifest.write_text(
        prep.plan.model_copy(
            update={"execution": "synthetic", "provider_cap_usd": Decimal(0)}
        ).model_dump_json()
    )
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_ai_revoked"):
        cpos.run_handoffs(
            syn_manifest,
            out_ok,
            execute=lambda t: (cp0_calls.append(t.module_id), _md())[1],
            check=lambda _t, _r: (),
            signal_authority_verifier=cpos.make_signal_authority_verifier(lay.root),
        )
    assert cp0_calls == []

    # cpos_launch.main() --live catches SignalAuthorityRevoked cleanly -> exit 1 + stopped event
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "dummy")
    cli = tmp_path / "fake_cli"
    cli.write_text("#!/bin/sh\n")
    cli.chmod(0o755)
    monkeypatch.setenv("COPILOT_CLI_PATH", str(cli))
    cop_ruling = ROOT / "docs/rulings/2026-11-16-tdg-subset-copilot-sol.md"
    out_cli = ws / "runs" / "cur_cli"
    rc = cpos_launch.main(
        [
            "--context",
            str(ctx),
            "--sources",
            str(src_dir),
            "--out",
            str(out_cli),
            "--config",
            "copilot-sol-medium",
            "--cap",
            "30",
            "--ruling",
            str(cop_ruling),
            "--live",
            "--signal-root",
            str(lay.root),
        ]
    )
    assert rc == 1
    assert any(
        ev.get("event") == "stopped" and ev.get("reason") == "signal_authority_revoked"
        for ev in read_events(out_cli / "events.jsonl")
    )

    # submissions._summarise() returns error dict instead of uncaught SignalAuthorityRevoked
    sid_sub = submissions.new(lay)
    sdir = submissions.files_folder(lay, sid_sub)
    (sdir / "src.txt").write_bytes(b"Issuer note.\n")
    ctx_obj = json.loads(ctx.read_text())
    answers = {
        "context": ctx_obj,
        "modules": [],
        "max_turns": 32,
        "level": "basic",
        "model": "gpt",
        "effort": "balanced",
        "submitted_by": "Ana L",
    }
    res = submissions._summarise(lay, sid_sub, answers)
    assert "error" in res and "signal_ai_revoked" in res["error"], res


def test_round2_wrapped_library_index_refused_and_low_guards(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _seed(sig_root)
    _run_live(tmp_path, "r1", sig_root, ("CP-0", "CP-DR"), _dr_handler("Desk", lambda _m: "R1"))
    r1_dir = tmp_path / "r1"
    comp_p = next(r1_dir.glob("completed-*.json"))
    comp = json.loads(comp_p.read_text())
    man_p = r1_dir / f"delivery-{comp['delivery_manifest_sha256']}.json"
    man_p.write_bytes(b"corrupt")
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_manifest_invalid"):
        cpos_history.run_signal_authority(r1_dir)
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_manifest_invalid"):
        cpos._parent_run_signal_authority(r1_dir)

    # A CP-NEWS request or sealed news pack requires authority from that run.
    req_news = tmp_path / "req_only" / "requests"
    (req_news / "CP-NEWS").mkdir(parents=True)
    assert submissions._run_requires_signal_seal(req_news) is True
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_missing"):
        cpos_history._receipt_signal_authority(
            {"files": {"news_pack_sealed.json": "a" * 64}}, "delivery.json"
        )

    # Low: legacy delivery under deliveries/ with stripped requests/ but sealed manifest fails
    _run_live(tmp_path, "r_leg_seal", sig_root, ("CP-DR",), _dr_handler("Desk", lambda _m: "V1"))
    rs_dir = tmp_path / "r_leg_seal"
    (fp_rs,) = (rs_dir / "requests" / "CP-DR").iterdir()
    resp_rs = (fp_rs / "1.response.md").read_bytes()
    sh_rs = _sha(resp_rs)
    (fp_rs / "1.signal_authority.json").unlink()
    rev_rs = json.loads((fp_rs / "1.review.json").read_text())
    del rev_rs["signal_authority_sha256"]
    (fp_rs / "1.review.json").write_bytes(json.dumps(rev_rs).encode())
    (deliv_rs_dir,) = (rs_dir / "deliveries").iterdir()
    leg_vw = View(
        run=Run(
            run_id="r_leg_seal",
            issuer_id="NBH",
            issuer_name="Northbridge",
            as_of=date(2025, 5, 10),
            case_kind="public",
            pathway="credit_snapshot",
            requested_modules=("CP-DR",),
        ),
        mode="accepted",
        modules=(
            ModuleView(
                module_id="CP-DR",
                title="Direct",
                aliases=(),
                status="accepted",
                artifact_sha256=sh_rs,
            ),
        ),
    )
    (deliv_rs_dir / "CP-DR.md").write_bytes(resp_rs)
    (deliv_rs_dir / "view.json").write_bytes(
        leg_vw.__pydantic_serializer__.to_json(leg_vw, indent=2)
    )
    (deliv_rs_dir / "report-view.json").write_bytes(b"{}")
    rs_deliv_b = json.dumps(
        {
            "kind": "literal_handoff_delivery",
            "files": {
                "CP-DR.md": sh_rs,
                "view.json": _sha((deliv_rs_dir / "view.json").read_bytes()),
                "report-view.json": _sha(b"{}"),
            },
        }
    ).encode()
    (deliv_rs_dir / "delivery.json").write_bytes(rs_deliv_b)
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos._verify_legacy_origin_delivery(
            rs_dir,
            HandoffInput(
                path=f"deliveries/{deliv_rs_dir.name}/delivery.json", sha256=_sha(rs_deliv_b)
            ),
            "CP-DR",
            sh_rs,
        )


def test_round2_empty_calls_jsonl_purges_invocation_text_and_cmp_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sig_root = tmp_path / "sig"
    db, ids, sid = _seed(sig_root)
    ver = cpos.make_signal_authority_verifier(sig_root)
    out2 = tmp_path / "r2"
    _, rt2 = _rt(sig_root)
    secret = "ONLY_INVOCATION_TEXT_SECRET"
    ex2 = hm.HandoffExecutor(
        out2 / "live",
        adapter=_Ad(_dr_handler("Desk", lambda m: secret if m == "CP-DR" else "Clean")),
        cap_usd=10,
        check=lambda _t, _r: (),
        events=out2,
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt2,
        signal_authority_verifier=ver,
    )
    mf2 = _manifest(tmp_path / "in2", ("CP-DR",))
    orig_vf = cpos.verify_delivery

    def wipe_calls_and_revoke(m_path: Path, st_dir: Path) -> Path:
        res = orig_vf(m_path, st_dir)
        if "pending-deliveries" in st_dir.parts:
            (out2 / "live" / "calls.jsonl").write_text("")
            _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
        return res

    monkeypatch.setattr(cpos, "verify_delivery", wipe_calls_and_revoke)
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(mf2, out2, execute=ex2, check=lambda _t, _r: (), events=out2)
    leaked = [p for p in out2.rglob("*") if p.is_file() and secret in p.read_text(errors="ignore")]
    assert leaked == []

    # run_comparison non-existing dest removes pending-deliveries staging on T_publish revocation
    _upd(db, "UPDATE sources SET ai_permitted=1 WHERE id=?", ids["v_ok"])
    admitted = hc.AdmittedSignalSet(
        sid,
        (
            hc.AdmittedSignalItem(
                ids["v_ok"], "vendor_email", "vendor-email://csmail.com", True, 1, 1
            ),
        ),
    )
    run_p = Run(
        run_id="p",
        issuer_id="NBH",
        issuer_name="Northbridge",
        as_of=date(2025, 4, 1),
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    run_c = run_p.model_copy(update={"run_id": "c", "as_of": date(2025, 5, 10)})
    for sub, r_obj in (("p_st", run_p), ("c_st", run_c)):
        (tmp_path / sub).mkdir()
        for k, v in comparison_files(
            r_obj,
            cp8_answer(ALL_DIMENSIONS),
            {},
            signal_authority_schema="signal_authority/1",
            signal_authority=admitted.to_dict(),
        ).items():
            (tmp_path / sub / k).write_bytes(v)
    (tmp_path / "cp8_st.md").write_bytes(b"Compare.\n")
    cmp_m = tmp_path / "cmp_st.json"
    cmp_m.write_text(
        cpos.ComparisonPlan(
            run=run_c.model_copy(update={"run_id": "cmp_st"}),
            prior=HandoffInput(
                path="p_st/delivery.json",
                sha256=_sha((tmp_path / "p_st" / "delivery.json").read_bytes()),
            ),
            current=HandoffInput(
                path="c_st/delivery.json",
                sha256=_sha((tmp_path / "c_st" / "delivery.json").read_bytes()),
            ),
            instructions=HandoffInput(path="cp8_st.md", sha256=_sha(b"Compare.\n")),
            execution="synthetic",
        ).model_dump_json()
    )
    orig_files_fn = cpos.verify_files

    def revoke_in_staging(dest: Path, expected: dict[str, bytes]) -> Path:
        res = orig_files_fn(dest, expected)
        if "pending-deliveries" in dest.parts:
            _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
        return res

    monkeypatch.setattr(cpos, "verify_files", revoke_in_staging)
    cmp_out_st = tmp_path / "cmp_out_st"
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_comparison(
            cmp_m,
            cmp_out_st,
            execute=lambda _t: cp8_answer(ALL_DIMENSIONS),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )
    assert not any((cmp_out_st / "pending-deliveries").glob("*"))
    assert not any((cmp_out_st / "requests").rglob("*.response.md"))
    assert not any((cmp_out_st / "inputs").glob("*"))


def _round3_ws(tmp_path: Path):
    from library_fixtures import make_run

    app = tmp_path / "app"
    ws = app / "_engine"
    lay = make_lay(app)
    db, ids, sid = _seed(lay.root)
    make_run(ws, "r1", as_of="2024-12-31")
    r1_dir = ws / "runs" / "r1"
    item = hc.AdmittedSignalItem(
        ids["v_ok"], "vendor_email", "vendor-email://csmail.com", True, 1, 1
    )
    admitted = hc.AdmittedSignalSet(sid, (item,))
    _seal_made_run(r1_dir, admitted, sid)
    return ws, lay, db, ids, r1_dir, admitted


def _write_tampered_req(root: Path, admitted: hc.AdmittedSignalSet, fp: str) -> None:
    fp_dir = root / "requests" / "CP-DR" / fp
    fp_dir.mkdir(parents=True)
    (fp_dir / "1.signal_authority.json").write_bytes(b"TAMPERED")
    (fp_dir / "1.review.json").write_bytes(
        json.dumps({"signal_authority_sha256": _sha(admitted.to_bytes())}).encode()
    )


def test_round3_refused_wrapped_across_incomplete_requests_and_comparison(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    _db, ids, sid = _seed(sig_root)
    item = hc.AdmittedSignalItem(
        ids["v_ok"], "vendor_email", "vendor-email://csmail.com", True, 1, 1
    )
    admitted = hc.AdmittedSignalSet(sid, (item,))
    kw = {"signal_authority_schema": "signal_authority/1", "signal_authority": admitted.to_dict()}
    run_p = Run(
        run_id="p",
        issuer_id="NBH",
        issuer_name="Northbridge",
        as_of=date(2025, 4, 1),
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    run_c = run_p.model_copy(update={"run_id": "c", "as_of": date(2025, 5, 10)})

    # 1) read_pinned path: incomplete run with tampered 1.signal_authority.json
    inc_run = tmp_path / "inc_run"
    _write_tampered_req(inc_run, admitted, "a" * 64)
    (deliv_inc := inc_run / "deliveries" / "d1").mkdir(parents=True)
    fs_p = comparison_files(run_p, cp8_answer(ALL_DIMENSIONS), {}, **kw)
    for k, v in fs_p.items():
        (deliv_inc / k).write_bytes(v)
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_manifest_invalid"):
        cpos_history.requests_signal_authority(inc_run)
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_manifest_invalid"):
        cpos._parent_run_signal_authority(inc_run)

    leg_run = tmp_path / "leg_inc"
    _write_tampered_req(leg_run, admitted, "b" * 64)
    (leg_deliv := leg_run / "deliveries" / "d1").mkdir(parents=True)
    resp_b = _md("Legacy")
    sh_b = _sha(resp_b)
    leg_vw = View(
        run=run_c.model_copy(update={"run_id": "leg_inc", "requested_modules": ("CP-DR",)}),
        mode="accepted",
        modules=(
            ModuleView(
                module_id="CP-DR",
                title="Direct",
                aliases=(),
                status="accepted",
                artifact_sha256=sh_b,
            ),
        ),
    )
    vw_b = leg_vw.__pydantic_serializer__.to_json(leg_vw, indent=2)
    dj_b = json.dumps(
        {
            "kind": "literal_handoff_delivery",
            "files": {"CP-DR.md": sh_b, "view.json": _sha(vw_b), "report-view.json": _sha(b"{}")},
        }
    ).encode()
    for fname, content in (
        ("CP-DR.md", resp_b),
        ("view.json", vw_b),
        ("report-view.json", b"{}"),
        ("delivery.json", dj_b),
    ):
        (leg_deliv / fname).write_bytes(content)
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_manifest_invalid"):
        cpos._verify_legacy_origin_delivery(
            leg_run,
            HandoffInput(path="deliveries/d1/delivery.json", sha256=_sha(dj_b)),
            "CP-DR",
            sh_b,
        )

    (d_curr := tmp_path / "curr_ok").mkdir()
    fs_c = comparison_files(run_c, cp8_answer(ALL_DIMENSIONS), {}, **kw)
    for k, v in fs_c.items():
        (d_curr / k).write_bytes(v)
    (tmp_path / "cp8.md").write_bytes(b"Compare.\n")
    (cmp_m := tmp_path / "cmp.json").write_text(
        cpos.ComparisonPlan(
            run=run_c.model_copy(update={"run_id": "cmp1"}),
            prior=HandoffInput(
                path="inc_run/deliveries/d1/delivery.json", sha256=_sha(fs_p["delivery.json"])
            ),
            current=HandoffInput(path="curr_ok/delivery.json", sha256=_sha(fs_c["delivery.json"])),
            instructions=HandoffInput(path="cp8.md", sha256=_sha(b"Compare.\n")),
            execution="synthetic",
        ).model_dump_json()
    )
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_manifest_invalid"):
        cpos.run_comparison(
            cmp_m,
            tmp_path / "cmp_out",
            execute=lambda _t: cp8_answer(ALL_DIMENSIONS),
            check=lambda _t, _r: (),
            signal_authority_verifier=cpos.make_signal_authority_verifier(sig_root),
        )

    # 2) read_inside path: dot-prefixed attempt dir without 1.review.json
    inc_inside = tmp_path / "inc_inside"
    (fp_dot := inc_inside / "requests" / "CP-DR" / ".hidden_fp").mkdir(parents=True)
    (fp_dot / "1.signal_authority.json").write_bytes(admitted.to_bytes())
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_manifest_invalid"):
        cpos_history.requests_signal_authority(inc_inside)


def test_round3_historical_symlink_and_held_outside_runs_fail_closed(tmp_path: Path) -> None:
    ws, lay, db, ids, r1_dir, _ = _round3_ws(tmp_path)
    ctx, src_dir = context_file(tmp_path, "credit_snapshot"), issuer_folder(tmp_path)

    # 1) Held run outside runs/ with historical_signal_authority stripped, workspace=None
    out_held = tmp_path / "outside_held"
    prep1 = cpos_launch.prepare(
        ctx, src_dir, out_held, config="sol-medium", cap="30", workspace=ws, signal_root=lay.root
    )
    assert prep1.plan.prior is not None
    (out_held / "workflow.json").write_text(
        prep1.plan.model_copy(update={"historical_signal_authority": None}).model_dump_json(
            indent=2
        )
    )
    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_prior_unverifiable"):
        cpos_launch.prepare(
            ctx, src_dir, out_held, config="sol-medium", cap="30", signal_root=lay.root
        )

    # 2) Held run inside ws/runs with prior r1 replaced by symlink, then deleted
    _upd(db, "UPDATE sources SET ai_permitted=1 WHERE id=?", ids["v_ok"])
    out_in = ws / "runs" / "cur_in"
    prep_in = cpos_launch.prepare(
        ctx, src_dir, out_in, config="sol-medium", cap="30", workspace=ws, signal_root=lay.root
    )
    (out_in / "workflow.json").write_text(
        prep_in.plan.model_copy(update={"historical_signal_authority": None}).model_dump_json(
            indent=2
        )
    )
    real_r1 = ws / "real_r1_moved"
    r1_dir.rename(real_r1)
    os.symlink(real_r1, r1_dir)
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos_launch.prepare(
            ctx, src_dir, out_in, config="sol-medium", cap="30", signal_root=lay.root
        )
    r1_dir.unlink()
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos_launch.prepare(
            ctx, src_dir, out_in, config="sol-medium", cap="30", signal_root=lay.root
        )
    real_r1.rename(r1_dir)

    # 3) Symlinked sym_ws/runs/ -> ws/runs across history, approved, prepare, _historical_admitted
    (r1_dir / "workflow.json").write_bytes((out_in / "workflow.json").read_bytes())
    approval_ref = cpos_history.store_approved(ws, out_in, prep_in.plan, _sha(ctx.read_bytes()))
    (sym_ws := tmp_path / "sym_ws").mkdir()
    os.symlink(ws / "runs", sym_ws / "runs")
    os.symlink(ws / "comparison-approvals", sym_ws / "comparison-approvals")

    for target_base in (sym_ws, sym_ws / "runs"):
        with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_symlink"):
            cpos_history.historical_signal_authority(
                target_base, prep1.plan.prior, prep1.plan.prior_runs
            )
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_symlink"):
        cpos_history.load_approved(sym_ws, approval_ref, _sha(ctx.read_bytes()))
    with pytest.raises(cpos_launch.LaunchRefused, match="symlink"):
        cpos_launch.prepare(
            ctx,
            src_dir,
            sym_ws / "runs" / "cur_fresh_sym",
            config="sol-medium",
            cap="30",
            workspace=sym_ws,
            signal_root=lay.root,
        )
    (mf_clean := out_held / "syn_cp8.json").write_text(
        prep1.plan.model_copy(
            update={"execution": "synthetic", "provider_cap_usd": Decimal(0)}
        ).model_dump_json()
    )
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_prior_unverifiable"):
        cpos.run_handoffs(
            mf_clean,
            sym_ws / "runs" / "r2_sym_parent",
            execute=lambda _t: _md("Clean"),
            check=lambda _t, _r: (),
            signal_authority_verifier=cpos.make_signal_authority_verifier(lay.root),
        )


def test_round3_launch_prepare_error_locking_and_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.context import load_context
    from deploy_workflow.model.run_lock import _single_writer

    ws, lay, db, ids, _, _ = _round3_ws(tmp_path)
    ctx, src_dir = context_file(tmp_path, "credit_snapshot"), issuer_folder(tmp_path)
    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "dummy")
    (cli := tmp_path / "fake_cli").write_text("#!/bin/sh\n")
    cli.chmod(0o755)
    monkeypatch.setenv("COPILOT_CLI_PATH", str(cli))
    ruling = ROOT / "docs/rulings/2026-11-16-tdg-subset-copilot-sol.md"

    def _run_cli(out_path: Path) -> int:
        return cpos_launch.main(
            [
                *("--context", str(ctx), "--sources", str(src_dir), "--out", str(out_path)),
                *("--config", "copilot-sol-medium", "--cap", "30", "--ruling", str(ruling)),
                *("--live", "--signal-root", str(lay.root)),
            ]
        )

    (sym_target := tmp_path / "sym_target").mkdir()
    os.symlink(sym_target, sym_out := ws / "runs" / "sym_cli_out")
    assert _run_cli(sym_out) == 2 and list(sym_target.iterdir()) == []

    dangling_target = ws / "runs" / "dangling_target"
    os.symlink(dangling_target, dangling_out := tmp_path / "dangling_out")
    assert _run_cli(dangling_out) == 2 and not dangling_target.exists()

    args = cpos_launch._parser().parse_args(
        [
            *("--context", str(ctx), "--sources", str(src_dir), "--out", str(dangling_out)),
            *("--config", "copilot-sol-medium", "--live"),
        ]
    )
    assert (
        cpos_launch._handle_launch_prepare_error(
            args, load_context(ctx.read_bytes()), hc.SignalAuthorityRevoked("signal_ai_revoked")
        )
        == 1
        and not dangling_target.exists()
    )

    (locked_out := ws / "runs" / "cur_locked").mkdir(parents=True)
    (locked_out / "events.jsonl").write_text('{"event":"started"}\n')
    before_events = read_events(locked_out / "events.jsonl")
    with _single_writer(locked_out):
        assert _run_cli(locked_out) == 2
    assert read_events(locked_out / "events.jsonl") == before_events

    assert _run_cli(fresh_out := ws / "runs" / "cur_fresh") == 1
    assert any(
        ev.get("event") == "stopped" and ev.get("reason") == "signal_authority_revoked"
        for ev in read_events(fresh_out / "events.jsonl")
    )


def test_round3_main_host_catches_signal_authority_revoked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ws, lay, _, _, r1_dir, _ = _round3_ws(tmp_path)
    ctx, src_dir = context_file(tmp_path, "credit_snapshot"), issuer_folder(tmp_path)
    held_out = ws / "runs" / "held_host"
    prep = cpos_launch.prepare(
        ctx,
        src_dir,
        held_out,
        config="sol-medium",
        cap="30",
        modules=cpos_launch.HOST_MODULES,
        workspace=ws,
        signal_root=lay.root,
    )
    assert prep.plan.prior is not None
    (held_out / "workflow.json").write_text(
        prep.plan.model_copy(update={"prior_runs": ()}).model_dump_json(indent=2)
    )
    comp = json.loads(next(r1_dir.glob("completed-*.json")).read_text())
    man_p = r1_dir / f"delivery-{comp['delivery_manifest_sha256']}.json"
    saved_man = man_p.read_bytes()
    man_p.write_bytes(b"corrupt")
    host_argv = [
        *("--context", str(ctx), "--sources", str(src_dir), "--out", str(held_out)),
        *("--config", "host", "--modules", *cpos_launch.HOST_MODULES, "--prior", "none"),
    ]
    assert cpos_launch.main(host_argv) == 2 and "signal_authority" in capsys.readouterr().err
    man_p.write_bytes(saved_man)

    real_r1 = ws / "real_r1_moved"
    r1_dir.rename(real_r1)
    os.symlink(real_r1, r1_dir)
    assert cpos_launch.main(host_argv) == 2 and "signal_authority" in capsys.readouterr().err
    r1_dir.unlink()
    real_r1.rename(r1_dir)


def test_refused_launch_preserves_completed_run_tree(tmp_path: Path) -> None:
    from library_fixtures import make_run

    from deploy_workflow.context import load_context

    workspace = tmp_path / "workspace"
    out = make_run(workspace, "completed")
    ctx = context_file(tmp_path, "credit_snapshot")
    args = cpos_launch._parser().parse_args(
        [
            "--context",
            str(ctx),
            "--sources",
            str(issuer_folder(tmp_path)),
            "--out",
            str(out),
            "--config",
            "sol-medium",
            "--live",
        ]
    )

    def contents() -> dict[Path, bytes]:
        return {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}

    before = contents()
    assert any(p.name.startswith("completed-") for p in before)
    error = hc.SignalAuthorityRevoked("signal_ai_revoked")
    assert (
        cpos_launch._handle_launch_prepare_error(args, load_context(ctx.read_bytes()), error) == 1
    )
    assert contents() == before


def test_cp8_preflight_reopens_the_workspace_used_to_prepare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, lay, _, _, _, _ = _round3_ws(tmp_path)
    ctx, src = context_file(tmp_path, "credit_snapshot"), issuer_folder(tmp_path)
    outside = tmp_path / "separate" / "current"
    monkeypatch.chdir(tmp_path)
    prepared = cpos_launch.prepare(
        ctx,
        src,
        outside,
        config="sol-medium",
        cap="30",
        workspace=ws.relative_to(tmp_path),
        signal_root=lay.root,
    )
    monkeypatch.chdir(outside.parent)
    assert prepared.plan.prior is not None
    assert prepared.prior_workspace == ws
    # A same-named sibling must not replace the prior selected during preparation.
    (outside.parent / prepared.plan.prior.folder).mkdir()
    manifest = outside / "synthetic.json"
    manifest.write_text(
        prepared.plan.model_copy(
            update={"execution": "synthetic", "provider_cap_usd": Decimal(0)}
        ).model_dump_json()
    )

    class ReachedModule(RuntimeError):
        pass

    def stop_at_first_module(task: cpos.HandoffTask) -> bytes:
        assert task.module_id == "CP-0"
        raise ReachedModule

    with pytest.raises(ReachedModule):
        cpos.run_handoffs(
            manifest,
            outside,
            execute=stop_at_first_module,
            check=lambda _t, _r: (),
            signal_authority_verifier=cpos.make_signal_authority_verifier(lay.root),
            prior_workspace=prepared.prior_workspace,
        )
