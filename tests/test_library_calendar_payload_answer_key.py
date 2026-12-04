"""Answer key for `calendar_payload` (S5 T5a, ruling C-D3-2).

The implementer does not edit this file.

Frozen signature (react_frontend/library_cards.py):

    calendar_payload(workspace: Mapping[str, Any], run_key: str) -> dict[str, Any]

`workspace` is the snapshot's `workspace` object (keys runs / outputs / handoffs); `run_key` a key
of `workspace["runs"]` (an unknown key raises KeyError). The input is never mutated. The result is
JSON-serialisable and has exactly these keys:

    {
      "folder":   run["folder"],  # the report folder: `nextDatedEvent` finds its run by it and it
                                  # is in every evidence href (`calendarSnapshot(runKey, payload)`
                                  # has no other source)
      "asOf":     run["asOf"] or None,
      "pathway":  run["pathway"] or None,
      "modules":  {module_id: {"outputs": [default_id], "default": default_id}},
      "outputs":  {output_id: {"id", "module", "sha256", "events": [...],
                               ["state": {"established"}]}},
      "handoffs": {sha256: [section, ...]},
    }

Why this is the whole of what the TS reader (`nextDatedEvent` -> `buildCalendar(outputEntries(...))`
-> `upcomingCalendarRows`) touches:

* run: `folder` (carried: the reader finds its run by it and every evidence href holds it), `asOf`,
  `pathway`, `modules`.
* an output counts only if it is the module's `default` (`selected`), is listed in that module's
  `outputs`, names that module, has `run` unset or equal to the run key, has no `parseError` and a
  non-empty `events` (`entryCalendar` returns nothing otherwise). Everything else is dropped, and a
  module with no such output is absent from `modules`.
* an output's fields read: `id` and `sha256` (the evidence href), `module`, `state.established`,
  `events[i].{table,lane,gap}`. `run` and `parseError` are consumed by the selection, so they are
  not carried. `state.declared`, `label`, `href`, `summary`, `charts`, ... are not read.
* descriptors locate a table by its `line` (`block.line === descriptor.table`), never by index, so
  pruning sections cannot shift a locator. What does depend on other sections: (1) `tableProblem`
  and `publishedTables` count tables sharing a line across ALL sections (a duplicate line is a
  gap), so every table whose line is a descriptor table is kept wherever it sits; (2) `blocked()`
  looks at `classifySections(sections).find(level 3 and blocks non-empty)`, which depends on the
  headings and levels of the sections before it and on that section's own blocks.
* Selection rule per handoff (tables T = positive-integer `events[*].table` of the kept outputs
  that share this sha256): let D be the first section with level 3 and at least one block (the
  "decider"; none is possible). Keep section i if i == D, or D exists and i < D (heading chain
  context), or the section holds a table block whose line is in T. A kept section is
  {heading, level, line, blocks} and its blocks are: all blocks, verbatim, for D; otherwise only
  the table blocks whose line is in T (so context sections before D have blocks []). When D does
  not exist, only sections holding a T table are kept. A sha256 whose reduced list is empty, or
  whose handoff is missing, has no key.
* K5b amendment (key-phase-b.md, 2026-12-02): D is kept verbatim and the sections before D are kept
  as heading/level skeletons because `blocked()` (publishedReport.ts 671-680) reads them; without
  them `nextDatedEvent` changes (the "Not assessable" case). `_library_index` merges the payload per
  run under `"calendar"`.
* No key `files` at any depth (the run folder's file list is 95% of the old reply).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.inbox.layout import Layout
from react_frontend import _library_index
from react_frontend.library_cards import calendar_payload

REPO = next(
    parent
    for parent in Path(__file__).resolve().parents
    if (parent / "proof" / "handoffs" / "CP-0.md").is_file()
)

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
SHA_D = "d" * 64
SHA_E = "e" * 64
SHA_F = "f" * 64
EVENT_HEADERS = [
    "Event date",
    "Date precision",
    "Published",
    "Event",
    "Status",
    "Source",
    "Credit relevance",
]
NORTHBRIDGE_ROW = [
    "2025-03-31",
    "day",
    "2024-11-07",
    "Synthetic note",
    "Scheduled — matures",
    "Filing p.1",
    "Wall",
]


def text(line: int, body: str) -> dict[str, Any]:
    return {"type": "text", "line": line, "end": line, "text": body}


def table(line: int, headers: list[str], *rows: list[str]) -> dict[str, Any]:
    return {
        "type": "table",
        "line": line,
        "headers": headers,
        "rows": [{"line": line + 2 + i, "cells": cells} for i, cells in enumerate(rows)],
    }


def events_table(line: int) -> dict[str, Any]:
    return table(line, EVENT_HEADERS, NORTHBRIDGE_ROW)


def section(heading: str, level: int, line: int, *blocks: dict[str, Any]) -> dict[str, Any]:
    return {"heading": heading, "level": level, "line": line, "blocks": list(blocks)}


def output(
    out_id: str, module: str, sha: str, events: list[dict[str, Any]] | None, **extra: Any
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": out_id,
        "run": "run-a",
        "module": module,
        "label": "Label",
        "href": "/x",
        "sha256": sha,
        "summary": {"bottomLine": "b", "confidence": "c", "limitation": "l", "line": 3},
        "charts": [{"table": 40}],
        "files": ["leak.md"],
    }
    if events is not None:
        record["events"] = events
    record.update(extra)
    return record


def workspace() -> dict[str, Any]:
    liquidity = [
        section("Front matter", 1, 1, text(2, "front")),
        section("Findings", 2, 3, text(4, "intro")),
        section("Bottom line", 3, 5, text(6, "Liquidity is adequate.\nBasis: filing.")),
        section("Key findings", 3, 8, text(9, "X" * 500)),
        section("Events: Wall", 3, 19, events_table(20), text(24, "note")),
        section("Chart data: Liquidity", 3, 28, table(30, ["Period", "Value"], ["2024", "1"])),
        section("Sources", 2, 40, text(41, "files")),
    ]
    return {
        "runs": {
            "run-a": {
                "folder": "northbridge",
                "issuerKey": "northbridge",
                "title": "Northbridge",
                "asOf": "2025-01-15",
                "pathway": "credit_snapshot",
                "files": ["every-file-of-the-run-folder.md"],
                "modules": {
                    "CP-2D": {"outputs": ["nb/old.md", "nb/liq.md"], "default": "nb/liq.md"},
                    "CP-2": {"outputs": ["nb/cp2.md"], "default": "nb/cp2.md"},
                    "CP-6": {"outputs": ["nb/cp6.md"], "default": "nb/cp6.md"},
                },
            }
        },
        "outputs": {
            "nb/liq.md": output(
                "nb/liq.md",
                "CP-2D",
                SHA_A,
                [{"table": 20, "lane": "Wall", "gap": None, "rows": 1, "files": []}],
                state={"established": True, "declared": "Declared"},
            ),
            # Listed but not the module's default: the reader marks it unselected and draws nothing.
            "nb/old.md": output(
                "nb/old.md", "CP-2D", SHA_B, [{"table": 20, "lane": "Wall", "gap": None}]
            ),
            # Selected but no event descriptors.
            "nb/cp2.md": output("nb/cp2.md", "CP-2", SHA_C, None),
            "nb/cp6.md": output("nb/cp6.md", "CP-6", SHA_D, []),
        },
        "handoffs": {
            SHA_A: liquidity,
            SHA_B: [section("Events: Wall", 3, 19, events_table(20))],
            SHA_C: [section("Findings", 2, 1, text(2, "C" * 500))],
            SHA_D: [section("Findings", 2, 1, text(2, "D" * 500))],
        },
    }


def keys_at_any_depth(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_at_any_depth(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_at_any_depth(v)}
    return set()


def test_the_payload_has_exactly_the_frozen_shape_and_values() -> None:
    assert calendar_payload(workspace(), "run-a") == {
        "folder": "northbridge",
        "asOf": "2025-01-15",
        "pathway": "credit_snapshot",
        "modules": {"CP-2D": {"outputs": ["nb/liq.md"], "default": "nb/liq.md"}},
        "outputs": {
            "nb/liq.md": {
                "id": "nb/liq.md",
                "module": "CP-2D",
                "sha256": SHA_A,
                "state": {"established": True},
                "events": [{"table": 20, "lane": "Wall", "gap": None}],
            }
        },
        "handoffs": {
            SHA_A: [
                section("Front matter", 1, 1),
                section("Findings", 2, 3),
                section("Bottom line", 3, 5, text(6, "Liquidity is adequate.\nBasis: filing.")),
                section("Events: Wall", 3, 19, events_table(20)),
            ]
        },
    }


def test_no_key_files_appears_at_any_depth_and_nothing_else_the_reader_ignores() -> None:
    payload = calendar_payload(workspace(), "run-a")
    assert "files" not in keys_at_any_depth(payload)
    assert keys_at_any_depth(payload).isdisjoint(
        {"label", "href", "summary", "charts", "run", "issuerKey", "title", "declared"}
    )
    assert "X" * 100 not in json.dumps(payload)
    json.dumps(payload)


def test_outputs_that_are_not_default_selected_or_have_no_events_are_absent() -> None:
    payload = calendar_payload(workspace(), "run-a")
    assert set(payload["outputs"]) == {"nb/liq.md"}
    assert set(payload["modules"]) == {"CP-2D"}
    assert set(payload["handoffs"]) == {SHA_A}  # B (unselected), C, D (no events) carry no handoff


def test_an_output_the_reader_would_skip_is_absent() -> None:
    ws = workspace()
    liq = ws["outputs"]["nb/liq.md"]
    ws["runs"]["run-a"]["modules"] = {
        "CP-2D": {"outputs": ["nb/liq.md"], "default": "nb/liq.md"},
        "CP-1": {"outputs": ["parse"], "default": "parse"},
        "CP-3": {"outputs": ["other-run"], "default": "other-run"},
        "CP-4": {"outputs": ["wrong-module"], "default": "wrong-module"},
        "CP-5": {"outputs": ["missing-record"], "default": "missing-record"},
        "CP-7": {"outputs": [], "default": "unlisted"},
    }
    events = [{"table": 20, "lane": "Wall", "gap": None}]
    ws["outputs"]["parse"] = output("parse", "CP-1", SHA_A, events, parseError="bad")
    ws["outputs"]["other-run"] = output("other-run", "CP-3", SHA_A, events, run="run-z")
    ws["outputs"]["wrong-module"] = output("wrong-module", "CP-2D", SHA_A, events)
    ws["outputs"]["unlisted"] = output("unlisted", "CP-7", SHA_A, events)
    payload = calendar_payload(ws, "run-a")
    assert list(payload["modules"]) == ["CP-2D"]
    assert list(payload["outputs"]) == [liq["id"]]


def test_a_module_order_is_kept_and_an_unset_run_on_the_output_is_accepted() -> None:
    ws = workspace()
    ws["runs"]["run-a"]["modules"] = {
        "CP-6": {"outputs": ["z"], "default": "z"},
        "CP-2D": {"outputs": ["nb/liq.md"], "default": "nb/liq.md"},
    }
    ws["outputs"]["z"] = output("z", "CP-6", SHA_B, [{"table": 20, "lane": "Wall", "gap": None}])
    del ws["outputs"]["z"]["run"]
    assert list(calendar_payload(ws, "run-a")["modules"]) == ["CP-6", "CP-2D"]


def test_descriptors_keep_table_lane_gap_only_and_a_stated_gap_is_kept_exactly() -> None:
    ws = workspace()
    ws["outputs"]["nb/liq.md"]["events"] = [
        {"table": 20, "lane": "Wall", "gap": "No dated events found.", "extra": 1},
        {"table": 0, "lane": "Cost"},
    ]
    assert calendar_payload(ws, "run-a")["outputs"]["nb/liq.md"]["events"] == [
        {"table": 20, "lane": "Wall", "gap": "No dated events found."},
        {"table": 0, "lane": "Cost"},
    ]


def test_state_is_carried_as_established_only_and_only_when_the_source_has_it() -> None:
    ws = workspace()
    ws["outputs"]["nb/liq.md"]["state"] = {"established": False, "declared": "x"}
    assert calendar_payload(ws, "run-a")["outputs"]["nb/liq.md"]["state"] == {"established": False}
    ws["outputs"]["nb/liq.md"]["state"] = {"established": None, "declared": "x"}
    assert calendar_payload(ws, "run-a")["outputs"]["nb/liq.md"]["state"] == {"established": None}
    del ws["outputs"]["nb/liq.md"]["state"]
    assert "state" not in calendar_payload(ws, "run-a")["outputs"]["nb/liq.md"]


def test_a_table_before_the_decider_is_kept_without_its_prose_and_a_context_section_is_empty() -> (
    None
):
    ws = workspace()
    ws["handoffs"][SHA_A] = [
        section("Events: Early", 2, 2, events_table(5), text(9, "prose")),
        section("Findings", 2, 12, text(13, "intro")),
        section("Bottom line", 3, 14, text(15, "Fine.")),
        section("Limitations", 3, 17, text(18, "L")),
    ]
    ws["outputs"]["nb/liq.md"]["events"] = [{"table": 5, "lane": "Early", "gap": None}]
    assert calendar_payload(ws, "run-a")["handoffs"][SHA_A] == [
        section("Events: Early", 2, 2, events_table(5)),
        section("Findings", 2, 12),
        section("Bottom line", 3, 14, text(15, "Fine.")),
    ]


# K5b amendment: D verbatim (it is what `blocked()` reads) and the skeletons before it.
def test_the_decider_keeps_every_block_even_tables_that_are_no_event_table() -> None:
    ws = workspace()
    other = table(30, ["Period", "Value"], ["2024", "1"])
    ws["handoffs"][SHA_A] = [
        section("Findings", 2, 1),
        section(
            "Bottom line", 3, 2, text(3, "Not assessable: no inputs."), other, events_table(20)
        ),
        section("Events: Wall", 3, 19, events_table(21)),
    ]
    ws["outputs"]["nb/liq.md"]["events"] = [{"table": 20, "lane": "Wall", "gap": None}]
    assert calendar_payload(ws, "run-a")["handoffs"][SHA_A] == [
        section("Findings", 2, 1),
        section(
            "Bottom line", 3, 2, text(3, "Not assessable: no inputs."), other, events_table(20)
        ),
    ]


def test_without_a_decider_only_sections_holding_an_event_table_are_kept() -> None:
    ws = workspace()
    ws["handoffs"][SHA_A] = [
        section("Findings", 2, 1, text(2, "prose")),
        section("Events: Wall", 2, 19, events_table(20), text(24, "note")),
        section("Sources", 2, 40, text(41, "s")),
    ]
    assert calendar_payload(ws, "run-a")["handoffs"][SHA_A] == [
        section("Events: Wall", 2, 19, events_table(20))
    ]


def test_a_table_sharing_a_descriptors_line_is_kept_wherever_it_sits() -> None:
    ws = workspace()
    again = table(20, ["Other", "Table"], ["x", "y"])
    ws["handoffs"][SHA_A] = [
        section("Findings", 2, 1),
        section("Events: Wall", 2, 19, events_table(20)),
        section("Appendix", 2, 50, text(51, "p"), again),
    ]
    assert calendar_payload(ws, "run-a")["handoffs"][SHA_A] == [
        section("Events: Wall", 2, 19, events_table(20)),
        section("Appendix", 2, 50, again),
    ]


def test_outputs_sharing_a_handoff_keep_the_union_of_their_event_tables() -> None:
    ws = workspace()
    ws["runs"]["run-a"]["modules"] = {
        "CP-2D": {"outputs": ["nb/liq.md"], "default": "nb/liq.md"},
        "CP-2": {"outputs": ["nb/cp2.md"], "default": "nb/cp2.md"},
    }
    ws["outputs"]["nb/cp2.md"] = output(
        "nb/cp2.md", "CP-2", SHA_A, [{"table": 30, "lane": "Cost", "gap": None}]
    )
    ws["handoffs"][SHA_A] = [
        section("Events: Wall", 2, 19, events_table(20)),
        section("Events: Cost", 2, 29, events_table(30)),
        section("Events: Rating", 2, 39, events_table(40)),
    ]
    assert calendar_payload(ws, "run-a")["handoffs"][SHA_A] == [
        section("Events: Wall", 2, 19, events_table(20)),
        section("Events: Cost", 2, 29, events_table(30)),
    ]


def test_a_missing_or_wholly_pruned_handoff_has_no_key() -> None:
    ws = workspace()
    ws["handoffs"][SHA_A] = [section("Findings", 2, 1, text(2, "prose"))]
    assert calendar_payload(ws, "run-a")["handoffs"] == {}
    del ws["handoffs"][SHA_A]
    assert calendar_payload(ws, "run-a")["handoffs"] == {}
    assert "nb/liq.md" in calendar_payload(ws, "run-a")["outputs"]


def test_a_run_without_as_of_or_pathway_gets_none_and_an_unknown_run_key_raises() -> None:
    ws = workspace()
    del ws["runs"]["run-a"]["asOf"]
    del ws["runs"]["run-a"]["pathway"]
    payload = calendar_payload(ws, "run-a")
    assert payload["asOf"] is None and payload["pathway"] is None
    with pytest.raises(KeyError):
        calendar_payload(ws, "no-such-run")


def test_the_workspace_is_not_mutated_and_a_run_with_no_event_output_is_empty() -> None:
    ws = workspace()
    before = copy.deepcopy(ws)
    calendar_payload(ws, "run-a")
    assert ws == before
    ws["runs"]["run-b"] = {
        "folder": "b",
        "asOf": None,
        "pathway": None,
        "modules": {"CP-6": {"outputs": ["nb/cp6.md"], "default": "nb/cp6.md"}},
    }
    assert calendar_payload(ws, "run-b") == {
        "folder": "b",
        "asOf": None,
        "pathway": None,
        "modules": {},
        "outputs": {},
        "handoffs": {},
    }


def test_a_non_positive_or_non_integer_table_selects_no_table() -> None:
    ws = workspace()
    ws["outputs"]["nb/liq.md"]["events"] = [
        {"table": 0, "lane": "Wall"},
        {"table": True, "lane": "Wall"},
        {"table": "20", "lane": "Wall"},
    ]
    ws["handoffs"][SHA_A] = [
        section("Findings", 2, 1),
        section("Events: Wall", 2, 19, table(1, EVENT_HEADERS, NORTHBRIDGE_ROW)),
    ]
    assert calendar_payload(ws, "run-a")["handoffs"] == {}


def test_library_index_serves_the_calendar_of_a_published_cp0_handoff(tmp_path: Path) -> None:
    """Through `_library_index`, over a layout published as tests/test_react_library_cards.py does,
    with the CP-0 handoff of proof/handoffs/CP-0.md parsed by the repo's own parser."""
    sections = parse_source((REPO / "proof" / "handoffs" / "CP-0.md").read_text(encoding="utf-8"))
    sha = "7" * 64
    out_id = "case/CP-0.md"
    run = {
        "folder": "case",
        "issuerKey": "issuer",
        "pathway": "credit_snapshot",
        "publicationVerified": True,
        "asOf": "2025-03-31",
        "files": ["every-file-of-the-run-folder.md"],
        "modules": {"CP-0": {"outputs": [out_id], "default": out_id}},
    }
    output = {
        "id": out_id,
        "module": "CP-0",
        "run": "case-key",
        "sha256": sha,
        "files": ["leak.md"],
        "events": [{"lane": "Sources", "table": 17, "gap": None}],
    }
    snapshot = {
        "catalogue": {"real": [{"id": "case", "files": ["a.md"]}]},
        "workspace": {
            "runs": {"case-key": run},
            "outputs": {out_id: output},
            "handoffs": {sha: sections},
        },
        "chips": {},
        "activity": {},
    }
    layout = Layout(tmp_path)
    library = layout.engine / "library"
    library.mkdir(parents=True)
    (library / "data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8"
    )
    reply = _library_index(layout).body
    calendar = reply["workspace"]["runs"]["case-key"]["calendar"]
    assert calendar["asOf"] == "2025-03-31"
    assert calendar["folder"] == "case"
    events = next(
        block
        for sec in calendar["handoffs"][sha]
        if sec["heading"] == "Events: Sources"
        for block in sec["blocks"]
    )
    assert events["line"] == 17
    assert events["rows"][0] == {
        "line": 19,
        "cells": [
            "2025-03-31",
            "day",
            "2024-11-07",
            "Synthetic note",
            "Scheduled \u2014 matures",
            "Filing p.1",
            "Wall",
        ],
    }
    assert "files" not in keys_at_any_depth(reply)
