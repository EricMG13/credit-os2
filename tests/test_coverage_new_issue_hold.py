"""Coverage withholds scores and calls for new-issue runs (owner ruling D1687)."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
import test_primary_deal_release_hold as deals
from test_coverage_intrinsic_cache import (
    LOCAL,
    _JsonCache,
    _publish_sqlite,
    published,  # noqa: F401  (fixture)
)
from test_live_builder import (
    StandingCase,
    _standing_desk,
    standing_case,  # noqa: F401  (fixture)
)

from deploy_workflow import analysis_projection, update_library
from deploy_workflow.credit_os import library_store
from react_frontend import coverage, iq_tools
from react_frontend.coverage_engine import live_builder as live

NOW = datetime.fromisoformat("2026-12-05T13:20:00+01:00")
HOLD = "Deal fields for new-issue runs are not released yet."
CASE_KINDS = ("synthetic", "public", "private")
REFERENCE = {"kind": "standing", "key": "clo"}
SCORED = ("creditScore", "valuationScore", "rawCellRecommendation", "finalRecommendation")


@pytest.fixture(autouse=True)
def fresh_cache() -> Any:
    live.clear_intrinsic_cache()
    yield
    live.clear_intrinsic_cache()


@pytest.mark.parametrize("case_kind", [*CASE_KINDS, None])
@pytest.mark.parametrize("released", [False, True])
def test_predicate_holds_primary_unless_a_synthetic_case_is_released(
    monkeypatch: pytest.MonkeyPatch, case_kind: str | None, released: bool
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
    expected = None if released and case_kind == "synthetic" else HOLD
    assert analysis_projection.new_issue_hold("primary", case_kind) == expected


@pytest.mark.parametrize("run_type", ["secondary", "earnings", "research"])
def test_other_run_types_are_unchanged(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch, run_type: str  # noqa: F811
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    baseline = _issuer(standing_case)
    _released(baseline)
    _mark(standing_case[0], run_type=run_type, case_kind="public")
    assert _issuer(standing_case) == baseline
    assert all(p["status"] == "proposed" for p in _proposals(standing_case))


def test_unverifiable_context_is_held(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], contextUnverified=True)
    _held(_issuer(standing_case), analysis_projection.UNVERIFIED_DEAL)
    _no_proposal(_proposals(standing_case), analysis_projection.UNVERIFIED_DEAL)


def test_warm_cache_follows_the_release_flag(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    _mark(standing_case[0], run_type="primary", case_kind="synthetic")
    cache = _JsonCache()
    for released, check in ((True, _released), (False, _held), (True, _released), (False, _held)):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
        check(_issuer(standing_case, cache))


def test_sqlite_warm_cache_follows_the_release_flag(
    published: Any, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    layout, snapshot = published
    snapshot["workspace"]["runs"]["alpha"].update(run_type="primary", case_kind="synthetic")
    _publish_sqlite(layout, snapshot)
    cache = _JsonCache()
    clock = datetime(2026, 12, 5, 12, tzinfo=UTC)
    deps = live.LiveDeps(layout, clock=lambda: clock, intrinsic_cache=cache)
    for released in (True, False, True, False):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
        with closing(live.SignalProjectionReader()) as reader:
            alpha = live.build_live_universe(deps, LOCAL, reader)["universe"][0]
        if released:
            assert alpha["creditScore"] is not None
            assert alpha["factors"] and alpha["assessments"]
            assert alpha.get("dealHold") is None
        else:
            assert alpha["creditScore"] is None and alpha["factors"] == {}
            assert alpha["assessments"] == {} and alpha["dealHold"] == HOLD


PUBLISHED = {
    "E": "primary",
    "PUB": "primary",
    "SEC": "secondary",
    "RES": "research",
    "EARN": "earnings",
}


@pytest.fixture(scope="module")
def deal_layouts(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return deals.packages(tmp_path_factory.mktemp("coverage-hold"), tuple(PUBLISHED))


def _stored_runs(layout: Any, folder: str) -> list[dict[str, Any]]:
    """The run as the SQLite summary, the SQLite payload and the legacy data.js each carry it."""
    with closing(library_store.open_db(layout.engine / "library")) as db:
        row = library_store.get_run_row(db, folder)
        payload = library_store.get_run_payload(db, folder)
    assert row is not None and payload is not None
    legacy = (layout.engine / "library" / "data.js").read_text(encoding="utf-8")
    data = json.loads(legacy.removeprefix("window.CREDIT_OS_DATA=").rstrip().removesuffix(";"))
    (key,) = [k for k, run in data["workspace"]["runs"].items() if run["folder"] == folder]
    return [json.loads(row["run_summary_json"]), payload["run"], data["workspace"]["runs"][key]]


@pytest.mark.parametrize("case", list(PUBLISHED))
def test_publication_records_the_verified_run_type(case: str, deal_layouts: dict[str, Any]) -> None:
    layout = deal_layouts[case]
    context = deals._sealed_inputs(layout.runs / case.lower()).context.run
    assert context.run_type == PUBLISHED[case]
    for run in _stored_runs(layout, case.lower()):
        assert (run["run_type"], run["case_kind"]) == (context.run_type, context.case_kind)
        assert "contextUnverified" not in run


@pytest.mark.parametrize(
    ("case", "released", "held"),
    [("E", False, True), ("E", True, False), ("PUB", True, True), ("SEC", False, False)],
)
def test_published_run_is_held_in_coverage(
    case: str,
    released: bool,
    held: bool,
    deal_layouts: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
    deps = live.LiveDeps(deal_layouts[case], clock=lambda: NOW, read_only=True)
    with closing(live.SignalProjectionReader()) as reader:
        rows = live.build_live_universe(deps, LOCAL, reader)["universe"]
    (row,) = [r for r in rows if r["runFolder"] == case.lower()]
    assert row.get("dealHold") == (HOLD if held else None)
    if held:
        assert row["creditScore"] is None and row["factors"] == {} and row["assessments"] == {}
    else:
        assert row["factors"] and row["assessments"]


def _copy_layout(deal_layouts: dict[str, Any], case: str, tmp_path: Any) -> Any:
    return deals._copy(deal_layouts[case], tmp_path)


def _basis(layout: Any, case: str) -> list[dict[str, Any]]:
    return [
        {k: run.get(k) for k in update_library.RUN_BASIS}
        for run in _stored_runs(layout, case.lower())
    ]


PRIMARY = {"run_type": "primary", "case_kind": "synthetic", "contextUnverified": None}


def _no_receipt(real: Any) -> Any:
    def read(root: Any, relative: str, *rest: Any) -> Any:
        if relative.endswith("delivery.json"):
            raise OSError("receipt unreadable")
        return real(root, relative, *rest)

    return read


def test_basis_is_recorded_when_the_receipt_cannot_be_verified(
    deal_layouts: dict[str, Any], tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)
    monkeypatch.setattr(update_library, "read_pinned", _no_receipt(update_library.read_pinned))
    update_library.update_library(layout.engine, rebuild=True, write_legacy_data_js=True)
    assert _basis(layout, "E") == [PRIMARY] * 3


def test_basis_is_recorded_when_the_analysis_projection_fails(
    deal_layouts: dict[str, Any], tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("analysis inputs changed")

    monkeypatch.setattr(update_library.credit_snapshot, "delivery_analysis", refuse)
    update_library.update_library(layout.engine, rebuild=True, write_legacy_data_js=True)
    assert _basis(layout, "E") == [PRIMARY] * 3


def test_unreadable_context_is_published_as_unverified_and_held(
    deal_layouts: dict[str, Any], tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("context unreadable")

    monkeypatch.setattr(update_library.credit_snapshot, "_context", refuse)
    update_library.update_library(layout.engine, rebuild=True, write_legacy_data_js=True)
    unverified = {"run_type": None, "case_kind": None, "contextUnverified": True}
    assert _basis(layout, "E") == [unverified] * 3
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    deps = live.LiveDeps(layout, clock=lambda: NOW, read_only=True)
    with closing(live.SignalProjectionReader()) as reader:
        rows = live.build_live_universe(deps, LOCAL, reader)["universe"]
    (row,) = [r for r in rows if r["runFolder"] == "e"]
    assert row["dealHold"] == analysis_projection.UNVERIFIED_DEAL and row["factors"] == {}


def test_incremental_republish_keeps_the_hold(
    deal_layouts: dict[str, Any], tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)
    update_library.update_library(layout.engine, write_legacy_data_js=True)
    assert _basis(layout, "E") == [PRIMARY] * 3

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("analysis inputs changed")

    monkeypatch.setattr(update_library.credit_snapshot, "delivery_analysis", refuse)
    update_library.update_library(layout.engine, write_legacy_data_js=True)
    assert _basis(layout, "E") == [PRIMARY] * 3


def _facts(layout: Any, folder: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    with closing(library_store.open_db(layout.engine / "library")) as db:
        row = library_store.get_run_row(db, folder)
        payload = library_store.get_run_payload(db, folder)
    assert row is not None and payload is not None
    return iq_tools._extract_run_facts(row, payload)


def _levels(facts: list[tuple[dict[str, Any], dict[str, Any]]]) -> list[dict[str, Any]]:
    return [fact for field, fact in facts if field["module"] == "CP-2" and fact.get("typed")]


@pytest.mark.parametrize("released", [True, False])
def test_iq_facts_withhold_scorecard_levels_of_a_held_run(
    released: bool, deal_layouts: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
    levels = _levels(_facts(deal_layouts["E"], "e"))
    assert levels, "the fixture must carry CP-2 levels"
    if released:
        assert all(fact["at"] is not None and not fact["gap"] for fact in levels)
    else:
        assert all(fact["at"] is None and fact["gap"] for fact in levels)
        assert {fact["reason"] for fact in levels} == {HOLD}
        assert all(HOLD in fact["text"] for fact in levels)


@pytest.mark.parametrize("released", [True, False])
def test_coverage_reply_withholds_scorecard_levels_of_a_held_run(
    released: bool, deal_layouts: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
    reply = coverage.coverage_for_layout(deal_layouts["E"])
    assert reply is not None
    fields = {field["id"]: field for field in reply["fields"]}
    levels = [
        fact
        for fact in reply["facts"]
        if fields[fact["field"]]["module"] == "CP-2" and fact.get("typed")
    ]
    assert levels, "the fixture must carry CP-2 levels"
    assert all((fact["at"] is None and fact["gap"]) is not released for fact in levels)
