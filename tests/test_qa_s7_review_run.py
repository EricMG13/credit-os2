"""S7 T1: `review_run` on a synthetic run folder and its JSON route (fictional issuer; offline)."""

import json
import logging
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import library_fixtures as lf

import react_frontend
from deploy_workflow import http_base, recommendation_review
from deploy_workflow.inbox.layout import Layout

FIX = Path(__file__).parent / "fixtures" / "qa_root_cause" / "s7"
FOLDER = "northbridge-2026-03-31-credit_snapshot"
PATH = f"/connected/deliverables/{FOLDER}/recommendation-review.json"


def _answers() -> dict[str, str]:
    text = {p: (FIX / f"{p}.md").read_text() for p in ("CP-2", "CP-2D", "CP-3C")}
    return {
        "CP-2": text["CP-2"].format(liquidity=2, maturity=3),
        "CP-2D": text["CP-2D"].format(runway="11", liquidity="3,550.1"),
        "CP-3C": text["CP-3C"].format(near="1,000.0", late="2,000.0", late_date="2028-03-31"),
    }


def _run(root: Path, modules: tuple[str, ...] = ("CP-2", "CP-2D", "CP-3C")) -> Path:
    return lf.make_run(
        root / "_engine", FOLDER, as_of="2026-03-31", modules=modules, answers=_answers()
    )


def _publish(root: Path) -> Layout:
    library = root / "_engine" / "library"
    library.mkdir(parents=True, exist_ok=True)
    runs = {"one": {"folder": FOLDER, "pathway": "credit_snapshot"}}
    data = {"catalogue": {"real": []}, "workspace": {"runs": runs}, "activity": {}, "chips": {}}
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(data)};")
    return Layout(root)


def _get(layout: Layout, path: str = PATH):
    try:
        return react_frontend._connected_report_reply(layout, path, urlsplit(path))
    except http_base.Reply as reply:
        return reply


def test_route_body_names_label_and_figures_and_refuses_an_unadmitted_folder(tmp_path):
    _run(tmp_path)
    layout = _publish(tmp_path)
    assert _get(layout, PATH.replace(FOLDER, "unknown-run")).status == 404
    reply = _get(layout)
    assert reply.status == 200
    figures = ["CP-2 Liquidity level 2", "CP-2D Months to Empty 11"]
    assert reply.body == {
        "label": "proposed · to review",
        "ran": True,
        "contradictions": [{"factor": "Liquidity", "level": 2, "figures": figures}],
    }


def test_an_unreadable_register_skips_only_its_own_factor(caplog):
    h = _answers()
    h["CP-2"] = h["CP-2"].replace("| Maturity profile | 3 |", "| Maturity profile | 1 |")
    h["CP-2D"] = h["CP-2D"].replace("T2E.5", "T2E.9")
    with caplog.at_level(logging.DEBUG):
        result = recommendation_review.review(h, date(2026, 3, 31))
    assert result.ran and result.label == recommendation_review.REVIEW_LABEL
    assert [c.factor for c in result.contradictions] == ["Liquidity"]
    (record,) = [r for r in caplog.records if r.name == "deploy_workflow.recommendation_review"]
    assert record.levelno == logging.WARNING and "Maturity profile" in record.getMessage()
