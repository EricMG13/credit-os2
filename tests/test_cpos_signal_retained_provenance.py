"""Causal tests for S1.3a-2b1b: common-origin RetainedHandoff, legacy exemption & epochs."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest
from test_cpos_signal_authority_runtime import _seed, _upd
from test_cpos_signal_provenance_purge import _dr_handler, _manifest, _md, _run_live

from deploy_vii.contracts import ModuleView, Run, View
from deploy_vii.registry import dependencies
from deploy_workflow import handoff_contract
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners import cpos

hc = handoff_contract


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def test_retained_common_origin_legacy_and_epoch_non_resurrection(tmp_path: Path) -> None:
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    _run_live(tmp_path, "run1", sig_root, ("CP-DR",), _dr_handler("Desk", lambda _m: "V1"))
    (fp1,) = (tmp_path / "run1" / "requests" / "CP-DR").iterdir()
    resp_b, rev_b, auth_b = (
        (fp1 / n).read_bytes()
        for n in ("1.response.md", "1.review.json", "1.signal_authority.json")
    )
    req_b = (fp1 / "1.request.json").read_bytes()
    origin = HandoffInput(path="req.json", sha256=_sha(req_b))
    empty_auth = hc.AdmittedSignalSet().to_bytes()
    ver, base = cpos.make_signal_authority_verifier(sig_root), tmp_path / "r2"
    base.mkdir()
    for n, b in (
        ("r.md", resp_b),
        (origin.path, req_b),
        ("rev.json", rev_b),
        ("sa.json", auth_b),
        ("e.json", empty_auth),
    ):
        (base / n).write_bytes(b)
    r_sha, src_h = _sha(resp_b), {"s.txt": _sha(b"Src.")}
    (base / "leg").mkdir()
    (base / "leg" / "CP-DR.md").write_bytes(resp_b)
    leg_view = View(
        run=Run(
            run_id="r0",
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
    leg_view_b = leg_view.__pydantic_serializer__.to_json(leg_view, indent=2)
    leg_rv_b = b"{}"
    (base / "leg" / "view.json").write_bytes(leg_view_b)
    (base / "leg" / "report-view.json").write_bytes(leg_rv_b)
    leg_deliv = json.dumps(
        {
            "kind": "manual_handoff_delivery",
            "files": {
                "CP-DR.md": r_sha,
                "view.json": _sha(leg_view_b),
                "report-view.json": _sha(leg_rv_b),
            },
        }
    ).encode()
    (base / "leg" / "delivery.json").write_bytes(leg_deliv)

    def _run_ret(name: str, pin: cpos.RetainedHandoff) -> None:
        m = _manifest(tmp_path / f"m_{name}", ("CP-DR", "CP-2"), {"CP-DR": pin})
        for f in ("r.md", origin.path, "rev.json", "sa.json", "e.json"):
            (m.parent / f).write_bytes((base / f).read_bytes())
        if pin.legacy_origin_delivery is not None:
            (ld := m.parent / "leg").mkdir(exist_ok=True)
            for p in (base / "leg").iterdir():
                (ld / p.name).write_bytes(p.read_bytes())
        cpos.run_handoffs(
            m,
            tmp_path / name,
            execute=lambda _t: _md("V1"),
            check=lambda _t, _r: (),
            signal_authority_verifier=ver,
        )

    up_dr = {m: _sha(_md("V1")) for m in dependencies(("CP-0", "CP-DR"))["CP-DR"]}
    good = cpos.RetainedHandoff(
        path="r.md",
        sha256=r_sha,
        source_hashes=src_h,
        upstream=up_dr,
        origin_request=origin,
        review=HandoffInput(path="rev.json", sha256=_sha(rev_b)),
        signal_authority=HandoffInput(path="sa.json", sha256=_sha(auth_b)),
    )
    _run_ret("ok", good)
    assert (
        next((tmp_path / "ok" / "requests" / "CP-DR").iterdir())
        .joinpath("1.signal_authority.json")
        .read_bytes()
        == auth_b
    )
    with pytest.raises(ValueError, match="common-origin review mismatch"):
        _run_ret(
            "mm",
            good.model_copy(
                update={"signal_authority": HandoffInput(path="e.json", sha256=_sha(empty_auth))}
            ),
        )
    bare = cpos.RetainedHandoff(
        path="r.md", sha256=r_sha, source_hashes=src_h, upstream=up_dr, origin_request=origin
    )
    with pytest.raises(hc.SignalAuthorityRevoked, match="provenance_missing"):
        _run_ret("bare", bare)
    with pytest.raises(hc.SignalAuthorityRevoked, match="provenance_missing"):
        cpos._resolve_retained_authority(
            cpos._AttemptCtx(module_id="CP-DR", manifest_dir=base, execution="live-provider"),
            r_sha,
        )
    _run_ret(
        "leg_ok",
        cpos.RetainedHandoff(
            path="r.md",
            sha256=r_sha,
            source_hashes=src_h,
            upstream=up_dr,
            origin_request=origin,
            legacy_origin_delivery=HandoffInput(path="leg/delivery.json", sha256=_sha(leg_deliv)),
        ),
    )
    _upd(
        db, "UPDATE sources SET shared_excerpt_permitted=0, excerpt_epoch=2 WHERE id=?", ids["v_ok"]
    )
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_excerpt_revoked"):
        _run_ret("rev", good)
    _upd(db, "UPDATE sources SET shared_excerpt_permitted=1 WHERE id=?", ids["v_ok"])
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_excerpt_revoked"):
        _run_ret("res_ex", good)
    _upd(db, "UPDATE sources SET ai_permitted=0, ai_epoch=2 WHERE id=?", ids["v_ok"])
    _upd(db, "UPDATE sources SET ai_permitted=1 WHERE id=?", ids["v_ok"])
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_ai_revoked"):
        _run_ret("res_ai", good)
