"""D911 payload answer key for the synthetic Northbridge case (migrated off the workbook).

The workbook's Excel formulas, status-cell comments, merged-cell widths and row heights have no
payload counterpart; the report ends with what carries over and what does not. What the HTML
report draws is `recommendations.d666Review` (label, ran, contradictions) and each portfolio's
trace (`sources.traceById[...].d666Figures`)."""

from __future__ import annotations

import json
from dataclasses import replace

import credit_snapshot_case as cs
import pytest
from test_qa_s7_recommendation_review import LOGGER, _handoffs

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod
from deploy_workflow.recommendation_review import Review, review_handoffs
from react_frontend.deliverables import _run_fingerprint

REVIEWED = "proposed · to review"
ORIGINAL = "proposed"
LIQUIDITY_FIGURES = ("Liquidity scored 2 of 5", "11 months to empty, from the Liquidity module")
MATURITY_FIGURES = (
    (
        "Maturity profile scored 1 of 5; dated debt due within 24 months 4,000.0 GBP m, "
        "from the Refinancing & LME module"
    ),
    "Beginning accessible liquidity 3,550.1 GBP m, from the Liquidity module",
)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    root = tmp_path_factory.mktemp("d911")
    handoffs = dict(cs.ALL_MODULES)
    for module, text in _handoffs(liquidity=2, runway="11").items():
        path = root / f"{module}.md"
        path.write_text(text, encoding="utf-8")
        handoffs[module] = path
    built = cs.build_case(root, replace(cs.CASES["full"], handoffs=handoffs))
    return snap.load_run(built.folder, built.stores.both())


def _payload(run):
    return payload_mod.build_payload(snap.gather(run))


@pytest.fixture(scope="module")
def disputed(run):
    return _payload(run)


def _review(payload):
    return payload["recommendations"]["d666Review"]


def _maturity_case(run, liquidity=3):
    handoffs = _handoffs(
        liquidity=liquidity, runway="11", maturity=1, near="1,500.0", late="2,500.0"
    )
    return replace(run, handoffs=run.handoffs | {m: text.encode() for m, text in handoffs.items()})


def _twelve_months(run):
    handoffs = dict(run.handoffs)
    handoffs["CP-2D"] = handoffs["CP-2D"].replace(
        b"| Months to Empty | 11 |", b"| Months to Empty | 12 |"
    )
    return replace(run, handoffs=handoffs)


def _portfolio_traces(payload):
    return [
        payload["sources"]["traceById"][p["traceId"]]
        for p in payload["recommendations"]["portfolios"]
    ]


@pytest.mark.parametrize(
    ("case", "figures"),
    [
        ("liquidity", LIQUIDITY_FIGURES),
        ("maturity", MATURITY_FIGURES),
        ("both", LIQUIDITY_FIGURES + MATURITY_FIGURES),
    ],
)
def test_d667_the_review_and_portfolio_traces_show_the_written_contradiction_figures(
    run, case, figures
):
    if case != "liquidity":
        run = _maturity_case(run, liquidity=2 if case == "both" else 3)
    payload = _payload(run)
    traces = _portfolio_traces(payload)
    assert len(traces) == 3  # the three Recommendation status cells
    assert all(t["d666Figures"] == list(figures) for t in traces)
    assert all(t["state"] == "limitation" for t in traces)
    review = review_handoffs(run.handoffs, run.as_of)
    page_figures = [figure for item in review.contradictions for figure in item.figures]
    assert [f for c in _review(payload)["contradictions"] for f in c["figures"]] == page_figures
    assert all(t["d666Figures"] == page_figures for t in traces)


def test_d911_maturity_only_contradiction_labels_the_review(run):
    review = _review(_payload(_maturity_case(run)))
    assert (review["label"], review["ran"]) == (REVIEWED, True)
    assert [c["factor"] for c in review["contradictions"]] == ["Maturity profile"]


def test_d911_maturity_window_overflow_keeps_the_original_label(run, caplog):
    run = replace(_maturity_case(run), as_of="9998-01-01")
    review = _review(_payload(run))
    assert (review["label"], review["ran"], review["contradictions"]) == (ORIGINAL, False, [])
    (record,) = [r for r in caplog.records if r.name == LOGGER]
    assert "did not run" in record.getMessage()
    assert "year 10000 is out of range" in record.getMessage()


def test_d911_disputed_label(disputed):
    review = _review(disputed)
    assert (review["label"], review["ran"]) == (REVIEWED, True)
    assert [c["factor"] for c in review["contradictions"]] == ["Liquidity"]
    assert disputed["meta"]["runKind"]  # the rest of the payload is built beside the review


def _diff(a, b, path=""):
    """The paths at which two JSON trees differ."""
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        for key in a:
            yield from _diff(a[key], b[key], f"{path}/{key}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for index, (x, y) in enumerate(zip(a, b, strict=True)):
            yield from _diff(x, y, f"{path}/{index}")
    elif a != b:
        yield path


def test_d911_only_the_review_and_the_portfolio_traces_change(run, disputed):
    clear = replace(snap.gather(run), review=Review((), (), ""))
    original = payload_mod.build_payload(clear)
    assert _review(original)["label"] == ORIGINAL
    changed = list(_diff(original, disputed))
    assert changed
    for path in changed:
        in_review = path.startswith("/recommendations/d666Review")
        in_trace = path.startswith("/sources/traceById/") and path.endswith(
            ("/d666Figures", "/state")
        )
        assert in_review or in_trace, path
    portfolio_ids = {p["traceId"] for p in disputed["recommendations"]["portfolios"]}
    assert {p.split("/")[3] for p in changed if p.startswith("/sources/")} == portfolio_ids


def test_d911_no_contradiction_matches_the_default_snapshot_payload(run):
    snapshot = snap.gather(_twelve_months(run))
    fields = {name: value for name, value in vars(snapshot).items() if name != "proposal_label"}
    control = snap.Snapshot(**fields)
    assert control.proposal_label == ORIGINAL
    built = payload_mod.build_payload(snapshot)
    assert _review(built)["label"] == ORIGINAL
    assert json.dumps(built, sort_keys=True) == json.dumps(
        payload_mod.build_payload(control), sort_keys=True
    )


@pytest.mark.parametrize("case", ["twelve months", "no liquidity handoff", "fair score"])
def test_d911_original_label_when_no_contradiction(run, case, caplog):
    if case == "no liquidity handoff":
        run = replace(run, handoffs={m: raw for m, raw in run.handoffs.items() if m != "CP-2D"})
    elif case == "fair score":
        handoffs = dict(run.handoffs)
        handoffs["CP-2"] = _handoffs(liquidity=3, runway="11")["CP-2"].encode()
        run = replace(run, handoffs=handoffs)
    else:
        run = _twelve_months(run)
    payload = _payload(run)
    assert _review(payload)["label"] == ORIGINAL
    assert _review(payload)["contradictions"] == []
    traces = _portfolio_traces(payload)
    assert len(traces) == 3
    assert all(t["d666Figures"] == [] for t in traces)
    review_logs = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    if case == "no liquidity handoff":
        assert len(review_logs) == 1
        assert "did not run" in review_logs[0] and "CP-2D" in review_logs[0]
        assert _review(payload)["ran"] is False
    else:
        assert not review_logs
        assert _review(payload)["ran"] is True


@pytest.mark.parametrize("damage", ["bad as-of date", "invalid UTF-8"])
def test_d911_unreadable_review_inputs_keep_the_original_label(run, damage, caplog):
    if damage == "bad as-of date":
        run = replace(run, as_of="invalid")
    else:
        run = replace(run, handoffs=run.handoffs | {"CP-2D": b"\xff"})
    review = _review(_payload(run))
    assert (review["label"], review["ran"], review["contradictions"]) == (ORIGINAL, False, [])
    review_logs = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    assert len(review_logs) == 1
    assert "did not run" in review_logs[0]


def test_d911_cache_fingerprint_includes_liquidity_handoff(run):
    twelve = _twelve_months(run)
    assert twelve.handoffs["CP-2D"] != run.handoffs["CP-2D"]
    assert _run_fingerprint(run) != _run_fingerprint(twelve)
