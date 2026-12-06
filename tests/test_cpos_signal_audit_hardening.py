"""Causal regression tests for S1.3a-2b audit hardening (H1-H7, M1, Lows)."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import date
from pathlib import Path

import pytest
from inbox_fixtures import layout as make_lay
from pydantic import ValidationError
from test_cp8_comparison import ALL_DIMENSIONS
from test_cp8_comparison import answer as cp8_answer
from test_cpos_signal_authority_runtime import CUTOFF, _Ad, _rt, _seed, _upd
from test_cpos_signal_provenance_purge import _dr_handler, _manifest, _md, _run_live
from test_run_fault_resume import _make_stopped_run

from deploy_vii.contracts import ModuleView, Run, View
from deploy_workflow import handoff_contract as hc
from deploy_workflow.changes import PRIOR_PREFIX, PriorRun
from deploy_workflow.handoff_delivery import HandoffInput, comparison_files
from deploy_workflow.model import handoff as hm
from deploy_workflow.owners import cpos, cpos_history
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
    rev0 = (fp0 / "1.review.json").read_bytes()
    auth0 = (fp0 / "1.signal_authority.json").read_bytes()
    in2 = tmp_path / "in2"
    in2.mkdir()
    for n, b in (("r0.md", ret0), ("rev0.json", rev0), ("sa0.json", auth0)):
        (in2 / n).write_bytes(b)
    pin0 = cpos.RetainedHandoff(
        path="r0.md",
        sha256=_sha(ret0),
        source_hashes={"s.txt": _sha(b"Src.")},
        upstream={},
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
        f1, f2 = tmp_path / "f1", tmp_path / "f2"
        f1.mkdir()
        f2.mkdir()
        s1 = hc.AdmittedSignalSet("store-a", ()).to_bytes()
        s2 = hc.AdmittedSignalSet("store-b", ()).to_bytes()
        (f1 / "1.signal_authority.json").write_bytes(s1)
        (f2 / "1.signal_authority.json").write_bytes(s2)
        submissions._verify_signal_folders([(f1, _sha(s1)), (f2, _sha(s2))], lay.root)

    run_dir = tmp_path / "corrupt_run"
    (run_dir / "requests" / "CP-0" / ("a" * 64)).mkdir(parents=True)
    (run_dir / "requests" / "CP-1" / ("b" * 64)).mkdir(parents=True)
    (run_dir / "requests" / "CP-1" / ("b" * 64) / "1.review.json").write_bytes(b"{corrupt")
    assert submissions._run_requires_signal_seal(None, run_dir / "requests") is True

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
