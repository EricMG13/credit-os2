"""Causal tests for S1.3a-2b1c: cpos_history read-only extraction, CP-8 & run_comparison."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest
from test_cp8_comparison import ALL_DIMENSIONS
from test_cp8_comparison import answer as cp8_answer
from test_cpos_signal_authority_runtime import _seed, _upd
from test_cpos_signal_provenance_purge import _dr_handler, _manifest, _md, _run_live, _snapshot

from deploy_vii.contracts import Run
from deploy_workflow import handoff_contract
from deploy_workflow.changes import PRIOR_PREFIX, PriorRun, history_snapshot
from deploy_workflow.handoff_delivery import HandoffInput, comparison_files
from deploy_workflow.owners import cpos, cpos_history

hc = handoff_contract


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _admitted_item(ids: dict[str, int], sid: str) -> hc.AdmittedSignalSet:
    item = hc.AdmittedSignalItem(
        source_id=ids["v_ok"],
        source_kind="vendor_email",
        source_url="vendor-email://csmail.com",
        used_excerpt=True,
        ai_epoch=1,
        excerpt_epoch=1,
    )
    return hc.AdmittedSignalSet(signal_store_id=sid, items=(item,))


def _make_bundle(
    folder: Path, run: Run, admitted: hc.AdmittedSignalSet, *, strip_sig: bool = False
) -> HandoffInput:
    folder.mkdir(parents=True, exist_ok=True)
    files = comparison_files(
        run,
        cp8_answer(ALL_DIMENSIONS),
        {},
        signal_authority_schema=None if strip_sig else "signal_authority/1",
        signal_authority=None if strip_sig else admitted.to_dict(),
    )
    for name, raw in files.items():
        (folder / name).write_bytes(raw)
    return HandoffInput(path=f"{folder.name}/delivery.json", sha256=_sha(files["delivery.json"]))


def test_historical_cp8_and_cpos_history_signal_checks(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    _run_live(tmp_path / "runs", "r1", sig_root, ("CP-DR",), _dr_handler("Desk", lambda _m: "R1"))
    r1_dir = tmp_path / "runs" / "r1"
    (r1_dir / "workflow.json").write_bytes(
        (tmp_path / "runs" / "in_r1" / "workflow.json").read_bytes()
    )
    r1_snap = _snapshot(r1_dir)
    comp = json.loads(next(r1_dir.glob("completed-*.json")).read_text())
    man = json.loads((r1_dir / f"delivery-{comp['delivery_manifest_sha256']}.json").read_text())
    prior = PriorRun(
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
    pin = cpos_history.HistoryPin(
        **prior.model_dump(),
        snapshot=history_snapshot(
            prior,
            {m: (r1_dir / man["handoffs"][m]["path"]).read_bytes() for m in ("CP-0", "CP-DR")},
        ),
    )
    ver = cpos.make_signal_authority_verifier(sig_root)
    assert cpos_history.historical_signal_authority(tmp_path, prior, (pin,)).items
    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
    cp8_calls: list[str] = []
    in_r2 = tmp_path / "in_r2"
    m2 = _manifest(in_r2, ("CP-0",))
    plan2 = cpos.HandoffPlan.model_validate_json(m2.read_bytes())
    src2 = {**plan2.sources}
    (in_r2 / "prior").mkdir(parents=True, exist_ok=True)
    for m in ("CP-0", "CP-DR"):
        b = (r1_dir / man["handoffs"][m]["path"]).read_bytes()
        (in_r2 / "prior" / f"{m}.md").write_bytes(b)
        src2[f"{PRIOR_PREFIX}{m}.md"] = HandoffInput(path=f"prior/{m}.md", sha256=_sha(b))
    m2.write_text(
        plan2.model_copy(
            update={
                "run": plan2.run.model_copy(update={"requested_modules": ("CP-8",)}),
                "instructions": {**plan2.instructions, "CP-8": plan2.instructions["CP-0"]},
                "prior": prior,
                "sources": src2,
                "prior_runs": (pin,),
            }
        ).model_dump_json()
    )
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(
            m2,
            tmp_path / "runs" / "r2",
            execute=lambda t: (cp8_calls.append(t.module_id), _md())[1],
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )
    assert "CP-8" not in cp8_calls and _snapshot(r1_dir) == r1_snap
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos_history.load_approved(
            tmp_path,
            cpos_history.store_approved(
                tmp_path, in_r2, cpos.HandoffPlan.model_validate_json(m2.read_bytes()), "c" * 64
            ),
            "c" * 64,
            signal_authority_verifier=ver,
        )


def test_run_comparison_signal_case_kind_and_sidecar_stripping(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    db, ids, sid = _seed(sig_root)
    admitted = _admitted_item(ids, sid)
    ver, base = cpos.make_signal_authority_verifier(sig_root), tmp_path / "cmp"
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
    spec_p = _make_bundle(base / "prior", run_p, admitted)
    spec_c = _make_bundle(base / "curr", run_c, admitted)
    for n, b in (
        ("news_pack_sealed.json", b'{"display_only_url":"https://v/1"}'),
        ("trace.json", b'{"display_only_url":"https://v/2","k":1}'),
    ):
        (base / "curr" / n).write_bytes(b)
    deliv_c = json.loads((base / "curr" / "delivery.json").read_bytes())
    deliv_c["files"].update(
        {
            "news_pack_sealed.json": _sha(b'{"display_only_url":"https://v/1"}'),
            "trace.json": _sha(b'{"display_only_url":"https://v/2","k":1}'),
        }
    )
    deliv_c_b = (json.dumps(deliv_c, indent=2) + "\n").encode()
    (base / "curr" / "delivery.json").write_bytes(deliv_c_b)
    spec_c = HandoffInput(path="curr/delivery.json", sha256=_sha(deliv_c_b))
    (base / "cp8.md").write_bytes(b"Compare.\n")
    plan_cmp = cpos.ComparisonPlan(
        run=run_c.model_copy(update={"run_id": "cmp"}),
        prior=spec_p,
        current=spec_c,
        instructions=HandoffInput(path="cp8.md", sha256=_sha(b"Compare.\n")),
        execution="synthetic",
    )
    cmp_man = base / "cmp.json"
    cmp_man.write_text(plan_cmp.model_dump_json())
    seen: list[dict[str, bytes]] = []
    snap_p, snap_c = _snapshot(base / "prior"), _snapshot(base / "curr")

    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_verifier_missing"):
        cpos.run_comparison(
            cmp_man,
            base / "o_nv",
            execute=lambda _t: cp8_answer(ALL_DIMENSIONS),
            check=lambda _t, _r: (),
        )
    receipt = cpos.run_comparison(
        cmp_man,
        base / "o_ok",
        execute=lambda t: (seen.append(dict(t.sources)), cp8_answer(ALL_DIMENSIONS))[1],
        check=lambda _t, _r: (),
        signal_authority_verifier=ver,
    )
    rec = json.loads(receipt.read_bytes())
    assert (
        rec["signal_authority_schema"] == "signal_authority/1" and rec["signal_authority"]["items"]
    )
    assert "current/news_pack_sealed.json" not in seen[0]
    assert b"display_only_url" not in seen[0]["current/trace.json"]
    assert _snapshot(base / "prior") == snap_p and _snapshot(base / "curr") == snap_c

    bad_ck = _make_bundle(
        base / "bad_ck", run_c.model_copy(update={"case_kind": "private"}), admitted
    )
    (base / "cmp_ck.json").write_text(
        plan_cmp.model_copy(update={"current": bad_ck}).model_dump_json()
    )
    ck_calls: list[str] = []
    with pytest.raises(ValueError, match="cp8_case_kind"):
        cpos.run_comparison(
            base / "cmp_ck.json",
            base / "o_ck",
            execute=lambda _t: (ck_calls.append("x"), cp8_answer(ALL_DIMENSIONS))[1],
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )
    assert ck_calls == []

    _make_bundle(base / "news", run_c, admitted, strip_sig=True)
    deliv_n = json.loads((base / "news" / "delivery.json").read_bytes())
    (base / "news" / "CP-NEWS.md").write_bytes(b"# News\n")
    deliv_n["files"]["CP-NEWS.md"] = _sha(b"# News\n")
    nb_b = (json.dumps(deliv_n, indent=2) + "\n").encode()
    (base / "news" / "delivery.json").write_bytes(nb_b)
    (base / "cmp_news.json").write_text(
        plan_cmp.model_copy(
            update={"current": HandoffInput(path="news/delivery.json", sha256=_sha(nb_b))}
        ).model_dump_json()
    )
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_authority_missing"):
        cpos.run_comparison(
            base / "cmp_news.json",
            base / "o_news",
            execute=lambda _t: cp8_answer(ALL_DIMENSIONS),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )

    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
    _assert_revoked_comparisons(base, plan_cmp, run_c, ver)
    assert _snapshot(base / "prior") == snap_p and _snapshot(base / "curr") == snap_c


def _assert_revoked_comparisons(
    base: Path, plan_cmp: cpos.ComparisonPlan, run_c: Run, ver: hc.SignalAuthorityVerifier
) -> None:
    clean_b = _make_bundle(base / "clean_ok", run_c, hc.AdmittedSignalSet())
    cases = (
        ("cmp_rev_p.json", plan_cmp.model_copy(update={"current": clean_b}), "o_rv_p"),
        ("cmp_rev_c.json", plan_cmp.model_copy(update={"prior": clean_b}), "o_rv_c"),
        ("cmp.json", None, "o_rv"),
    )
    for fname, updated_plan, out_name in cases:
        if updated_plan is not None:
            (base / fname).write_text(updated_plan.model_dump_json())
        calls: list[str] = []
        with pytest.raises(hc.SignalAuthorityRevoked):
            cpos.run_comparison(
                base / fname,
                base / out_name,
                execute=lambda _t, out=calls: (out.append("x"), cp8_answer(ALL_DIMENSIONS))[1],
                check=lambda _t, _r: (),
                signal_authority_verifier=ver,
            )
        assert calls == []
