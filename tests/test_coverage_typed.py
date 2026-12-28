"""Coverage's typed fields, older-run states and period groups (slice R15, T1a).

Expected values are written by hand from the proof handoffs (`proof/handoffs/*.md`) and from the
brief's answer key; none is derived from the code under test."""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from hypothesis import given
from hypothesis import strategies as st

from deploy_workflow.credit_os.store import handoff_parts
from deploy_workflow.inbox.layout import Layout
from react_frontend import _connected_reply, coverage, coverage_periods, coverage_typed

GAP = "Not supplied: not stated"
PROOF = Path(__file__).parent.parent / "proof" / "handoffs"


def _publication(
    issuers: list[tuple[str, str, str, list[str] | None]], *, strict: bool = False
) -> dict[str, Any]:
    """One run per (issuer key, module code, raw handoff text, requested modules)."""
    outputs: dict[str, Any] = {}
    handoffs: dict[str, Any] = {}
    runs: dict[str, Any] = {}
    real = []
    for key, code, raw_text, requested in issuers:
        raw = raw_text.encode()
        sections, problem, fields = handoff_parts(raw, strict)
        sha = hashlib.sha256(raw).hexdigest()
        output = {"id": f"{key}/{code}.md", "module": code, "run": key, "sha256": sha, **fields}
        if problem:
            output["parseError"] = problem
        outputs[output["id"]] = output
        handoffs[sha] = sections
        runs[key] = {
            "folder": key,
            "issuerKey": key,
            "pathway": None,
            "requested": requested,
            "modules": {code: {"outputs": [output["id"]], "default": output["id"]}},
        }
        real.append({"id": key, "name": key.title(), "date": "2026-03-31"})
    return {
        "catalogue": {"real": real},
        "workspace": {"runs": runs, "outputs": outputs, "handoffs": handoffs},
    }


def _proof(code: str) -> str:
    return (PROOF / f"{code}.md").read_text(encoding="utf-8")


def _facts(page: dict[str, Any], field: str) -> list[dict[str, Any]]:
    return [f for f in page["facts"] if f["field"] == field]


def test_typed_rows_keep_their_written_cells_and_a_gap_carries_its_reason() -> None:
    # G-29: S7 filled capex FY2023 in the proof, leaving no gap row, so the test supplies its own
    # gap row by restoring that one Coverage-data row to its pre-G-29 form.
    filled = "| capex | FY2023 | 80 | US$m | Cash flow statement |"
    gap_row = (
        "| capex | FY2023 | Not supplied: no capex is stated in the cash flow statement"
        " | US$m | Cash flow statement |"
    )
    proof = _proof("CP-1")
    assert proof.count(filled) == 1
    proof = proof.replace(filled, gap_row)
    page = coverage.coverage(_publication([("alpha", "CP-1", proof, None)]))
    assert page is not None
    [net] = [f for f in _facts(page, "cp-1/coverage-data/net-leverage") if f["period"] == "FY2024"]
    assert (net["text"], net["unit"], net["basis"], net["line"]) == (
        "2.25", "x", "Leverage table", 209,  # G-29: S7's bridge rows moved this row from 202
    )  # fmt: skip
    assert (net["gap"], net["output"]) == (False, "alpha/CP-1.md")
    assert net["row"] is None and net["typed"] is True and len(net["sha256"]) == 64
    [gap] = [f for f in _facts(page, "cp-1/coverage-data/capex") if f["period"] == "FY2023"]
    assert gap["gap"] is True and gap["at"] is None
    assert gap["reason"] == "no capex is stated in the cash flow statement"
    assert gap["text"] == "Not supplied: no capex is stated in the cash flow statement"
    fields = {f["id"]: f for f in page["fields"]}
    assert fields["cp-1/coverage-data/net-leverage"] == {
        "id": "cp-1/coverage-data/net-leverage", "module": "CP-1", "group": "Coverage data",
        "label": "net leverage", "kind": "number", "series": "period", "typed": True,
    }  # fmt: skip
    assert fields["cp-1/coverage-data/period-kind"]["kind"] == "text"
    assert fields["cp-1/coverage-data/fiscal-year-end"]["kind"] == "text"  # a date is no figure


def test_a_written_qualifier_is_kept_apart_from_the_field() -> None:
    cases = {
        "CP-2H": ("rating", "Example Ratings / Issuer", "B2"),
        "CP-3": ("rating", "Synthetic secured notes / Moody's", "Ba3"),
        "CP-4C": ("recovery", "Base / Senior unsecured notes", "37.50"),
        "CP-2A": ("stressed net leverage", "Control (unstressed)", "1.25"),
        "CP-4": (
            "blocker",
            "Continuing payment default",
            "Not supplied: current payment status is not evidenced",
        ),
    }  # fmt: skip
    for code, (base, qualifier, text) in cases.items():
        page = coverage.coverage(_publication([("alpha", code, _proof(code), None)]))
        assert page is not None, code
        found = [
            f
            for f in _facts(page, f"{code.lower()}/coverage-data/{base.replace(' ', '-')}")
            if f["qualifier"] == qualifier
        ]
        assert [f["text"] for f in found] == [text], code
        assert found[0]["row"] == qualifier and found[0]["written"].startswith(base), code
        record = next(f for f in page["fields"] if f["label"] == base and f["module"] == code)
        assert record["series"] == "row", code


def test_a_scenario_written_in_the_field_name_is_the_whole_field() -> None:
    page = coverage.coverage(_publication([("alpha", "CP-2G", _proof("CP-2G"), None)]))
    assert page is not None
    [base] = [
        f for f in _facts(page, "cp-2g/coverage-data/net-leverage-base") if f["period"] == "FY2026E"
    ]
    assert (base["text"], base["row"]) == ("1.23", None)


def test_an_unknown_field_name_is_counted_in_the_runs_issue_not_dropped_silently() -> None:
    raw = _proof("CP-1").replace("| cash | FY2023 |", "| mystery metric | FY2023 |", 1)
    page = coverage.coverage(_publication([("alpha", "CP-1", raw, None)]))
    assert page is not None
    cell = page["issuers"][0]["runs"][0]["cells"]["CP-1"]
    assert (cell["issue"], cell["unknownFields"]) == (True, 1)
    assert not [f for f in page["facts"] if f.get("written") == "mystery metric"]
    assert page["issuers"][0]["typed"]["CP-1"]["unknownFields"] == 1
    assert len(_facts(page, "cp-1/coverage-data/cash")) == 1  # only FY2024's remains


def test_states_stay_distinct_not_in_this_run_not_in_pathway_unreadable() -> None:
    older = "## Findings\n\n### Bottom line\n\nA call.\n"
    broken = _proof("CP-1").replace(
        "| Field | Period | Value | Unit | Basis |", "| Name | Period | Value | Unit | Basis |"
    )
    torn = _proof("CP-1").replace("| Field | Period | Value | Unit | Basis |", "| Field | Period |")
    unparsed = "Body before first heading\n" + _proof("CP-1")
    page = coverage.coverage(
        _publication(
            [
                ("old", "CP-1", older, ["CP-0", "CP-1"]),
                ("bad", "CP-1", broken, None),
                ("torn", "CP-1", torn, None),
                ("unparsed", "CP-1", unparsed, None),
                ("neat", "CP-1", _proof("CP-1"), ["CP-1"]),
            ]
        )
    )
    assert page is not None
    states = {i["key"]: i["typed"] for i in page["issuers"]}
    assert states["old"]["CP-1"] == {"state": "not in this run"}
    assert states["old"]["CP-1A"] == {"state": "not in pathway"}  # the plan did not ask for it
    assert states["old"]["CP-2"] == {"state": "not in pathway"}
    assert states["neat"]["CP-1"] == {"state": "typed"}
    assert states["bad"]["CP-1"]["state"] == "unreadable"
    assert states["bad"]["CP-1"]["reason"]
    assert states["torn"]["CP-1"]["state"] == "unreadable"
    assert states["torn"]["CP-1"]["reason"]
    assert states["unparsed"]["CP-1"] == {"state": "unreadable"}  # the parser could not read it
    assert states["bad"]["CP-2"] == {"state": "plan-unknown"}  # no recorded plan: no guess
    assert not [f for f in page["facts"] if f["issuer"] in ("bad", "torn") and f.get("typed")]
    bad_cell = next(i for i in page["issuers"] if i["key"] == "bad")["runs"][0]["cells"]["CP-1"]
    assert bad_cell["issue"] is True
    torn_cell = next(i for i in page["issuers"] if i["key"] == "torn")["runs"][0]["cells"]["CP-1"]
    assert torn_cell["issue"] is True
    # The asked-for module with no handoff is said so, not "not in pathway".
    asked = coverage.coverage(_publication([("old", "CP-1", older, ["CP-1", "CP-1A"])]))
    assert asked is not None and asked["issuers"][0]["typed"]["CP-1A"] == {"state": "no-handoff"}


def _older_chart_publication(heading: str) -> dict[str, Any]:
    table = {
        "type": "table",
        "line": 20,
        "headers": ["Period", heading, "Reporting unit", "Basis and limitation"],
        "rows": [{"line": 22, "cells": ["FY2024", "4.6", "x", "Basis."]}],
    }
    sha = "1" * 64
    output = {
        "id": "a/CP-1.md", "module": "CP-1", "run": "a", "sha256": sha,
        "charts": [{"title": "Leverage", "table": 20, "unit": "x", "columns": [1]}],
    }  # fmt: skip
    sections = [{"heading": "Chart data: leverage", "level": 3, "line": 19, "blocks": [table]}]
    run = {
        "folder": "a", "issuerKey": "a", "pathway": None,
        "modules": {"CP-1": {"outputs": ["a/CP-1.md"], "default": "a/CP-1.md"}},
    }  # fmt: skip
    return {
        "catalogue": {"real": [{"id": "a", "name": "A", "date": "2025-01-01"}]},
        "workspace": {
            "runs": {"a": run},
            "outputs": {output["id"]: output},
            "handoffs": {sha: sections},
        },
    }  # fmt: skip


def test_an_older_chart_fact_maps_to_a_typed_field_only_under_the_reported_heading() -> None:
    page = coverage.coverage(_older_chart_publication("Net debt / EBITDA"))
    assert page is not None
    [mapped] = _facts(page, "cp-1/coverage-data/net-leverage")
    assert (mapped["text"], mapped["period"], mapped["line"]) == ("4.6", "FY2024", 22)
    assert mapped["mappedFrom"] == "cp-1/leverage/net-debt-ebitda"
    assert len(_facts(page, "cp-1/leverage/net-debt-ebitda")) == 1  # the chart fact stays as read
    adjusted = coverage.coverage(_older_chart_publication("Net debt / adjusted EBITDA"))
    assert adjusted is not None
    assert not _facts(adjusted, "cp-1/coverage-data/net-leverage")  # an adjusted heading: no map


def test_the_exact_older_mapping_names_only_real_typed_fields() -> None:
    for module, base in coverage_typed.OLDER_CHART_TO_TYPED.values():
        assert base in coverage_typed.MODULE_FIELDS[module]


# --- Period groups (answer key from the brief and R15-8) -------------------------------------


def _typed_cp1(*periods: tuple[str, str | None, str | None]) -> str:
    """A CP-1 handoff whose typed table states each (label, kind, end); None is a gap."""
    rows = []
    for label, kind, end in periods:
        rows.append(f"| period kind | {label} | {kind or GAP} | text | Period table |")
        rows.append(f"| period end date | {label} | {end or GAP} | date | Period table |")
    return (
        "## Findings\n\n### Coverage data\n\n| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n" + "\n".join(rows) + "\n"
    )


def test_fiscal_years_ending_in_one_calendar_quarter_are_one_group() -> None:
    page = coverage.coverage(
        _publication(
            [
                ("a", "CP-1", _typed_cp1(("FY2024", "FY", "2024-09-28")), None),
                ("b", "CP-1", _typed_cp1(("FY2024", "FY", "2024-09-30")), None),
                ("c", "CP-1", _typed_cp1(("FY2024", "FY", "2024-12-31")), None),
                ("d", "CP-1", _typed_cp1(("LTM Sep-24", "LTM", "2024-09-30")), None),
                ("e", "CP-1", _typed_cp1(("FY2024", "FY", None)), None),
            ]
        )
    )
    assert page is not None
    groups = page["periodGroups"]["groups"]
    assert [(g["kind"], g["year"], g["quarter"]) for g in groups] == [
        ("FY", 2024, 4),
        ("FY", 2024, 3),
        ("LTM", 2024, 3),
    ]  # fmt: skip  (newest first)
    by_id = {g["id"]: g for g in groups}
    assert [m["issuer"] for m in by_id["FY/2024-Q3"]["members"]] == ["a", "b"]
    assert [m["issuer"] for m in by_id["LTM/2024-Q3"]["members"]] == ["d"]
    assert [m["issuer"] for m in by_id["FY/2024-Q4"]["members"]] == ["c"]
    assert by_id["FY/2024-Q3"]["label"] == "FY · Q3-24 (2 issuers)"
    assert by_id["LTM/2024-Q3"]["label"] == "LTM · Q3-24 (1 issuer)"
    assert "note" not in by_id["FY/2024-Q3"]  # ends Sep-24 and Sep-24: one month
    left = page["periodGroups"]["leftOut"]
    assert [(x["issuer"], x["period"], x["reason"]) for x in left] == [
        ("e", "FY2024", "end date not stated")
    ]
    assert page["periodGroups"]["opens"] == "FY/2024-Q3"  # two issuers beat one


def test_the_label_form_and_the_note_for_ends_in_different_months() -> None:
    held = {
        f"i{n}": (f"I{n}", [coverage_periods.Period("LTM", "LTM", date(2024, 9, 30))])
        for n in range(7)
    }
    [group] = coverage_periods.groups(held)
    assert group["label"] == "LTM · Q3-24 (7 issuers)"
    mixed = {
        "a": ("A", [coverage_periods.Period("FY2024", "FY", date(2024, 7, 31))]),
        "b": ("B", [coverage_periods.Period("FY2024", "FY", date(2024, 9, 30))]),
    }
    [together] = coverage_periods.groups(mixed)
    assert together["note"] == "ends Jul-24 to Sep-24"
    assert together["label"] == "FY · Q3-24 (2 issuers)"


def test_the_opening_group_has_most_issuers_and_a_tie_goes_to_the_newest() -> None:
    def one(name: str, kind: str, end: date) -> tuple[str, list[coverage_periods.Period]]:
        return name, [coverage_periods.Period("P", kind, end)]

    tied = coverage_periods.groups(
        {"a": one("A", "FY", date(2024, 3, 31)), "b": one("B", "FY", date(2024, 12, 31))}
    )
    assert coverage_periods.opening(tied) == "FY/2024-Q4"
    bigger = coverage_periods.groups(
        {
            "a": one("A", "FY", date(2024, 3, 31)),
            "b": one("B", "FY", date(2024, 3, 30)),
            "c": one("C", "FY", date(2024, 12, 31)),
        }
    )
    assert coverage_periods.opening(bigger) == "FY/2024-Q1"
    assert coverage_periods.opening([]) is None


def test_a_fact_joins_a_group_only_when_its_period_is_one_of_the_issuers_labels() -> None:
    cp1 = (
        "## Findings\n\n### Coverage data\n\n| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| period kind | FY2024 | FY | text | P |\n"
        "| period end date | FY2024 | 2024-09-30 | date | P |\n"
        "| revenue | FY2024 | 2250 | US$m | R |\n| revenue | FY 2024 | 2250 | US$m | R |\n"
        "| revenue | YTD Jun-25 | 1000 | US$m | R |\n"
    )
    page = coverage.coverage(_publication([("a", "CP-1", cp1, None)]))
    assert page is not None
    revenue = {f["period"]: f.get("group") for f in _facts(page, "cp-1/coverage-data/revenue")}
    assert revenue == {"FY2024": "FY/2024-Q3", "FY 2024": None, "YTD Jun-25": None}


def test_ytd_pytd_and_pf_are_never_grouped_and_say_so() -> None:
    page = coverage.coverage(
        _publication(
            [
                (
                    "a",
                    "CP-1",
                    _typed_cp1(("YTD", "YTD", "2025-06-30"), ("PF", "PF", "2025-06-30")),
                    None,
                ),
                ("b", "CP-1", _typed_cp1(("FY2024", None, "2024-09-30")), None),
            ]
        )
    )
    assert page is not None
    assert page["periodGroups"]["groups"] == []
    assert [(x["issuer"], x["period"], x["reason"]) for x in page["periodGroups"]["leftOut"]] == [
        ("a", "YTD", "YTD periods are not grouped"),
        ("a", "PF", "PF periods are not grouped"),
        ("b", "FY2024", "period kind not stated"),
    ]


def test_an_older_run_takes_its_kind_from_the_label_and_its_end_from_the_period_table() -> None:
    older = (
        "## Findings\n\n### Period table\n\n| Period | Start | End |\n| --- | --- | --- |\n"
        "| FY2023 | 2022-10-01 | 2023-09-30 |\n| FY2024 | 2023-10-01 | 2024-09-30 |\n"
        "| Latest | 2024-10-01 | 2025-03-31 |\n| LTM Mar-25 | 2024-04-01 | Not supplied: x |\n"
    )
    page = coverage.coverage(
        _publication([("a", "CP-1", older, None), ("b", "CP-1", "## Findings\n\nNothing.\n", None)])
    )
    assert page is not None
    groups = page["periodGroups"]["groups"]
    assert [(m["period"], m["end"]) for g in groups for m in g["members"]] == [
        ("FY2024", "2024-09-30"), ("FY2023", "2023-09-30"),
    ]  # fmt: skip
    left = [(x["issuer"], x["period"], x["reason"]) for x in page["periodGroups"]["leftOut"]]
    assert left == [
        ("a", "Latest", "period kind not stated"),
        ("a", "LTM Mar-25", "end date not stated"),
        ("b", None, "end date not stated"),
    ]


def test_label_kinds_by_prefix() -> None:
    kinds = {
        "FY2024": "FY", "LTM Mar-25": "LTM", "Q3 2024": "Q", "H1 2024": "H", "9M24": "9M",
        "YTD Jun-25": "YTD", "PYTD Jun-24": "PYTD", "PF 2024": "PF", "Latest": None, "FYE": None,
    }  # fmt: skip
    assert {label: coverage_periods.label_kind(label) for label in kinds} == kinds


@given(st.dates(min_value=date(1990, 1, 1), max_value=date(2060, 12, 31)))
def test_the_group_is_the_calendar_quarter_of_the_end_date(end: date) -> None:
    [group] = coverage_periods.groups({"a": ("A", [coverage_periods.Period("P", "FY", end)])})
    assert (group["year"], group["quarter"]) == (end.year, (end.month + 2) // 3)
    assert group["id"] == f"FY/{end.year}-Q{(end.month + 2) // 3}"


# --- Reply and service ------------------------------------------------------------------------


def test_the_reply_carries_a_null_market_and_the_threaded_keywords_are_optional(
    tmp_path: Path,
) -> None:
    layout = Layout(tmp_path)
    library = layout.engine / "library"
    library.mkdir(parents=True)
    snapshot = {
        **_publication([("a", "CP-1", _proof("CP-1"), None)]),
        "chips": {},
        "activity": {},
    }
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
    url = urlsplit("/connected/coverage")
    plain = _connected_reply(layout, url, {}, {})
    threaded = _connected_reply(layout, url, {}, {}, None, market_desk=None, signal_root=None)
    assert plain is not None and threaded is not None
    assert plain.body == threaded.body and plain.body["market"] is None
    assert "periodGroups" in plain.body


def test_the_reply_does_not_change_the_shared_publication() -> None:
    publication = _publication([("a", "CP-1", _proof("CP-1"), None)])
    before = copy.deepcopy(publication)
    coverage.coverage(publication)
    assert publication == before


def _period_table_cp1(heading: str | None, *, extra: str = "") -> str:
    head = f"### {heading}\n\n" if heading else ""
    return (
        f"## Findings\n\n### T4.2 Entity period key\n\n{head}"
        "| Period | Start | End |\n| --- | --- | --- |\n"
        "| FY2024 | 2023-10-01 | 2024-09-30 |\n" + extra
    )


def _ends(page: dict[str, Any]) -> list[tuple[str, str]]:
    return [(m["period"], m["end"]) for g in page["periodGroups"]["groups"] for m in g["members"]]


def test_an_older_period_table_is_found_under_any_heading_or_none() -> None:
    for heading in ("Statement periods", "Period coverage", None, "Period table"):
        page = coverage.coverage(_publication([("a", "CP-1", _period_table_cp1(heading), None)]))
        assert page is not None
        assert _ends(page) == [("FY2024", "2024-09-30")], heading


def test_two_non_preferred_period_tables_are_ambiguous_but_a_preferred_one_wins() -> None:
    two = (
        _period_table_cp1("Statement periods")
        + "\n### Other\n\n"
        + ("| Period | Start | End |\n| --- | --- | --- |\n| FY2023 | 2022-10-01 | 2023-09-30 |\n")
    )
    page = coverage.coverage(_publication([("a", "CP-1", two, None)]))
    assert page is not None
    assert page["periodGroups"]["groups"] == []
    assert [x["reason"] for x in page["periodGroups"]["leftOut"]] == ["period table ambiguous"]
    preferred = two.replace("### Statement periods", "### Period table")
    page = coverage.coverage(_publication([("a", "CP-1", preferred, None)]))
    assert page is not None
    assert _ends(page) == [("FY2024", "2024-09-30")]


def test_an_unreadable_typed_table_falls_back_to_the_period_table() -> None:
    text = (
        "## Findings\n\n### Coverage data\n\n| Field | Period | Value |\n| --- | --- | --- |\n"
        "| revenue | FY2024 | 1 |\n\n" + _period_table_cp1("Period table").split("\n\n", 1)[1]
    )
    page = coverage.coverage(_publication([("a", "CP-1", text, None)]))
    assert page is not None
    assert page["issuers"][0]["typed"]["CP-1"]["state"] == "unreadable"
    assert _ends(page) == [("FY2024", "2024-09-30")]


def test_a_period_written_label_slash_end_joins_only_when_the_end_matches() -> None:
    cp1 = (
        "## Findings\n\n### Coverage data\n\n| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| period kind | FY2024 | FY | text | P |\n"
        "| period end date | FY2024 | 2024-12-31 | date | P |\n"
        "| revenue | FY2024 / 2024-12-31 | 1 | US$m | R |\n"
        "| revenue | FY2024 / 2024-06-30 | 2 | US$m | R |\n"
        "| revenue | Nine months ended 2024-12-31 | 3 | US$m | R |\n"
    )
    page = coverage.coverage(_publication([("a", "CP-1", cp1, None)]))
    assert page is not None
    got = {f["period"]: f.get("group") for f in _facts(page, "cp-1/coverage-data/revenue")}
    assert got == {
        "FY2024 / 2024-12-31": "FY/2024-Q4",
        "FY2024 / 2024-06-30": None,
        "Nine months ended 2024-12-31": None,
    }


def test_a_figure_with_one_leading_plus_is_the_same_positive_number_r15_33() -> None:
    cases = {
        "+1.70": 1.7,
        "+1,094": 1094.0,
        "+0": 0.0,
        "-1.70": -1.7,
        "1.70": 1.7,
        "+": None,
        "++1": None,
        "+-1": None,
        "-+1": None,
        "+ 1": None,
        "": None,
    }
    assert {text: coverage_typed.number(text) for text in cases} == cases


def test_a_signed_headroom_fact_keeps_its_written_text_and_is_read_as_the_number_r15_33() -> None:
    raw = _proof("CP-1").replace(
        "| net leverage | FY2024 | 2.25 | x |", "| net leverage | FY2024 | +1.70 | x |"
    )
    assert "+1.70" in raw
    page = coverage.coverage(_publication([("alpha", "CP-1", raw, None)]))
    assert page is not None
    [net] = [f for f in _facts(page, "cp-1/coverage-data/net-leverage") if f["period"] == "FY2024"]
    assert (net["text"], net["at"], net["gap"]) == ("+1.70", 1.7, False)


def test_an_unreadable_cp1_table_with_no_period_table_is_left_out_as_unreadable() -> None:
    head = (
        "## Findings\n\n### Coverage data\n\n| Name | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
    )
    for row in ("| revenue | FY2024 | 10 | m | x |\n", "| revenue | FY2024 | 10 |\n"):
        page = coverage.coverage(_publication([("a", "CP-1", head + row, None)]))
        assert page is not None
        left = page["periodGroups"]["leftOut"]
        assert [x["reason"] for x in left] == ["CP-1 Coverage data table unreadable"]
