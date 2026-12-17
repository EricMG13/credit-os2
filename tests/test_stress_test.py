"""Tests for the bounded Monday-load stress harness (``tools/stress_test.py``)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

import tools.stress_test as st
from deploy_workflow import credit_snapshot, credit_snapshot_html, credit_snapshot_payload
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts import sessions as account_sessions
from deploy_workflow.accounts import store as account_store
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio
from deploy_workflow.signal import store as signal_store
from react_frontend import admission, sources

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_percentile_matches_exact_answer_key() -> None:
    assert st.percentile([], 50.0) == 0.0
    sample = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert st.percentile(sample, 50.0) == 30.0
    assert st.percentile(sample, 95.0) == 48.0
    assert st.percentile(sample, 99.0) == 49.6
    single = [42.0]
    assert st.percentile(single, 50.0) == 42.0
    assert st.percentile(single, 95.0) == 42.0
    assert st.percentile(single, 99.0) == 42.0


@pytest.mark.parametrize("bad_concurrency", ["101", "0"])
def test_concurrency_cap_enforced(bad_concurrency: str) -> None:
    with pytest.raises(SystemExit) as exc_info:
        st.parse_args(["--concurrency", bad_concurrency])
    assert exc_info.value.code == 2


@pytest.mark.parametrize("bad_runs", ["201", "5"])
def test_runs_cap_enforced(bad_runs: str) -> None:
    with pytest.raises(SystemExit) as exc_info:
        st.parse_args(["--runs", bad_runs])
    assert exc_info.value.code == 2


def test_fixture_builder_produces_valid_data_js_auth_signal_and_deliverable() -> None:
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="cos-st-test-") as tmp:
        info = st.build_fixture(Path(tmp), 12)
        raw_js = (info.root / "_engine" / "library" / "data.js").read_text(encoding="utf-8")
        prefix = "window.CREDIT_OS_DATA="
        assert raw_js.startswith(prefix)
        data = json.loads(raw_js.removeprefix(prefix).rstrip().rstrip(";"))
        assert len(data["catalogue"]["real"]) == 12
        assert len(data["workspace"]["runs"]) == 12
        lib_dir = info.root / "_engine" / "library"
        assert library_store.db_path(lib_dir).is_file()
        with closing(library_store.open_db(lib_dir, read_only=True)) as ldb:
            assert set(library_store.list_run_folders(ldb)) == set(info.all_run_folders)
            pub = sources.db_publication(ldb, admission._EMPTY_ADMISSION)
            assert len(pub["catalogue"]["real"]) == 12
            assert len(pub["workspace"]["runs"]) == 12

        now = datetime.now(UTC)
        adb = account_store.open_db(info.accounts_dir, create=False)
        try:
            admin = account_sessions.session_account(adb, info.admin_token, now=now)
            assert admin is not None and admin.profile_type == "admin"
            for tok in info.analyst_tokens:
                analyst = account_sessions.session_account(adb, tok, now=now)
                assert analyst is not None and analyst.profile_type == "analyst"
            for tok in info.reader_tokens:
                reader = account_sessions.session_account(adb, tok, now=now)
                assert reader is not None and reader.profile_type == "reader"
        finally:
            adb.close()

        sdb = signal_store.open_db(info.root)
        try:
            stories = sdb.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
            thr = sdb.execute("SELECT COUNT(*) FROM threads").fetchone()[0]
            assert stories == 60
            assert thr == 5
        finally:
            sdb.close()

        layout = Layout(info.root)
        stores = [rp.Store(reference_portfolio.standing_root(layout))]
        run_dir = layout.runs / info.real_run_id
        snap_run = credit_snapshot.load_run(run_dir, stores)
        payload = credit_snapshot_payload.build_payload(credit_snapshot.gather(snap_run))
        page = credit_snapshot_html.html_bytes(
            payload, assets_dir=info.web_dir / "snapshot-assets", public_dir=info.web_dir
        )
        assert page.startswith(b"<!doctype html>")


def test_end_to_end_smoke_run_all_scenarios(tmp_path: Path) -> None:
    json_out = tmp_path / "smoke-report.json"
    done = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "stress_test.py"),
            "--runs",
            "12",
            "--concurrency",
            "8",
            "--upload-mib",
            "1",
            "--swap-cycles",
            "3",
            "--json-out",
            str(json_out),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert json_out.is_file()
    report = json.loads(json_out.read_text(encoding="utf-8"))
    scenarios = report["scenarios"]
    assert set(scenarios) == set(st.SCENARIO_NAMES)
    for name in st.SCENARIO_NAMES:
        entry = scenarios[name]
        assert entry["total_requests"] > 0
        assert isinstance(entry["latency_ms"]["p50"], (int, float))
        assert isinstance(entry["latency_ms"]["p95"], (int, float))
        assert isinstance(entry["rss_mib"]["peak"], (int, float))
        assert isinstance(entry["peak_threads"], int)
        assert entry["peak_threads"] >= 1
    assert scenarios["signal_writes"]["sub_metrics"]["stories_ingested"] > 0


def test_has_anomalies_flags_non_cap_transport_errors_and_allows_cap_eof() -> None:
    assert (
        st._has_anomalies(
            [
                st.ScenarioResult(
                    name="mixed_reads", total_requests=300, ok_count=262, reset_or_timeouts=38
                )
            ]
        )
        is True
    )
    assert (
        st._has_anomalies(
            [
                st.ScenarioResult(
                    name="mid_publish_swap", total_requests=600, ok_count=599, eof_drops=1
                )
            ]
        )
        is True
    )
    assert (
        st._has_anomalies(
            [
                st.ScenarioResult(
                    name="signal_writes", total_requests=250, ok_count=249, connect_errors=1
                )
            ]
        )
        is True
    )
    assert (
        st._has_anomalies(
            [
                st.ScenarioResult(
                    name="connection_cap",
                    total_requests=80,
                    ok_count=64,
                    eof_drops=16,
                    connect_errors=0,
                    reset_or_timeouts=0,
                )
            ]
        )
        is False
    )

    tally_target = st.ScenarioResult(name="mixed_reads")
    for kind in ("connect_error", "eof_drop", "reset_or_timeout"):
        st._tally_reply(
            tally_target,
            st.HttpResponse(None, {}, b"", 1.0, error_kind=kind, error_detail=f"synthetic {kind}"),
        )
    assert len(tally_target.anomalies) == 3
    assert st._has_anomalies([tally_target]) is True


@pytest.mark.parametrize(
    "raw",
    [
        b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\npartial",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n10\r\nhello",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n",
        b"BADSTATUS\r\n\r\n",
    ],
)
def test_parse_http_reply_rejects_truncated_or_malformed_frames(raw: bytes) -> None:
    with pytest.raises(ValueError):
        st._parse_http_reply(raw)


def test_parse_scenarios_preserves_order_and_deduplicates() -> None:
    assert st._parse_scenarios("mixed_reads,auth_burst,mixed_reads") == (
        "mixed_reads",
        "auth_burst",
    )
