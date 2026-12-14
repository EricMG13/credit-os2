from __future__ import annotations

import json
import os
from math import isfinite
from pathlib import Path

import pytest

from deploy_workflow.inbox.layout import Layout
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
    layout = Layout(tmp_path)
    data = layout.engine / "library" / "data.js"
    state = layout.state / "run.json"
    download = layout.engine / ".library-new-example" / "downloads" / "run" / "CP-1.md"
    for path in (data, state, download):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")

    with bench._count_io(layout) as monitor:
        data.read_bytes()  # Server startup is outside the measured read phase.
        with monitor.count("initial"):
            download.write_bytes(b"initial fixture")
        with monitor.count("read"):
            data.read_bytes()
            os.close(os.open(state, os.O_RDONLY))
            download.read_bytes()
        with monitor.count("plus_one"):
            download.write_bytes(b"fresh fixture")
            download.read_bytes()
    assert monitor.counters == bench.Counters(1, 1, 1, 1)
