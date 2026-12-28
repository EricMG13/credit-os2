from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager, nullcontext
from math import isfinite
from pathlib import Path

import pytest

from deploy_workflow import derived
from deploy_workflow.inbox import layout as inbox_layout
from deploy_workflow.inbox.layout import Layout
from react_frontend import admission
from tools import benchmark_library_coverage_db as bench

HTTP_OPERATIONS = {
    "get_library",
    "get_library_cold",
    "get_evidence_page",
    "get_evidence_search",
    "get_coverage_meta_warm",
    "post_coverage_query_warm",
    "post_coverage_query_cold_hour",
    "post_coverage_query_cold_restart",
    "get_snapshot_single_run",
}
PUBLICATIONS = {"publish_initial", "publish_plus_one"}
COUNTERS = (
    "data_js_opens_during_reads",
    "state_json_opens_during_reads",
    "downloads_files_written_on_plus_one",
)


def test_cli_publishes_and_measures_connected_routes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "benchmark.json"
    assert (
        bench.main(["--runs", "4", "--iterations", "2", "--warmup", "1", "--out-json", str(output)])
        == 0
    )
    report = json.loads(output.read_bytes())
    assert len(report["git_sha"]) == 40
    assert report["runs_count"] == report["admitted_initial"] == 4
    assert report["admitted_plus_one"] == 5
    assert (report["iterations"], report["warmup"]) == (2, 1)
    assert set(report["operations"]) == HTTP_OPERATIONS | PUBLICATIONS
    for name, row in report["operations"].items():
        assert row["status_code"] == (200 if name in HTTP_OPERATIONS else None)
        assert row["response_bytes"] > 0
        assert row["min_ms"] <= row["median_ms"] <= row["max_ms"]
        for key in ("median_ms", "iqr_ms", "min_ms", "max_ms", "response_bytes"):
            assert isfinite(row[key]) and row[key] >= 0
    for key in COUNTERS:
        assert type(report[key]) is int and report[key] >= 0
    assert report["downloads_files_written_on_initial"] == 60
    if report["storage_mode"] == "data_js":
        assert report["data_js_bytes"] > 0 and report["library_db_bytes"] == 0
        assert report["data_js_opens_during_reads"] > 0
        assert report["state_json_opens_during_reads"] > 0
        assert report["downloads_files_written_on_plus_one"] == 75
    else:
        assert report["storage_mode"] == "library_db" and report["library_db_bytes"] > 0
        assert report["downloads_files_written_on_plus_one"] == 15
        if report["data_js_bytes"] == 0:
            assert report["data_js_opens_during_reads"] == 0
    assert "| get_library_cold |" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("option", "value"), [("--runs", "501"), ("--iterations", "21"), ("--warmup", "-1")]
)
def test_cli_rejects_out_of_bounds_work(
    option: str, value: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as error:
        bench.main([option, value])
    assert error.value.code == 2
    assert f"{option} must be between" in capsys.readouterr().err


def test_open_counts_use_the_phase_and_path(tmp_path: Path) -> None:
    layout = Layout(tmp_path / "downloads" / "workspace")
    data = layout.engine / "library" / "data.js"
    database = layout.engine / "library" / "library.db"
    state = layout.state / "run.json"
    download = layout.engine / ".library-new-example" / "downloads" / "run" / "CP-1.md"
    for path in (data, database, state, download):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")

    with bench._count_io(layout) as monitor:
        data.read_bytes()  # Server startup is outside the measured read phase.
        with monitor.count("initial"):
            data.write_bytes(b"publication")
            database.write_bytes(b"publication")
            download.write_bytes(b"initial fixture")
        with monitor.count("read"):
            data.read_bytes()
            os.close(os.open(state, os.O_RDONLY))
            download.read_bytes()
        with monitor.count("plus_one"):
            download.write_bytes(b"fresh fixture")
            download.read_bytes()
    assert monitor.counters == bench.Counters(1, 1, 1, 1)


@pytest.mark.parametrize(
    ("event", "args"),
    [
        ("socket.gethostbyaddr", (bench.HOST,)),
        ("socket.gethostbyname", (bench.HOST,)),
        ("socket.getnameinfo", ((bench.HOST, 80),)),
        ("socket.sendmsg", (None, None)),
    ],
)
def test_audit_refuses_resolver_calls_and_sendmsg(tmp_path, event, args):
    with pytest.raises(RuntimeError, match=event), bench._count_io(Layout(tmp_path)):
        sys.audit(event, *args)


def test_http_server_startup_skips_reverse_lookup(tmp_path, monkeypatch):
    @contextmanager
    def check_startup(*_args, **_kwargs):
        socket.getfqdn(bench.HOST)
        pytest.fail("Expected the probe to stop at startup")
        yield

    def reverse_lookup(_host):
        pytest.fail("Server startup attempted a reverse lookup")

    monkeypatch.setattr(socket, "gethostbyaddr", reverse_lookup)
    monkeypatch.setattr(bench.react_frontend, "make_server", check_startup)
    with (
        pytest.raises(pytest.fail.Exception, match="stop at startup"),
        bench._server(Layout(tmp_path), bench.Clock()),
    ):
        pytest.fail("Startup should have stopped before serving")


def test_rejected_audit_registration_aborts_in_a_new_interpreter():
    script = """
import sys
from pathlib import Path
from tools import benchmark_library_coverage_db as bench

def refuse_registration(event, args):
    if event == 'sys.addaudithook':
        raise RuntimeError('registration rejected')

sys.addaudithook(refuse_registration)
with bench._count_io(bench.Layout(Path.cwd())):
    raise AssertionError('benchmark ran without an audit hook')
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=bench.ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "RuntimeError: Benchmark audit hook registration failed" in result.stderr


def test_audit_self_test_retry_does_not_register_twice(tmp_path):
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    state = layout.state / "run.json"
    state.write_bytes(b"{}")
    script = """
import sys
from pathlib import Path
from tools import benchmark_library_coverage_db as bench

blocked = False
def refuse_first_self_test(event, args):
    global blocked
    if event == 'credit_os.benchmark.self_test' and not blocked:
        blocked = True
        raise RuntimeError('self-test rejected')

sys.addaudithook(refuse_first_self_test)
state = Path(sys.argv[1])
layout = bench.Layout(state.parents[2])
try:
    with bench._count_io(layout):
        raise AssertionError('benchmark ran without a successful self-test')
except RuntimeError:
    pass
with bench._count_io(layout) as monitor, monitor.count('read'):
    state.read_bytes()
assert monitor.counters.state_json_opens_during_reads == 1, monitor.counters
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(state)],
        cwd=bench.ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_cold_library_request_clears_both_admission_caches(tmp_path, monkeypatch):
    @contextmanager
    def server(_layout, _clock):
        yield 0

    def check_cold_first_request(_port, path, _body=None):
        assert path == "/connected/library"
        assert admission._kept is None
        assert admission._kept_chip_index is None
        raise FirstRequestChecked

    class FirstRequestChecked(Exception): ...

    chips = {}
    monkeypatch.setattr(admission, "_kept", ("warm", {"chips": chips}))
    monkeypatch.setattr(admission, "_kept_chip_index", (chips, {}))
    monkeypatch.setattr(bench, "_server", server)
    monkeypatch.setattr(bench, "_request", check_cold_first_request)
    layout = Layout(tmp_path)
    with bench._count_io(layout) as monitor, pytest.raises(FirstRequestChecked):
        bench.ReadBenchmark(bench.Settings(runs=1), layout, bench.Measurements(), monitor).run(
            "run"
        )


def test_restart_probe_loads_published_coverage_in_fresh_process():
    script = """
import sys
from unittest.mock import patch
from react_frontend import admission
from tools import benchmark_library_coverage_db as bench

request = bench._request
def check_cold_request(*args):
    assert admission._kept is None
    assert admission._kept_chip_index is None
    return request(*args)

builder = bench.live_builder
with (
    patch.object(bench, '_request', check_cold_request),
    patch.object(builder, 'build_live_universe', wraps=builder.build_live_universe) as build,
):
    assert bench.main(sys.argv[1:]) == 0
    build.assert_called_once()
"""
    with tempfile.TemporaryDirectory(dir=None if os.name == "nt" else "/tmp", prefix="b") as base:
        layout = bench._prepare_layout(Path(base).resolve())
        bench.Fixture.create(layout, 1).add_run(0)
        bench._publish(layout.engine, 1)
        args = [
            sys.executable,
            "-c",
            script,
            "--restart-probe",
            str(layout.root),
            bench.START.isoformat(),
            "--count-opens",
        ]
        result = subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)
        assert result.returncode == 0, result.stderr
        probe = json.loads(result.stdout)
        assert probe["pid"] != os.getpid()
        assert probe["revision"]
        assert probe["sample"]["status_code"] == 200
        assert probe["sample"]["response_bytes"] > 0
        if (layout.engine / "library" / "data.js").is_file():
            assert probe["counters"]["data_js_opens_during_reads"] > 0
            assert probe["counters"]["state_json_opens_during_reads"] > 0


def test_publication_timing_and_open_counts_use_equivalent_passes(tmp_path, monkeypatch):
    publications = []
    reads = []
    publish = bench._publish

    def observe_publication(engine, expected):
        monitor = bench._active_io
        assert monitor is not None
        publications.append((expected, monitor.phase, derived._ACTIVE.get()))
        with pytest.raises(RuntimeError, match="socket.gethostbyaddr"):
            sys.audit("socket.gethostbyaddr", bench.HOST)
        monitor.denied_event = None  # The probe does not call the system resolver.
        return publish(engine, expected)

    def observe_reads(read_benchmark, folder):
        with read_benchmark.monitor.count("read"):
            reads.append((folder, read_benchmark.monitor.phase, read_benchmark.clock.now))

    monkeypatch.setattr(bench, "_publish", observe_publication)
    monkeypatch.setattr(bench.ReadBenchmark, "run", observe_reads)
    monkeypatch.setattr(inbox_layout, "MAX_ROOT", len(str(tmp_path)) + 4)
    bench._benchmark(bench.Settings(runs=1), tmp_path)
    assert [(n, phase) for n, phase, _ in publications] == [
        (1, None),
        (2, None),
        (1, "initial"),
        (2, "plus_one"),
    ]
    assert reads == [(reads[0][0], None, bench.START), (reads[0][0], "read", bench.START)]
    timing_store, timing_plus_one, count_store, count_plus_one = [
        store for _, _, store in publications
    ]
    assert isinstance(timing_store, derived.Derived) and timing_store is timing_plus_one
    assert isinstance(count_store, derived.Derived) and count_store is count_plus_one
    assert timing_store is not count_store
    assert len(timing_store) == len(count_store) > 0
    assert timing_store.hits == count_store.hits


@pytest.mark.skipif(os.name == "nt", reason="POSIX uses an explicit short temporary root")
def test_benchmark_ignores_long_posix_tmpdir(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    choices = []

    def temporary_directory(*, dir=None, prefix):
        choices.append((dir, prefix))
        return nullcontext(str(tmp_path))

    monkeypatch.setattr(bench, "TemporaryDirectory", temporary_directory)
    monkeypatch.setattr(bench, "_benchmark", lambda _settings, _base: {})
    bench.benchmark(bench.Settings())
    assert choices == [("/tmp", "b")]


@pytest.mark.skipif(os.name == "nt", reason="POSIX temp root selection")
def test_benchmark_uses_short_posix_tempdir_when_available(tmp_path, monkeypatch):
    short_dir = str(Path(os.sep, "tmp"))
    monkeypatch.setattr(tempfile, "tempdir", short_dir)
    choices = []

    def temporary_directory(*, dir=None, prefix):
        choices.append((dir, prefix))
        return nullcontext(str(tmp_path))

    monkeypatch.setattr(bench, "TemporaryDirectory", temporary_directory)
    monkeypatch.setattr(bench, "_benchmark", lambda _settings, _base: {})
    bench.benchmark(bench.Settings())
    assert choices == [(short_dir, "b")]


def test_run_restart_probe_uses_spawned_process_without_subprocess() -> None:
    assert "subprocess" not in bench.__dict__
    with tempfile.TemporaryDirectory(dir=None if os.name == "nt" else "/tmp", prefix="b") as base:
        layout = bench._prepare_layout(Path(base).resolve())
        bench.Fixture.create(layout, 1).add_run(0)
        bench._publish(layout.engine, 1)
        probe = bench._run_restart_probe(layout, bench.Clock(bench.START), count_opens=True)
        assert probe.pid != os.getpid()
        assert probe.revision
        assert probe.sample.status_code == 200
        assert probe.sample.response_bytes > 0
        if (layout.engine / "library" / "data.js").is_file():
            assert probe.counters.data_js_opens_during_reads > 0
            assert probe.counters.state_json_opens_during_reads > 0


def test_cli_creates_missing_output_directories(tmp_path, monkeypatch):
    output = tmp_path / "new" / "nested" / "benchmark.json"
    monkeypatch.setattr(bench, "benchmark", lambda _settings: {"runs_count": 1})
    monkeypatch.setattr(bench, "_print_summary", lambda _result: None)
    assert bench.main(["--runs", "1", "--out-json", str(output)]) == 0
    assert json.loads(output.read_bytes()) == {"runs_count": 1}
