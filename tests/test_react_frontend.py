import dataclasses
import hashlib
import json
import os
import re
import shutil
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, get_args

import credit_snapshot_case as cs
import pytest
from web_serving import short_root

from deploy_workflow import (
    credit_snapshot,
    credit_snapshot_html,
    credit_snapshot_payload,
    http_base,
    library_index,
)
from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.inbox import activity, runs, startup
from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model.budget import Budget
from deploy_workflow.run_events import EVENTS, ModuleState, append_event
from deploy_workflow.run_start import reference_portfolio
from deploy_workflow.run_start.service import _Server
from react_frontend import _app_page, deliverables, make_server, run_activity

PROJECT = Path(__file__).resolve().parents[1]


@pytest.fixture
def web(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        '<script src="./assets/app.js"></script></head><body></body></html>',
        encoding="utf-8",
    )
    (tmp_path / "assets" / "app.js").write_text("void 0", encoding="utf-8")
    (tmp_path / "snapshot-assets").mkdir()
    (tmp_path / "snapshot-assets" / "snapshot.js").write_text("void 0;\n", encoding="utf-8")
    (tmp_path / "snapshot-assets" / "snapshot.css").write_text("body{}\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def root() -> Iterator[Path]:
    yield from short_root()


@pytest.fixture
def hosted(root: Path, web: Path) -> Iterator[_Server]:
    with make_server(root, web=web, environ={}) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def request(
    server: _Server,
    path: str,
    method: str = "GET",
    *,
    headers: Mapping[str, str] | None = None,
    body: str | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    try:
        connection.request(method, path, headers=headers or {}, body=body)
        reply = connection.getresponse()
        return reply.status, reply.read(), dict(reply.getheaders())
    finally:
        connection.close()


def test_react_page_routes_serve_the_build(hosted: _Server, web: Path) -> None:
    status, page, headers = request(hosted, "/")
    assert status == 200
    assert b'credit-os-backend" content="legacy"' in page
    assert b'credit-os-mode" content="live"' in page
    assert b'<meta name="credit-os-signal" content="on">' in page  # live mode hosts Signal
    assert b"connect-src 'self'" in page
    assert b"connect-src 'none'" in (web / "index.html").read_bytes()
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Cross-Origin-Resource-Policy"] == "same-origin"
    for path in ("/start", "/run/demo", "/report/demo/", "/report/Rapport%20%C3%89metteur"):
        assert request(hosted, path)[:2] == (200, page)
    assert b'src="/assets/app.js"' in page
    assert request(hosted, "/assets/app.js")[:2] == (200, b"void 0")
    assert request(hosted, "/run/demo/extra")[0] == 404
    for path in (
        "/report/%2e%2e",
        "/report/demo%2Fother",
        "/report/demo%5Cother",
        "/run/demo%20old",
    ):
        assert request(hosted, path)[0] == 404


def test_an_unknown_address_in_a_browser_gets_the_app_page_with_404(hosted: _Server) -> None:
    page = request(hosted, "/")[1]
    status, body, headers = request(hosted, "/nope", headers={"Accept": "text/html,*/*"})
    assert status == 404
    assert headers["Content-Type"].startswith("text/html")
    assert body == page
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Content-Security-Policy"] == "frame-ancestors 'none'"
    assert headers["Cache-Control"] == "no-store"
    status, body, headers = request(hosted, "/nope", headers={"Accept": "application/json"})
    assert status == 404
    assert not headers["Content-Type"].startswith("text/html")
    assert json.loads(body) == {"error": "not found"}
    status, body, headers = request(hosted, "/nope", headers={"Accept": "TEXT/HTML"})
    assert status == 404
    assert headers["Content-Type"].startswith("text/html")
    assert body == page


@pytest.mark.parametrize(
    "path",
    [
        "/connected/nope",
        "/api/nope",
        "/library/downloads/missing",
        "/signal/api",
        "/assets/nope.js",
        "/THIRD-PARTY-NOTICES.md",
    ],
)
def test_an_unknown_api_or_file_address_keeps_its_plain_404(hosted: _Server, path: str) -> None:
    status, body, headers = request(hosted, path, headers={"Accept": "text/html"})
    assert status == 404
    assert headers["Content-Type"].startswith("application/json")
    assert json.loads(body) == {"error": "not found"}
    assert body != request(hosted, "/")[1]


def _form_template() -> dict[str, Any]:
    """The example case the start form opens from: its settings, but no issuer (J2-002)."""
    template = json.loads((PROJECT / "cases/context/research-minimal.json").read_bytes())
    template["identity"].update(issuer_name="", issuer_id="")
    template["run"].pop("reporting_currency", None)
    return template


BICS_L1 = [  # AK-L8, the owner's list in its order
    "Communications",
    "Consumer Discretionary",
    "Consumer Staples",
    "Energy",
    "Financials",
    "Health Care",
    "Industrials",
    "Materials",
    "Real Estate",
    "Technology",
    "Utilities",
]
BICS_SERVED = {
    "l1": BICS_L1,
    "l2ByL1": {
        "Communications": ["Media", "Telecommunications"],
        "Consumer Discretionary": [
            "Consumer Discretionary Products",
            "Consumer Discretionary Services",
            "Retail & Wholesale - Discretionary",
        ],
        "Consumer Staples": ["Consumer Staple Products", "Retail & Wholesale - Staples"],
        "Energy": ["Oil & Gas", "Renewable Energy"],
        "Financials": ["Banking", "Financial Services", "Insurance"],
        "Health Care": ["Health Care", "Pharmaceuticals & Biotechnology"],
        "Industrials": ["Industrial Products", "Industrial Services", "Transportation & Logistics"],
        "Materials": ["Materials"],
        "Real Estate": ["Real Estate"],
        "Technology": ["Software & Tech Services", "Tech Hardware & Semiconductors"],  # AK-L9
        "Utilities": ["Utilities"],
    },
}


# Spec 2026-12-07-last-items 6.1A: no finished runs in these roots, so no typical time; depth is
# 1 + floor(5 * fewer / 9) over the nine offered pathways' module counts, worked by hand.
NO_RUN_PROFILES = {
    pathway: {"typical_minutes": None, "depth": depth}
    for pathway, depth in {
        "credit_screening": 1,
        "earnings_update": 1,
        "portfolio_decision": 1,
        "lite_credit_assessment": 1,
        "relative_value": 3,
        "covenant_refinancing": 3,
        "distressed_restructuring": 3,
        "credit_snapshot": 4,
        "deep_credit_assessment": 5,
    }.items()
}


def test_start_form_template_names_no_issuer(hosted: _Server) -> None:
    sent = json.loads(request(hosted, "/connected/context")[1])
    assert sent["identity"]["issuer_name"] == ""
    assert sent["identity"]["issuer_id"] == ""
    assert "Northbridge" not in json.dumps(sent["identity"])
    example = json.loads((PROJECT / "cases/context/research-minimal.json").read_bytes())
    assert example["identity"]["issuer_name"] == "Northbridge Group"  # the file itself is unchanged
    assert {k: v for k, v in sent["identity"].items() if k not in ("issuer_name", "issuer_id")} == {
        k: v for k, v in example["identity"].items() if k not in ("issuer_name", "issuer_id")
    }


def test_same_origin_service_and_submit_gate(hosted: _Server) -> None:
    assert json.loads(request(hosted, "/connected/context")[1]) == {
        **_form_template(),
        "copilot_models": {},
        "iq_inputs": False,
        "pathway_profiles": NO_RUN_PROFILES,
        "bics": BICS_SERVED,
    }
    assert request(hosted, "/connected/context", headers={"Origin": "http://other.test"})[0] == 403
    assert request(hosted, "/connected/snapshot", headers={"Host": "other.test"})[0] == 403
    assert request(hosted, "/api/submissions", "POST")[0] == 403
    origin = f"http://127.0.0.1:{hosted.server_address[1]}"
    headers = {"Origin": origin}
    status, body, _ = request(hosted, "/api/submissions", "POST", headers=headers)
    assert status == 200
    sid = json.loads(body)["id"]
    assert (
        request(hosted, f"/api/submissions/{sid}/submit", "POST", headers=headers, body="{}")[0]
        == 400
    )


def test_activity_uses_the_pinned_cap_and_curates_native_events(hosted: _Server) -> None:
    layout = hosted.scheduler.layout
    runs.save(
        layout,
        runs.Record(
            id="activity",
            pathway="credit_snapshot",
            folder="activity",
            status="interrupted",
            claimed_at="2026-10-31T12:00:00Z",
        ),
    )
    directory = layout.runs / "activity"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "workflow.json").write_text(
        '{"execution":"live-provider","provider_cap_usd":"50.00",'
        '"instructions":{"CP-0":{},"CP-1":{}}}',
        encoding="utf-8",
    )
    budget = Budget(Decimal(50), directory / "live")
    budget.reserve("call", Decimal(2), config_id="sol-medium")
    budget.settle("call", Decimal("1.25"))
    append_event(directory, "module_started", module="CP-0", reason="/local/file/path")
    append_event(directory, "module_accepted", module="CP-0")
    append_event(directory, "provider_call", body="private provider data")
    append_event(directory, "module_started", module="outside the prepared plan")
    status, raw, headers = request(hosted, "/connected/activity/activity")
    assert status == 200 and headers["Cache-Control"] == "no-store"
    record = json.loads(raw)
    assert "cap" not in record and "spent" not in record
    assert record["execution"] == "live-provider"
    internal = run_activity.reply(layout, "activity").body
    assert internal["cap"] == "50.00" and Decimal(internal["spent"]) == Decimal("1.25")
    assert record["modules"] == [["CP-0", "done"], ["CP-1", "waiting"], ["Report", "waiting"]]
    assert [event["kind"] for event in record["events"]] == ["module_started", "module_accepted"]
    assert set(record["events"][0]) == {"kind", "at", "module"}
    assert record["held_reason"] == ""
    # A stop ends the module that was running. The service's hold reaches the page of a run that
    # waits on it: one kept "running" after its log ended; not an ended one, nor a running one.
    append_event(directory, "module_started", module="CP-1")
    append_event(directory, "stopped", reason="provider")
    held = f"the library could not be rebuilt ({layout.root.resolve()}/x: disk full)"
    activity.write(layout, {"updated": "", "held": held, "runs": []})
    record = json.loads(request(hosted, "/connected/activity/activity")[1])
    assert record["modules"] == [["CP-0", "done"], ["CP-1", "stopped"], ["Report", "waiting"]]
    assert record["stopped_module"] is None
    assert record["held_reason"] == ""  # interrupted: ended, not held
    saved = runs.load_readable(layout)[0]
    runs.save(
        layout, dataclasses.replace(next(r for r in saved if r.id == "activity"), status="running")
    )
    reason = json.loads(request(hosted, "/connected/activity/activity")[1])["held_reason"]
    assert (
        reason.startswith("the library could not be rebuilt (") and str(layout.root) not in reason
    )
    append_event(directory, "module_started", module="CP-1")  # a later launch runs again
    record = json.loads(request(hosted, "/connected/activity/activity")[1])
    assert record["held_reason"] == "" and "stopped_module" not in record
    (directory / EVENTS).write_text("invalid event\n{}\n", encoding="utf-8")
    assert json.loads(request(hosted, "/connected/activity/activity")[1])["events"] is None
    assert request(hosted, "/connected/activity/unknown")[0] == 404


def test_the_react_pages_status_words_are_the_services() -> None:
    """The React pages copy the run statuses and module states the service sends (api.ts); a word
    missing there breaks a lookup table, one the service never sends is a dead branch."""
    api = (Path(__file__).parents[1] / "web/src/pages/connected/api.ts").read_text("utf-8")

    def union(pattern: str) -> list[str]:
        match = re.search(pattern, api)
        assert match is not None, pattern
        return re.findall(r'"(\w+)"', match[1])

    statuses = list(get_args(runs.Status))
    assert union(r"export type RunStatus =([^;]*);") == statuses
    ended = [s for s in statuses if s not in ("queued", "running", "finished")]
    assert union(r"export type EndedRun = [^&]*& \{\s*status:([^;]*);") == ended
    assert union(r"export type ConnectedModuleState =([^;]*);") == list(get_args(ModuleState))
    assert list(run_activity._ENDED) == ended


def test_activity_list_shows_runs_in_progress_without_spend_or_file_names(hosted: _Server) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    layout = scheduler.layout
    for record in (
        runs.Record(
            id="b-queued",
            pathway="credit_snapshot",
            folder="b-queued",
            status="queued",
            claimed_at="2026-10-31T12:00:00Z",
            issuer_name="Harbour Packaging",
            reason="3 runs are already running",
        ),
        runs.Record(
            id="a-running",
            pathway="credit_snapshot",
            folder="a-running",
            status="running",
            claimed_at="2026-10-31T12:00:00Z",
            issuer_name="Meridian Foods",
            started_at="2026-10-31T12:01:00Z",
            files=("annual-report.pdf", "notes.pdf"),
            submitted_by="Dana Reyes",
            name_differs=True,
        ),
        runs.Record(
            id="c-finished",
            pathway="credit_snapshot",
            folder="c-finished",
            status="finished",
            claimed_at="2026-10-31T11:00:00Z",
            ended_at="2026-10-31T11:30:00Z",
        ),
    ):
        runs.save(layout, record)
    directory = layout.runs / "a-running"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "workflow.json").write_text(
        '{"instructions":{"CP-0":{},"CP-1":{}}}', encoding="utf-8"
    )
    append_event(directory, "module_started", module="CP-0")
    append_event(directory, "module_accepted", module="CP-0")
    held = "daily limit of 30 runs reached; waiting until tomorrow"
    assert json.loads(request(hosted, "/connected/activity")[1])["held"] == ""
    activity.write(layout, {"updated": "", "cap": "20", "held": held, "runs": []})

    status, raw, headers = request(hosted, "/connected/activity")

    assert status == 200 and headers["Cache-Control"] == "no-store"
    listing = json.loads(raw)
    assert set(listing) == {"updated", "held", "runs", "ended", "ended_total", "unreadable"}
    assert listing["held"] == held
    running, queued = listing["runs"]
    assert running == {
        "id": "a-running",
        "issuer_name": "Meridian Foods",
        "pathway": "credit_snapshot",
        "status": "running",
        "reason": "",
        "submitted_by": "Dana Reyes",
        "started_at": "2026-10-31T12:01:00Z",
        "name_differs": True,
        "stalled": False,
        "files": 2,
        "modules": [["CP-0", "done"], ["CP-1", "waiting"], ["Report", "waiting"]],
    }
    assert (queued["id"], queued["status"], queued["reason"], queued["files"]) == (
        "b-queued",
        "queued",
        "3 runs are already running",
        0,
    )
    assert set(queued) == set(running)
    page_status, _, page_headers = request(hosted, "/runs")
    assert page_status == 200 and page_headers["Content-Type"].startswith("text/html")


def _ended_record(run_id: str, status: runs.Status, minute: int, reason: str = "") -> runs.Record:
    return runs.Record(
        id=run_id,
        pathway="credit_snapshot",
        folder=run_id,
        status=status,
        claimed_at="2026-10-31T11:00:00Z",
        ended_at=f"2026-10-31T12:{minute:02d}:00Z",
        issuer_name="Harbour Packaging",
        reason=reason,
        submitted_by="analyst",
        files=("annual-report.pdf",),
    )


def test_activity_list_shows_ended_runs_without_spend_or_file_names(hosted: _Server) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    layout = scheduler.layout
    for record in (
        _ended_record("c-capped", "capped", 5, "Spending cap reached"),
        _ended_record("d-failed", "failed", 10, "Provider error"),
        _ended_record("e-finished", "finished", 20),
        runs.Record(
            id="a-running",
            pathway="credit_snapshot",
            folder="a-running",
            status="running",
            claimed_at="2026-10-31T12:00:00Z",
        ),
    ):
        runs.save(layout, record)

    status, raw, _ = request(hosted, "/connected/activity")

    assert status == 200
    listing = json.loads(raw)
    assert set(listing) == {"updated", "held", "runs", "ended", "ended_total", "unreadable"}
    assert [run["id"] for run in listing["ended"]] == ["d-failed", "c-capped"]
    assert set(listing["ended"][0]) == {
        "id",
        "issuer_name",
        "pathway",
        "status",
        "reason",
        "ended_at",
        "submitted_by",
    }
    assert listing["ended"][1]["reason"] == "Spending cap reached"
    assert [run["id"] for run in listing["runs"]] == ["a-running"]


def test_activity_list_keeps_the_twenty_latest_ended_runs(hosted: _Server) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    for minute in range(25):
        runs.save(scheduler.layout, _ended_record(f"f-{minute:02d}", "failed", minute))

    listing = json.loads(request(hosted, "/connected/activity")[1])

    assert len(listing["ended"]) == 20
    assert listing["ended_total"] == 25
    assert listing["ended"][0]["ended_at"] == "2026-10-31T12:24:00Z"
    assert listing["ended"][-1]["ended_at"] == "2026-10-31T12:05:00Z"


def test_activity_sends_a_reason_without_the_service_root(hosted: _Server) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    layout = scheduler.layout
    root = layout.root
    path = root / "_engine" / "state" / "issuers.json"
    runs.save(layout, _ended_record("p-path", "failed", 1, f"could not be filed: {path} is bad"))
    runs.save(layout, _ended_record("q-plain", "failed", 2, "Provider error"))
    runs.save(
        layout,
        runs.Record(
            id="r-running",
            pathway="credit_snapshot",
            folder="r-running",
            status="running",
            claimed_at="2026-10-31T12:00:00Z",
            reason=f"waiting on {root.resolve() / 'inbox' / 'a.pdf'}",
        ),
    )

    listing = json.loads(request(hosted, "/connected/activity")[1])
    ended = {run["id"]: run["reason"] for run in listing["ended"]}
    single = json.loads(request(hosted, "/connected/activity/p-path")[1])["reason"]

    # A reason the scheduler wrote is sent as the reader's sentence, with no path in it; any other
    # reason (the running run's below) is sent as stored with the root removed.
    assert ended["p-path"] == (
        "The run finished, but the service could not file its report. Ask whoever runs the "
        "service to check the service's log before starting it again."
    )
    assert single == ended["p-path"]
    assert ended["q-plain"] == "Provider error"
    assert listing["runs"][0]["reason"] == f"waiting on {Path('inbox') / 'a.pdf'}"
    sent = [run["reason"] for run in (*listing["ended"], *listing["runs"])] + [single]
    assert len(sent) == 4
    assert all(str(root.resolve()) not in reason for reason in sent)


def test_activity_sends_ended_at_as_stored_and_lists_every_ended_status(hosted: _Server) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    layout = scheduler.layout
    runs.save(layout, _ended_record("a-rejected", "rejected", 5))
    runs.save(layout, _ended_record("b-interrupted", "interrupted", 5))
    runs.save(layout, _ended_record("c-same", "failed", 5))
    unended = _ended_record("d-none", "failed", 0)
    unended.ended_at = ""
    unended.claimed_at = "2026-10-31T12:30:00Z"
    runs.save(layout, unended)

    ended = json.loads(request(hosted, "/connected/activity")[1])["ended"]

    assert [run["id"] for run in ended] == ["d-none", "c-same", "b-interrupted", "a-rejected"]
    assert [run["status"] for run in ended][2:] == ["interrupted", "rejected"]
    assert ended[0]["ended_at"] == ""


_SHOWN = [
    # (root, sep, reason, sent)
    ("/data/app", "/", "filed: /data/app/_engine/x.json is bad", "filed: _engine/x.json is bad"),
    ("/data/app", "/", "/data/app/a and (/data/app/b)", "a and (b)"),
    ("/data/app", "/", "path='/data/app/x'", "path='x'"),
    ("/data/app", "/", "see /data/app-old/_engine/x", "see x"),
    ("/data/app", "/", "copy at /mnt/data/app/x failed", "copy at x failed"),
    ("/data/app", "/", "Provider error", "Provider error"),
    ("/", "/", "see https://example.test/a", "see https://example.test/a"),
    (
        "C:\\Shared\\CreditOS",
        "\\",
        "filed: C:\\Shared\\CreditOS\\_engine\\x.json bad",
        "filed: _engine\\x.json bad",
    ),
    (
        "C:\\Shared\\CreditOS",
        "\\",
        "denied: 'C:\\\\Shared\\\\CreditOS\\\\_engine\\\\r.log'",
        "denied: '_engine\\\\r.log'",
    ),
    (
        "C:\\Shared\\CreditOS",
        "\\",
        "see D:\\C:\\Shared\\CreditOS\\x and C:\\Shared\\CreditOS-old\\x",
        "see x and x",
    ),
]


@pytest.mark.parametrize(("root", "sep", "reason", "sent"), _SHOWN)
def test_shown_removes_the_root_only_where_it_starts_a_path(
    root: str, sep: str, reason: str, sent: str
) -> None:
    assert run_activity._plain_reason(root, sep, reason) == sent


def test_reports_admission_and_reader_snapshot(hosted: _Server, root: Path) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    library = root / "_engine" / "library"
    publication = library / "data.js"
    publication.unlink(missing_ok=True)
    assert request(hosted, "/connected/snapshot")[:2] == (200, b"null")
    assert request(hosted, "/connected/report/demo")[0] == 404
    library.mkdir(exist_ok=True)
    export = {
        "catalogue": {"real": [{"id": "demo", "name": "Émetteur", "date": "2026-10-31"}]},
        "workspace": {"runs": {"run-key": {"folder": "demo", "pathway": "credit_snapshot"}}},
        "activity": {"excluded": [], "issues": []},
        "chips": {"output:1": [{"text": "<script>test</script>"}]},
    }
    publication.write_text(f"window.CREDIT_OS_DATA={json.dumps(export)};\n", encoding="utf-8")
    record = runs.Record(
        id="demo", pathway="credit_snapshot", folder="demo", status="running", claimed_at=""
    )
    runs.save(scheduler.layout, record)
    hidden = json.loads(request(hosted, "/connected/snapshot")[1])
    assert hidden["workspace"]["runs"] == {}
    assert hidden["catalogue"]["real"] == []
    assert hidden["chips"] == {}
    assert request(hosted, "/connected/artifacts/demo")[0] == 404
    assert request(hosted, "/connected/report/demo")[0] == 404
    assert json.loads(request(hosted, "/connected/reports")[1]) == {"reports": []}
    for state in ("failed", "capped", "interrupted", "rejected", "queued"):
        record.status = state
        runs.save(scheduler.layout, record)
        assert json.loads(request(hosted, "/connected/snapshot")[1])["workspace"]["runs"] == {}
        assert request(hosted, "/connected/report/demo")[0] == 404
    record.status = "finished"
    runs.save(scheduler.layout, record)
    export["workspace"]["runs"]["run-key"].update(
        publicationVerified=False, lead=None, assessmentScope="unverified", publishedAt=None
    )
    assert json.loads(request(hosted, "/connected/snapshot")[1]) == export
    status, result, _ = request(hosted, "/connected/report/demo")
    assert status == 200
    assert json.loads(result) == {
        "id": "demo",
        "issuer": "Émetteur",
        "asOf": "2026-10-31",
        "pathway": "credit_snapshot",
    }
    assert json.loads(request(hosted, "/connected/reports")[1]) == {"reports": [json.loads(result)]}
    publication.write_text("window.CREDIT_OS_DATA={};console.log(0);", encoding="utf-8")
    assert request(hosted, "/connected/snapshot")[0] == 500


@pytest.mark.parametrize("query", ["", "?run=demo"])
def test_snapshot_sends_no_server_path_even_from_an_older_publication(
    hosted: _Server, root: Path, query: str
) -> None:
    """An older data.js names the engine folder in catalogue.workspace; the snapshot drops it."""
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    library = root / "_engine" / "library"
    library.mkdir(exist_ok=True)
    export = {
        "reportFolder": "forged-stored-scope",
        "catalogue": {
            "real": [{"id": "demo", "name": "Émetteur", "date": "2026-10-31"}],
            "workspace": str(root / "_engine"),
            "built_at": "01 Nov 2026, 09:00:00 UTC",
        },
        "workspace": {"runs": {"run-key": {"folder": "demo", "pathway": "credit_snapshot"}}},
        "activity": {"excluded": [], "issues": []},
        "chips": {},
    }
    (library / "data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(export)};\n", encoding="utf-8"
    )
    runs.save(
        scheduler.layout,
        runs.Record(
            id="demo", pathway="credit_snapshot", folder="demo", status="finished", claimed_at=""
        ),
    )
    status, body, _ = request(hosted, f"/connected/snapshot{query}")
    assert status == 200
    sent = json.loads(body)
    assert sent.get("reportFolder") == ("demo" if query else None)
    assert "workspace" not in sent["catalogue"]
    assert sent["catalogue"] == {
        "real": export["catalogue"]["real"],
        "built_at": export["catalogue"]["built_at"],
    }
    assert str(root) not in body.decode("utf-8")
    assert sent["workspace"]["runs"] == {
        "run-key": {
            **export["workspace"]["runs"]["run-key"],
            "publicationVerified": False,
            "lead": None,
            "assessmentScope": "unverified",
            "publishedAt": None,
        }
    }


@pytest.mark.parametrize(
    "path",
    ["/library", "/library/", "/library/index.html", "/library.html"],
)
def test_legacy_library_entry_urls_redirect_to_the_connected_app(
    hosted: _Server, path: str
) -> None:
    status, body, headers = request(hosted, path)
    assert status == 308 and body == b"" and headers["Location"] == "/"


def test_legacy_library_assets_are_not_served_but_checked_downloads_are(
    hosted: _Server, root: Path
) -> None:
    library = root / "_engine" / "library"
    library.mkdir(parents=True, exist_ok=True)
    (library / "views.js").write_text("legacy UI", encoding="utf-8")
    download = library / "downloads" / "run-a" / "CP-1.md"
    download.parent.mkdir(parents=True, exist_ok=True)
    download.write_bytes(b"checked handoff")
    assert request(hosted, "/library/views.js")[0] == 404
    assert request(hosted, "/library/downloads/run-a/CP-1.md")[:2] == (
        200,
        b"checked handoff",
    )


def test_inherits_startup_checks_and_workspace_lock(
    hosted: _Server, root: Path, web: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        pytest.raises(startup.StartupRefused, match="another run page service"),
        make_server(root, web=web),
    ):
        pytest.fail("two schedulers held the same lock")
    for name in ("COPILOT_GITHUB_TOKEN", "COPILOT_CLI_PATH", "COPILOT_USE_GH_LOGIN"):
        monkeypatch.delenv(name, raising=False)
    with make_server(root / "offline", web=web) as offline:
        assert offline.scheduler.model_choices == {}
    with (
        pytest.raises(ValueError, match="synthetic mode"),
        make_server(root, web=web, launcher=("unspecified",)),
    ):
        pytest.fail("accepted a launcher outside synthetic mode")


def test_synthetic_mode_uses_the_explicit_launcher(root: Path, web: Path) -> None:
    launcher = ("unused-by-test",)
    with make_server(root, web=web, launcher=launcher, synthetic=True) as server:
        assert server.scheduler.settings.launcher == launcher
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            page = request(server, "/")[1]
            assert b'credit-os-mode" content="synthetic"' in page
            assert b"credit-os-signal" not in page  # a proof run hosts no Signal
            expected = _form_template()
            expected["run"]["case_kind"] = "synthetic"
            expected["run"]["as_of"] = "2025-04-30"  # a date the canned handoffs support
            expected["copilot_models"] = {
                "gpt": ["fast", "balanced", "high"],
                "claude": ["fast", "balanced", "high"],
                "luna": ["xhigh"],
            }
            expected["pathway_profiles"] = NO_RUN_PROFILES
            expected["bics"] = BICS_SERVED
            expected["iq_inputs"] = False
            assert json.loads(request(server, "/connected/context")[1]) == expected
        finally:
            server.shutdown()
            thread.join()


def test_empty_launcher_refused_in_both_modes(root: Path, web: Path) -> None:
    for synthetic in (False, True):
        with (
            pytest.raises(ValueError, match="synthetic mode"),
            make_server(root, web=web, launcher=(), synthetic=synthetic),
        ):
            pytest.fail("accepted an empty launcher")


def test_only_same_run_published_forecast_artifacts_are_downloadable(
    hosted: _Server, root: Path
) -> None:
    engine = root / "_engine"
    digest = "b" * 64
    delivery = engine / "runs" / "one" / "deliveries" / digest
    delivery.mkdir(parents=True)
    (delivery / "calculation.json").write_bytes(b'{"exact":"1.25"}\r\n')
    (delivery / "forecast_exact.json").write_bytes(b"{}")
    published = {
        "catalogue": {"real": []},
        "workspace": {
            "runs": {
                "one": {
                    "folder": "one",
                    "evidence": {
                        "downloads": [
                            {"href": f"../runs/one/deliveries/{digest}/calculation.json"},
                            {"href": f"../runs/two/deliveries/{digest}/forecast_exact.json"},
                        ]
                    },
                }
            }
        },
        "activity": {},
        "chips": {},
    }
    library = engine / "library"
    library.mkdir(exist_ok=True)
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(published)};")
    endpoint = "/connected/artifacts/one"
    files = json.loads(request(hosted, endpoint)[1])["files"]
    path = f"{endpoint}/{digest}/calculation.json"
    assert files == [{"label": "Calculation JSON", "href": path}]
    assert request(hosted, path)[:2] == (200, b'{"exact":"1.25"}\r\n')
    assert request(hosted, f"{endpoint}/{digest}/forecast_exact.json")[0] == 404
    assert request(hosted, f"/connected/artifacts/two/{digest}/calculation.json")[0] == 404


POSIX_ROOT = "/srv/credit"


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (
            "could not be filed: /srv/credit/_engine/state/issuers.json is not a map",
            "could not be filed: _engine/state/issuers.json is not a map",
        ),
        (
            "could not be started: [Errno 2] No such file or directory: '/usr/local/bin/launcher'",
            "could not be started: [Errno 2] No such file or directory: 'launcher'",
        ),
        (
            "could not be started: [Errno 13] Permission denied: '/srv/credit'",
            "could not be started: [Errno 13] Permission denied: 'the service folder'",
        ),
        ("copied /mnt/data/in/a.pdf to /srv/credit/inbox/a.pdf", "copied a.pdf to inbox/a.pdf"),
        ("no folder at /var/tmp/run-7/", "no folder at run-7"),
        (
            "see https://example.test/docs/errors/429 for limits",
            "see https://example.test/docs/errors/429 for limits",
        ),
        (
            "3/4 modules finished; cover n/a and/or missing",
            "3/4 modules finished; cover n/a and/or missing",
        ),
        (
            "expected one deliveries/*/delivery.json, found 2",
            "expected one deliveries/*/delivery.json, found 2",
        ),
        ("period 2026/11/16 see logs/r1.log", "period 2026/11/16 see logs/r1.log"),
        ("Provider error", "Provider error"),
        ("no file: '/Users/Jane Doe/runs/a.pdf'", "no file: 'a.pdf'"),
        ("no folder at /var/tmp/run-7. Retry", "no folder at run-7. Retry"),
        ("see /var/log/app/r1.log.", "see r1.log."),
    ],
)
def test_plain_reason_posix(reason: str, expected: str) -> None:
    assert run_activity._plain_reason(POSIX_ROOT, "/", reason) == expected


WINDOWS_ROOT = r"C:\Shared\CreditOS"


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (
            r"could not be filed: C:\Shared\CreditOS\_engine\state\issuers.json is not a map",
            r"could not be filed: _engine\state\issuers.json is not a map",
        ),
        (
            "[Errno 13] Permission denied: 'C:\\\\Shared\\\\CreditOS\\\\_engine\\\\logs\\\\r.log'",
            "[Errno 13] Permission denied: '_engine\\\\logs\\\\r.log'",
        ),
        (
            r"[Errno 13] Permission denied: 'c:\shared\creditos\_engine\logs\r.log'",
            r"[Errno 13] Permission denied: 'r.log'",
        ),
        (
            "[WinError 2] The system cannot find the file specified: 'D:\\\\Tools\\\\launcher.exe'",
            "[WinError 2] The system cannot find the file specified: 'launcher.exe'",
        ),
        (r"cannot reach \\fileserver\credit\inbox\a.pdf", "cannot reach a.pdf"),
        (r"Permission denied: 'C:\Shared\CreditOS'", "Permission denied: 'the service folder'"),
        (
            "[WinError 2] cannot find: 'C:\\\\Program Files\\\\Python312\\\\python.exe'",
            "[WinError 2] cannot find: 'python.exe'",
        ),
        (r"cannot find: 'C:\Program Files\Python312\python.exe'", "cannot find: 'python.exe'"),
    ],
)
def test_plain_reason_windows(reason: str, expected: str) -> None:
    assert run_activity._plain_reason(WINDOWS_ROOT, "\\", reason) == expected


def _two_unreadable_records(layout: Layout) -> None:
    runs.save(layout, _ended_record("d-failed", "failed", 10, "Provider error"))
    runs.save(
        layout,
        runs.Record(
            id="a-running",
            pathway="credit_snapshot",
            folder="a-running",
            status="running",
            claimed_at="2026-10-31T12:00:00Z",
        ),
    )
    (layout.state / "broken.json").write_text("{not json", encoding="utf-8")
    runs.save(layout, _ended_record("n-null", "failed", 11))
    target = layout.state / "n-null.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    data["reason"] = None
    target.write_text(json.dumps(data), encoding="utf-8")


def test_activity_list_survives_an_unreadable_record(hosted: _Server) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    _two_unreadable_records(scheduler.layout)

    status, raw = request(hosted, "/connected/activity")[:2]
    listing = json.loads(raw)

    assert status == 200
    assert [run["id"] for run in listing["runs"]] == ["a-running"]
    assert [run["id"] for run in listing["ended"]] == ["d-failed"]
    assert listing["ended_total"] == 1
    assert listing["unreadable"] == 2
    assert b"broken.json" not in raw
    # The single-run page of a good run still answers.
    assert request(hosted, "/connected/activity/d-failed")[0] == 200


def test_load_all_still_refuses_an_unreadable_record(root: Path) -> None:
    layout = ensure_layout(root)
    runs.save(layout, _ended_record("d-failed", "failed", 10))
    (layout.state / "broken.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(ValueError, match="broken.json"):
        runs.load_all(layout)
    good, bad = runs.load_readable(layout)
    assert [record.id for record in good] == ["d-failed"]
    assert bad == ["broken.json"]


def test_activity_of_a_run_whose_own_record_is_unreadable_is_still_an_error(root: Path) -> None:
    layout = ensure_layout(root)
    (layout.state / "broken.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(http_base.Reply) as refused:
        run_activity.reply(layout, "broken")
    assert refused.value.status == 500


@pytest.mark.parametrize("bad_id", [None, 7, ["x"]])
def test_activity_list_survives_a_record_whose_id_is_not_a_string(
    hosted: _Server, bad_id: object
) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    layout = scheduler.layout
    runs.save(layout, _ended_record("d-failed", "failed", 10))
    runs.save(layout, _ended_record("n-bad", "failed", 11))
    target = layout.state / "n-bad.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    data["id"] = bad_id
    target.write_text(json.dumps(data), encoding="utf-8")

    status, raw = request(hosted, "/connected/activity")[:2]
    listing = json.loads(raw)

    assert status == 200
    assert [run["id"] for run in listing["ended"]] == ["d-failed"]
    assert listing["unreadable"] == 1


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "issuer_name",
        "pathway",
        "status",
        "reason",
        "submitted_by",
        "claimed_at",
        "started_at",
        "ended_at",
    ],
)
def test_activity_list_counts_a_record_with_a_non_string_field(hosted: _Server, field: str) -> None:
    scheduler = hosted.scheduler
    assert isinstance(scheduler, Scheduler)
    layout = scheduler.layout
    runs.save(layout, _ended_record("d-failed", "failed", 10))
    runs.save(layout, _ended_record("n-bad", "failed", 11))
    target = layout.state / "n-bad.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    data[field] = 5
    target.write_text(json.dumps(data), encoding="utf-8")

    status, raw = request(hosted, "/connected/activity")[:2]
    listing = json.loads(raw)

    assert status == 200
    assert listing["unreadable"] == 1
    assert [run["id"] for run in listing["ended"]] == ["d-failed"]


def test_copilot_preflight_rpc_failure_still_launches_offline(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys

    from copilot._jsonrpc import JsonRpcError

    from react_frontend import __main__ as main

    async def rejected(_adapter):
        raise JsonRpcError(-32000, "private diagnostic")

    launches = []
    monkeypatch.setattr(main.CopilotAdapter, "seat_models", rejected)
    monkeypatch.setattr(main, "serve", lambda path, **options: launches.append((path, options)))
    monkeypatch.setattr(sys, "argv", ["react_frontend", "--root", str(root), "--copilot-preflight"])
    main.main()
    ((opened, options),) = launches
    assert opened == root and options["copilot_models"] == {}
    diagnostic = capsys.readouterr().err
    assert "Copilot seat could not be verified" in diagnostic
    assert "private diagnostic" not in diagnostic


# --- The Credit Snapshot download -----------------------------------------------------------------

SNAPSHOT_PATH = "/connected/deliverables/{}/credit-snapshot.html"
_DATA_BLOCK = re.compile(
    r'<script id="credit-snapshot-data" type="application/json">(.*?)</script>', re.DOTALL
)


def _parse_snapshot_html(body: bytes) -> dict[str, Any]:
    """The payload embedded in a served Credit Snapshot page; the page itself is checked too."""
    text = body.decode("utf-8")
    assert text.startswith("<!doctype html>")
    found = _DATA_BLOCK.findall(text)
    assert len(found) == 1
    payload = json.loads(found[0])
    assert payload["schema"] == "credit-snapshot-html/1"
    assert isinstance(payload, dict)
    return payload


def _raw_headers(server: _Server, path: str) -> tuple[int, list[tuple[str, str]]]:
    """Every header line as sent, so a duplicated header shows (`request` keeps one per name)."""
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    try:
        connection.request("GET", path)
        reply = connection.getresponse()
        reply.read()
        return reply.status, reply.getheaders()
    finally:
        connection.close()


def _publish_run(root: Path, folder: str, *, status: str | None = "finished") -> Layout:
    """List `folder` in a hand-written data.js; `status` is the scheduler record's (None: none)."""
    engine = root / "_engine"
    library = engine / "library"
    library.mkdir(parents=True, exist_ok=True)
    published = {
        "catalogue": {"real": []},
        "workspace": {"runs": {"one": {"folder": folder, "pathway": "credit_snapshot"}}},
        "activity": {},
        "chips": {},
    }
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(published)};")
    layout = Layout(root)
    if status is not None:
        record = runs.Record(
            id=folder, pathway="credit_snapshot", folder=folder, status=status, claimed_at=""
        )
        runs.save(layout, record)
    return layout


def _tree(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def _no_leak(root: Path, folder: str, body: bytes, headers: Mapping[str, str]) -> None:
    shown = body.decode("utf-8", "replace") + json.dumps(dict(headers))
    for secret in (str(root), folder, "_engine", "CP-"):
        assert secret not in shown


@pytest.mark.parametrize("name", ["full", "no_scorecard"])
def test_credit_snapshot_downloads_for_an_admitted_finished_run(
    hosted: _Server, root: Path, name: str
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES[name])
    folder = built.case.run_id
    _publish_run(root, folder)
    before = _tree(built.folder)
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Content-Disposition"] == (
        f'inline; filename="{built.case.issuer_id}-credit-snapshot-{built.case.as_of}.html"'
    )
    csp = headers["Content-Security-Policy"]
    policy = csp.removesuffix("; frame-ancestors 'none'")
    assert csp != policy
    assert "connect-src 'self'" in policy
    assert "'unsafe-inline'" not in policy
    nonce = re.search(r"script-src 'nonce-([A-Za-z0-9_-]{32})'", policy)
    assert nonce is not None
    assert f"style-src 'nonce-{nonce[1]}'" in policy
    assert f'<meta http-equiv="Content-Security-Policy" content="{policy}">'.encode() in body
    assert f'<style nonce="{nonce[1]}">'.encode() in body
    assert f'<script nonce="{nonce[1]}">'.encode() in body
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Cache-Control"] == "no-store"
    _parse_snapshot_html(body)
    assert _tree(built.folder) == before
    raw_status, raw = _raw_headers(hosted, SNAPSHOT_PATH.format(folder))
    assert raw_status == 200
    assert [v for k, v in raw if k.lower() == "x-content-type-options"] == ["nosniff"]


def test_credit_snapshot_download_query_makes_an_attachment(hosted: _Server, root: Path) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(folder) + "?download=1")
    assert status == 200
    assert headers["Content-Disposition"] == (
        f'attachment; filename="{built.case.issuer_id}-credit-snapshot-{built.case.as_of}.html"'
    )
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Content-Security-Policy"] == (
        f"{credit_snapshot_html.STANDALONE_CSP}; frame-ancestors 'none'"
    )
    assert b" nonce=" not in body
    _parse_snapshot_html(body)


@pytest.mark.parametrize(
    "query", ["?bad=1", "?download=0", "?download=1&extra=1", "?download=true", "?%ZZ"]
)
def test_credit_snapshot_refuses_an_invalid_query_before_any_build(
    hosted: _Server, root: Path, monkeypatch: pytest.MonkeyPatch, query: str
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    deliverables.clear_cache()
    calls = 0

    def counted(*_args: object, **_kwargs: object) -> bytes:
        nonlocal calls
        calls += 1
        return b"never"

    monkeypatch.setattr(credit_snapshot_html, "html_bytes", counted)
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(folder) + query)
    assert status == 400
    assert json.loads(body)["error"] == "invalid deliverable query"
    _no_leak(root, folder, body, headers)
    assert calls == 0
    assert not deliverables._CACHE


def test_credit_snapshot_unadmitted_folder_is_refused_before_the_query_grammar(
    hosted: _Server, root: Path
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    _publish_run(root, built.case.run_id)
    status, body, _ = request(hosted, SNAPSHOT_PATH.format("no-such-run") + "?bad=1")
    assert status == 404
    assert json.loads(body)["error"] == "unknown report"


def test_the_legacy_workbook_address_is_gone(hosted: _Server, root: Path) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    status, _, _ = request(hosted, f"/connected/deliverables/{folder}/credit-snapshot.xlsx")
    assert status == 404


@pytest.mark.parametrize(
    "target",
    [
        "no-such-run",
        "..",
        "%2e%2e",
        "northbridge-2026-03-31-credit_snapshot%2F..%2Fx",
        "no%20such%20run",
    ],
)
def test_credit_snapshot_refuses_an_unknown_folder(
    hosted: _Server, root: Path, target: str
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(target))
    assert status == 404
    assert json.loads(body)["error"] == "unknown report"
    _no_leak(root, folder, body, headers)


@pytest.mark.parametrize("state", ["running", "failed", "queued"])
def test_credit_snapshot_refuses_a_run_that_is_not_finished(
    hosted: _Server, root: Path, state: str
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder, status=state)
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 404
    assert json.loads(body)["error"] == "unknown report"
    _no_leak(root, folder, body, headers)


def test_credit_snapshot_refuses_a_tampered_handoff(hosted: _Server, root: Path) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    handoffs = list(built.folder.glob("requests/CP-1/*/1.response.md"))
    assert handoffs
    for handoff in handoffs:
        handoff.write_bytes(handoff.read_bytes() + b"\nchanged after pinning\n")
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 404
    assert json.loads(body)["error"] == "credit snapshot unavailable"
    _no_leak(root, folder, body, headers)


def test_credit_snapshot_refuses_a_run_without_a_completion_record(
    hosted: _Server, root: Path
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    for record in built.folder.glob("completed-*.json"):
        record.unlink()
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 404
    assert json.loads(body)["error"] == "credit snapshot unavailable"
    _no_leak(root, folder, body, headers)


def test_credit_snapshot_is_refused_in_the_read_only_preview(root: Path, web: Path) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder, status=None)
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as name:
        preview = Path(name)
        copied = preview / "_engine" / "runs" / folder
        copied.mkdir(parents=True)
        shutil.copy2(built.folder / "workflow.json", copied / "workflow.json")
        for part in ("inputs", "deliveries"):
            shutil.copytree(built.folder / part, copied / part)
        shutil.copytree(root / "_engine" / "library", preview / "_engine" / "library")
        with make_server(preview, web=web, read_only=True) as server:
            # Starting the server rebuilds data.js and drops the hand-written run: restore it, so
            # the request reaches the missing completion record and not the unknown-report check.
            shutil.copy2(
                root / "_engine" / "library" / "data.js",
                preview / "_engine" / "library" / "data.js",
            )
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                status, body, headers = request(server, SNAPSHOT_PATH.format(folder))
            finally:
                server.shutdown()
                thread.join()
        assert status == 404
        assert json.loads(body)["error"] == "credit snapshot unavailable"
        _no_leak(preview, folder, body, headers)


def test_credit_snapshot_refuses_a_run_folder_that_is_a_link(hosted: _Server, root: Path) -> None:
    built = cs.build_case(root / "elsewhere", cs.CASES["full"])
    folder = built.case.run_id
    (root / "_engine" / "runs").mkdir(parents=True, exist_ok=True)
    os.symlink(built.folder, root / "_engine" / "runs" / folder)
    _publish_run(root, folder)
    status, body, headers = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 404
    assert json.loads(body)["error"] == "credit snapshot unavailable"
    _no_leak(root, folder, body, headers)


@pytest.mark.parametrize("char", ["\x01", "\x08", "\x1b", "\x1f"])
def test_credit_snapshot_downloads_with_a_control_character_as_a_gap(
    hosted: _Server, root: Path, char: str
) -> None:
    source = root / "CP-1A.md"
    text = (
        cs.ALL_MODULES["CP-1A"]
        .read_text("utf-8")
        .replace("designs and makes", f"designs{char} and makes", 1)
    )
    assert char in text
    source.write_text(text, encoding="utf-8")
    case = dataclasses.replace(
        cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1A": source}
    )
    built = cs.build_case(root / "_engine", case)
    folder = built.case.run_id
    _publish_run(root, folder)
    status, body, _ = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 200
    shown = json.dumps(_parse_snapshot_html(body), ensure_ascii=False)
    assert "text holds a control character" in shown
    assert char not in body.decode("utf-8")


def test_credit_snapshot_downloads_with_a_control_character_in_the_rv_worksheet(
    hosted: _Server, root: Path
) -> None:
    source = root / cs.RV_NAME
    source.write_bytes(
        (cs.FIXTURES / cs.RV_NAME).read_bytes().replace(b"SYN4410021", b"SYN44\x0110021", 1)
    )
    case = dataclasses.replace(cs.CASES["full"], sources=((cs.RV_NAME, source),))
    built = cs.build_case(root / "_engine", case)
    folder = built.case.run_id
    _publish_run(root, folder)
    status, body, _ = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 200
    shown = json.dumps(_parse_snapshot_html(body), ensure_ascii=False)
    assert "text holds a control character" in shown
    assert "10021" not in shown


def _long_request(
    server: _Server, path: str, timeout: float = 30
) -> tuple[int, bytes, dict[str, str]]:
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=timeout)
    try:
        connection.request("GET", path)
        reply = connection.getresponse()
        return reply.status, reply.read(), dict(reply.getheaders())
    finally:
        connection.close()


def test_credit_snapshot_coalesces_concurrent_identical_requests_and_caches(
    hosted: _Server, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    if hasattr(deliverables, "clear_cache"):
        deliverables.clear_cache()

    real_html_bytes = credit_snapshot_html.html_bytes
    counter_lock = threading.Lock()
    calls = 0

    def counted_html_bytes(
        payload: Mapping[str, Any],
        *,
        assets_dir: Path | None = None,
        public_dir: Path | None = None,
    ) -> bytes:
        nonlocal calls
        with counter_lock:
            calls += 1
        time.sleep(0.05)
        return real_html_bytes(payload, assets_dir=assets_dir, public_dir=public_dir)

    monkeypatch.setattr(credit_snapshot_html, "html_bytes", counted_html_bytes)

    path = SNAPSHOT_PATH.format(folder) + "?download=1"
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda _: _long_request(hosted, path), range(10)))

    assert all(status == 200 for status, _, _ in results)
    assert calls == 1
    bodies = [body for _, body, _ in results]
    assert len(set(bodies)) == 1
    _parse_snapshot_html(bodies[0])

    seq_status, seq_body, _ = request(hosted, path)
    assert seq_status == 200
    assert seq_body == bodies[0]
    assert calls == 1


def test_credit_snapshot_cache_invalidates_on_portfolio_refresh_and_refuses_tampering(
    hosted: _Server, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    layout = _publish_run(root, folder)
    if hasattr(deliverables, "clear_cache"):
        deliverables.clear_cache()

    real_html_bytes = credit_snapshot_html.html_bytes
    counter_lock = threading.Lock()
    calls = 0

    def counted_html_bytes(
        payload: Mapping[str, Any],
        *,
        assets_dir: Path | None = None,
        public_dir: Path | None = None,
    ) -> bytes:
        nonlocal calls
        with counter_lock:
            calls += 1
        return real_html_bytes(payload, assets_dir=assets_dir, public_dir=public_dir)

    monkeypatch.setattr(credit_snapshot_html, "html_bytes", counted_html_bytes)

    path = SNAPSHOT_PATH.format(folder) + "?download=1"
    status1, body1, _ = request(hosted, path)
    assert status1 == 200
    assert calls == 1

    status2, body2, _ = request(hosted, path)
    assert status2 == 200
    assert body2 == body1
    assert calls == 1

    updated = dataclasses.replace(cs.clo_portfolio(), as_of=date(2026, 3, 21))
    portfolios.Store(reference_portfolio.standing_root(layout)).save(updated)

    status3, body3, _ = request(hosted, path)
    assert status3 == 200
    assert calls == 2
    _parse_snapshot_html(body3)

    handoffs = list(built.folder.glob("requests/CP-1/*/1.response.md"))
    assert handoffs
    for handoff in handoffs:
        handoff.write_bytes(handoff.read_bytes() + b"\nchanged after pinning\n")

    status4, body4, _ = request(hosted, path)
    assert status4 == 404
    assert json.loads(body4) == {"error": "credit snapshot unavailable"}
    assert calls == 2


def test_credit_snapshot_singleflight_error_releases_waiters_and_lru_bounds_cache(
    hosted: _Server, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    layout = _publish_run(root, folder)
    if hasattr(deliverables, "clear_cache"):
        deliverables.clear_cache()

    real_html_bytes = credit_snapshot_html.html_bytes

    def failing_html_bytes(
        _payload: Mapping[str, Any],
        *,
        assets_dir: Path | None = None,
        public_dir: Path | None = None,
    ) -> bytes:
        time.sleep(0.05)
        raise RuntimeError("boom")

    monkeypatch.setattr(credit_snapshot_html, "html_bytes", failing_html_bytes)

    path = SNAPSHOT_PATH.format(folder) + "?download=1"
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: request(hosted, path), range(4)))

    assert all(status == 500 for status, _, _ in results)
    assert not deliverables._IN_FLIGHT

    monkeypatch.setattr(credit_snapshot_html, "html_bytes", real_html_bytes)
    ok_status, ok_body, _ = request(hosted, path)
    assert ok_status == 200
    _parse_snapshot_html(ok_body)

    deliverables.clear_cache()
    run = credit_snapshot.load_run(
        built.folder, [portfolios.Store(reference_portfolio.standing_root(layout))]
    )
    lru_calls = 0

    def fake_gather(gathered: credit_snapshot.SnapshotRun) -> str:
        return gathered.run_id

    def fake_payload(run_id: str) -> dict[str, str]:
        return {"run_id": run_id}

    def counted_stub(
        payload: Mapping[str, Any],
        *,
        assets_dir: Path | None = None,
        public_dir: Path | None = None,
    ) -> bytes:
        nonlocal lru_calls
        lru_calls += 1
        return f"wb-{payload['run_id']}".encode()

    monkeypatch.setattr(credit_snapshot, "gather", fake_gather)
    monkeypatch.setattr(credit_snapshot_payload, "build_payload", fake_payload)
    monkeypatch.setattr(credit_snapshot_html, "html_bytes", counted_stub)
    variants = [
        dataclasses.replace(run, run_id=f"{run.run_id}-{index}")
        for index in range(deliverables.MAX_CACHED_REPORTS + 1)
    ]
    for index in range(deliverables.MAX_CACHED_REPORTS):
        variant = variants[index]
        assert deliverables._cached_report(variant) == f"wb-{variant.run_id}".encode()
    assert len(deliverables._CACHE) == deliverables.MAX_CACHED_REPORTS
    assert lru_calls == deliverables.MAX_CACHED_REPORTS

    # Hit key 0 so it moves to MRU; inserting a new key must evict key 1 (LRU), not key 0.
    assert deliverables._cached_report(variants[0]) == f"wb-{variants[0].run_id}".encode()
    assert lru_calls == deliverables.MAX_CACHED_REPORTS
    assert deliverables._cached_report(variants[-1]) == f"wb-{variants[-1].run_id}".encode()
    assert len(deliverables._CACHE) == deliverables.MAX_CACHED_REPORTS
    assert lru_calls == deliverables.MAX_CACHED_REPORTS + 1

    assert deliverables._cached_report(variants[0]) == f"wb-{variants[0].run_id}".encode()
    assert lru_calls == deliverables.MAX_CACHED_REPORTS + 1
    assert deliverables._cached_report(variants[1]) == f"wb-{variants[1].run_id}".encode()
    assert lru_calls == deliverables.MAX_CACHED_REPORTS + 2


def test_credit_snapshot_downloads_with_lone_surrogate_in_portfolio_findings(
    hosted: _Server, root: Path
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)
    clo_path = built.stores.standing.root / "clo.json"
    clo_data = json.loads(clo_path.read_text("utf-8"))
    clo_data["portfolio"]["findings"] = ["note\ud800"]
    clo_path.write_text(json.dumps(clo_data), "utf-8")

    deliverables.clear_cache()
    status, body, _ = request(hosted, SNAPSHOT_PATH.format(folder))
    assert status == 200
    _parse_snapshot_html(body)

    def digest_of(text: str) -> str:
        hasher = hashlib.sha256()
        deliverables._feed_digest(hasher, text)
        return hasher.hexdigest()

    assert digest_of("\ud800") != digest_of("\ud801")
    assert digest_of("\ud800") != digest_of("\ufffd")


def test_credit_snapshot_cache_setitem_memory_error_releases_waiters_and_clears_inflight(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _FailingCache(OrderedDict[str, bytes]):
        def __setitem__(self, key: str, value: bytes) -> None:
            raise MemoryError("cache full")

    built = cs.build_case(root / "_engine", cs.CASES["full"])
    run = credit_snapshot.load_run(built.folder, built.stores.both())
    deliverables.clear_cache()
    monkeypatch.setattr(deliverables, "_CACHE", _FailingCache())

    build_started = threading.Event()
    allow_finish = threading.Event()
    waiter_entered = threading.Event()
    orig_wait = deliverables._wait_for_flight

    def paused_html_bytes(
        _payload: object, *, assets_dir: Path | None = None, public_dir: Path | None = None
    ) -> bytes:
        build_started.set()
        assert allow_finish.wait(timeout=5)
        return b"html-bytes"

    def spied_wait(flight: deliverables._InFlight) -> bytes:
        waiter_entered.set()
        return orig_wait(flight)

    monkeypatch.setattr(credit_snapshot, "gather", lambda _run: "gathered")
    monkeypatch.setattr(credit_snapshot_payload, "build_payload", lambda _gathered: {})
    monkeypatch.setattr(credit_snapshot_html, "html_bytes", paused_html_bytes)
    monkeypatch.setattr(deliverables, "_wait_for_flight", spied_wait)

    pool = ThreadPoolExecutor(max_workers=2)
    flight: deliverables._InFlight | None = None
    try:
        leader_future = pool.submit(deliverables._cached_report, run)
        assert build_started.wait(timeout=5)
        assert len(deliverables._IN_FLIGHT) == 1
        flight = next(iter(deliverables._IN_FLIGHT.values()))
        waiter_future = pool.submit(deliverables._cached_report, run)
        assert waiter_entered.wait(timeout=5)
        allow_finish.set()

        with pytest.raises(MemoryError, match="cache full"):
            leader_future.result(timeout=5)
        with pytest.raises(RuntimeError, match="credit snapshot build failed: MemoryError"):
            waiter_future.result(timeout=5)
    finally:
        allow_finish.set()
        done_before_cleanup = flight.done.is_set() if flight is not None else False
        if flight is not None and not done_before_cleanup:
            flight.done.set()
        pool.shutdown(wait=True)

    assert not deliverables._IN_FLIGHT
    assert done_before_cleanup


def test_credit_snapshot_clear_cache_generation_and_non_bytes_rejection(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    run = credit_snapshot.load_run(built.folder, built.stores.both())
    deliverables.clear_cache()
    monkeypatch.setattr(credit_snapshot, "gather", lambda _run: "gathered")
    monkeypatch.setattr(credit_snapshot_payload, "build_payload", lambda _gathered: {})

    # 1. Generation guard: clear_cache() mid-flight keeps stale output out of _CACHE.
    build_started = threading.Event()
    allow_finish = threading.Event()

    def paused_bytes(
        _payload: object, *, assets_dir: Path | None = None, public_dir: Path | None = None
    ) -> bytes:
        build_started.set()
        assert allow_finish.wait(timeout=5)
        return b"stale-html"

    monkeypatch.setattr(credit_snapshot_html, "html_bytes", paused_bytes)
    with ThreadPoolExecutor(max_workers=1) as pool:
        stale_future = pool.submit(deliverables._cached_report, run)
        assert build_started.wait(timeout=5)
        deliverables.clear_cache()
        assert not deliverables._IN_FLIGHT
        allow_finish.set()
        assert stale_future.result(timeout=5) == b"stale-html"
    assert not deliverables._CACHE

    # 2. Non-bytes return fails without entering _CACHE.
    deliverables.clear_cache()
    none_result: Any = None
    monkeypatch.setattr(
        credit_snapshot_html, "html_bytes", lambda _payload, *, assets_dir=None: none_result
    )
    with pytest.raises(TypeError, match="html_bytes must return bytes"):
        deliverables._cached_report(run)
    assert not deliverables._CACHE
    assert not deliverables._IN_FLIGHT


@pytest.mark.parametrize(
    ("failure", "expected_type"),
    [
        (library_index.Refused("stale manifest"), library_index.Refused),
        (KeyboardInterrupt("aborted"), RuntimeError),
    ],
)
def test_credit_snapshot_waiter_exception_isolation(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: BaseException,
    expected_type: type[Exception],
) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    run = credit_snapshot.load_run(built.folder, built.stores.both())
    deliverables.clear_cache()
    monkeypatch.setattr(credit_snapshot, "gather", lambda _run: "gathered")
    monkeypatch.setattr(credit_snapshot_payload, "build_payload", lambda _gathered: {})

    started = threading.Event()
    release = threading.Event()
    waiter_ready = threading.Barrier(3)
    orig_wait = deliverables._wait_for_flight

    def failing_bytes(
        _payload: object, *, assets_dir: Path | None = None, public_dir: Path | None = None
    ) -> bytes:
        started.set()
        assert release.wait(timeout=5)
        raise failure

    def barrier_wait(flight: deliverables._InFlight) -> bytes:
        waiter_ready.wait(timeout=5)
        return orig_wait(flight)

    monkeypatch.setattr(credit_snapshot_html, "html_bytes", failing_bytes)
    monkeypatch.setattr(deliverables, "_wait_for_flight", barrier_wait)
    with ThreadPoolExecutor(max_workers=3) as pool:
        leader_fut = pool.submit(deliverables._cached_report, run)
        assert started.wait(timeout=5)
        w1 = pool.submit(deliverables._cached_report, run)
        w2 = pool.submit(deliverables._cached_report, run)
        waiter_ready.wait(timeout=5)
        release.set()
        with pytest.raises(type(failure)):
            leader_fut.result(timeout=5)
        with pytest.raises(expected_type) as exc1:
            w1.result(timeout=5)
        with pytest.raises(expected_type) as exc2:
            w2.result(timeout=5)
        assert exc1.value is not exc2.value
    assert not deliverables._IN_FLIGHT


def test_credit_snapshot_fingerprint_canonical_and_fallback(
    root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def digest_of(value: object) -> str:
        hasher = hashlib.sha256()
        deliverables._feed_digest(hasher, value)
        return hasher.hexdigest()

    assert digest_of(("a", "bc")) != digest_of(("ab", "c"))
    assert digest_of(None) != digest_of("")
    assert digest_of(1) != digest_of(True)
    assert digest_of(Decimal("1.0")) != digest_of(Decimal("1.00"))
    assert digest_of(date(2026, 3, 20)) != digest_of(datetime(2026, 3, 20, tzinfo=UTC))
    assert digest_of((1, 2)) != digest_of([1, 2])
    assert digest_of({1, 2}) != digest_of(frozenset({1, 2}))
    assert digest_of({1, 2}) == digest_of({2, 1})
    assert digest_of(-0.0) != digest_of(0.0)
    assert digest_of(float("nan")) == digest_of(float("nan"))
    assert digest_of({"a": 1, "b": 2}) == digest_of({"b": 2, "a": 1})

    with pytest.raises(TypeError, match="unsupported fingerprint value"):
        digest_of(object())

    built = cs.build_case(root / "_engine", cs.CASES["full"])
    run = credit_snapshot.load_run(built.folder, built.stores.both())
    bad_exec: dict[str, Any] = {"CP-1": object()}
    odd_run = dataclasses.replace(run, execution=bad_exec)
    monkeypatch.setattr(credit_snapshot, "gather", lambda _run: "gathered")
    monkeypatch.setattr(credit_snapshot_payload, "build_payload", lambda _gathered: {})
    monkeypatch.setattr(
        credit_snapshot_html, "html_bytes", lambda _payload, *, assets_dir=None: b"uncached-html"
    )

    deliverables.clear_cache()
    with caplog.at_level("WARNING", logger="react_frontend.deliverables"):
        assert deliverables._cached_report(odd_run) == b"uncached-html"
    assert "credit snapshot fingerprint skipped" in caplog.text
    assert not deliverables._CACHE


@pytest.mark.parametrize(
    "page", ["/start", "/runs", "/coverage", "/landing", "/admin", "/help", "/settings"]
)
def test_a_client_page_with_a_trailing_slash_is_the_same_page(page: str) -> None:
    # The client router (ConnectedApp routeOf) accepts each with one trailing slash.
    assert _app_page(page)
    assert _app_page(page + "/")
    assert not _app_page(page + "//")


def _post(server: _Server, path: str) -> tuple[int, Any]:
    origin = {"Origin": f"http://127.0.0.1:{server.server_address[1]}"}
    status, body, _ = request(server, path, "POST", headers=origin, body="")
    return status, json.loads(body) if body else None


def test_synthetic_server_records_standing_fetch_failures_without_the_network(
    root: Path, web: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every server holds the standing portfolios' desk; a synthetic one fetches nothing."""
    from deploy_workflow import reference_fetch
    from deploy_workflow.research import webfetch

    signal_fetch = reference_fetch.signal_fetch  # no direct import: see tests/signal_guard.py

    touched: list[str] = []

    def record(name: str) -> Any:
        def called(*args: object, **kwargs: object) -> Any:
            touched.append(name)
            raise AssertionError(f"{name} reached the network")

        return called

    monkeypatch.setattr(reference_fetch, "_system_resolve", record("reference_fetch resolver"))
    monkeypatch.setattr(signal_fetch, "_resolve", record("signal fetch resolver"))
    monkeypatch.setattr(webfetch, "pinned_connection", record("pinned connection"))
    with make_server(root, web=web, launcher=("unused-by-test",), synthetic=True) as server:
        assert server.standing.wiring is not None
        assert server.standing.wiring.resolve is not None
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            status, listed = _post(server, "/api/reference-portfolios/ensure")
        finally:
            server.shutdown()
            thread.join()
    assert status == 200
    entries = listed["portfolios"]
    assert len(entries) == 3
    fetchable = {entry["key"]: entry for entry in entries if entry["fetchable"]}
    assert set(fetchable) == {"lvln", "jnk"}  # the loan-index and high-yield funds; CLO has no URL
    for entry in fetchable.values():
        assert "a synthetic run fetches nothing" in entry["failure"]["message"]
    assert {entry["key"]: entry["failure"] for entry in entries}["clo"] is None
    assert touched == []


def test_live_server_refuses_a_refresh_of_a_key_with_no_file(hosted: Any) -> None:
    assert hosted.standing.wiring is None  # live keeps the production fetching
    status, body = _post(hosted, "/api/reference-portfolios/clo/refresh")
    assert status == 400
    assert "has no holdings file to fetch" in json.dumps(body)


def _asset_run(tmp_path: Path) -> credit_snapshot.SnapshotRun:
    built = cs.build_case(tmp_path / "engine", cs.CASES["full"])
    return credit_snapshot.load_run(built.folder, built.stores.both())


def _bundle(folder: Path, script: str) -> Path:
    folder.mkdir(parents=True)
    (folder / "snapshot.js").write_text(script, encoding="utf-8")
    (folder / "snapshot.css").write_text("body{}\n", encoding="utf-8")
    return folder


def test_cached_report_follows_an_edit_unlink_or_link_of_a_bundle_asset(tmp_path: Path) -> None:
    run = _asset_run(tmp_path)
    assets = _bundle(tmp_path / "web1" / "snapshot-assets", "/* v1 */\n")
    deliverables.clear_cache()
    assert b"/* v1 */" in deliverables._cached_report(run, assets_dir=assets)
    (assets / "snapshot.js").write_text("/* v2 */\n", encoding="utf-8")  # same size, same name
    assert b"/* v2 */" in deliverables._cached_report(run, assets_dir=assets)
    (assets / "snapshot.js").unlink()
    with pytest.raises(FileNotFoundError):
        deliverables._cached_report(run, assets_dir=assets)
    real = tmp_path / "real.js"
    real.write_text("/* v2 */\n", encoding="utf-8")
    (assets / "snapshot.js").symlink_to(real)
    with pytest.raises(ValueError, match="link"):
        deliverables._cached_report(run, assets_dir=assets)


def test_cache_key_is_one_for_the_default_bundle_and_one_per_bundle_folder(tmp_path: Path) -> None:
    run = _asset_run(tmp_path)
    default = credit_snapshot_html.default_project_root() / "web" / "dist" / "snapshot-assets"
    assert deliverables._cache_key(run, None) == deliverables._cache_key(run, default)
    first = _bundle(tmp_path / "a" / "snapshot-assets", "/* a */\n")
    second = _bundle(tmp_path / "b" / "snapshot-assets", "/* a */\n")
    deliverables.clear_cache()
    assert deliverables._cache_key(run, first) != deliverables._cache_key(run, second)
    assert deliverables._cached_report(run, assets_dir=first) != b""
    assert deliverables._cached_report(run, assets_dir=second) != b""
    assert len(deliverables._CACHE) == 2


def test_uncached_fallback_rejects_a_non_bytes_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = dataclasses.replace(_asset_run(tmp_path), execution={"CP-1": object()})
    monkeypatch.setattr(credit_snapshot, "gather", lambda _run: "g")
    monkeypatch.setattr(credit_snapshot_payload, "build_payload", lambda _g: {})
    monkeypatch.setattr(credit_snapshot_html, "html_bytes", lambda _p, *, assets_dir=None: None)
    with pytest.raises(TypeError, match="bytes"):
        deliverables._cached_report(run, assets_dir=tmp_path)


def test_a_swapped_public_fonts_folder_misses_the_cache_and_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = tmp_path / "project" / "web"
    shutil.copytree(credit_snapshot_html.default_project_root() / "web" / "public", web / "public")
    _bundle(web / "dist" / "snapshot-assets", "/* v1 */\n")
    monkeypatch.setattr(credit_snapshot_html, "default_project_root", lambda: web.parent)
    run = _asset_run(tmp_path)
    deliverables.clear_cache()
    before = deliverables._cache_key(run, None)
    assert b"/* v1 */" in deliverables._cached_report(run)
    moved = tmp_path / "moved-fonts"
    (web / "public" / "fonts").rename(moved)  # the files keep their inodes and bytes
    (web / "public" / "fonts").symlink_to(moved, target_is_directory=True)
    assert deliverables._cache_key(run, None) != before
    with pytest.raises(ValueError, match="link"):
        deliverables._cached_report(run)


def test_feed_asset_reads_through_read_regular_and_folds_a_failed_read_as_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asset = tmp_path / "a.bin"
    asset.write_bytes(b"abc")
    seen: list[Path] = []

    def digest(read: Any) -> bytes:
        monkeypatch.setattr(deliverables.http_base, "read_regular", read)
        hasher = hashlib.sha256()
        deliverables._feed_asset(hasher, asset)
        return hasher.digest()

    def none(path: Path, _log: Any, **_: Any) -> None:
        seen.append(path)

    def broken(path: Path, _log: Any, **_: Any) -> bytes:
        raise OSError(5, "input/output error")

    assert digest(none) == digest(broken)
    assert seen == [asset]
    assert digest(lambda path, _log, **_: b"abc") != digest(none)


def test_plain_folder_rejects_junctions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    junction_dir = tmp_path / "junction"
    junction_dir.mkdir()
    assert deliverables._plain_folder(real_dir) is True
    monkeypatch.setattr(Path, "is_junction", lambda self: self == junction_dir, raising=False)
    assert deliverables._plain_folder(real_dir) is True
    assert deliverables._plain_folder(junction_dir) is False


def test_a_swapped_public_folder_misses_the_cache_and_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = tmp_path / "project" / "web"
    shutil.copytree(credit_snapshot_html.default_project_root() / "web" / "public", web / "public")
    _bundle(web / "dist" / "snapshot-assets", "/* v1 */\n")
    monkeypatch.setattr(credit_snapshot_html, "default_project_root", lambda: web.parent)
    run = _asset_run(tmp_path)
    deliverables.clear_cache()
    before = deliverables._cache_key(run, None)
    assert b"/* v1 */" in deliverables._cached_report(run)
    moved = tmp_path / "moved-public"
    (web / "public").rename(moved)
    (web / "public").symlink_to(moved, target_is_directory=True)
    assert deliverables._cache_key(run, None) != before
    with pytest.raises(ValueError, match="link"):
        deliverables._cached_report(run)
