"""Positive comparison through the public CP-OS API with two approving verifiers."""

import hashlib
from datetime import date
from decimal import Decimal
from pathlib import Path

from test_cp8_comparison import ALL_DIMENSIONS
from test_cp8_comparison import answer as cp8_answer
from test_cpos_news_pack_isolation import _seed_matrix
from test_cpos_signal_authority_runtime import _Ad, _ok
from test_cpos_signal_history_and_comparison import _make_bundle
from test_run_start_news_pack import AS_OF, ENT

from deploy_vii.contracts import Run
from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.model.handoff import HandoffExecutor
from deploy_workflow.model.turn import ToolCall
from deploy_workflow.owners import cpos


def _comparison_manifest(
    tmp_path: Path, store: str, prior_item: AdmittedSignalItem, current_item: AdmittedSignalItem
) -> Path:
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
    instructions = b"Compare the approved prior and current materials.\n"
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
    return manifest


def test_public_comparison_uses_explicit_verifier_at_runtime(tmp_path):
    signal_root = tmp_path / "signal-fixture"
    ids, store = _seed_matrix(signal_root)
    prior_item = AdmittedSignalItem(
        ids["v1"], "vendor_email", "vendor-email://spglobal.com", True, 1, 1
    )
    current_item = AdmittedSignalItem(ids["n1"], "news", "https://ft.com/rss", False, 1, 1)
    expected = AdmittedSignalSet(store, (prior_item, current_item))
    real_verify = cpos.make_signal_authority_verifier(signal_root)
    assert real_verify is not None
    real_verify(expected)

    manifest = _comparison_manifest(tmp_path, store, prior_item, current_item)

    out = tmp_path / "out"
    sandbox = out / "live"
    draft = cp8_answer(ALL_DIMENSIONS)
    write = ToolCall("draft", "write_handoff", {"markdown": draft.decode()})
    adapter = _Ad(
        lambda _request, _index, _reservation: _ok(
            write, raw=b'{"message":"Local approved comparison response."}'
        )
    )
    checkpoints = {}

    def observer(name):
        def verify(admitted):
            real_verify(admitted)
            calls = tuple(adapter.calls)
            invocation = any(sandbox.glob("modules/*/invocation.json"))
            request = any(sandbox.glob("modules/*/0.request.json"))
            response = any(sandbox.glob("modules/*/0.response.json"))
            draft_saved = any(sandbox.glob("modules/*/*.draft.md"))
            raw_saved = any(sandbox.glob("raw/*.json"))
            if not invocation and not calls:
                phase = "preflight"
            elif invocation and not request and not calls:
                phase = "before_request"
            elif request and not calls and executor.budget.reserved > 0:
                phase = "before_dispatch"
            elif calls == (0,) and not response and not raw_saved and executor.budget.reserved == 0:
                phase = "settled_before_reply"
            elif response and raw_saved and not draft_saved:
                phase = "before_draft"
            else:
                return
            checkpoints.setdefault(phase, set()).add((name, admitted))

        return verify

    def check(_task, _content):
        return ()

    fallback = observer("executor")
    executor = HandoffExecutor(
        sandbox,
        adapter=adapter,
        cap_usd=Decimal(10),
        max_turns=1,
        check=check,
        signal_authority_verifier=fallback,
    )
    receipt = cpos.run_comparison(
        manifest,
        out,
        execute=executor,
        check=check,
        signal_authority_verifier=observer("explicit"),
    )

    assert (receipt.parent / "CP-8.md").read_bytes() == draft
    assert adapter.calls == [0]
    assert executor.budget.spent == Decimal("0.05")
    assert executor.signal_authority_verifier is fallback
    assert executor.admitted_signal_set == AdmittedSignalSet()
    [sidecar] = out.glob("requests/CP-8/*/1.signal_authority.json")
    assert AdmittedSignalSet.from_bytes(sidecar.read_bytes()) == AdmittedSignalSet()
    assert all(
        {admitted for _, admitted in entries} == {expected} for entries in checkpoints.values()
    )
    verifier_by_phase = {
        phase: {name for name, _ in entries} for phase, entries in checkpoints.items()
    }
    assert verifier_by_phase == {
        "preflight": {"explicit"},
        "before_request": {"explicit"},
        "before_dispatch": {"explicit"},
        "settled_before_reply": {"explicit"},
        "before_draft": {"explicit"},
    }
