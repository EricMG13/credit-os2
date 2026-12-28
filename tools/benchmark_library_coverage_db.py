"""Benchmark connected reads and publication on verified synthetic CP-OS runs.

Run the same command on both revisions, on the same machine and local disk. Publication
and the first Library request are single samples. Warm reads and both Coverage cold
cases use --iterations samples. Cold refers to application caches, with no OS cache flush.
Each restart query runs in a fresh interpreter against the same published workspace. A
separate pass repeats the fixture and request sequence to count opens, including warmups.
Publication bytes are the sum of the storage artifacts.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import socket
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack, closing, contextmanager, nullcontext
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http.client import HTTPConnection
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter
from typing import Any, Literal
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import react_frontend
from deploy_workflow import derived, library_index, update_library
from deploy_workflow.handoff_contract import request_fingerprint
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model.record import CallRecord
from deploy_workflow.owners.cpos_launch_prompts import METHOD_MARK
from react_frontend import admission, market
from react_frontend.coverage_engine import live_builder
from react_frontend.coverage_engine.service import CoverageService
from react_frontend.coverage_engine.signal_projection import SignalProjectionReader
from tools.quality_gate import git
from tools.stress_test import QUARTERS, REAL_MODULES, percentile

HOST = "127.0.0.1"
PATHWAY = "credit_snapshot"
PERIODS = (*QUARTERS, "2026-06-30")
START = datetime(2026, 11, 28, 9, tzinfo=UTC)
FILING = "benchmark-filing.txt"
SEARCH = "Benchmark Credit 001"
QUERY = "/connected/coverage/query"
_AUDIT_SELF_TEST = "credit_os.benchmark.self_test"
_PEER_EVENTS = {"socket.bind", "socket.connect", "socket.getaddrinfo", "socket.sendto"}
_REFUSED_EVENTS = {
    "socket.gethostbyaddr",
    "socket.gethostbyname",
    "socket.getnameinfo",
    "socket.sendmsg",
}


@dataclass(frozen=True)
class Settings:
    runs: int = 150
    iterations: int = 5
    warmup: int = 1
    out_json: Path | None = None

    def __post_init__(self) -> None:
        for name, value, low, high in (
            ("runs", self.runs, 1, 500),
            ("iterations", self.iterations, 1, 20),
            ("warmup", self.warmup, 0, 20),
        ):
            if not low <= value <= high:
                raise ValueError(f"--{name} must be between {low} and {high}")


def _json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True).encode("utf-8")


def _put(path: Path, content: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return library_index.sha256(content)


def _put_record(folder: Path, prefix: str, record: object) -> str:
    raw = _json(record)
    return _put(folder / f"{prefix}-{library_index.sha256(raw)}.json", raw)


@dataclass(frozen=True)
class Fixture:
    """Adapt the stress harness's pinned request and delivery layout using proof handoffs."""

    layout: Layout
    issuer_count: int
    methods: dict[str, str]
    handoffs: dict[str, str]

    @classmethod
    def create(cls, layout: Layout, count: int) -> Fixture:
        method, _ = library_index.current_method()
        methods = {code: f"# {code}\n\n{METHOD_MARK}{method(code)}\n" for code in REAL_MODULES}
        handoffs = {
            code: (ROOT / "proof" / "handoffs" / f"{code}.md").read_text(encoding="utf-8")
            for code in REAL_MODULES
        }
        return cls(layout, max(2, (count + 3) // 4), methods, handoffs)

    def add_run(self, index: int) -> str:
        period, issuer = divmod(index, self.issuer_count)
        as_of = PERIODS[period]
        issuer_id, name = f"bench-{issuer + 1:03d}", f"Benchmark Credit {issuer + 1:03d} Ltd"
        run_id = f"{issuer_id}-{as_of}-{PATHWAY}"
        record = runs.Record(
            id=run_id,
            folder=run_id,
            pathway=PATHWAY,
            status="finished",
            claimed_at=START.isoformat(),
            issuer_id=issuer_id,
            issuer_name=name,
            as_of=as_of,
        )
        folder = self.layout.runs / run_id
        run = {
            "schema_version": "run/2",
            "run_id": run_id,
            "issuer_id": issuer_id,
            "issuer_name": name,
            "as_of": as_of,
            "method_version": "deploy-v-r14",
            "case_kind": "synthetic",
            "pathway": PATHWAY,
            "requested_modules": list(REAL_MODULES),
        }
        self._write_publication(folder, run)
        runs.save(self.layout, record)
        return run_id

    def _write_publication(self, folder: Path, run: dict[str, Any]) -> None:
        filing = (
            f"Synthetic benchmark evidence for {run['issuer_name']} as of {run['as_of']}.\n"
        ).encode()
        source = library_index.sha256(filing)
        _put(folder / "inputs" / source, filing)
        instructions = {}
        for code, method in self.methods.items():
            path = f"instructions/{code}.md"
            instructions[code] = {"path": path, "sha256": _put(folder / path, method.encode())}
        workflow = {
            "run": run,
            "execution": "synthetic",
            "provider_cap_usd": 0,
            "selection": "preset",
            "preset_requested_modules": REAL_MODULES,
            "sources": {FILING: {"path": FILING, "sha256": source}},
            "instructions": instructions,
        }
        workflow_sha = _put(folder / "workflow.json", _json(workflow))
        responses, pins, calls = self._write_requests(folder, run, source)
        manifest = _put_record(folder, "delivery", {"run": run, "handoffs": pins})
        receipt = _write_delivery(folder, {"view.json": _json({"run": run}), **responses})
        completion = {
            "kind": library_index.REPORT_KIND,
            "execution": "synthetic",
            "scope": "Synthetic benchmark fixture using canned proof handoffs",
            "provider_cap_usd": 0,
            "modules": {code: pin["path"] for code, pin in pins.items()},
            # CP-OS verifies the sent requests for adapter completions. The marked calls
            # identify every module's execution as synthetic in the Library.
            "module_execution": dict.fromkeys(pins, "live-provider"),
            "delivery_manifest_sha256": manifest,
            "delivery_sha256": receipt,
            "workflow_sha256": workflow_sha,
            "published_at": START.isoformat(),
        }
        _put_record(folder, "completed", completion)
        _put(folder / "live/calls.jsonl", b"\n".join(calls) + b"\n")
        _put(folder / "events.jsonl", _event_log())

    def _write_requests(
        self, folder: Path, run: dict[str, Any], source: str
    ) -> tuple[dict[str, bytes], dict[str, dict[str, str]], list[bytes]]:
        responses, pins, calls = {}, {}, []
        for code, content in self.handoffs.items():
            inputs = {
                "run": run,
                "module_id": code,
                "instructions": self.methods[code],
                "sources": {FILING: source},
                "handoffs": {},
                "retained_response_sha256": None,
            }
            fingerprint = request_fingerprint(inputs)
            parent = f"requests/{code}/{fingerprint}"
            _put(
                folder / parent / "1.request.json", _json({**inputs, "attempt": 1, "feedback": []})
            )
            text = (
                f"# {code}\n\n## Request\n\nSynthetic benchmark for {run['issuer_name']} "
                f"as of {run['as_of']}.\n\n## Sources\n\n- {FILING} {source}\n\n{content}"
            ).encode()
            response_path = f"{parent}/1.response.md"
            pins[code] = {"path": response_path, "sha256": _put(folder / response_path, text)}
            responses[f"{code}.md"] = text
            calls.append(_call_record(run, code, fingerprint).model_dump_json().encode())
        return responses, pins, calls


def _call_record(run: dict[str, Any], module: str, fingerprint: str) -> CallRecord:
    return CallRecord(
        schema_version="model-call/1",
        run_id=run["run_id"],
        case_id=run["issuer_id"],
        pathway=PATHWAY,
        module_id=module,
        step_id=module,
        attempt=1,
        call_index=0,
        config_id=run["run_id"],
        provider="synthetic",
        requested_model="synthetic",
        reported_model="synthetic",
        requested_effort="synthetic",
        invocation_digest=fingerprint,
        request_id="synthetic",
        http_status=None,
        started_at=START,
        first_byte_at=None,
        finished_at=START,
        input_tokens=0,
        cached_read_tokens=0,
        cache_write_tokens=0,
        output_tokens=0,
        reasoning_tokens=0,
        reserved_usd=Decimal(0),
        settled_usd=Decimal(0),
        cost_status="computed",
        tool_calls=(),
        submit_sha256=None,
        error_class=None,
        error=None,
    )


def _event_log() -> bytes:
    events = [{"event": "launch_started"}]
    for module in REAL_MODULES:
        events += [
            {"event": event, "module": module} for event in ("module_started", "module_accepted")
        ]
    events += [{"event": "delivery_started"}, {"event": "delivered"}]
    return b"".join(_json({"at": START.isoformat(), **event}) + b"\n" for event in events)


def _write_delivery(folder: Path, files: dict[str, bytes]) -> str:
    receipt = _json({"files": {name: library_index.sha256(raw) for name, raw in files.items()}})
    target = folder / "deliveries" / library_index.sha256(receipt)
    for name, raw in files.items():
        _put(target / name, raw)
    return _put(target / "delivery.json", receipt)


@dataclass
class Counters:
    data_js_opens_during_reads: int = 0
    state_json_opens_during_reads: int = 0
    downloads_files_written_on_plus_one: int = 0
    downloads_files_written_on_initial: int = 0


type Phase = Literal["read", "initial", "plus_one"]


class FileIO:
    """Count audit open events in the measured phases, including io.open and os.open."""

    def __init__(self, layout: Layout, *, count_opens: bool) -> None:
        self.engine = layout.engine
        self.state = layout.state
        self.count_opens = count_opens
        self.counters = Counters()
        self.phase: Phase | None = None
        self.denied_event: str | None = None

    @contextmanager
    def count(self, phase: Phase) -> Iterator[None]:
        self.phase = phase if self.count_opens else None
        try:
            yield
        finally:
            self.phase = None

    def audit(self, event: str, args: tuple[Any, ...]) -> None:
        if event == "open":
            if self.phase is not None:
                path, _, flags = args
                if isinstance(path, (str, bytes)):
                    self._file_open(Path(os.fsdecode(path)), flags)
            return
        if event in _REFUSED_EVENTS:
            self._refuse(event)
        if event in _PEER_EVENTS:
            peer = args[0] if event == "socket.getaddrinfo" else args[-1]
            host = peer[0] if isinstance(peer, tuple) else peer
            if host != HOST:
                self._refuse(event)

    def _refuse(self, event: str) -> None:
        self.denied_event = event
        raise RuntimeError(f"Benchmark allows numeric loopback only ({event})")

    def _file_open(self, path: Path, flags: int) -> None:
        writing = bool(flags & (os.O_WRONLY | os.O_RDWR))
        if writing and self.phase in {"initial", "plus_one"}:
            if (
                path.is_relative_to(self.engine)
                and "downloads" in path.relative_to(self.engine).parts
            ):
                if self.phase == "initial":
                    self.counters.downloads_files_written_on_initial += 1
                else:
                    self.counters.downloads_files_written_on_plus_one += 1
        elif self.phase == "read" and not writing:
            if path.name == "data.js" and path.parent == self.engine / "library":
                self.counters.data_js_opens_during_reads += 1
            if path.suffix == ".json" and path.parent == self.state:
                self.counters.state_json_opens_during_reads += 1


_active_io: FileIO | None = None
_audit_registration_attempted = False
_audit_installed = False


def _audit(event: str, args: tuple[Any, ...]) -> None:
    global _audit_installed
    if event == _AUDIT_SELF_TEST:
        _audit_installed = True
    elif (active := _active_io) is not None:
        active.audit(event, args)


@contextmanager
def _count_io(layout: Layout, *, count_opens: bool = True) -> Iterator[FileIO]:
    global _active_io, _audit_registration_attempted
    if _active_io is not None:
        raise RuntimeError("Run the benchmark sequentially")
    if not _audit_installed:
        try:
            # A rejected self-test can leave the callback registered. Retry the test only.
            if not _audit_registration_attempted:
                _audit_registration_attempted = True
                sys.addaudithook(_audit)
            sys.audit(_AUDIT_SELF_TEST)
        except Exception as error:
            raise RuntimeError("Benchmark audit hook registration failed") from error
        if not _audit_installed:
            raise RuntimeError("Benchmark audit hook registration failed")
    active = _active_io = FileIO(layout, count_opens=count_opens)
    try:
        yield active
        if active.denied_event is not None:
            raise RuntimeError(f"Benchmark refused outbound traffic ({active.denied_event})")
    finally:
        _active_io = None


@dataclass(frozen=True)
class Sample:
    ms: float
    response_bytes: int
    status_code: int | None


@dataclass
class Measurements:
    samples: dict[str, list[Sample]] = field(default_factory=dict)

    def add(self, name: str, sample: Sample) -> None:
        self.samples.setdefault(name, []).append(sample)

    def summary(self) -> dict[str, dict[str, int | float | None]]:
        return {name: _summarize(samples) for name, samples in self.samples.items()}


def _summarize(samples: list[Sample]) -> dict[str, int | float | None]:
    times = [sample.ms for sample in samples]
    return {
        "median_ms": median(times),
        "iqr_ms": percentile(times, 75) - percentile(times, 25),
        "min_ms": min(times),
        "max_ms": max(times),
        "response_bytes": median([sample.response_bytes for sample in samples]),
        "status_code": samples[0].status_code,
    }


def _artifact_bytes(engine: Path) -> dict[str, int]:
    library = engine / "library"
    sizes = {}
    for filename, key in (("data.js", "data_js_bytes"), ("library.db", "library_db_bytes")):
        path = library / filename
        sizes[key] = path.stat().st_size if path.is_file() else 0
    return sizes


def _publish(engine: Path, expected: int) -> tuple[Sample, dict[str, int]]:
    started = perf_counter()
    library = update_library.publish(engine)
    elapsed = (perf_counter() - started) * 1000
    if len(library.runs) != expected or library.excluded:
        raise RuntimeError(
            f"Expected {expected} admitted runs, got {len(library.runs)}: {library.excluded}"
        )
    sizes = _artifact_bytes(engine)
    return Sample(elapsed, sum(sizes.values()), None), sizes


@dataclass
class Clock:
    now: datetime = START

    def read(self) -> datetime:
        return self.now


@contextmanager
def _server(layout: Layout, clock: Clock) -> Iterator[int]:
    """Serve the published fixture without startup republishing or screen polling."""
    factory = live_builder.make_coverage_service

    def coverage_service(
        deps: live_builder.LiveDeps,
    ) -> tuple[CoverageService, SignalProjectionReader]:
        return factory(replace(deps, clock=clock.read))

    try:
        with (
            patch.object(live_builder, "make_coverage_service", coverage_service),
            # Preserve the published bytes and SQLite cache across server restarts.
            patch.object(Scheduler, "_rebuild", lambda _scheduler: None),
            patch.object(react_frontend, "_screen_notifications", lambda *_a, **_kw: nullcontext()),
            ExitStack() as stack,
        ):
            # HTTPServer.server_bind otherwise does a reverse lookup, even for loopback.
            with patch.object(socket, "getfqdn", return_value=HOST):
                server = stack.enter_context(
                    react_frontend.make_server(
                        layout.root,
                        web=layout.root.parent / "web",
                        environ={},
                        local_user="Benchmark Analyst",
                        accounts_dir=layout.root.parent / "accounts",
                    )
                )
            server.daemon_threads = False
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            thread.start()
            try:
                yield server.advertised_port
            finally:
                server.shutdown()
                thread.join()
    finally:
        market._release_counter_fds(layout.root)


def _request(port: int, path: str, body: bytes | None = None) -> tuple[Sample, dict[str, Any]]:
    method = "GET" if body is None else "POST"
    headers = {"Origin": f"http://{HOST}:{port}", "Content-Type": "application/json"}
    started = perf_counter()
    with closing(HTTPConnection(HOST, port, timeout=15)) as connection:
        connection.request(method, path, body, headers)
        reply = connection.getresponse()
        raw = reply.read()
    elapsed = (perf_counter() - started) * 1000
    if reply.status != 200:
        raise RuntimeError(f"{method} {path} returned {reply.status}: {raw[:500]!r}")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not payload:
        raise RuntimeError(f"{method} {path} returned an empty or unexpected JSON response")
    return Sample(elapsed, len(raw), reply.status), payload


@dataclass(frozen=True)
class RestartProbe:
    pid: int
    revision: str
    sample: Sample
    counters: Counters


def _serve_restart_probe(layout: Layout, clock: Clock, *, count_opens: bool) -> RestartProbe:
    with (
        _count_io(layout, count_opens=count_opens) as monitor,
        _server(layout, clock) as port,
        monitor.count("read"),
    ):
        sample, payload = _request(port, QUERY, b"{}")
        if not payload["data"]["rows"]:
            raise RuntimeError("Cold Coverage query did not return any synthetic issuers")
    return RestartProbe(os.getpid(), payload["snapshotRevision"], sample, monitor.counters)


def _stop_probe(proc: BaseProcess) -> None:
    if proc.is_alive():
        proc.terminate()
        proc.join(timeout=5.0)
    if proc.is_alive():
        proc.kill()
        proc.join(timeout=2.0)


def _restart_probe_worker(
    conn: Connection[Any, Any], root_path: str, now_iso: str, count_opens: bool
) -> None:
    try:
        probe = _serve_restart_probe(
            Layout(Path(root_path).resolve()),
            Clock(datetime.fromisoformat(now_iso)),
            count_opens=count_opens,
        )
        conn.send(("ok", asdict(probe)))
    except Exception as error:
        conn.send(("err", f"{type(error).__name__}: {error}"))
        raise
    finally:
        conn.close()


def _run_restart_probe(layout: Layout, clock: Clock, *, count_opens: bool) -> RestartProbe:
    ctx = multiprocessing.get_context("spawn")
    recv_conn, send_conn = ctx.Pipe(duplex=False)
    proc = ctx.Process(
        target=_restart_probe_worker,
        args=(send_conn, str(layout.root), clock.now.isoformat(), count_opens),
    )
    proc.start()
    send_conn.close()
    try:
        if not recv_conn.poll(60.0):
            _stop_probe(proc)
            raise RuntimeError("Coverage restart probe timed out after 60s")
        try:
            status, result = recv_conn.recv()
        except EOFError as error:
            _stop_probe(proc)
            raise RuntimeError(
                f"Coverage restart probe exited {proc.exitcode} without result"
            ) from error
    finally:
        recv_conn.close()
    proc.join(timeout=10.0)
    if proc.exitcode is None:
        _stop_probe(proc)
        raise RuntimeError("Coverage restart probe did not exit cleanly")
    if proc.exitcode:
        detail = result if status == "err" else f"exit code {proc.exitcode}"
        raise RuntimeError(f"Coverage restart probe exited {proc.exitcode}: {detail}")
    if status != "ok":
        raise RuntimeError(f"Coverage restart probe failed: {result}")
    return RestartProbe(
        result["pid"],
        result["revision"],
        Sample(**result["sample"]),
        Counters(**result["counters"]),
    )


@dataclass(frozen=True)
class ReadBenchmark:
    settings: Settings
    layout: Layout
    results: Measurements
    monitor: FileIO
    clock: Clock = field(default_factory=Clock)

    def record(self, name: str, port: int, path: str, body: bytes | None = None) -> dict[str, Any]:
        sample, payload = _request(port, path, body)
        self.results.add(name, sample)
        return payload

    def run(self, folder: str) -> None:
        with _server(self.layout, self.clock) as port, self.monitor.count("read"):
            with admission._LOCK:
                admission._kept = admission._kept_chip_index = None
            library = self.record("get_library_cold", port, "/connected/library")
            if len(library["catalogue"]["real"]) != self.settings.runs:
                raise RuntimeError("Connected Library did not show every synthetic run")
            self._warm_reads(port, folder)
            revision = self._coverage(port)
        for _ in range(self.settings.iterations):
            self._record_restart(revision)

    def _record_restart(self, revision: str) -> None:
        probe = _run_restart_probe(self.layout, self.clock, count_opens=self.monitor.count_opens)
        if probe.pid == os.getpid() or probe.revision != revision:
            raise RuntimeError(
                "Coverage restart probe did not reproduce the revision in a new process"
            )
        self.results.add("post_coverage_query_cold_restart", probe.sample)
        totals = self.monitor.counters
        totals.data_js_opens_during_reads += probe.counters.data_js_opens_during_reads
        totals.state_json_opens_during_reads += probe.counters.state_json_opens_during_reads

    def _warm_reads(self, port: int, folder: str) -> None:
        paths = {
            "get_library": "/connected/library",
            "get_evidence_page": "/connected/library/evidence?limit=50",
            "get_evidence_search": "/connected/library/evidence?"
            + urlencode({"q": SEARCH, "limit": 50}),
            "get_snapshot_single_run": "/connected/snapshot?" + urlencode({"run": folder}),
        }
        for _ in range(self.settings.warmup):
            for path in paths.values():
                _request(port, path)
        for _ in range(self.settings.iterations):
            for name, path in paths.items():
                payload = self.record(name, port, path)
                if name.startswith("get_evidence") and not payload["documents"]:
                    raise RuntimeError(f"{name} found no synthetic evidence")
                if name == "get_snapshot_single_run" and payload["reportFolder"] != folder:
                    raise RuntimeError("Snapshot returned the wrong synthetic report")

    def _coverage(self, port: int) -> str:
        meta = "/connected/coverage/meta"
        _, seeded = _request(port, meta)
        revision = str(seeded["snapshotRevision"])
        _, primed = _request(port, QUERY, b"{}")
        if not primed["data"]["rows"]:
            raise RuntimeError("Coverage did not return any synthetic issuers")
        for _ in range(self.settings.warmup):
            _request(port, meta)
            _request(port, QUERY, b"{}")
        for _ in range(self.settings.iterations):
            metadata = self.record("get_coverage_meta_warm", port, meta)
            result = self.record("post_coverage_query_warm", port, QUERY, b"{}")
            if metadata["snapshotRevision"] != revision or result["snapshotRevision"] != revision:
                raise RuntimeError("Coverage changed revision during warm reads")
        for _ in range(self.settings.iterations):
            self.clock.now += timedelta(hours=1)
            result = self.record("post_coverage_query_cold_hour", port, QUERY, b"{}")
            fresh = str(result["snapshotRevision"])
            if fresh == revision:
                raise RuntimeError("Coverage did not roll its revision into the next UTC hour")
            revision = fresh
        return revision


def _prepare_layout(base: Path) -> Layout:
    layout = ensure_layout(base / "r")
    web = base / "web"
    web.mkdir()
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        "</head><body>Credit OS benchmark</body></html>",
        encoding="utf-8",
    )
    return layout


@dataclass(frozen=True)
class PassResult:
    metrics: Measurements
    counters: Counters
    initial_bytes: dict[str, int]
    final_bytes: dict[str, int]


def _run_pass(settings: Settings, fixture: Fixture, *, count_opens: bool) -> PassResult:
    layout = fixture.layout
    metrics = Measurements()
    with _count_io(layout, count_opens=count_opens) as monitor, derived.reuse(derived.Derived()):
        folders = [fixture.add_run(index) for index in range(settings.runs)]
        with monitor.count("initial"):
            initial, initial_bytes = _publish(layout.engine, settings.runs)
        metrics.add("publish_initial", initial)
        ReadBenchmark(settings, layout, metrics, monitor).run(folders[-1])
        fixture.add_run(settings.runs)
        with monitor.count("plus_one"):
            plus_one, sizes = _publish(layout.engine, settings.runs + 1)
        metrics.add("publish_plus_one", plus_one)
    return PassResult(metrics, monitor.counters, initial_bytes, sizes)


def _benchmark(settings: Settings, base: Path) -> dict[str, Any]:
    layout = _prepare_layout(base / "t")
    fixture = Fixture.create(layout, settings.runs)
    timing = _run_pass(settings, fixture, count_opens=False)
    counting = replace(fixture, layout=_prepare_layout(base / "i"))
    io = _run_pass(settings, counting, count_opens=True)
    return {
        "git_sha": git(ROOT, "rev-parse", "HEAD").strip(),
        "runs_count": settings.runs,
        "iterations": settings.iterations,
        "warmup": settings.warmup,
        "storage_mode": "library_db"
        if (layout.engine / "library" / "library.db").is_file()
        else "data_js",
        **timing.final_bytes,
        "initial_publication_bytes": timing.initial_bytes,
        "admitted_initial": settings.runs,
        "admitted_plus_one": settings.runs + 1,
        "operations": timing.metrics.summary(),
        **asdict(io.counters),
    }


def _temp_root() -> str | None:
    if os.name == "nt":
        return None
    temp = tempfile.gettempdir()
    # Keep benchmark roots well below inbox.layout.MAX_ROOT (80 chars) on macOS (/var/folders/...).
    if len(temp) <= 20:
        return temp
    return str(Path(os.sep, "tmp"))


def benchmark(settings: Settings) -> dict[str, Any]:
    with TemporaryDirectory(dir=_temp_root(), prefix="b") as directory:
        return _benchmark(settings, Path(directory).resolve())


def _print_summary(result: dict[str, Any], write: Callable[[str], None] = print) -> None:
    write(
        f"Credit OS benchmark · {result['git_sha'][:12]} · {result['runs_count']} runs"
        f" · {result['storage_mode']}"
    )
    write("\n| Operation | Median ms | IQR ms | Min ms | Max ms | Bytes | HTTP status |")
    write("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for name, row in result["operations"].items():
        write(
            f"| {name} | {row['median_ms']:.3f} | {row['iqr_ms']:.3f} | {row['min_ms']:.3f} | "
            f"{row['max_ms']:.3f} | {row['response_bytes']:g} | {row['status_code'] or '—'} |"
        )
    write(
        f"\nRead opens · data.js {result['data_js_opens_during_reads']:,}"
        f" · state JSON {result['state_json_opens_during_reads']:,}"
    )
    write(
        f"Download writes · initial {result['downloads_files_written_on_initial']:,}"
        f" · +1 publish {result['downloads_files_written_on_plus_one']:,}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    defaults = Settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=defaults.runs)
    parser.add_argument("--iterations", type=int, default=defaults.iterations)
    parser.add_argument("--warmup", type=int, default=defaults.warmup)
    parser.add_argument("--out-json", type=Path)
    parser.add_argument(
        "--restart-probe", nargs=2, metavar=("ROOT", "TIME"), help=argparse.SUPPRESS
    )
    parser.add_argument("--count-opens", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.restart_probe:
        root, now = args.restart_probe
        probe = _serve_restart_probe(
            Layout(Path(root).resolve()),
            Clock(datetime.fromisoformat(now)),
            count_opens=args.count_opens,
        )
        print(json.dumps(asdict(probe), allow_nan=False))
        return 0
    try:
        settings = Settings(args.runs, args.iterations, args.warmup, args.out_json)
    except ValueError as error:
        parser.error(str(error))
    result = benchmark(settings)
    _print_summary(result)
    if settings.out_json is not None:
        settings.out_json.parent.mkdir(parents=True, exist_ok=True)
        settings.out_json.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
