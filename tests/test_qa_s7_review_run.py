"""S7 T1: `review_run` on a synthetic finished run folder, and the JSON route that serves it.
Synthetic fixtures (fictional issuer "Northbridge"); offline."""

import json
import logging
from pathlib import Path
from urllib.parse import urlsplit

import library_fixtures as lf
import pytest

import react_frontend
from deploy_workflow import http_base, recommendation_review
from deploy_workflow.inbox.layout import Layout

FIX = Path(__file__).parent / "fixtures" / "qa_root_cause" / "s7"
FOLDER = "northbridge-2026-03-31-credit_snapshot"
PATH = f"/connected/deliverables/{FOLDER}/recommendation-review.json"


def _answers(liquidity: int = 2, runway: str = "11") -> dict[str, str]:
    text = {p: (FIX / f"{p}.md").read_text() for p in ("CP-2", "CP-2D", "CP-3C")}
    return {
        "CP-2": text["CP-2"].format(liquidity=liquidity, maturity=3),
        "CP-2D": text["CP-2D"].format(runway=runway, liquidity="3,550.1"),
        "CP-3C": text["CP-3C"].format(near="1,000.0", late="2,000.0", late_date="2028-03-31"),
    }


def _run(root: Path, modules: tuple[str, ...] = ("CP-2", "CP-2D", "CP-3C"), **answers) -> Path:
    engine = root / "_engine"
    return lf.make_run(
        engine,
        FOLDER,
        issuer_id="northbridge",
        as_of="2026-03-31",
        modules=modules,
        answers=_answers(**answers),
    )


def _publish(root: Path) -> Layout:
    library = root / "_engine" / "library"
    library.mkdir(parents=True, exist_ok=True)
    published = {
        "catalogue": {"real": []},
        "workspace": {"runs": {"one": {"folder": FOLDER, "pathway": "credit_snapshot"}}},
        "activity": {},
        "chips": {},
    }
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(published)};")
    return Layout(root)


def test_review_run_reads_the_verified_handoffs_and_the_as_of_date(tmp_path):
    result = recommendation_review.review_run(_run(tmp_path))
    assert result.ran and result.label == recommendation_review.REVIEW_LABEL
    (c,) = result.contradictions
    assert c.figures == ("CP-2 Liquidity level 2", "CP-2D Months to Empty 11")


def test_review_run_with_no_contradiction_is_plain_proposed(tmp_path):
    result = recommendation_review.review_run(_run(tmp_path, runway="18.0"))
    assert result.ran and result.contradictions == () and result.label == "proposed"


def test_review_run_missing_module_logs_one_line(tmp_path, caplog):
    folder = _run(tmp_path, modules=("CP-2", "CP-2D"))
    with caplog.at_level(logging.DEBUG):
        result = recommendation_review.review_run(folder)
    assert not result.ran and result.label == "proposed"
    (record,) = [r for r in caplog.records if r.name == "deploy_workflow.recommendation_review"]
    assert record.levelno == logging.WARNING and "CP-3C" in record.getMessage()


def test_review_run_with_a_tampered_handoff_does_not_run(tmp_path, caplog):
    folder = _run(tmp_path)
    next(folder.glob("deliveries/*/CP-2D.md")).write_text("tampered")
    with caplog.at_level(logging.DEBUG):
        result = recommendation_review.review_run(folder)
    assert not result.ran and result.contradictions == ()
    assert len([r for r in caplog.records if "did not run" in r.getMessage()]) == 1


def _get(layout: Layout, path: str = PATH):
    try:
        return react_frontend._connected_report_reply(layout, path, urlsplit(path))
    except http_base.Reply as reply:
        return reply


def test_route_body_names_label_and_figures_but_no_file_or_module_reason(tmp_path):
    _run(tmp_path)
    reply = _get(_publish(tmp_path))
    assert reply.status == 200
    assert reply.body == {
        "label": "proposed · to review",
        "ran": True,
        "contradictions": [
            {
                "factor": "Liquidity",
                "level": 2,
                "figures": ["CP-2 Liquidity level 2", "CP-2D Months to Empty 11"],
            }
        ],
    }


def test_route_for_a_run_that_did_not_run_sends_no_reason(tmp_path):
    _run(tmp_path, modules=("CP-2", "CP-2D"))
    reply = _get(_publish(tmp_path))
    assert reply.status == 200
    assert reply.body == {"label": "proposed", "ran": False, "contradictions": []}


@pytest.mark.parametrize("folder", ["unknown-run", ".."])
def test_route_refuses_an_unadmitted_folder(tmp_path, folder):
    _run(tmp_path)
    reply = _get(_publish(tmp_path), f"/connected/deliverables/{folder}/recommendation-review.json")
    assert reply.status == 404
