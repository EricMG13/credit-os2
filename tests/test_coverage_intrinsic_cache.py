"""Offline parity and cache lifetime checks using the published Coverage proof handoffs."""

import json
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import pytest

from deploy_workflow.cp2_scorecard import Assessment, FactorScore
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.owners import cp2h
from deploy_workflow.run_start import reference_portfolio
from react_frontend.coverage_engine import http_routes
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine.authz import Principal

PROOF = Path(__file__).resolve().parents[1] / "proof/handoffs"
NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
LOCAL = Principal(None, "local_user")
PREVIEW = Principal(None, "preview")
PRECISE_AMOUNT = "1234567890.012345678901234567890"
# Captured from the approved base (728a28f3e) using these same publication bytes.
# Re-pinned 2026-12-15 (#662 rewrote proof/handoffs/CP-2A.md and CP-2G.md): the only decoded change
# against 8a4a3834a is the sha256 of trace operands 8 (CP-2A) and 9 (CP-2G), the new file hashes.
# Re-pinned 2026-12-24 (D1620 rewrote proof/handoffs/CP-2G.md to give separate cash tax and working
# capital drivers): the only change in each pinned output is that file's sha256.
LIVE_WIRE = "45efcefeca0c77fa102753e416bb46eb3455ce60ea2d9a43aa19383e2ca3d6b6"


class _JsonCache:
    def __init__(self):
        self.payloads = {}
        self.reads = self.writes = 0

    def get_cached(self, *key):
        self.reads += 1
        return json.loads(self.payloads[key]) if key in self.payloads else None

    def put_cached(self, folder, content_key, extractor_version, payload):
        self.writes += 1
        self.payloads[folder, content_key, extractor_version] = json.dumps(payload, allow_nan=False)
        return True


@pytest.fixture(autouse=True)
def fresh_cache():
    live.clear_intrinsic_cache()
    yield
    live.clear_intrinsic_cache()


def _publish(layout, snapshot):
    path = layout.engine / "library" / "data.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = ("window.CREDIT_OS_DATA=" + json.dumps(snapshot) + ";\n").encode()
    path.write_bytes(raw)
    return path, sha256(raw).hexdigest()


def _forecast(layout, *, amount=PRECISE_AMOUNT):
    relative = "alpha/deliveries/" + "a" * 64 + "/forecast_exact.json"
    path = layout.runs / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    year = {
        "year": 2027,
        "planning_end": "2027-12-31",
        "revenue": {"amount": amount, "$type": "decimal", "value": "written annotation"},
        "fcf": {"amount": "0.000"},
    }
    raw = json.dumps({"units": "USD millions", "outputs": {"REFERENCE": {"years": [year]}}})
    path.write_text(raw, encoding="utf-8")
    digest = sha256(raw.encode()).hexdigest()
    path.with_name("delivery.json").write_text(json.dumps({"files": {path.name: digest}}))
    return {"downloads": [{"href": f"../runs/{relative}"}]}, digest


@pytest.fixture
def published(tmp_path):
    layout = Layout(tmp_path)
    outputs, handoffs, modules = {}, {}, {}
    for code in ("CP-1", "CP-2", "CP-4", "CP-4C", "CP-2A", "CP-2G"):
        raw = (PROOF / f"{code}.md").read_text(encoding="utf-8")
        digest = sha256(raw.encode()).hexdigest()
        identifier = f"alpha/{code}"
        outputs[identifier] = {"id": identifier, "module": code, "run": "alpha", "sha256": digest}
        handoffs[digest] = sections_of(raw)
        modules[code] = {"default": identifier, "outputs": [identifier]}
    evidence, _ = _forecast(layout)
    snapshot = {
        "catalogue": {
            "real": [
                {"id": "alpha", "name": "Acme (AAA US)", "date": "2025-12-31"},
                {"id": "beta", "name": "Acme (BBB US)", "date": "2025-12-31"},
            ]
        },
        "workspace": {
            "runs": {
                "alpha": {
                    "folder": "alpha",
                    "issuerKey": "a",
                    "publicationVerified": True,
                    "assessmentScope": "standard",
                    "pathway": "credit_snapshot",
                    "evidence": evidence,
                    "modules": modules,
                },
                "beta": {"folder": "beta", "issuerKey": "b"},
            },
            "outputs": outputs,
            "handoffs": handoffs,
            "models": [{"runFolder": "alpha", "source": "CP-2G"}],
        },
        "activity": {},
        "chips": {},
    }
    _publish(layout, snapshot)
    return layout, snapshot


def _wire(data):
    fields = ("universe", "traces", "_trace_meta")
    return http_routes._encode_safe({key: data[key] for key in fields})


def _assert_written_values(row, trace_meta):
    assert row["factors"]["Scale"] == 3
    assert row["assessments"]["Management"] == "Neutral"
    assert row["covenants"]["tests"][0]["name"] == "Net leverage"
    assert row["maturities"]["annual_bars"][1]["amount"] is None
    assert row["recovery"]["scenarios"]["Downside"]["classes"][1]["recovery_pct"] == Decimal("0.00")
    assert row["downside"]["dumbbells"][0]["downside_value"] == Decimal("-5.1250")
    series = row["cp1"]["series"]
    assert isinstance(row["ratingOutlookWatch"], tuple)
    assert isinstance(row["covenants"]["tests"], tuple)
    assert str(series["revenue"][-1]["value"]) == PRECISE_AMOUNT
    assert str(series["fcf"][-1]["value"]) == "0.000"
    assert series["gross_margin"][0]["value"] is None
    assert trace_meta["revenue"]["FY:2027-Q4E"]["$type"] == "decimal"
    assert trace_meta["ebitda"]["FY:2024-Q3"]["period_end"] == date(2024, 9, 30)


def test_cache_reuses_extraction_across_hour_and_json_restart(published, monkeypatch):
    layout, _ = published
    clock = [NOW]
    cache = _JsonCache()
    deps = live.LiveDeps(layout, clock=lambda: clock[0], intrinsic_cache=cache)
    with closing(live.SignalProjectionReader()) as reader:
        first_key = live.build_snapshot_key(deps, LOCAL, reader)
        cold = live.build_live_universe(deps, LOCAL, reader, snapshot_key=first_key)
        alpha, beta = cold["universe"]
        assert [alpha["name"], beta["name"]] == ["Acme", "Acme · 2"]
        assert alpha["runState"] == "Delivered"
        assert alpha["traceId"] == "issuer-ca978112ca1bbdca"
        _assert_written_values(alpha, cold["_trace_meta"]["a"])
        payloads = [live.RunIntrinsic.from_json(json.loads(raw)) for raw in cache.payloads.values()]
        first, second = payloads
        assert first.scorecard.factors[0] == FactorScore("Scale", 3, "Filing p.1; synthetic record")
        assert first.scorecard.assessments[0] == Assessment(
            "Management", "Neutral", "Filing p.1; synthetic record"
        )
        assert second.scorecard is None

        def unexpected(*args, **kwargs):
            pytest.fail("warm Coverage rebuilt a run-intrinsic projection")

        for module, name in (
            (live.statements, "extract_statements"),
            (live.profiles, "extract_scorecard"),
            (live.risk_extractors, "extract_covenants"),
            (live.risk_extractors, "extract_maturities_and_liquidity"),
            (live.risk_extractors, "extract_recovery"),
            (live.risk_extractors, "extract_downside_stress"),
            (live, "_forecast_points"),
        ):
            monkeypatch.setattr(module, name, unexpected)
        clock[0] += timedelta(hours=1)
        new_key = live.build_snapshot_key(deps, LOCAL, reader)
        assert first_key.utc_hour != new_key.utc_hour
        warm = live.build_live_universe(deps, LOCAL, reader, snapshot_key=new_key)
        live.clear_intrinsic_cache()
        restored = live.build_live_universe(deps, LOCAL, reader, snapshot_key=new_key)
        assert cold == warm == restored
        encoded = _wire(cold)
        assert encoded is not None and sha256(encoded).hexdigest() == LIVE_WIRE
        assert encoded == _wire(warm) == _wire(restored)
        assert (cache.reads, cache.writes) == (4, 2)


def test_assembly_rechecks_preview_models_and_display_collisions(published):
    layout, snapshot = published
    deps = live.LiveDeps(layout, clock=lambda: NOW)
    with (
        closing(live.SignalProjectionReader()) as reader,
        patch.object(live, "extract_run_intrinsic", wraps=live.extract_run_intrinsic) as extract,
        patch.object(live, "_forecast_points", wraps=live._forecast_points) as points,
    ):
        cold = live.build_live_universe(deps, LOCAL, reader)
        snapshot["workspace"]["models"] = []
        snapshot["catalogue"]["real"].reverse()
        _publish(layout, snapshot)
        beta, preview = live.build_live_universe(deps, PREVIEW, reader)["universe"]
        assert [beta["name"], preview["name"]] == ["Acme", "Acme · 2"]
        assert preview["runState"] == "Test preview"
        assert not preview["completeness"]["forecast"]
        assert len(cold["universe"][0]["cp1"]["series"]["revenue"]) == 3
        assert len(preview["cp1"]["series"]["revenue"]) == 2
        assert preview["qualitativeText"] == cold["universe"][0]["qualitativeText"]
        assert preview["ratingOutlookWatch"] == cold["universe"][0]["ratingOutlookWatch"]
        assert (extract.call_count, points.call_count) == (2, 1)

        snapshot["workspace"]["models"] = [{"runFolder": "alpha", "source": "CP-2G"}]
        _, digest = _forecast(layout, amount="2.00")
        _publish(layout, snapshot)
        updated = live.build_live_universe(deps, LOCAL, reader)
        assert str(updated["universe"][1]["cp1"]["series"]["revenue"][-1]["value"]) == "2.00"
        assert updated["_trace_meta"]["a"]["revenue"]["FY:2027-Q4E"]["source"] == digest
        assert (extract.call_count, points.call_count) == (3, 2)


def test_persisted_forecast_survives_a_model_budget_change(published):
    layout, snapshot = published
    workspace = snapshot["workspace"]
    models = workspace["models"]
    workspace["models"] = []
    _publish(layout, snapshot)
    cache = _JsonCache()
    deps = live.LiveDeps(layout, clock=lambda: NOW, intrinsic_cache=cache)
    with (
        closing(live.SignalProjectionReader()) as reader,
        patch.object(live, "_extract_forecast", wraps=live._extract_forecast) as extract,
    ):
        excluded = live.build_live_universe(deps, LOCAL, reader)
        row = excluded["universe"][0]
        assert not row["completeness"]["forecast"]
        assert len(row["cp1"]["series"]["revenue"]) == 2
        assert "FY:2027-Q4E" not in excluded["_trace_meta"]["a"]["revenue"]
        saved = cache.payloads.copy()

        live.clear_intrinsic_cache()
        workspace["models"] = models
        _publish(layout, snapshot)
        included = live.build_live_universe(deps, LOCAL, reader)
        assert included["universe"][0]["completeness"]["forecast"]
        _assert_written_values(included["universe"][0], included["_trace_meta"]["a"])
        assert cache.payloads == saved
        assert (cache.reads, cache.writes, extract.call_count) == (4, 2, 1)


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("1e400", "inf"),
        ("-1e400", "-inf"),
        ("Infinity", "inf"),
        ("-Infinity", "-inf"),
        ("NaN", "nan"),
    ],
)
def test_persisted_forecast_preserves_nonfinite_trace_annotation(published, literal, expected):
    layout, snapshot = published
    workspace = snapshot["workspace"]
    href = workspace["runs"]["alpha"]["evidence"]["downloads"][0]["href"]
    artifact = layout.runs / href.removeprefix("../runs/")
    raw = artifact.read_bytes().replace(b'"written annotation"', literal.encode())
    artifact.write_bytes(raw)
    artifact.with_name("delivery.json").write_text(
        json.dumps({"files": {artifact.name: sha256(raw).hexdigest()}})
    )
    models = workspace["models"]
    workspace["models"] = []
    _publish(layout, snapshot)
    cache = _JsonCache()
    deps = live.LiveDeps(layout, clock=lambda: NOW, intrinsic_cache=cache)
    period = "FY:2027-Q4E"
    with closing(live.SignalProjectionReader()) as reader:
        excluded = live.build_live_universe(deps, LOCAL, reader)
        assert excluded["universe"][0]["completeness"]["forecast"] is False
        assert period not in excluded["_trace_meta"]["a"]["revenue"]

        live.clear_intrinsic_cache()
        workspace["models"] = models
        _publish(layout, snapshot)
        restored = live.build_live_universe(deps, LOCAL, reader)
        row = restored["universe"][0]
        assert row["completeness"]["forecast"] is True
        amount = row["cp1"]["series"]["revenue"][-1]["value"]
        assert isinstance(amount, Decimal) and str(amount) == PRECISE_AMOUNT
        annotation = restored["_trace_meta"]["a"]["revenue"][period]["value"]
        assert isinstance(annotation, float) and repr(annotation) == expected
        assert (cache.reads, cache.writes) == (4, 2)

        live.clear_intrinsic_cache()
        cold = live.build_live_universe(live.LiveDeps(layout, clock=lambda: NOW), LOCAL, reader)
    wire = _wire(cold)
    assert wire is not None and _wire(restored) == wire


@pytest.mark.parametrize(
    ("raw", "error"), [(b"{", json.JSONDecodeError), (b'{"written_forecast":null}', AttributeError)]
)
def test_malformed_forecast_error_is_deferred_until_eligible(published, raw, error):
    layout, snapshot = published
    workspace = snapshot["workspace"]
    run = workspace["runs"]["alpha"]
    relative = run["evidence"]["downloads"][0]["href"].removeprefix("../runs/")
    artifact = layout.runs / relative
    artifact.write_bytes(raw)
    artifact.with_name("delivery.json").write_text(
        json.dumps({"files": {artifact.name: sha256(raw).hexdigest()}})
    )
    models = workspace["models"]
    workspace["models"] = []
    _publish(layout, snapshot)
    deps = live.LiveDeps(layout, clock=lambda: NOW, intrinsic_cache=_JsonCache())
    with closing(live.SignalProjectionReader()) as reader:
        result = live.build_live_universe(deps, LOCAL, reader)
        assert not result["universe"][0]["completeness"]["forecast"]

        live.clear_intrinsic_cache()
        workspace["models"] = models
        _publish(layout, snapshot)
        with pytest.raises(error):
            live.build_live_universe(deps, LOCAL, reader)


def test_completeness_uses_visible_handoffs_after_withholding(published):
    layout, snapshot = published
    run = snapshot["workspace"]["runs"]["alpha"]
    run["modules"] = {"CP-2G": run["modules"]["CP-2G"]}
    run["forecastWithheld"] = "Forecast scale unavailable"
    _publish(layout, snapshot)
    cache = _JsonCache()
    deps = live.LiveDeps(layout, clock=lambda: NOW, intrinsic_cache=cache)
    with closing(live.SignalProjectionReader()) as reader:
        live.build_live_universe(deps, LOCAL, reader)
        live.clear_intrinsic_cache()
        row = live.build_live_universe(deps, LOCAL, reader)["universe"][0]
    assert row["_monitorSources"] == {"CP-2G": "alpha/CP-2G"}
    assert row["completeness"]["report"] is False
    assert row["completeness"]["creditAssessment"] is False
    for raw in cache.payloads.values():
        assert "completeness" not in json.loads(raw)["fields"]


def test_run_content_key_accepts_unhashable_handoff_sha(published):
    _, snapshot = published
    workspace = snapshot["workspace"]
    item = ("alpha", workspace["runs"]["alpha"], snapshot["catalogue"]["real"][0])
    workspace["outputs"]["alpha/CP-2"]["sha256"] = ["bad"]
    assert re.fullmatch(r"[0-9a-f]{64}", live._run_content_key(workspace, item, "a", ""))


def test_intrinsic_codec_rejects_datetime_instead_of_encoding_it_as_date():
    with pytest.raises(TypeError, match="datetime"):
        live._encode_intrinsic({"instant": NOW})


def test_intrinsic_codec_preserves_literal_float_tag():
    literal = {"$type": "float", "value": "not-a-float"}
    encoded = json.dumps(live._encode_intrinsic(literal), allow_nan=False)
    assert live._decode_intrinsic(json.loads(encoded)) == literal


def test_simultaneous_rebuilds_extract_once_and_return_independent_rows(published):
    layout, _ = published
    deps = live.LiveDeps(layout, clock=lambda: NOW)
    barrier = Barrier(4, timeout=5)

    def build(_):
        with closing(live.SignalProjectionReader()) as reader:
            barrier.wait()
            return live.build_live_universe(deps, LOCAL, reader)

    with (
        patch.object(live, "extract_run_intrinsic", wraps=live.extract_run_intrinsic) as extract,
        ThreadPoolExecutor(max_workers=4) as workers,
    ):
        first, *others = workers.map(build, range(4))
    assert extract.call_count == 2
    expected = _wire(first)
    first["universe"][0]["cp1"]["series"]["revenue"].clear()
    first["universe"][0]["covenants"]["tests"][0]["name"] = "changed"
    assert all(_wire(item) == expected for item in others)
    with closing(live.SignalProjectionReader()) as reader:
        assert _wire(live.build_live_universe(deps, LOCAL, reader)) == expected


@pytest.mark.parametrize("preview", [False, True])
def test_persistent_hook_is_disabled_for_preview_and_readonly(published, preview):
    layout, _ = published
    cache = _JsonCache()
    deps = live.LiveDeps(layout, clock=lambda: NOW, read_only=not preview, intrinsic_cache=cache)
    with closing(live.SignalProjectionReader()) as reader:
        live.build_live_universe(deps, PREVIEW if preview else LOCAL, reader)
        assert (cache.reads, cache.writes) == (0, 0)
        live.build_live_universe(live.LiveDeps(layout, intrinsic_cache=cache), LOCAL, reader)
        assert (cache.reads, cache.writes) == (0, 2)


@pytest.mark.parametrize(
    ("mode", "digest"),
    [
        ("preview", "a5c33b06b7b62a24011c1c9e0320db7e0d94646a50364dfc757baca9dd354f90"),
        ("model-excluded", "f1eb80a0f94688e66bee605dfd433bc8720aceaff6ea7816de0a43d16aaf71db"),
        ("withheld", "5be5ce713030a9f8968433faf999953011610c7a7d82df8fbd6fb5d7143ca051"),
    ],
)
def test_dynamic_modes_match_approved_base(published, mode, digest):
    layout, snapshot = published
    if mode == "model-excluded":
        snapshot["workspace"]["models"] = []
    if mode == "withheld":
        snapshot["workspace"]["runs"]["alpha"]["forecastWithheld"] = "Forecast scale unavailable"
    _publish(layout, snapshot)
    with closing(live.SignalProjectionReader()) as reader:
        principal = PREVIEW if mode == "preview" else LOCAL
        data = live.build_live_universe(live.LiveDeps(layout), principal, reader)
    encoded = _wire(data)
    assert encoded is not None and sha256(encoded).hexdigest() == digest


def test_snapshot_key_reads_publication_once_and_excludes_unfinished_portfolios(
    published, monkeypatch
):
    layout, snapshot = published
    layout.state.mkdir()
    runs.save(layout, runs.Record("beta", "credit_snapshot", "Beta", "queued", NOW.isoformat()))
    reads = Counter()
    for folder in ("alpha", "beta", "unpublished"):
        store = reference_portfolio.run_store(layout, folder)
        store.root.mkdir(parents=True)
        (store.root / "custom.json").write_text("{}")
    path, digest = _publish(layout, snapshot)
    regular_open = live.http_base.regular_open

    def count_opens(path, *args, **kwargs):
        reads[path] += 1
        return regular_open(path, *args, **kwargs)

    monkeypatch.setattr(live.http_base, "regular_open", count_opens)
    monkeypatch.setattr(live.admission, "regular_open", count_opens)
    with closing(live.SignalProjectionReader()) as reader:
        key = live.build_snapshot_key(live.LiveDeps(layout, clock=lambda: NOW), LOCAL, reader)
    assert reads[path] == 1
    assert key.library_revision == digest
    assert key.run_portfolio_revisions == (("alpha", sha256(b"{}").hexdigest()),)


@pytest.mark.parametrize(
    "module_name",
    [
        "react_frontend.coverage_engine.risk_extractors",
        "deploy_workflow.recommendation",
        "react_frontend.coverage_engine.live_market",
        "react_frontend.coverage_engine.query_engine",
        "react_frontend.coverage_engine.analytics",
        "deploy_workflow.owners.cp2h",
        "deploy_vii.period_order",
        "deploy_workflow.credit_os.source",
        "deploy_workflow.credit_os_catalogue",
        "react_frontend.artifacts",
    ],
)
def test_extractor_version_tracks_module_sources(tmp_path, monkeypatch, module_name):
    baseline = live.extractor_version()
    assert re.fullmatch(r"v1:[0-9a-f]{16}", baseline) and live.extractor_version() == baseline
    module = import_module(module_name)
    source = tmp_path / "changed.py"
    source.write_bytes(Path(module.__file__).read_bytes() + b"\n# Source change\n")
    monkeypatch.setattr(module, "__file__", str(source))
    assert live.extractor_version() == baseline
    live.extractor_version.cache_clear()
    try:
        assert live.extractor_version() != baseline
    finally:
        live.extractor_version.cache_clear()


def test_rating_source_change_invalidates_persisted_intrinsic(published, tmp_path, monkeypatch):
    layout, snapshot = published
    label = "Baa2 (confirmed)"
    snapshot["catalogue"]["real"][0]["ratings"] = [
        {"agency": "Moody's", "scope": "issuer", "label": label}
    ]
    _publish(layout, snapshot)
    cache = _JsonCache()
    deps = live.LiveDeps(layout, clock=lambda: NOW, intrinsic_cache=cache)
    try:
        with closing(live.SignalProjectionReader()) as reader:
            first = live.build_live_universe(deps, LOCAL, reader)
            assert first["universe"][0]["composite"] == "NR"

            source = tmp_path / "cp2h.py"
            source.write_bytes(
                Path(cp2h.__file__).read_bytes()
                + f'\nCOMBINED_SCALE["Moody\'s"][{label!r}] = 9\n'.encode()
            )
            monkeypatch.setattr(cp2h, "__file__", str(source))
            monkeypatch.setitem(cp2h.COMBINED_SCALE["Moody's"], label, 9)
            live.extractor_version.cache_clear()
            live.clear_intrinsic_cache()

            updated = live.build_live_universe(deps, LOCAL, reader)
            assert updated["universe"][0]["composite"] == "BBB"
            assert (cache.reads, cache.writes) == (4, 4)
    finally:
        live.extractor_version.cache_clear()


def test_extractor_version_is_independent_of_import_state():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from importlib import import_module
from react_frontend.coverage_engine import live_builder as live

shim = "deploy_workflow.trailing_period"
names = (shim, "deploy_vii.register_view", "react_frontend.preview")
sys.modules.pop(shim, None)
assert all(name not in sys.modules for name in names)
baseline = live.extractor_version()
assert import_module(shim).__name__ == "deploy_vii.trailing_period"
for name in names[1:]:
    import_module(name)
live.extractor_version.cache_clear()
assert live.extractor_version() == baseline
""",
        ],
        check=True,
        timeout=30,
    )


def _publish_sqlite(layout: Layout, snapshot: dict) -> Path:
    directory = layout.engine / "library"
    writes = []
    for entry in snapshot["catalogue"]["real"]:
        folder = entry["id"]
        run = snapshot["workspace"]["runs"][folder]
        outputs = {
            oid: val
            for oid, val in snapshot["workspace"]["outputs"].items()
            if val["run"] == folder
        }
        hashes = {out["sha256"] for out in outputs.values()}
        handoffs = {
            sha: val for sha, val in snapshot["workspace"]["handoffs"].items() if sha in hashes
        }
        row: library_store.RunRow = {
            "folder": folder,
            "run_key": folder,
            "issuer_key": run["issuerKey"],
            "issuer_name": entry["name"],
            "as_of": entry["date"],
            "pathway": run.get("pathway"),
            "publication_verified": int(bool(run.get("publicationVerified"))),
            "latest": 1,
            "delivery_sha256": "1" * 64,
            "workflow_sha256": "2" * 64,
            "completion_sha256": "3" * 64,
            "run_fingerprint_sha256": "4" * 64,
            "catalogue_json": json.dumps(entry),
            "run_summary_json": json.dumps(
                {k: v for k, v in run.items() if k not in {"modules", "evidence"}}
            ),
            "not_assessable_json": "[]",
            "delivered_with_gaps_json": "[]",
            "updated_at": NOW.isoformat(),
        }
        payload = {
            "run": run,
            "outputs": outputs,
            "handoffs": handoffs,
            "inputs": {},
            "chips": {},
            "catalogue": entry,
        }
        writes.append(library_store.RunWrite(row, payload))
    with closing(library_store.open_db(directory, create=True)) as db:
        library_store.rebuild_atomic(
            db,
            runs=writes,
            meta_updates={
                "models_json": json.dumps(snapshot["workspace"]["models"]),
                "catalogue_order_json": json.dumps(
                    [entry["id"] for entry in snapshot["catalogue"]["real"]]
                ),
            },
        )
    (directory / "data.js").unlink()
    return directory


def test_sqlite_load_populates_and_hits_intrinsic_cache(published, monkeypatch):
    layout, snapshot = published
    _publish_sqlite(layout, snapshot)
    cache = _JsonCache()
    deps = live.LiveDeps(layout, clock=lambda: NOW, intrinsic_cache=cache)
    with closing(live.SignalProjectionReader()) as reader:
        cold = live.build_live_universe(deps, LOCAL, reader)
        assert (cache.reads, cache.writes) == (2, 2)

        def fail_sqlite_read(*_args, **_kwargs):
            pytest.fail("warm intrinsic_cache fell back to SQLite run_cache deserialization")

        with monkeypatch.context() as patch:
            patch.setattr(library_store, "get_cached", fail_sqlite_read)
            patch.setattr(live, "extract_run_intrinsic", fail_sqlite_read)
            warm = live.build_live_universe(deps, LOCAL, reader)
        assert warm == cold
        assert (cache.reads, cache.writes) == (4, 2)

        # A fresh in-memory cache reads from SQLite run_cache once, then warms intrinsic_cache.
        fresh_cache = _JsonCache()
        fresh_deps = live.LiveDeps(layout, clock=lambda: NOW, intrinsic_cache=fresh_cache)
        with monkeypatch.context() as patch:
            patch.setattr(live, "extract_run_intrinsic", fail_sqlite_read)
            restarted = live.build_live_universe(fresh_deps, LOCAL, reader)
            assert (fresh_cache.reads, fresh_cache.writes) == (2, 2)
            patch.setattr(library_store, "get_cached", fail_sqlite_read)
            assert live.build_live_universe(fresh_deps, LOCAL, reader) == restarted
        assert (fresh_cache.reads, fresh_cache.writes) == (4, 2)

        ro_cache = _JsonCache()
        ro_deps = live.LiveDeps(layout, clock=lambda: NOW, read_only=True, intrinsic_cache=ro_cache)
        live.build_live_universe(ro_deps, LOCAL, reader)
        live.build_live_universe(deps, PREVIEW, reader)
        assert (ro_cache.reads, ro_cache.writes) == (0, 0)
        assert (cache.reads, cache.writes) == (4, 2)
