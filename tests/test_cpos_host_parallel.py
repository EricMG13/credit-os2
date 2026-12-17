"""D1173 scheduler answer key from sections 3 and 7.1 of the approved spec."""

from __future__ import annotations

import json
import socket
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

import pytest
import test_cpos_launch_host as host_tests
from hypothesis import given, settings
from hypothesis import strategies as st
from test_cpos_launch import context_file, issuer_folder
from test_cpos_launch_host import KEYS

from deploy_workflow.owners import cpos
from deploy_workflow.owners.cpos import AnswerPending, HandoffTask, ModulesParked, ResponseRefused
from deploy_workflow.owners.cpos_launch import Prepared, prepare
from deploy_workflow.owners.cpos_launch_host import run_host
from deploy_workflow.owners.cpos_launch_prompts import H2_RULE
from proof.launcher import canned_handoff, reject_network

WAIT = 10
ORDER = ("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-2E", "CP-1D", "CP-5")
READS = {
    "CP-0": (),
    "CP-1": ("CP-0",),
    "CP-1A": ("CP-0",),
    "CP-1B": ("CP-0", "CP-1"),
    "CP-DR": ("CP-0", "CP-1"),
    "CP-NEWS": ("CP-0", "CP-1"),
    "CP-2E": ("CP-0", "CP-1", "CP-1A"),
    "CP-1D": ("CP-0", "CP-1", "CP-1B"),
    "CP-5": ("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-2E", "CP-1D"),
}
# One column of the spec's launch table per width. The empty tuple denotes delivery.
BATCHES = {
    1: (
        ("CP-0",),
        ("CP-1",),
        ("CP-1A",),
        ("CP-1B",),
        ("CP-DR",),
        ("CP-NEWS",),
        ("CP-2E",),
        ("CP-1D",),
        ("CP-5",),
        (),
    ),
    2: (
        ("CP-0",),
        ("CP-1", "CP-1A"),
        ("CP-1B", "CP-DR"),
        ("CP-NEWS", "CP-2E"),
        ("CP-1D",),
        ("CP-5",),
        (),
    ),
    3: (
        ("CP-0",),
        ("CP-1", "CP-1A"),
        ("CP-1B", "CP-DR", "CP-NEWS"),
        ("CP-2E", "CP-1D"),
        ("CP-5",),
        (),
    ),
    4: (
        ("CP-0",),
        ("CP-1", "CP-1A"),
        ("CP-1B", "CP-DR", "CP-NEWS", "CP-2E"),
        ("CP-1D",),
        ("CP-5",),
        (),
    ),
}

REJECTION = "Replace the rejected synthetic answer."
REJECTED_MARK = b"\n<!-- Rejected by the test checker. -->\n"
# The shared proof handoffs lack these Earnings Update report selectors.
EXTRA_FINDINGS = {
    "CP-1B": (
        "### Variance drivers\n\nThe fixture does not supply segment variances.\n",
        "### KPI changes\n\n| KPI | Change |\n| --- | --- |\n| Revenue | Not supplied |\n",
        "### Guidance signals\n\nThe fixture does not supply management guidance.\n",
        "### Watch items\n\nCheck guidance when the next report supplies it.\n",
    ),
    "CP-1D": (
        (
            "### EBITDA adjustments\n\n| Adjustment | Evidence |\n| --- | --- |\n"
            "| None supplied | The fixture has no adjustment schedule |\n"
        ),
        (
            "### Cash conversion and restated leverage\n\n| Measure | Evidence |\n| --- | --- |\n"
            "| Cash conversion | The fixture has no cash conversion schedule |\n"
        ),
        "### Historical performance\n\nThe fixture does not supply a historical bridge.\n",
    ),
}


def _check(_task: HandoffTask, response: bytes) -> tuple[str, ...]:
    return (REJECTION,) if response.endswith(REJECTED_MARK) else ()


def _park(task: HandoffTask) -> bytes:
    raise AnswerPending(task.module_id)


def _response_path(request: Path) -> Path:
    return request.with_name(request.name.replace(".request.json", ".response.md"))


def _answer(request_path: Path, *, reject: bool = False) -> None:
    request = json.loads(request_path.read_bytes())
    module = request["module_id"]
    run = request["run"]
    context = {
        "module_id": module,
        "run": run,
        "sources": request["sources"],
        "handoffs": {key: {"sha256": value} for key, value in request["handoffs"].items()},
    }
    raw = canned_handoff(context, f"{run['issuer_name']} as of {run['as_of']}.")
    if extra := EXTRA_FINDINGS.get(module):
        raw = raw.replace("\n## Calculations\n", "\n" + "\n".join(extra) + "\n## Calculations\n", 1)
    _response_path(request_path).write_bytes(raw.encode() + (REJECTED_MARK if reject else b""))


def _prepare(root: Path) -> Prepared:
    result = prepare(
        context_file(root, "earnings_update"),
        issuer_folder(root),
        root / "prepared",
        config="host",
        cap=None,
        modules=None,
        prior="none",
    )
    assert result.ordered == ORDER
    assert result.plan.execution == "host-session"
    return result


def _guard_offline(patch: pytest.MonkeyPatch) -> None:
    for key in (*KEYS, "CREDIT_OS_PARALLEL_MODULES", "DEPLOY_WORKFLOW_PID_FILE"):
        patch.delenv(key, raising=False)
    for name in ("connect", "connect_ex"):
        patch.setattr(socket.socket, name, reject_network)
    patch.setattr(socket, "getaddrinfo", reject_network)


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    _guard_offline(monkeypatch)


@pytest.fixture
def prepared(tmp_path: Path) -> Prepared:
    return _prepare(tmp_path)


@dataclass
class HostRun:
    manifest: Path
    directory: Path
    width: int
    accepted: dict[str, str] = field(default_factory=dict)

    def launch(
        self,
        *,
        execute: Callable[[HandoffTask], bytes] = _park,
        check: Callable[[HandoffTask, bytes], tuple[str, ...]] = _check,
        on_accept: Callable[[str], None] | None = None,
    ) -> Path:
        self.accepted.clear()

        def accepted(task: HandoffTask, response: bytes) -> None:
            # run_host prints Accepted from this same on_handoff callback.
            assert task.module_id not in self.accepted
            self.accepted[task.module_id] = sha256(response).hexdigest()
            if on_accept is not None:
                on_accept(task.module_id)

        return cpos.run_handoffs(
            self.manifest,
            self.directory,
            execute=execute,
            check=check,
            on_handoff=accepted,
            width=self.width,
        )

    def requests(self) -> dict[tuple[str, int], Path]:
        paths = sorted(self.directory.glob("requests/*/*/*.request.json"))
        requests = {(p.parent.parent.name, int(p.name.split(".")[0])): p for p in paths}
        assert len(requests) == len(paths), "multiple requests for one module and attempt"
        return requests

    def waiting(
        self,
        *expected: tuple[str, int],
        check: Callable[[HandoffTask, bytes], tuple[str, ...]] = _check,
        on_accept: Callable[[str], None] | None = None,
    ) -> dict[tuple[str, int], Path]:
        modules = tuple(module for module, _ in expected)
        if self.width == 1:
            with pytest.raises(AnswerPending) as serial:
                self.launch(check=check, on_accept=on_accept)
            assert str(serial.value) == modules[0]
        else:
            with pytest.raises(ModulesParked) as parallel:
                self.launch(check=check, on_accept=on_accept)
            assert parallel.value.modules == modules

        waiting = {key: p for key, p in self.requests().items() if not _response_path(p).exists()}
        assert waiting.keys() == set(expected)
        _assert_parked(self.width, READS, set(self.accepted), set(modules))
        return waiting


def _assert_parked(
    width: int,
    reads: dict[str, tuple[str, ...]],
    accepted: set[str],
    parked: set[str],
) -> None:
    assert 1 <= len(parked) <= width
    assert parked.isdisjoint(accepted)
    assert all(set(reads[m]) <= accepted for m in parked)
    if len(parked) < width:
        waiting = reads.keys() - accepted - parked
        message = "a ready module was left unstarted with a free slot"
        assert all(not set(reads[m]) <= accepted for m in waiting), message


def _complete(run: HostRun) -> dict[str, tuple[str, str]]:
    prior: set[str] = set()
    previous_batch: set[str] = set()
    for batch in BATCHES[run.width]:
        if batch:
            waiting = run.waiting(*((module, 1) for module in batch))
        else:
            receipt = run.launch()
            assert receipt.is_file()
            assert all((receipt.parent / f"{module}.md").is_file() for module in ORDER)
            waiting = {}
        assert set(run.accepted) - prior == previous_batch
        prior.update(previous_batch)
        assert set(run.accepted) == prior
        for path in waiting.values():
            _answer(path)
        previous_batch = set(batch)
    requests = run.requests()
    assert requests.keys() == {(module, 1) for module in ORDER}
    return {module: (requests[module, 1].parent.name, run.accepted[module]) for module in ORDER}


@pytest.mark.parametrize("width", (1, 2, 3, 4))
def test_section_7_1_launches_and_accepted_sets(prepared: Prepared, tmp_path: Path, width: int):
    assert set(_complete(HostRun(prepared.manifest, tmp_path / "run", width))) == set(ORDER)


def _through_second_launch(run: HostRun) -> dict[tuple[str, int], Path]:
    _answer(run.waiting(("CP-0", 1))["CP-0", 1])
    assert not run.accepted
    waiting = run.waiting(("CP-1", 1), ("CP-1A", 1))
    assert set(run.accepted) == {"CP-0"}
    return waiting


def _through_third_launch(run: HostRun) -> dict[tuple[str, int], Path]:
    for path in _through_second_launch(run).values():
        _answer(path)
    waiting = run.waiting(("CP-1B", 1), ("CP-DR", 1))
    assert set(run.accepted) == {"CP-0", "CP-1", "CP-1A"}
    return waiting


@pytest.fixture
def host_run(prepared: Prepared, tmp_path: Path) -> HostRun:
    return HostRun(prepared.manifest, tmp_path / "run", 2)


def test_k_partial_one_answer_frees_a_slot(host_run: HostRun):
    first = _through_third_launch(host_run)
    original = first["CP-1B", 1].read_bytes()
    previously_accepted = set(host_run.accepted)
    _answer(first["CP-DR", 1])
    waiting = host_run.waiting(("CP-1B", 1), ("CP-NEWS", 1))
    assert set(host_run.accepted) - previously_accepted == {"CP-DR"}
    assert set(host_run.accepted) == {"CP-0", "CP-1", "CP-1A", "CP-DR"}
    assert waiting["CP-1B", 1] == first["CP-1B", 1]
    assert waiting["CP-1B", 1].read_bytes() == original


def test_k_retry_rejected_answer_parks_its_second_attempt(host_run: HostRun):
    waiting = _through_second_launch(host_run)
    _answer(waiting["CP-1", 1], reject=True)
    _answer(waiting["CP-1A", 1])
    second = host_run.waiting(("CP-1", 2))["CP-1", 2]
    assert set(host_run.accepted) == {"CP-0", "CP-1A"}
    assert REJECTION in json.loads(second.read_bytes())["feedback"]
    assert host_run.requests().keys() == {("CP-0", 1), ("CP-1", 1), ("CP-1A", 1), ("CP-1", 2)}


@pytest.mark.parametrize("reject", (False, True), ids=("accepted-news", "rejected-news"))
def test_lower_width_relaunch_rechecks_the_answered_sibling(prepared, capsys, reject):
    manifest, directory = prepared.manifest, prepared.directory

    def launch(width):
        code = run_host(manifest, directory, check=_check, refresh_library=None, width=width)
        captured = capsys.readouterr()
        return host_tests.Step(code, captured.out, captured.err)

    (first,) = host_tests.waiting_blocks(launch(3), directory, ("CP-0",))
    _answer(first.request_path)
    for ask in host_tests.waiting_blocks(launch(3), directory, ("CP-1", "CP-1A")):
        _answer(ask.request_path)
    cp_1b, cp_dr, cp_news = host_tests.waiting_blocks(
        launch(3), directory, ("CP-1B", "CP-DR", "CP-NEWS")
    )
    _answer(cp_news.request_path, reject=reject)
    requests = set(directory.glob("requests/*/*/*.request.json"))

    step = launch(2)

    accepted = set(host_tests.printed(step.out, "Accepted:"))
    if reject:
        assert step.code == 1, step.err
        assert "cpos_host_state: 3 unanswered requests at width 2" in step.err
        assert not host_tests.printed(step.out, "Answer needed:")
        assert accepted == {"CP-0", "CP-1", "CP-1A"}
        retry = cp_news.request_path.with_name("2.request.json")
        assert set(directory.glob("requests/*/*/*.request.json")) - requests == {retry}
    else:
        waiting = host_tests.waiting_blocks(step, directory, ("CP-1B", "CP-DR"))
        assert [ask.request_path for ask in waiting] == [cp_1b.request_path, cp_dr.request_path]
        assert accepted == {"CP-0", "CP-1", "CP-1A", "CP-NEWS"}
        assert set(directory.glob("requests/*/*/*.request.json")) == requests


def _before_third_rejection(run: HostRun) -> None:
    waiting = _through_second_launch(run)
    for attempt in (1, 2):
        _answer(waiting["CP-1A", attempt], reject=True)
        next_waiting = run.waiting(("CP-1", 1), ("CP-1A", attempt + 1))
        assert set(run.accepted) == {"CP-0"}
        assert next_waiting["CP-1", 1] == waiting["CP-1", 1]
        waiting = next_waiting
    _answer(waiting["CP-1", 1])
    _answer(waiting["CP-1A", 3], reject=True)


def test_k_r5a_failure_reported_before_sibling_lands(host_run: HostRun, monkeypatch):
    _before_third_rejection(host_run)
    reported = Event()
    original = cpos._ModuleLoop._report

    def watch_report(board: cpos._Board, module: str, error: Exception) -> None:
        original(board, module, error)
        if module == "CP-1A" and isinstance(error, ResponseRefused):
            reported.set()

    def check(task: HandoffTask, response: bytes) -> tuple[str, ...]:
        if task.module_id == "CP-1":
            assert reported.wait(WAIT), "CP-1A did not report its third rejection"
        return _check(task, response)

    def do_not_execute(task: HandoffTask) -> bytes:
        raise AssertionError(f"unexpected execute for {task.module_id}")

    monkeypatch.setattr(cpos._ModuleLoop, "_report", staticmethod(watch_report))
    before = host_run.requests()
    with pytest.raises(ResponseRefused, match=r"^cpos_module_failed: CP-1A:"):
        host_run.launch(execute=do_not_execute, check=check)
    assert set(host_run.accepted) == {"CP-0", "CP-1"}
    assert host_run.requests() == before


def test_k_r5b_sibling_lands_before_failure_is_reported(host_run: HostRun, monkeypatch):
    _before_third_rejection(host_run)
    requested = Event()
    submit = cpos._Threads.submit

    def park(task: HandoffTask) -> bytes:
        assert task.module_id == "CP-1B"
        assert "CP-1" in host_run.accepted
        assert ("CP-1B", 1) in host_run.requests()
        return _park(task)

    def watch_submit(pool, work, board, task):
        future = submit(pool, work, board, task)
        if task.module_id == "CP-1B":
            future.add_done_callback(lambda _: requested.set())
        return future

    def check(task: HandoffTask, response: bytes) -> tuple[str, ...]:
        if task.module_id == "CP-1A" and task.attempt == 3:
            assert requested.wait(WAIT), "CP-1B did not retain its request"
        return _check(task, response)

    monkeypatch.setattr(cpos._Threads, "submit", watch_submit)
    before = host_run.requests()
    with pytest.raises(ResponseRefused, match=r"^cpos_module_failed: CP-1A:") as failed:
        host_run.launch(execute=park, check=check)
    assert not getattr(failed.value, "__notes__", ())
    assert set(host_run.accepted) == {"CP-0", "CP-1"}
    after = host_run.requests()
    assert after.keys() - before.keys() == {("CP-1B", 1)}
    assert not _response_path(after["CP-1B", 1]).exists()


def test_k_r3_checker_reads_only_the_ordered_upstream_chain(host_run: HostRun):
    for path in _through_third_launch(host_run).values():
        _answer(path)
    for path in host_run.waiting(("CP-NEWS", 1), ("CP-2E", 1)).values():
        _answer(path)
    siblings_accepted = Event()
    chains: list[tuple[str, ...]] = []

    def on_accept(_module: str) -> None:
        if {"CP-1B", "CP-DR"} <= host_run.accepted.keys():
            siblings_accepted.set()

    def check(task: HandoffTask, response: bytes) -> tuple[str, ...]:
        if task.module_id == "CP-1A":
            assert siblings_accepted.wait(WAIT), "CP-2E's unrelated siblings did not land"
        if task.module_id == "CP-2E":
            assert siblings_accepted.is_set()
            chains.append(tuple(task.accepted))
        return _check(task, response)

    # CP-1A holds one slot while CP-1B and CP-DR use the other.
    host_run.waiting(("CP-1D", 1), check=check, on_accept=on_accept)
    assert chains == [("CP-0", "CP-1", "CP-1A")]


def test_k_same_fingerprints_and_accepted_response_hashes(prepared: Prepared, tmp_path: Path):
    serial = _complete(HostRun(prepared.manifest, tmp_path / "serial", 1))
    parallel = _complete(HostRun(prepared.manifest, tmp_path / "parallel", 2))
    assert set(serial) == set(ORDER)
    assert serial == parallel


def test_i1_an_unanswered_non_host_request_at_width_two_is_still_a_failure(
    prepared: Prepared, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    manifest = prepared.manifest.with_name("synthetic.json")
    plan = prepared.plan.model_copy(update={"execution": "synthetic"})
    manifest.write_text(plan.model_dump_json(), encoding="utf-8")
    run = HostRun(manifest, tmp_path / "synthetic", 2)

    def interrupted(task: HandoffTask) -> bytes:
        assert task.module_id == "CP-0"
        raise RuntimeError("synthetic call interrupted before retaining an answer")

    def do_not_execute(task: HandoffTask) -> bytes:
        raise AssertionError(f"unexpected execute for {task.module_id}")

    with pytest.raises(RuntimeError, match="^synthetic call interrupted"):
        run.launch(execute=interrupted)
    assert run.requests().keys() == {("CP-0", 1)}
    with pytest.raises(ValueError, match=r"^cpos_interrupted: response not retained for CP-0$"):
        run.launch(execute=do_not_execute)
    assert not run.accepted
    assert run.requests().keys() == {("CP-0", 1)}

    def interrupt_siblings(task: HandoffTask) -> bytes:
        assert task.module_id in {"CP-1", "CP-1A"}
        raise RuntimeError(f"synthetic call interrupted before retaining {task.module_id}")

    _answer(run.requests()["CP-0", 1])
    with pytest.raises(RuntimeError) as failure:
        run.launch(execute=interrupt_siblings)
    assert failure.value.args == ("synthetic call interrupted before retaining CP-1",)
    assert failure.value.__notes__ == [
        "CP-1A also stopped: synthetic call interrupted before retaining CP-1A"
    ]
    siblings = run.requests()
    assert siblings.keys() == {("CP-0", 1), ("CP-1", 1), ("CP-1A", 1)}
    _answer(siblings["CP-1A", 1])

    checking = Event()
    reported = Event()
    report = cpos._ModuleLoop._report

    def watch_report(board: cpos._Board, module: str, error: Exception) -> None:
        if module == "CP-1":
            assert checking.wait(WAIT), "CP-1A was not already checking when CP-1 failed"
            report(board, module, error)
            reported.set()
        else:
            report(board, module, error)

    def check(task: HandoffTask, response: bytes) -> tuple[str, ...]:
        if task.module_id == "CP-1A":
            checking.set()
            assert reported.wait(WAIT), "CP-1's interruption was not reported as a failure"
        return _check(task, response)

    monkeypatch.setattr(cpos._ModuleLoop, "_report", staticmethod(watch_report))
    with pytest.raises(ValueError, match=r"^cpos_interrupted: response not retained for CP-1$"):
        run.launch(execute=do_not_execute, check=check)
    assert set(run.accepted) == {"CP-0", "CP-1A"}
    assert run.requests() == siblings


@pytest.fixture(scope="module")
def graph_base(tmp_path_factory: pytest.TempPathFactory) -> cpos.HandoffPlan:
    # Hypothesis reuses this validated plan; each example gets its own run directory.
    with pytest.MonkeyPatch.context() as patch:
        _guard_offline(patch)
        return _prepare(tmp_path_factory.mktemp("host-graph-base")).plan


@dataclass(frozen=True)
class _GraphCase:
    ordered: tuple[str, ...]
    reads: dict[str, tuple[str, ...]]
    asked: set[str]
    park_after_landing: str | None = None


def _failure_loop(
    base: cpos.HandoffPlan,
    directory: Path,
    ordered: tuple[str, ...],
    execute: Callable[[HandoffTask], bytes],
    *,
    execution: str,
) -> cpos._ModuleLoop:
    request = base.model_copy(
        update={
            "run": base.run.model_copy(update={"requested_modules": ordered}),
            "execution": execution,
            "prior": None,
            "prior_runs": (),
            "retained_handoffs": {},
        }
    )
    return cpos._ModuleLoop(
        request=request,
        directory=directory,
        ordered=ordered,
        producers={module: set() for module in ordered},
        sources={"context": b"synthetic graph"},
        instructions=dict.fromkeys(ordered, H2_RULE.encode()),
        retained={},
        execute=execute,
        check=_check,
        on_handoff=None,
        events=None,
    )


def test_i5_reported_failure_survives_answer_pending(
    graph_base: cpos.HandoffPlan, tmp_path: Path
) -> None:
    module = "TEST-0"
    failure = RuntimeError("boom")

    def execute(task: HandoffTask) -> bytes:
        task.failed(failure)
        return _park(task)

    loop = _failure_loop(graph_base, tmp_path, (module,), execute, execution="host-session")
    with pytest.raises(RuntimeError, match="^boom$") as raised:
        loop.run(2)
    assert raised.value is failure
    assert not getattr(raised.value, "__notes__", ())
    assert module not in loop.parked


def test_i1_non_host_answer_pending_is_raised_as_a_failure(
    graph_base: cpos.HandoffPlan, tmp_path: Path
) -> None:
    first, second = "TEST-0", "TEST-1"
    ordered = (first, second)
    entered = {module: Event() for module in ordered}
    pending = {module: AnswerPending(module) for module in ordered}

    def execute(task: HandoffTask) -> bytes:
        module = task.module_id
        sibling = second if module == first else first
        entered[module].set()
        assert entered[sibling].wait(WAIT), f"{sibling} did not reach execute"
        raise pending[module]

    loop = _failure_loop(graph_base, tmp_path, ordered, execute, execution="synthetic")
    with pytest.raises(AnswerPending) as raised:
        loop.run(2)
    assert raised.value is pending[first]
    assert loop.failures == pending
    assert not loop.parked


def test_i2_worker_that_parks_between_landing_and_dispatch_keeps_its_slot(
    graph_base: cpos.HandoffPlan, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ordered = ("TEST-0", "TEST-1", "TEST-2", "TEST-3")
    first, parked, next_ready, other_ready = ordered
    reads = {first: (), parked: (), next_ready: (first,), other_ready: (first,)}
    graph = _GraphCase(ordered, reads, {parked, next_ready, other_ready}, park_after_landing=parked)
    assert _run_graph(graph_base, 2, graph, tmp_path, monkeypatch) == (
        parked,
        next_ready,
    )


@st.composite
def _acyclic_graph(draw):
    size = draw(st.integers(min_value=1, max_value=8))
    ordered = tuple(f"TEST-{i}" for i in range(size))
    reads = {ordered[0]: ()}
    for i, module in enumerate(ordered[1:], 1):
        incoming = draw(st.sets(st.sampled_from(ordered[:i])))
        reads[module] = tuple(parent for parent in ordered[:i] if parent in incoming)
    asked = draw(st.sets(st.sampled_from(ordered)))
    return _GraphCase(ordered, reads, asked)


@pytest.mark.parametrize("width", (1, 2, 3, 4))
@settings(max_examples=12, deadline=None)
@given(graph=_acyclic_graph())
def test_i2_i3_generated_acyclic_graphs(graph_base: cpos.HandoffPlan, width: int, graph):
    with TemporaryDirectory() as root, pytest.MonkeyPatch.context() as patch:
        _run_graph(graph_base, width, graph, Path(root), patch)


def test_waiting_requests_leave_room_for_a_later_recheck(graph_base, tmp_path, monkeypatch):
    ordered = ("A", "G", "B", "D", "E", "C")
    reads = {"A": (), "G": ("A",), "B": ("A",), "D": ("B",), "E": ("B",), "C": ("G",)}
    graph = _GraphCase(ordered, reads, {"D", "E"})
    b_dispatch_done = Event()
    announced = set()
    take_off = cpos._ModuleLoop._take_off

    def release_after_dispatch(loop, board, pool, width):
        if not loop.flights:
            loop.host_answered = frozenset({"A", "G", "B", "C"})
            loop.host_waiting = frozenset({"D", "E"})
            check = loop.check
            on_handoff = loop.on_handoff
            assert on_handoff is not None

            def gated_check(task, response):
                if task.module_id == "G":
                    assert b_dispatch_done.wait(WAIT), "no dispatch pass after B landed"
                return check(task, response)

            def record_acceptance(task, response):
                on_handoff(task, response)
                announced.add(task.module_id)

            loop.check = gated_check
            loop.on_handoff = record_acceptance
        take_off(loop, board, pool, width)
        if "B" in loop.handoffs:
            b_dispatch_done.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", release_after_dispatch)

    assert _run_graph(graph_base, 2, graph, tmp_path, monkeypatch) == ("D", "E")
    assert announced == {"A", "G", "B", "C"}


def test_waiting_producer_starts_before_its_consumer_can_recheck(
    graph_base: cpos.HandoffPlan, tmp_path: Path
) -> None:
    loop = _failure_loop(graph_base, tmp_path, ("P", "X"), _park, execution="host-session")
    loop.producers = {"P": set(), "X": {"P"}}
    loop.host_waiting = frozenset({"P"})
    loop.host_answered = frozenset({"X"})

    with pytest.raises(ModulesParked) as raised:
        loop.run(2)
    assert raised.value.modules == ("P",)
    assert set(loop.flights) == {"P"}
    assert not loop.selected


def _run_graph(
    base: cpos.HandoffPlan,
    width: int,
    graph: _GraphCase,
    directory: Path,
    patch: pytest.MonkeyPatch,
) -> tuple[str, ...]:
    ordered, reads, asked = graph.ordered, graph.reads, graph.asked
    park_after_landing = graph.park_after_landing
    request = base.model_copy(
        update={
            "run": base.run.model_copy(update={"requested_modules": ordered}),
            "execution": "host-session",
            "prior": None,
            "prior_runs": (),
            "retained_handoffs": {},
        }
    )
    accepted: set[str] = set()
    started: set[str] = set()
    gates = {module: Event() for module in ordered if module not in asked}
    park_gate = Event()
    released: list[str] = []
    landed: list[str] = []
    answer = (
        b"## Request\n\nSynthetic graph.\n\n## Sources\n\nNone.\n\n"
        b"## Findings\n\nSynthetic answer.\n\n## Calculations\n\nNone.\n\n"
        b"## Gaps\n\nNo issuer data.\n\n## Next module\n\nGraph consumer.\n"
    )

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == park_after_landing:
            assert park_gate.wait(WAIT), f"no module landed before {task.module_id} parked"
        if task.module_id in asked:
            return _park(task)
        return answer

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        assert raw == answer
        if width > 1:
            assert gates[task.module_id].wait(WAIT), f"check never released for {task.module_id}"
        return ()

    def on_accept(task: HandoffTask, _raw: bytes) -> None:
        assert task.module_id in started - accepted
        accepted.add(task.module_id)
        landed.append(task.module_id)
        if park_after_landing is not None and not park_gate.is_set():
            # Finish parking after acceptance and before the scheduler can dispatch again.
            future = loop.flights[park_after_landing][1]
            assert not future.done()
            park_gate.set()
            assert isinstance(future.exception(timeout=WAIT), AnswerPending)

    loop = cpos._ModuleLoop(
        request=request,
        directory=directory,
        ordered=ordered,
        producers={module: set(parents) for module, parents in reads.items()},
        sources={"context": b"synthetic graph"},
        instructions=dict.fromkeys(ordered, H2_RULE.encode()),
        retained={},
        execute=execute,
        check=check,
        on_handoff=on_accept,
        events=None,
    )
    dispatch = loop._dispatch

    def observe_start(module, upstream, proceed):
        assert module not in started
        assert set(reads[module]) <= accepted, f"{module} started before its producers landed"
        started.add(module)
        # Only the scheduler releases checks, so every unaccepted start still occupies a slot.
        assert len(started - accepted) <= width
        return dispatch(module, upstream, proceed)

    patch.setattr(loop, "_dispatch", observe_start)
    patch.setattr(cpos, "wait", _release_graph_checks(loop, ordered, gates, released))
    parked = _run_until_parked(loop, width, ordered, accepted)

    assert not loop.failures
    assert parked == tuple(module for module in ordered if module in started - accepted)
    assert set(parked) == started & asked
    if parked:
        _assert_parked(width, reads, accepted, set(parked))
    if width > 1:
        assert landed == released
    assert {p.parent.parent.name for p in directory.glob("requests/*/*/*.request.json")} == started
    assert {p.parent.parent.name for p in directory.glob("requests/*/*/*.review.json")} == accepted
    return parked


def _release_graph_checks(
    loop: cpos._ModuleLoop,
    ordered: tuple[str, ...],
    gates: dict[str, Event],
    released: list[str],
):
    wait = cpos.wait

    def release_one(futures, *, return_when):
        # Release the latest ready checker first. Wait for its future before releasing another
        # so check return and scheduler acceptance cannot race an independent check.
        eligible = set(futures)
        for module in reversed(ordered):
            flight = loop.flights.get(module)
            if module in gates and flight is not None and flight[1] in eligible:
                future: Future[tuple[bytes, str]] = flight[1]
                if not future.done():
                    assert not gates[module].is_set()
                    released.append(module)
                    gates[module].set()
                    done, _ = wait((future,), timeout=WAIT)
                    assert done, f"{module} did not finish after its check was released"
                    return wait(futures, timeout=0, return_when=return_when)
        done, pending = wait(futures, timeout=WAIT, return_when=return_when)
        assert done, "the scheduler made no progress with only pending requests in flight"
        return done, pending

    return release_one


def _run_until_parked(
    loop: cpos._ModuleLoop, width: int, ordered: tuple[str, ...], accepted: set[str]
) -> tuple[str, ...]:
    try:
        loop.run(width)
    except AnswerPending as error:
        assert width == 1
        return (str(error),)
    except ModulesParked as error:
        assert width > 1
        return error.modules
    assert accepted == set(ordered)
    return ()


def _gate_future(
    monkeypatch: pytest.MonkeyPatch, module: str
) -> tuple[Callable[[HandoffTask, bytes], tuple[str, ...]], Callable[[], None]]:
    released = Event()
    held: Future[tuple[bytes, str]] | None = None
    submit = cpos._Threads.submit

    def capture(pool, work, board, task):
        nonlocal held
        future = submit(pool, work, board, task)
        if task.module_id == module:
            held = future
        return future

    def check(task: HandoffTask, response: bytes) -> tuple[str, ...]:
        if task.module_id == module:
            assert released.wait(WAIT), f"{module}'s check was never released"
        return _check(task, response)

    def finish() -> None:
        assert held is not None and not held.done(), f"{module} was not held in flight"
        released.set()
        held.result(timeout=WAIT)

    monkeypatch.setattr(cpos._Threads, "submit", capture)
    return check, finish


def test_host_accepts_just_finished_answer_before_reusing_its_slot(
    host_run: HostRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in _through_third_launch(host_run).values():
        _answer(path)
    check, finish = _gate_future(monkeypatch, "CP-1A")

    def on_accept(module: str) -> None:
        if module == "CP-DR":
            # _land has passed CP-1A. Finish it before the next dispatch pass.
            assert "CP-1A" not in host_run.accepted
            finish()

    expected = BATCHES[2][3]
    host_run.waiting(*((module, 1) for module in expected), check=check, on_accept=on_accept)


def test_i1_non_host_reuses_just_finished_slots_before_acceptance(
    graph_base: cpos.HandoffPlan, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    late, trigger, occupying, reuses_slot = ("TEST-0", "TEST-1", "TEST-2", "TEST-3")
    ordered = (late, trigger, occupying, reuses_slot)
    late_accepted = Event()
    headings = b"## Request\n\n## Sources\n\n## Findings\n\n"
    answer = headings + b"## Calculations\n\n## Gaps\n\n## Next module\n"
    check, finish = _gate_future(monkeypatch, late)

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == occupying:
            assert late_accepted.wait(WAIT), f"{late} was never accepted"
        return answer

    def on_accept(task: HandoffTask, _response: bytes) -> None:
        if task.module_id == trigger:
            finish()
        if task.module_id == late:
            late_accepted.set()

    loop = _failure_loop(graph_base, tmp_path, ordered, execute, execution="synthetic")
    loop.producers = {late: set(), trigger: set(), occupying: {trigger}, reuses_slot: {trigger}}
    loop.check = check
    loop.on_handoff = on_accept
    dispatch = loop._dispatch

    def observe_start(module, upstream, proceed):
        if module == reuses_slot:
            assert not late_accepted.is_set(), f"{module} waited for {late} to be accepted"
        return dispatch(module, upstream, proceed)

    monkeypatch.setattr(loop, "_dispatch", observe_start)
    loop.run(2)
    assert loop.handoffs.keys() == set(ordered)
