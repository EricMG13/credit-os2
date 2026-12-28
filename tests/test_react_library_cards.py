"""C1-008: compact cards preserve designated module prose and its exact provenance."""

from __future__ import annotations

import json
from typing import Any

import pytest

from deploy_workflow.inbox.layout import Layout
from react_frontend import _library_index, library_cards


def publication(
    tmp_path: Any,
    candidates: list[tuple[str, str]],
    pathway: str = "credit_snapshot",
    requested: list[str] | None = None,
) -> Layout:
    layout = Layout(tmp_path)
    workspace: dict[str, Any] = {"runs": {}, "outputs": {}, "handoffs": {}}
    modules = {}
    for index, (code, text) in enumerate(candidates):
        output = f"case/{code}.md"
        sha = str(index + 1) * 64
        modules[code] = {"outputs": [output], "default": output}
        workspace["outputs"][output] = {
            "id": output,
            "module": code,
            "run": "case-key",
            "sha256": sha,
        }
        workspace["handoffs"][sha] = [
            {"heading": "Findings", "level": 2, "line": 1, "blocks": []},
            {
                "heading": "Bottom line",
                "level": 3,
                "line": 2,
                "blocks": [
                    {"type": "text", "line": 3, "end": 4, "text": text},
                ],
            },
            {
                "heading": "Key findings",
                "level": 3,
                "line": 5,
                "blocks": [
                    {"type": "text", "line": 6, "end": 6, "text": "X" * 100_000},
                ],
            },
        ]
    workspace["runs"]["case-key"] = {
        "folder": "case",
        "issuerKey": "issuer",
        "pathway": pathway,
        "publicationVerified": True,
        "modules": modules,
        **({} if requested is None else {"requested": requested}),
    }
    snapshot = {"catalogue": {"real": []}, "workspace": workspace, "chips": {}, "activity": {}}
    library = layout.engine / "library"
    library.mkdir(parents=True)
    (library / "data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8"
    )
    return layout


def test_card_lead_keeps_exact_paragraph_basis_and_source_identity(tmp_path: Any) -> None:
    text = "Debt is USD 3,105m; cover is 2.67x.\nBasis: filing.txt, p. 2."
    reply = _library_index(publication(tmp_path, [("CP-2", text)]))
    assert reply.body["workspace"]["runs"]["case-key"]["lead"] == {
        "module": "CP-2",
        "output": "case/CP-2.md",
        "sha256": "1" * 64,
        "line": 3,
        "text": text,
    }
    assert len(json.dumps(reply.body)) < 2000
    assert "X" * 100 not in json.dumps(reply.body)


@pytest.mark.parametrize(
    ("candidates", "pathway", "expected"),
    [
        ([("CP-2", "Fundamental view."), ("CP-6", "Committee view.")], "credit_snapshot", "CP-2"),
        (
            [("CP-6", "Not assessable: no inputs."), ("CP-2", "Credit view.")],
            "credit_snapshot",
            "CP-2",
        ),
        ([("CP-L10", "Snapshot view."), ("CP-2", "Credit view.")], "short_snapshot", "CP-L10"),
        ([("CP-1B", "Earnings view.")], "earnings_update", "CP-1B"),
        (
            [("CP-L10", "Screening view."), ("CP-2", "Credit view.")],
            "credit_screening",
            "CP-L10",
        ),
    ],
)
def test_card_lead_uses_the_pathways_verified_analytical_owner(
    tmp_path: Any,
    candidates: list[tuple[str, str]],
    pathway: str,
    expected: str,
) -> None:
    reply = _library_index(publication(tmp_path, candidates, pathway))
    assert reply.body["workspace"]["runs"]["case-key"]["lead"]["module"] == expected


@pytest.mark.parametrize(
    ("requested", "candidates", "expected"),
    [
        # Covenant Capacity: the last planned module with a usable Bottom line.
        (["CP-0", "CP-1", "CP-4", "CP-8"], [("CP-1", "Base."), ("CP-4", "Covenant view.")], "CP-4"),
        # Governance and ESG: CP-2E is last in planned order; CP-1A leads when CP-2E has none.
        (
            ["CP-0", "CP-1", "CP-1A", "CP-2E"],
            [("CP-1A", "Business view."), ("CP-2E", "Rates view.")],
            "CP-2E",
        ),
        (["CP-0", "CP-1", "CP-1A", "CP-2E"], [("CP-1A", "Business view.")], "CP-1A"),
        (
            ["CP-0", "CP-1", "CP-1A", "CP-2E"],
            [("CP-2E", "Not assessable: no inputs."), ("CP-1A", "Business view.")],
            "CP-1A",
        ),
        # CP-2 leads whenever it delivered a usable entry.
        (
            ["CP-0", "CP-1", "CP-1A", "CP-2", "CP-3", "CP-5", "CP-6"],
            [("CP-6", "Committee view."), ("CP-2", "Credit view.")],
            "CP-2",
        ),
        # CP-0 and CP-5 never lead; a decision module's passage is never a card's lead.
        (
            ["CP-0", "CP-1", "CP-5", "CP-6"],
            [
                ("CP-0", "Sources."),
                ("CP-1", "Base."),
                ("CP-5", "Evidence."),
                ("CP-6", "Committee."),
            ],
            "CP-1",
        ),
    ],
)
def test_card_lead_of_a_custom_run_is_cp2_else_the_last_planned_module_with_a_usable_view(
    tmp_path: Any, requested: list[str], candidates: list[tuple[str, str]], expected: str
) -> None:
    layout = publication(tmp_path, candidates, "custom", requested)
    assert (
        _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"]["module"] == expected
    )


def test_card_lead_of_a_custom_run_with_only_excluded_modules_is_none(tmp_path: Any) -> None:
    held = [("CP-0", "Sources."), ("CP-5", "Evidence."), ("CP-6", "Committee view.")]
    layout = publication(tmp_path, held, "custom", ["CP-0", "CP-5", "CP-6"])
    assert _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"] is None


def test_earnings_output_does_not_lead_another_pathway(tmp_path: Any) -> None:
    reply = _library_index(publication(tmp_path, [("CP-1B", "Earnings view.")]))
    assert reply.body["workspace"]["runs"]["case-key"].get("lead") is None


def test_report_metadata_marks_declared_not_assessable_without_changing_delivery(
    tmp_path: Any,
) -> None:
    from react_frontend import _report_entries

    layout = publication(
        tmp_path, [("CP-2", "Credit view."), ("CP-6", "Not assessable: no inputs.")]
    )
    raw = (layout.engine / "library" / "data.js").read_text()
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["catalogue"]["real"] = [{"id": "case", "name": "Issuer", "date": "2026-03-31"}]
    metadata = _report_entries(snapshot)["case"]
    assert metadata["not_assessable"] == ["CP-6"]
    assert "delivered_with_gaps" not in metadata
    assert metadata["id"] == "case"
    assert metadata["pathway"] == "credit_snapshot"
    assert _report_entries(None) == {}


def test_report_entries_marks_delivered_with_gaps_excluding_not_assessable(
    tmp_path: Any,
) -> None:
    from react_frontend import _report_entries

    layout = publication(
        tmp_path,
        [
            ("CP-0", "Clean sources."),
            ("CP-1", "Chart gap view."),
            ("CP-2", "Restricted view."),
            ("CP-3", "Draft only view."),
            ("CP-6", "Not assessable: inputs missing."),
        ],
    )
    raw = (layout.engine / "library" / "data.js").read_text()
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["catalogue"]["real"] = [{"id": "case", "name": "Issuer", "date": "2026-03-31"}]
    outputs = snapshot["workspace"]["outputs"]
    outputs["case/CP-1.md"]["chartGaps"] = [
        {"heading": "Chart data: EBITDA bridge", "gap": "missing"}
    ]
    outputs["case/CP-2.md"]["state"] = {"declared": "Restricted", "established": True}
    outputs["case/CP-3.md"]["state"] = {"declared": "Draft Only", "established": True}
    # Blocked/not-assessable modules stay in not_assessable only, never delivered_with_gaps.
    outputs["case/CP-6.md"]["chartGaps"] = [{"heading": "Chart data: Peer range", "gap": "missing"}]
    metadata = _report_entries(snapshot)["case"]
    assert metadata["not_assessable"] == ["CP-6"]
    assert metadata["delivered_with_gaps"] == ["CP-1", "CP-2", "CP-3"]


def test_card_never_uses_another_runs_or_unselected_output(tmp_path: Any) -> None:
    layout = publication(tmp_path, [("CP-6", "Committee view."), ("CP-2", "Current credit view.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    output = snapshot["workspace"]["outputs"]["case/CP-2.md"]
    output["run"] = "other-key"
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    assert _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"] is None
    output["run"] = "case-key"
    snapshot["workspace"]["runs"]["case-key"]["modules"]["CP-2"]["default"] = None
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    assert _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"] is None


def test_card_does_not_draw_a_bottom_line_from_an_audit_section(tmp_path: Any) -> None:
    layout = publication(tmp_path, [("CP-2", "Audit words only.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["workspace"]["handoffs"]["1" * 64][0]["heading"] = "Request"
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    assert _library_index(layout).body["workspace"]["runs"]["case-key"].get("lead") is None


def test_blocked_metadata_follows_the_readers_first_nonempty_level_three_rule(
    tmp_path: Any,
) -> None:
    from react_frontend import _report_entries

    layout = publication(tmp_path, [("CP-6", "Not assessable: no inputs.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["catalogue"]["real"] = [{"id": "case", "name": "Issuer", "date": "2026-03-31"}]
    snapshot["workspace"]["handoffs"]["1" * 64][:0] = [
        {"heading": "Request", "level": 2, "line": 1, "blocks": []},
        {
            "heading": "Inputs",
            "level": 3,
            "line": 2,
            "blocks": [
                {"type": "text", "line": 3, "end": 3, "text": "Source inputs."},
            ],
        },
    ]
    assert "not_assessable" not in _report_entries(snapshot)["case"]
    snapshot["workspace"]["outputs"]["case/CP-6.md"]["state"] = {"established": False}
    assert _report_entries(snapshot)["case"]["not_assessable"] == ["CP-6"]


def test_reader_visible_uses_bounded_pure_string_cache_without_changing_rules() -> None:
    cache_fn = library_cards._reader_visible_text
    assert hasattr(cache_fn, "cache_info")
    assert cache_fn.cache_info().maxsize == 2048
    cache_fn.cache_clear()

    cases = [
        ("Leverage is stable at 3.2x.", True),
        ("Debt is USD 3,105m; cover is 2.67x.\nBasis: filing.txt, p. 2.", True),
        ("Leverage is stable at 3.2x. [CP-1, p. 2]", True),
        ("Module status: skipped due to missing inputs.", False),
        ("Run SKILL check before accepting output.", False),
        ("Cash flow is missing (G1) across Q4.", False),
        ("2.5x (G1) remains well above the covenant floor.", True),
        ("Debt schedule reported on p. 14.", False),
        ("Coverage improved over 4 pp year-on-year.", True),
        ("Summary appears on the front page.", True),
    ]
    for _ in range(2):
        for text, expected in cases:
            assert library_cards._reader_visible({"text": text}) is expected

    info = cache_fn.cache_info()
    assert info.misses == len(cases)
    assert info.hits >= len(cases)


@pytest.mark.parametrize(
    "state",
    [
        {"declared": "Blocked"},
        {"declared": "Blocked", "established": None},
        {"declared": "Blocked", "established": True},
        {"established": False},
    ],
)
def test_blocked_state_marks_output_blocked_even_when_bottom_line_is_not_prefixed(
    tmp_path: Any, state: dict[str, object]
) -> None:
    from react_frontend.library_cards import _blocked

    layout = publication(tmp_path, [("CP-2", "Revenue grew 5%.")])
    raw = (layout.engine / "library" / "data.js").read_text(encoding="utf-8")
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    output = snapshot["workspace"]["outputs"]["case/CP-2.md"]
    output["state"] = state
    sections = snapshot["workspace"]["handoffs"][output["sha256"]]
    assert _blocked(output, sections) is True


def test_lead_summary_handles_null_state_without_attribute_error(tmp_path: Any) -> None:
    from react_frontend.library_cards import lead_summary

    layout = publication(tmp_path, [("CP-2", "Revenue grew 5%.")])
    raw = (layout.engine / "library" / "data.js").read_text(encoding="utf-8")
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["workspace"]["outputs"]["case/CP-2.md"]["state"] = None
    lead = lead_summary(
        snapshot["workspace"], snapshot["workspace"]["runs"]["case-key"], "case-key"
    )
    assert lead is not None
    assert lead["module"] == "CP-2"
    assert lead["text"] == "Revenue grew 5%."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("From /Users/analyst/secret/report", False),
        ("From \\\\fileserver\\share\\draft", False),
        ("From C:\\work\\credit\\memo", False),
        ("See https://internal.corp/admin/run/123", False),
        ("See www.internal.example/filing", False),
        ("From ../filings/draft", False),
        ("From /archive/quarter/report", False),
        ("From C:/work/credit/memo", False),
        ("Debt/EBITDA was 4.20x.", True),
        ("CP-backed liquidity remains solid.", True),
    ],
)
def test_reader_visible_filters_addresses_but_keeps_cp_backed_prose(
    text: str, expected: bool
) -> None:
    library_cards._reader_visible_text.cache_clear()
    assert library_cards._reader_visible_text(text) is expected


def test_lead_summary_and_not_assessable_handle_missing_sha256() -> None:
    plain_workspace: dict[str, Any] = {
        "outputs": {
            "out1": {"module": "CP-2", "id": "out1"},
        },
        "handoffs": {},
    }
    record: dict[str, Any] = {
        "pathway": "credit_snapshot",
        "modules": {"CP-2": {"outputs": ["out1"], "default": "out1"}},
    }
    assert library_cards.lead_summary(plain_workspace, record, "case-key") is None

    error_workspace: dict[str, Any] = {
        "outputs": {
            "out1": {"module": "CP-2", "id": "out1", "parseError": "bad"},
        },
        "handoffs": {},
    }
    assert library_cards.lead_summary(error_workspace, record, "case-key") is None
    assert library_cards.not_assessable_modules(error_workspace, record, "case-key") == ["CP-2"]


def test_index_carries_secured_leverage_from_the_cp1_handoff_and_none_without_it(
    tmp_path: Any,
) -> None:
    from deploy_workflow.owners.cpos_launch_tables import COVERAGE_COLUMNS, COVERAGE_HEADING

    reason = "debt stack gives cumulative leverage by instrument"
    cells = [
        ["secured leverage", period, f"Not supplied: {reason}", "x", "Debt stack table"]
        for period in ("FY2023", "FY2024")
    ]
    layout = publication(tmp_path, [("CP-1", "Leverage view."), ("CP-2", "Other.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text(encoding="utf-8").split("=", 1)[1].rstrip(";"))
    table = {
        "type": "table",
        "headers": list(COVERAGE_COLUMNS),
        "rows": [{"cells": row, "line": 186 + 17 * i} for i, row in enumerate(cells)],
    }
    snapshot["workspace"]["handoffs"]["1" * 64].append(
        {"heading": COVERAGE_HEADING, "level": 3, "line": 9, "blocks": [table]}
    )
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    run = _library_index(layout).body["workspace"]["runs"]["case-key"]
    assert run["securedLeverage"] == {
        "key": "secured_leverage",
        "period": "FY2024",
        "unit": "x",
        "gap": reason,
        "line": 203,
        "source": {"output": "case/CP-1.md", "sha256": "1" * 64},
    }
    del snapshot["workspace"]["runs"]["case-key"]["modules"]["CP-1"]
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    assert "securedLeverage" not in _library_index(layout).body["workspace"]["runs"]["case-key"]


@pytest.mark.parametrize(
    ("damage", "reason"),
    [("parse", "CP-1 output could not be read"), ("handoff", "CP-1 handoff missing")],
)
def test_unreadable_cp1_is_a_secured_leverage_gap_not_none(
    tmp_path: Any, damage: str, reason: str
) -> None:
    layout = publication(tmp_path, [("CP-1", "Leverage view.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text(encoding="utf-8").split("=", 1)[1].rstrip(";"))
    workspace = snapshot["workspace"]
    if damage == "parse":
        workspace["outputs"]["case/CP-1.md"]["parseError"] = "bad"
    else:
        workspace["handoffs"].clear()
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    run = _library_index(layout).body["workspace"]["runs"]["case-key"]
    assert run["securedLeverage"] == {
        "key": "secured_leverage",
        "period": None,
        "unit": None,
        "gap": reason,
    }
