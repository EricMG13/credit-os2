"""Coverage withholds scores and calls for new-issue runs (owner ruling D1687)."""

import hashlib
import json
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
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

from deploy_workflow import analysis_projection, credit_snapshot, library_index, update_library
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq.chat import Pin
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.iq.runner import ToolContext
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


def test_pre_migration_record_preserves_stored_deal_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    assert analysis_projection.published_run_hold({"deal_hold": HOLD}) == HOLD
    assert analysis_projection.published_run_hold({"analysis": {"deal_hold": HOLD}}) == HOLD
    assert analysis_projection.published_run_hold({"deal_hold": "   "}) is None
    nested = {"deal_hold": "   ", "analysis": {"deal_hold": HOLD}}
    assert analysis_projection.published_run_hold(nested) == HOLD

    for legacy in (
        {"case_kind": "public", "deal_hold": HOLD},
        {"case_kind": "synthetic", "analysis": {"deal_hold": HOLD}},
        {"run_type": "", "deal_hold": HOLD},
        {"run_type": "   ", "analysis": {"deal_hold": HOLD}},
        {"run_type": None, "case_kind": "synthetic", "deal_hold": HOLD},
        {"run_type": 1, "analysis": {"deal_hold": HOLD}},
    ):
        assert analysis_projection.published_run_hold(legacy) == HOLD
    secondary = {"run_type": "secondary", "case_kind": "real", "deal_hold": HOLD}
    assert analysis_projection.published_run_hold(secondary) is None

    migrated = {"run_type": "primary", "case_kind": "synthetic", "deal_hold": HOLD}
    assert analysis_projection.published_run_hold(migrated) is None
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    assert analysis_projection.published_run_hold(migrated) == HOLD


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


@pytest.mark.parametrize("metadata", [{}, {"case_kind": "synthetic"}])
def test_pre_migration_held_run_stays_held_in_coverage(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    metadata: dict[str, str],
) -> None:
    case: StandingCase = request.getfixturevalue("standing_case")
    _mark(case[0], deal_hold=HOLD, **metadata)
    cache = _JsonCache()
    for released in (False, True):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
        _held(_issuer(case, cache))


@pytest.mark.parametrize("case_kind", CASE_KINDS)
def test_primary_run_is_held_with_the_release_off(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    case_kind: str,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    _mark(standing_case[0], run_type="primary", case_kind=case_kind)
    _held(_issuer(standing_case))


def test_released_synthetic_primary_matches_a_secondary_run(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], run_type="primary", case_kind="synthetic")
    primary = _issuer(standing_case)
    _released(primary)
    _mark(standing_case[0], run_type="secondary", case_kind="synthetic")
    assert _issuer(standing_case) == primary


@pytest.mark.parametrize("case_kind", ["public", "private"])
def test_release_never_reaches_a_public_or_private_primary(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    case_kind: str,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], run_type="primary", case_kind=case_kind)
    _held(_issuer(standing_case))


@pytest.mark.parametrize("run_type", ["secondary", "earnings", "research", None])
def test_other_run_types_are_unchanged(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    run_type: str | None,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    fields = {} if run_type is None else {"run_type": run_type, "case_kind": "public"}
    _mark(standing_case[0], **fields)
    _released(_issuer(standing_case))


@pytest.mark.parametrize("run_type", ["secondary", "earnings", "research"])
def test_other_run_types_match_an_unmarked_run(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    run_type: str,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", False)
    baseline = _issuer(standing_case)
    _mark(standing_case[0], run_type=run_type, case_kind="public")
    live.clear_intrinsic_cache()
    assert _issuer(standing_case) == baseline


def test_unverifiable_context_withholds_every_score(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], contextUnverified=True)
    row = _issuer(standing_case)
    assert row["assessments"] == {} and row["status"] == "blank"
    assert [row[name] for name in SCORED] == [None] * len(SCORED)


def test_unverifiable_context_is_held(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    _mark(standing_case[0], contextUnverified=True)
    row = _issuer(standing_case)
    assert row["creditScore"] is None and row["factors"] == {}
    assert row["dealHold"] == row["statusReason"] == analysis_projection.UNVERIFIED_DEAL


def test_warm_cache_follows_the_release_flag(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mark(standing_case[0], run_type="primary", case_kind="synthetic")
    cache = _JsonCache()
    for released, check in ((True, _released), (False, _held), (True, _released), (False, _held)):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
        check(_issuer(standing_case, cache))


def test_sqlite_warm_cache_follows_the_release_flag(
    published: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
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
        assert any(fact["at"] is not None and not fact["gap"] for fact in levels)
        assert all(fact.get("reason") != HOLD for fact in levels)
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
    if released:
        assert any(fact["at"] is not None and not fact["gap"] for fact in levels)
        assert all(fact.get("reason") != HOLD for fact in levels)
    else:
        assert all(fact["at"] is None and fact["gap"] for fact in levels)
        assert {fact["reason"] for fact in levels} == {HOLD}


_RUN = {
    "run_id": "r-1",
    "issuer_id": "acme",
    "issuer_name": "Acme",
    "as_of": "2026-06-30",
    "pathway": "credit_snapshot",
}
UNVERIFIED = {"contextUnverified": True}


def _earlier_run(folder: Path, *, context: bool, pin: str) -> Path:
    sources = {"context": {"sha256": "0" * 64}} if context else {}
    raw = json.dumps({"run": _RUN, "sources": sources}).encode()
    (folder / "workflow.json").write_bytes(raw)
    completion: dict[str, Any] = {"kind": library_index.REPORT_KIND}
    if pin != "none":
        completion["workflow_sha256"] = hashlib.sha256(
            raw if pin == "match" else b"another"
        ).hexdigest()
    body = json.dumps(completion).encode()
    (folder / f"completed-{hashlib.sha256(body).hexdigest()}.json").write_bytes(body)
    return folder


@pytest.mark.parametrize(
    ("context", "pin", "expected"),
    [
        (False, "none", {}),
        (True, "none", UNVERIFIED),
        (False, "match", {}),
        (True, "match", UNVERIFIED),
        (False, "other", UNVERIFIED),
    ],
)
def test_run_basis_of_an_earlier_run(
    tmp_path: Path, context: bool, pin: str, expected: dict[str, object]
) -> None:
    folder = _earlier_run(tmp_path, context=context, pin=pin)
    assert credit_snapshot.run_basis(folder) == expected


def test_a_transient_basis_failure_is_read_again(
    deal_layouts: dict[str, Any], tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("context unreadable")

    with monkeypatch.context() as patched:
        patched.setattr(update_library.credit_snapshot, "_context", refuse)
        update_library.update_library(layout.engine, rebuild=True, write_legacy_data_js=True)
    unverified = {"run_type": None, "case_kind": None, "contextUnverified": True}
    assert _basis(layout, "E") == [unverified] * 3
    update_library.update_library(layout.engine, write_legacy_data_js=True)
    assert _basis(layout, "E") == [PRIMARY] * 3


@pytest.mark.parametrize("released", [True, False])
@pytest.mark.parametrize("figures", [True, False])
def test_iq_run_facts_state_the_hold(
    released: bool,
    figures: bool,
    deal_layouts: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layout = deal_layouts["E"]
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
    ref = RunRef("e", None, None, None, None, "0" * 64, "synthetic", "public")

    def pinned(_layout: Any, _args: Any, _ctx: Any, reader: Any) -> Any:
        with closing(library_store.open_db(layout.engine / "library")) as db:
            return reader(db, ref, None)

    monkeypatch.setattr(iq_tools, "_with_pinned_run", pinned)
    ctx: Any = None
    body = json.loads(iq_tools._run_facts_tool(layout, {}, ctx, figures=figures).text)
    assert body["folder"] == "e"
    assert body.get("dealHold") == (None if released else HOLD)
    if figures:
        cp2_figures = [item for item in body["figures"] if item["module"] == "CP-2"]
        assert cp2_figures, "the fixture must carry CP-2 figures"
        if released:
            assert any(item["text"] == "3" for item in cp2_figures)
        else:
            assert all(item["text"] == f"Not supplied: {HOLD}" for item in cp2_figures)


def _check_none_ref(row: dict[str, Any], released: bool) -> None:
    assert "finalRecommendation" not in row
    if released:
        assert row["creditScore"] == 2 and row["factors"] and row["assessments"]
        assert row.get("dealHold") is None
    else:
        assert row["creditScore"] is None and row["factors"] == {}
        assert row["assessments"] == {} and row["dealHold"] == HOLD


def _check_multi_portfolio_recs(universe: list[dict[str, Any]], released: bool) -> None:
    (raw_acme,) = [r for r in universe if r["key"] == "acme"]
    recs = raw_acme["recommendations"]
    assert set(recs) == {("standing", "", "clo"), ("standing", "", "lvln")}
    for rec in recs.values():
        if released:
            assert rec["status"] == "proposed" and rec["finalRecommendation"] == "Modest OW"
            assert rec["creditScore"] == 2
        else:
            assert rec["status"] == "blank" and rec["statusReason"] == HOLD
            assert rec["chosenInstrumentId"] is None and rec["chosenInstrumentName"] is None
            assert [rec[name] for name in SCORED] == [None] * len(SCORED)


def test_warm_service_follows_the_release_flag(
    standing_case: StandingCase,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layout, store, portfolio = standing_case
    _mark(layout, run_type="primary", case_kind="synthetic")
    second_ref = {"kind": "standing", "key": "lvln"}
    store.save(replace(portfolio, key="lvln", name="Loan index fund (LVLN)", kind="loan_index"))
    desk = _standing_desk(layout)
    deps = live.LiveDeps(layout, desk, signal_root=layout.root, clock=lambda: NOW)
    svc, reader = live.make_coverage_service(deps)
    revisions: dict[bool, str] = {}
    steps = ((True, _released), (False, _held), (True, _released), (False, _held))
    with closing(desk), closing(reader):
        for released, check in steps:
            monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", released)
            reply = svc.issuer(LOCAL, "acme", rec_ref=REFERENCE)
            assert reply is not None
            rev = reply["snapshotRevision"]
            assert revisions.setdefault(released, rev) == rev
            check(dict(reply["data"]))
            second = svc.issuer(LOCAL, "acme", rec_ref=second_ref)
            assert second is not None and second["snapshotRevision"] == rev
            check(dict(second["data"]))
            none_reply = svc.issuer(LOCAL, "acme", rec_ref={"kind": "none"})
            assert none_reply is not None and none_reply["snapshotRevision"] == rev
            _check_none_ref(dict(none_reply["data"]), released)
            inst = svc.query(LOCAL, {"mode": "instruments", "recommendationReference": REFERENCE})
            assert inst["snapshotRevision"] == rev
            acme_legs = [r for r in inst["data"]["rows"] if r.get("issuerKey") == "acme"]
            assert acme_legs
            for leg in acme_legs:
                check(dict(leg))
            universe = live.build_live_universe(deps, LOCAL, reader)["universe"]
            _check_multi_portfolio_recs(universe, released)
    assert revisions[True] != revisions[False]


def _write_earlier_run(folder: Path, workflow: dict[str, Any], pin: str) -> Path:
    raw = json.dumps(workflow).encode()
    (folder / "workflow.json").write_bytes(raw)
    completion: dict[str, Any] = {"kind": library_index.REPORT_KIND}
    if pin != "none":
        completion["workflow_sha256"] = hashlib.sha256(
            raw if pin == "match" else b"another"
        ).hexdigest()
    body = json.dumps(completion).encode()
    (folder / f"completed-{hashlib.sha256(body).hexdigest()}.json").write_bytes(body)
    return folder


@pytest.mark.parametrize(
    ("sources", "pin", "expected"),
    [
        ("bad", "none", UNVERIFIED),
        ("bad", "match", UNVERIFIED),
        ([], "none", UNVERIFIED),
        ([], "match", UNVERIFIED),
        (None, "none", {}),
    ],
)
def test_run_basis_refuses_malformed_sources(
    tmp_path: Path, sources: Any, pin: str, expected: dict[str, object]
) -> None:
    folder = _write_earlier_run(tmp_path, {"run": _RUN, "sources": sources}, pin)
    assert credit_snapshot.run_basis(folder) == expected


def test_run_basis_refuses_malformed_run_identity(tmp_path: Path) -> None:
    folder = _write_earlier_run(tmp_path, {"run": {"issuer_id": "acme"}, "sources": {}}, "none")
    assert credit_snapshot.run_basis(folder) == UNVERIFIED


def _pin_ctx(layout: Any, folder: str) -> ToolContext:
    with closing(library_store.open_db(layout.engine / "library")) as db:
        row = library_store.get_run_row(db, folder)
    assert row is not None
    pin = Pin(key=folder, run=folder, digest=str(row["delivery_sha256"]), label="public")
    return ToolContext(account_id=1, session_id="s1", label="public", pinned=(pin,))


@pytest.mark.parametrize("figures", [True, False])
def test_iq_run_facts_tool_states_unverified_hold(
    figures: bool,
    deal_layouts: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("context unreadable")

    monkeypatch.setattr(update_library.credit_snapshot, "_context", refuse)
    update_library.update_library(layout.engine, rebuild=True, write_legacy_data_js=False)
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    ctx = _pin_ctx(layout, "e")
    reply = iq_tools._run_facts_tool(layout, {"folder": "e"}, ctx, figures=figures)
    body = json.loads(reply.text)
    assert body["folder"] == "e"
    assert body["dealHold"] == analysis_projection.UNVERIFIED_DEAL


@pytest.mark.parametrize("bad_payload", [{}, {"run": "bad"}])
@pytest.mark.parametrize("figures", [True, False])
def test_iq_run_facts_tool_refuses_malformed_run_payload(
    bad_payload: dict[str, Any],
    figures: bool,
    deal_layouts: dict[str, Any],
    tmp_path: Path,
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)
    ctx = _pin_ctx(layout, "e")
    with closing(library_store.open_db(layout.engine / "library")) as db:
        db.execute(
            "UPDATE run_payloads SET payload_zlib=? WHERE folder=?",
            (library_store._pack(bad_payload), "e"),
        )
        db.commit()
    reply = iq_tools._run_facts_tool(layout, {"folder": "e"}, ctx, figures=figures)
    assert reply.text == iq_tools._LIBRARY_UNAVAILABLE


def test_cp2_output_facts_withhold_charts_and_keep_written_name() -> None:
    output = {
        "id": "CP-2.md",
        "sha256": "0" * 64,
        "charts": [{"title": "Leverage", "table": 10, "columns": [1], "kind": "bar"}],
    }
    sections = [
        {"level": 2, "heading": "Findings", "line": 1, "blocks": []},
        {
            "level": 3,
            "heading": "Chart table",
            "line": 9,
            "blocks": [
                {
                    "type": "table",
                    "line": 10,
                    "headers": ["Period", "Value", "Unit", "Basis"],
                    "rows": [{"line": 12, "cells": ["FY2025", "4.0", "x", "Accounts"]}],
                }
            ],
        },
        {
            "level": 3,
            "heading": "Coverage data",
            "line": 19,
            "blocks": [
                {
                    "type": "table",
                    "line": 20,
                    "headers": ["Field", "Period", "Value", "Unit", "Basis"],
                    "rows": [{"line": 22, "cells": ["Scale", "FY2025", "3", "level", "Accounts"]}],
                }
            ],
        },
    ]
    released = coverage._output_facts("CP-2", output, sections, hold=None)
    assert [fa["text"] for f, fa in released if f["group"] == "Leverage"] == ["4.0"]
    (released_level,) = [fa for _, fa in released if fa.get("typed")]
    assert released_level["written"] == "Scale" and released_level["text"] == "3"
    assert released_level["at"] == 3.0 and released_level["gap"] is False

    held = coverage._output_facts("CP-2", output, sections, hold=HOLD)
    assert [fa for f, fa in held if f["group"] == "Leverage"] == []
    (held_level,) = [fa for _, fa in held if fa.get("typed")]
    assert held_level["written"] == "Scale" and held_level["text"] == f"Not supplied: {HOLD}"
    assert held_level["at"] is None and held_level["gap"] is True
    assert held_level["reason"] == HOLD


def _sqlite_runs(layout: Any, folder: str) -> tuple[dict[str, Any], dict[str, Any]]:
    with closing(library_store.open_db(layout.engine / "library")) as db:
        row = library_store.get_run_row(db, folder)
        payload = library_store.get_run_payload(db, folder)
    assert row is not None and payload is not None
    return json.loads(row["run_summary_json"]), payload["run"]


def test_sqlite_only_incremental_republish_toggles_hold(
    deal_layouts: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _copy_layout(deal_layouts, "E", tmp_path)
    legacy = layout.engine / "library" / "data.js"
    legacy.unlink(missing_ok=True)

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("context unreadable")

    with monkeypatch.context() as patched:
        patched.setattr(update_library.credit_snapshot, "_context", refuse)
        update_library.update_library(layout.engine, rebuild=True, write_legacy_data_js=False)
    assert not legacy.exists()
    for run in _sqlite_runs(layout, "e"):
        assert run.get("contextUnverified") is True
        assert "run_type" not in run and "case_kind" not in run

    update_library.update_library(layout.engine, write_legacy_data_js=False)
    assert not legacy.exists()
    for run in _sqlite_runs(layout, "e"):
        assert "contextUnverified" not in run
        assert (run["run_type"], run["case_kind"]) == ("primary", "synthetic")
