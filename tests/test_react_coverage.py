"""Coverage reads a synthetic admitted publication; every expected value is written by hand."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from deploy_workflow import http_base
from deploy_workflow.credit_os.store import handoff_parts
from deploy_workflow.inbox.layout import Layout
from react_frontend import _app_page, _connected_reply, coverage

LEVERAGE = {
    "type": "table",
    "line": 20,
    "headers": [
        "Period",
        "Total debt / EBITDA",
        "Net debt / EBITDA",
        "Reporting unit",
        "Basis and limitation",
    ],
    "rows": [
        {"line": 22, "cells": ["FY2023", "5.1", "4.6", "x", "Issuer-adjusted EBITDA."]},
        {
            "line": 23,
            "cells": [
                "FY2024",
                "4.8",
                "Not supplied: cash not stated",
                "x",
                "Issuer-adjusted EBITDA.",
            ],
        },
    ],
}
HEADROOM = {
    "type": "table",
    "line": 30,
    "headers": [
        "Test",
        "Threshold",
        "Current",
        "Headroom",
        "Direction",
        "Reporting unit",
        "Basis and limitation",
    ],
    "rows": [
        {
            "line": 32,
            "cells": [
                "Net leverage",
                "6.50",
                "4.80",
                "1.70x",
                "Passes below",
                "x",
                "Credit agreement basis.",
            ],
        },
    ],
}
SUMMARY = {
    "bottomLine": "Leverage is falling.",
    "confidence": "Medium",
    "limitation": "One year of data.",
    "line": 8,
    "findings": [
        {
            "finding": "Cash covers 2026.",
            "impact": "Lower refinancing risk",
            "confidence": "High",
            "line": 12,
        }
    ],
}


def _output(code: str, run: str, sha: str, **fields: Any) -> dict[str, Any]:
    return {"id": f"{run}/{code}.md", "module": code, "run": run, "sha256": sha, **fields}


def _snapshot() -> dict[str, Any]:
    outputs = [
        _output(
            "CP-1",
            "a1",
            "1" * 64,
            charts=[{"title": "Leverage", "table": 20, "unit": "x", "columns": [1, 2]}],
            chartGaps=[{"title": "Debt stack", "table": 40, "gap": ["no ranking"]}],
            state={"established": None},
        ),
        _output("CP-2", "a1", "2" * 64, summary=SUMMARY, state={"established": True}),
        _output(
            "CP-4",
            "a1",
            "3" * 64,
            charts=[
                {
                    "title": "Covenant headroom",
                    "table": 30,
                    "kind": "bullet",
                    "label": [0],
                    "unit": "x",
                    "columns": [1, 2],
                }
            ],
        ),
        _output("CP-6", "a1", "4" * 64, state={"established": False}),
        _output("CP-5", "a1", "5" * 64, parseError="Malformed table at line 3"),
        _output("CP-2H", "a1", "6" * 64),  # a Deep module, outside Full's columns
        _output("CP-1", "b1", "7" * 64),
    ]
    handoffs = {
        "1" * 64: [
            {
                "heading": "Chart data: leverage",
                "level": 3,
                "line": 19,
                "blocks": [copy.deepcopy(LEVERAGE)],
            }
        ],
        "3" * 64: [
            {
                "heading": "Chart data: covenant headroom",
                "level": 3,
                "line": 29,
                "blocks": [copy.deepcopy(HEADROOM)],
            }
        ],
    }

    def run(key: str, issuer: str, pathway: str | None, requested: Any) -> dict[str, Any]:
        mine = [o for o in outputs if o["run"] == key]
        return {
            "folder": f"folder-{key}",
            "issuerKey": issuer,
            "pathway": pathway,
            "requested": requested,
            "sector": "Aerospace" if issuer == "alpha" else None,
            "modules": {o["module"]: {"outputs": [o["id"]], "default": o["id"]} for o in mine},
        }

    return {
        "catalogue": {
            "real": [
                {"id": "folder-a1", "name": "Alpha plc", "date": "2026-03-31"},
                {"id": "folder-b1", "name": "beta SA", "date": "2025-12-31"},
            ]
        },
        "workspace": {
            "runs": {
                "a1": run(
                    "a1", "alpha", "credit_snapshot", ["CP-0", "CP-1", "CP-2", "CP-4", "CP-6"]
                ),
                "b1": run("b1", "beta", "short_snapshot", None),
                "hidden": {
                    "folder": "not-listed",
                    "issuerKey": "gamma",
                    "pathway": None,
                    "modules": {},
                },
            },
            "outputs": {o["id"]: o for o in outputs},
            "handoffs": handoffs,
        },
    }


def test_nothing_published_is_none() -> None:
    assert coverage.coverage(None) is None


def test_the_fixed_columns_are_the_full_assessments_seventeen_analytical_modules() -> None:
    # Full's preset less the Model, as the 2026-11-25 ruling lists it (CP-1B, CP-1C, CP-1D added).
    assert [c["code"] for c in coverage.columns()] == [
        "CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2", "CP-2A",
        "CP-2D", "CP-2E", "CP-2G", "CP-4", "CP-3C", "CP-3", "CP-5", "CP-6",
    ]  # fmt: skip
    assert coverage.columns()[1] == {"code": "CP-1", "title": "Canonical data foundation"}


def test_cells_say_their_state_from_the_runs_own_plan_and_never_guess() -> None:
    page = coverage.coverage(_snapshot())
    assert page is not None
    assert [(i["key"], i["name"], i["sector"]) for i in page["issuers"]] == [
        ("alpha", "Alpha plc", "Aerospace"),
        ("beta", "beta SA", None),
    ]
    alpha = page["issuers"][0]["runs"][0]
    assert (alpha["asOf"], alpha["pathway"], alpha["pathwayTitle"]) == (
        "2026-03-31",
        "credit_snapshot",
        "Full credit assessment",
    )
    # One chart table written as not supplied and one `Not supplied:` cell in the leverage table.
    assert alpha["cells"]["CP-1"] == {"state": "assessed", "gaps": 2}
    assert alpha["cells"]["CP-2"] == {"state": "assessed", "gaps": 0}
    assert alpha["cells"]["CP-6"] == {"state": "not-assessable"}
    assert alpha["cells"]["CP-5"] == {"state": "unreadable"}
    assert alpha["cells"]["CP-0"] == {"state": "no-handoff"}  # asked for, none published
    assert alpha["cells"]["CP-3"] == {"state": "not-in-pathway"}  # this run did not ask for it
    # A Full run planned before 2026-11-25 did not ask for the three added layer 1 modules.
    for added in ("CP-1B", "CP-1C", "CP-1D"):
        assert alpha["cells"][added] == {"state": "not-in-pathway"}
    assert alpha["other"] == [
        {"code": "CP-2H", "title": "Ratings migration trigger", "state": "assessed", "gaps": 0}
    ]
    beta = page["issuers"][1]["runs"][0]
    assert beta["cells"]["CP-1"] == {"state": "assessed", "gaps": 0}
    # No recorded plan: nothing is said about what the run asked for.
    assert beta["cells"]["CP-0"] == {"state": "plan-unknown"}
    assert beta["cells"]["CP-2"] == {"state": "plan-unknown"}
    assert len(alpha["cells"]) == len(beta["cells"]) == 18


def test_figures_keep_their_text_period_unit_and_basis_and_missing_is_not_zero() -> None:
    page = coverage.coverage(_snapshot())
    assert page is not None
    net = [f for f in page["facts"] if f["field"] == "cp-1/leverage/net-debt-ebitda"]
    assert net == [
        {
            "field": "cp-1/leverage/net-debt-ebitda", "issuer": "alpha", "run": "a1",
            "period": "FY2023", "row": None, "text": "4.6", "at": 4.6, "gap": False,
            "unit": "x", "basis": "Issuer-adjusted EBITDA.", "line": 22,
            "output": "a1/CP-1.md", "sha256": "1" * 64,
        },
        {
            "field": "cp-1/leverage/net-debt-ebitda", "issuer": "alpha", "run": "a1",
            "period": "FY2024", "row": None, "text": "Not supplied: cash not stated", "at": None,
            "gap": True, "unit": "x", "basis": "Issuer-adjusted EBITDA.", "line": 23,
            "output": "a1/CP-1.md", "sha256": "1" * 64,
        },
    ]  # fmt: skip
    current = [f for f in page["facts"] if f["field"] == "cp-4/covenant-headroom/current"]
    assert [(f["row"], f["period"], f["text"], f["at"]) for f in current] == [
        ("Net leverage", None, "4.80", 4.8)
    ]
    fields = {f["id"]: f for f in page["fields"]}
    assert fields["cp-1/leverage/total-debt-ebitda"] == {
        "id": "cp-1/leverage/total-debt-ebitda",
        "module": "CP-1",
        "group": "Leverage",
        "label": "Total debt / EBITDA",
        "kind": "number",
        "series": "period",
    }
    assert fields["cp-4/covenant-headroom/current"]["series"] == "row"


def test_market_yield_fact_projects_its_written_quote_date_separately_from_run_as_of(
    tmp_path: Path,
) -> None:
    raw = (
        "# CP-3D\n\n"
        "### Chart data: yield against maturity\n\n"
        "| Instrument | Maturity date | Yield | Spread | Quote date | Source class | "
        "Reporting unit "
        "| Basis and limitation |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| Senior note 2030 | 2030-06-15 | 6.40 | Not supplied: no benchmark | 2025-02-14 "
        "| Dealer indication | % | Indicative only. |\n"
    )
    path = tmp_path / "market.md"
    path.write_text(raw, encoding="utf-8")
    snapshot = _retained_at(path, "CP-3D")
    page = coverage.coverage(snapshot)
    assert page is not None
    [fact] = [
        item for item in page["facts"] if item["field"] == "cp-3d/yield-against-maturity/yield"
    ]
    assert fact["text"] == "6.40"
    assert fact["quoteDate"] == "2025-02-14"
    assert page["issuers"][0]["runs"][0]["asOf"] == "2025-03-31"


def test_a_row_fact_carries_the_tables_direction_and_a_period_fact_carries_none() -> None:
    snapshot = _snapshot()
    table = copy.deepcopy(HEADROOM)
    table["rows"].append(
        {
            "line": 33,
            "cells": ["Interest cover", "2.0", "2.4", "0.4x", "Passes at or above", "x", "Basis."],
        }
    )
    table["rows"].append(
        {"line": 34, "cells": ["Gearing", "3.0", "2.0", "1.0x", "", "x", "Basis."]}
    )
    snapshot["workspace"]["handoffs"]["3" * 64][0]["blocks"] = [table]
    page = coverage.coverage(snapshot)
    assert page is not None
    current = {f["row"]: f for f in page["facts"] if f["field"] == "cp-4/covenant-headroom/current"}
    assert current["Net leverage"]["direction"] == "Passes below"
    assert current["Interest cover"]["direction"] == "Passes at or above"
    assert "direction" not in current["Gearing"]  # an empty cell states no direction
    assert all(
        "direction" not in f for f in page["facts"] if f["field"].startswith("cp-1/leverage/")
    )
    table["rows"][0]["cells"][4] = "Passes at or below"
    again = coverage.coverage(snapshot)
    assert again is not None
    first = next(f for f in again["facts"] if f["field"] == "cp-4/covenant-headroom/threshold")
    assert first["direction"] == "Passes at or below"


def test_the_reader_summary_is_carried_as_the_module_wrote_it() -> None:
    page = coverage.coverage(_snapshot())
    assert page is not None
    said = {f["field"]: f for f in page["facts"] if f["field"].startswith("cp-2/")}
    assert said["cp-2/reader-summary/bottomline"]["text"] == "Leverage is falling."
    assert said["cp-2/reader-summary/confidence"]["text"] == "Medium"
    assert said["cp-2/reader-summary/limitation"]["text"] == "One year of data."
    finding = said["cp-2/reader-summary/finding"]
    assert (finding["text"], finding["impact"], finding["confidence"], finding["line"]) == (
        "Cash covers 2026.", "Lower refinancing risk", "High", 12,
    )  # fmt: skip
    kinds = {f["id"]: f["kind"] for f in page["fields"]}
    assert kinds["cp-2/reader-summary/confidence"] == "choice"
    assert not [f for f in page["facts"] if f["run"] == "hidden" or f["field"].startswith("cp-6/")]


def test_the_service_answers_from_the_admitted_publication_only(tmp_path: Any) -> None:
    layout = Layout(tmp_path)
    url = urlsplit("/connected/coverage")
    empty = _connected_reply(layout, url, {}, {})
    assert isinstance(empty, http_base.Reply) and empty.body is None
    library = layout.engine / "library"
    library.mkdir(parents=True)
    snapshot = {**_snapshot(), "chips": {}, "activity": {}}
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
    reply = _connected_reply(layout, url, {}, {})
    assert reply is not None and reply.status == 200
    assert reply.headers == {"Cache-Control": "no-store"}
    assert [issuer["name"] for issuer in reply.body["issuers"]] == ["Alpha plc", "beta SA"]
    assert _app_page("/coverage")


# Retained model output, module level only: TransDigm (TDG) as of 2024-09-30, the CP-1 handoffs of
# the 2026-11-15 live runs. One publication per fixture; not a complete TDG pathway. Expected
# values are read by hand from each Markdown file's `Chart data:` tables.
LIVE = Path(__file__).parent / "fixtures" / "live_2026_11_15"
LEVERAGE_ROWS = {
    "distressed-CP-1-draft1.md": [
        ("FY2023 / 2023-09-30", "6.27", "5.17"),
        ("FY2024 / 2024-09-30", "6.53", "4.88"),
    ],
    "earnings_update-CP-1-draft3-accepted.md": [
        ("FY2023 / 2023-09-30", "6.27", "5.17"),
        ("FY2024 / 2024-09-30", "6.53", "4.88"),
    ],
    "relative_value-CP-1-draft1.md": [("FY2024 / 2024-09-30", "6.53", "4.88")],
}
FIRST_MATURITY = {
    "distressed-CP-1-draft1.md": "580",
    "earnings_update-CP-1-draft3-accepted.md": "580",
    "relative_value-CP-1-draft1.md": "93",
}


def _retained(name: str) -> dict[str, Any]:
    raw = (LIVE / name).read_bytes()
    sections, problem, fields = handoff_parts(raw, strict=False)
    assert problem is None
    sha = hashlib.sha256(raw).hexdigest()
    output = {"id": f"tdg/{name}", "module": "CP-1", "run": "tdg", "sha256": sha, **fields}
    run = {
        "folder": "tdg",
        "issuerKey": "tdg",
        "pathway": None,
        "modules": {"CP-1": {"outputs": [output["id"]], "default": output["id"]}},
    }
    return {
        "catalogue": {"real": [{"id": "tdg", "name": "TransDigm", "date": "2024-09-30"}]},
        "workspace": {
            "runs": {"tdg": run},
            "outputs": {output["id"]: output},
            "handoffs": {sha: sections},
        },
    }


@pytest.mark.parametrize("name", sorted(LEVERAGE_ROWS))
def test_a_retained_tdg_cp1_handoff_keeps_its_own_figures_periods_and_units(name: str) -> None:
    page = coverage.coverage(_retained(name))
    assert page is not None
    assert page["issuers"][0]["runs"][0]["cells"]["CP-1"]["state"] == "assessed"

    def column(field: str) -> list[dict[str, Any]]:
        return [fact for fact in page["facts"] if fact["field"] == field]

    total = column("cp-1/leverage/total-debt-ebitda")
    net = column("cp-1/leverage/net-debt-ebitda")
    assert [(t["period"], t["text"], n["text"]) for t, n in zip(total, net, strict=True)] == (
        LEVERAGE_ROWS[name]
    )
    assert {fact["unit"] for fact in total + net} == {"x"}
    assert total[-1]["at"] == 6.53 and net[-1]["at"] == 4.88
    maturing = column("cp-1/debt-maturities/debt-maturing")
    assert [fact["period"] for fact in maturing] == [
        "FY2025", "FY2026", "FY2027", "FY2028", "FY2029", "Thereafter",
    ]  # fmt: skip
    assert maturing[0]["text"] == FIRST_MATURITY[name]
    assert (maturing[-1]["text"], maturing[-1]["at"], maturing[-1]["unit"]) == (
        "12637", 12637.0, "US$m",
    )  # fmt: skip
    assert all(fact["basis"] for fact in total + net + maturing)
    # Each figure's line is its own row in the Markdown, so its Evidence link lands on it.
    lines = (LIVE / name).read_text(encoding="utf-8").splitlines()
    assert all(f"| {fact['text']} |" in lines[fact["line"] - 1] for fact in total + maturing)
    bridges = [field for field in page["fields"] if "bridge" in field["id"]]
    assert bridges == []


def _published(name: str, code: str) -> tuple[dict[str, Any], dict[str, Any]]:
    path = Path(__file__).parent.parent / name
    snapshot = _retained_at(path, code)
    return snapshot, coverage.coverage(snapshot) or {}


def _retained_at(path: Path, code: str) -> dict[str, Any]:
    raw = path.read_bytes()
    sections, _, fields = handoff_parts(raw, strict=False)
    sha = hashlib.sha256(raw).hexdigest()
    output = {"id": f"r/{code}.md", "module": code, "run": "r", "sha256": sha, **fields}
    run = {
        "folder": "r",
        "issuerKey": "i",
        "pathway": None,
        "modules": {code: {"outputs": [output["id"]], "default": output["id"]}},
    }
    return {
        "catalogue": {"real": [{"id": "r", "name": "N", "date": "2025-03-31"}]},
        "workspace": {
            "runs": {"r": run},
            "outputs": {output["id"]: output},
            "handoffs": {sha: sections},
        },
    }


def test_a_current_format_handoff_gives_its_findings_and_counts_its_gaps() -> None:
    """Synthetic fixture in the current format: no Reader summary, sections under Findings."""
    _, page = _published(
        "apps/issuer-library/fixtures/synthetic-new-format/SYNTHETIC-CP-2.md", "CP-2"
    )
    said: dict[str, list[dict[str, Any]]] = {}
    for fact in page["facts"]:
        said.setdefault(fact["field"], []).append(fact)
    lead = said["cp-2/reader-summary/bottomline"][0]
    assert lead["text"].startswith("Creditors are exposed to refinancing risk")
    assert lead["basis"] == "NBG_2025-03-31_annual-report.pdf, page 41; calculation K1"
    assert "Basis:" not in lead["text"] and lead["line"] == 17
    findings = said["cp-2/reader-summary/finding"]
    assert [fact["line"] for fact in findings] == [22, 24, 26]
    assert findings[0]["text"].startswith("Leverage is moderate but not low, at 4.2x")
    limits = said["cp-2/reader-summary/limitation"]
    assert len(limits) == 3 and "basis" not in limits[0]
    assert limits[1]["basis"] == "calculation K1"
    # The handoff's `## Gaps` table has one row.
    assert page["issuers"][0]["runs"][0]["cells"]["CP-2"] == {"state": "assessed", "gaps": 1}


def test_the_retained_tdg_handoff_with_a_gaps_section_is_not_plain_delivered() -> None:
    _, page = _published("tests/fixtures/live_2026_11_15/distressed-CP-1-draft1.md", "CP-1")
    assert page["issuers"][0]["runs"][0]["cells"]["CP-1"]["gaps"] > 0


def test_an_adjusted_heading_joins_its_reported_measure_and_keeps_its_own_words() -> None:
    snapshot = _snapshot()
    table = snapshot["workspace"]["handoffs"]["1" * 64][0]["blocks"][0]
    table["headers"][1:3] = ["Total debt / adjusted EBITDA", "Net debt / adjusted EBITDA"]
    page = coverage.coverage(snapshot)
    assert page is not None
    total = [f for f in page["facts"] if f["field"] == "cp-1/leverage/total-debt-ebitda"]
    assert [(f["text"], f["heading"]) for f in total] == [
        ("5.1", "Total debt / adjusted EBITDA"),
        ("4.8", "Total debt / adjusted EBITDA"),
    ]
    labels = {f["id"]: f["label"] for f in page["fields"]}
    assert labels["cp-1/leverage/total-debt-ebitda"] == "Total debt / EBITDA"
    assert not [f for f in page["fields"] if "adjusted-ebitda" in f["id"]]


def test_runs_sharing_a_date_keep_catalogue_order_and_only_the_newest_sends_facts() -> None:
    snapshot = _snapshot()
    runs = snapshot["workspace"]["runs"]
    runs["b1"]["issuerKey"] = "alpha"  # A second run of Alpha: catalogued after, same as-of date.
    snapshot["catalogue"]["real"][1]["date"] = "2026-03-31"
    older = {**runs["b1"], "folder": "folder-old", "modules": {}}
    runs["old"] = older
    snapshot["catalogue"]["real"].insert(
        0, {"id": "folder-old", "name": "Alpha plc", "date": "2025-01-31"}
    )
    page = coverage.coverage(snapshot)
    assert page is not None
    [alpha] = page["issuers"]
    assert [(run["key"], run["sharedWith"]) for run in alpha["runs"]] == [
        ("a1", 1),
        ("b1", 1),
        ("old", 0),
    ]
    assert {fact["run"] for fact in page["facts"]} == {"a1"}


def test_cp_l10_reads_by_the_runs_pathway_and_other_runs_keep_the_registry_title() -> None:
    snapshot = _snapshot()
    workspace = snapshot["workspace"]
    for key, pathway in (("a1", "credit_screening"), ("b1", "short_snapshot")):
        output = _output("CP-L10", key, "8" * 64 if key == "a1" else "9" * 64)
        workspace["outputs"][output["id"]] = output
        workspace["runs"][key]["pathway"] = pathway
        workspace["runs"][key]["modules"]["CP-L10"] = {
            "outputs": [output["id"]],
            "default": output["id"],
        }
    page = coverage.coverage(snapshot)
    assert page is not None
    titles = {
        run["key"]: {o["code"]: o["title"] for o in run["other"]}
        for issuer in page["issuers"]
        for run in issuer["runs"]
    }
    assert titles["a1"]["CP-L10"] == "Credit screening"
    assert titles["b1"]["CP-L10"] == "Short credit snapshot"


def test_coverage_extracts_facts_only_for_each_issuers_newest_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_specs = [
        ("a-2025", "alpha", "Alpha plc", "Aerospace", "2025-12-31"),
        ("b-2025", "beta", "Beta SA", None, "2025-06-30"),
        ("a-2024", "alpha", "Alpha plc", "Aerospace", "2024-12-31"),
        ("a-2026", "alpha", "Alpha plc", "Aerospace", "2026-12-31"),
        ("b-2026", "beta", "Beta SA", None, "2026-06-30"),
    ]
    outputs: list[dict[str, Any]] = []
    runs_map: dict[str, dict[str, Any]] = {}
    handoffs: dict[str, list[dict[str, Any]]] = {}
    catalogue_real: list[dict[str, str]] = []
    for key, issuer_key, name, sector, as_of in run_specs:
        cp1 = _output(
            "CP-1",
            key,
            f"1{key}".ljust(64, "0"),
            charts=[{"title": "Leverage", "table": 20, "unit": "x", "columns": [1, 2]}],
        )
        cp2 = _output("CP-2", key, f"2{key}".ljust(64, "0"), summary=SUMMARY)
        outputs.extend((cp1, cp2))
        handoffs[cp1["sha256"]] = [
            {
                "heading": "Chart data: leverage",
                "level": 3,
                "line": 19,
                "blocks": [copy.deepcopy(LEVERAGE)],
            }
        ]
        handoffs[cp2["sha256"]] = []
        runs_map[key] = {
            "folder": f"folder-{key}",
            "issuerKey": issuer_key,
            "pathway": "credit_snapshot",
            "requested": ["CP-1", "CP-2"],
            "sector": sector,
            "modules": {
                "CP-1": {"outputs": [cp1["id"]], "default": cp1["id"]},
                "CP-2": {"outputs": [cp2["id"]], "default": cp2["id"]},
            },
        }
        catalogue_real.append({"id": f"folder-{key}", "name": name, "date": as_of})

    snapshot: dict[str, Any] = {
        "catalogue": {"real": catalogue_real},
        "workspace": {
            "runs": runs_map,
            "outputs": {o["id"]: o for o in outputs},
            "handoffs": handoffs,
        },
    }

    calls: list[tuple[str, str]] = []
    original = coverage._output_facts

    def spy(
        code: str,
        output: dict[str, Any],
        sections: list[dict[str, Any]],
        *args: Any,
        **kwargs: Any,
    ) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        calls.append((code, str(output["run"])))
        return original(code, output, sections, *args, **kwargs)

    monkeypatch.setattr(coverage, "_output_facts", spy)
    page = coverage.coverage(snapshot)
    assert page is not None

    assert page["columns"] == coverage.columns()
    assert [(i["key"], [r["key"] for r in i["runs"]]) for i in page["issuers"]] == [
        ("alpha", ["a-2026", "a-2025", "a-2024"]),
        ("beta", ["b-2026", "b-2025"]),
    ]
    for issuer in page["issuers"]:
        for run in issuer["runs"]:
            assert run["cells"]["CP-1"] == {"state": "assessed", "gaps": 1}
            assert run["cells"]["CP-2"] == {"state": "assessed", "gaps": 0}

    # R15-10: an older-run chart fact under the reported heading is also read into its typed
    # coverage-data field (mappedFrom names the chart field). A leaked, mutated LEVERAGE
    # fixture had hidden that mapping from this key, so it lists the mapped fields and facts.
    assert [f["id"] for f in page["fields"]] == [
        "cp-1/leverage/total-debt-ebitda",
        "cp-1/leverage/net-debt-ebitda",
        "cp-1/coverage-data/gross-leverage",
        "cp-1/coverage-data/net-leverage",
        "cp-2/reader-summary/bottomline",
        "cp-2/reader-summary/confidence",
        "cp-2/reader-summary/limitation",
        "cp-2/reader-summary/finding",
    ]
    assert len(page["facts"]) == 24
    assert [(f["issuer"], f["run"], f["field"], f["text"]) for f in page["facts"]] == [
        ("alpha", "a-2026", "cp-1/leverage/total-debt-ebitda", "5.1"),
        ("alpha", "a-2026", "cp-1/leverage/net-debt-ebitda", "4.6"),
        ("alpha", "a-2026", "cp-1/leverage/total-debt-ebitda", "4.8"),
        ("alpha", "a-2026", "cp-1/leverage/net-debt-ebitda", "Not supplied: cash not stated"),
        ("alpha", "a-2026", "cp-1/coverage-data/gross-leverage", "5.1"),
        ("alpha", "a-2026", "cp-1/coverage-data/net-leverage", "4.6"),
        ("alpha", "a-2026", "cp-1/coverage-data/gross-leverage", "4.8"),
        ("alpha", "a-2026", "cp-1/coverage-data/net-leverage", "Not supplied: cash not stated"),
        ("alpha", "a-2026", "cp-2/reader-summary/bottomline", "Leverage is falling."),
        ("alpha", "a-2026", "cp-2/reader-summary/confidence", "Medium"),
        ("alpha", "a-2026", "cp-2/reader-summary/limitation", "One year of data."),
        ("alpha", "a-2026", "cp-2/reader-summary/finding", "Cash covers 2026."),
        ("beta", "b-2026", "cp-1/leverage/total-debt-ebitda", "5.1"),
        ("beta", "b-2026", "cp-1/leverage/net-debt-ebitda", "4.6"),
        ("beta", "b-2026", "cp-1/leverage/total-debt-ebitda", "4.8"),
        ("beta", "b-2026", "cp-1/leverage/net-debt-ebitda", "Not supplied: cash not stated"),
        ("beta", "b-2026", "cp-1/coverage-data/gross-leverage", "5.1"),
        ("beta", "b-2026", "cp-1/coverage-data/net-leverage", "4.6"),
        ("beta", "b-2026", "cp-1/coverage-data/gross-leverage", "4.8"),
        ("beta", "b-2026", "cp-1/coverage-data/net-leverage", "Not supplied: cash not stated"),
        ("beta", "b-2026", "cp-2/reader-summary/bottomline", "Leverage is falling."),
        ("beta", "b-2026", "cp-2/reader-summary/confidence", "Medium"),
        ("beta", "b-2026", "cp-2/reader-summary/limitation", "One year of data."),
        ("beta", "b-2026", "cp-2/reader-summary/finding", "Cash covers 2026."),
    ]
    mapped = [f for f in page["facts"] if f["field"] == "cp-1/coverage-data/net-leverage"]
    assert [f["mappedFrom"] for f in mapped] == ["cp-1/leverage/net-debt-ebitda"] * 4
    assert calls == [
        ("CP-1", "a-2026"),
        ("CP-2", "a-2026"),
        ("CP-1", "b-2026"),
        ("CP-2", "b-2026"),
    ]


@pytest.mark.parametrize(
    "state",
    [
        {"declared": "Blocked"},
        {"declared": "Blocked", "established": None},
        {"declared": "Blocked", "established": True},
        {"established": False},
    ],
)
def test_declared_blocked_or_unestablished_output_is_not_assessable_and_yields_no_facts(
    state: dict[str, Any],
) -> None:
    snapshot = _snapshot()
    cp2 = snapshot["workspace"]["outputs"]["a1/CP-2.md"]
    cp2["state"] = state
    cp2_sections = [
        {"heading": "Findings", "level": 2, "line": 1, "blocks": []},
        {
            "heading": "Bottom line",
            "level": 3,
            "line": 2,
            "blocks": [{"type": "text", "line": 3, "end": 4, "text": "Revenue grew 5%."}],
        },
    ]
    snapshot["workspace"]["handoffs"][cp2["sha256"]] = cp2_sections
    page = coverage.coverage(snapshot)
    assert page is not None
    alpha = page["issuers"][0]["runs"][0]
    assert alpha["cells"]["CP-2"] == {"state": "not-assessable"}
    assert [f for f in page["facts"] if f["field"].startswith("cp-2/")] == []


@pytest.mark.parametrize(
    ("blocks", "expected_gaps"),
    [
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 2,
                    "text": "None of the leases were provided in FY2024.",
                }
            ],
            1,
        ),
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 2,
                    "text": "No gaps in EBITDA, but lease footnote is missing.",
                }
            ],
            1,
        ),
        ([{"type": "text", "line": 2, "end": 2, "text": "None."}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "- None identified."}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "No gaps."}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "N/A."}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "—"}], 0),
        (
            [
                {
                    "type": "table",
                    "line": 2,
                    "headers": ["Item", "Note"],
                    "rows": [{"line": 4, "cells": ["None", "—"]}],
                }
            ],
            0,
        ),
        (
            [
                {
                    "type": "table",
                    "line": 2,
                    "headers": ["Item", "Note"],
                    "rows": [{"line": 4, "cells": ["N/A", ""]}],
                }
            ],
            0,
        ),
        (
            [
                {
                    "type": "table",
                    "line": 2,
                    "headers": ["Item", "Note"],
                    "rows": [{"line": 4, "cells": ["Lease schedule", "None provided"]}],
                }
            ],
            1,
        ),
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 3,
                    "text": "None identified.\nBasis: Source readiness (CP-0)",
                }
            ],
            0,
        ),
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 3,
                    "text": "- None identified.\nBasis: filing.pdf, page 2",
                }
            ],
            0,
        ),
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 2,
                    "text": "Basis: Source readiness (CP-0)",
                }
            ],
            0,
        ),
        ([{"type": "text", "line": 2, "end": 3, "text": "* None.\n* None."}], 0),
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 3,
                    "text": "None identified.\nNo material gaps noted.",
                }
            ],
            0,
        ),
        ([{"type": "text", "line": 2, "end": 2, "text": "N.A."}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "Nil."}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "None;"}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "None — no gaps identified."}], 0),
        ([{"type": "text", "line": 2, "end": 2, "text": "**None.**"}], 0),
        (
            [
                {
                    "type": "table",
                    "line": 2,
                    "headers": ["Gap", "Source"],
                    "rows": [{"line": 4, "cells": ["None identified", "Source readiness (CP-0)"]}],
                }
            ],
            0,
        ),
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 3,
                    "text": "None of the leases were provided\nin FY2024.",
                }
            ],
            1,
        ),
        (
            [
                {
                    "type": "text",
                    "line": 2,
                    "end": 3,
                    "text": "- None identified.\n- Lease schedule missing.",
                }
            ],
            1,
        ),
    ],
)
def test_stated_gaps_distinguishes_substantive_gaps_from_no_gap_placeholders(
    blocks: list[dict[str, Any]], expected_gaps: int
) -> None:
    snapshot = _snapshot()
    cp2 = snapshot["workspace"]["outputs"]["a1/CP-2.md"]
    snapshot["workspace"]["handoffs"][cp2["sha256"]] = [
        {"heading": "Gaps", "level": 2, "line": 1, "blocks": blocks}
    ]
    page = coverage.coverage(snapshot)
    assert page is not None
    alpha = page["issuers"][0]["runs"][0]
    assert alpha["cells"]["CP-2"] == {"state": "assessed", "gaps": expected_gaps}


def test_a_leading_lead_field_line_is_not_part_of_the_drawn_passage() -> None:
    """Main's Python readers leave a `Lead:` field line out of a paragraph (prose_checks
    `without_lead_lines`); the Coverage bottom line and findings read the same paragraph."""
    snapshot = _snapshot()
    cp2 = snapshot["workspace"]["outputs"]["a1/CP-2.md"]
    del cp2["summary"]  # a current handoff states its call in Findings, not the Reader summary
    snapshot["workspace"]["handoffs"][cp2["sha256"]] = [
        {"heading": "Findings", "level": 2, "line": 1, "blocks": []},
        {
            "heading": "Bottom line",
            "level": 3,
            "line": 2,
            "blocks": [
                {
                    "type": "text",
                    "line": 3,
                    "end": 5,
                    "text": (
                        "Lead: Leverage is falling\nNet leverage fell to 4.8x.\n"
                        "Basis: CP-2 table 1."
                    ),
                }
            ],
        },
    ]
    page = coverage.coverage(snapshot)
    assert page is not None
    key = "cp-2/reader-summary/bottomline"
    texts = [f["text"] for f in page["facts"] if f["field"] == key]
    assert texts == ["Net leverage fell to 4.8x."]


@pytest.mark.parametrize(
    "cell", ["Not calculable: negative EBITDA", "not supplied: cash not stated"]
)
def test_stated_gaps_counts_every_reader_stated_gap_wording(cell: str) -> None:
    """A leverage cell the reader accepts as a stated gap counts on Coverage in any wording."""
    snapshot = _snapshot()
    cp1 = snapshot["workspace"]["outputs"]["a1/CP-1.md"]
    table = snapshot["workspace"]["handoffs"][cp1["sha256"]][0]["blocks"][0]
    table["rows"][1]["cells"][2] = cell
    page = coverage.coverage(snapshot)
    assert page is not None
    # One chart gap entry plus the one stated cell.
    assert page["issuers"][0]["runs"][0]["cells"]["CP-1"] == {"state": "assessed", "gaps": 2}


def test_order_uses_counter_and_bounds_as_of_reads() -> None:
    reads = 0

    class _TrackedRun(dict[str, Any]):
        def __getitem__(self, key: str) -> Any:
            nonlocal reads
            if key == "asOf":
                reads += 1
            return super().__getitem__(key)

    dates: list[str | None] = (
        ["2026-03-31"] * 4
        + ["2025-12-31"] * 3
        + ["2026-03-31"] * 2
        + [None] * 4
        + ["2024-06-30"]
        + [""] * 4
        + ["2025-06-30"] * 6
    )
    assert len(dates) == 24
    runs = [_TrackedRun(key=f"r{idx:02d}", asOf=as_of) for idx, as_of in enumerate(dates)]
    coverage._order({"runs": runs})

    assert reads <= 60
    assert [run["key"] for run in runs] == [
        "r00", "r01", "r02", "r03", "r07", "r08",
        "r04", "r05", "r06",
        "r18", "r19", "r20", "r21", "r22", "r23",
        "r13",
        "r09", "r10", "r11", "r12", "r14", "r15", "r16", "r17",
    ]  # fmt: skip
    expected_shared = {
        "2026-03-31": 5,
        "2025-12-31": 2,
        "2025-06-30": 5,
        "2024-06-30": 0,
        None: 0,
        "": 0,
    }
    assert all(run["sharedWith"] == expected_shared[run["asOf"]] for run in runs)
