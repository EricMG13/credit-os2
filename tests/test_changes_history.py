"""Offline synthetic history. Answer keys use written observations and issuer-run identities."""

import hashlib
import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from library_fixtures import (
    make_custom_run,
    make_run,
    method,
    new_format_handoff,
    rewrite_completion,
    with_changes,
)
from test_confidence import handoff as confidence_handoff
from test_cp2_scorecard import COMPLETE
from test_update_library import changes_of, current_run

from deploy_workflow import update_library
from deploy_workflow.changes import PriorRun, find_viable_priors, history_snapshot, pack_builder

QUERY = {
    "folder": "current",
    "issuer_id": "nbg",
    "issuer_name": "Northbridge Synthetic Group",
    "case_kind": "public",
    "pathway": "credit_snapshot",
    "as_of": "2025-03-31",
}


def discover(root, **criteria):
    return find_viable_priors(root, method=method(), **(QUERY | criteria))


def test_keep_newest_25_viable_in_time_order_excluding_corruption_and_future(tmp_path):
    for day in reversed(range(1, 27)):
        make_run(tmp_path, f"issue-{day}", as_of=f"2025-01-{day:02d}")
    corrupt = make_run(tmp_path, "corrupt", as_of="2025-03-01")
    response = next(corrupt.rglob("1.response.md"))
    response.write_bytes(b"corrupted after completion")
    make_run(tmp_path, "future", as_of="2026-01-01")
    make_custom_run(tmp_path, "custom", ("CP-0", "CP-1"))
    skipped = []
    found, overflow = discover(tmp_path, skipped=skipped)
    assert [r.folder for r, _ in found] == [f"issue-{n}" for n in range(2, 27)]
    assert overflow == 1
    assert len(skipped) == 1 and skipped[0].startswith("corrupt:")
    assert discover(tmp_path, only="corrupt") == ([], 0)
    explicit, extra = discover(tmp_path, only="issue-1")
    assert [r.folder for r, _ in explicit] == ["issue-1"]
    assert extra == 0
    prior, handoffs = found[-1]
    folder = tmp_path / "runs/issue-26"
    manifest = next(folder.glob("delivery-*.json")).read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == prior.manifest_sha256
    assert (
        hashlib.sha256((folder / "workflow.json").read_bytes()).hexdigest() == prior.workflow_sha256
    )
    assert prior.handoff_sha256 == {
        m: hashlib.sha256(raw).hexdigest() for m, raw in handoffs.items()
    }


def test_same_day_ties_keep_distinct_runs_by_first_call_then_folder(tmp_path):
    early, late = "2025-03-31T06:00:00Z", "2025-03-31T07:30:00Z"
    for folder, started in [("z", late), ("m", early), ("a", late)]:
        make_run(tmp_path, folder, first_call=started, pathway="earnings_update")
    runs, overflow = discover(tmp_path)
    assert [r.folder for r, _ in runs] == ["m", "a", "z"] and overflow == 0


def cash(written, period, unit):
    return (
        "### Chart data: liquidity\n\n"
        "| Period | Cash | Undrawn committed facilities | Reporting unit | Basis and limitation |\n"
        "|---|---|---|---|---|\n"
        f"| {period} | {written} | Not supplied: bank unavailable | {unit} | Bank note p.4 |\n"
    ).encode()


def earlier(folder, pathway, day, modules):
    return PriorRun(
        folder=folder,
        run_id=folder,
        as_of=day,
        pathway=pathway,
        earlier_format=False,
        issuer_id="nbg",
        case_kind="public",
        methods_changed=(),
        started_at=None,
        modules=tuple(modules),
        selection="preset",
    )


def pack_inputs():
    first = {"CP-1": cash("1,200.50", "FY2023", "CHF millions")}
    older = earlier("old", "credit_snapshot", "2024-02-01", first)
    middle = {"CP-L10": b"## Findings\n\n### Bottom line\n\nClose monitoring.\n"}
    base = earlier("screen", "credit_screening", "2025-01-01", middle)
    current = {
        "CP-1": cash("0.00", "FY2024", "GBP millions"),
        "CP-2": (COMPLETE + "\n" + confidence_handoff()).encode(),
    }
    snapshots = [history_snapshot(older, first), history_snapshot(base, middle)]
    builder = pack_builder(
        base,
        "2025-03-31",
        "credit_snapshot",
        "preset",
        history=snapshots,
        current_run="current",
        issuer_id="nbg",
        case_kind="public",
        overflow_count=2,
    )
    result = builder({"prior/CP-L10.md": middle["CP-L10"]}, current)
    return json.loads(result), snapshots, current


def pack():
    return pack_inputs()[0]


def test_longitudinal_rows_preserve_written_figures_units_periods_scope_and_sources():
    data = pack()
    assert (data["schema"], data["overflow_count"]) == ("cpos-changes/4", 2)
    old, screening, current = data["run_history"]
    assert old["lead_module"] is None and old["bottom_line"] is None
    assert (screening["lead_module"], screening["bottom_line"]) == ("CP-L10", "Close monitoring.")
    assert current["confidence"] == "89 (High)"
    # The 17 written factor levels total 48. Their displayed mean is distinct from the floor of 4.
    assert current["scorecard_avg"] == "2.82" and "credit_score" not in current
    metrics = {m["key"]: m["points"] for m in data["measure_series"]}
    assert len(metrics) == 8
    assert [(p["value"], p["period"], p["unit"]) for p in metrics["cash"]] == [
        ("1200.50", "FY2023", "CHF millions"),
        (None, None, None),
        ("0.00", "FY2024", "GBP millions"),
    ]
    assert metrics["undrawn"][0]["reason"] == "Not supplied: bank unavailable"
    assert metrics["cash"][0]["definition"] == "Bank note p.4"
    assert metrics["cash"][1]["reason"] == "This run has no CP-1 handoff."
    assert (metrics["coverage"][0]["label"], metrics["coverage"][0]["reason"]) == (
        "EBITDA / cash interest",
        "Measure not stated.",
    )
    assert metrics["cash"][2]["reason"] is None
    assert metrics["cash"][1]["source"] == {"module": "CP-1", "sha256": None}
    assert (
        metrics["cash"][2]["source"]["sha256"]
        == hashlib.sha256(cash("0.00", "FY2024", "GBP millions")).hexdigest()
    )
    [(limitation)] = data["limitations_history"][-1]["items"]
    assert (limitation["text"], limitation["source"]) == ("Synthetic data only.", current["source"])
    assert data["measures"][0]["prior"] is None
    assert data["measures"][0]["current"]["value"] == "0.00"


@given(value=st.one_of(st.none(), st.decimals(places=6, allow_nan=False, allow_infinity=False)))
@settings(max_examples=65, deadline=None)
def test_each_stated_decimal_is_exact_even_when_another_point_is_missing(value):
    written = "Not supplied" if value is None else format(value, ",f")
    handoffs = {"CP-1": cash(written, "FY2025", "GBP millions")}
    snapshot = history_snapshot(
        earlier("old", "lite_credit_assessment", "2025-03-01", handoffs), handoffs
    )
    expected = None if value is None else format(value, "f")
    assert snapshot["observations"]["cash"]["value"] == expected
    assert snapshot["observations"]["undrawn"]["value"] is None


@pytest.mark.parametrize(
    "tamper", [None, "pathway", "issuer", "series", "prior", "folder", "current"]
)
def test_publisher_passes_through_valid_history_and_reports_misattributed_rows(tmp_path, tamper):
    data = pack()
    if tamper == "pathway":
        data["run_history"][-1]["pathway"] = "credit_screening"
    elif tamper == "issuer":
        data["run_history"][0]["issuer_id"] = "other"
    elif tamper == "series":
        data["measure_series"][0]["points"].reverse()
    elif tamper == "prior":
        data["prior"]["run"] = "unrelated"
    elif tamper == "current":
        data["current"]["as_of"] = "2025-03-30"
    elif tamper == "folder":
        data["run_history"][-1]["run"] = "different"
    with_changes(current_run(tmp_path, "current"), pack=json.dumps(data).encode())
    update_library.update_library(tmp_path)
    published = changes_of(tmp_path, "current")
    assert published["pack"] == (None if tamper else data)
    assert bool(published["problem"]) == bool(tamper)


def test_new_pack_retains_all_digits_of_an_immediate_delta():
    raw = cash("1.00", "FY2023", "CHF millions")
    prior = earlier("old", "credit_snapshot", "2024-03-01", ["CP-1"])
    builder = pack_builder(
        prior,
        "2025-03-31",
        "credit_snapshot",
        "preset",
        history=[history_snapshot(prior, {"CP-1": raw})],
        current_run="current",
        issuer_id="nbg",
        case_kind="public",
    )
    now = cash("1000000000000000000000000000000.01", "FY2024", "CHF millions")
    data = json.loads(builder({"prior/CP-1.md": raw}, {"CP-1": now}))
    assert data["measures"][0]["difference"] == "999999999999999999999999999999.01"


def test_longitudinal_rows_keep_small_decimal_and_unorderable_period_reason():
    text = cash("0.000000001", "FY2024", "EUR millions")
    run = earlier("old", "credit_snapshot", "2025-01-01", ["CP-1"])
    assert history_snapshot(run, {"CP-1": text})["observations"]["cash"]["value"] == "0.000000001"
    bad = text + b"| FY2024 | 3 | 2 | EUR millions | different figure |\n"
    point = history_snapshot(run, {"CP-1": bad})["observations"]["cash"]
    assert point["value"] is None
    assert (
        point["reason"] == "has periods in its table that cannot be ordered, or no reported period"
    )


def test_scoped_custom_summary_uses_the_last_usable_lead_when_cp2_is_blocked():
    handoffs = {
        "CP-1": new_format_handoff("CP-1", "Cash fell.").encode(),
        "CP-2": new_format_handoff("CP-2", "Not assessable: filings missing.").encode(),
    }
    prior = earlier("scoped", "custom", "2025-01-01", handoffs)
    row = history_snapshot(prior, handoffs)["summary"]
    assert (row["lead_module"], row["bottom_line"]) == ("CP-1", "Cash fell.")


@pytest.mark.parametrize(
    ("first", "second", "accepted"),
    [
        ({"as_of": "2027-12-31"}, {}, False),
        ({}, {"as_of": "2025-04-02"}, False),
        ({"as_of": "2025-02-01"}, {}, False),
        ({"as_of": "20240201"}, {}, False),
        ({"as_of": "2024-02-30"}, {}, False),
        ({"as_of": None}, {}, False),
        ({"run": "screen"}, {}, False),
        ({"run": "current"}, {}, False),
        ({"run": []}, {}, False),
        ({"run": ""}, {}, False),
        ({"run": "nested/path"}, {}, False),
        ({"run": ".hidden"}, {}, False),
        ({"pathway": "unknown"}, {}, False),
        ({"as_of": "2025-01-01", "run": "zzz"}, {}, False),
        (
            {"as_of": "2025-01-01", "started_at": "2025-01-01T12:10:00Z"},
            {"started_at": "2025-01-01T11:10:00Z"},
            False,
        ),
        ({"as_of": "2025-01-01", "started_at": 1}, {}, False),
        (
            {"as_of": "2025-03-31", "run": "a", "pathway": "credit_screening"},
            {"as_of": "2025-03-31", "run": "b"},
            True,
        ),
        (
            {"as_of": "2025-01-01", "run": "z", "started_at": "2025-01-01T01:00:00Z"},
            {"run": "a", "started_at": "2025-01-01T02:00:00Z"},
            True,
        ),
    ],
)
def test_publication_validates_chronology_even_with_aligned_figures(
    tmp_path, first, second, accepted
):
    data = pack()
    for index, fields in enumerate((first, second)):
        data["run_history"][index].update(fields)
        identity = {k: v for k, v in fields.items() if k in ("as_of", "run", "pathway")}
        data["limitations_history"][index].update(identity)
        for metric in data["measure_series"]:
            metric["points"][index].update(identity)
        if index == 1:
            data["prior"].update(identity)
    with_changes(current_run(tmp_path, "current"), pack=json.dumps(data).encode())
    update_library.update_library(tmp_path)
    published = changes_of(tmp_path, "current")
    assert published["pack"] == (data if accepted else None)
    assert bool(published["problem"]) != accepted


@pytest.mark.parametrize(
    ("metric", "field", "value"),
    [
        ("cash", "value", "900.00"),
        ("cash", "value", "-0.00"),
        ("cash", "value", "0.0"),
        ("cash", "value", None),
        ("cash", "unit", "CHF millions"),
        ("cash", "period", "FY2022"),
        ("cash", "definition", "A different definition."),
        ("cash", "definition_resolved", True),
        ("cash", "definition_resolved", 0),
        ("cash", "reason", "Not supplied."),
        ("undrawn", "reason", ""),
        ("undrawn", "value", "0.00"),
        ("coverage", "value", "8.00"),
    ],
)
def test_publisher_refuses_a_series_cell_that_conflicts_with_immediate_evidence(
    tmp_path,
    metric,
    field,
    value,
):
    data = pack()
    points = next(m["points"] for m in data["measure_series"] if m["key"] == metric)
    points[-1][field] = value
    with_changes(current_run(tmp_path, "current"), pack=json.dumps(data).encode())
    update_library.update_library(tmp_path)
    published = changes_of(tmp_path, "current")
    assert published["pack"] is None and published["problem"]


@pytest.mark.parametrize(
    "different", [None, "earlier module", "listed module", "earlier phase", "listed phase"]
)
def test_custom_publication_checks_each_completed_selection_against_the_delivery(
    tmp_path, different
):
    modules = ("CP-0", "CP-1", "CP-4")
    scope = {"CP-4": ("CP-4B",)}
    raw = {m: new_format_handoff(m).encode() for m in modules}
    old = earlier("old", "custom", "2025-01-01", modules).model_copy(
        update={"selection": "explicit", "phase_selection": scope}
    )
    build = pack_builder(
        old,
        "2025-03-31",
        "custom",
        "explicit",
        history=[history_snapshot(old, raw)],
        issuer_id="nbg",
        case_kind="public",
        phase_selection=scope,
        current_run="current",
    )
    data = json.loads(build({f"prior/{m}.md": value for m, value in raw.items()}, raw))
    if different == "earlier module":
        data["run_history"][0]["modules"].remove("CP-1")
    if different == "earlier phase":
        data["run_history"][0]["phase_selection"] = {"CP-4": ["CP-4D"]}
    folder = current_run(
        tmp_path,
        "current",
        pathway="custom",
        selection="explicit",
        modules=modules[:2] if different == "listed module" else modules,
        phase_selection={"CP-4": ("CP-4D",)} if different == "listed phase" else scope,
    )
    with_changes(folder, pack=json.dumps(data).encode())
    update_library.update_library(tmp_path)
    published = changes_of(tmp_path, "current")
    assert published["pack"] == (None if different else data)
    assert bool(published["problem"]) == bool(different)


@pytest.mark.parametrize(
    "tamper", [None, "older figure", "older limit", "source hash", "current evidence", "workflow"]
)
def test_publisher_checks_frozen_history_and_retained_current_handoff(tmp_path, tamper):
    data, snapshots, current = pack_inputs()
    folder = current_run(
        tmp_path,
        "current",
        modules=tuple(current),
        answers={m: t.decode() for m, t in current.items()},
    )
    path = folder / "workflow.json"
    workflow = json.loads(path.read_bytes())
    workflow.update(prior_runs=[{"snapshot": s} for s in snapshots], overflow_count=2)
    path.write_text(json.dumps(workflow))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    rewrite_completion(folder, lambda c: c.update(workflow_sha256=digest))
    cash_points = next(m["points"] for m in data["measure_series"] if m["key"] == "cash")
    if tamper == "older figure":
        cash_points[0]["value"] = "1005.50"
    elif tamper == "older limit":
        data["limitations_history"][0]["items"] = [
            {"ref": "L1", "module": "CP-1", "text": "Fabricated."}
        ]
    elif tamper == "source hash":
        cash_points[0]["source"]["sha256"] = "f" * 64
    elif tamper == "current evidence":
        cash_points[-1]["value"] = "80.00"
        next(m for m in data["measures"] if m["key"] == "cash")["current"]["value"] = "80.00"
    elif tamper == "workflow":
        path.write_text(json.dumps({k: v for k, v in workflow.items() if k != "prior_runs"}))
    with_changes(folder, pack=json.dumps(data).encode())
    update_library.update_library(tmp_path)
    published = changes_of(tmp_path, "current")
    assert published["pack"] == (None if tamper else data)
    assert bool(published["problem"]) == bool(tamper)
