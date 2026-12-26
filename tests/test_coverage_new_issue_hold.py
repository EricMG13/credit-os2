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

from deploy_workflow import analysis_projection
from deploy_workflow.credit_os import library_store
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


@pytest.mark.parametrize("run_type", ["secondary", "earnings", "research", None])
@pytest.mark.parametrize("case_kind", [*CASE_KINDS, None])
def test_predicate_never_holds_another_run_type(
    monkeypatch: pytest.MonkeyPatch, run_type: str | None, case_kind: str | None
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    assert analysis_projection.new_issue_hold(run_type, case_kind) is None


def test_unverified_context_holds_with_the_library_sentence() -> None:
    assert analysis_projection.published_run_hold({"contextUnverified": True}) == (
        analysis_projection.UNVERIFIED_DEAL
    )
    assert analysis_projection.published_run_hold({}) is None


def _mark(layout: Any, **fields: Any) -> None:
    path = layout.engine / "library" / "data.js"
    prefix = "window.CREDIT_OS_DATA="
    data = json.loads(path.read_text(encoding="utf-8")[len(prefix) :].rstrip().removesuffix(";"))
    data["workspace"]["runs"]["latest"].update(fields)
    path.write_bytes((prefix + json.dumps(data) + ";\n").encode())


def _issuer(case: StandingCase, cache: _JsonCache | None = None) -> dict[str, Any]:
    layout = case[0]
    desk = _standing_desk(layout)
    deps = live.LiveDeps(
        layout, desk, signal_root=layout.root, clock=lambda: NOW, intrinsic_cache=cache
    )
    svc, reader = live.make_coverage_service(deps)
    with closing(desk), closing(reader):
        reply = svc.issuer(LOCAL, "acme", rec_ref=REFERENCE)
    assert reply is not None
    return dict(reply["data"])


def _released(row: dict[str, Any]) -> None:
    assert row["status"] == "proposed" and row["finalRecommendation"] == "Modest OW"
    assert row["creditScore"] == 2 and row["factors"] and row["assessments"]
    assert row.get("dealHold") is None


def _held(row: dict[str, Any]) -> None:
    assert row["creditScore"] is None
    assert row["factors"] == {} and row["assessments"] == {}
    assert [row[name] for name in SCORED] == [None] * len(SCORED)
    assert row["status"] == "blank"
    assert row["statusReason"] == HOLD and row["dealHold"] == HOLD


@pytest.mark.parametrize("case_kind", CASE_KINDS)
def test_primary_run_is_held_with_the_release_off(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch, case_kind: str  # noqa: F811
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    _mark(standing_case[0], run_type="primary", case_kind=case_kind)
    _held(_issuer(standing_case))


def test_released_synthetic_primary_matches_a_secondary_run(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], run_type="primary", case_kind="synthetic")
    primary = _issuer(standing_case)
    _released(primary)
    _mark(standing_case[0], run_type="secondary", case_kind="synthetic")
    assert _issuer(standing_case) == primary


@pytest.mark.parametrize("case_kind", ["public", "private"])
def test_release_never_reaches_a_public_or_private_primary(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch, case_kind: str  # noqa: F811
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], run_type="primary", case_kind=case_kind)
    _held(_issuer(standing_case))


@pytest.mark.parametrize("run_type", ["secondary", "earnings", "research", None])
def test_other_run_types_are_unchanged(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch, run_type: str | None  # noqa: F811
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    fields = {} if run_type is None else {"run_type": run_type, "case_kind": "public"}
    _mark(standing_case[0], **fields)
    _released(_issuer(standing_case))


def test_unverifiable_context_is_held(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], contextUnverified=True)
    row = _issuer(standing_case)
    assert row["creditScore"] is None and row["factors"] == {}
    assert row["dealHold"] == row["statusReason"] == analysis_projection.UNVERIFIED_DEAL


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
