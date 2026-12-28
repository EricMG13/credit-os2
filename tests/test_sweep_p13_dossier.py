"""P13-Q24: dossier guards and layout (PRODUCT.md CP-DR; AGENTS.md). Expected strings literal."""

import copy
from datetime import date
from typing import Any

import pytest

from deploy_workflow.research.contracts import EvidenceItem, ResearchBrief
from deploy_workflow.research.dossier import (
    DossierInput,
    DossierInvalid,
    dossier_markdown,
    render_dossier,
)
from deploy_workflow.research.intake import RefusedItem

H = "a" * 64
BRIEF = ResearchBrief.build(
    issuer_id="acme",
    run_id="r1",
    as_of=date(2026, 6, 30),
    cutoff=date(2026, 6, 1),
    questions=[{"question_id": "q1", "text": "Q", "kind": "default_1", "receivers": ("CP-1C",)}],
    anchor={"cp0_sha256": H, "cp1_sha256": "b" * 64},
    peer_pack=False,
)
EVIDENCE = EvidenceItem(
    item_id="ev-1", origin="web", sha256=H, locator="https://x.test/a", published=None, family="web"
)


def _table(title: str) -> dict[str, Any]:
    cells = {"c": {"shown": "v"}}
    return {"title": title, "row_header": "row", "columns": ["c"], "rows": [["r1", cells]]}


def _fact(**over: object) -> dict[str, Any]:
    base = {"table_id": "TDR.3", "row_id": "q1", "field": "gap", "status": "gap"}
    return {**base, "limitation": "no filing", **over}


def _given(**over: Any) -> DossierInput:
    base: dict[str, Any] = {
        "brief": BRIEF,
        "claim_states": ("supported",),
        "tables": {t: _table(t) for t in ("TDR.1", "TDR.2", "TDR.3")},
        "facts": (),
        "evidence": (EVIDENCE,),
        "rejected": (),
        "head_sha256": "c" * 64,
        "head_brief_sha256": BRIEF.brief_sha256,
    }
    return DossierInput(**{**base, **over})


def _with_cell(value: str) -> DossierInput:
    tables = copy.deepcopy(dict(_given().tables))
    tables["TDR.1"]["rows"][0][1]["c"]["shown"] = value
    return _given(tables=tables)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("a<<<b", "TDR.1 r1 c holds a block delimiter and cannot be shown"),
        ("a|b", "TDR.1 r1 c cannot be written in a table cell"),
        ("a\nb", "TDR.1 r1 c cannot be written in a table cell"),
    ],
)
def test_a_cell_that_breaks_the_table_or_holds_a_delimiter_is_refused(
    value: str, message: str
) -> None:
    with pytest.raises(DossierInvalid) as caught:
        dossier_markdown(_with_cell(value))
    assert str(caught.value) == message


def test_the_fence_refusal_is_a_dossier_invalid() -> None:
    rejected = (RefusedItem(locator="bad\ud800", family="web", published=None, reason="x"),)
    with pytest.raises(DossierInvalid, match="lone surrogate"):
        render_dossier(_given(rejected=rejected))


def test_rejected_items_show_undated_and_the_terminator_label() -> None:
    rejected = (
        RefusedItem(
            "https://x.test/t", "web", None, "item 3 contains the reserved delimiter <<<END>>>"
        ),
        RefusedItem("https://x.test/o", "news", date(2026, 5, 2), "too old"),
    )
    text = dossier_markdown(_given(rejected=rejected))
    assert text.endswith(
        "| locator | family | published | reason |\n| --- | --- | --- | --- |\n"
        "| https://x.test/t | web | undated | the item holds a reserved block delimiter, "
        "so its text is not shown here |\n| https://x.test/o | news | 2026-05-02 | too old |\n"
    )
    assert "| ev-1 | web | undated | " + H + " | https://x.test/a |\n" in text


def test_limitations_list_only_tdr3_gaps_and_answers_once() -> None:
    # No known non-answer row here: that omission is open defect P13-Q16 (mutant D11 survives).
    facts = (
        _fact(),
        _fact(),
        _fact(table_id="TDR.2", row_id="q9", limitation="other table"),
        _fact(row_id="q3", status="known", field="answer", limitation="answer note"),
        _fact(row_id="q4", limitation=""),
    )
    text = dossier_markdown(_given(facts=facts))
    assert text.count("### TDR.3 limitations") == 1
    assert (
        "### TDR.3 limitations\n\n- q1: no filing\n- q3: answer note\n\n## Rejected items" in text
    )


def test_the_markdown_layout_header_and_trailing_lf() -> None:
    text = dossier_markdown(_given())
    assert text.startswith(
        "# CP-DR research dossier\ncp_dr_version: cp-dr/2026-10-31\ncp_dr_lineage: LOCAL\n"
        f"readiness: RESEARCH_READY\nbrief_sha256: {BRIEF.brief_sha256}\n\n## Evidence\n\n"
    )
    assert text.endswith("|\n") and not text.endswith("\n\n")
    assert "### TDR.3 limitations" not in text


def test_brief_json_has_sorted_keys_and_one_trailing_lf() -> None:
    text = render_dossier(_given()).brief_json
    assert text.startswith('{\n "anchor": {\n  "cp0_sha256": "' + H + '",\n  "cp1_sha256"')
    assert text.endswith('"version": "cp-dr/2026-10-31"\n}\n')
