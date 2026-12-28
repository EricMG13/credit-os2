"""Bounded Monday-load stress harness for the single-process ``react_frontend`` server.

Drives the real ``react_frontend.make_server`` + ``SignalHost`` + ``accounts.db`` auth gate +
``update_library.publish`` + ``credit_snapshot`` standalone HTML delivery over loopback TCP sockets
using single-threaded ``asyncio`` clients (bounded to ``<= 100`` workers for macOS thread safety).
The only offline boundary is Signal's feed fetcher (returning synthetic Atom XML in memory).
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import importlib
import itertools
import json
import logging
import math
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Coroutine, Mapping, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import react_frontend
from deploy_workflow import library_index
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts import invites as account_invites
from deploy_workflow.accounts import sessions as account_sessions
from deploy_workflow.accounts import store as account_store
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.owners.cpos import request_fingerprint
from deploy_workflow.owners.cpos_launch_prompts import METHOD_MARK
from deploy_workflow.run_start import reference_portfolio
from deploy_workflow.signal import ai_run, groups, threads, topics
from deploy_workflow.signal import fetch as signal_fetch
from deploy_workflow.signal import ingest as signal_ingest
from deploy_workflow.signal import service as signal_service
from deploy_workflow.signal import store as signal_store
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User
from react_frontend import signal_host

FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "credit_snapshot"
MAX_CONCURRENCY = 100
DEFAULT_CONCURRENCY = 50
MIN_RUNS, MAX_RUNS, DEFAULT_RUNS = 10, 200, 150
MAX_UPLOAD_MIB, DEFAULT_UPLOAD_MIB = 25, 8
MAX_SWAP_CYCLES, DEFAULT_SWAP_CYCLES = 50, 10
SERVER_CONNECTIONS_CAP = 64
SCENARIO_NAMES = (
    "mixed_reads",
    "signal_writes",
    "auth_burst",
    "large_uploads",
    "connection_cap",
    "mid_publish_swap",
)
REAL_MODULES = ("CP-1", "CP-1A", "CP-1B", "CP-1C", "CP-1D", "CP-2", "CP-DR")
QUARTERS = ("2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31")


@dataclass(frozen=True)
class StressConfig:
    runs: int
    concurrency: int
    scenarios: tuple[str, ...]
    upload_mib: int
    swap_cycles: int
    json_out: Path | None
    fail_on_anomalies: bool


@dataclass(frozen=True)
class FixtureInfo:
    base_dir: Path
    root: Path
    web_dir: Path
    accounts_dir: Path
    admin_token: str
    analyst_tokens: tuple[str, ...]
    reader_tokens: tuple[str, ...]
    story_ids: tuple[int, ...]
    topic_ids: tuple[int, ...]
    thread_ids: tuple[int, ...]
    real_run_id: str
    real_run_ids: tuple[str, ...]
    all_run_folders: tuple[str, ...]

    def to_json_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        for key in ("base_dir", "root", "web_dir", "accounts_dir"):
            raw[key] = str(raw[key])
        return raw

    @classmethod
    def from_json_dict(cls, data: Mapping[str, Any]) -> FixtureInfo:
        return cls(
            base_dir=Path(str(data["base_dir"])),
            root=Path(str(data["root"])),
            web_dir=Path(str(data["web_dir"])),
            accounts_dir=Path(str(data["accounts_dir"])),
            admin_token=str(data["admin_token"]),
            analyst_tokens=tuple(str(x) for x in data["analyst_tokens"]),
            reader_tokens=tuple(str(x) for x in data["reader_tokens"]),
            story_ids=tuple(int(x) for x in data["story_ids"]),
            topic_ids=tuple(int(x) for x in data["topic_ids"]),
            thread_ids=tuple(int(x) for x in data["thread_ids"]),
            real_run_id=str(data["real_run_id"]),
            real_run_ids=tuple(str(x) for x in data["real_run_ids"]),
            all_run_folders=tuple(str(x) for x in data["all_run_folders"]),
        )


@dataclass(frozen=True)
class RequestSpec:
    method: str
    path: str
    token: str | None = None
    body: bytes | None = None
    headers: tuple[tuple[str, str], ...] = ()
    timeout: float = 10.0
    stream_chunk_bytes: int = 0


@dataclass(frozen=True)
class HttpResponse:
    status: int | None
    headers: dict[str, str]
    body: bytes
    latency_ms: float
    error_kind: str | None = None
    error_detail: str | None = None


@dataclass
class ScenarioResult:
    name: str
    total_requests: int = 0
    ok_count: int = 0
    status_counts: dict[str, int] = field(default_factory=dict)
    error_500_count: int = 0
    connect_errors: int = 0
    eof_drops: int = 0
    reset_or_timeouts: int = 0
    bad_payloads: int = 0
    anomalies: list[str] = field(default_factory=list)
    latency_ms: dict[str, float] = field(default_factory=dict)
    endpoint_latency_ms: dict[str, dict[str, float]] = field(default_factory=dict)
    rss_mib: dict[str, float] = field(default_factory=dict)
    peak_threads: int = 0
    sqlite_busy_count: int = 0
    sub_metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _RealRunSpec:
    issuer_id: str
    issuer_name: str
    as_of: str
    with_rv: bool


@dataclass(frozen=True)
class _RealRunArtifacts:
    instructions: dict[str, Any]
    handoffs: dict[str, Any]
    selected: dict[str, str]
    files_map: dict[str, bytes]


@dataclass(frozen=True)
class _SyntheticParsers:
    structured: Callable[..., tuple[list[dict[str, Any]], str | None]]
    reader_fields: Callable[[list[dict[str, Any]]], dict[str, Any]]
    report_fields: Callable[[list[dict[str, Any]], dict[str, Any] | None], dict[str, Any]]


@dataclass(frozen=True)
class _SyntheticRunCtx:
    folder: str
    issuer_id: str
    issuer_name: str
    quarter: str
    seq: int


def _load_parsers() -> _SyntheticParsers:
    src = importlib.import_module("deploy_workflow.credit_os.source")
    hf = importlib.import_module("deploy_workflow.credit_os.handoff_fields")
    return _SyntheticParsers(src.structured, hf.reader_fields, hf.report_fields)


def _publish_library(engine_root: Path, *, write_legacy_data_js: bool = False) -> Any:
    return importlib.import_module("deploy_workflow.update_library").publish(
        engine_root, write_legacy_data_js=write_legacy_data_js
    )


def percentile(values: Sequence[float], pct: float) -> float:
    """Compute the ``pct``-th percentile (0..100) using linear interpolation.

    Returns ``0.0`` when ``values`` is empty. Otherwise sorts ascending and interpolates
    linearly at rank ``r = (n - 1) * pct / 100.0`` between ``floor(r)`` and ``ceil(r)``.
    """
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct / 100.0
    low, high = math.floor(rank), math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] + (rank - low) * (ordered[high] - ordered[low])


def latency_summary(samples: Sequence[float]) -> dict[str, float]:
    if not samples:
        return {"p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0, "mean": 0.0}
    return {
        "p50": round(percentile(samples, 50.0), 3),
        "p95": round(percentile(samples, 95.0), 3),
        "p99": round(percentile(samples, 99.0), 3),
        "max": round(max(samples), 3),
        "mean": round(sum(samples) / len(samples), 3),
    }


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _put_bytes(path: Path, raw: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return _sha256(raw)


def _write_minimal_web(web_dir: Path) -> None:
    (web_dir / "connected-assets").mkdir(parents=True, exist_ok=True)
    (web_dir / "fonts").mkdir(parents=True, exist_ok=True)
    html = (
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        '<script src="./connected-assets/app-12345678.js"></script>'
        "</head><body>stress</body></html>"
    )
    (web_dir / "index.html").write_text(html, encoding="utf-8")
    (web_dir / "connected.html").write_text(html, encoding="utf-8")
    (web_dir / "connected-assets" / "app-12345678.js").write_text("void 0;\n", encoding="utf-8")
    for font in (
        "Geist-Regular",
        "Geist-Medium",
        "Geist-SemiBold",
        "GeistMono-Regular",
        "GeistMono-Medium",
        "SchibstedGrotesk-SemiBold",
    ):  # the six faces the standalone snapshot page inlines
        (web_dir / "fonts" / f"{font}.woff2").write_bytes(b"wOF2stress")
    (web_dir / "symbol.svg").write_text("<svg/>", encoding="utf-8")
    (web_dir / "snapshot-assets").mkdir(parents=True, exist_ok=True)
    (web_dir / "snapshot-assets" / "snapshot.js").write_text("void 0;\n", encoding="utf-8")
    (web_dir / "snapshot-assets" / "snapshot.css").write_text("body{}\n", encoding="utf-8")


def _seed_accounts(accounts_dir: Path) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    accounts_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(accounts_dir, 0o700)
    db = account_store.open_db(accounts_dir)
    now = datetime.now(UTC)
    specs = (
        ("Ada L", "admin", True),
        ("Ben K", "analyst", True),
        ("Cara M", "analyst", True),
        ("Dan R", "analyst", True),
        ("Eva S", "analyst", True),
        ("Fay T", "reader", False),
        ("Gus P", "reader", False),
    )
    tokens: list[str] = []
    try:
        for idx, (name, role, is_writer) in enumerate(specs, start=1):
            account, _ = account_invites.create_account(
                db,
                name=name,
                email=f"stress-{idx}@example.org",
                profile_type=role,
                now=now,
            )
            if is_writer:
                account_store.set_analyst_name_override(db, account.id, name)
            tokens.append(account_sessions.mint_session(db, account.id, now=now))
    finally:
        db.close()
    return tokens[0], tuple(tokens[1:5]), tuple(tokens[5:7])


def _seed_signal(root: Path) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    db = signal_store.open_db(root)
    now = datetime(2026, 11, 28, 8, 30, tzinfo=UTC)
    src_specs = (
        ("Stress Regulator", "regulator", "https://stress.local/feed-1"),
        ("Stress Wire", "news", "https://stress.local/feed-2"),
        ("Stress Ratings", "ratings", "https://stress.local/feed-3"),
    )
    try:
        src_ids = []
        for s_name, s_kind, s_url in src_specs:
            sid = signal_store.propose_source(db, s_name, s_kind, s_url, "Ada L")
            signal_store.set_source_state(db, sid, "approved")
            src_ids.append(sid)
        for idx in range(60):
            kw = ("refinancing", "covenant", "leverage", "liquidity")[idx % 4]
            entry = Entry(
                f"Stress {kw} update {idx + 1}",
                f"https://stress.local/story-{idx + 1}",
                now,
                f"Issuer {kw} commentary for item {idx + 1}.",
            )
            signal_store.add_story(db, src_ids[idx % len(src_ids)], entry, now)
        story_ids = tuple(
            int(r["id"]) for r in db.execute("SELECT id FROM stories ORDER BY id ASC").fetchall()
        )
        topic_ids = tuple(
            topics.add_topic(db, t_name, [kw], [], "Ada L")
            for t_name, kw in (
                ("Refinancing", "refinancing"),
                ("Covenants", "covenant"),
                ("Leverage", "leverage"),
                ("Liquidity", "liquidity"),
            )
        )
        owner = User("Ada L", "owner")
        gids = [
            groups.create_group(db, owner, "Credit Desk", "everyone"),
            groups.create_group(db, owner, "CLO Monitor", "everyone"),
        ]
        for gid in gids:
            for member in ("Ada L", "Ben K", "Cara M", "Dan R", "Eva S", "Fay T", "Gus P"):
                groups.add_member(db, owner, gid, member)
        thread_ids = tuple(
            int(
                threads.share(
                    db,
                    owner,
                    gids[i % 2],
                    threads.Item(story_ids[i], f"Seeded thread {i + 1}"),
                    now,
                )[0]
            )
            for i in range(5)
        )
    finally:
        db.close()
    return story_ids, topic_ids, thread_ids


def _seed_standing_portfolios(layout: Layout) -> None:
    store = rp.Store(reference_portfolio.standing_root(layout))
    stored_at = datetime(2026, 3, 22, 9, 0, tzinfo=UTC)
    names = ("Northbridge Holdings plc", "Quill Packaging", "Rowan Logistics", "Sable Foods")
    positions = tuple(
        rp.Position(
            idx,
            borrower=name,
            asset_type="loan",
            rating_bucket="B",
            discount_margin=Decimal(500),
            weight=Decimal("2.5"),
        )
        for idx, name in enumerate(names, start=1)
    )
    limits = (
        rp.Limit(
            "constraints.csv",
            2,
            "Sector",
            "Industrials max",
            "<= 20% NAV",
            "Hard",
            "18.0%",
            "2.0%",
            "Pass",
            "",
        ),
    )
    cols = (
        ("borrower", "Borrower Name"),
        ("weight", "Share of Priced MV (%)"),
        ("discount_margin", "Mid 3Y DM"),
    )
    store.save(
        rp.Portfolio(
            "clo",
            "CLO portfolio",
            "clo",
            date(2026, 3, 20),
            stored_at,
            (),
            positions,
            limits,
            columns_found=cols,
        )
    )


def _pinned_context_bytes(issuer_id: str, issuer_name: str, as_of: str) -> bytes:
    doc = json.loads((REPO_ROOT / "cases" / "context" / "research-minimal.json").read_text("utf-8"))
    doc["run"].update(pathway="credit_snapshot", case_kind="synthetic", as_of=as_of)
    doc["identity"].update(issuer_id=issuer_id, issuer_name=issuer_name)
    return json.dumps(doc).encode()


def _write_real_run(layout: Layout, spec: _RealRunSpec) -> str:
    run_id = f"{spec.issuer_id}-{spec.as_of}-credit_snapshot"
    run_dir = layout.runs / run_id
    run_meta = {
        "schema_version": "run/2",
        "run_id": run_id,
        "issuer_id": spec.issuer_id,
        "issuer_name": spec.issuer_name,
        "as_of": spec.as_of,
        "method_version": "deploy-v-r14",
        "case_kind": "synthetic",
        "pathway": "credit_snapshot",
        "requested_modules": list(REAL_MODULES),
    }
    method_text, _ = library_index.current_method()
    instructions: dict[str, Any] = {}
    handoffs: dict[str, Any] = {}
    selected: dict[str, str] = {}
    files_map: dict[str, bytes] = {"view.json": json.dumps({"run": run_meta}).encode()}
    for mod in REAL_MODULES:
        instr = f"# {mod}\n\n{METHOD_MARK}{method_text(mod)}\n"
        instructions[mod] = {
            "path": f"instructions/{mod}.md",
            "sha256": _put_bytes(run_dir / f"instructions/{mod}.md", instr.encode()),
        }
        inputs = {
            "run": run_meta,
            "module_id": mod,
            "instructions": instr,
            "sources": {},
            "handoffs": {},
            "retained_response_sha256": None,
        }
        fsha = request_fingerprint(inputs)
        req: dict[str, Any] = {**inputs, "attempt": 1, "feedback": []}
        _put_bytes(
            run_dir / f"requests/{mod}/{fsha}/1.request.json",
            json.dumps(req, sort_keys=True).encode(),
        )
        raw = (FIXTURES_DIR / "handoffs" / f"{mod}.md").read_bytes()
        rel = f"requests/{mod}/{fsha}/1.response.md"
        handoffs[mod] = {"path": rel, "sha256": _put_bytes(run_dir / rel, raw)}
        selected[mod] = rel
        files_map[f"{mod}.md"] = raw
    _finalize_real_run(
        layout,
        run_dir,
        spec,
        run_meta,
        _RealRunArtifacts(instructions, handoffs, selected, files_map),
    )
    return run_id


def synthetic_call_row(run_id: str, issuer_id: str) -> dict[str, Any]:
    """A calls.jsonl row with every field ``CallRecord`` requires (live-provider fixture)."""
    return {
        "schema_version": "model-call/1",
        "run_id": run_id,
        "case_id": issuer_id,
        "pathway": "credit_snapshot",
        "module_id": "CP-1",
        "step_id": "CP-1",
        "attempt": 0,
        "call_index": 0,
        "config_id": "copilot-sol-medium",
        "provider": "openai",
        "requested_model": "gpt-6.1-sol",
        "reported_model": "gpt-6.1-sol",
        "requested_effort": "medium",
        "invocation_digest": _sha256(f"{run_id}:CP-1:0".encode()),
        "request_id": f"req-{run_id}",
        "http_status": 200,
        "started_at": "2026-11-28T08:50:00Z",
        "first_byte_at": "2026-11-28T08:50:02Z",
        "finished_at": "2026-11-28T08:51:00Z",
        "input_tokens": 1000,
        "cached_read_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 500,
        "reasoning_tokens": 0,
        "reserved_usd": "0.50",
        "settled_usd": "0.10",
        "cost_status": "computed",
        "tool_calls": [],
        "submit_sha256": None,
        "error_class": None,
        "error": None,
    }


def _finalize_real_run(
    layout: Layout,
    run_dir: Path,
    spec: _RealRunSpec,
    run_meta: dict[str, Any],
    art: _RealRunArtifacts,
) -> None:
    run_id = str(run_meta["run_id"])
    ctx_raw = _pinned_context_bytes(spec.issuer_id, spec.issuer_name, spec.as_of)
    sources: dict[str, Any] = {
        "context": {
            "path": "context.json",
            "sha256": _put_bytes(run_dir / "inputs" / _sha256(ctx_raw), ctx_raw),
        }
    }
    rv_path = FIXTURES_DIR / "SYNTHETIC-rv-worksheet.csv"
    if spec.with_rv and rv_path.is_file():
        rv_raw = rv_path.read_bytes()
        sources[rv_path.name] = {
            "path": rv_path.name,
            "sha256": _put_bytes(run_dir / "inputs" / _sha256(rv_raw), rv_raw),
        }
    wf = {
        "run": run_meta,
        "instructions": art.instructions,
        "provider_cap_usd": "50",
        "selection": "preset",
        "preset_requested_modules": list(REAL_MODULES),
        "sources": sources,
    }
    wf_sha = _put_bytes(run_dir / "workflow.json", json.dumps(wf).encode())
    man_raw = json.dumps({"run": run_meta, "handoffs": art.handoffs}).encode()
    man_sha = _sha256(man_raw)
    _put_bytes(run_dir / f"delivery-{man_sha}.json", man_raw)
    del_id = _sha256(json.dumps({k: _sha256(v) for k, v in sorted(art.files_map.items())}).encode())
    del_dir = run_dir / "deliveries" / del_id
    receipt = {name: _put_bytes(del_dir / name, raw) for name, raw in art.files_map.items()}
    rec_sha = _put_bytes(del_dir / "delivery.json", json.dumps({"files": receipt}).encode())
    comp = {
        "kind": "cpos-markdown-delivery/1",
        "execution": "live-provider",
        "scope": "Synthetic stress fixture",
        "provider_cap_usd": "50",
        "modules": art.selected,
        "module_execution": dict.fromkeys(REAL_MODULES, "live-provider"),
        "delivery_manifest_sha256": man_sha,
        "delivery_sha256": rec_sha,
        "workflow_sha256": wf_sha,
        "published_at": "2026-11-28T09:00:00+00:00",
    }
    comp_raw = json.dumps(comp, indent=2).encode()
    _put_bytes(run_dir / f"completed-{_sha256(comp_raw)}.json", comp_raw)
    call_row = synthetic_call_row(run_id, spec.issuer_id)
    _put_bytes(run_dir / "live/calls.jsonl", (json.dumps(call_row) + "\n").encode())
    _put_bytes(run_dir / "live/loop.json", json.dumps({"config": "copilot-sol-medium"}).encode())
    runs.save(
        layout,
        runs.Record(
            id=run_id,
            pathway="credit_snapshot",
            folder=run_id,
            status="finished",
            claimed_at="2026-11-28T08:45:00Z",
            issuer_id=spec.issuer_id,
            issuer_name=spec.issuer_name,
            as_of=spec.as_of,
        ),
    )


def _synthetic_markdown(code: str, issuer_name: str, quarter: str, seq: int) -> str:
    lev, cov = round(3.4 + (seq % 7) * 0.25, 2), round(3.5 + (seq % 5) * 0.3, 2)
    hdr = (
        "### Reader summary\n\n"
        "| Bottom line | Confidence | Main limitation |\n| --- | --- | --- |\n"
    )
    if code == "CP-2":
        return (
            f"# CP-2 handoff\n\n## Request\n{issuer_name} as of {quarter}.\n\n## Findings\n\n"
            f"### Bottom line\n{issuer_name} maintains stable liquidity with {lev}x net leverage. "
            "Cash conversion supports senior debt service.\nBasis: filing.txt, p. 14.\n\n"
            "### Key findings\n"
            f"- Net leverage stands at {lev}x on LTM EBITDA.\nBasis: filing.txt, p. 14.\n"
            f"- Interest cover is {cov}x under base rates.\nBasis: filing.txt, p. 15.\n"
            "- Revolving facility remains undrawn.\nBasis: filing.txt, p. 18.\n\n"
            "### Limitations\nPrivate customer split unavailable.\n\n"
            "## Confidence inputs\nAudited filings.\n\n"
            "## Gaps\n- Segment margin split omitted.\n- Leases estimated.\n"
        )
    if code == "CP-1":
        return (
            f"# CP-1 handoff\n\n## Request\n{issuer_name} as of {quarter}.\n\n## Findings\n\n{hdr}"
            f"| Net leverage is {lev}x at {quarter}. | Medium | Synthetic fixture. |\n\n"
            "| Finding | Creditor impact | Confidence |\n| --- | --- | --- |\n"
            "| Cash flow remained positive. | Supports debt service. | Medium |\n\n"
            "### Chart data: leverage\n\n"
            "| Period | Total debt / EBITDA | Net debt / EBITDA | Reporting unit | "
            "Basis and limitation |\n| --- | --- | --- | --- | --- |\n"
            f"| FY2023 | {lev + 0.6:.2f} | {lev + 0.3:.2f} | x | Annual report, p. 12. |\n"
            f"| FY2024 | {lev + 0.4:.2f} | {lev + 0.2:.2f} | x | Annual report, p. 12. |\n"
            f"| FY2025 | {lev + 0.2:.2f} | {lev + 0.1:.2f} | x | Annual report, p. 12. |\n"
            f"| LTM 1Q26 | {lev + 0.1:.2f} | {lev:.2f} | x | Interim filing, p. 4. |\n\n"
            "### Chart data: cash flow bridge\n\n"
            "| Step | Amount | Reporting unit | Basis and limitation |\n| --- | --- | --- | --- |\n"
            "| Opening cash | Not supplied: bridge omitted | US$m | Interim filing, p. 5. |\n"
            "| Closing cash | Not supplied: bridge omitted | US$m | Interim filing, p. 5. |\n"
        )
    if code == "CP-4":
        return (
            f"# CP-4 handoff\n\n## Request\n{issuer_name} covenants.\n\n## Findings\n\n{hdr}"
            "| Covenant headroom remains adequate. | Medium | Synthetic fixture. |\n\n"
            "| Finding | Creditor impact | Confidence |\n| --- | --- | --- |\n"
            "| Maintenance test passes comfortably. | Low breach risk. | Medium |\n\n"
            "### Chart data: covenant headroom\n\n"
            "| Test | Threshold | Current | Headroom | Direction | Reporting unit | "
            "Basis and limitation |\n| --- | --- | --- | --- | --- | --- | --- |\n"
            f"| Max senior net leverage | 5.0 | {lev} | {5.0 - lev:.2f}x | Passes below | "
            "x | Credit agreement, s. 7.1. |\n"
        )
    return (
        f"# {code} handoff\n\n## Request\n{issuer_name} as of {quarter}.\n\n## Findings\n\n{hdr}"
        f"| {code} completed for {quarter}. | Medium | Synthetic fixture. |\n\n"
        "| Finding | Creditor impact | Confidence |\n| --- | --- | --- |\n"
        f"| {code} metrics stable. | Neutral credit view. | Medium |\n"
    )


def _populate_synthetic_runs(data: dict[str, Any], target_runs: int) -> list[str]:
    parsers = _load_parsers()
    folders = [str(run["folder"]) for run in data["workspace"]["runs"].values()]
    needed = max(0, target_runs - len(folders))
    issuer_count = max(5, target_runs // 4)
    for idx in range(needed):
        issuer_idx = idx % issuer_count
        quarter = QUARTERS[(idx // issuer_count) % len(QUARTERS)]
        issuer_id = f"issuer-{issuer_idx + 1:03d}"
        issuer_name = f"Synthetic Credit {issuer_idx + 1:03d} Ltd"
        folder = f"{issuer_id}-{quarter}-credit_snapshot"
        if folder in data["workspace"]["runs"]:
            folder = f"{folder}-{idx}"
        folders.append(folder)
        _append_one_synthetic_run(
            data, _SyntheticRunCtx(folder, issuer_id, issuer_name, quarter, idx), parsers
        )
    return folders


def _append_one_synthetic_run(
    data: dict[str, Any], ctx: _SyntheticRunCtx, parsers: _SyntheticParsers
) -> None:
    modules = ("CP-0", "CP-1", "CP-2", "CP-4", "CP-5", "CP-6")
    mod_map: dict[str, Any] = {}
    handoff_links: list[dict[str, str]] = []
    for code in modules:
        raw = _synthetic_markdown(code, ctx.issuer_name, ctx.quarter, ctx.seq).encode()
        digest = _sha256(raw)
        if digest not in data["workspace"]["handoffs"]:
            sections, _ = parsers.structured(raw, strict=False)
            data["workspace"]["handoffs"][digest] = sections
        else:
            sections = data["workspace"]["handoffs"][digest]
        fields = parsers.reader_fields(sections)
        rep = parsers.report_fields(sections, fields["summary"])
        oid = f"{ctx.folder}/deliveries/syn/{code}.md"
        data["workspace"]["outputs"][oid] = {
            "id": oid,
            "run": ctx.folder,
            "module": code,
            "source": f"deliveries/syn/{code}.md",
            "file": f"{ctx.folder}--{code}.md",
            "href": f"../runs/{ctx.folder}/deliveries/syn/{code}.md",
            "label": code,
            "sha256": digest,
            "case": f"{ctx.issuer_name} · {ctx.folder.upper()}",
            "period": f"As of {ctx.quarter}",
            "scope": "Retained module output",
            "firstHeading": "Bottom line",
            **fields,
            **rep,
        }
        mod_map[code] = {"outputs": [oid], "inputs": [], "default": oid}
        handoff_links.append(
            {"module": code, "name": f"{code}.md", "href": f"downloads/{ctx.folder}/{code}.md"}
        )
        data["chips"][f"{oid}:1"] = [{"text": "filing.txt p. 14", "kind": "source"}]
    _add_synthetic_catalogue_and_run(data, ctx, modules, mod_map, handoff_links)


def _add_synthetic_catalogue_and_run(
    data: dict[str, Any],
    ctx: _SyntheticRunCtx,
    modules: tuple[str, ...],
    mod_map: dict[str, Any],
    handoff_links: list[dict[str, str]],
) -> None:
    files = [
        {"name": f"doc-{i:02d}.md", "href": f"../runs/{ctx.folder}/doc-{i:02d}.md"}
        for i in range(20)
    ]
    data["catalogue"]["real"].append(
        {
            "id": ctx.folder,
            "issuer": ctx.issuer_id.upper(),
            "ticker": None,
            "name": ctx.issuer_name,
            "title": "Full credit assessment",
            "workflow": "Full credit assessment",
            "sector": "Industrials",
            "country": "United Kingdom",
            "currency": "GBP",
            "date": ctx.quarter,
            "period": ctx.quarter,
            "period_kind": "Quarterly",
            "summary": "Synthetic stress run",
            "gaps": [],
            "metrics": {},
            "artifacts": [],
            "files": files,
        }
    )
    data["workspace"]["runs"][ctx.folder] = {
        "runId": ctx.folder,
        "revisions": [],
        "folder": ctx.folder,
        "issuer": ctx.issuer_name,
        "title": ctx.issuer_name,
        "run": ctx.folder.upper(),
        "sector": "Industrials",
        "period": f"As of {ctx.quarter}",
        "pathway": "credit_snapshot",
        "requested": list(modules),
        "asOf": ctx.quarter,
        "first": "CP-0",
        "modules": mod_map,
        "publicationVerified": True,
        "issuerKey": f"id:{ctx.issuer_id}",
        "issuerHeading": ctx.issuer_name,
        "issuerTerms": [ctx.issuer_name, ctx.issuer_id],
        "evidence": {
            "sources": [],
            "unused": [],
            "unrecorded": [],
            "noSourcesModules": list(modules),
            "handoffs": handoff_links,
            "zip": None,
            "record": {"instructions": [], "calls": []},
        },
        "record": {
            "steps": [{"module": m, "started": None, "accepted": None} for m in modules],
            "timed": False,
        },
        "methodChanges": [],
        "assessmentScope": "standard",
        "publishedAt": "2026-11-28T09:00:00+00:00",
        "changes": {
            "lead": "CP-2",
            "first_run": True,
            "pack": None,
            "note": None,
            "problem": None,
            "verdicts": None,
        },
    }


_SYSTEM_META = frozenset(
    {"made_by", "schema_version", "publication_revision", "publication_digest"}
)


def _compact_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _load_data_js(path: Path) -> dict[str, Any]:
    prefix = "window.CREDIT_OS_DATA="
    raw = path.read_text(encoding="utf-8").removeprefix(prefix).rstrip().rstrip(";")
    loaded = json.loads(raw)
    if not isinstance(loaded, dict):
        raise TypeError(f"Expected object in {path}")
    return loaded


def _run_row_from_record(row: Mapping[str, Any]) -> library_store.RunRow:
    return library_store.RunRow(
        folder=str(row["folder"]),
        run_key=str(row["run_key"]),
        run_id=row["run_id"],
        issuer_key=str(row["issuer_key"]),
        issuer_id=row["issuer_id"],
        issuer_name=str(row["issuer_name"]),
        recorded_name=row["recorded_name"],
        sector=row["sector"],
        as_of=row["as_of"],
        pathway=row["pathway"],
        case_kind=row["case_kind"],
        assessment_scope=row["assessment_scope"],
        published_at=row["published_at"],
        execution_mode=row["execution_mode"],
        publication_verified=int(row["publication_verified"]),
        latest=int(row["latest"]),
        latest_shared_with=int(row["latest_shared_with"]),
        delivery_sha256=str(row["delivery_sha256"]),
        workflow_sha256=str(row["workflow_sha256"]),
        completion_sha256=str(row["completion_sha256"]),
        manifest_sha256=row["manifest_sha256"],
        run_fingerprint_sha256=str(row["run_fingerprint_sha256"]),
        catalogue_json=str(row["catalogue_json"]),
        run_summary_json=str(row["run_summary_json"]),
        not_assessable_json=str(row["not_assessable_json"]),
        delivered_with_gaps_json=str(row["delivered_with_gaps_json"]),
        updated_at=str(row["updated_at"]),
    )


def _existing_real_writes(
    db: sqlite3.Connection, real_folders: set[str]
) -> tuple[dict[str, library_store.RunWrite], dict[str, str]]:
    meta = {k: v for k, v in library_store.read_meta(db).items() if k not in _SYSTEM_META}
    existing: dict[str, library_store.RunWrite] = {}
    for row in library_store.list_runs(db):
        folder = str(row["folder"])
        if folder not in real_folders:
            continue
        payload = library_store.get_run_payload(db, folder)
        if payload is None:
            raise RuntimeError(f"Missing real run payload for {folder} in library.db")
        docs = [
            library_store.EvidenceDocument(
                document_name=str(doc["document_name"]),
                document_type=str(doc["document_type"]),
                source=str(doc["source"]),
                usage=str(doc["usage"]),
                evidence_url=str(doc["evidence_url"]),
                doc_date=doc["doc_date"],
                read_by=tuple(json.loads(doc["read_by_json"])),
                sha256=doc["sha256"],
            )
            for doc in db.execute(
                "SELECT doc_date, document_name, document_type, source, usage, "
                "read_by_json, sha256, evidence_url FROM evidence_documents "
                "WHERE run_folder=? ORDER BY id",
                (folder,),
            )
        ]
        existing[folder] = library_store.RunWrite(_run_row_from_record(row), payload, docs)
    return existing, meta


def _synthetic_run_write(
    run_key: str,
    run: Mapping[str, Any],
    entry: Mapping[str, Any],
    data: Mapping[str, Any],
    *,
    latest: bool,
) -> library_store.RunWrite:
    ws = data["workspace"]
    folder = str(run["folder"])
    issuer_key = str(run.get("issuerKey") or folder)
    issuer_name = str(entry.get("name") or run.get("issuerName") or run.get("issuer") or issuer_key)
    run_outputs = {
        oid: out for oid, out in ws.get("outputs", {}).items() if out.get("run") == run_key
    }
    hashes = {out["sha256"] for out in run_outputs.values() if isinstance(out.get("sha256"), str)}
    run_handoffs = {h: ws["handoffs"][h] for h in hashes if h in ws.get("handoffs", {})}
    run_chips = {
        ck: cv for ck, cv in data.get("chips", {}).items() if ck.rpartition(":")[0] in run_outputs
    }
    digest = _sha256(_compact_json({"folder": folder, "outputs": sorted(run_outputs)}).encode())
    summary: dict[str, Any] = {
        field: run[field]
        for field in (
            "folder",
            "runId",
            "issuerHeading",
            "issuerTerms",
            "pathway",
            "asOf",
            "period",
            "publicationVerified",
            "assessmentScope",
            "publishedAt",
        )
        if field in run
    }
    summary.update(
        runKey=run_key,
        issuerKey=issuer_key,
        issuerName=issuer_name,
        history={
            "modules": list(run.get("modules", {})),
            "earlierFormat": True,
            "earlierMethods": False,
        },
        _publisher={"download_hashes": {}},
    )
    row = library_store.RunRow(
        folder=folder,
        run_key=run_key,
        run_id=str(run.get("runId") or folder),
        issuer_key=issuer_key,
        issuer_id=entry.get("issuer"),
        issuer_name=issuer_name,
        recorded_name=str(run.get("issuer") or issuer_name),
        sector=run.get("sector"),
        as_of=entry.get("date") or run.get("asOf"),
        pathway=run.get("pathway"),
        case_kind="synthetic",
        assessment_scope=run.get("assessmentScope"),
        published_at=run.get("publishedAt"),
        execution_mode=run.get("executionMode"),
        publication_verified=int(bool(run.get("publicationVerified"))),
        latest=int(latest),
        latest_shared_with=0,
        delivery_sha256=digest,
        workflow_sha256=digest,
        completion_sha256=digest,
        manifest_sha256=digest,
        run_fingerprint_sha256=digest,
        catalogue_json=_compact_json(entry),
        run_summary_json=_compact_json(summary),
        not_assessable_json="[]",
        delivered_with_gaps_json="[]",
        updated_at="0",
    )
    payload = {
        "run": dict(run),
        "outputs": run_outputs,
        "handoffs": run_handoffs,
        "inputs": {},
        "chips": run_chips,
        "catalogue": dict(entry),
    }
    return library_store.RunWrite(row, payload)


def _sync_synthetic_library_db(
    lib_dir: Path, data: Mapping[str, Any], real_folders: Sequence[str]
) -> None:
    real_set = set(real_folders)
    with closing(library_store.open_db(lib_dir, read_only=True)) as db:
        db.execute("BEGIN")
        existing, meta = _existing_real_writes(db, real_set)
    runs_map: Mapping[str, Mapping[str, Any]] = data["workspace"]["runs"]
    cat_by_id = {str(entry["id"]): entry for entry in data["catalogue"]["real"]}
    latest_by_issuer: dict[str, tuple[str, str]] = {}
    for run in runs_map.values():
        folder = str(run["folder"])
        if folder in existing:
            continue
        ik = str(run.get("issuerKey") or folder)
        pair = (str(run.get("asOf") or ""), folder)
        if ik not in latest_by_issuer or pair > latest_by_issuer[ik]:
            latest_by_issuer[ik] = pair
    writes: list[library_store.RunWrite] = []
    for run_key, run in runs_map.items():
        folder = str(run["folder"])
        if folder in existing:
            writes.append(existing[folder])
            continue
        ik = str(run.get("issuerKey") or folder)
        is_latest = latest_by_issuer.get(ik) == (str(run.get("asOf") or ""), folder)
        writes.append(_synthetic_run_write(run_key, run, cat_by_id[folder], data, latest=is_latest))
    meta["catalogue_order_json"] = _compact_json([e["id"] for e in data["catalogue"]["real"]])
    meta["run_order_json"] = _compact_json(list(runs_map))
    with closing(library_store.open_db(lib_dir)) as db:
        library_store.rebuild_atomic(db, runs=writes, meta_updates=meta)


def build_fixture(base_dir: Path, runs_count: int) -> FixtureInfo:
    """Create a complete stress fixture directory under ``base_dir`` (ideally under ``/tmp``)."""
    root, web_dir, accounts_dir = base_dir / "app", base_dir / "web", base_dir / "accounts"
    layout = ensure_layout(root)
    _write_minimal_web(web_dir)
    admin_tok, analyst_toks, reader_toks = _seed_accounts(accounts_dir)
    story_ids, topic_ids, thread_ids = _seed_signal(root)
    _seed_standing_portfolios(layout)
    real_specs = (
        _RealRunSpec("northbridge", "Northbridge Holdings plc", "2026-03-31", True),
        _RealRunSpec("meridian", "Meridian Industrial plc", "2026-03-31", False),
        _RealRunSpec("veridian", "Veridian Services Ltd", "2026-03-31", False),
    )
    real_run_ids = tuple(_write_real_run(layout, spec) for spec in real_specs)
    _publish_library(layout.engine, write_legacy_data_js=True)
    data_path = layout.engine / "library" / "data.js"
    prefix = "window.CREDIT_OS_DATA="
    data = _load_data_js(data_path)
    all_folders = _populate_synthetic_runs(data, runs_count)
    rendered = prefix + json.dumps(data, ensure_ascii=True, allow_nan=False) + ";\n"
    data_path.write_text(rendered, encoding="utf-8", newline="\n")
    (base_dir / "synthetic_data.js").write_text(rendered, encoding="utf-8", newline="\n")
    _sync_synthetic_library_db(layout.engine / "library", data, real_run_ids)
    info = FixtureInfo(
        base_dir=base_dir,
        root=layout.root,
        web_dir=web_dir,
        accounts_dir=accounts_dir,
        admin_token=admin_tok,
        analyst_tokens=analyst_toks,
        reader_tokens=reader_toks,
        story_ids=story_ids,
        topic_ids=topic_ids,
        thread_ids=thread_ids,
        real_run_id=real_run_ids[0],
        real_run_ids=real_run_ids,
        all_run_folders=tuple(all_folders),
    )
    meta_path = base_dir / "fixture.json"
    meta_path.write_text(json.dumps(info.to_json_dict(), indent=2), encoding="utf-8")
    os.chmod(meta_path, 0o600)
    return info


def _make_synthetic_fetch() -> signal_ingest.FetchFn:
    counter = itertools.count(1)
    lock = threading.Lock()

    def synthetic_fetch(
        url: str,
        etag: str | None,
        modified: str | None,
        /,
        *,
        declared: signal_fetch.Declared | None = None,
    ) -> signal_fetch.Fetched:
        del etag, modified, declared
        with lock:
            seq = next(counter)
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            "<title>Synthetic Stress Feed</title>"
            f"<entry><title>Refinancing liquidity alert {seq}-a</title>"
            f'<link href="{url}/entry-{seq}-a"/><updated>{now_iso}</updated>'
            f"<summary>Covenant and leverage update {seq}a.</summary></entry>"
            f"<entry><title>Covenant leverage note {seq}-b</title>"
            f'<link href="{url}/entry-{seq}-b"/><updated>{now_iso}</updated>'
            f"<summary>Liquidity and refinancing note {seq}b.</summary></entry>"
            "</feed>"
        ).encode()
        return signal_fetch.Fetched(body=xml, etag=f'"stress-{seq}"', modified=None)

    return synthetic_fetch


def serve_fixture_forever(fixture_dir: Path) -> int:
    """Internal child-process server entrypoint (``--serve-fixture DIR``)."""
    info = FixtureInfo.from_json_dict(json.loads((fixture_dir / "fixture.json").read_text("utf-8")))
    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(logging.INFO)
    for name in (
        "deploy_workflow.signal",
        "deploy_workflow.http_base",
        "deploy_workflow.run_start",
        "react_frontend",
    ):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
    with react_frontend.make_server(
        info.root,
        web=info.web_dir,
        port=0,
        environ={},
        sign_in=True,
        accounts_dir=info.accounts_dir,
    ) as server:
        syn_js = fixture_dir / "synthetic_data.js"
        if syn_js.is_file():
            shutil.copy2(syn_js, info.root / "_engine" / "library" / "data.js")
            _sync_synthetic_library_db(
                info.root / "_engine" / "library", _load_data_js(syn_js), info.real_run_ids
            )
        if server.signal is not None:
            signal_ingest.MIN_INTERVAL = timedelta(seconds=0)
            server.signal.loop = signal_service.Loop(
                info.root, fetch_fn=_make_synthetic_fetch(), ai=ai_run.Setup(environ={})
            )
        stop = threading.Event()

        def _scheduler_loop() -> None:
            while not stop.is_set():
                server.scheduler.step()
                stop.wait(0.5)

        def _request_stop(_signum: int, _frame: Any) -> None:
            stop.set()
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, _request_stop)
        signal.signal(signal.SIGINT, _request_stop)
        with signal_host.running(server.signal, tick=0.25):
            sched_thread = threading.Thread(target=_scheduler_loop, name="sched-loop", daemon=True)
            sched_thread.start()
            print(
                json.dumps({"port": int(server.server_address[1]), "pid": os.getpid()}), flush=True
            )
            try:
                server.serve_forever(poll_interval=0.02)
            finally:
                stop.set()
                sched_thread.join(timeout=2.0)
    return 0


class ServerHandle:
    """Manages the child ``--serve-fixture`` process, stderr log buffer, and ``ps`` sampling."""

    def __init__(self, fixture_dir: Path) -> None:
        cmd = [sys.executable, str(Path(__file__).resolve()), "--serve-fixture", str(fixture_dir)]
        self.proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(REPO_ROOT)
        )
        self.stderr_lines: list[str] = []
        self._lock = threading.Lock()
        self._stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr_thread.start()
        try:
            assert self.proc.stdout is not None
            ready_line = self.proc.stdout.readline()
            if not ready_line:
                raise RuntimeError(f"server child exited before ready: {self.stderr_snapshot()}")
            ready = json.loads(ready_line)
            self.port = int(ready["port"])
            self.pid = int(ready["pid"])
        except BaseException:
            self.close()
            raise

    def _drain_stderr(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            with self._lock:
                self.stderr_lines.append(line)

    def stderr_snapshot(self) -> str:
        with self._lock:
            return "".join(self.stderr_lines)

    def stderr_count(self) -> int:
        with self._lock:
            return len(self.stderr_lines)

    def stderr_since(self, offset: int) -> list[str]:
        with self._lock:
            return list(self.stderr_lines[offset:])

    def sample_ps(self) -> tuple[float, int]:
        rss_done = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(self.pid)],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        thr_done = subprocess.run(
            ["ps", "-M", "-p", str(self.pid)],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        rss_out = rss_done.stdout.strip()
        rss_mib = float(rss_out) / 1024.0 if rss_done.returncode == 0 and rss_out else 0.0
        thr_count = max(0, len(thr_done.stdout.splitlines()) - 1) if thr_done.returncode == 0 else 0
        return rss_mib, thr_count

    def close(self) -> None:
        try:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=2.0)
        finally:
            self._stderr_thread.join(timeout=2.0)
            if self.proc.stdout is not None:
                self.proc.stdout.close()
            if self.proc.stderr is not None and not self._stderr_thread.is_alive():
                self.proc.stderr.close()


def _decode_chunked(raw: bytes) -> bytes:
    out = bytearray()
    idx = 0
    while idx < len(raw):
        end = raw.find(b"\r\n", idx)
        if end < 0:
            raise ValueError("truncated chunked header")
        size_token = raw[idx:end].split(b";", 1)[0].strip()
        if not size_token:
            raise ValueError("empty chunk size")
        size = int(size_token, 16)
        if size < 0:
            raise ValueError("negative chunk size")
        idx = end + 2
        if size == 0:
            if raw[idx:] != b"\r\n" and not raw[idx:].endswith(b"\r\n\r\n"):
                raise ValueError("truncated terminating chunk")
            return bytes(out)
        if idx + size + 2 > len(raw):
            raise ValueError("truncated chunked body")
        if raw[idx + size : idx + size + 2] != b"\r\n":
            raise ValueError("missing CRLF after chunk payload")
        out.extend(raw[idx : idx + size])
        idx += size + 2
    raise ValueError("missing terminating zero-size chunk")


def _parse_http_reply(raw: bytes) -> tuple[int, dict[str, str], bytes]:
    head, sep, rest = raw.partition(b"\r\n\r\n")
    if not sep:
        raise ValueError("incomplete HTTP header block")
    lines = head.decode("iso-8859-1").split("\r\n")
    parts = lines[0].split(" ", 2)
    if len(parts) < 2:
        raise ValueError("malformed HTTP status line")
    status = int(parts[1])
    headers = {
        name.strip().lower(): val.strip()
        for line in lines[1:]
        for name, _, val in (line.partition(":"),)
        if name
    }
    chunked = "chunked" in headers.get("transfer-encoding", "").lower()
    if not chunked and "content-length" in headers:
        expected_len = int(headers["content-length"])
        if expected_len < 0 or len(rest) != expected_len:
            raise ValueError(f"content-length mismatch: expected {expected_len}, got {len(rest)}")
    body = _decode_chunked(rest) if chunked else rest
    if headers.get("content-encoding", "").lower() == "gzip" and body:
        body = gzip.decompress(body)
    return status, headers, body


def _build_request_head(port: int, spec: RequestSpec) -> bytes:
    lines = [f"{spec.method} {spec.path} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Connection: close"]
    if spec.token is not None:
        lines.append(f"Cookie: credit_os_session={spec.token}")
    if spec.method in ("POST", "DELETE"):
        lines.append(f"Origin: http://127.0.0.1:{port}")
    lines.extend(f"{k}: {v}" for k, v in spec.headers)
    if spec.body is not None:
        lines.append(f"Content-Length: {len(spec.body)}")
    elif spec.method == "POST":
        lines.append("Content-Length: 0")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


async def _send_body(writer: asyncio.StreamWriter, spec: RequestSpec) -> None:
    if spec.body is None:
        return
    if spec.stream_chunk_bytes > 0:
        for offset in range(0, len(spec.body), spec.stream_chunk_bytes):
            writer.write(spec.body[offset : offset + spec.stream_chunk_bytes])
            await writer.drain()
    else:
        writer.write(spec.body)
        await writer.drain()


async def send_http(port: int, spec: RequestSpec) -> HttpResponse:
    started = time.perf_counter()
    writer: asyncio.StreamWriter | None = None
    try:
        reader, conn_writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", port), timeout=spec.timeout
        )
        writer = conn_writer
        conn_writer.write(_build_request_head(port, spec))
        await conn_writer.drain()
        await _send_body(conn_writer, spec)
        raw = await asyncio.wait_for(reader.read(), timeout=spec.timeout)
    except OSError as err:
        reset_types = (ConnectionResetError, BrokenPipeError, TimeoutError)
        kind = "reset_or_timeout" if isinstance(err, reset_types) else "connect_error"
        return _err_reply(started, kind, f"{type(err).__name__}: {err}")
    finally:
        if writer is not None:
            writer.close()
    if not raw:
        return _err_reply(started, "eof_drop", "peer closed with 0 bytes")
    try:
        status, headers, body = _parse_http_reply(raw)
    except (ValueError, gzip.BadGzipFile) as err:
        return _err_reply(started, "bad_payload", str(err))
    return HttpResponse(status, headers, body, (time.perf_counter() - started) * 1000.0)


def _err_reply(started: float, kind: str, detail: str) -> HttpResponse:
    return HttpResponse(None, {}, b"", (time.perf_counter() - started) * 1000.0, kind, detail)


def _append_bounded(notes: list[str], note: str, *, limit: int) -> None:
    if len(notes) < limit:
        notes.append(note)


def _tally_reply(
    result: ScenarioResult,
    reply: HttpResponse,
    validator: Callable[[HttpResponse], str | None] | None = None,
) -> None:
    result.total_requests += 1
    if reply.error_kind is not None:
        if reply.error_kind == "connect_error":
            result.connect_errors += 1
            _append_bounded(result.anomalies, f"connect_error: {reply.error_detail}", limit=5)
        elif reply.error_kind == "eof_drop":
            result.eof_drops += 1
            _append_bounded(result.anomalies, f"eof_drop: {reply.error_detail}", limit=5)
        elif reply.error_kind == "reset_or_timeout":
            result.reset_or_timeouts += 1
            _append_bounded(result.anomalies, f"reset_or_timeout: {reply.error_detail}", limit=5)
        else:
            result.bad_payloads += 1
            _append_bounded(
                result.anomalies, f"malformed HTTP response: {reply.error_detail}", limit=20
            )
        return
    assert reply.status is not None
    key = str(reply.status)
    result.status_counts[key] = result.status_counts.get(key, 0) + 1
    if reply.status == 500:
        result.error_500_count += 1
        _append_bounded(result.anomalies, "HTTP 500 returned", limit=20)
    if validator is not None and (problem := validator(reply)) is not None:
        result.bad_payloads += 1
        _append_bounded(result.anomalies, problem, limit=20)
        return
    if 200 <= reply.status < 400:
        result.ok_count += 1


def _validate_json_dict(reply: HttpResponse, *, expected_status: int = 200) -> str | None:
    if reply.status != expected_status:
        return f"expected {expected_status}, got {reply.status}"
    try:
        parsed = json.loads(reply.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        return f"invalid JSON: {err}"
    if not isinstance(parsed, dict):
        return f"expected JSON object, got {type(parsed).__name__}"
    return None


_SNAPSHOT_DATA = re.compile(
    r'<script id="credit-snapshot-data" type="application/json">(.*?)</script>', re.DOTALL
)
_SNAPSHOT_ANALYST = '<script id="credit-snapshot-analyst" type="application/json">'


def _snapshot_payload_error(text: str) -> str | None:
    data = _SNAPSHOT_DATA.search(text)
    if data is None:
        return "snapshot html has no credit-snapshot-data script"
    try:
        payload = json.loads(data.group(1))
    except json.JSONDecodeError as err:
        return f"snapshot data is not JSON: {err}"
    if not isinstance(payload, dict) or payload.get("schema") != "credit-snapshot-html/1":
        return "snapshot data schema is not credit-snapshot-html/1"
    return None


def _validate_snapshot_html(reply: HttpResponse) -> str | None:
    kind = reply.headers.get("content-type", "")
    try:
        text = reply.body.decode("utf-8")
    except UnicodeDecodeError as error:
        return f"snapshot html is not UTF-8: {error}"
    checks = (
        (reply.status != 200, f"snapshot html expected 200, got {reply.status}"),
        ("text/html" not in kind, f"snapshot html content-type {kind!r}"),
        (
            not text.lower().startswith("<!doctype html>"),
            "snapshot html does not start with <!doctype html>",
        ),
        (_SNAPSHOT_ANALYST not in text, "snapshot html has no credit-snapshot-analyst script"),
        ('url("/fonts/' in text or "url('/fonts/" in text, "snapshot html still links /fonts/"),
    )
    failed = next((message for bad, message in checks if bad), None)
    return failed or _snapshot_payload_error(text)


class _Sampler:
    def __init__(self, server: ServerHandle) -> None:
        self.server = server
        self.start_rss, start_threads = server.sample_ps()
        self.peak_rss, self.peak_threads = self.start_rss, start_threads
        self.stderr_offset = server.stderr_count()
        self._stop = asyncio.Event()

    async def run(self) -> None:
        while not self._stop.is_set():
            rss, thr = await asyncio.to_thread(self.server.sample_ps)
            self.peak_rss, self.peak_threads = max(self.peak_rss, rss), max(self.peak_threads, thr)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=0.15)
            except TimeoutError:
                pass

    def finish(self, result: ScenarioResult) -> None:
        end_rss, thr = self.server.sample_ps()
        self.peak_rss, self.peak_threads = max(self.peak_rss, end_rss), max(self.peak_threads, thr)
        result.rss_mib = {
            "start": round(self.start_rss, 2),
            "peak": round(self.peak_rss, 2),
            "end": round(end_rss, 2),
            "delta": round(end_rss - self.start_rss, 2),
        }
        result.peak_threads = self.peak_threads
        joined = "".join(self.server.stderr_since(self.stderr_offset))
        busy = joined.count("SQLITE_BUSY") + joined.lower().count("database is locked")
        result.sqlite_busy_count = busy
        if busy > 0:
            result.anomalies.append(f"SQLITE_BUSY / locked observed {busy} time(s) in stderr")
        if (tb_count := joined.count("Traceback (most recent call last)")) > 0:
            result.anomalies.append(f"unhandled traceback observed {tb_count} time(s) in stderr")


async def _run_with_sampler(
    server: ServerHandle, coro: Coroutine[Any, Any, ScenarioResult]
) -> ScenarioResult:
    sampler = _Sampler(server)
    task = asyncio.create_task(sampler.run())
    result: ScenarioResult | None = None
    try:
        result = await coro
        return result
    finally:
        sampler._stop.set()
        await task
        if result is not None:
            sampler.finish(result)


def _interleaved_schedule(weights: Sequence[tuple[str, int]], count: int) -> list[str]:
    credits = dict.fromkeys((k for k, _ in weights), 0)
    weight_map = dict(weights)
    out: list[str] = []
    for _ in range(count):
        for k, w in weights:
            credits[k] += w
        chosen = max(weight_map, key=lambda k: credits[k])
        credits[chosen] -= sum(weight_map.values())
        out.append(chosen)
    return out


async def _run_mixed_reads(port: int, cfg: StressConfig, info: FixtureInfo) -> ScenarioResult:
    result = ScenarioResult(name="mixed_reads")
    total = min(cfg.concurrency * 6, 400)
    weights = (
        ("library", 25),
        ("coverage", 20),
        ("snapshot", 20),
        ("report", 15),
        ("snapshot_html", 10),
        ("context", 10),
    )
    queue: asyncio.Queue[tuple[int, str]] = asyncio.Queue()
    for idx, kind in enumerate(_interleaved_schedule(weights, total)):
        queue.put_nowait((idx, kind))
    latencies: list[float] = []
    by_ep: dict[str, list[float]] = {k: [] for k, _ in weights}
    tokens = (info.admin_token, *info.analyst_tokens, *info.reader_tokens)

    async def worker() -> None:
        while not queue.empty():
            idx, kind = queue.get_nowait()
            folder = info.all_run_folders[idx % len(info.all_run_folders)]
            path, check = _mixed_target(kind, folder, info.real_run_id)
            spec = RequestSpec(
                "GET", path, token=tokens[idx % len(tokens)], headers=(("Accept-Encoding", "gzip"),)
            )
            reply = await send_http(port, spec)
            latencies.append(reply.latency_ms)
            by_ep[kind].append(reply.latency_ms)
            _tally_reply(result, reply, check)

    await asyncio.gather(*(worker() for _ in range(min(cfg.concurrency, total))))
    result.latency_ms = latency_summary(latencies)
    result.endpoint_latency_ms = {k: latency_summary(v) for k, v in by_ep.items() if v}
    return result


def _mixed_target(
    kind: str, folder: str, real_run_id: str
) -> tuple[str, Callable[[HttpResponse], str | None]]:
    if kind == "library":
        return "/connected/library", _validate_json_dict
    if kind == "coverage":
        return "/connected/coverage", _validate_json_dict
    if kind == "snapshot":
        return f"/connected/snapshot?run={folder}", _validate_json_dict
    if kind == "report":
        return f"/connected/report/{folder}", _validate_json_dict
    if kind == "snapshot_html":
        return (
            f"/connected/deliverables/{real_run_id}/credit-snapshot.html",
            _validate_snapshot_html,
        )
    return "/connected/context", _validate_json_dict


def _count_signal_stories(root: Path) -> int:
    db_path = root / "signal" / "signal.db"
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=5.0)
    try:
        row = conn.execute("SELECT COUNT(*) FROM stories").fetchone()
        return int(row[0]) if row is not None else 0
    finally:
        conn.close()


async def _run_signal_writes(port: int, cfg: StressConfig, info: FixtureInfo) -> ScenarioResult:
    result = ScenarioResult(name="signal_writes")
    workers, total = min(cfg.concurrency, 40), min(cfg.concurrency * 5, 250)
    writers = (info.admin_token, *info.analyst_tokens)
    queue: asyncio.Queue[int] = asyncio.Queue()
    for idx in range(total):
        queue.put_nowait(idx)
    latencies: list[float] = []
    stories_before = _count_signal_stories(info.root)

    async def worker() -> None:
        while not queue.empty():
            idx = queue.get_nowait()
            reply = await send_http(port, _signal_spec(idx, writers[idx % len(writers)], info))
            latencies.append(reply.latency_ms)
            _tally_reply(result, reply, _validate_json_dict)

    await asyncio.gather(*(worker() for _ in range(min(workers, total))))
    stories_after = _count_signal_stories(info.root)
    if stories_after <= stories_before:
        await asyncio.sleep(0.35)
        stories_after = _count_signal_stories(info.root)
    result.sub_metrics["stories_before"] = stories_before
    result.sub_metrics["stories_after"] = stories_after
    result.sub_metrics["stories_ingested"] = stories_after - stories_before
    status_reply = await send_http(
        port, RequestSpec("GET", "/signal/api/status", token=info.admin_token)
    )
    _tally_reply(result, status_reply, partial(_validate_signal_status, result))
    result.latency_ms = latency_summary(latencies)
    return result


def _signal_spec(idx: int, token: str, info: FixtureInfo) -> RequestSpec:
    op = idx % 6
    sid = info.story_ids[idx % len(info.story_ids)]
    tid = info.thread_ids[idx % len(info.thread_ids)]
    topic_id = info.topic_ids[idx % len(info.topic_ids)]
    if op == 0:
        return RequestSpec("POST", f"/signal/api/stories/{sid}/save", token=token)
    if op == 1:
        return RequestSpec("DELETE", f"/signal/api/stories/{sid}/save", token=token)
    if op == 2:
        payload = json.dumps({"text": f"stress note {idx}"}).encode()
        return RequestSpec(
            "POST",
            f"/signal/api/threads/{tid}/comments",
            token=token,
            body=payload,
            headers=(("Content-Type", "application/json"),),
        )
    if op == 3:
        return RequestSpec("POST", f"/signal/api/topics/{topic_id}/follow", token=token)
    if op == 4:
        return RequestSpec("DELETE", f"/signal/api/topics/{topic_id}/follow", token=token)
    return RequestSpec("GET", "/signal/api/snapshot?format=2", token=token)


def _validate_signal_status(result: ScenarioResult, reply: HttpResponse) -> str | None:
    if (err := _validate_json_dict(reply, expected_status=200)) is not None:
        return err
    data = json.loads(reply.body.decode("utf-8"))
    loop_error = data.get("loop_error")
    result.sub_metrics["loop_error"] = loop_error
    if loop_error is not None:
        return f"Signal loop_error: {loop_error}"
    return None


async def _run_auth_burst(port: int, cfg: StressConfig, info: FixtureInfo) -> ScenarioResult:
    result = ScenarioResult(name="auth_burst")
    total = min(cfg.concurrency * 6, 400)
    queue: asyncio.Queue[int] = asyncio.Queue()
    for idx in range(total):
        queue.put_nowait(idx)
    tokens = (info.admin_token, *info.analyst_tokens, *info.reader_tokens)
    latencies: list[float] = []

    async def worker() -> None:
        while not queue.empty():
            idx = queue.get_nowait()
            spec, expected, require_acct = _auth_case(idx, tokens)
            reply = await send_http(port, spec)
            latencies.append(reply.latency_ms)
            _tally_reply(
                result,
                reply,
                partial(_check_auth_reply, expected=expected, require_acct=require_acct),
            )

    await asyncio.gather(*(worker() for _ in range(min(cfg.concurrency, total))))
    result.latency_ms = latency_summary(latencies)
    return result


def _auth_case(idx: int, tokens: tuple[str, ...]) -> tuple[RequestSpec, int, bool | None]:
    mode, tok = idx % 6, tokens[idx % len(tokens)]
    if mode == 0:
        return RequestSpec("GET", "/auth/me", token=tok), 200, True
    if mode == 1:
        return RequestSpec("GET", "/connected/context", token=tok), 200, None
    if mode == 2:
        return RequestSpec("GET", "/connected/library", token=tok), 200, None
    if mode == 3:
        return (
            RequestSpec(
                "GET", "/connected/context", token="invalid_stress_token_00000000000000000000000"
            ),
            401,
            None,
        )
    if mode == 4:
        return RequestSpec("GET", "/auth/me", token=None), 200, False
    return RequestSpec("GET", "/connected/library", token=None), 401, None


def _check_auth_reply(
    reply: HttpResponse, *, expected: int, require_acct: bool | None
) -> str | None:
    if (err := _validate_json_dict(reply, expected_status=expected)) is not None:
        return err
    if require_acct is None:
        return None
    account = json.loads(reply.body.decode("utf-8")).get("account")
    if require_acct and not isinstance(account, dict):
        return "valid /auth/me missing account object"
    if not require_acct and account is not None:
        return "unauthenticated /auth/me returned non-null account"
    return None


def _validate_submission_reply(reply: HttpResponse) -> str | None:
    if (err := _validate_json_dict(reply, expected_status=200)) is not None:
        return err
    sid = json.loads(reply.body.decode("utf-8")).get("id")
    if not isinstance(sid, (str, int)) or not str(sid):
        return "submission create response missing 'id'"
    return None


def _create_submission_id(result: ScenarioResult, reply: HttpResponse) -> str | None:
    before_bad = result.bad_payloads
    _tally_reply(result, reply, _validate_submission_reply)
    if reply.error_kind is not None or result.bad_payloads > before_bad:
        return None
    return str(json.loads(reply.body.decode("utf-8"))["id"])


async def _run_large_uploads(port: int, cfg: StressConfig, info: FixtureInfo) -> ScenarioResult:
    result = ScenarioResult(name="large_uploads")
    token = info.analyst_tokens[0]
    sids: list[str] = []
    for _ in range(4):
        reply = await send_http(port, RequestSpec("POST", "/api/submissions", token=token))
        if (sid := _create_submission_id(result, reply)) is None:
            return result
        sids.append(sid)
    payload = b"X" * (cfg.upload_mib * 1024 * 1024)
    upload_latencies: list[float] = []
    read_latencies: list[float] = []

    async def upload_one(idx: int, sid: str) -> None:
        spec = RequestSpec(
            "POST",
            f"/api/submissions/{sid}/files?name=filing-{idx}.bin",
            token=token,
            body=payload,
            timeout=60.0,
            stream_chunk_bytes=1024 * 1024,
        )
        rep = await send_http(port, spec)
        upload_latencies.append(rep.latency_ms)
        _tally_reply(result, rep, _validate_json_dict)

    read_queue: asyncio.Queue[int] = asyncio.Queue()
    for i in range(40):
        read_queue.put_nowait(i)

    async def read_worker() -> None:
        while not read_queue.empty():
            read_queue.get_nowait()
            rep = await send_http(port, RequestSpec("GET", "/connected/library", token=token))
            read_latencies.append(rep.latency_ms)
            _tally_reply(result, rep, _validate_json_dict)

    tasks = [upload_one(i, sid) for i, sid in enumerate(sids)]
    tasks.extend(read_worker() for _ in range(min(cfg.concurrency, 16)))
    await asyncio.gather(*tasks)
    await asyncio.sleep(0.1)
    result.latency_ms = latency_summary(upload_latencies + read_latencies)
    result.sub_metrics["upload_latency_ms"] = latency_summary(upload_latencies)
    result.sub_metrics["interleaved_read_latency_ms"] = latency_summary(read_latencies)
    return result


async def _run_connection_cap(port: int, cfg: StressConfig, info: FixtureInfo) -> ScenarioResult:
    del cfg
    result = ScenarioResult(name="connection_cap")
    token = info.admin_token
    held_writers: list[asyncio.StreamWriter] = []
    over_replies: list[HttpResponse] = []
    try:
        for _ in range(SERVER_CONNECTIONS_CAP):
            _, writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", port), timeout=2.0
            )
            held_writers.append(writer)
        await asyncio.sleep(0.2)
        overflow = min(16, MAX_CONCURRENCY - SERVER_CONNECTIONS_CAP)
        over_replies = list(
            await asyncio.gather(
                *(
                    send_http(
                        port, RequestSpec("GET", "/connected/context", token=token, timeout=2.0)
                    )
                    for _ in range(overflow)
                )
            )
        )
    finally:
        for writer in held_writers:
            writer.close()
    rejected = sum(
        1
        for r in over_replies
        if r.error_kind in ("connect_error", "eof_drop")
        or (
            r.error_kind == "reset_or_timeout"
            and not (r.error_detail or "").startswith("TimeoutError:")
        )
    )
    hung = sum(1 for r in over_replies if (r.error_detail or "").startswith("TimeoutError:"))
    served = sum(1 for r in over_replies if r.status is not None)
    if not over_replies or rejected < len(over_replies) or served > 0 or hung > 0:
        result.anomalies.append(
            f"overflow connections above {SERVER_CONNECTIONS_CAP}: "
            f"rejected={rejected}/{len(over_replies)}, served={served}, hung={hung}"
        )
    if (recovery_ms := await _poll_recovery(port, token)) is None:
        result.anomalies.append("server did not recover within 3.0s after closing 64 idle sockets")
    herd = min(80, MAX_CONCURRENCY)
    herd_replies = await asyncio.gather(
        *(
            send_http(port, RequestSpec("GET", "/connected/context", token=token, timeout=5.0))
            for _ in range(herd)
        )
    )
    for rep in herd_replies:
        _tally_reply_cap(result, rep)
    result.latency_ms = latency_summary([r.latency_ms for r in herd_replies])
    result.sub_metrics = {
        "held_sockets": SERVER_CONNECTIONS_CAP,
        "overflow_attempted": len(over_replies),
        "overflow_rejected": rejected,
        "recovery_ms": round(recovery_ms, 2) if recovery_ms is not None else None,
        "herd_attempted": herd,
        "herd_200": sum(1 for r in herd_replies if r.status == 200),
        "herd_eof_drops": sum(1 for r in herd_replies if r.error_kind == "eof_drop"),
        "herd_connect_errors": sum(1 for r in herd_replies if r.error_kind == "connect_error"),
        "herd_reset_or_timeouts": sum(
            1 for r in herd_replies if r.error_kind == "reset_or_timeout"
        ),
    }
    return result


def _tally_reply_cap(result: ScenarioResult, reply: HttpResponse) -> None:
    result.total_requests += 1
    if reply.error_kind is not None:
        if reply.error_kind == "connect_error":
            result.connect_errors += 1
        elif reply.error_kind == "eof_drop":
            result.eof_drops += 1
        elif reply.error_kind == "reset_or_timeout":
            result.reset_or_timeouts += 1
        else:
            result.bad_payloads += 1
            result.anomalies.append(f"malformed HTTP in herd: {reply.error_detail}")
        return
    assert reply.status is not None
    result.status_counts[str(reply.status)] = result.status_counts.get(str(reply.status), 0) + 1
    if reply.status == 500:
        result.error_500_count += 1
        result.anomalies.append("HTTP 500 in connection_cap herd")
    elif 200 <= reply.status < 400:
        result.ok_count += 1


async def _poll_recovery(port: int, token: str) -> float | None:
    started = time.perf_counter()
    deadline = time.monotonic() + 3.0
    while (remaining := deadline - time.monotonic()) > 0:
        rep = await send_http(
            port,
            RequestSpec("GET", "/connected/context", token=token, timeout=min(1.0, remaining)),
        )
        if rep.status == 200:
            return (time.perf_counter() - started) * 1000.0
        sleep_for = min(0.05, max(0.0, deadline - time.monotonic()))
        if sleep_for > 0:
            await asyncio.sleep(sleep_for)
    return None


async def _run_mid_publish_swap(port: int, cfg: StressConfig, info: FixtureInfo) -> ScenarioResult:
    result = ScenarioResult(name="mid_publish_swap")
    engine_root = info.root / "_engine"
    await asyncio.to_thread(_publish_library, engine_root)
    swap_done = asyncio.Event()
    latencies: list[float] = []
    by_ep: dict[str, list[float]] = {
        k: [] for k in ("library", "coverage", "snapshot", "report", "download")
    }
    counter = 0

    async def swapper() -> None:
        try:
            for _ in range(cfg.swap_cycles):
                await asyncio.to_thread(_publish_library, engine_root)
                await asyncio.sleep(0.01)
        finally:
            swap_done.set()

    async def reader_worker(worker_id: int) -> None:
        nonlocal counter
        step = worker_id
        while counter < 600 and (not swap_done.is_set() or counter < 60):
            counter += 1
            ep, path, validator = _swap_target(step, info.real_run_id)
            step += 1
            rep = await send_http(port, RequestSpec("GET", path, token=info.admin_token))
            latencies.append(rep.latency_ms)
            by_ep[ep].append(rep.latency_ms)
            _tally_reply(result, rep, validator)

    await asyncio.gather(swapper(), *(reader_worker(i) for i in range(min(cfg.concurrency, 24))))
    result.latency_ms = latency_summary(latencies)
    result.endpoint_latency_ms = {k: latency_summary(v) for k, v in by_ep.items() if v}
    result.sub_metrics["swap_cycles"] = cfg.swap_cycles
    return result


def _validate_download(reply: HttpResponse) -> str | None:
    return (
        None if reply.status == 200 and len(reply.body) > 0 else f"download status {reply.status}"
    )


def _swap_target(
    step: int, real_run_id: str
) -> tuple[str, str, Callable[[HttpResponse], str | None]]:
    choice = step % 5
    if choice == 0:
        return "library", "/connected/library", _validate_json_dict
    if choice == 1:
        return "coverage", "/connected/coverage", _validate_json_dict
    if choice == 2:
        return "snapshot", f"/connected/snapshot?run={real_run_id}", _validate_json_dict
    if choice == 3:
        return "report", f"/connected/report/{real_run_id}", _validate_json_dict
    return "download", f"/library/downloads/{real_run_id}/CP-1.md", _validate_download


SCENARIO_RUNNERS: dict[
    str, Callable[[int, StressConfig, FixtureInfo], Coroutine[Any, Any, ScenarioResult]]
] = {
    "mixed_reads": _run_mixed_reads,
    "signal_writes": _run_signal_writes,
    "auth_burst": _run_auth_burst,
    "large_uploads": _run_large_uploads,
    "connection_cap": _run_connection_cap,
    "mid_publish_swap": _run_mid_publish_swap,
}


async def run_all_scenarios(
    cfg: StressConfig, info: FixtureInfo, server: ServerHandle
) -> list[ScenarioResult]:
    return [
        await _run_with_sampler(server, SCENARIO_RUNNERS[name](server.port, cfg, info))
        for name in cfg.scenarios
    ]


def _print_summary(results: Sequence[ScenarioResult]) -> None:
    header = (
        f"{'Scenario':<18} {'Reqs':>5} {'OK':>5} {'500s':>5} {'Bad':>5} "
        f"{'EOF':>5} {'TO':>5} {'Busy':>5} {'p50ms':>8} {'p95ms':>8} {'MaxRSS':>8} {'Thr':>4}"
    )
    print(header)
    print("-" * len(header))
    for r in results:
        print(
            f"{r.name:<18} {r.total_requests:>5} {r.ok_count:>5} {r.error_500_count:>5} "
            f"{r.bad_payloads:>5} {r.eof_drops:>5} {r.reset_or_timeouts:>5} "
            f"{r.sqlite_busy_count:>5} "
            f"{r.latency_ms.get('p50', 0.0):>8.1f} {r.latency_ms.get('p95', 0.0):>8.1f} "
            f"{r.rss_mib.get('peak', 0.0):>8.1f} {r.peak_threads:>4}"
        )
        for note in r.anomalies[:5]:
            print(f"  anomaly [{r.name}]: {note}")


def _parse_scenarios(raw: str) -> tuple[str, ...]:
    if raw.strip().lower() == "all":
        return SCENARIO_NAMES
    chosen = tuple(dict.fromkeys(part.strip() for part in raw.split(",") if part.strip()))
    unknown = [name for name in chosen if name not in SCENARIO_NAMES]
    if not chosen or unknown:
        raise ValueError(f"unknown scenario(s): {', '.join(unknown) or raw}")
    return chosen


def parse_args(argv: Sequence[str] | None = None) -> tuple[StressConfig, Path | None]:
    parser = argparse.ArgumentParser(
        description="Bounded Monday-load stress test for react_frontend"
    )
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS)
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    parser.add_argument("--scenarios", default="all")
    parser.add_argument("--upload-mib", type=int, default=DEFAULT_UPLOAD_MIB)
    parser.add_argument("--swap-cycles", type=int, default=DEFAULT_SWAP_CYCLES)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--fail-on-anomalies", action="store_true")
    parser.add_argument("--serve-fixture", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.serve_fixture is not None:
        return StressConfig(DEFAULT_RUNS, 1, (), 1, 1, None, False), args.serve_fixture
    if not MIN_RUNS <= args.runs <= MAX_RUNS:
        parser.error(f"--runs must be between {MIN_RUNS} and {MAX_RUNS}")
    if not 1 <= args.concurrency <= MAX_CONCURRENCY:
        parser.error(f"--concurrency must be between 1 and {MAX_CONCURRENCY}")
    if not 1 <= args.upload_mib <= MAX_UPLOAD_MIB:
        parser.error(f"--upload-mib must be between 1 and {MAX_UPLOAD_MIB}")
    if not 1 <= args.swap_cycles <= MAX_SWAP_CYCLES:
        parser.error(f"--swap-cycles must be between 1 and {MAX_SWAP_CYCLES}")
    try:
        scenarios = _parse_scenarios(args.scenarios)
    except ValueError as err:
        parser.error(str(err))
    cfg = StressConfig(
        args.runs,
        args.concurrency,
        scenarios,
        args.upload_mib,
        args.swap_cycles,
        args.json_out,
        bool(args.fail_on_anomalies),
    )
    return cfg, None


def _has_anomalies(results: Sequence[ScenarioResult]) -> bool:
    return any(
        r.error_500_count > 0
        or r.sqlite_busy_count > 0
        or r.bad_payloads > 0
        or bool(r.anomalies)
        or (
            r.name != "connection_cap"
            and (r.connect_errors > 0 or r.eof_drops > 0 or r.reset_or_timeouts > 0)
        )
        for r in results
    )


def main(argv: Sequence[str] | None = None) -> int:
    cfg, serve_dir = parse_args(argv)
    if serve_dir is not None:
        return serve_fixture_forever(serve_dir)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="cos-st-") as tmp:
        info = build_fixture(Path(tmp), cfg.runs)
        server = ServerHandle(info.base_dir)
        try:
            results = asyncio.run(run_all_scenarios(cfg, info, server))
        finally:
            server.close()
    _print_summary(results)
    payload = {
        "config": {**asdict(cfg), "json_out": str(cfg.json_out) if cfg.json_out else None},
        "scenarios": {r.name: asdict(r) for r in results},
        "has_anomalies": _has_anomalies(results),
    }
    if cfg.json_out is not None:
        cfg.json_out.parent.mkdir(parents=True, exist_ok=True)
        cfg.json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return 1 if (cfg.fail_on_anomalies and _has_anomalies(results)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
