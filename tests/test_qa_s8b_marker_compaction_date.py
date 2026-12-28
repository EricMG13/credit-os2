"""QA root-cause S8b answer key: AK-37 (audit marker), AK-63 (compaction line), AK-64 (document
date). Hand-written synthetic text only; every expected value is written here, not read from code.

AK-63: a module page draws a module's `limitations` from `view.json`, so one assertion on the
delivered `limitations` covers the delivered module and its page (assumption, reported).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from library_fixtures import make_run
from test_cpos_launch import answer as cpos_answer
from test_cpos_launch import good_task

from deploy_workflow.credit_os import store
from deploy_workflow.handoff_delivery import DeliveryRequest, HandoffInput, delivery_files

T59_STUB = (
    "### T5.9 - Register\n\n| Item | Value |\n| --- | --- |\n"
    "| Observed | Not supplied: nothing to report |"
)
T59_HEAD = (
    "### T5.9 - Register\n\n"
    "| Issue ID | Severity | Module | Issue Type | Description | Required Fix | "
    "Clearance Impact | Status |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
)
# One Critical finding on CP-4, written as the CP-5 method's consolidated issue log (T5.9, whose
# `Severity` and `Module` columns name the finding's severity and the module it concerns).
FINDING_ROW = (
    "| CP5-001 | Critical | CP-4 | Calculation | Zebra covenant headroom is overstated by a "
    "quarter turn | Restate the quebec headroom | Blocks Committee Use | Open |"
)
FINDING_SENTENCES = (
    "Zebra covenant headroom is overstated by a quarter turn",
    "Restate the quebec headroom",
    "CP5-001",
)
CP4_LINE = "Written after the model's context was summarised"


def _deliver(tmp_path: Path, *, finding: str | None, compaction: dict[str, int | None] | None):
    """The real delivery of a CP-4 and a CP-5 handoff; returns the parsed view.json modules."""
    prepared, _, context = good_task(tmp_path, "CP-4", "covenant_refinancing")
    routes = list(prepared.plan.layout.routes)
    raw = {}
    for module in ("CP-4", "CP-5"):
        text = cpos_answer(dict(context, module_id=module), routes)
        if module == "CP-5" and finding is not None:
            assert T59_STUB in text
            text = text.replace(T59_STUB, T59_HEAD + finding)
        raw[module] = text
    handoffs = {}
    for module, text in raw.items():
        (tmp_path / f"{module}.md").write_text(text)
        digest = hashlib.sha256(text.encode()).hexdigest()
        handoffs[module] = HandoffInput(path=f"{module}.md", sha256=digest)
    own_routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-4")
    blocks = tuple(dict.fromkeys(r.block_id for r in own_routes))
    layout = prepared.layout.model_copy(
        update={"blocks": blocks, "routes": own_routes, "front": ()}
    )
    request = DeliveryRequest(
        run=prepared.plan.run,
        handoffs=handoffs,
        layout=layout,
        module_compaction=compaction or {},
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(request.model_dump_json())
    view = json.loads(delivery_files(manifest)["view.json"])
    return {m["module_id"]: m for m in view["modules"]}


def test_ak37_audit_marker_count_and_link(tmp_path: Path) -> None:
    modules = _deliver(tmp_path, finding=FINDING_ROW, compaction=None)
    # CP-4 carries a marker: one Critical finding, linking to CP-5's page as the web app
    # addresses it (S8-R5). Cause on base: `ModuleView` has no `audit_marker`.
    assert modules["CP-4"].get("audit_marker") == {
        "counts": [["Critical", 1]],
        "href": "#modules/CP-5",
    }
    # No other module carries one, CP-5 itself included.
    assert modules["CP-5"].get("audit_marker") is None
    # None of CP-5's sentences is drawn anywhere in CP-4's module view.
    serialised = json.dumps(modules["CP-4"])
    for sentence in FINDING_SENTENCES:
        assert sentence not in serialised


@pytest.mark.parametrize("tokens", [259070, None])
def test_ak63_compaction_line_on_one_module_only(tmp_path: Path, tokens: int | None) -> None:
    modules = _deliver(tmp_path, finding=None, compaction={"CP-4": tokens})
    counted = "" if tokens is None else f" ({tokens:,} tokens before)"
    line = f"{CP4_LINE}{counted}; check its figures against the earlier modules."
    # Exactly one Python-written line in CP-4's delivered limitations (its page draws the same
    # field); cause on base: `module_compaction` is carried on the request and never read.
    assert modules["CP-4"]["limitations"].count(line) == 1
    assert sum(CP4_LINE in text for text in modules["CP-4"]["limitations"]) == 1
    assert not any(CP4_LINE in text for text in modules["CP-5"]["limitations"])


STATED = "12 November 2024"
SHA = "a" * 64


def _sources_table(*rows: str) -> str:
    return (
        "\n## Sources\n\n| Source | Document | Document date | sha256 | Use |\n"
        "|---|---|---|---|---|\n" + "\n".join(rows) + "\n"
    )


def test_ak64_document_date_is_the_stated_date_or_blank(tmp_path: Path) -> None:
    names = ("A_stated.pdf", "B_gap.pdf", "C_dash.pdf", "D_na.pdf", "E_unlisted.pdf")
    # The module writes the file name in backticks (a Source cell is "the exact file name"), and
    # writes a gap word in the date cell of the files whose text states no date.
    table = _sources_table(
        f"| `A_stated.pdf` | Annual report | {STATED} | {SHA} | Debt |",
        f"| `B_gap.pdf` | Presentation | Not stated. | {SHA} | Context |",
        f"| `C_dash.pdf` | Memo | — | {SHA} | Context |",
        f"| `D_na.pdf` | Memo | n/a | {SHA} | Context |",
    )
    run_dir = make_run(tmp_path, "run-a", supplied=names, cp0_extra=table)
    # A file's modification time is never a document date.
    for name in names:
        os.utime(run_dir / "source-text" / f"{name}.txt", (981_173_106, 981_173_106))  # 2001-02-03
    row = {"id": "run-a", "name": "run-a", "sector": "", "period": "", "artifacts": []}
    result = store.workspace_store(tmp_path, {"real": [row], "issues": []})
    evidence = result["runs"]["run-a"]["evidence"]
    found = {s["name"]: s["documentDate"] for s in evidence["sources"] + evidence["unused"]}
    assert found == {
        "A_stated.pdf": STATED,
        "B_gap.pdf": None,
        "C_dash.pdf": None,
        "D_na.pdf": None,
        "E_unlisted.pdf": None,
    }
    assert not any("2001" in (date or "") for date in found.values())
