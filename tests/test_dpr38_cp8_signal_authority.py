"""D-PR-38 independent positive acceptance examples against the CP-8 task boundary."""

import json
from decimal import Decimal

import pytest
from test_cp8_comparison import ALL_DIMENSIONS
from test_cp8_comparison import answer as cp8_answer
from test_cpos_news_pack_isolation import _seed_matrix
from test_cpos_signal_authority_runtime import _Ad, _ok
from test_run_start_news_pack import AS_OF, ENT

from deploy_vii.contracts import Run
from deploy_workflow import run_events
from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet, HandoffTask
from deploy_workflow.model.handoff import HandoffExecutor, ModuleTools
from deploy_workflow.model.turn import ToolCall
from deploy_workflow.owners.cpos import make_signal_authority_verifier

DRAFT = cp8_answer(ALL_DIMENSIONS)
RAW = b'{"message":"Local approved comparison response."}'


@pytest.fixture
def approved_case(tmp_path):
    root = tmp_path / "signal-fixture"
    ids, store_id = _seed_matrix(root)
    prior = AdmittedSignalItem(ids["v1"], "vendor_email", "vendor-email://spglobal.com", True, 1, 1)
    current = AdmittedSignalItem(ids["n1"], "news", "https://ft.com/rss", False, 1, 1)
    module = AdmittedSignalItem(ids["vd"], "vendor_email", "vendor-email://moodys.com", True, 1, 1)
    inherited = AdmittedSignalSet(store_id, (prior, current))
    owned = AdmittedSignalSet(store_id, (module,))
    combined = AdmittedSignalSet(store_id, (prior, module, current))
    live_verify = make_signal_authority_verifier(root)
    assert live_verify is not None
    live_verify(combined)
    run = Run(
        run_id="dpr38-comparison",
        issuer_id=ENT.issuer_id,
        issuer_name=ENT.canonical_name,
        as_of=AS_OF,
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    task = HandoffTask(
        run=run,
        module_id="CP-8",
        instructions=b"Compare the approved prior and current materials.",
        sources={"prior/note.txt": b"Prior evidence.", "current/note.txt": b"Current evidence."},
        handoffs={},
        attempt=1,
        feedback=(),
        admitted_signal=inherited,
    )
    return task, inherited, owned, combined, live_verify


@pytest.mark.parametrize(
    "checkpoint", ["before_request", "before_dispatch", "settled_before_reply"]
)
def test_executor_verifies_approved_inherited_records(tmp_path, approved_case, checkpoint):
    task, inherited, _, _, live_verify = approved_case
    local = tmp_path / "local-execution"
    event_dir = tmp_path / "events"
    write = ToolCall("draft", "write_handoff", {"markdown": DRAFT.decode()})
    adapter = _Ad(lambda _request, _index, _reservation: _ok(write, raw=RAW))
    seen = []

    def observe(admitted):
        live_verify(admitted)
        request = bool(list(local.glob("modules/*/0.request.json")))
        response = bool(list(local.glob("modules/*/0.response.json")))
        raw_saved = bool(list(local.glob("raw/*.json")))
        log = event_dir / run_events.EVENTS
        turn_logged = log.is_file() and any(
            row["event"] == "turn" for row in run_events.read_events(log)
        )
        seen.append(
            (
                request,
                response,
                raw_saved,
                turn_logged,
                tuple(adapter.calls),
                executor.budget.reserved,
                executor.budget.spent,
                admitted,
            )
        )

    executor = HandoffExecutor(
        local,
        adapter=adapter,
        cap_usd=Decimal(10),
        max_turns=1,
        events=event_dir,
        check=lambda _task, _draft: (),
        signal_authority_verifier=observe,
    )
    assert executor(task) == DRAFT
    assert adapter.calls == [0]
    assert executor.budget.spent == Decimal("0.05")
    [response] = local.glob("modules/*/0.response.json")
    assert json.loads(response.read_bytes())["kind"] == "ok"
    assert len(list(local.glob("raw/*.json"))) == 1
    assert executor.admitted_signal_set == AdmittedSignalSet()

    def matches(observation):
        request, response, raw, event, calls, held, spent, _ = observation
        if checkpoint == "before_request":
            return (request, response, raw, event, calls, held, spent) == (
                False,
                False,
                False,
                False,
                (),
                0,
                0,
            )
        if checkpoint == "before_dispatch":
            return (request, response, raw, event, calls, spent) == (
                True,
                False,
                False,
                True,
                (),
                0,
            ) and held > 0
        return (request, response, raw, event, calls, held, spent) == (
            True,
            False,
            False,
            True,
            (0,),
            0,
            Decimal("0.05"),
        )

    observed_here = {row[-1] for row in seen if matches(row)}
    assert observed_here == {inherited}, (checkpoint, seen)


def test_module_tools_verify_both_approved_sets_before_draft(tmp_path, approved_case):
    task, inherited, owned, combined, live_verify = approved_case
    target = tmp_path / "draft"
    target.mkdir()
    seen = []
    own_admissions = []

    def observe(admitted):
        live_verify(admitted)
        seen.append((tuple(target.glob("*.draft.md")), admitted))

    tools = ModuleTools(
        task,
        target,
        lambda _task, _draft: (),
        signal_authority_verifier=observe,
        on_admitted_signal=own_admissions.append,
    )
    tools.record_admitted_signal(owned)
    tools.write_handoff(DRAFT.decode())
    assert tools.accepted
    assert (target / "1.draft.md").read_bytes() == DRAFT
    assert tools.admitted_signal == owned
    assert own_admissions == [owned]
    assert task.admitted_signal == inherited
    assert seen == [((), combined)]
