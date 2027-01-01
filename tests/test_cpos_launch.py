"""User-launched CP-OS runs. A fake provider proves wiring only, not model or analytical quality."""

import dataclasses
import hashlib
import json
import os
import re
import shutil
import sqlite3
import types
import typing
from collections import Counter
from contextlib import closing
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from deploy_vii.registry import plan
from deploy_vii.report_view import ReportView
from deploy_workflow import method_scripts
from deploy_workflow.context import Cp3Mode
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.handoff_delivery import (
    HEADINGS,
    DeliveryRequest,
    HandoffInput,
    verify_delivery,
)
from deploy_workflow.markdown_delivery import markdown_files
from deploy_workflow.model.adapter import (
    AdapterReply,
    LiveAdapter,
    LivePauseInForce,
    check_ruling,
)
from deploy_workflow.model.configs import CONFIGS
from deploy_workflow.model.handoff import _pages
from deploy_workflow.model.providers import build
from deploy_workflow.model.turn import Compaction, ModelSpec, ToolCall, Turn, Usage, hosted_kind
from deploy_workflow.owners import cpos, cpos_forecast, cpos_launch
from deploy_workflow.owners import cpos_cp1_check as cp1_check
from deploy_workflow.owners.cpos import (
    HandoffPlan,
    HandoffTask,
    RetainedHandoff,
    _checked_handoff,
    _handoff,
    run_live_handoffs,
)
from deploy_workflow.owners.cpos_launch import (
    METHODS,
    LaunchRefused,
    checker,
    main,
    prepare,
    refuse_deactivated,
    without_for,
)
from deploy_workflow.owners.cpos_launch_prompts import FORECAST_LINES_RULE
from deploy_workflow.run_events import read_events
from deploy_workflow.run_expectations import RULES, Item

ROOT = Path(__file__).resolve().parents[1]
RULING = ROOT / "docs/rulings/2026-11-05-live-loop-tests.md"  # configs: sol-medium
ISSUER = "Northbridge Synthetic Group"
AS_OF = "2025-03-31"

# Written by hand from the registry's dependency rules and the block titles on the Front Page.
COVENANT_MODULES = (
    *(
        "CP-0",
        "CP-1",
        "CP-1A",
        "CP-DR",
        "CP-NEWS",
        "CP-4",
        "CP-2",
        "CP-2A",
        "CP-2E",
        "CP-2D",
        "CP-2G",
    ),
    *("CP-3C", "CP-5"),
)
COVENANT_ROUTES = {
    ("covenant-tests-headroom", "CP-4", "Covenant tests and headroom", "table"),
    ("liquidity-runway", "CP-2D", "Liquidity and cash runway", "table"),
    ("funding-gap", "CP-2D", "Funding gap", "table"),
    ("red-flags", "CP-4", "Red flags", "table"),
    ("lender-protection-score", "CP-4", "Lender protection score", "table"),
    ("refinancing-paths", "CP-3C", "Refinancing paths", "table"),
    ("capacity", "CP-4", "Capacity and baskets", "table"),
    ("lme-creditor-exposure", "CP-3C", "LME capacity and creditor exposure", "table"),
    ("ebitda-definition", "CP-4", "EBITDA definition", "table"),
    ("documents-structure", "CP-4", "Documents and structure", "table"),
    ("maturity-wall", "CP-1", "Chart data: debt maturities", "chart"),
}
# Run order for each pathway (registry.plan over the preset, CP-MODEL and CP-8 removed; required
# producers such as CP-1A are added). Owner, 2026-11-11: CP-DR and CP-2E are in every preset except
# the deactivated short snapshot (SHORT_SNAPSHOT); the lite credit assessment has CP-DR (owner,
# 2026-11-25) and no CP-2E.
PATHWAY_MODULES = {
    # Owner, 2026-11-15: CP-3C joins the full assessment; it requires CP-2D (after CP-2, which
    # it requires), CP-2G consumes CP-2D and CP-3 consumes CP-3C when they are in the run.
    # Owner, 2026-11-25 (docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md): CP-1B,
    # CP-1C and CP-1D join. By hand from methodology.json's inputs: CP-1B and CP-DR after CP-1;
    # CP-1C after CP-DR; CP-1D after CP-1B; CP-2 and CP-4 after CP-1D (CP-2 before CP-4 in the
    # file's order); CP-2A, CP-2E and CP-2D after CP-2; CP-2G and CP-3C after CP-2A and CP-2D.
    "credit_snapshot": (
        *(
            "CP-0",
            "CP-1",
            "CP-1A",
            "CP-1B",
            "CP-DR",
            "CP-NEWS",
            "CP-1C",
            "CP-1D",
            "CP-2",
            "CP-4",
            "CP-2A",
        ),
        *("CP-2E", "CP-2D", "CP-2G", "CP-3C", "CP-3", "CP-5", "CP-6"),
    ),
    "earnings_update": (
        *("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-2E", "CP-1D", "CP-5"),
    ),
    "relative_value": (
        *(
            "CP-0",
            "CP-1",
            "CP-1A",
            "CP-3D",
            "CP-DR",
            "CP-NEWS",
            "CP-1C",
            "CP-2",
            "CP-2E",
            "CP-2D",
            "CP-3C",
        ),
        *("CP-3", "CP-5"),
    ),
    "covenant_refinancing": COVENANT_MODULES,
    "distressed_restructuring": (
        *(
            "CP-0",
            "CP-1",
            "CP-1A",
            "CP-DR",
            "CP-NEWS",
            "CP-4",
            "CP-1C",
            "CP-2",
            "CP-2A",
            "CP-2E",
            "CP-2G",
        ),
        *("CP-2H", "CP-4C", "CP-5"),
    ),
    "portfolio_decision": (
        *("CP-0", "CP-1", "CP-1A", "CP-DR", "CP-NEWS", "CP-2", "CP-2E", "CP-3", "CP-5", "CP-6"),
    ),
    # Owner, 2026-11-25: every layer 1 module, and "lite runs cp-dr too". CP-1B and CP-DR after
    # CP-1; CP-1C after CP-DR; CP-1D after CP-1B; CP-2 after all of them; CP-2A after CP-2.
    "lite_credit_assessment": (
        *("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2", "CP-2A"),
    ),
    # Owner, 2026-11-15: "Deep = all". Worked out by hand from methodology.json's inputs: CP-1C
    # after CP-DR, CP-1D after CP-1B, CP-2 after the CP-1 family, CP-2H after CP-2G, CP-3D after
    # CP-2H, CP-3C after CP-2D, CP-4C after CP-4 and CP-3C, CP-3 after every specialist it reads.
    "deep_credit_assessment": (
        *(
            "CP-0",
            "CP-1",
            "CP-1A",
            "CP-1B",
            "CP-DR",
            "CP-NEWS",
            "CP-1C",
            "CP-1D",
            "CP-2",
            "CP-4",
            "CP-2A",
        ),
        *("CP-2E", "CP-2D", "CP-2G", "CP-2H", "CP-3D", "CP-3C", "CP-4C", "CP-3", "CP-5", "CP-6"),
    ),
    # Owner, 2026-11-25 (ruling R12): the credit screening is CP-0, CP-1, CP-DR and the one
    # CP-L10 screen, in that order (CP-DR after CP-1, CP-L10 last).
    "credit_screening": ("CP-0", "CP-1", "CP-DR", "CP-NEWS", "CP-L10"),
}
# The owner's preset answer key (2026-11-11), hand-written as sets: what each pathway requests.
PRESET_ANSWER_KEY = {
    # Owner, 2026-11-15 ("cp-3c ... part of full credit assessment"), with its required CP-2D.
    # Owner, 2026-11-25 ("all credit assessment pathways (lite, full and deep) should include all
    # layer 1 modules"): CP-1B, CP-1C and CP-1D join the full and lite assessments.
    "credit_snapshot": (
        "CP-0 CP-1 CP-MODEL CP-1A CP-DR CP-NEWS CP-2 CP-2A CP-2D CP-2E CP-2G CP-4 CP-3C CP-3 "
        "CP-5 CP-6 CP-1B CP-1C CP-1D"
    ),
    # Owner, 2026-11-16 ("Add it to Earnings Update"): CP-1A joins
    # (docs/rulings/2026-11-16-earnings-update-cp1a.md).
    "earnings_update": "CP-0 CP-1 CP-MODEL CP-1A CP-1B CP-1D CP-DR CP-NEWS CP-2E CP-5",
    "relative_value": (
        "CP-0 CP-1 CP-MODEL CP-1C CP-DR CP-NEWS CP-2 CP-2D CP-2E CP-3 CP-3C CP-3D CP-5"
    ),
    "covenant_refinancing": (
        "CP-0 CP-1 CP-MODEL CP-1A CP-DR CP-NEWS CP-2 CP-2A CP-2D CP-2E CP-2G CP-4 CP-3C CP-5"
    ),
    "distressed_restructuring": (
        "CP-0 CP-1 CP-1A CP-1C CP-DR CP-NEWS CP-2 CP-2A CP-2E CP-2G CP-2H CP-4 CP-4C CP-5"
    ),
    "portfolio_decision": "CP-0 CP-1 CP-MODEL CP-DR CP-NEWS CP-2 CP-2E CP-3 CP-5 CP-6",
    # Owner, 2026-11-11 ("3. approved"): its own pathway of CP-0, CP-1 and one CP-L10 page; it gets
    # no CP-DR, CP-2E, CP-MODEL or CP-2G.
    "short_snapshot": "CP-0 CP-1 CP-L10",
    # The lite credit assessment (owner): the credit snapshot's CP-1, CP-1A and CP-2 sections plus
    # CP-2A's two downside blocks. No CP-MODEL (ruling 2026-11-13): the chart strip and credit
    # metrics are routed to CP-1 and no forecast is published. 2026-11-25: plus CP-1B, CP-1C, CP-1D
    # and CP-DR ("lite runs cp-dr too, user only provides comps if they want to at launcher").
    "lite_credit_assessment": "CP-0 CP-1 CP-1A CP-2 CP-2A CP-1B CP-1C CP-1D CP-DR CP-NEWS",
    # The deep credit assessment (owner, 2026-11-15, "Deep = all"): the full one plus CP-2H, CP-3D
    # and CP-4C (and, until Full gained them on 2026-11-25, CP-1B, CP-1C and CP-1D).
    "deep_credit_assessment": (
        "CP-0 CP-1 CP-MODEL CP-1A CP-DR CP-NEWS CP-2 CP-2A CP-2D CP-2E CP-2G CP-4 CP-3C CP-3 "
        "CP-5 CP-6 CP-1B CP-1C CP-1D CP-2H CP-3D CP-4C"
    ),
    # Owner, 2026-11-25 (ruling R12): CP-0, CP-1, CP-DR and the five-screen CP-L10.
    "credit_screening": "CP-0 CP-1 CP-DR CP-NEWS CP-L10",
    # Owner, 2026-11-26 (coordinator's ruling, brief-7a): "PATHWAY_MODULES["custom"] is CP-0 and
    # CP-1 (the contract requires at least one module)"; a custom run's modules are the analyst's.
    "custom": "CP-0 CP-1",
}
SHORT_SNAPSHOT = ("CP-0", "CP-1", "CP-L10")
# Run order of the lite pathway and its report blocks, written by hand from the Front Page: the
# credit snapshot's blocks that CP-1, CP-1A and CP-2 write, then CP-2A's two downside blocks.
# Owner, 2026-11-25: CP-1B, CP-1C and CP-1D join, each with its lead section where Deep shows it
# (after the credit metrics): headline results, earnings quality, peer positioning. CP-DR joins
# too and keeps no section, as in Full.
LITE_MODULES = (
    "CP-0",
    "CP-1",
    "CP-1A",
    "CP-1B",
    "CP-DR",
    "CP-NEWS",
    "CP-1C",
    "CP-1D",
    "CP-2",
    "CP-2A",
)
LITE_BLOCKS = (
    "key-findings",
    "company-operating-model",
    "model-chart-strip",
    "financials-credit-metrics",
    "headline-results",
    "earnings-quality",
    "peer-positioning",
    "strengths-weaknesses",
    "company-profile",
    "transaction-summary",
    "downside-stress",
    "break-points",
)
# The credit snapshot's own blocks and modules, unchanged by the lite pathway (hand-written).
# Owner, 2026-11-25: the three layer 1 lead sections join, placed as in Deep.
FULL_BLOCKS = (
    *("key-findings", "company-operating-model", "model-chart-strip", "capital-structure"),
    *("financials-credit-metrics", "headline-results", "earnings-quality", "peer-positioning"),
    *("strengths-weaknesses", "relative-value", "company-profile", "transaction-summary"),
    *("portfolio-fit", "committee-challenge", "what-changed"),
)
DEACTIVATED = "The short credit snapshot is deactivated. Use the lite credit assessment."


def context_file(tmp_path: Path, pathway: str = "covenant_refinancing") -> Path:
    data = json.loads((ROOT / "cases/cpdr-context-cutoff/context.json").read_text())
    data["run"].update(pathway=pathway, as_of=AS_OF, cutoff="")
    data["identity"].update(issuer_name=ISSUER, issuer_id="nbg")
    path = tmp_path / "context.json"
    path.write_text(json.dumps(data))
    return path


def issuer_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "issuer"
    (folder / "filings").mkdir(parents=True)
    (folder / "annual.txt").write_text("Net sales were 100.")
    (folder / "filings/notes.md").write_text("Notes mature in 2030.")
    (folder / ".DS_Store").write_bytes(b"\xff\xfe")
    (folder / "chart.png").write_bytes(b"\x89PNG")
    return folder


READER_BOTTOM_LINE = "The synthetic issuer shows one observed item."
# Hand-written and synthetic: they prove the chart path, not any analysis.
CHART_TABLES = {
    "Chart data: leverage": """| Period | Total debt / EBITDA | Net debt / EBITDA | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- |
| FY2023 | 3.75 | 3.00 | x | Synthetic. |
| FY2024 | 2.80 | 2.25 | x | Synthetic. |""",
    "Chart data: interest cover": """| Period | EBITDA / cash interest | Reporting unit | Basis and limitation |
| --- | --- | --- | --- |
| FY2023 | 3.20 | x | Synthetic. |
| FY2024 | 4.00 | x | Synthetic. |""",
    "Chart data: liquidity": """| Period | Cash | Undrawn committed facilities | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- |
| FY2023 | 300 | 450 | US$m | Synthetic. |
| FY2024 | 275 | 400 | US$m | Synthetic. |""",
    "Chart data: debt maturities": """| Period | Debt maturing | Reporting unit | Basis and limitation |
| --- | --- | --- | --- |
| FY2026 | 500 | US$m | Synthetic. |
| FY2027 | Not supplied: the schedule stops here | US$m | Synthetic. |
| FY2028 | 1,250 | US$m | Synthetic. |""",
}
NET_DEBT_TABLE = """\
| Period | Gross debt | Cash | Net debt | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- | --- |
| FY2023 | 1500 | 300 | 1200 | US$m | Synthetic; gross debt includes finance leases. |
| FY2024 | 1400 | 275 | 1125 | US$m | Synthetic; gross debt includes finance leases. |"""
POST_BS_HEADER = (
    "| Event | Date | Amount | Pro forma net debt | Pro forma net leverage | Reporting unit "
    "| Basis and limitation |"
)
POST_BS_NONE = (
    POST_BS_HEADER
    + "\n| --- | --- | --- | --- | --- | --- | --- |\n"
    + "| None found in the sources read | \u2014 | \u2014 | \u2014 | \u2014 | US$m "
    "| Synthetic; the annual report and its notes were read. |"
)
PRO_FORMA_NONE = (
    "| As of | Pro forma interest | Interest measure | EBITDA | Pro forma interest cover "
    "| Reporting unit | Basis and limitation |\n"
    "| --- | --- | --- | --- | --- | --- | --- |\n"
    "| Not stated | \u2014 | \u2014 | \u2014 | \u2014 | US$m "
    "| Synthetic; the annual report and its notes were read. |"
)
POST_BS_EVENT = (
    POST_BS_HEADER
    + "\n| --- | --- | --- | --- | --- | --- | --- |\n"
    + "| Notes issued after year end | 2024-11-05 | 500 | 1625 | 3.4 | US$m "
    "| Synthetic; proceeds not yet applied. |"
)
NON_USD_TABLES = {
    "Chart data: liquidity": """| Period | Cash | Undrawn committed facilities | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- |
| FY2024 | Not supplied: reported in EUR m | Not supplied: reported in EUR m | EUR m | Synthetic. |""",
    "Chart data: debt maturities": """| Period | Debt maturing | Reporting unit | Basis and limitation |
| --- | --- | --- | --- |
| FY2026 | Not supplied: reported in EUR m | EUR m | Synthetic. |""",
}


# Synthetic and hand-written: the tables an owner module is asked for beside the report's own
# charts (S.5, the liquidity bridge, the refinancing need). They prove the route, not any analysis.
def synthetic_table(header: str, *rows: str) -> str:
    return "\n".join([header, "| --- |" + " --- |" * (header.count("|") - 2), *rows])


# CP-1's checked tables (the acceptance check of CP-1's figures). Synthetic and consistent with the
# net debt table and the chart tables above: reported EBITDA 400 / 500, cash interest 125 / 125,
# total debt and cash as the net debt table states them; every other line is a stated gap. The
# register states each chart figure worked from those operands (two-sided ties, R1), the Period
# cells are the net debt table's, and the reconciliation states only the carrying value.
GAP = "Not supplied: synthetic"
FIGURES = {
    ("T4.4 Income statement", "EBITDA (Reported)"): ("400", "500"),
    ("T4.5 Cash flow statement", "Cash Interest Paid"): ("125", "125"),
    ("T4.6 Balance sheet", "Total Debt"): ("1500", "1400"),
    ("T4.6 Balance sheet", "Cash & Equivalents"): ("300", "275"),
}
CP1_CHECKED = {
    heading: synthetic_table(
        "| Line item | FY2023 | FY2024 | Unit | Basis | Source |",
        *(
            f"| {row} | {' | '.join(FIGURES.get((heading, row), (GAP, GAP)))} "
            "| USD millions | Synthetic. | annual.txt |"
            for row in rows
        ),
    )
    for heading, rows in {
        "T4.4 Income statement": ("EBITDA (Reported)",),
        "T4.5 Cash flow statement": (
            "Net Cash from Operating Activities",
            "Net Cash from Investing Activities",
            "Net Cash from Financing Activities",
            "Net Cash Change",
            "Opening Cash",
            "Closing Cash",
            "Cash Interest Paid",
        ),
        "T4.6 Balance sheet": (
            "Total Assets",
            "Total Liabilities",
            "Total Equity",
            "Total Debt",
            "Cash & Equivalents",
        ),
    }.items()
}
CP1_CHECKED["T4.9 Calculation register"] = synthetic_table(
    "| Metric Name | Formula | Numerator Value | Numerator Source | Denominator Value "
    "| Denominator Source | Period | Currency | Unit | Calculated Value | Calculation Status "
    "| Evidence Quality Tier | Limitations |",
    *(
        f"| {name} | n / d | {num} | annual.txt | {den} | annual.txt | {period} | USD | US$m "
        f"| {value} | Stated | Tier 3 | Synthetic. |"
        for name, rows in (
            ("Total debt / EBITDA", (("1500", "400", "3.75"), ("1400", "500", "2.80"))),
            ("Net debt / EBITDA", (("1200", "400", "3.00"), ("1125", "500", "2.25"))),
            ("EBITDA / cash interest", (("400", "125", "3.20"), ("500", "125", "4.00"))),
        )
        for period, (num, den, value) in zip(("FY2023", "FY2024"), rows, strict=True)
    ),
)
CP1_CHECKED["Debt principal to carrying value"] = synthetic_table(
    "| Period | Contractual principal | Reconciling items | Carrying value | Reporting unit "
    "| Basis and limitation |",
    f"| FY2024 | {GAP} | {GAP} | 1400 | US$m | Synthetic. |",
)
# The Period table the acceptance check needs (R11): the statement columns' dates, so a Net debt
# row dated by the day is found to be a fiscal year (or not).
CP1_CHECKED["Period table"] = synthetic_table(
    "| Period | Start | End |",
    "| FY2023 | 2022-10-01 | 2023-09-30 |",
    "| FY2024 | 2023-10-01 | 2024-09-30 |",
)
PERIOD_HEAD = "| Period | {} | Reporting unit | Basis and limitation |"
DEBT_STACK_HEAD = (
    "| Facility | Ranking | Secured | Amount | Cumulative leverage | Reporting unit "
    "| Basis and limitation |"
)
DEBT_STACK_ROWS = (
    "| Senior secured term loan | 1 | Yes | 1,200 | 2.4 | US$m | Synthetic. |",
    "| Senior notes | 2 | No | 800 | 4.0 | US$m | Synthetic. |",
    (
        "| Subordinated notes | 3 | No | Not supplied: balance not stated "
        "| Not supplied: no balance | US$m | Synthetic. |"
    ),
)
COVENANT_HEAD = (
    "| Test | Threshold | Current | Headroom | Direction | Reporting unit | Basis and limitation |"
)
COVENANT_ROWS = (
    "| Net leverage | 5.0 | 4.2 | 0.8x | Passes at or below | x | Synthetic. |",
    "| Interest cover | 2.0 | 2.6 | 0.6x | Passes at or above | x | Synthetic. |",
    (
        "| Minimum liquidity | 100 | Not supplied: not stated | Not supplied: no current "
        "| Passes at or above | US$m | Synthetic. |"
    ),
)
TRIGGER_HEAD = (
    "| Agency | Trigger | Threshold | Current | Direction | Reporting unit | Basis and limitation |"
)
TRIGGER_ROWS = (
    (
        "| Synthetic agency | Downgrade review: net leverage | 5.5 | 4.2 | Passes below | x "
        "| Synthetic. |"
    ),
)
LIMITS_HEAD = (
    "| Limit | Current exposure | Proposed exposure | Limit value | Reporting unit "
    "| Basis and limitation |"
)
LIMITS_ROWS = (
    "| Single-issuer limit | 3.0 | 4.0 | 5.0 | % NAV | Synthetic. |",
    "| High-yield bucket | 12.0 | Not supplied: no proposal | 15.0 | % NAV | Synthetic. |",
)
PAIR_HEAD = (
    "| Measure | Prior period | Prior | Current period | Current | Reporting unit "
    "| Basis and limitation |"
)
PEER_HEAD = (
    "| Metric | Issuer | Peer low | Peer median | Peer high | Peer count | Reporting unit "
    "| Basis and limitation |"
)
YIELD_HEAD = (
    "| Instrument | Maturity date | Yield | Spread | Quote date | Source class | Reporting unit "
    "| Basis and limitation |"
)
RECOVERY_HEAD = (
    "| Class | Scenario | Claim | Recovery | Recovery % | Reporting unit | Basis and limitation |"
)
ALLOCATION_HEAD = "| Step | Amount | Reporting unit | Basis and limitation |"
ALLOCATION_ONE = "Chart data: value allocation \u2014 scenario 1"
ALLOCATION_TWO = "Chart data: value allocation \u2014 scenario 2"
OWNER_TABLES = {
    "CP-4C": {
        "Chart data: recovery by class": synthetic_table(
            RECOVERY_HEAD,
            "| Senior secured | Base | 1,200 | 1,080 | 90 | US$m | Synthetic. |",
            "| Senior secured | Downside | 1,200 | 720 | 60 | US$m | Synthetic. |",
            "| Unsecured | Base | 800 | 120 | 15 | US$m | Synthetic. |",
            "| Unsecured | Downside | 800 | Not supplied: no downside value "
            "| Not supplied: no downside value | US$m | Synthetic. |",
        ),
        ALLOCATION_ONE: synthetic_table(
            ALLOCATION_HEAD,
            "| Enterprise value | 2,000 | US$m | Synthetic base case. |",
            "| Restructuring costs | -100 | US$m | Synthetic. Available value 1,900. |",
            "| Senior secured distribution | -1,080 | US$m | Synthetic. |",
            "| Unsecured distribution | -120 | US$m | Synthetic. |",
            "| Value not distributed | 700 | US$m | Synthetic. |",
        ),
        ALLOCATION_TWO: synthetic_table(
            ALLOCATION_HEAD,
            "| Enterprise value | 1,500 | US$m | Synthetic downside case. |",
            "| Restructuring costs | -100 | US$m | Synthetic. Available value 1,400. |",
            "| Senior secured distribution | -720 | US$m | Synthetic. |",
            "| Unsecured distribution | -80 | US$m | Synthetic. |",
            "| Value not distributed | 600 | US$m | Synthetic. |",
        ),
    },
    "CP-1B": {
        "Chart data: prior and current results": synthetic_table(
            PAIR_HEAD,
            "| Revenue | FY2023 | 2,100 | FY2024 | 2,250 | US$m | Synthetic. |",
            "| Adjusted EBITDA | FY2023 | 410 | FY2024 | Not supplied: not stated | US$m "
            "| Synthetic. |",
        ),
        "Chart data: margin and KPI changes": synthetic_table(
            PAIR_HEAD,
            "| EBITDA margin | FY2023 | 19.5 | FY2024 | 21.0 | % | Synthetic. |",
            "| Subscribers | FY2023 | 1.2 | FY2024 | 1.4 | m | Synthetic. |",
        ),
    },
    "CP-1C": {
        "Chart data: peer range — percent metrics": synthetic_table(
            PEER_HEAD,
            "| EBITDA margin | 21.0 | 12.0 | 18.5 | 26.0 | 7 | % | Synthetic. |",
            "| FFO / debt | Not supplied: not stated | 8.0 | 15.0 | 22.0 | 6 | % | Synthetic. |",
        ),
        "Chart data: peer range — multiples": synthetic_table(
            PEER_HEAD, "| Total debt / EBITDA | 4.2 | 2.5 | 3.4 | 5.1 | 7 | x | Synthetic. |"
        ),
    },
    "CP-3D": {
        "Chart data: yield against maturity": synthetic_table(
            YIELD_HEAD,
            "| Synthetic 2028 note | 2028-06-15 | 6.4 | +310 bp | 2024-12-31 | Dealer quote "
            "| % | Synthetic. |",
            "| Synthetic 2031 note | 2031-03-01 | Not supplied: no quote "
            "| Not supplied: no quote | 2024-12-31 | Dealer quote | % | Synthetic. |",
        ),
    },
    "CP-1": {
        "Chart data: revenue and EBITDA": synthetic_table(
            PERIOD_HEAD.format("Revenue | Adjusted EBITDA"),
            "| FY2023 | 2,100 | 410 | US$m | Synthetic. |",
            "| FY2024 | 2,250 | Not supplied: the measure is not stated | US$m | Synthetic. |",
        ),
        "Chart data: debt stack": synthetic_table(DEBT_STACK_HEAD, *DEBT_STACK_ROWS),
        "Chart data: EBITDA bridge": synthetic_table(
            "| Step | Amount | Add-Back ID | Reporting unit | Basis and limitation |",
            "| Reported EBITDA | 410 | Not applicable | US$m | Synthetic. |",
            "| Restructuring add-back | 30 | AB-1 | US$m | Synthetic. |",
            "| Disposal | -10 | AB-2 | US$m | Synthetic. |",
            "| Issuer-adjusted EBITDA | 430 | Not applicable | US$m | Synthetic. |",
        ),
    },
    "CP-2H": {
        "Chart data: rating triggers": synthetic_table(TRIGGER_HEAD, *TRIGGER_ROWS),
    },
    "CP-4": {
        "Chart data: covenant headroom": synthetic_table(COVENANT_HEAD, *COVENANT_ROWS),
    },
    "CP-6": {
        "Chart data: portfolio limits": synthetic_table(LIMITS_HEAD, *LIMITS_ROWS),
    },
    "CP-2D": {
        "Chart data: liquidity bridge": synthetic_table(
            "| Step | Amount | Reporting unit | Basis and limitation |",
            "| Opening accessible liquidity | 900 | US$m | Synthetic. |",
            "| Free cash flow | 120 | US$m | Synthetic. |",
            "| Debt repayment | -450 | US$m | Synthetic. |",
            "| Closing accessible liquidity | 570 | US$m | Synthetic. |",
        ),
    },
    "CP-3C": {
        "Chart data: refinancing need": synthetic_table(
            PERIOD_HEAD.format("Debt maturing | Committed resources"),
            "| FY2026 | 500 | 300 | US$m | Synthetic. |",
            "| FY2027 | 1,250 | Not supplied: no commitment is stated | US$m | Synthetic. |",
        ),
    },
}
# Package 5 (2026-11-10): every lane's dated-event table. Synthetic rows; the answer key is here.
EVENT_HEAD = (
    "| Event date | Date precision | Published | Event | Status | Source | Credit relevance |"
)
EVENT_ROWS = (
    "| 2025-03-31 | day | 2024-11-07 | Synthetic note | Scheduled — matures | Filing p.1 | Wall |",
    "| 2025-06 | month | 2025-05-01 | Synthetic call | Historical — noted | Memo | Cost |",
    "| 2025-Q3 | quarter | 2024-11-07 | Synthetic review | Scenario — modelled | Memo | Rating |",
    "| 2026 | year | 2024-11-07 | Synthetic maturity | Scheduled — maturity | Filing p.2 | Wall |",
)
EVENT_LANES = {  # module -> (lane name, a phrase of its catalogue guard the instructions carry)
    "CP-0": ("Sources", "import timestamp"),
    "CP-1A": ("Issuer history", "never fold a later payment"),
    "CP-1B": ("Earnings and guidance", "No guessed next earnings date"),
    "CP-DR": ("Research catalysts", "date-free themes"),
    "CP-NEWS": ("Issuer news catalysts", "date-free themes"),
    "CP-2D": ("Financing", "Maturity is not a refinancing commitment"),
    "CP-2E": ("Hedges", "not effectiveness or fair value"),
    "CP-2H": ("Ratings", "modelled trigger"),
    "CP-3": ("Instruments", "option-exercise"),
    "CP-3C": ("Refinancing", "analyst milestones"),
    "CP-4": ("Legal", "relative condition"),
    "CP-6": ("Decision and watch", "user-entered reminder"),
}
for _module, (_lane, _) in EVENT_LANES.items():
    OWNER_TABLES.setdefault(_module, {})[f"Events: {_lane}"] = synthetic_table(
        EVENT_HEAD, *EVENT_ROWS
    )
OWNER_TABLES["CP-NEWS"] = {
    "Credit event timeline": synthetic_table(
        "| Date | Pillar | Event | Direction | Corroboration | Source |",
        "| 2025-03-31 | Credit | Synthetic note | Neutral | Synthetic filing | Filing p.1 |",
    ),
    **OWNER_TABLES["CP-NEWS"],
    "Source coverage and gaps": synthetic_table(
        "| Lane | Status | Admitted items | Notes |",
        "| Approved news pack | Not supplied | 0 | No News Pack supplied to the fixture |",
        "| Public web search | Not searched | 0 | The fixture does not call public search |",
    ),
}
# Package 6 (2026-11-10): the node/edge maps. Synthetic rows; vocabularies are the owner's ruling.
EDGE_HEAD = "| From | Relationship | Edge type | To | Evidence |"
FACT_TYPES = ("Documentary Fact", "Management Language", "Analyst Interpretation")
MAPS = {  # heading -> (owner, edge types, phrases of its catalogue guard the instructions carry)
    "Map: ownership and control": (
        "CP-1A",
        ("Ownership", "Legal control", "Guarantee", "Other stated"),
        ("Undisclosed percentages stay unknown", "No inferred sponsor willingness"),
    ),
    "Map: operating model to credit": (
        "CP-1A",
        (*FACT_TYPES, "Insufficient Information"),
        ("No weighted cash-flow arrows without amounts",),
    ),
    "Map: credit-risk transmission": (
        "CP-2",
        (*FACT_TYPES, "Insufficient Information"),
        ("Only stated causal links", "likelihood or impact coordinates"),
    ),
    "Map: stress scenario": (
        "CP-2A",
        ("Assumption", "Test outcome", "Explanation"),
        ("not probabilities", "No forecast date from a static stress"),
    ),
    "Map: legal entities": (
        "CP-4",
        ("Ownership", "Guarantee", "Security", "Structural claim"),
        ("narrow registers alone do not establish a complete", "applicable document"),
    ),
    "Map: intercreditor": (
        "CP-4",
        ("Payment rank", "Security rank", "Enforcement control", "Standstill", "Release"),
        ("narrow registers alone do not establish a complete", "no numerical recovery"),
    ),
    "Map: support and contradiction": (
        "CP-5",
        ("Supports", "Contradicts", "Unresolved"),
        ("edge count",),
    ),
}
for _heading, (_module, _types, _) in MAPS.items():
    OWNER_TABLES.setdefault(_module, {})[_heading] = synthetic_table(
        EDGE_HEAD, f"| Synthetic A | Synthetic link | {_types[0]} | Synthetic B | Synthetic p.1 |"
    )
SCORED = (
    "CP-0",
    "CP-1",
    "CP-1A",
    "CP-1B",
    "CP-1C",
    "CP-1D",
    "CP-2",
    "CP-2A",
    "CP-2D",
    "CP-2E",
    "CP-2G",
    "CP-2H",
    "CP-3",
    "CP-3C",
)
SCORED += ("CP-3D", "CP-4", "CP-4C", "CP-5", "CP-6", "CP-DR")
UNSCORED = ("CP-L10", "CP-8", "CP-NEWS")
CONFIDENCE_ROWS = (
    "| Directly Sourced | 8 |\n| Calculated | 2 |\n| Assumption-Based | 2 |\n"
    "| Analyst Inference | 0 |\n| Weak Lineage | 0 |\n| Untraced | 0 |\n| Conflicting | 0 |\n"
    "| Insufficient Information | 0 |\n| Fields present | 95 |\n| Fields total | 100 |\n"
    "| Source gate | pass |\n| CRITICAL | 0 |\n| MATERIAL | 0 |\n| MINOR | 1 |"
)
for _module in SCORED:  # Every module whose method carries the score writes its inputs table.
    OWNER_TABLES.setdefault(_module, {})["Confidence inputs"] = synthetic_table(
        "| Input | Value |", *CONFIDENCE_ROWS.splitlines()
    )
OWNER_PATHWAY = {
    "CP-3": "portfolio_decision",
    "CP-DR": "relative_value",
    "CP-4C": "distressed_restructuring",
    "CP-2H": "distressed_restructuring",
    "CP-6": "portfolio_decision",
    "CP-1B": "earnings_update",
    "CP-1C": "relative_value",
    "CP-3D": "relative_value",
}
OWNER_HEADERS = {
    "CP-4C": RECOVERY_HEAD,
    "CP-1B": PAIR_HEAD,
    "CP-1C": PEER_HEAD,
    "CP-3D": YIELD_HEAD,
    "CP-1": PERIOD_HEAD.format("Revenue | Adjusted EBITDA"),
    "CP-2D": "| Step | Amount | Reporting unit | Basis and limitation |",
    "CP-3C": PERIOD_HEAD.format("Debt maturing | Committed resources"),
    "CP-2H": TRIGGER_HEAD,
    "CP-4": COVENANT_HEAD,
    "CP-6": LIMITS_HEAD,
}


# Data modules owe only `### Bottom line` (ruling 2026-11-11, H2). A copy, not an import: the
# answer key stays independent of prose_checks.DATA_MODULES.
DATA_MODULE_IDS = frozenset({"CP-0", "CP-PARSE", "CP-1", "CP-1C"})
PASSAGES = (
    "### Key findings\n\nLead: Interest cover is thin at 3.1x\n"
    "The synthetic issuer's cover is thin at 3.1x.\n"
    "Basis: annual.txt, page 2\n\n"
    "### Contrary evidence and what would change the view\n\n"
    "Lead: A USD 1,250 million refinancing would change the view\n"
    "Nothing supplied contradicts the view; a USD 1,250 million refinancing would.\n\n"
    "### Limitations\n\n- Lead: The synthetic evidence supports no conclusion\n"
    "  Synthetic data only in the {case} case, so no conclusion carries "
    "weight.\n"
)


# Hand-written: the method's Step 8 formulation (REF_CP-6A_STEPS.md, REF_CP-6A_08), synthetic.
CP6A_POSTURE = (
    "Final Sizing Posture: Requires More Work. The decision is driven by the absence of mandate "
    "and exposure data, because no portfolio limit is supplied, which implies the size is not "
    "established.\nBasis: annual.txt, page 2"
)

# Sections a module owes beside its tables: CP-6's portfolio debate decision (owner, 2026-11-15)
# and CP-3's recovery waterfall, here stating that no enterprise value can be supported (owner,
# 2026-11-15: "1. yes 2. yes 3. yes"; recorded, not refused).
NO_EV = "Not supplied: no enterprise value in the synthetic evidence"
CP3_WATERFALL = [
    "### Recovery waterfall",
    "",
    "| Line | Amount | Low | Base | High | Currency | Scale |",
    "| --- | --- | --- | --- | --- | --- | --- |",
    f"| Enterprise value | — | {NO_EV} | {NO_EV} | {NO_EV} | USD | m |",
    "",
]
# CP-2's credit scorecard registers (owner ruling R9, 2026-11-25), synthetic. The 17 factors and
# the four assessments are typed by hand from the ruling, not read from the code under test.
CP2_FACTORS = (
    *("Scale", "Market position", "Regulatory exposure", "Technology", "Barriers to entry"),
    *("Leverage", "Free cash flow", "Liquidity", "Rating trend", "Geographic diversification"),
    *("Product diversification", "Market share", "Customer concentration", "Market access"),
    *("Maturity profile", "Interest cover", "Financial policy"),
)
CP2_SCORECARD = [
    "### T2.13 - Credit scorecard",
    "",
    "| Factor | Level | Basis |",
    "| --- | --- | --- |",
    *(f"| {factor} | 3 | annual.txt, page 2 |" for factor in CP2_FACTORS[:-1]),
    "| Financial policy | Not scored | No stated policy in the synthetic evidence |",
    "",
    "### T2.14 - Credit assessment",
    "",
    "| Assessment | View | Basis |",
    "| --- | --- | --- |",
    "| Management | Neutral | annual.txt, page 2 |",
    "| Sector Outlook | Positive | annual.txt, page 2 |",
    "| Sponsor Quality | Not assessed | No sponsor in the synthetic evidence |",
    "| Credit Direction | Stable | annual.txt, page 2 |",
    "",
]
# The Risk Rubric's Scale row, typed by hand from § 3 of
# docs/methodology/portfolio-recommendation.md.
RUBRIC_SCALE_ROW = (
    "| 1 | Scale | EBITDA > $1bn — large, diversified issuer with global reach | $500m–$1bn — "
    "strong mid-cap with solid market presence | $200m–$500m — medium-sized, regionally "
    "focused | $100m–$200m — small-scale, limited diversification | < $100m — niche or "
    "subscale, vulnerable to shocks |"
)
OWNED_SECTIONS = {
    "CP-6": [
        "### Portfolio posture",
        "",
        "Lead: The sizing posture requires more work",
        CP6A_POSTURE,
        "",
    ],
    "CP-3": CP3_WATERFALL,
    "CP-2": CP2_SCORECARD,
}


SCREENING_FIXTURE = ROOT / "tests/fixtures/credit-screening/CP-L10.md"


def screening_sections() -> list[str]:
    """The five reader tables, the Confidence inputs table and the 20 registers of Task 1's
    synthetic CP-L10 handoff, as the lines CP-L10 writes in `credit_screening` (its method asks
    for exactly those sections inside `## Findings`; the passages come from `answer`)."""
    text = SCREENING_FIXTURE.read_text(encoding="utf-8")
    start = text.index("### Financial change screen")
    return [*text[start : text.index("\n## Sources")].splitlines(), ""]


def register_rows(module: str, pathway: str | None = None) -> list[str]:
    """The in-scope registers a real handoff of the fifteen scoped modules carries (T4 / OD-01
    presence check), each with the row the method allows for one with nothing to report."""
    rows: list[str] = []
    if module == "CP-1D":
        # Hand-written synthetic answer: mirror the two add-back IDs in OWNER_TABLES["CP-1"]
        # so the runtime check can exercise the cross-module join without analytical claims.
        for ident, heading in (
            ("T1D.1", "Add-Back Register"),
            ("T1D.2", "Achievability Assessment"),
        ):
            rows += [
                f"### {ident} {heading}",
                "",
                synthetic_table(
                    "| Add-Back ID | Synthetic basis |",
                    "| AB-1 | Synthetic fixture; no issuer evidence. |",
                    "| AB-2 | Synthetic fixture; no issuer evidence. |",
                ),
                "",
            ]
    for ident in cpos_launch.required_registers(module, pathway):
        if ident == "gaps_ledger":
            rows += [f"### {ident} - Register", "", "None.", ""]
            continue
        note = "Not supplied: nothing to report"
        rows += [f"### {ident} - Register", "", "| Item | Value |", "| --- | --- |"]
        rows += [f"| Observed | {note} |", ""]
    return rows


def test_cp1d_synthetic_registers_copy_both_cp1_bridge_ids():
    text = "\n".join(register_rows("CP-1D"))

    for ident in ("AB-1", "AB-2"):
        assert text.count(f"| {ident} |") == 2


def coverage_section(module: str) -> list[str]:
    if module not in {"CP-1", "CP-1A", "CP-1B", "CP-1D"}:
        return []
    fixture = (ROOT / "proof" / "handoffs" / f"{module}.md").read_text()
    coverage = fixture.split("### Coverage data\n", 1)[1].split("\n## ", 1)[0]
    return ["### Coverage data", coverage, ""]


def without_coverage_section(raw: str) -> str:
    return re.sub(
        r"^### Coverage data\n.*?(?=^### |^## |\Z)", "", raw, flags=re.MULTILINE | re.DOTALL
    )


def carry_items(context: dict) -> str:
    """Every handoff sent but CP-0's as Basis items: a synthetic answer models a module that cites
    its producers (QA root cause S4, the carry contract)."""
    names = module_names(context.get("run", {}).get("pathway"))
    return "; ".join(f"{names[code]} ({code})" for code in context["handoffs"] if code != "CP-0")


def answer(context: dict, plan_routes: list) -> str:
    # A context a test writes by hand carries no `run`: its pathway is then unnamed (None).
    pathway = context.get("run", {}).get("pathway")
    lines = [f"# {context['module_id']}", "", "## Request", f"{ISSUER} as of {AS_OF}.", ""]
    lines += ["## Sources", ""]
    lines += [f"- {n} {h}" for n, h in context["sources"].items()]
    lines += [f"- {n} {h['sha256']}" for n, h in context["handoffs"].items()]
    lines += [
        "",
        "## Findings",
        "",
        "### Bottom line",
        "",
        "Lead: One item was observed",
        READER_BOTTOM_LINE,
        *([f"Basis: {carry_items(context)}"] if carry_items(context) else []),
        "",
    ]
    if context["module_id"] not in DATA_MODULE_IDS:
        # Check 7: one limitation per module. Digits are spelled out: a bare figure in a passage
        # must be held in a table (fidelity check).
        case = context["module_id"].replace("-", " ").lower()
        words = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
        for digit, word in enumerate(words):
            case = case.replace(str(digit), f" {word} ")
        case = " ".join(case.split())
        lines += [*PASSAGES.format(case=case).splitlines(), ""]
    passages = {"Bottom line", "Key findings", "Contrary evidence and what would change the view"}
    # CP-L10 in the credit screening writes its five reader tables whole (header and rows) from the
    # fixture, so none of its routes is written as a stub table here.
    screening = (context["module_id"], pathway) == ("CP-L10", "credit_screening")
    own = [r for r in plan_routes if r.module_id == context["module_id"] and not screening]
    own = [r for r in own if r.heading not in passages]  # A selector so named is the passage.
    for route in own:
        lines += [f"### {route.heading}", ""]
        if route.kind == "chart":
            lines += [CHART_TABLES[route.heading], ""]
        elif route.kind == "table":
            lines += ["| Item | Value |", "| --- | --- |", "| Observed | 1 |", ""]
        else:
            lines += ["Lead: One finding was located", "A located finding.", ""]
    if context["module_id"] == "CP-1":  # Every pathway asks CP-1 for all four chart tables.
        routed = {r.heading for r in own}
        for heading, table in CHART_TABLES.items():
            if heading not in routed:
                lines += [f"### {heading}", "", table, ""]
    if context["module_id"] == "CP-1":  # ... and the net debt table (owner, 2026-11-12).
        lines += ["### Net debt data", "", NET_DEBT_TABLE, ""]
        lines += [part for h, t in CP1_CHECKED.items() for part in (f"### {h}", "", t, "")]
        lines += ["### Post-balance-sheet adjustments", "", POST_BS_NONE, ""]
        lines += ["### Pro forma interest and cover", "", PRO_FORMA_NONE, ""]
    for heading, table in OWNER_TABLES.get(context["module_id"], {}).items():
        lines += [f"### {heading}", "", table, ""]
    lines += OWNED_SECTIONS.get(context["module_id"], [])
    lines += coverage_section(context["module_id"])
    # The fixture slice carries the screening's own tables and registers; every other module
    # writes the registers its pathway's method requires.
    lines += screening_sections() if screening else register_rows(context["module_id"], pathway)
    for heading in ("Calculations", "Gaps", "Next module"):
        held = heading == "Calculations" and context["module_id"] not in DATA_MODULE_IDS
        # The passage figures (fidelity check) are held in a table outside the passages.
        table = [
            "| Item | Value |",
            "| --- | --- |",
            "| Cover | 3.1x |",
            "| Refinancing | USD 1,250 million |",
        ]
        lines += [f"## {heading}", "", *(table if held else ["None."]), ""]
    return "\n".join(lines)


ONE_WIDTH = "one_width"  # the marker of a test that cannot run a launch at two modules at once


def pytest_generate_tests(metafunc):
    """Run each launcher test that uses the fake provider at the default width (1, variable unset),
    explicit ``CREDIT_OS_PARALLEL_MODULES=1``, and opted into two at once
    (``CREDIT_OS_PARALLEL_MODULES=2``). A test marked `one_width` makes no launch that reads the
    width (it refuses before the module loop, or calls `run_live_handoffs` itself), so it runs
    once."""
    if "provider" in metafunc.fixturenames:
        once = metafunc.definition.get_closest_marker(ONE_WIDTH) is not None
        widths = (None,) if once else (None, 1, 2)
        ids = [{None: "default-one", 1: "explicit-one", 2: "two-at-once"}[w] for w in widths]
        metafunc.parametrize("provider", widths, indirect=True, ids=ids)


def launched_widths(folder: Path) -> list[int]:
    """The width of every launch recorded under ``folder`` (`launch_started`)."""
    return [
        event["modules_at_once"]
        for log in sorted(folder.rglob("events.jsonl"))
        for event in read_events(log)
        if event["event"] == "launch_started"
    ]


def assert_called(provider, modules) -> None:
    """The fake was called once for each of ``modules``: in plan order one module at a time;
    with more in flight the calls of independent modules come in either order, so only which
    modules were called is compared."""
    called = tuple(c[0] for c in provider.calls)
    if provider.width == 1:
        assert called == tuple(modules)
    else:
        assert sorted(called) == sorted(modules)


@pytest.fixture
def provider(monkeypatch, request, tmp_path):
    """Historical HTTP integration fake; it never creates a real transport or makes a request."""
    calls = []
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    # Each test that takes this fixture runs three times (`pytest_generate_tests`): at the default
    # width (1, variable unset), explicit 1 (CREDIT_OS_PARALLEL_MODULES=1), and two at once
    # (CREDIT_OS_PARALLEL_MODULES=2). A launch test checks that its width reached the launch.
    width = getattr(request, "param", None)  # another file that borrows the fixture runs it once
    if width is None:
        monkeypatch.delenv(cpos_launch.PARALLEL_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, str(width))
    provider.width = 1 if width is None else width
    yield from _provider(monkeypatch, calls)
    once = request.node.get_closest_marker(ONE_WIDTH) is not None
    if hasattr(request, "param") and not once:
        expected = 1 if width is None else width
        assert expected in launched_widths(tmp_path), (
            f"no launch of this test ran at width {expected}: mark it `{ONE_WIDTH}` with the reason"
        )


def use_legacy_handoff_contracts(monkeypatch):
    # Old fixture replies use their original transport contract. proof/test_launcher.py proves
    # the new instruction pins with the current canned Copilot replies.
    current_instructions = cpos_launch._instructions

    def old_instructions(run, module, routes, *, context):
        return (
            current_instructions(run, module, routes, context=context)
            .replace(cpos_launch.READER_METADATA_RULES.encode(), b"", 1)
            .replace(cpos_launch.coverage_instructions(module).encode(), b"", 1)
            .replace(cpos_launch.split_cell_instructions(module).encode(), b"", 1)
            .replace(cpos_launch.MARKET_YIELD_RULE.encode(), b"", 1)
            .replace(cpos_launch.UNCONFIRMED_QUOTE_RULE.encode(), b"", 1)
            .replace(cpos_launch.RATE_GRID_RULE.encode(), b"", 1)
        )

    monkeypatch.setattr(cpos_launch, "_instructions", old_instructions)
    monkeypatch.setattr(
        cpos_launch,
        "FORECAST_BLOCK",
        cpos_launch.FORECAST_BLOCK.replace(FORECAST_LINES_RULE, "\n\n"),
    )
    layer1_pin = f"{cpos_launch.LAYER1_FORECAST_CHECK_PIN}. "
    legacy_layer1 = cpos_launch.LAYER1_FORECAST_BLOCK.removeprefix(layer1_pin)
    monkeypatch.setattr(cpos_launch, "LAYER1_FORECAST_BLOCK", legacy_layer1)


def _provider(monkeypatch, calls):
    use_legacy_handoff_contracts(monkeypatch)
    monkeypatch.setattr(cpos, "_require_live_route", lambda config: None)
    monkeypatch.setattr(cpos_launch, "_require_live_route", lambda config: None)

    def historical_route(config, live, ruling):
        if live and ruling is None:
            raise LaunchRefused(f"--live needs --ruling docs/rulings/<file>.md naming {config}")
        if ruling is not None:
            check_ruling(config, ruling)
        if live:
            from deploy_workflow.model.adapter import KEY_VARIABLES

            key = KEY_VARIABLES[CONFIGS[config].provider]
            if not os.environ.get(key):
                raise LaunchRefused(f"--live needs {key} in the launching environment")

    monkeypatch.setattr(cpos_launch, "_check_cli_route", historical_route)

    def historical_adapter(selected, ruling, environ, rulings_root):
        return LiveAdapter(
            ModelSpec(selected.config_id, selected.provider, selected.model, selected.effort),
            ruling,
            transport=lambda request: pytest.fail("the historical fake never uses HTTP transport"),
            environ=environ,
            rulings_root=rulings_root,
        )

    monkeypatch.setattr(cpos, "live_adapter_for", historical_adapter)

    def complete(self, request, **kwargs):
        context = json.loads(request.messages[1].text)
        calls.append((context["module_id"], self.config_id, request.effort))
        if any(hosted_kind(t) for t in request.tools):
            provider.searched.append(context["module_id"])
        provider.systems.setdefault(context["module_id"], request.messages[0].text)
        # The real provider body builder must accept what the handoff loop sends this model.
        provider.models.add(json.loads(build(self._model, request, "not-a-real-key").body)["model"])
        turn = Turn(
            "",
            (ToolCall(str(len(calls)), "write_handoff", {"markdown": provider.answer(context)}),),
            Usage(
                input_tokens=10,
                cached_read_tokens=0,
                cache_write_tokens=0,
                output_tokens=5,
                reasoning_tokens=0,
            ),
            "tool_use",
            provider.reported,
            "fake",
            200,
            # OpenRouter's charge is the billed amount; the others price from token counts.
            billed_usd=Decimal("0.01") if self.config_id == "deepseek-max" else None,
        )
        return AdapterReply(
            "ok",
            turn,
            None,
            200,
            None,
            None,
            1,
            2,
            turn.usage,
            billed_usd=turn.billed_usd,
            compactions=provider.compactions.get(context["module_id"], ()),
        )

    monkeypatch.setattr(LiveAdapter, "complete", complete)
    provider.calls = calls
    provider.compactions = {}  # module -> the compactions its call reports (Copilot only)
    provider.searched = []
    provider.systems = {}
    provider.models = set()
    provider.reported = "fake"
    provider.answer = lambda context: pytest.fail("no answer set")
    yield provider


# The cap these tests launch at: 15, except in a pathway whose own cap is lower (the credit
# screening's USD 10, owner ruling R12), where a higher one is refused.
LAUNCH_CAP = {"credit_screening": "10"}


def launch(tmp_path: Path, *extra: str, pathway: str = "covenant_refinancing") -> list[str]:
    return [
        *("--context", str(context_file(tmp_path, pathway))),
        *("--sources", str(issuer_folder(tmp_path))),
        *("--config", "sol-medium", "--cap", LAUNCH_CAP.get(pathway, "15")),
        *("--out", str(tmp_path / "out")),
        *extra,
    ]


def test_folder_files_are_pinned_and_unusable_ones_reported(tmp_path):
    folder = issuer_folder(tmp_path)
    prepared = prepare(
        context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15"
    )
    assert set(prepared.plan.sources) == {"annual.txt", "filings/notes.md", "context"}
    assert prepared.plan.sources["annual.txt"].sha256 == (
        hashlib.sha256(b"Net sales were 100.").hexdigest()
    )
    assert prepared.ignored == ("chart.png",)
    # Relative, like the retained manifests, so a run folder still resolves from another checkout.
    pin = prepared.plan.sources["annual.txt"]
    assert not Path(pin.path).is_absolute()
    assert (tmp_path / "out" / pin.path).resolve() == (folder / "annual.txt").resolve()
    assert not Path(prepared.plan.sources["context"].path).is_absolute()


def test_underscore_folders_are_reported_rather_than_silently_dropped(tmp_path):
    folder = issuer_folder(tmp_path)
    (folder / "_archive").mkdir()
    (folder / "_archive/old.txt").write_text("Old filing.")
    prepared = prepare(
        context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15"
    )
    assert "_archive/old.txt" in prepared.ignored
    assert "_archive/old.txt" not in prepared.plan.sources


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        ("filing.htm", "<html><head><title>Skip</title></head><body><p>Net sales were 100.</p>"),
        ("filings/8-K.HTML", "<html><body><p>Net sales were 100.</p><script>x()</script></body>"),
        ("legacy.html", b"<html><meta charset='windows-1252'><p>Net sales were 100. Caf\xe9</p>"),
    ],
)
def test_html_filings_reach_the_model_as_visible_text(tmp_path, name, raw):
    folder = issuer_folder(tmp_path)
    (folder / name).parent.mkdir(exist_ok=True)
    original = raw if isinstance(raw, bytes) else raw.encode()
    (folder / name).write_bytes(original)
    prepared = prepare(
        context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15"
    )
    key = name + ".jsonl"
    pinned = (tmp_path / "out" / prepared.plan.sources[key].path).read_bytes()
    assert prepared.plan.sources[key].sha256 == hashlib.sha256(pinned).hexdigest()
    text = "\n".join(_pages(key, pinned))
    assert "Net sales were 100." in text
    assert "<p>" not in text and "x()" not in text and "Skip" not in text
    # The filed document stays identifiable from what the model reads.
    assert name in text and hashlib.sha256(original).hexdigest() in text


def test_word_documents_reach_the_model_as_text(tmp_path):
    from test_docx_text import docx, para

    folder = issuer_folder(tmp_path)
    original = docx(para("<w:t>Net sales were 100.</w:t>"))
    (folder / "lender memo.docx").write_bytes(original)
    prepared = prepare(
        context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15"
    )
    key = "lender memo.docx.jsonl"
    pinned = (tmp_path / "out" / prepared.plan.sources[key].path).read_bytes()
    assert prepared.plan.sources[key].sha256 == hashlib.sha256(pinned).hexdigest()
    text = "\n".join(_pages(key, pinned))
    assert "Net sales were 100." in text and "<w:" not in text
    assert "lender memo.docx" in text and hashlib.sha256(original).hexdigest() in text
    assert "lender memo.docx" not in prepared.ignored


@pytest.mark.parametrize("html", ["10-K.html", "filings/8-K.HTM"])
def test_html_filing_and_a_file_named_like_its_text_refuse_instead_of_overwriting(tmp_path, html):
    # S01-A01/C03: an HTML filing is pinned as `<name>.jsonl`. Before the fix a real file of that
    # name replaced the filing's entry without a word (the filing vanished from the sources and
    # was not listed as ignored). Expected, by hand: LaunchRefused naming both files and the
    # shared source key, and no request written.
    folder = issuer_folder(tmp_path)
    (folder / html).write_text("<html><body><p>FY2025 revenue 1,234</p></body></html>")
    (folder / f"{html}.jsonl").write_text(json.dumps({"page": 1, "text": "older extract"}) + "\n")
    expected = f"--sources: {html} and {html}.jsonl would both be source {html}.jsonl"
    with pytest.raises(LaunchRefused, match=re.escape(expected)):
        prepare(context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15")
    assert not (tmp_path / "out" / "workflow.json").exists()


def test_html_filings_use_the_page_size_of_the_cp_os_loop(tmp_path):
    # cp-os PAGE_CHARS is 3,000. convert_html runs prose together (102,760 characters on one line of
    # the TDG 10-K), so long lines are split too, and no read of eight pages passes about 24 KB.
    folder = issuer_folder(tmp_path)
    paragraphs = "".join(f"<p>Line {n} of the filing.</p>" for n in range(5000))
    long_line = "y" * 5000
    (folder / "filing.htm").write_text(f"<html><body>{paragraphs}<p>{long_line}</p></body></html>")
    prepared = prepare(
        context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15"
    )
    key = "filing.htm.jsonl"
    pages = _pages(key, (tmp_path / "out" / prepared.plan.sources[key].path).read_bytes())
    assert len(pages) > 30
    assert max(map(len, pages)) <= 3000
    text = "".join(pages)
    assert text.replace("\n", "").count("y") == 5000  # Nothing lost where a long line splits.
    assert [f"Line {n} of" in text for n in (0, 2500, 4999)] == [True, True, True]
    assert text.index("Line 0 of") < text.index("Line 2500 of") < text.index("Line 4999 of")


def test_context_file_inside_the_folder_is_not_counted_as_issuer_evidence(tmp_path):
    folder = issuer_folder(tmp_path)
    inside = folder / "context.json"
    inside.write_text(context_file(tmp_path).read_text())
    prepared = prepare(inside, folder, tmp_path / "out", config="sol-medium", cap="15")
    assert set(prepared.plan.sources) == {"annual.txt", "filings/notes.md", "context"}


def blank_pdf(path: Path) -> None:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    with path.open("wb") as stream:
        writer.write(stream)


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        (lambda f: (f / "bad.txt").write_bytes(b"\xff\xfe\x00"), "bad.txt"),
        (lambda f: (f / "fake.pdf").write_bytes(b"%PDF-broken"), "fake.pdf"),
        (lambda f: blank_pdf(f / "scan.pdf"), "scan.pdf"),
    ],
)
def test_unreadable_source_refused_before_anything_is_written(tmp_path, capsys, damage, reason):
    argv = launch(tmp_path)
    damage(tmp_path / "issuer")
    assert main(argv) == 2
    assert reason in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("folder", ["missing", "empty", "a-file"])
def test_folder_must_hold_usable_files(tmp_path, capsys, folder):
    (tmp_path / "empty").mkdir()
    (tmp_path / "a-file").write_text("x")
    code = main(
        [
            *("--context", str(context_file(tmp_path)), "--sources", str(tmp_path / folder)),
            *("--config", "sol-medium", "--cap", "15", "--out", str(tmp_path / "out")),
        ]
    )
    assert code == 2
    assert folder in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_context_sets_run_identity_modules_and_report_routes(tmp_path):
    prepared = prepare(
        context_file(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    run = prepared.plan.run
    assert (run.issuer_id, run.issuer_name, run.as_of.isoformat()) == ("nbg", ISSUER, AS_OF)
    assert run.pathway == "covenant_refinancing"
    assert "CP-MODEL" not in run.requested_modules
    assert prepared.ordered == COVENANT_MODULES
    assert prepared.plan.execution == "live-provider"
    assert {
        (r.block_id, r.module_id, r.heading, r.kind) for r in prepared.plan.layout.routes
    } == COVENANT_ROUTES
    assert "maturity-wall" not in prepared.omitted


def test_selected_method_and_report_selectors_reach_the_instructions(tmp_path):
    prepared = prepare(
        context_file(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    text = (tmp_path / "out" / prepared.plan.instructions["CP-4"].path).read_text()
    method = ROOT / "docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/SKILL.md"
    # Every module is sent its method without the block's repeats since 2026-11-25
    # (`TRIMMED_METHODS`):
    # the block it carries is `method_text`, and each file's heading still names the file's sha.
    assert cpos_launch.method_text("CP-4") in text
    assert hashlib.sha256(method.read_bytes()).hexdigest() in text
    assert "### Covenant tests and headroom" in text
    assert "search_source" in text  # runs/cpos-launch-live-001 read whole filings unprompted.
    assert ISSUER in text and AS_OF in text


def test_instructions_ask_for_the_reader_passages_and_keep_the_method_verbatim(tmp_path):
    prepared = prepare(
        context_file(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    text = (tmp_path / "out" / prepared.plan.instructions["CP-4"].path).read_text()
    assert "### Reader summary" not in text and "Reader summary" not in text
    assert "open `## Findings` with these four sections" in text
    method = ROOT / "docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/SKILL.md"
    block = cpos_launch.method_text("CP-4")  # CP-4's method less its repeats (`TRIMMED_METHODS`)
    assert block in text
    assert hashlib.sha256(method.read_bytes()).hexdigest() in text
    assert text.index("`### Bottom line`") < text.index(block)
    # Every module is in `TRIMMED_METHODS`; each file sent is still named with its own sha256.
    for name, section in cpos_launch.method_sections("CP-4"):
        assert cpos_launch.method_heading(name, section) in text, name


def test_explicit_modules_narrow_the_run_and_keep_dependencies(tmp_path):
    prepared = prepare(
        context_file(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
        modules=("CP-4",),
    )
    assert prepared.ordered == ("CP-0", "CP-1", "CP-4")
    assert "liquidity-runway" in prepared.omitted


@pytest.mark.parametrize("module", ["CP-MEMO", "CP-OS", "NOPE"])
def test_modules_without_a_launchable_method_are_refused(tmp_path, capsys, module):
    assert main([*launch(tmp_path), "--modules", module]) == 2
    assert module in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("cap", ["0", "-1", "nan", "inf", "lots"])
def test_cap_must_be_a_positive_finite_amount(tmp_path, cap):
    argv = launch(tmp_path)
    argv[argv.index("--cap") + 1] = cap
    with pytest.raises(SystemExit) as stopped:
        main(argv)
    assert stopped.value.code == 2


def test_modules_that_fill_no_report_section_are_refused(tmp_path, capsys):
    # CP-1A has no section in the covenant report, and completion needs a populated deliverable.
    assert main([*launch(tmp_path), "--modules", "CP-1A"]) == 2
    assert "report section" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_cap_too_small_for_one_call_is_refused_offline(tmp_path, capsys):
    # gpt-6.1-sol holds USD 5.73 per call at 32,000 output tokens (seen from the live budget).
    argv = launch(tmp_path)
    argv[argv.index("--cap") + 1] = "5"
    assert main(argv) == 2
    assert "--cap" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_the_offline_cap_check_holds_the_research_modules_search_fee_when_it_will_search(tmp_path):
    # The live loop holds USD 0.16 more for each CP-DR call when the ruling lists web-search
    # (16 calls at USD 0.01; tests/test_handoff_loop.py). The offline check holds the same.
    context, folder = context_file(tmp_path), issuer_folder(tmp_path)

    def hold(cap: str, out: str, **extra: bool) -> Decimal:
        return prepare(
            context,
            folder,
            tmp_path / out,
            config="sol-medium",
            cap=cap,
            modules=("CP-DR",),
            **extra,
        ).hold

    plain = hold("20", "a")
    assert hold("20", "b", web_search=True) - plain == Decimal("0.16")
    between = str(plain + Decimal("0.05"))  # fits one call without search, not with it
    hold(between, "c")
    with pytest.raises(LaunchRefused, match="--cap"):
        hold(between, "d", web_search=True)


def with_case_kind(path: Path, kind: str) -> Path:
    data = json.loads(path.read_text())
    data["run"]["case_kind"] = kind
    path.write_text(json.dumps(data))
    return path


STANDING = ROOT / "docs/rulings/2026-11-11-run-start-submit.md"


def historical_search_ruling(
    tmp_path: Path,
    monkeypatch,
    *,
    configs: str = "sol-medium opus-medium",
    grant: bool = True,
):
    """A test-local copy of the retired OpenAI route grant used for historical behavior checks."""
    from deploy_workflow.model import adapter

    root = tmp_path / "historical-rulings"
    root.mkdir(exist_ok=True)
    ruling = root / "openai-search.md"
    ruling.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-05\n"
        f"configs: {configs}{' web-search' if grant else ''}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", root)
    return ruling


def search_holds(
    tmp_path: Path, kind: str, ruling: Path
) -> tuple[Decimal, Decimal, list[str], str]:
    """The CP-DR hold without and with the ruling's search, the launcher's argv and its Web line."""
    argv = launch(tmp_path, "--modules", "CP-DR", "--ruling", str(ruling))
    context = with_case_kind(tmp_path / "context.json", kind)
    holds = [
        prepare(
            context,
            tmp_path / "issuer",
            tmp_path / name,
            config="sol-medium",
            cap="15",
            modules=("CP-DR",),
            web_search=searching,
        ).hold
        for name, searching in (("plain", False), ("search", True))
    ]
    return holds[0], holds[1], argv, kind


def test_a_synthetic_case_holds_no_search_fee_and_the_launcher_says_why(
    tmp_path, capsys, monkeypatch
):
    # One rule (model/handoff.py web_search_offered): the offline check holds what the loop holds.
    ruling = historical_search_ruling(tmp_path, monkeypatch)
    plain, searching, argv, _ = search_holds(tmp_path, "synthetic", ruling)
    assert searching == plain
    assert main(argv) == 0
    assert "Web:      off: synthetic case" in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["public", "private"])
def test_a_public_or_private_case_holds_the_search_fee_and_the_launcher_says_it_searches(
    tmp_path, capsys, kind, monkeypatch
):
    ruling = historical_search_ruling(tmp_path, monkeypatch)
    plain, searching, argv, _ = search_holds(tmp_path, kind, ruling)
    assert searching - plain == Decimal("0.16")
    assert main(argv) == 0
    assert "Web:      CP-DR searches the web" in capsys.readouterr().out


def test_a_ruling_that_lists_web_search_makes_the_command_line_check_the_search_hold(
    tmp_path, capsys, monkeypatch
):
    no_search = historical_search_ruling(tmp_path, monkeypatch, configs="sol-medium", grant=False)
    base = launch(tmp_path, "--modules", "CP-DR")
    plain = prepare(
        tmp_path / "context.json",
        tmp_path / "issuer",
        tmp_path / "probe",
        config="sol-medium",
        cap="15",
        modules=("CP-DR",),
    )
    base[base.index("--cap") + 1] = str(plain.hold + Decimal("0.05"))
    assert main([*base, "--ruling", str(no_search)]) == 0  # no web-search in this ruling
    base[base.index("--out") + 1] = str(tmp_path / "out2")
    assert main([*base, "--ruling", str(historical_search_ruling(tmp_path, monkeypatch))]) == 2
    assert "--cap" in capsys.readouterr().err


def test_cap_is_sized_for_the_largest_module_not_the_smallest(tmp_path, capsys):
    # claude-opus-5-5 holds about USD 1.5 for CP-3's 105 KB instructions, USD 0.7 for CP-2's 6 KB.
    argv = launch(tmp_path, pathway="credit_snapshot")
    argv[argv.index("sol-medium")] = "opus-medium"
    argv[argv.index("--cap") + 1] = "1"
    assert main(argv) == 2
    assert "--cap" in capsys.readouterr().err


def test_invalid_context_is_refused_with_its_problem(tmp_path, capsys):
    argv = launch(tmp_path)
    (tmp_path / "context.json").write_text('{"schema": "wrong"}')
    assert main(argv) == 2
    assert "schema" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.one_width  # refuses before the module loop: no launch reads the width
def test_without_live_nothing_is_sent_and_the_plan_is_shown(tmp_path, provider, capsys):
    assert main(launch(tmp_path)) == 0
    printed = capsys.readouterr().out
    assert provider.calls == []
    assert not (tmp_path / "out/live").exists()
    assert "gpt-6.1-sol" in printed and "medium" in printed
    assert "CP-4" in printed and "annual.txt" in printed and "chart.png" in printed
    assert "maturity-wall" in printed
    assert "5.73" in printed  # The per-call hold, seen from the live budget.


@pytest.mark.one_width  # refuses before the module loop: no launch reads the width
@pytest.mark.parametrize("missing", ["ruling", "key", "config-not-in-ruling"])
def test_live_gates_refuse_before_any_provider_call(
    tmp_path, provider, monkeypatch, capsys, missing
):
    argv = [*launch(tmp_path), "--live", "--ruling", str(RULING)]
    if missing == "ruling":
        argv = argv[:-2]
    elif missing == "key":
        monkeypatch.delenv("OPENAI_API_KEY")
    else:
        argv[argv.index("sol-medium")] = "sol-high"
    assert main(argv) == 2
    error = capsys.readouterr().err
    assert {"ruling": "--ruling", "key": "OPENAI_API_KEY", "config-not-in-ruling": "sol-high"}[
        missing
    ] in error
    assert "not-a-real-key" not in error
    assert provider.calls == []


@pytest.mark.parametrize(
    ("config", "key", "model", "effort"),
    [
        ("sol-medium", "OPENAI_API_KEY", "gpt-6.1-sol", "medium"),
        ("sol-high", "OPENAI_API_KEY", "gpt-6.1-sol", "high"),
        ("opus-medium", "ANTHROPIC_API_KEY", "claude-opus-5-5", "medium"),
        ("deepseek-max", "OPENROUTER_API_KEY", "deepseek/deepseek-v4.1-flash-1017", "max"),
    ],
)
def test_selected_model_and_effort_reach_every_provider_request(
    tmp_path, provider, monkeypatch, config, key, model, effort
):
    from deploy_workflow.model import adapter

    monkeypatch.setenv(key, "not-a-real-key")
    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", tmp_path)
    ruling = tmp_path / "all-configs.md"
    ruling.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-05\n"
        "configs: sol-medium sol-high opus-medium deepseek-max\n"
    )
    argv = [*launch(tmp_path), "--modules", "CP-4", "--live", "--ruling", str(ruling)]
    argv[argv.index("sol-medium")] = config
    routes = prepare_routes(tmp_path, config)
    provider.answer = lambda context: answer(context, routes)
    assert main(argv) == 0
    assert [c[0] for c in provider.calls] == ["CP-0", "CP-1", "CP-4"]
    assert {(c[1], c[2]) for c in provider.calls} == {(config, effort)}
    assert provider.models == {model}
    records = [
        json.loads(line)
        for log in (tmp_path / "out/live").rglob("*.jsonl")
        for line in log.read_text().splitlines()
    ]
    assert len(records) == 3
    assert {(r["requested_model"], r["requested_effort"]) for r in records} == {(model, effort)}
    assert {r["provider"] for r in records} == {key.split("_")[0].lower()}


def prepare_routes(
    tmp_path: Path, config: str, modules: tuple[str, ...] | None = ("CP-4",)
) -> list:
    return list(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config=config,
            cap="15",
            modules=modules,
        ).plan.layout.routes
    )


KEY_FIGURES = (
    "| Measure | Value | Period | Source |\n| --- | --- | --- | --- |\n"
    "| Interest cover | 3.1x | FY2024 | Canonical data foundation (CP-1) |\n"
    "| Refinancing due | USD 1,250 million | FY2024 | Canonical data foundation (CP-1) |"
)


def short_snapshot_answer(context: dict, routes: list) -> str:
    """CP-L10's answer in the new format, hand-written: the four reader passages, a Key figures
    table whose Source column names CP-1, and no calculation. CP-0 and CP-1 answer as usual."""
    if context["module_id"] == "CP-1":  # the figures CP-L10 copies
        held = (
            "| Item | Value |\n| --- | --- |\n| Cover | 3.1x |\n| Refinancing | USD 1,250 million |"
        )
        return answer(context, routes).replace(
            "## Calculations\n\nNone.", f"## Calculations\n\n{held}", 1
        )
    if context["module_id"] != "CP-L10":
        return answer(context, routes)
    lines = ["# CP-L10", "", "## Request", f"{ISSUER} as of {AS_OF}.", "", "## Sources", ""]
    lines += [f"- {n} {h}" for n, h in context["sources"].items()]
    lines += [f"- {n} {h['sha256']}" for n, h in context["handoffs"].items()]
    lines += [
        *("", "## Findings", "", "### Bottom line", ""),
        (
            "Creditors are covered today but only just: cover is thin at 3.1x, so the near-term "
            "refinancing decides the view."
        ),
        "; ".join(["Basis: annual.txt, page 2", carry_items(context)]).rstrip("; "),
        *("", "### Key findings", ""),
        "Cover is thin at 3.1x, which leaves little room for a weaker year.",
        "Basis: annual.txt, page 2",
        *("", "### Contrary evidence and what would change the view", ""),
        "Nothing supplied contradicts the view; a USD 1,250 million refinancing would.",
        *("", "### Limitations", ""),
        "- Only the financial statements were read, so the business view is not tested here.",
        *("", "### Key figures", "", KEY_FIGURES),
        *("", "## Calculations", "", "None.", "", "## Gaps", "", "None.", "", "## Next module"),
        *("", "None.", ""),
    ]
    return "\n".join(lines)


def test_short_snapshot_plans_exactly_cp0_cp1_and_cp_l10_in_order(tmp_path):
    """Owner, 2026-11-11: its own pathway of CP-0, CP-1 and one CP-L10 page; no CP-DR, CP-2E,
    CP-MODEL or CP-2G (the others' exception). The expected order is written by hand."""
    prepared, _ = all_instructions(tmp_path, "short_snapshot")
    assert tuple(prepared.plan.instructions) == SHORT_SNAPSHOT
    assert prepared.plan.run.requested_modules == ("CP-0", "CP-1", "CP-L10")
    assert prepared.ordered == SHORT_SNAPSHOT
    assert {r.module_id for r in prepared.plan.layout.routes} == {"CP-L10"}
    assert prepared.layout.title.endswith("Short Credit Snapshot")


def test_the_other_presets_do_not_gain_cp_l10():
    from deploy_vii.contracts import PATHWAY_MODULES as PRESETS

    # Owner, 2026-11-25 (R12): the credit screening runs CP-L10 for its five screens as well.
    own = ("short_snapshot", "credit_screening")
    assert all("CP-L10" not in m for p, m in PRESETS.items() if p not in own)


def test_cp_l10_is_a_prose_module_sent_the_reader_passages_and_its_own_method(tmp_path):
    _, texts = all_instructions(tmp_path, "short_snapshot")
    head, _, method = texts["CP-L10"].partition(cpos_launch.METHOD_MARK)
    method = " ".join(method.split())
    assert "### Key findings" in head and "### Contrary evidence" in head
    assert "### Key figures" in head
    assert "short version of the credit snapshot" in method
    assert "copied exactly from the CP-1 handoff" in method
    assert "financial change screen" not in method.lower()


@pytest.mark.one_width  # calls run_live_handoffs itself, whose default is 1
def test_a_short_snapshot_still_runs_end_to_end_through_the_lower_level_functions(
    tmp_path, provider, capsys
):
    """The launcher refuses a new short-snapshot run (`main`); `prepare` and `run_live_handoffs`,
    which read past and retained runs, still carry it to a verified delivery."""
    launch(tmp_path, pathway="short_snapshot")  # writes the context and the issuer folder
    prepared = prepare(
        tmp_path / "context.json",
        tmp_path / "issuer",
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    routes = list(prepared.plan.layout.routes)
    provider.answer = lambda context: short_snapshot_answer(context, routes)
    run_live_handoffs(
        prepared.manifest,
        prepared.directory,
        ruling=RULING,
        check=checker(prepared.layout),
        config="sol-medium",
    )
    out = tmp_path / "out"
    assert tuple(c[0] for c in provider.calls) == SHORT_SNAPSHOT
    delivered = next((out / "deliveries").glob("*/delivery.json"))
    assert verify_delivery(next(out.glob("delivery-*.json")), delivered.parent) == delivered
    assert "Short Credit Snapshot" in json.loads(delivered.read_text())["scope"]


def short_snapshot_issues(
    tmp_path, change, cp1=b"# upstream\nCover 3.1x; refinancing USD 1,250 million."
):
    prepared, task, context = good_task(tmp_path, "CP-L10", "short_snapshot")
    task = dataclasses.replace(task, handoffs={"CP-1": cp1})
    context["handoffs"] = {"CP-1": {"sha256": hashlib.sha256(cp1).hexdigest()}}
    raw = change(short_snapshot_answer(context, list(prepared.plan.layout.routes)))
    return _checked_handoff(task, raw.encode(), checker(prepared.layout))


def test_the_checker_accepts_a_good_short_snapshot(tmp_path):
    assert short_snapshot_issues(tmp_path, lambda raw: raw) == ()


def test_a_key_figure_that_cp1_never_states_is_refused_naming_it(tmp_path):
    """The figure is in the Key figures table and the Bottom line, so the fidelity check alone
    accepts it; the Key figures check holds it to the CP-1 handoff the module was sent."""
    issues = short_snapshot_issues(tmp_path, lambda raw: raw.replace("3.1x", "9.9x"))
    assert any("Key figures" in i and "9.9" in i for i in issues), issues


def test_the_good_short_snapshot_passes_the_key_figures_check(tmp_path):
    assert short_snapshot_issues(tmp_path, lambda raw: raw) == ()


def test_a_key_figure_that_drops_cp1s_sign_is_refused(tmp_path):
    cp1 = b"# upstream\nChange -3.1x; refinancing USD 1,250 million."
    issues = short_snapshot_issues(tmp_path, lambda raw: raw, cp1=cp1)
    assert any("Key figures" in i and "3.1x" in i for i in issues), issues


def test_a_second_key_figures_table_is_refused(tmp_path):
    extra = "\n\n" + KEY_FIGURES.replace("3.1x", "9.9x")
    issues = short_snapshot_issues(
        tmp_path, lambda raw: raw.replace(KEY_FIGURES, KEY_FIGURES + extra)
    )
    assert any("Key figures" in i and "9.9x" in i for i in issues), issues
    assert any("exactly one table" in i for i in issues), issues


def test_no_cp1_handoff_means_the_key_figures_are_refused_not_skipped(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-L10", "short_snapshot")
    task = dataclasses.replace(task, handoffs={})
    context["handoffs"] = {}
    raw = short_snapshot_answer(context, list(prepared.plan.layout.routes))
    issues = _checked_handoff(task, raw.encode(), checker(prepared.layout))
    assert any("cannot be checked" in i for i in issues), issues


def test_a_key_figures_table_with_other_columns_is_refused(tmp_path):
    bad = "| Thing | Number |\n| --- | --- |\n| Interest cover | 3.1x |"
    issues = short_snapshot_issues(tmp_path, lambda raw: raw.replace(KEY_FIGURES, bad))
    assert any("Key figures" in i and "Measure | Value | Period | Source" in i for i in issues)


@pytest.mark.parametrize(
    ("change", "complaint"),
    [
        # Check 8 (figures in a reader passage are held in a table): 4.5x is in no table.
        (lambda raw: raw.replace("cover is thin at 3.1x, so", "cover is thin at 4.5x, so"), "4.5"),
        # Check 1: the Bottom line must lead.
        (lambda raw: raw.replace("### Bottom line", "### Summary"), "Prose check 1"),
        # Check 2: a module code in a sentence.
        (lambda raw: raw.replace("little room", "little room per CP-1"), "Prose check 2"),
        # The report selector: the Key figures table is required.
        (lambda raw: raw.replace("### Key figures", "### Figures"), "Key figures"),
    ],
)
def test_the_checker_refuses_a_short_snapshot_that_breaks_the_reader_checks(
    tmp_path, change, complaint
):
    issues = short_snapshot_issues(tmp_path, change)
    assert any(complaint in i for i in issues), issues


# --- The lite and full credit assessments; the deactivated short snapshot ---------------


def test_the_lite_preset_is_cp0_layer_1_cpdr_cp2_cp2a_with_no_cp_model():
    from deploy_vii.contracts import PATHWAY_MODULES as PRESETS

    assert PRESETS["lite_credit_assessment"] == LITE_MODULES
    assert "CP-MODEL" not in PRESETS["lite_credit_assessment"]
    # Owner, 2026-11-13: lite has no CP-2E. Owner, 2026-11-25: it runs CP-DR.
    assert "CP-2E" not in PRESETS["lite_credit_assessment"]
    assert "CP-DR" in PRESETS["lite_credit_assessment"]


def test_the_lite_pathway_plans_exactly_cp0_layer_1_cpdr_cp2_cp2a_in_order(tmp_path):
    prepared, _ = all_instructions(tmp_path, "lite_credit_assessment")
    assert tuple(prepared.plan.instructions) == LITE_MODULES
    assert prepared.ordered == LITE_MODULES
    assert prepared.plan.run.requested_modules == LITE_MODULES
    assert prepared.layout.title.endswith("Lite credit assessment")


def test_every_lite_block_is_routed_to_a_module_in_the_run(tmp_path):
    from deploy_vii.report_view import pathways

    lite = next(p for p in pathways() if p.id == "lite_credit_assessment")
    assert lite.blocks == LITE_BLOCKS
    assert lite.title == "Lite credit assessment"
    prepared, _ = all_instructions(tmp_path, "lite_credit_assessment")
    assert prepared.omitted == ()
    assert prepared.layout.blocks == LITE_BLOCKS
    assert {r.module_id for r in prepared.layout.routes} <= set(LITE_MODULES)
    by_block = {r.block_id: r.module_id for r in prepared.layout.routes}
    assert by_block["key-findings"] == "CP-2"
    assert by_block["company-operating-model"] == "CP-1A"
    assert by_block["downside-stress"] == by_block["break-points"] == "CP-2A"
    # Owner, 2026-11-25: one lead section per added layer 1 module, owned as in Deep.
    assert by_block["headline-results"] == "CP-1B"
    assert by_block["earnings-quality"] == "CP-1D"
    assert by_block["peer-positioning"] == "CP-1C"
    # No CP-MODEL: the chart strip and credit metrics are CP-1's, and its instruction asks for
    # neither the period table nor the layer-1 forecast block (ruling 2026-11-13).
    assert by_block["model-chart-strip"] == by_block["financials-credit-metrics"] == "CP-1"
    assert prepared.plan.publish_forecast is False
    cp1 = (prepared.directory / "instructions/CP-1.md").read_text()
    assert cpos_launch.LAYER1_FORECAST_BLOCK not in cp1
    assert cpos_launch.PERIOD_TABLE_BLOCK not in cp1


def test_the_credit_snapshot_is_the_full_credit_assessment_with_its_modules_and_blocks():
    from deploy_vii.contracts import PATHWAY_MODULES as PRESETS
    from deploy_vii.report_view import pathways

    full = next(p for p in pathways() if p.id == "credit_snapshot")
    assert full.title == "Full credit assessment"
    assert full.blocks == FULL_BLOCKS
    # Owner, 2026-11-15: CP-3C and its required CP-2D added. Owner, 2026-11-25: CP-1B, CP-1C and
    # CP-1D added, each with its lead section.
    assert tuple(PRESETS["credit_snapshot"]) == (
        *(
            "CP-0",
            "CP-1",
            "CP-MODEL",
            "CP-1A",
            "CP-1B",
            "CP-DR",
            "CP-NEWS",
            "CP-1C",
            "CP-1D",
            "CP-2",
        ),
        *("CP-2A", "CP-2D", "CP-2E", "CP-2G", "CP-4", "CP-3C", "CP-3", "CP-5", "CP-6"),
    )


def test_the_launcher_refuses_a_new_short_snapshot_run_with_the_message(tmp_path, capsys):
    argv = launch(tmp_path, pathway="short_snapshot")
    assert main(argv) == 2
    assert DEACTIVATED in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_the_helper_refuses_only_a_deactivated_pathway():
    with pytest.raises(LaunchRefused, match=re.escape(DEACTIVATED)):
        refuse_deactivated("short_snapshot")
    for pathway in (*PRESET_ANSWER_KEY, "unknown"):
        if pathway != "short_snapshot":
            refuse_deactivated(pathway)


def test_the_short_snapshot_instructions_still_build_through_the_lower_level_function(tmp_path):
    _, texts = all_instructions(tmp_path, "short_snapshot")
    assert tuple(texts) == SHORT_SNAPSHOT


def test_the_lite_pathway_runs_end_to_end_to_a_verified_delivery_with_a_synthetic_provider(
    tmp_path, provider, capsys
):
    """A synthetic run: a fake provider answers from hand-written text, so this proves the wiring,
    the checks and the delivered layout, and no model or analytical quality."""
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway="lite_credit_assessment")
    routes = list(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config="sol-medium",
            cap="15",
        ).plan.layout.routes
    )
    # No CP-MODEL and no CP-2G: CP-1 writes no forecast block, and none is published.
    provider.answer = lambda context: answer(context, routes)
    assert main(argv) == 0
    seen = capsys.readouterr()
    # Nothing was requested, so nothing is reported as withheld (as for a short-snapshot run).
    assert "Model not published" not in seen.err
    out = tmp_path / "out"
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert completed["cp_forecast_published"] is False and completed["forecast_failure"] is None
    assert completed["cp_model_published"] is False
    assert_called(provider, LITE_MODULES)
    receipt = next((out / "deliveries").glob("*/delivery.json"))
    assert verify_delivery(next(out.glob("delivery-*.json")), receipt.parent) == receipt
    delivered = json.loads(receipt.read_text())
    assert "Lite credit assessment" in delivered["scope"]
    assert "Sections not produced: none." in delivered["scope"]
    report = ReportView.model_validate_json((receipt.parent / "report-view.json").read_text())
    assert tuple(block.block_id for block in report.blocks) == LITE_BLOCKS


# Prompt-size budget: the most characters (head plus method text, CP-8 left out) each pathway's
# instructions may total. An answer key of literal numbers: the lite and full credit assessments'
# are the owner's; each other pathway's is its measured total (2026-11-13: covenant_refinancing
# 1,091,950; distressed_restructuring 1,124,925; earnings_update 518,628; portfolio_decision
# 902,476; relative_value 1,017,908; short_snapshot 140,075) rounded up to the next 10,000 plus 5%.
# credit_snapshot measured 1,273,034 and lite_credit_assessment 392,429 (CP-MODEL removed).
# 2026-11-15: credit_snapshot gains CP-3C, its required CP-2D and CP-6's portfolio debate block
# (owner: "cp-3c ... part of full credit assessment"); measured 1,316,558 before and 1,460,205 after
# on this file's input. Its ceiling is the owner's 1,340,000 plus that measured 143,647.
# 2026-11-15: CP-1 is sent its method-script note (owner: "approved", ruling
# 2026-11-15-method-script-checks.md); earnings_update measured 545,907 before and 546,407 after
# on this file's input. Its ceiling is the owner's 546,000 plus that measured 500.
# 2026-11-15: deep_credit_assessment, a new pathway (owner: "Deep max $40, Full $25 and Lite $15",
# "Deep = all"; ruling 2026-11-15-pathway-tiers-and-caps), measured 1,805,013 on this file's input:
# rounded up to the next 10,000 plus 5%, 1,900,500. No other ceiling moved.
# 2026-11-16 (owner: "fix all"): CP-1B is sent its cell-format note, 229 characters
# (`method_scripts_cp1b.CP1B_NOTE`); the ceiling rises by that length, 546,500 to 546,729. The
# reworded forecast-driver rule fits in the room that was left, so no ceiling rises for it.
# 2026-11-16 (owner: "Add it to Earnings Update"; docs/rulings/2026-11-16-earnings-update-cp1a.md):
# CP-1A joins earnings_update; its instructions total 546,723 before and 651,532 after (CP-1A
# 104,584, CP-5 225 more for the added module), so the ceiling rises by 104,809: 546,729 to 651,538.
# 2026-11-16 (owner: "the sources materials will contain a selected FX rate for the reporting. and
# that can be used to calculate it"; docs/rulings/2026-11-16-reporting-currency-from-sources.md):
# CP-1's T4.18 currency columns and step 3 sentence, CP-2D's currency rule, CP-2G's foreign-facility
# rule, CP-1's check-block conversion clause, and a non-USD example beside each USD-only one sent to
# a model (PR 46 and its two review rounds). Measured on this file's input before (base 943280e) and
# after, each ceiling rises by its pathway's increase: covenant_refinancing 1,135,971 to 1,138,250
# (+2,279); credit_snapshot 1,466,034 to 1,468,383 (+2,349); deep_credit_assessment 1,805,254 to
# 1,807,813 (+2,559); distressed_restructuring 1,170,054 to 1,171,875 (+1,821); earnings_update
# 651,532 to 652,944 (+1,412); lite_credit_assessment 414,801 to 416,093 (+1,292);
# portfolio_decision 942,102 to 943,549 (+1,447); relative_value 1,061,779 to 1,063,824 (+2,045);
# short_snapshot 156,212 to 157,415 (+1,203).
# 2026-11-25 (owner: "all credit assessment pathways (lite, full and deep) should include all layer
# 1 modules" and "lite runs cp-dr too, user only provides comps if they want to at launcher";
# docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md): CP-1B, CP-1C and CP-1D join the
# lite and full credit assessments and CP-DR joins the lite one. Measured on this file's input
# before (base 4aaec9d) and after, each ceiling rises by its pathway's increase, as for the modules
# added on 2026-11-15 and 2026-11-16. lite_credit_assessment 416,093 to 669,952 (+253,859: CP-1B
# 66,907, CP-DR 73,449, CP-1C 68,192, CP-1D 45,311), ceiling 421,292 to 675,151. credit_snapshot
# 1,468,993 to 1,650,316 (+181,323: CP-1B 66,900, CP-1C 68,185, CP-1D 45,304, CP-DR 934 more for
# the peer pack CP-1C now consumes), ceiling 1,485,996 to 1,667,319. The other seven pathways'
# instructions are byte-identical and no other ceiling moved.
# 2026-11-25 (owner ruling R9, "CP-2 writes a scorecard table using the owner's Risk Rubric";
# docs/methodology/portfolio-recommendation.md § 3; and owner, 2026-11-25, Scale "must be in any
# currency reported by the issuer"): CP-2's credit scorecard block with the rubric's 17 rows and the
# Scale currency rule adds 7,242 characters to CP-2's instructions in every pathway that runs it.
# Measured on this file's input before (base 9e6c586) and after: only lite_credit_assessment
# passes its ceiling, 669,952 to 677,194 (+7,242), so its ceiling rises by that growth, 675,151 to
# 682,393. The other ceilings hold and are unchanged.
# 2026-11-25 (owner ruling R12, the credit screening): a new row, not a change to any other.
# Measured on this file's input: CP-0 75,257, CP-1 59,045, CP-DR 72,504, CP-L10 120,540 (its
# five-screen method, 104,782 characters, and the 20-register rules), total 327,346; ceiling
# 346,500, the measured total rounded up to the next 10,000 plus 5% (as for deep_credit_assessment
# above). The other ceilings are unchanged.
# 2026-11-28 (owner-approved tone & prose rules, Slice 2): PROSE_PASSAGES (+1,486), _VOICE_HEAD
# (+994), CP0_BLOCK (+269), CP2_PROSE_SCOPE_BLOCK (+745), CP3_DESK_VIEW_BLOCK (+546), and
# CP6A_BLOCK (+356) sit before METHOD_MARK. Measured on this file's input before (base 959b3232c)
# and after: covenant_refinancing 1,102,132 to 1,129,934 (+27,802); credit_screening 323,379 to
# 330,596 (+7,217); credit_snapshot 1,585,970 to 1,625,588 (+39,618); custom 140,880 to 143,137
# (+2,257); deep_credit_assessment 1,740,824 to 1,787,882 (+47,058); distressed_restructuring
# 1,133,927 to 1,162,723 (+28,796); earnings_update 636,364 to 653,501 (+17,137);
# lite_credit_assessment 668,531 to 687,407 (+18,876); portfolio_decision 909,402 to 930,666
# (+21,264); relative_value 1,037,507 to 1,064,369 (+26,862); short_snapshot 157,928 to 162,665
# (+4,737). Only earnings_update (+551), lite_credit_assessment (+5,014), and short_snapshot
# (+3,962) exceed their prior ceilings, so only those three ceilings rise to their measured totals;
# the other eight ceilings hold unchanged.
# 2026-11-29 (Task 2.1, TDR.6 valuation operands & TDR.7 precedent M&A): PEER_PACK_BLOCK (+475)
# and PEER_READER_BLOCK (+42) add +517 characters to pathways running CP-DR + CP-1C
# (deep_credit_assessment 1,787,882 to 1,788,399; lite_credit_assessment 687,407 to 687,924;
# credit_snapshot 1,625,588 to 1,626,105; distressed_restructuring 1,162,723 to 1,163,240;
# relative_value 1,064,369 to 1,064,886). Only lite_credit_assessment exceeds its prior ceiling
# (+517), so only lite_credit_assessment rises to 687,924; the other ten ceilings hold unchanged.
# 2026-11-29 (Task 2.2, CP-1C dual-EV, cross-checks & comparability): CP1C_NOTE adds +341
# characters to pathways running CP-1C (deep_credit_assessment 1,788,399 to 1,788,740;
# lite_credit_assessment 687,924 to 688,265; credit_snapshot 1,626,105 to 1,626,446;
# distressed_restructuring 1,163,240 to 1,163,581; relative_value 1,064,886 to 1,065,227).
# Only lite_credit_assessment exceeds its prior ceiling (+341), so only lite_credit_assessment
# rises to 688,265; the other ten ceilings hold unchanged.
# Redo R06 adds pinned Coverage rows, leads and gap severity instructions. Only four
# pathways exceed their prior fixture limits. Their measured added text is included below.
# 2026-12-01 (S7-T1, G-29): CP-1's cash conversion contract paragraph, `working capital` and the
# quarterly/LTM period sentence add text; only relative_value exceeds its prior ceiling (+231,
# after the S7-T1 review reworded the period sentence twice), so only relative_value rises, to
# 1,077,609; the other ten ceilings hold unchanged.
# 2026-12-06 (D-03 / H5): _VOICE_HEAD adds 175 chars of \| pipe-escaping and table-id placement
# guidance before METHOD_MARK; only relative_value (+2,090) and short_snapshot (+510) exceed
# their prior ceilings, while the other nine ceilings hold unchanged.
# 2026-12-06 (#465, CP-2A downside designation / CP-2G downside copy): the CP-2A `Designation`
# paragraph and pinned column list (STRESS_BLOCK, cpos_launch_prompts.py) plus DOWNSIDE_COPY_RULE /
# CP2G_DOWNSIDE_COPY_CONTRACT add +943 chars to covenant_refinancing, credit_snapshot,
# deep_credit_assessment and distressed_restructuring and +526 to lite_credit_assessment; only
# lite_credit_assessment exceeds its prior ceiling (+523) and rises to 697,746, while the other
# ten ceilings hold unchanged.
# 2026-12-13 (QA root cause S5, D673/D855): measured final budgets (base 7a2b7919f).
# credit_screening: 361,992 to 364,395 (+2,403).
# lite_credit_assessment: 725,346 to 727,347 (+2,001).
# credit_snapshot: 1,677,996 to 1,677,787 (-209).
# covenant_refinancing: 1,176,031 to 1,174,500 (-1,531).
# distressed_restructuring: 1,210,790 to 1,209,580 (-1,210).
# earnings_update: 687,859 to 690,951 (+3,092).
# portfolio_decision: 967,599 to 970,892 (+3,293).
# relative_value: 1,108,520 to 1,113,058 (+4,538).
# short_snapshot: 166,592 to 167,977 (+1,385).
# Deep and custom retain their ceilings.
# 2026-12-13 (CP-3 unconfirmed quotes, D855): measured instruction budgets.
# credit_snapshot: 1,677,787 to 1,678,502 (+715).
# portfolio_decision: 970,892 to 971,607 (+715).
# relative_value: 1,113,058 to 1,113,765 (+707).
# 2026-12-14 (unconfirmed quotes in CP-2H, CP-3D and CP-6, D997): measured instruction budgets.
# credit_snapshot: 1,678,502 to 1,680,011 (+1,509).
# distressed_restructuring: 1,209,580 to 1,211,089 (+1,509).
# portfolio_decision: 971,607 to 973,116 (+1,509).
# relative_value: 1,113,765 to 1,115,274 (+1,509).
# 2026-12-14 (CP-3C row kind, D954): measured, +603 each for the three pathways that send CP-3C.
# credit_snapshot: 1,678,502 to 1,679,105; covenant_refinancing: 1,174,500 to 1,175,103;
# relative_value: 1,113,765 to 1,114,368.
# 2026-12-14 (CP-3C row kind, D954, fix round 1: split loans and part-drawn facilities): +256 each.
# credit_snapshot: 1,679,105 to 1,679,361; covenant_refinancing: 1,175,103 to 1,175,359;
# relative_value: 1,114,368 to 1,114,624.
# 2026-12-14 (merged with D997): measured after both rules, +859 over main for the CP-3C pathways.
# credit_snapshot: 1,680,011 to 1,680,870; covenant_refinancing: 1,174,500 to 1,175,359;
# relative_value: 1,115,274 to 1,116,133.
# 2026-12-14 (QA root cause S4, D-S4-10: carry contract paragraph): measured on the merged code,
# +245 for each module that carries it; Deep and custom retain their ceilings.
# 2026-12-14 (S10 brackets and wording), measured on the merge with the S4 follow-up (f079d0b65):
# credit_screening: 365,130 to 366,643 (+1,513).
# lite_credit_assessment: 729,062 to 732,545 (+3,483).
# credit_snapshot: 1,684,055 to 1,690,459 (+6,404).
# covenant_refinancing: 1,177,319 to 1,181,870 (+4,551).
# distressed_restructuring: 1,213,294 to 1,218,230 (+4,936).
# earnings_update: 691,931 to 694,918 (+2,987).
# portfolio_decision: 974,341 to 977,692 (+3,351).
# relative_value: 1,117,848 to 1,122,277 (+4,429).
# short_snapshot: 168,222 to 169,167 (+945).
# 2026-12-15 (lead rule wording), measured against the origin/main base (924111d12): the Lead rule
# in READER_METADATA_RULES (copy any digit figure, no total of your own, Basis figures do not
# count).
# credit_screening: 366,643 to 370,723 (+4,080).
# lite_credit_assessment: 732,545 to 740,705 (+8,160).
# credit_snapshot: 1,690,459 to 1,705,147 (+14,688).
# covenant_refinancing: 1,181,870 to 1,192,478 (+10,608).
# distressed_restructuring: 1,218,230 to 1,229,654 (+11,424).
# earnings_update: 694,918 to 702,262 (+7,344).
# portfolio_decision: 977,692 to 985,852 (+8,160).
# relative_value: 1,122,277 to 1,132,885 (+10,608).
# short_snapshot: 169,167 to 171,615 (+2,448).
# 2026-12-15 (number style wording), measured from the lead branch tip (31c4562ef): the voice and
# CP-8 wording and the CP-4C example (E5), with the money style said once.
# credit_screening: 370,723 to 370,608 (-115).
# lite_credit_assessment: 740,705 to 740,473 (-232).
# credit_snapshot: 1,705,147 to 1,704,731 (-416).
# covenant_refinancing: 1,192,478 to 1,192,177 (-301).
# distressed_restructuring: 1,229,654 to 1,229,332 (-322).
# earnings_update: 702,262 to 702,055 (-207).
# portfolio_decision: 985,852 to 985,620 (-232).
# relative_value: 1,132,885 to 1,132,584 (-301).
# short_snapshot: 171,615 to 171,546 (-69).
# 2026-12-15 (CF-1, year-earlier sentence in the CP-1 check text): remeasured on the merge with the
# number style commit (3af81c090); every pathway grows by +303, each ceiling the measured total.
# credit_screening: 370,608 to 370,911 (+303).
# lite_credit_assessment: 740,473 to 740,776 (+303).
# credit_snapshot: 1,704,731 to 1,705,034 (+303).
# covenant_refinancing: 1,192,177 to 1,192,480 (+303).
# distressed_restructuring: 1,229,332 to 1,229,635 (+303).
# earnings_update: 702,055 to 702,358 (+303).
# portfolio_decision: 985,620 to 985,923 (+303).
# relative_value: 1,132,584 to 1,132,887 (+303).
# short_snapshot: 171,546 to 171,849 (+303).
# 2026-12-15 (QA root cause S6a, D659/D-S6-3, #660): merged with main's CF-1 totals above. CP-2G's
# forecast check text adds 334 characters to each pathway that sends CP-2G, so each ceiling is
# main's value plus 334 (arithmetic, not remeasured here):
# credit_snapshot: 1,705,034 to 1,705,368; covenant_refinancing: 1,192,480 to 1,192,814;
# distressed_restructuring: 1,229,635 to 1,229,969. Deep and custom retain their ceilings.
# 2026-12-15 (QA root cause S6d, #676): its reworded CP-2G sentence is 5 characters shorter, in all
# three (measured on this merge): credit_snapshot 1,705,363; covenant_refinancing
# 1,192,809; distressed_restructuring 1,229,964.
# 2026-12-15 (QA root cause S6b, #662 on #661 and #676), measured on this merge: credit_snapshot
# 1,707,073; covenant_refinancing 1,194,519; distressed_restructuring 1,231,674; Lite 741,171.
# 2026-12-29, Slice 3: CP-5 adds 548 characters, including when selected in Custom.
# 2026-12-29 (Slice 6): SOURCES_RULES adds 258 characters per instruction, excluding CP-8.
# 2026-12-30 (P1): CP-1A coverage period rule adds 77 characters to CP-1A pathways.
# 2026-12-31 (Slice 4): CP-1D rule adds 95 chars; CP-5 YAML/T5.9 rule adds 521 chars.
# 2026-12-31 (Slice 5A): CP-3 Basis adds 117 chars; CP-2E and CP-3C Source Trace add 113 each.
INSTRUCTION_BUDGET = {
    "credit_screening": 372_201,
    "deep_credit_assessment": 1_910_061,
    # Owner, 2026-11-26 (PR 7a): every module a custom run offers is one of Deep's and is sent
    # Deep's request, so Deep's ceiling bounds any custom selection.
    "custom": 1_910_061,
    "lite_credit_assessment": 743_923,
    "credit_snapshot": 1_713_301,
    "covenant_refinancing": 1_199_245,
    "distressed_restructuring": 1_236_545,
    "earnings_update": 706_034,
    "portfolio_decision": 989_802,
    "relative_value": 1_137_653,
    "short_snapshot": 172_623,
}


def test_the_budget_names_every_pathway():
    from deploy_vii.contracts import PATHWAY_MODULES as PRESETS

    assert set(INSTRUCTION_BUDGET) == set(PRESETS)


@pytest.mark.parametrize("pathway", sorted(INSTRUCTION_BUDGET))
def test_a_pathways_instructions_stay_within_their_size_budget(tmp_path, pathway):
    _, texts = all_instructions(tmp_path, pathway)
    total = sum(len(text) for module, text in texts.items() if module != "CP-8")
    ceiling = INSTRUCTION_BUDGET[pathway]
    assert total <= ceiling, (
        f"{pathway}: the instructions grew to {total:,} characters, {total - ceiling:,} over "
        f"the {ceiling:,} budget"
    )


@pytest.mark.parametrize("pathway", sorted(PATHWAY_MODULES))
def test_every_pathway_runs_end_to_end_to_a_verified_report(tmp_path, provider, capsys, pathway):
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway=pathway)
    routes = list(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config="sol-medium",
            cap=LAUNCH_CAP.get(pathway, "15"),
        ).plan.layout.routes
    )
    # CP-2G after CP-1 must write a forecast block; the declined one publishes no model.
    sent: dict[str, list[str]] = {}

    def respond(context):
        sent[context["module_id"]] = sorted(context["handoffs"])
        if context["module_id"] == "CP-2G":
            return forecast_answer(context, routes, REAL_DECLINED_BLOCK)
        return answer(context, routes)

    provider.answer = respond
    assert main(argv) == 0
    out = tmp_path / "out"
    assert_called(provider, PATHWAY_MODULES[pathway])
    if pathway == "credit_screening":
        # The launcher's producer join, not a hand-built context: CP-L10 is sent CP-DR's handoff.
        assert "CP-DR" in sent["CP-L10"], sent["CP-L10"]
    receipt = next((out / "deliveries").glob("*/delivery.json"))
    assert verify_delivery(next(out.glob("delivery-*.json")), receipt.parent) == receipt
    assert str(receipt) in capsys.readouterr().out
    assert "not been independently reviewed" in json.loads(receipt.read_text())["scope"]
    assert not (receipt.parent / "model.html").exists()
    # The delivery renders no report page: the issuer library's pages are the report.
    assert not (receipt.parent / "report.html").exists()
    modules = json.loads((receipt.parent / "view.json").read_text())["modules"]
    live = (
        "Produced by a live model run and accepted by the CP-OS check; "
        "not native contract acceptance."
    )
    assert {m["limitations"][0] for m in modules} == {live}
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert completed["execution"] == "live-provider"
    assert completed["cp_model_published"] is False


@pytest.mark.parametrize(("extra", "refreshed"), [((), True), (("--no-library",), False)])
def test_main_refreshes_the_library_only_without_no_library(
    tmp_path, provider, monkeypatch, extra, refreshed
):
    """A finished offline run on the fake provider; only the library refresh is stubbed."""
    refreshes = []
    monkeypatch.setattr(cpos_launch, "_refresh_library", refreshes.append)
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING), *extra)
    routes = prepare_routes(tmp_path, "sol-medium")
    provider.answer = lambda context: answer(context, routes)
    assert main(argv) == 0
    assert provider.calls
    assert refreshes == ([tmp_path / "out"] if refreshed else [])


def test_rejected_module_stops_the_run_without_a_report(tmp_path, provider, capsys):
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING))
    provider.answer = lambda context: "## Request\n\nNot a handoff."
    assert main(argv) == 1
    assert "CP-0" in capsys.readouterr().err
    assert not (tmp_path / "out/deliveries").exists()
    assert not list((tmp_path / "out").glob("completed-*.json"))


def test_issuer_name_from_the_context_is_carried_exactly_and_renders_no_page(tmp_path, provider):
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING))
    hostile = "A</script><script>alert(1)</script>"
    path = tmp_path / "context.json"
    data = json.loads(path.read_text())
    data["identity"]["issuer_name"] = hostile
    path.write_text(json.dumps(data))
    routes = prepare_routes(tmp_path, "sol-medium")
    provider.answer = lambda context: answer(context, routes).replace(ISSUER, hostile)
    assert main(argv) == 0
    folder = next((tmp_path / "out/deliveries").glob("*/delivery.json")).parent
    assert json.loads((folder / "view.json").read_text())["run"]["issuer_name"] == hostile
    assert not list(folder.glob("*.html"))  # no page is rendered for the name to inject into


def test_interrupted_module_is_never_resent_because_its_charge_is_unknown(
    tmp_path, provider, monkeypatch, capsys
):
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING))
    sent = []

    def fails_after_sending(self, request, **kwargs):
        sent.append(request)
        raise ConnectionError("connection lost after the request left")

    monkeypatch.setattr(LiveAdapter, "complete", fails_after_sending)
    assert main(argv) == 1
    assert "cpos_live_stopped" in capsys.readouterr().err
    assert main(argv) == 1
    assert "cpos_interrupted" in capsys.readouterr().err
    assert len(sent) == 1


# Written by hand from src/deploy_vii/methodology.json (required, plus optional producers this
# run selects; CP-5 takes every analyst before it), not from the registry code.
COVENANT_PRODUCERS = {
    "CP-0": [],
    "CP-1": ["CP-0"],
    "CP-1A": ["CP-0"],
    "CP-DR": ["CP-0", "CP-1"],
    "CP-NEWS": ["CP-0", "CP-1"],
    "CP-2": ["CP-0", "CP-1", "CP-1A", "CP-DR", "CP-NEWS"],
    "CP-4": ["CP-0", "CP-1", "CP-1A"],
    "CP-2A": ["CP-0", "CP-1", "CP-2"],
    "CP-2E": ["CP-0", "CP-1", "CP-1A", "CP-2"],
    "CP-2D": ["CP-0", "CP-1", "CP-2"],
    "CP-2G": ["CP-0", "CP-1", "CP-2A", "CP-2D"],
    "CP-3C": ["CP-0", "CP-1", "CP-1A", "CP-2A", "CP-2D", "CP-4", "CP-NEWS"],
    "CP-5": [
        *(
            "CP-0",
            "CP-1",
            "CP-1A",
            "CP-2",
            "CP-2A",
            "CP-2D",
            "CP-2E",
            "CP-2G",
            "CP-3C",
            "CP-4",
        ),
        "CP-DR",  # CP-5 takes every analyst before it.
        "CP-NEWS",
    ],
}


def covenant_answer(context: dict, routes: list) -> str:
    """The covenant pathway now runs CP-2G (owner, 2026-11-11), which must end in a forecast
    block; the declined one publishes no model."""
    if context["module_id"] == "CP-2G":
        return forecast_answer(context, routes, REAL_DECLINED_BLOCK)
    return answer(context, routes)


def test_each_module_is_sent_only_its_producers_handoffs(tmp_path, provider):
    # Run tdg-all-001 (2026-11-10) sent every module every earlier handoff: the first request
    # grew to 1 MB by CP-5, and six modules had all their source reads refused.
    argv = launch(tmp_path, "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    sent = {}

    def answering(context):
        sent[context["module_id"]] = sorted(context["handoffs"])
        return covenant_answer(context, routes)

    provider.answer = answering
    assert main(argv) == 0
    assert sent == COVENANT_PRODUCERS


def test_answers_pinned_to_their_producers_are_replayed_unsent(tmp_path, provider):
    """CP-OS replays a retained answer whose pins are exactly the producers it is sent."""
    argv = launch(tmp_path, "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    sent = list(provider.calls)
    out = tmp_path / "out"
    pins = {}
    for record in (out / "requests").glob("*/*/1.request.json"):
        req_bytes = record.read_bytes()
        asked = json.loads(req_bytes)
        assert sorted(asked["handoffs"]) == COVENANT_PRODUCERS[asked["module_id"]]
        response = (record.parent / "1.response.md").read_bytes()
        rev_bytes = (record.parent / "1.review.json").read_bytes()
        auth_bytes = (record.parent / "1.signal_authority.json").read_bytes()
        mod_id = asked["module_id"]
        path = f"retained/{mod_id}.md"
        req_path = f"retained/{mod_id}.request.json"
        rev_path = f"retained/{mod_id}.review.json"
        auth_path = f"retained/{mod_id}.signal_authority.json"
        (out / path).parent.mkdir(exist_ok=True)
        (out / path).write_bytes(response)
        (out / req_path).write_bytes(req_bytes)
        (out / rev_path).write_bytes(rev_bytes)
        (out / auth_path).write_bytes(auth_bytes)
        pins[mod_id] = RetainedHandoff(
            path=path,
            sha256=hashlib.sha256(response).hexdigest(),
            source_hashes=asked["sources"],
            upstream=asked["handoffs"],
            origin_request=HandoffInput(
                path=req_path, sha256=hashlib.sha256(req_bytes).hexdigest()
            ),
            review=HandoffInput(path=rev_path, sha256=hashlib.sha256(rev_bytes).hexdigest()),
            signal_authority=HandoffInput(
                path=auth_path, sha256=hashlib.sha256(auth_bytes).hexdigest()
            ),
        )
    request = HandoffPlan.model_validate_json((out / "workflow.json").read_bytes())
    manifest = out / "workflow-retained.json"
    manifest.write_text(request.model_copy(update={"retained_handoffs": pins}).model_dump_json())
    cpos_launch.run_live_handoffs(
        manifest,
        tmp_path / "again",
        ruling=RULING,
        check=checker(request.layout),
        max_turns=4,
        max_output_tokens=cpos_launch.MAX_OUTPUT_TOKENS,
    )
    assert provider.calls == sent


def test_second_launch_resumes_without_sending_anything(tmp_path, provider):
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium")
    provider.answer = lambda context: answer(context, routes)
    assert main(argv) == 0
    sent = list(provider.calls)
    assert main(argv) == 0
    assert provider.calls == sent


def test_changed_folder_cannot_reuse_a_run_directory(tmp_path, capsys):
    argv = launch(tmp_path)
    assert main(argv) == 0
    (tmp_path / "issuer/new-filing.txt").write_text("Later filing.")
    assert main(argv) == 2
    assert "--out" in capsys.readouterr().err
    manifest = json.loads((tmp_path / "out/workflow.json").read_text())
    assert "new-filing.txt" not in manifest["sources"]


def test_run_directory_inside_the_issuer_folder_is_refused(tmp_path, capsys):
    argv = launch(tmp_path)
    argv[argv.index("--out") + 1] = str(tmp_path / "issuer/run")
    assert main(argv) == 2
    assert "--out" in capsys.readouterr().err
    assert not (tmp_path / "issuer/run").exists()


# docs/rulings/2026-11-16-reporting-currency-from-sources.md: a money table of another module states
# CP-1's money unit, so the fixture's CP-1 handoff is the least text that gives a USD run `US$m`.
UPSTREAM = (
    b"# upstream\n\n## Findings\n\n### T4.4 Income statement\n\n"
    b"| Line item | FY2024 | Unit | Basis | Source |\n| --- | --- | --- | --- | --- |\n"
    b"| EBITDA (Reported) | 1 | USD millions | Synthetic. | annual.txt |\n"
)


def good_task(tmp_path: Path, module: str = "CP-2", pathway: str | None = None):
    pathway = pathway or OWNER_PATHWAY.get(module, "covenant_refinancing")
    settings = context_file(tmp_path, pathway)
    prepared = prepare(
        settings,
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="10" if pathway == "credit_screening" else "15",
    )
    upstream = {"CP-1": UPSTREAM}
    task = HandoffTask(
        prepared.plan.run,
        module,
        b"",
        {"annual.txt": b"Net sales", "context": settings.read_bytes()},
        upstream,
        1,
        (),
    )
    context = {
        "module_id": module,
        "sources": {"annual.txt": hashlib.sha256(b"Net sales").hexdigest()},
        "handoffs": {"CP-1": {"sha256": hashlib.sha256(UPSTREAM).hexdigest()}},
    }
    return prepared, task, context


def test_checker_accepts_a_complete_handoff(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-4")
    raw = answer(context, list(prepared.plan.layout.routes)).encode()
    assert _checked_handoff(task, raw, checker(prepared.layout)) == ()


def test_coverage_is_checked_only_against_the_task_instruction_pin(tmp_path):
    prepared, old, context = good_task(tmp_path, "CP-1")
    raw = without_coverage_section(answer(context, list(prepared.plan.layout.routes))).encode()
    new = dataclasses.replace(
        old,
        instructions=(prepared.directory / prepared.plan.instructions["CP-1"].path).read_bytes(),
    )
    assert b"Coverage data contract R06 v1." in new.instructions
    old = dataclasses.replace(
        old, instructions=b"Historical instructions mention Coverage data contract R06 v1 only."
    )
    assert _checked_handoff(old, raw, checker(prepared.layout)) == ()
    assert any(
        issue.startswith("CP-1 `### Coverage data`:")
        for issue in _checked_handoff(new, raw, checker(prepared.layout))
    )


def test_refinancing_split_cells_bind_to_the_current_instruction_pin(tmp_path):
    prepared, old, context = good_task(tmp_path, "CP-3C")
    raw = answer(context, list(prepared.plan.layout.routes)).encode()
    current = (prepared.directory / prepared.plan.instructions["CP-3C"].path).read_bytes()
    assert b"\n\nSplit cell contract R07 v1." in current
    assert b"`### Refinancing paths`: exactly one populated Markdown table under it." in current
    method_only = (
        cpos_launch.METHOD_MARK + "Archived method.\n\nSplit cell contract R07 v1.\n\n"
    ).encode()
    check = checker(prepared.layout)
    old = dataclasses.replace(old, instructions=method_only)
    new = dataclasses.replace(old, instructions=current)
    prefix = "CP-3C `### Refinancing paths`"
    assert not any(issue.startswith(prefix) for issue in _checked_handoff(old, raw, check))
    assert any(issue.startswith(prefix) for issue in _checked_handoff(new, raw, check))
    typed = (
        "### Refinancing paths\n\n| Path | Feasibility | Likelihood |\n"
        "| --- | --- | --- |\n| Consensual refinancing | Medium | Not assessed |\n\n"
    )
    valid = re.sub(
        rb"^### Refinancing paths\n[\s\S]*?(?=^#{1,3} )", typed.encode(), raw, flags=re.MULTILINE
    )
    assert valid != raw
    assert not any(issue.startswith(prefix) for issue in _checked_handoff(new, valid, check))


WORKING_CAPITAL_ROW = re.compile(r"^\| working capital \|.*\n", re.MULTILINE)
CAPITAL_ROWS = re.compile(
    r"^\| (?:enterprise value|equity value|share of EV)[^\n]*\n", re.MULTILINE
)  # O-9


def test_a_new_launch_cp1_answer_without_working_capital_is_sent_back(tmp_path):  # G-29
    prepared, old, context = good_task(tmp_path, "CP-1")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert WORKING_CAPITAL_ROW.search(raw)
    bare = WORKING_CAPITAL_ROW.sub("", raw).encode()
    current = (prepared.directory / prepared.plan.instructions["CP-1"].path).read_bytes()
    assert b"\n\nCash conversion contract G29 v1." in current
    new = dataclasses.replace(old, instructions=current)
    check = checker(prepared.layout)
    assert _checked_handoff(new, raw.encode(), check) == ()
    issues = _checked_handoff(new, bare, check)
    assert any("`### Coverage data`" in i and "working capital" in i for i in issues)


def test_an_r06_v1_only_cp1_answer_is_not_asked_for_working_capital(tmp_path):  # G-29
    prepared, old, context = good_task(tmp_path, "CP-1")
    raw = answer(context, list(prepared.plan.layout.routes))
    bare = CAPITAL_ROWS.sub("", WORKING_CAPITAL_ROW.sub("", raw)).encode()  # O-9
    pinned = b"\n\nCoverage data contract R06 v1. A run pinned before the cash conversion contract."
    older = dataclasses.replace(old, instructions=pinned)
    assert _checked_handoff(older, bare, checker(prepared.layout)) == ()


def test_a_new_launch_cp1_answer_without_capital_structure_rows_is_sent_back(tmp_path):  # O-9
    prepared, old, context = good_task(tmp_path, "CP-1")
    raw = answer(context, list(prepared.plan.layout.routes))
    current = (prepared.directory / prepared.plan.instructions["CP-1"].path).read_bytes()
    assert b"\n\nCapital structure contract O9 v1." in current
    assert "| enterprise value | FY2024 |" in raw  # the proof's rows, every one Not supplied
    bare = re.sub(
        r"^\| (?:enterprise value|equity value|share of EV)[^\n]*\n", "", raw, flags=re.MULTILINE
    )
    assert bare != raw
    new = dataclasses.replace(old, instructions=current)
    check = checker(prepared.layout)
    assert _checked_handoff(new, raw.encode(), check) == ()
    issues = " ".join(_checked_handoff(new, bare.encode(), check))
    for name in ("enterprise value", "equity value", "share of EV (Senior notes)"):
        assert name in issues


def test_a_g29_only_cp1_answer_is_not_asked_for_capital_structure_rows(tmp_path):  # O-9
    prepared, old, context = good_task(tmp_path, "CP-1")
    raw = answer(context, list(prepared.plan.layout.routes))
    bare = re.sub(
        r"^\| (?:enterprise value|equity value|share of EV)[^\n]*\n", "", raw, flags=re.MULTILINE
    )
    pinned = b"\n\nCoverage data contract R06 v1.\n\nCash conversion contract G29 v1. Bridge."
    older = dataclasses.replace(old, instructions=pinned)
    assert _checked_handoff(older, bare.encode(), checker(prepared.layout)) == ()


def _with_quarter_and_ltm(raw: str) -> str:
    """The answer with a `Q1 2025` cash flow column, and a `Q1 2025` and an `LTM Q1 2025` period
    (Period table row and every Coverage field), as the period sentence asks."""
    lines = raw.splitlines()
    head = lines.index("### T4.5 Cash flow statement") + 2
    lines[head] = lines[head].replace("| FY2024 |", "| FY2024 | Q1 2025 |")
    lines[head + 1] = lines[head + 1].replace("| --- |", "| --- | --- |", 1)
    at = head + 2
    while lines[at].startswith("|"):
        cells = lines[at].split(" | ")
        cells.insert(3, "Not supplied: the quarter is not stated")
        lines[at] = " | ".join(cells)
        at += 1
    text = "\n".join(lines)
    own = [
        line
        for line in lines
        if re.fullmatch(r"\| [^|]+ \| FY2024 \| [^|]+ \| [^|]+ \| [^|]+ \|", line)
        and not re.match(r"\| (?:enterprise value|equity value|share of EV)", line)  # O-9
    ]
    added = []
    for label, kind in (("LTM Q1 2025", "LTM"), ("Q1 2025", "Q")):
        for line in own:
            row = line.replace("| FY2024 |", f"| {label} |")
            row = row.replace("| FY |", f"| {kind} |")
            if row.startswith(("| period end date", "| fiscal year end")):
                row = re.sub(r"\d{4}-\d{2}-\d{2}", "2025-03-31", row)
            added.append(row)
    text = text.replace(own[-1], own[-1] + "\n" + "\n".join(added))
    dated = "| FY2024 | 2023-10-01 | 2024-09-30 |"
    periods = ["| LTM Q1 2025 | 2024-04-01 | 2025-03-31 |", "| Q1 2025 | 2025-01-01 | 2025-03-31 |"]
    text = re.sub(  # O-9: the capital-structure rows sit under a period ending on the latest date
        r"^(\| (?:enterprise value|equity value|share of EV)[^|]*\| )FY2024 ",
        r"\1Q1 2025 ",
        text,
        flags=re.MULTILINE,
    )
    text = text.replace(dated, "\n".join([dated, *periods]))
    # CF-1: the latest interim column keeps its year-earlier figures or names the period as a gap.
    gaps = "| Severity | Gap |\n| --- | --- |\n| Minor | Q1 2024 is not stated |\n\n"
    return re.sub(
        r"## Gaps\n.*?(?=^## )", f"## Gaps\n\n{gaps}", text, flags=re.MULTILINE | re.DOTALL
    )


def test_a_cp1_answer_following_the_period_sentence_passes_the_check(tmp_path):  # G-28, G-29
    prepared, old, context = good_task(tmp_path, "CP-1")
    current = (prepared.directory / prepared.plan.instructions["CP-1"].path).read_bytes()
    assert b"only in the `FY2024`, `Q1 2025`, `H1 2025` or `9M 2025` forms" in current
    assert b"do not head a statement column with an LTM period" in current
    task = dataclasses.replace(old, instructions=current)
    raw = answer(context, list(prepared.plan.layout.routes))
    text = _with_quarter_and_ltm(raw)
    assert (
        "| LTM Q1 2025 | 2024-04-01 | 2025-03-31 |" in text and "| Q1 2025 | Not supplied" in text
    )
    assert _checked_handoff(task, text.encode(), checker(prepared.layout)) == ()


def test_the_period_sentence_is_written_for_cp1_only():  # G-29: CP-1B and CP-2G are blocked
    assert "Q1 2025" in cpos_launch.coverage_instructions("CP-1")
    assert "Q1 2025" not in cpos_launch.coverage_instructions("CP-1B")
    assert "Q1 2025" not in cpos_launch.coverage_instructions("CP-2G")


def test_cp1a_coverage_period_rule_requires_one_period_and_basis_for_annual_segments():
    cp1a = cpos_launch.coverage_instructions("CP-1A")
    assert "Use one Period for the current assessment across all four CP-1A fields" in cp1a
    assert "Basis column" in cp1a
    assert "CP-1A fields" not in cpos_launch.coverage_instructions("CP-1B")
    assert "CP-1A fields" not in cpos_launch.coverage_instructions("CP-2G")


def test_cp1d_coverage_period_rule_requires_one_period_and_basis():
    cp1d = cpos_launch.coverage_instructions("CP-1D")
    assert "Use one Period for the current assessment across all three CP-1D fields" in cp1d
    assert "balance-sheet date and add-backs use a flow period" in cp1d
    assert "Basis column" in cp1d
    assert "CP-1D fields" not in cpos_launch.coverage_instructions("CP-1A")
    assert "CP-1D fields" not in cpos_launch.coverage_instructions("CP-2G")


def test_cp3_coverage_rule_requires_verbatim_basis():
    cp3 = cpos_launch.coverage_instructions("CP-3")
    expected = (
        "Copy each Instrument data row's Basis verbatim into every Coverage row for that "
        "instrument (do not shorten or specialize Basis per field)."
    )
    assert expected in cp3
    assert "do not shorten or specialize Basis per field" not in (
        cpos_launch.coverage_instructions("CP-1")
    )
    assert "do not shorten or specialize Basis per field" not in (
        cpos_launch.coverage_instructions("CP-3C")
    )


def test_forecast_rows_rule_and_cp3_coverage_size_unit_avoid_contradictions():
    from deploy_workflow.owners import cpos_launch_prompts

    rule = cpos_launch_prompts.FORECAST_ROWS_RULE
    assert "write `Not calculable`, not a dash `—`" in rule
    assert "closing cash is negative" in rule

    cp3 = cpos_launch.coverage_instructions("CP-3")
    assert "`EUR million` or `USD million`, never `EURm` or `US$m`" in cp3
    assert "US$m or EURm" not in cp3
    assert "US$m or EURm" in cpos_launch.coverage_instructions("CP-1")


def test_cp3c_and_cp2e_require_source_trace_header_and_keep_pins(tmp_path):
    sentence = (
        "Keep each canonical register's exact `Source Trace` column header from the method "
        "(never rename it to `Source`)."
    )
    cp3c = cpos_launch.split_cell_instructions("CP-3C")
    assert sentence in cp3c
    assert cp3c.endswith("\n\n")
    assert sentence in cpos_launch.RATE_GRID_RULE
    assert cpos_launch.RATE_GRID_RULE.endswith("\n\n")
    assert "never rename it to `Source`" not in cpos_launch.TRANSPORT_RULES
    assert "never rename it to `Source`" not in cpos_launch.split_cell_instructions("CP-3")
    assert "never rename it to `Source`" not in cpos_launch.split_cell_instructions("CP-4")

    _, texts = all_instructions(tmp_path, "relative_value")
    assert f"\n\n{cpos_launch.SPLIT_CELLS_PIN}." in texts["CP-3C"]
    assert sentence in texts["CP-3C"]
    assert f"\n\n{cpos_launch.RATE_GRID_PIN}." in texts["CP-2E"]
    assert sentence in texts["CP-2E"]
    assert "never rename it to `Source`" not in texts["CP-1"]
    assert "never rename it to `Source`" not in texts["CP-3"]


def test_cp5_transport_rules_waive_non_blocked_yaml_and_require_t59_module_codes():
    cp5 = cpos_launch.transport_rules("CP-5")
    assert "omit any YAML front-matter envelope unless a blocked module states" in cp5
    assert "`module_status: Blocked`" in cp5
    assert "CP-OS's six H2 headings in place of the method's legacy six headings" in cp5
    assert "In `T5.9`, write exact delivered upstream module codes" in cp5
    assert "T5.1" in cp5
    assert "omit any YAML front-matter envelope" not in cpos_launch.TRANSPORT_RULES
    assert "omit any YAML front-matter envelope" not in cpos_launch.transport_rules("CP-2")


def test_audit_markers_splits_comma_separated_upstream_module_codes(caplog):
    from deploy_vii.contracts import ModuleView
    from deploy_workflow.audit_marker import audit_markers

    sha = "0" * 64
    modules = [
        ModuleView(
            module_id="CP-1",
            title="Financial foundation",
            aliases=(),
            status="candidate",
            artifact_sha256=sha,
        ),
        ModuleView(
            module_id="CP-2D",
            title="Liquidity",
            aliases=(),
            status="candidate",
            artifact_sha256=sha,
        ),
        ModuleView(
            module_id="CP-5",
            title="Audit",
            aliases=(),
            status="candidate",
            artifact_sha256=sha,
        ),
    ]
    audit_lines = [
        "### T5.9 - Consolidated issue log",
        "",
        "| ID | Severity | Module | Finding | Status |",
        "| --- | --- | --- | --- | --- |",
        "| F-1 | Material | CP-1, CP-2D | Alignment check. | Open |",
    ]
    names = {"CP-1": "Financial foundation", "CP-2D": "Liquidity"}
    markers = audit_markers(modules, names, audit_lines)
    assert set(markers) == {"CP-1", "CP-2D"}
    assert markers["CP-1"].counts == (("Material", 1),)
    assert markers["CP-2D"].counts == (("Material", 1),)
    assert not any("names no delivered module" in r.message for r in caplog.records)


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        ("| capex | FY2024 |", "| unknown | FY2024 |", "needs capex"),
        ("| cash | FY2024 | 275", "| net debt | FY2024 | 275", "repeats for"),
        ("| revenue | FY2024 | 2250", "| revenue | FY2024 | 2024-09-30", "plain decimal"),
        ("| cash | FY2024 | 275 | US$m", "| cash | FY2024 | 275 | EURm", "Unit as `US$m`"),
        ("| period kind | FY2024 | FY", "| period kind | FY2024 | 2024-09-30", "period kind from"),
        (
            "| period end date | FY2024 | 2024-09-30",
            "| period end date | FY2024 | 2024-09-29",
            "must equal",
        ),
    ],
)
def test_the_checker_repairs_typed_coverage_rows(tmp_path, old, new, complaint):
    prepared, task, context = good_task(tmp_path, "CP-1")
    canned = (ROOT / "proof/handoffs/CP-1.md").read_text()
    coverage = canned.split("### Coverage data", 1)[1].split("## Calculations", 1)[0]
    assert old in coverage
    raw = answer(context, list(prepared.plan.layout.routes))
    pinned = (prepared.directory / prepared.plan.instructions["CP-1"].path).read_bytes()
    task = dataclasses.replace(task, instructions=pinned)
    check = checker(prepared.layout)
    assert not any(
        issue.startswith("CP-1 `### Coverage data`:")
        for issue in _checked_handoff(task, raw.encode(), check)
    )
    issues = _checked_handoff(task, raw.replace(old, new, 1).encode(), check)
    assert any(
        issue.startswith("CP-1 `### Coverage data`:") and complaint in issue for issue in issues
    ), issues


@pytest.mark.parametrize(
    ("lead", "severity", "title", "complaint"),
    [
        ("Credit quality is clear", "Material", "Source gap", None),
        (None, "Material", "Source gap", "separate `Lead:"),
        (
            (
                "One two three four five six seven eight nine ten eleven twelve "
                "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty twenty-one"
            ),
            "Material",
            "Source gap",
            "one to 20 words",
        ),
        ("Credit quality is clear", "Urgent", "Source gap", "Severity must be one of"),
        ("Credit quality is clear", "Minor", "", "non-empty gap title"),
    ],
)
def test_pinned_reader_metadata_checks_paragraphs_and_gap_titles(
    tmp_path, lead, severity, title, complaint
):
    prepared, task, context = good_task(tmp_path, "CP-0")
    raw = answer(context, list(prepared.plan.layout.routes))
    raw = raw.replace(
        "Lead: One item was observed",
        f"Lead: {lead}" if lead is not None else "",
        1,
    )
    gaps = f"| Severity | Gap |\n| --- | --- |\n| {severity} | {title} |\n\n"
    raw = re.sub(r"## Gaps\n.*?(?=^## )", f"## Gaps\n\n{gaps}", raw, flags=re.MULTILINE | re.DOTALL)
    instructions = (prepared.directory / prepared.plan.instructions["CP-0"].path).read_bytes()
    task = dataclasses.replace(task, instructions=instructions)
    assert b"Reader metadata contract R06 v1." in task.instructions
    issues = [
        issue
        for issue in _checked_handoff(task, raw.encode(), checker(prepared.layout))
        if issue.startswith(("CP-0 Lead", "CP-0 `Gaps`"))
    ]
    if complaint is None:
        assert issues == []
    else:
        assert any(complaint in issue for issue in issues), issues


def legal_declared(task: HandoffTask, legal: str) -> HandoffTask:
    """The task with its run context declaring `attachments.legal_documents` as ``legal``."""
    data = json.loads(task.sources["context"])
    data["attachments"]["legal_documents"] = legal
    sources = {**task.sources, "context": json.dumps(data).encode()}
    return dataclasses.replace(task, sources=sources)


def source_gate_issues(issues: tuple[str, ...]) -> list[str]:
    return [i for i in issues if "Blocked" in i and "No executed governing document" in i]


# Live run 2026-11-16 (TDG, Deep, Opus medium, legal documents "none"): CP-4 wrote `Completed with
# Limitations` from the 10-K's summary of the agreements, against REF_CP-4_STEPS line 31 ("Blocked:
# No executed governing document. Output blocked message and STOP.") and the forecast's
# `cp4-declared-none`.
@pytest.mark.parametrize(
    ("module", "legal", "status", "refused"),
    [
        ("CP-4", "none", "Completed with Limitations", True),
        ("CP-4", "executed", "Completed with Limitations", False),
        ("CP-4", "none", "Blocked", False),
        ("CP-1", "none", "Completed with Limitations", False),
    ],
)
def test_cp4_is_held_to_its_source_gate_when_the_context_declares_no_legal_documents(
    tmp_path, module, legal, status, refused
):
    prepared, task, context = good_task(tmp_path, module)
    task = legal_declared(task, legal)
    front = f"---\nmodule_id: {module}\nmodule_status: {status}\n---\n"
    raw = (front + answer(context, list(prepared.plan.layout.routes))).encode()
    issues = source_gate_issues(_checked_handoff(task, raw, checker(prepared.layout)))
    assert len(issues) == (1 if refused else 0)


NO_DOCUMENT = "Not supplied: no executed governing document"
EDGES = ("From", "Relationship", "Edge type", "To", "Evidence")
CHART = ("Test", "Threshold", "Current", "Headroom", "Direction", "Reporting unit")
EVENTS = ("Event date", "Date precision", "Published", "Event", "Status", "Source")


def table(head: tuple[str, ...], row: tuple[str, ...]) -> str:
    return "\n".join("| " + " | ".join(cells) + " |" for cells in (head, ("---",) * len(head), row))


NOT_ASSESSABLE = table(("Item", "Status"), ("Not assessable", NO_DOCUMENT))
# The blocked form CP-4 is sent (READER_PASSAGES, CONFIDENCE_RULE and the selector list in its
# instructions): `module_status: Blocked`, a Bottom line that begins `Not assessable: `, the gate
# register only, and each report selector once: its routed ones (a table selector with one
# not-assessable row, a prose selector with one sentence) and these fixed-header tables.
FIXED_SELECTORS = {
    "Chart data: covenant headroom": table(
        (*CHART, "Basis and limitation"), (*[NO_DOCUMENT] * 5, "x", "Not assessable.")
    )
    + "\n\nNo qualification.",
    "Events: Legal": table((*EVENTS, "Credit relevance"), (NO_DOCUMENT,) * 7),
    "Confidence inputs": table(("Input", "Value"), ("Not assessable", NO_DOCUMENT)),
    "Map: legal entities": table(EDGES, (NO_DOCUMENT,) * 5),
    "Map: intercreditor": table(EDGES, (NO_DOCUMENT,) * 5),
}


def blocked_cp4(context: dict, routes: list) -> str:
    gate = table(("Document", "Status", "Limitation"), (NO_DOCUMENT, "Blocked", "Source gate"))
    sentence = "Not assessable: no executed governing document was supplied."
    routed = {r.heading: NOT_ASSESSABLE if r.kind == "table" else sentence for r in routes}
    selectors = {**routed, **FIXED_SELECTORS}
    sections = [part for h, t in selectors.items() for part in (f"### {h}", "", t, "")]
    lines = [
        *("---", "module_id: CP-4", "module_status: Blocked", "---", "# CP-4", ""),
        *("## Request", "", f"{ISSUER} as of {AS_OF}.", "", "## Sources", ""),
        f"- annual.txt {context['sources']['annual.txt']}",
        f"- CP-1 {context['handoffs']['CP-1']['sha256']}",
        *("", "## Findings", "", "### Bottom line", ""),
        (
            "Not assessable: no executed governing document was supplied, so the covenants, their "
            "capacity and headroom and the lenders' protection are not established for this run."
        ),
        *("", "### T4.1 Source gate register", "", gate, "", *sections),
        *("## Calculations", "", "None.", "", "## Gaps", "", "None.", ""),
        *("## Next module", "", "The orchestrator selects the next module.", ""),
    ]
    return "\n".join(lines)


# Covenant & Refinancing (six table selectors), Deep (the live run's pathway) and Distressed
# (one prose selector).
@pytest.mark.parametrize(
    "pathway", ["covenant_refinancing", "deep_credit_assessment", "distressed_restructuring"]
)
def test_cp4_written_as_the_methods_blocked_message_is_accepted(tmp_path, pathway):
    prepared, task, context = good_task(tmp_path, "CP-4", pathway)
    task = legal_declared(task, "none")
    routes = [r for r in prepared.plan.layout.routes if r.module_id == "CP-4"]
    raw = blocked_cp4(context, routes).encode()
    assert _checked_handoff(task, raw, checker(prepared.layout)) == ()


def with_legal(context: Path, legal: str) -> Path:
    """The context file, rewritten to declare `attachments.legal_documents` as ``legal``."""
    data = json.loads(context.read_text())
    data["attachments"]["legal_documents"] = legal
    context.write_text(json.dumps(data))
    return context


def launched_blocked_cp4(sent: dict, routes: list) -> str:
    """`blocked_cp4` as a launched run's CP-4 writes it: listing every source and handoff sent."""
    text = blocked_cp4(sent, [r for r in routes if r.module_id == "CP-4"])
    first = (
        f"- annual.txt {sent['sources']['annual.txt']}\n- CP-1 {sent['handoffs']['CP-1']['sha256']}"
    )
    assert first in text
    listed = [f"- {n} {h}" for n, h in sent["sources"].items()]
    listed += [f"- {n} {h['sha256']}" for n, h in sent["handoffs"].items()]
    return text.replace(first, "\n".join(listed))


def filled_cp4(sent: dict, routes: list) -> str:
    """A CP-4 that writes every selector as if it had an agreement (live run 2026-11-16)."""
    return "---\nmodule_id: CP-4\nmodule_status: Completed with Limitations\n---\n" + answer(
        sent, routes
    )


def spelled(module_id: str) -> str:
    """A module id in words (digits spelled out), so a limitation line is its own."""
    words = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
    text = module_id.replace("-", " ").lower()
    return " ".join(re.sub(r"\d", lambda m: f" {words[int(m[0])]} ", text).split())


def run_declaring_legal(tmp_path: Path, provider, pathway: str, legal: str, cp4) -> int:
    """`main` on a fake-provider run whose context declares ``legal``; CP-4 answers ``cp4``."""
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway=pathway)
    context = with_legal(tmp_path / "context.json", legal)
    folder, preview = tmp_path / "issuer", tmp_path / "preview"
    routes = list(
        prepare(context, folder, preview, config="sol-medium", cap="15").plan.layout.routes
    )
    provider.answer = lambda sent: (
        cp4(sent, routes)
        if sent["module_id"] == "CP-4"
        else forecast_answer(sent, routes, REAL_DECLINED_BLOCK)
        if sent["module_id"] == "CP-2G"
        # A consumer of the Blocked CP-4 names its status in Limitations (the carry contract).
        else (
            answer(sent, routes).replace(
                "### Limitations\n\n",
                "### Limitations\n\n- Legal & covenants is Blocked, so the work of the "
                f"{spelled(sent['module_id'])} case that depends on it is restricted.\n",
                1,
            )
            if cp4 is launched_blocked_cp4 and "CP-4" in sent["handoffs"]
            else answer(sent, routes)
        )
    )
    return main(argv)


# Review of PR 45, finding 1 (owner-approved decision): with no legal documents declared CP-4 stops
# at its source gate, so a block that lists a later owner in the run goes to that owner. Only
# `capital-structure` lists one (CP-3); with an agreement declared the routing is unchanged.
@pytest.mark.parametrize("pathway", ["credit_snapshot", "deep_credit_assessment"])
@pytest.mark.parametrize(
    ("legal", "owner"), [("none", "CP-3"), ("executed", "CP-4"), ("draft", "CP-4")]
)
def test_capital_structure_goes_to_cp3_only_when_cp4_stops_at_its_source_gate(
    tmp_path, pathway, legal, owner
):
    context = with_legal(context_file(tmp_path, pathway), legal)
    cap = "30" if pathway == "credit_snapshot" else "40"
    prepared = prepare(
        context, issuer_folder(tmp_path), tmp_path / "out", config="sol-medium", cap=cap
    )
    routes = prepared.plan.layout.routes
    assert [r.module_id for r in routes if r.block_id == "capital-structure"] == [owner]


@pytest.mark.parametrize("pathway", ["credit_snapshot", "deep_credit_assessment"])
def test_a_run_with_a_blocked_cp4_delivers_cp3s_capital_structure(
    tmp_path, provider, capsys, pathway
):
    assert run_declaring_legal(tmp_path, provider, pathway, "none", launched_blocked_cp4) == 0
    assert [c[0] for c in provider.calls].count("CP-4") == 1
    receipt = next((tmp_path / "out" / "deliveries").glob("*/delivery.json"))
    coverage = json.loads((receipt.parent / "coverage.json").read_text())["modules"]
    placed = {
        module: [e["blocks"] for e in entries if e["heading"] == "Capital structure"]
        for module, entries in coverage.items()
    }
    assert placed["CP-3"] == [["capital-structure"]]
    assert placed["CP-4"] == []
    cp3 = (receipt.parent / "CP-3.md").read_text()
    section = cp3.partition("### Capital structure\n")[2].partition("\n### ")[0]
    assert "| Observed | 1 |" in section and "Not assessable" not in section
    assert "### Capital structure" not in (receipt.parent / "CP-4.md").read_text()


@pytest.mark.parametrize("pathway", ["credit_snapshot", "deep_credit_assessment"])
def test_a_cp4_written_without_an_agreement_is_still_refused(tmp_path, provider, capsys, pathway):
    assert run_declaring_legal(tmp_path, provider, pathway, "none", filled_cp4) == 1
    assert [c[0] for c in provider.calls].count("CP-4") == 3
    assert "CP-4 not accepted within bounds" in capsys.readouterr().err
    assert not (tmp_path / "out" / "deliveries").exists()


# main 39f1803f's CP-4 instructions for this input (Deep, legal documents `executed`): the source
# gate leaves them byte-identical. #49 (merged as 39f1803f) changed CP-4's text on purpose (the
# money-unit rule), so the value pinned at 0bca182 (a37cd27b...) was recomputed. Recompute only
# when CP-4's instructions change on purpose, as for METHOD_TEXT_SHA256_AT_1B41E65.
# 2026-11-25 (owner: "do the six fixes"): the covenant headroom rule names the four Direction
# words, a change on purpose; the value pinned at 39f1803f (284d83b0...) was recomputed
# (c41bfada...). The same day (owner: "apply recommendations") CP-4's method block is sent
# without its repeats, and the value was recomputed again. 2026-11-26 (CP-1 instruction PR): the
# every-module sentence gained "Treat its interest cover the same way, ..." (owner's item 3), so
# every module's instructions changed on purpose; the value pinned then (d3c2d13b...) was
# recomputed (edc64bfc...). 2026-11-28 (institutional voice & prose rules PR, Slice 2):
# PROSE_PASSAGES and _VOICE_HEAD changed before METHOD_MARK, so the value was recomputed again
# (897c4e0b...). 2026-11-28 (OD-01 register scope restoration & 15-module enforcement): CP-4
# joined REGISTER_SCOPE_MODULES with PRESENCE_RULE and its zero-cut section of
# CPOS_REGISTER_SCOPE.md, so the value was recomputed (04e1de16...).
# Redo R06 adds the reader metadata contract before METHOD_MARK. The same executed input
# measures d4d9969b... with that contract. R07 adds the covenant Coverage and basket rules
# and shortens the shared transport wording before METHOD_MARK. D-03 (H5) adds the \| pipe
# escaping and table-id placement sentence to _VOICE_HEAD before METHOD_MARK. S2.3a adds Issuer
# news (CP-NEWS) to the plain-name list in READER_METADATA_PIN before METHOD_MARK; the digest was
# recomputed for both changes. The constant keeps its name.
# S5 (QA root cause): instruction replacements, reader headings and scope guidance for CP-4.
# S4 (QA root cause): carry contract paragraph (D-S4-10).
# 2026-12-14 (S10 brackets and wording): a voice bullet and a Coverage name rule, and CP-4's blocker
# names and Unit lose their backticks; without those changes the text hashes to S4's 2c4240b0...
# 2026-12-15 (lead rule wording): READER_METADATA_RULES carries the Lead rule; without this change
# the text hashes to S10's 0c37de13...
# 2026-12-15 (number style wording): the voice and CP-8 wording and the CP-4C example (E5); at the
# lead branch tip (31c4562ef) the text hashes to 7070438a...
# 2026-12-29, Slice 3: CP-5 adds 548 characters, including when selected in Custom.
# 2026-12-29 (Slice 6): pin the executed CP-4 instructions with the Sources provenance contract.
CP4_DEEP_EXECUTED_SHA256_AT_39F1803 = (
    "d328f48e9b2508d3345c06243d7f6c31fcb8524274216509640b3eb707f9b7ed"
)


# Review of PR 45, finding 2: CP-4 learnt its gate only from a refusal, one full write later.
def test_cp4_is_told_its_source_gate_only_when_no_legal_documents_are_declared(tmp_path):
    texts = {}
    for legal in ("none", "executed"):
        base = tmp_path / legal
        base.mkdir()
        context = with_legal(context_file(base, "deep_credit_assessment"), legal)
        prepared = prepare(
            context, issuer_folder(base), base / "out", config="sol-medium", cap="40"
        )
        texts[legal] = (base / "out" / prepared.plan.instructions["CP-4"].path).read_text()
    executed = hashlib.sha256(texts["executed"].encode()).hexdigest()
    assert executed == CP4_DEEP_EXECUTED_SHA256_AT_39F1803
    assert texts["none"] != texts["executed"]
    assert "No executed governing document" in texts["none"]
    assert cpos_launch._SOURCE_GATE in texts["none"]
    assert cpos_launch._SOURCE_GATE not in texts["executed"]


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        (ISSUER, "Someone Else", "selected issuer"),
        (AS_OF, "2024-01-01", AS_OF),
        (hashlib.sha256(UPSTREAM).hexdigest(), "gone", "CP-1"),
        ("annual.txt " + hashlib.sha256(b"Net sales").hexdigest(), "nothing", "source"),
        ("### Red flags", "### Other", "Red flags"),
        (
            "### Red flags\n\n| Item | Value |\n| --- | --- |\n| Observed | 1 |",
            "### Red flags",
            "Red flags",
        ),
    ],
)
def test_checker_rejects_each_missing_anchor(tmp_path, old, new, complaint):
    prepared, task, context = good_task(tmp_path, "CP-4")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


def test_module_without_report_sections_still_needs_the_issuer(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-0")
    raw = answer(context, []).replace(ISSUER, "Someone Else").encode()
    assert any(
        "selected issuer" in i for i in _checked_handoff(task, raw, checker(prepared.layout))
    )


PERSONA = (
    "You are a senior credit research analyst at a leading credit fund, specialising in high "
    "yield credit and leveraged loans. Your research is used throughout the firm for key "
    "investment decisions; it is presented to senior credit committees and affects portfolio "
    "management. Your findings are institutional-grade, deeply analytical and data-dense, fully "
    "reasoned with explicit links from data to risk to credit implication. Say nothing generic "
    "unless it is tied to issuer-specific mechanics. Write in a detailed, structured style "
    "grounded in the provided data, and say when information is insufficient. State explicitly "
    "when information comes from external sources. Lead with the judgement; use data to support "
    "it, not to narrate it.\n\n"
)
PROSE_BLOCK_START = (
    "Reader passages. The reader is a portfolio manager or credit committee member who has not "
    "read the source documents. Write in active first-person plural credit-desk voice "
    "(`We view...`, `We expect...`, `We prefer first-lien secured debt over subordinated notes`), "
    "never faceless "
    "third-person or passive litigator prose. Target at most 25 words per sentence, avoid chains "
    "over 35 words, and split comma-spliced clauses into direct sentences. Never use an internal "
    "module name as a grammatical subject (write `Liquidity covers near-term maturities...`, "
    "never `Liquidity found...`). Never append tautological disclaimers (`X, not proof of Y`, "
    "`not an assurance`, `does not guarantee`) in `### Bottom line` or `### Key findings`: state "
    "material caveats once in `### Limitations`.\n"
    "After the analysis is finished, open `## Findings` with these "
    "four sections, each exactly once, in this order, before any other `## Findings` content:\n"
    "- `### Bottom line`: one or two paragraphs. Open directly with a bold declarative first "
    "sentence (`**We view ...**`) stating this module's view and its consequence for creditors, "
    "in at most 45 words — never insert a separate standalone headline paragraph above that first "
    "sentence. Start it with a word, not a figure or a symbol. The whole Bottom line is at most "
    "180 words.\n"
    "- `### Key findings`: one bullet or paragraph per finding, each opening with a bold 5–10 "
    "word thesis lead-in followed by 1–2 concise sentences (`- **Aftermarket pricing sustains "
    "53% margins.** ...`); give figures only where they move the view.\n"
    "- `### Contrary evidence and what would change the view`: prose giving the strongest "
    "evidence against the view alongside explicit **Upgrade triggers** and **Downgrade triggers**. "
    "Any numeric trigger must be grounded in the sources or `## Calculations`; where sources give "
    "no numeric threshold, state a concrete qualitative trigger rather than inventing a number.\n"
    "- `### Limitations`: a bulleted list, one limitation per item, each saying which "
    "conclusion it changes and how."
)
DATA_BLOCK = (
    "Reader passage. The reader is a portfolio manager or credit committee member who has not "
    "read the source documents. Open `## Findings` with `### Bottom line`: one or two "
    "paragraphs whose first sentence states this module's view and its consequence for "
    "creditors, in at most 45 words; the whole Bottom line is at most 180 words. If this module "
    "is blocked, its `### Bottom line` begins exactly "
    "`Not assessable: ` followed by why (the exact words that mark it blocked); a module that "
    'is not blocked must not use the words "not assessable" in its Bottom line. Your tables '
    "follow as the main content, unchanged and exact.\n\n"
)
READER_LAYER_SECTIONS = (
    "docs/reuse/selected-methods/CANON_SHARED.md § Reader-facing research layer",
    "docs/reuse/selected-methods/CANON_SHARED.md § Credit-research reading order",
)
CANON_APPENDIX_SECTION = "docs/reuse/selected-methods/CANON_SHARED.md § Analytical appendix"


def all_texts(tmp_path: Path) -> dict[str, str]:
    prepared = prepare(
        context_file(tmp_path, "relative_value"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    return {
        module: (tmp_path / "out" / ref.path).read_text()
        for module, ref in prepared.plan.instructions.items()
    }


def test_the_persona_and_its_added_line_reach_every_module(tmp_path):
    for module, text in all_texts(tmp_path).items():
        assert PERSONA in text, module


def test_prose_modules_get_four_passages_and_data_modules_only_the_bottom_line(tmp_path):
    texts = all_texts(tmp_path)
    assert {"CP-0", "CP-1", "CP-1C"} <= set(texts) and "CP-2" in texts
    for module, text in texts.items():
        head = text.partition(cpos_launch.METHOD_MARK)[0]
        assert (
            "- Write evidence, risk mechanism and credit implication as ordinary sentences" in head
        )
        assert "End a paragraph or list item that rests on a source" in head
        assert "Cite modules and locators in brackets" not in text, module
        if module in DATA_MODULE_IDS:
            assert DATA_BLOCK in head, module
            assert "Reader passages. " not in head, module
        else:
            assert PROSE_BLOCK_START in head, module
            assert "Where the credit-research reading order's opening H3 or front sequence" in head
            assert DATA_BLOCK not in head, module
        assert "place `### " not in text and "### Reader summary" not in text, module


def test_a_report_selector_named_like_a_passage_is_the_passage_and_is_asked_once(tmp_path):
    prepared = prepare(
        context_file(tmp_path, "credit_snapshot"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    named = [r for r in prepared.plan.layout.routes if r.heading == "Key findings"]
    assert [(r.module_id, r.kind) for r in named] == [("CP-2", "prose")]
    text = (tmp_path / "out" / prepared.plan.instructions["CP-2"].path).read_text()
    assert "- `### Key findings`: the reader passage of that name is this report selector" in text
    assert "- `### Key findings`: prose only." not in text


def test_a_blocked_module_is_told_to_keep_its_report_selectors(tmp_path):
    prepared, _, _ = good_task(tmp_path, "CP-2", "credit_snapshot")
    text = (tmp_path / "out" / prepared.plan.instructions["CP-2"].path).read_text()
    head = text.partition(cpos_launch.METHOD_MARK)[0]
    assert "write only `### Bottom line` of these four sections" in head
    assert "still each written exactly once even if blocked" in head
    assert "even if this module is blocked" in head  # the CP-2 collision line


def test_the_voice_and_precedence_rules_cover_method_labels_and_the_front_sequence(tmp_path):
    head = all_texts(tmp_path)["CP-2"].partition(cpos_launch.METHOD_MARK)[0]
    assert "`Evidence:`, `Risk Mechanic:`, `Credit Implication:`" in head
    assert "write those as sentences" in head
    assert "front sequence (the 90-150 word view, quantified drivers and front metrics" in head
    assert "its table and appendix rules still apply after `### Limitations`" in head


def test_the_limitation_instruction_says_repeats_across_the_run_are_refused(tmp_path):
    head = all_texts(tmp_path)["CP-2"].partition(cpos_launch.METHOD_MARK)[0]
    assert "any handoff accepted earlier in this run" in head
    assert "word each limitation for this module's own conclusion" in head
    assert "Do not repeat a limitation that a supplied handoff" not in head


def test_the_canon_reader_layer_goes_to_prose_modules_only(tmp_path):
    for module, names in METHODS.items():
        sent = [name for name, _ in cpos_launch.method_sections(module)]
        for section in READER_LAYER_SECTIONS:
            assert (section in names) == (section in sent) == (module not in DATA_MODULE_IDS)
    body = dict(cpos_launch.method_sections("CP-2"))
    assert body[READER_LAYER_SECTIONS[0]].startswith("#### Reader-facing research layer\n")
    assert body[READER_LAYER_SECTIONS[1]].startswith("##### Credit-research reading order\n")


def test_a_heading_section_ends_at_the_next_heading_of_the_same_or_higher_level():
    score = "docs/reuse/selected-methods/CANON_SHARED.md § CP_CONFIDENCE_SCORE.md"
    text = (ROOT / "docs/reuse/selected-methods/CANON_SHARED.md").read_text()
    start = text.index("## CP_CONFIDENCE_SCORE.md\n")
    end = text.find("\n## ", start + 1)
    assert cpos_launch._method_file(score) == text[start : end + 1]  # as before the generalisation
    reading = cpos_launch._method_file(READER_LAYER_SECTIONS[1])
    assert reading.startswith("##### Credit-research reading order\n")
    assert "\n##### " not in reading and "\n#### " not in reading


def test_a_method_heading_that_is_missing_or_repeated_is_refused():
    with pytest.raises(ValueError, match="expected one heading"):
        cpos_launch._method_file("docs/reuse/selected-methods/CANON_SHARED.md § No such heading")


def test_the_checker_accepts_a_good_prose_answer_and_a_good_data_answer(tmp_path):
    for module in ("CP-4", "CP-1"):
        (tmp_path / module).mkdir()
        prepared, task, context = good_task(tmp_path / module, module)
        raw = answer(context, list(prepared.plan.layout.routes))
        assert ("### Key findings" in raw) == (module not in DATA_MODULE_IDS)
        assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == (), module


def prose_issues_of(tmp_path, module, change, **task_fields):
    prepared, task, context = good_task(tmp_path, module)
    raw = change(answer(context, list(prepared.plan.layout.routes)))
    task = dataclasses.replace(task, **task_fields)
    return _checked_handoff(task, raw.encode(), checker(prepared.layout))


def test_the_checker_rejects_a_missing_bottom_line(tmp_path):
    issues = prose_issues_of(
        tmp_path,
        "CP-4",
        lambda raw: re.sub(  # the carry contract's Basis line may end the paragraph
            "### Bottom line\n\nLead: One item was observed\n"
            + re.escape(READER_BOTTOM_LINE)
            + "(?:\nBasis: [^\n]*)?\n\n",
            "",
            raw,
            count=1,
        ),
    )
    assert any(i.startswith("Prose check 1") for i in issues), issues


def test_the_checker_rejects_a_module_code_in_a_key_finding(tmp_path):
    issues = prose_issues_of(
        tmp_path,
        "CP-4",
        lambda raw: raw.replace("cover is thin at 3.1x", "cover is thin at 3.1x per CP-2D"),
    )
    assert any(i.startswith("Prose check 2") and "CP-2D" in i for i in issues), issues


def test_the_checker_rejects_pipeline_wording_after_the_reader_passages(tmp_path):
    issues = prose_issues_of(
        tmp_path,
        "CP-4",
        lambda raw: raw.replace(
            "## Calculations", "## Calculations\n\nThe helper scripts were not run.", 1
        ),
    )
    assert any(
        i.startswith("Prose check 10") and 'in section "Calculations"' in i for i in issues
    ), issues


def test_the_checker_rejects_a_bare_figure(tmp_path):
    issues = prose_issues_of(
        tmp_path, "CP-4", lambda raw: raw.replace("cover is thin at 3.1x", "debt is 1,250")
    )
    assert any(i.startswith("Prose check 8") and "1,250" in i for i in issues), issues


def test_a_limitation_repeated_from_an_accepted_handoff_is_rejected(tmp_path):
    limitation = "Synthetic data only in the cp four case, so no conclusion carries weight."
    accepted = {"CP-2": f"## Findings\n\n### Limitations\n\n- {limitation}\n".encode()}
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    plain = prose_issues_of(tmp_path / "a", "CP-4", lambda raw: raw)
    assert not any(i.startswith("Prose check 7") for i in plain), plain
    issues = prose_issues_of(tmp_path / "b", "CP-4", lambda raw: raw, accepted=accepted)
    assert any(i.startswith("Prose check 7") for i in issues), issues


def test_accepted_handoffs_stay_out_of_the_request_fingerprint(tmp_path):
    (tmp_path / "task").mkdir()
    prepared, task, context = good_task(tmp_path / "task", "CP-4")
    raw = answer(context, list(prepared.plan.layout.routes)).encode()
    folders = []
    for name, accepted in (("plain", {}), ("with", {"CP-2": b"# accepted"})):
        shown = dataclasses.replace(task, accepted=accepted)
        _handoff(shown, tmp_path / name, lambda _task: raw, lambda *_: (), 1)
        folders.append(sorted(p.name for p in (tmp_path / name / "requests" / "CP-4").iterdir()))
    assert folders[0] == folders[1] and len(folders[0]) == 1


def test_every_selected_method_file_exists():
    assert all(
        (ROOT / path.split(" § ")[0]).is_file() for files in METHODS.values() for path in files
    )


# --- module method gaps (owner, 2026-11-10: "Fix all ... Keep a copy of the methodology") --------
SKILLS = "docs/reuse/selected-methods/skills/"
# Written from each SKILL.md's own words ("mandatory, not optional", "binding method for the ...
# phase", "they bind every run", "Read ...; materialize its run-specific brief"), not from METHODS.
BINDING_COMPANIONS = {
    "CP-0": ("cp-0-source-readiness/references/REF_CP-0_STEPS.md",),
    "CP-1": (
        "cp-1-canonical-data-foundation/references/REF_CP-1_STEPS.md",
        "cp-1-canonical-data-foundation/references/CP-1_RUNBOOK.md",
    ),
    "CP-1B": (
        "cp-1b-earnings-delta/SKILL.md",
        "cp-1b-earnings-delta/references/REF_CP-1B_STEPS.md",
    ),
    "CP-1A": (
        "cp-1a-business-transaction-fact-pack/references/REF_CP-1A_STEPS.md",
        "cp-1a-business-transaction-fact-pack/references/REF_CP-2C_STEPS.md",
    ),
    "CP-2": ("cp-2-fundamental-credit-synthesizer/references/REF_CP-2_STEPS.md",),
    "CP-2A": ("cp-2a-downside-pathway/references/REF_CP-2A_STEPS.md",),
    "CP-3C": (
        "cp-3c-refinancing-lme-risk/references/REF_CP-3C_STEPS.md",
        "cp-3c-refinancing-lme-risk/references/CP-3C_RUNBOOK.md",
    ),
    "CP-3": (
        "cp-3-relative-value-security-selection/references/CP-3A_RUNBOOK.md",
        "cp-3-relative-value-security-selection/references/CP-3B_RUNBOOK.md",
        "cp-3-relative-value-security-selection/references/REF_CP-3B_STEPS.md",
        "cp-3-relative-value-security-selection/references/CP-3_SCHEMA_REFERENCE.md",
    ),
    "CP-4": (
        "cp-4-legal-covenant-interpreter/references/CP-4_RUNBOOK.md",
        "cp-4-legal-covenant-interpreter/references/CP-4A_RUNBOOK.md",
        "cp-4-legal-covenant-interpreter/references/REF_CP-4A_STEPS.md",
        "cp-4-legal-covenant-interpreter/references/CP-4B_RUNBOOK.md",
        "cp-4-legal-covenant-interpreter/references/REF_CP-4B_STEPS.md",
    ),
    "CP-5": ("cp-5-evidence-trace-validator/references/CP-5_RUNBOOK.md",),
    "CP-6": ("cp-6-ic-debate-challenge/references/REF_CP-6A_STEPS.md",),
    "CP-DR": ("cp-os-credit-os/references/CP_DR_RESEARCH_BRIEF_V1.md",),
}
SKILL_MODULES = [
    *(
        "CP-0",
        "CP-1",
        "CP-1A",
        "CP-1B",
        "CP-1C",
        "CP-1D",
        "CP-2",
        "CP-2A",
        "CP-2D",
        "CP-2E",
        "CP-2G",
        "CP-2H",
        "CP-3",
        "CP-3C",
        "CP-3D",
    ),
    *("CP-4", "CP-4C", "CP-5", "CP-6", "CP-DR"),
]


def test_each_module_is_sent_the_companions_its_method_calls_binding():
    for module, names in BINDING_COMPANIONS.items():
        for name in names:
            assert SKILLS + name in METHODS[module], (module, name)


def selector_headings(text):
    """The `### ...` headings of the selector list ("Report selectors, each exactly once")."""
    block = text.partition("Report selectors, each exactly once")[2].partition(
        cpos_launch.METHOD_MARK
    )[0]
    return re.findall(r"^- `(### [^`]+)`", block, flags=re.MULTILINE)


def test_cp2_and_cp1a_run_the_deploy_v_skills_not_the_deploy_vii_stand_ins(tmp_path):
    """Owner, 2026-11-13 ("Build rec. 1, then run"): the 18-step CP-2 skill and the CP-1A skill
    with its CP-2C bundle are sent; the short JSON-transport stand-ins are not."""
    cp2 = cpos_launch.method_text("CP-2")
    for phrase in (
        "# CP-2 \u2014 FundamentalCreditSynthesizer",
        "#### Workflow \u2014 18 Steps",
        "business profile vs typical leveraged-credit issuers in the sector",
    ):
        assert phrase in cp2, phrase
    for phrase in (
        "You receive no source text",
        "no peer ranking",
        "src/deploy_vii/methods/cp2.md",
    ):
        assert phrase not in cp2, phrase
    cp1a = cpos_launch.method_text("CP-1A")
    assert "# CP-1A Business Transaction Fact Pack" in cp1a
    assert "## Absorbed phase \u2014 CP-2C, binding on every CP-1A run" in cp1a
    assert "## REF_CP-2C_01_SourceGateReadiness.md" in cp1a  # a line of REF_CP-2C_STEPS.md
    for phrase in ("src/deploy_vii/methods/cp1a.md", "Python owns every figure"):
        assert phrase not in cp1a, phrase
    # Selectors read from the prepared text before the change; Confidence inputs is the addition.
    _, texts = all_instructions(tmp_path)
    expected = {
        "CP-2": ["### Map: credit-risk transmission"],
        "CP-1A": [
            "### Events: Issuer history",
            "### Map: ownership and control",
            "### Map: operating model to credit",
        ],
    }
    for module, old in expected.items():
        got = selector_headings(texts[module])
        assert sorted(got) == sorted([*old, "### Confidence inputs"]), module
        assert "`### Confidence inputs`" in texts[module].partition(cpos_launch.METHOD_MARK)[0]


def test_cp3c_runs_the_deploy_v_skill_not_the_deploy_vii_stand_in():
    """The stand-in (cp3c.md) forced the liability-management path to Insufficient Information
    and barred every digit from text; the Deploy V skill assesses legal capacity, sponsor
    willingness, the path taxonomy and a scenario map."""
    text = cpos_launch.method_text("CP-3C")
    for heading in (
        "# CP-3C Refinancing and Liability-Management Risk",
        "## REF_CP-3C_04_LegalCapacityForLME.md",
        "## REF_CP-3C_05_SponsorGovernanceWillingness.md",
        "## Refinancing / LME Path Taxonomy (12 paths)",
        "## REF_CP-3C_10_ScenarioMap.md",
    ):
        assert heading in text, heading
    for phrase in (
        "Text carries no figure and no digit",
        "The liability-management path is Insufficient Information",
        "src/deploy_vii/methods/cp3c.md",
    ):
        assert phrase not in text, phrase
    # The r17 edit: register T3D.2 carries Scale, in the skill and in the step file.
    assert "Currency`|`Scale`|`Maturity Date`" in text
    assert "        - Currency\n        - Scale\n        - Maturity Date\n" in text


def test_cp0_runs_the_deploy_v_skill_not_the_json_stand_in(tmp_path):
    """The stand-in (cp0.md) asks for a ReadinessReview matching a JSON Schema and applies a
    digit rule to `analysis[].text`; this transport is Markdown. CP-0 now gets Deploy V's skill
    and its step file, and a project block that says what the launcher already did."""
    _, texts = all_instructions(tmp_path, modules=("CP-0", "CP-1", "CP-2A"))
    text = texts["CP-0"]
    head, _, method = text.partition(cpos_launch.METHOD_MARK)
    for heading in (
        "## Runbook \u2014 binding method, inline",
        "#### Source hierarchy",
        # run_expectations cites this sentence as the source of its management-claims rule.
        (
            "1 \u2014 controlling/primary filings, executed legal documents and official "
            "schedules; 2 \u2014 issuer/agency releases, presentations, certificates and reports;"
        ),
        "#### T8 recommended-run command contract",
        (
            "- **required_register_ids**: T1; T2; T3; T4; T5; T6; T7; T8; "
            "P1; P2; P3; P4; P5; P6; P7; P8"
        ),
        "## REF_CP-0_I_DownstreamReadiness.md",
        "**Recommended Run Command Sheet**",
    ):
        assert heading in method, heading
    for phrase in ("ReadinessReview", "JSON Schema", "src/deploy_vii/methods/cp0.md"):
        assert phrase not in text, phrase
    # The management-claims expectation cites the sentence the CP-0 method text sent carries,
    # not the stand-in's wording: the citation and the sent text must agree.
    cited = next(r for r in RULES if r.key == "run-financials-management-claims").basis
    source_hierarchy = (
        "1 \u2014 controlling/primary filings, executed legal documents and official "
        "schedules; 2 \u2014 issuer/agency releases, presentations, certificates and reports;"
    )
    assert source_hierarchy in cited
    assert source_hierarchy in method
    assert "cp0.md" not in cited
    # The project block: sent to CP-0 only, in the head before the method.
    for words in (
        "already listed, hashed and pinned the sources",
        "Do not write the registers P1, P2, P4, P6, P7 and P8",
        "Do not write T7 or T8: CP-OS orders the modules.",
        "Write P3 and the readiness tables T1 input gate, T2 source register",
        "T4 content-to-module map and T6 evidence trace",
        "State any missing document under `## Gaps`.",
        "only for a source the effective-source set does not carry",
        "never a readiness ground and never a `CONDITIONAL` condition",
        "The package, parse and hash checks were done by the launcher: record no result for them",
        "the objective is the selected pathway's use case",
        "record it in T1",
    ):
        assert words in head, words
    assert all(
        "already listed, hashed and pinned" not in t.partition(cpos_launch.METHOD_MARK)[0]
        for name, t in texts.items()
        if name != "CP-0"
    )
    assert "HOST SOURCE PREPARATION" not in text
    # CP-0 is a data module and is now scored: it owes the bottom line and the confidence inputs.
    assert "`### Confidence inputs`" in head


CPDR_QUESTIONS = (
    "`competition`",
    "`metric-definitions`",
    "`valuation-context`",
    "`market-demand`",
    "`industry-structure`",
    "`regulation`",
)
OPEN_WEB_SENTENCE = "There is no open-web discovery in this host. Never substitute"
PACK_TOOLS_ONLY_QUOTE = "returned by `read_pages` or `search_source`; `period_end`"
PACK_TOOLS_ONLY_READ = "read only with `list_sources`, `read_pages` and `search_source`. Item text"


def test_cpdr_runs_one_method_text_the_cp_os_version_2_skill():
    """The versions report (CP-DR, conflicts 1-7): the v1 skill plus `cpdr.md` disagreed on who
    writes the tables, the tool names and the answer states. One text now: cp-os version 2.0."""
    text = cpos_launch.method_text("CP-DR")
    assert "src/deploy_vii/methods/cpdr.md" not in text
    assert "Version: 2.0 | Date: 2026-11-04 | Method cp-dr/2026-10-31" in text
    at = [text.index(question) for question in CPDR_QUESTIONS]
    assert at == sorted(at)
    assert "Never type an amount that is not inside the quote" in text
    for phrase in ("Python composes the tables", "search_pack", "answered/partly/not_found"):
        assert phrase not in text, phrase
    # Named edit 2b (caos-databricks vendor/deploy-v): a gap row is typed `gap`, and missing
    # evidence is Complete with Gaps, never Blocked; the step bundle says the same.
    assert "whose `claim_type` is `gap`" in text
    assert "whose `claim_type` is `source_characterisation`" not in text
    assert "Missing evidence makes a question UNRESOLVED and the run Complete with Gaps" in text
    assert "Missing evidence alone is never `Blocked`." in text
    assert "a gap row, which records a search that found nothing, takes `gap`" in text


@pytest.mark.one_width  # calls run_live_handoffs itself, whose default is 1
def test_cpdr_open_web_limit_is_conditional_on_the_web_search_rules(tmp_path, provider):
    """Named edit 2a. The skill said there is no open-web discovery in this host while the project
    offers `web_search` with WEB_SEARCH_RULES appended to the system text. The condition is named as
    the model receives it: the paragraph that begins "web_search reaches public web pages"."""
    from deploy_workflow.model.handoff import WEB_SEARCH_RULES

    assert WEB_SEARCH_RULES.lstrip().startswith("web_search reaches public web pages")
    assert OPEN_WEB_SENTENCE not in cpos_launch.method_text("CP-DR")
    root = tmp_path / "rulings"
    root.mkdir()
    for name, configs in (("on.md", "sol-medium, web-search"), ("off.md", "sol-medium")):
        lines = (
            "lifts: live-provider-pause",
            "by: user",
            "date: 2026-11-10",
            f"configs: {configs}",
        )
        (root / name).write_text("\n".join(lines) + "\n")
    assert main(launch(tmp_path, "--ruling", str(RULING), pathway="relative_value")) == 0
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: answer(context, routes)
    manifest = tmp_path / "out/workflow.json"
    layout = HandoffPlan.model_validate_json(manifest.read_bytes()).layout
    systems = {}
    for name in ("on.md", "off.md"):
        provider.systems.clear()
        cpos_launch.run_live_handoffs(
            manifest,
            tmp_path / name,
            ruling=root / name,
            check=checker(layout),
            max_turns=4,
            max_output_tokens=cpos_launch.MAX_OUTPUT_TOKENS,
            rulings_root=root,
        )
        systems[name] = provider.systems["CP-DR"]
    for name, granted in (("on.md", True), ("off.md", False)):
        system = systems[name]
        assert (WEB_SEARCH_RULES in system) is granted
        assert OPEN_WEB_SENTENCE not in system
        condition = "unless this run's instruction carries the paragraph that begins \"web_search"
        assert condition in system
        for question in CPDR_QUESTIONS:
            assert question in system
        assert "Never type an amount that is not inside the quote" in system
        # Named edit 2a-4: the reading and TDR.6 quote clauses no longer name pack tools alone.
        assert PACK_TOOLS_ONLY_QUOTE not in system
        assert PACK_TOOLS_ONLY_READ not in system
        assert 'or, when the paragraph that begins "web_search reaches' in system
        assert "Python composes the tables" not in system
        assert "search_pack" not in system


# ---- Deploy V methods plan, Task 5A (2026-11-13): CP-2D, CP-4 and CP-4C send the caos-databricks
# versions (vendor/deploy-v, repo HEAD dfff264) with named edits: the `qa_status` map sentence of
# common rule 10 (all three) and CP-4C's LITE profile text are removed. Each module: one sentence
# of the new text is in the built instruction, one sentence of the old text and each removed
# sentence are not.
def test_cp2d_instruction_carries_the_six_column_months_to_empty_register(tmp_path):
    text = instruction_text(tmp_path, "CP-2D")
    assert (
        "T2E.6: `Calculation`|`Result`|`Formula / Inputs`|`Cash-Burn Basis`|`Status`|`Source Trace`"
        in text
    )
    assert (
        "where the period is cash-generative (average monthly burn at or below zero) there is no "
        "runway to exhaust and `Result` is `Not Calculable`" in text
    )
    assert (
        "T2E.5: `Bridge Item`|`Amount`|`Currency and Scale`|`Source / Calculation`|`Status`"
        "|`Credit Comment`|`Source Trace`" in text
    )
    assert "T2E.6: Months to Empty result (numeric) + calculation basis narrative" not in text
    assert "`qa_status` follows the run's own status" not in text  # the named edit


def test_cp4_instruction_asks_for_the_reason_form_of_the_placeholder(tmp_path):
    text = instruction_text(tmp_path, "CP-4")
    assert (
        "write `[Insufficient Information] — ` and name the missing document (for example "
        "`[Insufficient Information] — intercreditor agreement not in the source set`), never "
        "the bare placeholder" in text
    )
    assert "`[Insufficient Information]` where the document is not provided." not in text
    assert "`qa_status` follows the run's own status" not in text  # the named edit


def test_cp4c_instruction_answers_no_distress_gate_with_not_applicable(tmp_path):
    text = instruction_text(tmp_path, "CP-4C")
    assert (
        "Without a documented distress gate the module builds no restructuring scenario and "
        "returns `Not Applicable` (Phase 1), which is a complete answer; only an unresolved "
        "scope holds the run." in text
    )
    assert "Requires a validated handoff from CP-0, CP-1, CP-2A, CP-2G and CP-4" in text  # E4
    # Named edit E4 (2026-11-13): the profile distinction no longer exists in the text.
    assert "In FULL_CREDIT_32, requires" not in text
    assert "in both profiles" not in text
    assert "Optional upstream, used when present: CP-2A, CP-2G, CP-4." not in text
    for gone in (  # the named edits: caos-only profile text and the qa_status map
        "LITE_CREDIT_22",
        "UPGRADE",
        "`qa_status` follows the run's own status",
    ):
        assert gone not in text, gone


def test_a_handoff_in_the_new_register_shapes_passes_the_chart_checks():
    """Nothing in the CP-OS checker reads T2E.5, `Months to Empty` or a CP-4C `Not Applicable`
    answer: `chart_issues` reads only the `### Chart data:` tables. A cash-generative CP-2D and a
    CP-4C with no distress gate state every chart amount as `Not supplied: <reason>`."""
    gap = "Not supplied: the period is cash-generative, there is no runway"
    text = "### Chart data: liquidity bridge\n\n" + synthetic_table(
        ALLOCATION_HEAD,
        f"| Opening liquidity | {gap} | US$m | S. |",
        f"| Closing liquidity | {gap} | US$m | S. |",
    )
    bridge = next(t for t in cpos_launch.OWNER_TABLES["CP-2D"])
    assert cpos_launch.chart_issues(text, bridge) == ()
    na = "Not supplied: no documented distress gate, CP-4C returned Not Applicable"
    recovery = f"### {RECOVERY}\n\n" + synthetic_table(
        RECOVERY_HEAD, f"| {na} | {na} | {na} | {na} | {na} | US$m | S. |"
    )
    spec = next(t for t in cpos_launch.OWNER_TABLES["CP-4C"] if t.heading == RECOVERY)
    assert cpos_launch.chart_issues(recovery, spec) == ()


# ---- Deploy V methods plan, Task 5B (2026-11-13): seven sent skills take one small named
# correction each from caos-databricks vendor/deploy-v (repo HEAD dfff264) or cp-os 115f664. Each
# module: one sentence of the new text is in the built instruction and the sentence it replaced is
# not. Nothing in the CP-OS checker reads a T2.10 Direction, a T2H.3 `case`, a T1D `NONE` row or
# the skills' critical-cell blocklist (`chart_issues` reads only the `### Chart data:` tables).
def blocklist_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if "critical_cell_values_casefold" in line]


def test_cp5_instruction_says_cp6_runs_after_cp5_and_is_not_its_input(tmp_path):
    text = instruction_text(tmp_path, "CP-5")
    assert (
        "**Downstream (QA gate):** CP-6 and CP-6A run only after this handoff is accepted (the "
        "catalog's CP-5 \u2192 CP-6 QA gate); they are never CP-5's input" in text
    )
    assert "CP-6 and CP-6A run after CP-5 and are not its input" in text
    for gone in (  # the sentences that said CP-5 reads CP-6 and CP-6A
        "All analytical modules (CP-1 through CP-4A, CP-6, CP-6A), CP-5A QA output",
        "all analytical modules (CP-1 through CP-4A, CP-6, CP-6A)",
        "(especially CP-3, CP-6, CP-6A)",
    ):
        assert gone not in text, gone


def test_cp6_instruction_says_its_qa_gate_is_cp5_upstream_of_it(tmp_path):
    text = instruction_text(tmp_path, "CP-6")
    assert (
        "Its QA gate is CP-5: CP-6 runs only after CP-5's handoff is accepted (Passed or "
        "Restricted), so CP-5 is upstream of CP-6 and never its consumer." in text
    )
    assert (
        "**Upstream (QA gate):** CP-5, CP-5A (accepted before this module runs; "
        "CP-5 is never its consumer)" in text
    )
    assert "UP (QA gate): CP-5, CP-5A | DOWN (Analytical): CP-6A" in text
    assert "UP (QA gate): CP-5, CP-5A | DOWN (Analytical): (terminal L6 module)" in text
    assert "**Downstream (QA):** CP-5, CP-5A" not in text  # the stale header lines
    assert "DOWN (QA): CP-5, CP-5A" not in text


def test_cp2_instruction_splits_a_mixed_direction_and_gives_none_supported_a_row(tmp_path):
    text = instruction_text(tmp_path, "CP-2")
    assert (
        "A driver that cuts both ways is split into a Positive row and a Negative row, each "
        "with its own `Credit Implication` (canon: Mixed->split); `Mixed` is never a Direction."
        in text
    )
    assert "`Driver` `None supported`, `Evidence` naming what was reviewed" in text
    assert "- Direction: Positive / Negative / Mixed" not in text
    assert "**values**: Positive; Negative; Mixed" not in text


def test_cp1d_instruction_gives_an_empty_cp1_bridge_one_none_row_per_register(tmp_path):
    prepared, *_ = good_task(tmp_path, "CP-1D", "earnings_update")  # CP-1D's pathway
    text = (tmp_path / "out" / prepared.plan.instructions["CP-1D"].path).read_text()
    assert (
        "T1D.1\u2013T1D.4 then each carry one row stating that no add-back exists (`Add-Back ID` "
        "`NONE`" in text
    )
    assert "T1D.4 bridges reported EBITDA to itself, and Steps 5\u20137 still run." in text
    assert "present in T1D.1 (one `NONE` row when the bridge is empty); achievability" in text
    assert "present in T1D.1; achievability" not in text


def test_cp2g_instruction_says_the_assumption_register_carries_base_and_downside_rows(tmp_path):
    text = instruction_text(tmp_path, "CP-2G")
    assert (
        "In the assumption register (T2H.3) each row's `case` is `base`, `upside` or `downside` "
        "(any capitalisation, and the word may lead a longer label such as `Base case`), and the "
        "register carries rows for both `base` and `downside`." in text
    )
    assert "or `analyst_judgment`. Store exact source and locator" not in text


def test_cp2h_blocklist_no_longer_refuses_unknown(tmp_path):
    (line,) = blocklist_lines(instruction_text(tmp_path, "CP-2H"))
    assert "unknown" not in line
    assert line.endswith(
        "; n/a; tbd; not calculable from provided materials; not assessable; unavailable"
    )


def test_cp3_blocklists_no_longer_refuse_not_assessable(tmp_path):
    text = instruction_text(tmp_path, "CP-3")
    # CP-3's own list and the CP-3A and CP-3B copies, each a value line of the method text
    lines = [x for x in text.splitlines() if "[insufficient information]; insufficient" in x]
    assert len(lines) == 3
    for line in lines:
        assert "not assessable" not in line
        assert line.endswith(
            "; n/a; tbd; unknown; not calculable from provided materials; unavailable"
        )


CP1_DIR = ROOT / "docs/reuse/selected-methods/skills/cp-1-canonical-data-foundation"
CP1_FILES = (
    "SKILL.md",
    "references/CP-1_RUNBOOK.md",
    "references/REF_CP-1_STEPS.md",
    "references/CP-1_SCHEMA_REFERENCE.md",
    "references/CP-1_SYSTEM_REFERENCE.md",
)
# The byte-for-byte copies of caos-databricks vendor/deploy-v at dfff264 (the answer key for the
# `source_sha256` of every edited entry); the schema and system references stay unedited.
CP1_SOURCE_SHA256 = dict(
    zip(
        CP1_FILES,
        (
            "35b865705f9cb4a001c8a227767319bc3f34d274c3659164176ab2e70bf3a345",
            "7934e8c562832b8320243cbf08e84b16575a0d2e4974fd918bf094b300fcd4ad",
            "e9552f0d2b128cbe27ec58cdc2360e0e67c96a9f6ec21a140854f310de201bc1",
            "356e87cb37a5ed86c96b15a913f42b8aafee544cd70e4f8f2fde01ce58cc7b72",
            "7af64a9047ffa05e996dbb4cb1741b9a815744ecb7eb7bd3b134a4bccf9d2cd0",
        ),
        strict=True,
    )
)
CP1_SENT = CP1_FILES[:3]


def cp1_method() -> str:
    return "\n".join((CP1_DIR / name).read_text(encoding="utf-8") for name in CP1_SENT)


def test_cp1_runs_the_deploy_v_method_not_the_structured_runtime_stand_ins():
    """Owner, 2026-11-13: CP-1 is sent caos dfff264's skill, runbook and step file (edited), not
    the 26 KB of STEP_CONTRACTS written for the JSON runtime."""
    text = cpos_launch.method_text("CP-1")
    for heading in (
        "# CP-1 Canonical Data Foundation",
        "# CP-1 runbook",
        *(f"## REF_CP-1_{n}" for n in ("01_", "02_", "03_", "04_", "05_", "06_", "07_")),
        *(f"## REF_CP-1_{n}" for n in ("08_", "09_", "10_", "11_", "12_")),
        "## Anti-patterns",
        "## Discipline",
        "## Calculation status (8 values)",
        "## Evidence hierarchy",
        "## Null and derived-period rules",
        "## Event and liability discipline",
        "## Metrics",
    ):
        assert heading in text, heading
    for phrase in (
        "Every `amount` is a JSON number",
        "STEP_CONTRACTS",
        "source_context",
    ):
        assert phrase not in text, phrase
    assert [n for n, _ in cpos_launch.method_sections("CP-1")][: len(CP1_SENT) + 1] == [
        *(SKILLS + "cp-1-canonical-data-foundation/" + name for name in CP1_SENT),
        "prompts/CP-1.md",
    ]


def test_cp1_method_has_no_workbook_routing_script_or_front_matter_text():
    text = cp1_method()
    for phrase in (
        "REF_CP-1_13",
        "Model Workbook",
        "orkbook",
        "CP-MODEL",
        "T4.14",
        "T4.15",
        "T4.19",
        "table-id",
        "cp1.",
        "DEBT_TOTAL_EX_LEASES",
        ".xlsx",
        "Run CP-1",
        "recommended next command",
        "CREDIT_OS_V_MODULE_CATALOG",
        "prepare_invocation",
        "validate_handoff",
        "completeness_check",
        "confidence_score.py",
        "credit_metrics.py",
        "Automated QA validation",
        "qa_status",
        "Confidence Score",
        "Microsoft 365",
        "Feeds CP-1B",
        "Downstream Module",
        "CP-1B",
        "CP-2G",
        "CP-4A",
        "CP-5A",
        "cpdr.adoptions",
        "CP_DR_RESEARCH_BRIEF",
        "[SubjectKey]",
        "Audit Summary",
        "QA Validation",
        "Gaps & Conflicts",
        "Analytical appendix",
    ):
        assert phrase not in text, phrase
    # The null spelling the host's system prompt bars (method wrote `null`, `—`, empty cells).
    for phrase in ("write `null`", "Store **null**", "Store null", "explicit null", "null + gap"):
        assert phrase not in text, phrase
    # CP-OS, not the method, orders modules and writes the next-module section.
    assert "Run command" not in text and "Dependencies" not in text


def test_cp1_method_states_the_project_conventions_the_checks_hold():
    text = cp1_method()
    for phrase in (
        "`Not supplied: <reason>`",
        "`Not calculable: <reason>`",
        "never `null`, an empty cell or a dash",
        "no snake_case or capitalised underscore tokens, no register ids",
        'not the words "canonical" or "handoff"',
        "Each register below is a `###` heading inside `## Findings`; gaps go under `## Gaps`",
        "CP-1 is a data module: `### Bottom line` opens `## Findings`",
        "T4.7 is retired",
        "This method does not rename, merge or drop any of them",
    ):
        assert phrase in text, phrase
    for kept in (
        "`Chart data:` tables",
        "`Net debt data`",
        "`Post-balance-sheet adjustments`",
        "`### Financials and credit metrics`",
        "the Period table",
        "`### Confidence inputs`",
    ):
        assert kept in text, kept
    # Every editing-out of the method's wording leaves the sentence rules to the sentences only.
    assert "Debt principal to carrying value" not in text  # the launcher block names that table


def test_cp1_method_names_the_operand_tables_the_check_reads():
    text = cp1_method()
    for heading in (
        "### T4.4 Income statement",
        "### T4.5 Cash flow statement",
        "### T4.6 Balance sheet",
        "### T4.9 Calculation register",
    ):
        assert f"`{heading}`" in text or f"Output `{heading}`" in text, heading
    assert "The first column is headed `Line item`" in text
    assert "`Unit` (the currency code and `millions` or `thousands`" in text
    for row in (
        "`EBITDA (Reported)`",
        "`EBITDA (Adjusted)`",
        "`Net Cash from Operating Activities`",
        "`Net Cash from Investing Activities`",
        "`Net Cash from Financing Activities`",
        "`Net Cash Change`",
        "`Opening Cash`",
        "`Closing Cash`",
        "`Cash Interest Paid`",
        "`FX Effect on Cash`",
        "`Total Assets`",
        "`Total Liabilities`",
        "`Total Equity`",
        "`Total Debt`",
        "`Cash & Equivalents`",
        "`Temporary Equity`",
    ):
        assert row in text, row
    assert (
        "`Metric Name` | `Formula` | `Numerator Value` | `Numerator Source` | "
        "`Denominator Value` | `Denominator Source` | `Period` | `Currency` | `Unit` | "
        "`Calculated Value` | `Calculation Status` | `Evidence Quality Tier` | `Limitations`"
    ) in text
    for name in (
        "`Total debt / EBITDA`",
        "`Net debt / EBITDA`",
        "`EBITDA / cash interest`",
        "`Total debt / adjusted EBITDA`",
        "`Net debt / adjusted EBITDA`",
        "`Adjusted EBITDA / cash interest`",
    ):
        assert name in text, name
    assert "`Unit` is the money unit" in text and "`Unit` is `US$m`" not in text
    assert (
        "`Net Cash Change` excludes nothing: it is operating plus investing plus financing" in text
    )
    assert "plus the FX effect" in text
    # T4.7 stays retired: no table by that name is asked for.
    assert "### T4.7" not in text


def test_cp1_method_states_the_debt_and_ebitda_basis():
    text = cp1_method()
    for phrase in (
        "debt totals use carrying values",
        "Principal and commitment are kept separately and are not substitutes",
        "Lease liabilities the issuer presents on their own balance-sheet lines are not added",
        "A lease or other obligation the issuer carries inside its debt lines stays in",
        "Reported EBITDA is the primary denominator",
        "adjusted EBITDA beside it, labelled, when the issuer states it",
        "gross principal is never the leverage denominator",
        "The carrying-against-principal difference is always one row here",
    ):
        assert phrase.lower() in text.lower(), phrase
    # The method no longer prefers or treats adjusted EBITDA as the primary denominator.
    # Wording the source did contain (Canon Core debt basis, and its example with locators).
    assert "Canonical debt basis" not in text
    assert "Source: AR p.45" not in text
    assert "A lease liability is not in total debt" not in text


STEP13_RULES = (
    # (rule, phrase the sent text must hold)
    ("outflows negative", "Outflows are negative and inflows positive"),
    ("cash interest and tax are cash paid", "cash paid, not accrued expense"),
    ("lease and interest cash classification", "lease principal paid (financing activities"),
    ("debt instruments table", "### T4.18 Debt instruments"),
    ("carrying and principal separate", "carrying value and principal are separate columns"),
    ("no inference from the name", "never inferred from the instrument name"),
    ("not stated is not evidence of ranking", "it is not evidence of either"),
    ("bullet amortisation is 0", "0 for a bullet"),
    ("financing cost adjustment row", "`Financing cost adjustment` row"),
    ("instruments reconcile to Total Debt", "plus that row reconcile to `Total Debt`"),
    ("one row per add-back, issuer label", "one row per add-back with the issuer's own label"),
    ("realisation never inferred", "that is never inferred from the classification"),
    (
        "add-backs never merged, no plug",
        "Add-backs are never merged, and no plug or balancing line",
    ),
    ("bridge feeds the host table", "write no second bridge table"),
    ("reported quarter first", "a reported discrete quarter comes first"),
    ("Q3 from 9M less H1", "Q3 is 9M less H1 only when the quarters are absent"),
    ("Q4 from FY less 9M, labelled", "Q4 is FY less 9M only when no Q4 is reported"),
    ("reported year not replaced", "A reported fiscal year is never replaced by a sum of quarters"),
    ("balance-sheet LTM is the latest end", "last-twelve-months figure is the latest period end"),
    ("reconciliation list", "segment revenue to reported revenue, the EBITDA bridge"),
    ("difference never forced to zero", "it is never forced to zero"),
    (
        "segment corporate and eliminations",
        "Corporate and eliminations are one separate row per period",
    ),
    ("operating KPI series", "never join non-comparable series"),
    ("pro forma only when a source states it", "never construct one the source does not state"),
    ("pro forma out of period figures", "They stay out of period figures"),
    ("evidence tier labels", "2a unaudited with auditor review"),
    ("no independent recommendation", "No independent credit recommendation"),
)


def test_cp1_method_restates_step_13s_analytical_rules_without_its_tagged_tables():
    text = cp1_method()
    for rule, phrase in STEP13_RULES:
        assert phrase in text, rule


def test_cp1_example_sentences_carry_no_bracket_label_and_no_page_locator():
    """The host prose checks 3 and 4 refuse both in a sentence; the method names where they go."""
    text = cp1_method()
    for label in ("[Normalized]", "[Calculated]", "[Analyst Judgement]"):
        assert label not in text, label
    assert not re.search(r"\bpp?\.\s*\d|\bpages?\s+\d", text, re.IGNORECASE)
    assert "Page locators go in `Source` columns and Basis lines, never in a sentence" in text
    assert "never inside a sentence: reported (with its source)" in text


def test_the_step_file_gives_the_fixed_register_rows_the_money_unit_not_us_dollars():
    """Owner ruling C1: the six rows' `Unit` is the money unit (`GBPm` for a GBP issuer)."""
    text = (CP1_DIR / "references/REF_CP-1_STEPS.md").read_text()
    fixed = next(line for line in text.splitlines() if line.startswith("- Fixed `Metric Name`"))
    assert "`Unit` is the money unit" in fixed and "US$m" not in fixed
    for name in CP1_SENT:
        assert "US$m" not in (CP1_DIR / name).read_text(), name


# docs/rulings/2026-11-16-reporting-currency-from-sources.md: a facility in another currency counts
# at the amount the filings state for it in the reporting currency, else at the FX rate the source
# materials state for the reporting, recorded beside it; no rate is looked up, derived or invented.
# Owner ruling, 2026-11-26 ("By governing document"): T4.18 gains `Asset type` after `Type`; the
# value follows the governing document a source states, never the instrument's name.
T418_ASSET_TYPE_COLUMNS = "| `Type` | `Asset type` | `Carrying Value` |"
T418_ASSET_TYPE_RULES = (
    "Security, ranking, rate type and asset type are never inferred from the instrument name.",
    (
        "`Asset type` follows the governing document a source states: `loan` for a facility "
        "under a credit agreement (term loan, revolver, ABL), `bond` for a security under an "
        "indenture (notes, bonds), `other` for a securitisation, receivables facility, finance "
        "lease or other debt; `Not applicable` for the `Financing cost adjustment` row; "
        "`Not supplied: <reason>` when no source states the governing document."
    ),
)
T418_COLUMNS = "| `Currency` | `Reporting Currency Amount` | `FX Rate` | `Coupon or Margin` |"
T418_RULES = (
    (
        "`Currency` is the ISO 4217 code of the instrument's denomination (`EUR`); its amounts "
        "are as the filing prints them, the one exception to step 3's single currency."
    ),
    (
        "`Reporting Currency Amount` is its carrying value (its principal where carrying values "
        "are not disclosed) in the statements' currency and unit: the amount the issuer states "
        "for it in that currency, else its amount converted at the FX rate the source materials "
        "state for the reporting, with the rate in `FX Rate` and its locator in the row's "
        "`Source` cell beside the instrument's own source, else `Not supplied: <reason>` with a "
        "gap line."
    ),
    # The brief's "blank unless converted": CP-1 never writes an empty cell (its SKILL.md), and
    # T4.18 writes a term that does not apply as `Not applicable`. PR 46 review F4: the column
    # holds the rate only; its locator is in `Source`, which the library draws on Evidence.
    (
        "`FX Rate` holds the rate only (`0.875 GBP/EUR`) and is `Not applicable` unless the "
        "amount was converted."
    ),
    "Never look up, derive or invent a rate.",
    "The `Reporting Currency Amount` cells plus that row reconcile to `Total Debt` (step 7).",
)
CP1_STEP3_CURRENCY = (
    "The currency is the presentation currency the consolidated statements are printed in; a "
    "functional or other currency is recorded in T4.2; a figure is converted only at a rate the "
    "sources state."
)
CP2D_CURRENCY_RULE = (
    "11. Currency: every amount of T2E.2, T2E.3 and T2E.5 is in the currency of Financial "
    "foundation's (CP-1's) statements. A facility in another currency enters with its debt balance "
    "at CP-1's T4.18 `Reporting Currency Amount`; its undrawn, commitment, amortisation or "
    "maturity amount enters only where CP-1 states it in the statements' currency, else it is "
    "`Not supplied`, and a total that needs it is not calculable, with that reason, never a "
    "partial total. Never convert at a rate of your own."
)


def test_cp1_is_sent_each_instruments_reporting_currency_amount_and_never_invents_a_rate(tmp_path):
    text = _built_instruction(tmp_path, "CP-1", ("CP-1",))
    (t418,) = [line for line in text.splitlines() if "### T4.18 Debt instruments" in line]
    assert T418_COLUMNS in t418 and T418_ASSET_TYPE_COLUMNS in t418
    for rule in T418_RULES + T418_ASSET_TYPE_RULES:
        assert rule in t418, rule
    assert "Security, ranking and rate type are never inferred" not in t418
    assert "in the table's currency" not in t418 and "FX Rate and Source" not in text
    step3 = text.partition("## REF_CP-1_03_Normalization.md")[2].partition("## REF_CP-1_04")[0]
    assert CP1_STEP3_CURRENCY in step3


# PR 46 review F3 (same ruling): step 3 allows a conversion at a rate the sources state, so the
# check block no longer reads as refusing every figure in another currency.
OTHER_CURRENCY_SENTENCE = (
    "A figure in another currency is `Not supplied: reported in <unit>` unless converted at a rate "
    "the sources state, as step 3 allows."
)


def test_cp1_is_told_a_figure_in_another_currency_may_be_converted_at_a_stated_rate(tmp_path):
    text = _built_instruction(tmp_path, "CP-1", ("CP-1",))
    assert text.count(OTHER_CURRENCY_SENTENCE) == 1


def test_cp2d_is_sent_one_currency_rule_for_its_liquidity_tables(tmp_path):
    text = _built_instruction(tmp_path, "CP-2D", ("CP-1", "CP-2D"))
    assert text.count(CP2D_CURRENCY_RULE) == 1
    method = cpos_launch.method_text("CP-2D")
    assert method.count("Reporting Currency Amount") == 1


# PR 46 review F1 (same ruling): T4.18 prints a facility's amounts in its own currency, so CP-2G
# leaves a facility in another currency out of `facilities` and names each row as T4.18 does.
# Review M1 (round 2): the name is copied exactly, so the check can match it to its T4.18 row.
FOREIGN_FACILITY_RULE = (
    "Copy each `name` exactly as T4.18's `Instrument` prints it. Leave out a facility whose T4.18 "
    "`Currency` is not the block's `currency`: its debt stays in base debt at your "
    "`interest_rate` driver."
)


def test_cp2g_is_told_to_leave_out_a_facility_in_another_currency(tmp_path):
    text = _built_instruction(tmp_path, "CP-2G", ("CP-1", "CP-2G"))
    assert text.count(FOREIGN_FACILITY_RULE) == 1
    assert FOREIGN_FACILITY_RULE in cpos_launch.FORECAST_BLOCK


# The same ruling: a model may copy a USD-only example onto a non-USD issuer's figures, so every
# example shown with USD shows another currency beside it, and no text says USD is the default.
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_SHOWS_USD = re.compile(r"USD|US\$|\$\s?\d")
_PROSE_USD = re.compile(r"(?<![A-Za-z])(?:USD|US\$|\$)\s?\d")
_PROSE_OTHER = re.compile(r"(?<![A-Za-z])([A-Z]{3})\s?\d|[\u20ac\u00a3\u00a5]\s?\d")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n")


def _names_another_currency(span):
    from deploy_workflow.prose_checks import ISO_4217

    codes = set(re.findall(r"(?<![A-Za-z])[A-Z]{3}(?![A-Z])", span))
    return bool(codes & (ISO_4217 - {"USD"})) or re.search("[\u20ac\u00a3\u00a5]", span) is not None


def usd_only_examples(text):
    """Each sentence (or line) whose examples show USD and no other currency: in code spans, or
    in prose as a USD amount; and each sentence that makes USD the default."""
    from deploy_workflow.prose_checks import ISO_4217

    found = [m[0] for m in re.finditer(r"[^.\n]*\bUSD by default\b[^.\n]*", text)]
    for sentence in _SENTENCE_END.split(text):
        spans = _CODE_SPAN.findall(sentence)
        prose = _CODE_SPAN.sub(" ", sentence)
        usd = any(_SHOWS_USD.search(s) for s in spans) or _PROSE_USD.search(prose)
        other = any(_names_another_currency(s) for s in spans) or any(
            m[1] in ISO_4217 - {"USD"} or not m[1] for m in _PROSE_OTHER.finditer(prose)
        )
        if usd and not other:
            found.append(sentence)
    return found


def test_the_usd_only_example_finder_finds_what_it_should():
    assert usd_only_examples("Write it as `USD 1,250m`. Fine.") == ["Write it as `USD 1,250m`."]
    for flagged in (
        "Header (`EBITDA (USD m)`).",
        "Say `$3.2bn`.",
        "In the currency (USD by default) millions.",
        "No rounding (USD 6,261 million, not USD 6.3 billion).",
        "Permits up to $200m.",
        "Write `USD 1,250m`; ALL of it.",
    ):
        assert usd_only_examples(flagged) != [], flagged
    for fine in (
        "Write `USD 1,250m` or `GBP 1,250m`.",
        "The money unit is `US$m` for USD, else the code and `m` (`GBPm`).",
        "Either `$3.2bn` or `\u20ac3.2bn`.",
        "A EUR quote against a USD one.",
        "Its unit is `CHFk`.",
        "Up to A$200m.",
        "No rounding (USD 6,261 million or GBP 6,261 million, never 6.3 billion).",
    ):
        assert usd_only_examples(fine) == [], fine


# Known and kept: CP-4's worked example, "Illustrative Only — Do Not Use as Issuer Data", quotes a
# covenant provision, whose amount is in the document's own currency (byte-identical caos files,
# REF_CP-4_STEPS.md and CP-4_RUNBOOK.md; not edited here).
CP4_QUOTED_PROVISION = "Summary: Permits up to the greater of $200m and 100% of LTM Consolidated"


def test_no_text_sent_to_a_model_gives_usd_as_its_only_example(tmp_path):
    from deploy_workflow import prose_checks
    from deploy_workflow.owners import cpos_launch_prompts

    _, texts = all_instructions(tmp_path, modules=tuple(m for m in METHODS if m != "CP-8"))
    sent = {f"instructions {m}": text for m, text in texts.items()}
    sent |= {f"method {m}": cpos_launch.method_text(m) for m in METHODS}
    # Blocks a pathway sends only in some runs (the forecast and period-table blocks).
    sent |= {
        name: value
        for name, value in vars(cpos_launch_prompts).items()
        if name.isupper() and isinstance(value, str)
    }
    sent |= {f"script note {m}": note for m, note in method_scripts.NOTES.items()}
    # Text a repair round sends back.
    sent |= {f"figure advice {k}": v for k, v in prose_checks.FIGURE_ADVICE.items()}
    sent["CP-1 unit example"] = cp1_check.UNIT_EXAMPLE
    found = {name: usd_only_examples(text) for name, text in sent.items()}
    quoted = {name for name, f in found.items() if f and set(f) == {CP4_QUOTED_PROVISION}}
    assert quoted == {"instructions CP-4", "method CP-4"}, "the known quote moved or went"
    # Known and kept: the Risk Rubric's Scale row is the owner's own text, sent byte for byte
    # (ruling R9, 2026-11-25), with its EBITDA thresholds in dollars. The sentence after the table
    # has them converted into the issuer's reporting currency (owner, 2026-11-25: "must be in any
    # currency reported by the issuer"), and that sentence is not flagged: only the row is.
    assert found.pop("instructions CP-2") == [RUBRIC_SCALE_ROW]
    assert {name: f for name, f in found.items() if f and name not in quoted} == {}


def test_cp1_method_files_are_archived_with_hashes_and_named_edits():
    manifest = json.loads((ROOT / "docs/reuse/selected-methods/manifest.json").read_text())
    entries = {e["archive_path"]: e for e in manifest["files"]}
    for name in CP1_FILES:
        entry = entries[f"docs/reuse/selected-methods/skills/cp-1-canonical-data-foundation/{name}"]
        data = (CP1_DIR / name).read_bytes()
        assert entry["sha256"] == hashlib.sha256(data).hexdigest(), name
        if name in CP1_SENT:
            assert entry["edited_copy_of"].endswith(
                "caos-databricks/vendor/deploy-v/skills/cp-1-canonical-data-foundation/" + name
            ), name
            assert entry["exact_copy_found_at"] is None
            assert entry["source_sha256"] == CP1_SOURCE_SHA256[name], name
            assert entry["source_sha256"] != entry["sha256"], name
            edit = entry["edit"]
            assert "dfff264" in edit and "source_sha256" in edit, name
        else:  # archived, not sent: byte-for-byte
            assert entry["sha256"] == CP1_SOURCE_SHA256[name], name
            assert entry["exact_copy_found_at"].endswith(name), name
            assert "edited_copy_of" not in entry
    edits = " ".join(entries[f"{CP1_DIR.relative_to(ROOT)}/{n}"]["edit"] for n in CP1_SENT)
    for named in (
        "(a) workbook",
        "(b) routing",
        "(c) runbook",
        "(d) project conventions",
        "(e) operand tables",
        "(f) debt basis and EBITDA",
        "(g) step 13's analytical rules restated without its tagged tables",
        "expense-block reconciliation",
        "compare to the precision",
        "a balance sheet is an instant",
        "never replace a directly reported period",
        "prohibited conclusion, reader question and decision drivers",
        "FFO/Debt trajectory",
        "WC inclusion",
        "Asset-type edit (owner, 2026-11-26",
    ):
        assert named in edits, named


def test_cp1_sent_method_fits_the_size_the_pathway_budgets_leave():
    """The answer key: the sent skill files total at most 33,000 characters, so the launcher
    block that follows (about 3,500) and the score section (2,172) keep every pathway inside its
    ceiling (the pathway budget test itself is the size-budget test above)."""
    assert len(cp1_method()) <= 33_000


def test_cp1b_runs_the_deploy_v_method_not_the_structured_runtime_step():
    """Live runs 2026-11-09 and 2026-11-10: CP-1B blocked both times for want of a `read_inputs`
    view with `pairs`, which only the older structured runtime gives."""
    text = cpos_launch.method_text("CP-1B")
    assert "read_inputs" not in text and "earnings_delta.md" not in text
    assert "# CP-1B Earnings Delta" in text


def test_skill_modules_carry_the_confidence_score_rules_their_script_would_apply():
    section = "docs/reuse/selected-methods/CANON_SHARED.md § CP_CONFIDENCE_SCORE.md"
    for module in SKILL_MODULES:
        names = [name for name, _ in cpos_launch.method_sections(module)]
        assert names.count(section) == 1, module
        body = dict(cpos_launch.method_sections(module))[section]
        assert body.startswith("## CP_CONFIDENCE_SCORE.md\n")
        assert "score = clamp( (0.6 * E + 0.4 * C) * S - P , 0 , 100 )" in body
        assert "CP_LIMITATION_TAXONOMY" not in body  # the next canon section is not swept in
    assert [name for name, _ in cpos_launch.method_sections("CP-L10")][1:] == [
        *READER_LAYER_SECTIONS,
        CANON_APPENDIX_SECTION,
    ]


def test_the_method_archive_lists_every_sent_file_with_its_hash():
    manifest = json.loads((ROOT / "docs/reuse/selected-methods/manifest.json").read_text())
    listed = {entry["archive_path"]: entry["sha256"] for entry in manifest["files"]}
    for files in METHODS.values():
        for name in files:
            path = name.split(" § ")[0]
            if path.startswith("docs/reuse/selected-methods/"):
                assert listed.get(path) == hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), (
                    path
                )


def all_instructions(tmp_path, pathway="distressed_restructuring", modules=None, peer_source=None):
    context = context_file(tmp_path, pathway)
    if peer_source is not None:
        data = json.loads(context.read_text())
        data["valuation"].update(peer_source=peer_source, peers=[])
        context.write_text(json.dumps(data))
    # A custom run is priced from GPT runs on Copilot and launches at its computed cap (PR 7a T2).
    custom = pathway == "custom"
    prepared = prepare(
        context,
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="copilot-sol-medium" if custom else "sol-medium",
        cap=None if custom else LAUNCH_CAP.get(pathway, "15"),
        modules=modules,
    )
    return prepared, {
        m: (tmp_path / "out" / spec.path).read_text()
        for m, spec in prepared.plan.instructions.items()
    }


def test_every_module_is_told_what_stands_for_acceptance_scripts_and_questions(tmp_path):
    """Retained run cpos-tdg-sol-medium-all-001 and the 2026-11-10 inbox run: CP-1D, CP-3 and CP-5
    blocked only because no acceptance receipt or helper-script output exists in this transport.
    Only CP-2G was told that is not a reason to block."""
    # CP-8 is planned by CP-OS when an earlier run exists, never selected (tests/test_changes.py).
    _, texts = all_instructions(tmp_path, modules=tuple(m for m in METHODS if m != "CP-8"))
    assert set(texts) == set(METHODS) - {"CP-8"}
    for module, text in texts.items():
        head = text.partition(cpos_launch.METHOD_MARK)[0]
        for phrase in (
            "That check is the acceptance, validation and lineage the method asks",
            "do not block for want of an acceptance receipt",
            "`prepare_invocation.py`",
            "`validate_handoff.py`",
            "`completeness_check.py`",
            "do each check or calculation yourself",
            "Nobody can answer a question during this run",
            "then the method's declared safe default",
            "block only the decision the method ties to it",
            "is not in the method block below is unavailable",
            "Missing evidence still blocks exactly what the method says it blocks",
        ):
            assert phrase in head, (module, phrase)


# sha256 of method_text(module) at commit 1b41e65, before decisions 7, 9 and 11 changed the shared
# text (computed by calling method_text on that commit). The library marks a run "Earlier
# methods" when the text after METHOD_MARK differs, so the shared-text change must leave every
# one of these as it was. CP-8 alone changed on main after that commit (36a4c52, 184bfbb, 1e46c49:
# src/deploy_vii/methods/cp8.md, the withheld-difference rules); its pin is the merged text.
# CP-1D, CP-2, CP-2G, CP-2H, CP-3, CP-5 and CP-6 changed on 2026-11-13 (Deploy V methods plan,
# Task 5B): each takes one small named correction, so runs made before it are correctly marked
# "Earlier methods" for these seven modules.
# CP-2D, CP-4 and CP-4C changed on 2026-11-13 (Deploy V methods plan, Task 5A): they now send the
# caos-databricks versions with named edits, so runs made before it are correctly marked "Earlier
# methods" for these three modules.
# CP-4C changed again on 2026-11-13 (minors batch, named edit E4): the two phrases that pointed at
# the removed profile distinction (`In FULL_CREDIT_32, ` and ` in both profiles`) are cut.
# CP-3C changed on 2026-11-13 (Deploy V methods plan, Task 2): it now sends Deploy V's skill, so
# runs made before it are correctly marked "Earlier methods" for CP-3C.
# CP-0 changed on 2026-11-13 (Deploy V methods plan, Task 3): it now sends Deploy V's skill, so
# runs made before it are correctly marked "Earlier methods" for CP-0.
# CP-DR changed on 2026-11-13 (Deploy V methods plan, Task 4): it now sends the cp-os version 2.0
# skill with two named edits and no longer sends cpdr.md, so runs made before it are correctly
# marked "Earlier methods" for CP-DR.
# CP-1A and CP-2 changed on 2026-11-13 (owner: "Build rec. 1, then run"): they now send Deploy V's
# skills, so runs made before it are correctly marked "Earlier methods" for these two modules.
# Every prose module changed on 2026-11-13 (Deploy V methods plan, Task 6): the canon's Analytical
# appendix section is now sent after the reader-layer sections. The data modules (CP-0, CP-1,
# CP-1C, CP-PARSE) are unchanged.
# CP-6 changed again on 2026-11-13 (Task 5B fix round 1): its four stale `Downstream (QA)` header
# lines now say CP-5 is its upstream QA gate (caos wording).
# CP-2A changed again on 2026-11-13 (Deploy V methods plan, Task 6): it now sends the CP-OS-only
# copy of the short stress text (tables T2DS.n, two stale statements removed) instead of cp2a.md.
# CP-2A pin changed again on 2026-11-13 (final fix wave): the copy's line-1 comment now says it is
# the CP-OS copy of cp2a.md; nothing else in the file changed.
# CP-8 pin recomputed on 2026-11-13 (merge of origin/main into claude/deploy-v-methods): it is the
# merge of main's CP-8 method change (cp8.md redesign) with this branch's appendix section. Every
# other pin is this branch's value; main changed no other method text.
# CP-1 changed on 2026-11-13 (CP-1 moves to the Deploy V method): it now sends the edited caos
# dfff264 skill, runbook and step file, not the STEP_CONTRACTS sections, so runs made before it are
# correctly marked "Earlier methods" for CP-1. The score section follows, as for every skill module.
# Fix round 1 of that change (the acceptance check's rulings R2, R5, R9) edited the step file again.
# Owner ruling C1 (own-currency money tables) edited it once more: the six fixed register rows'
# `Unit` is the money unit, not `US$m`.
# CP-DR pin recomputed on 2026-11-13 for named edit 2c (the lookup paragraph; t5-cpdr-lookup)
# and again after the base merge that added the register-scope section.
# Ten pins recomputed on 2026-11-13 and again the same day for the canon-rule clause, CP-5's and
# CP-6's two kept ids, CP-2E's kept ESG tables and the routing-ids sentence in every section
# (T4, ruling 2026-11-13-appendix-and-routing-scope.md): CP-0, CP-1A, CP-DR, CP-2, CP-2A, CP-2E,
# CP-2G, CP-3, CP-5 and CP-6 now end their method block with their
# section of CPOS_REGISTER_SCOPE.md; the added text is that section and nothing else.
# CP-6 pin recomputed on 2026-11-15 (owner: "module cp-6A within cp-6 should be fully functional"):
# its scope section no longer names T6E.4, T6E.6, T6E.7 and T6E.11, so runs made before it are
# correctly marked "Earlier methods" for CP-6; nothing else in its method block changed.
# CP-2E pin recomputed on 2026-11-15 (owner: "restore the cut tables"): its scope section no longer
# names T2F.4 and T2F.5, the inputs of its method script check (ruling
# 2026-11-15-method-script-checks.md), so runs made before it are marked "Earlier methods" for it.
# CP-3 pin recomputed on 2026-11-15 (owner: "restore the CP-3 portfolio-fit tables"): its scope
# section no longer names T3C.1 to T3C.3 and T3C.5 to T3C.9 (same ruling).
# CP-1, CP-2A, CP-2D and CP-8 pins recomputed on 2026-11-16 (owner: "the sources materials will
# contain a selected FX rate for the reporting. and that can be used to calculate it"; ruling
# docs/rulings/2026-11-16-reporting-currency-from-sources.md): CP-1's step file gains T4.18's
# `Reporting Currency Amount` and `FX Rate` and step 3's currency sentence, CP-2D's
# SKILL Canon Core rule 11, and CP-2A's stress copy and CP-8's method lose their USD-only
# examples and default, so runs made before it are marked "Earlier methods" for these four.
# CP-1 and CP-2D recomputed again the same day (PR 46 review F2 and F4): CP-2D's rule 11 lets a
# foreign facility's undrawn, commitment, amortisation or maturity amount in only where CP-1
# states it in the statements' currency, and T4.18's `FX Rate and Source` is `FX Rate`.
# CP-1 recomputed once more the same day (PR 46 review M1): T4.18's `Currency` is the ISO 4217
# code of the instrument's denomination.
# 2026-11-25 (owner: "apply recommendations", then "add now apply to all modules";
# docs/sweeps/2026-11-25-instruction-length/REPORT.md): every module's block is sent without its
# repeats (`TRIMMED_METHODS`). The method files are byte-identical; the blocks of every module
# but CP-8 and CP-L10 are not, so the library marks those modules in every earlier run as
# answered under an earlier method. The values before are in this file's history at 941ff81.
# CP-1 and CP-1D pins recomputed on 2026-11-26: CP-1 gains the `Asset type` column and its rule
# (`loan`, `bond`, `other`, `Not supplied`) under the owner ruling "By governing document"; CP-1D
# now copies CP-1's Add-Back IDs into T1D.1 and T1D.2 and explains the legacy no-ID case. Runs made
# before those instructions are listed as answered under earlier methods for the affected module.
# The CP-1D rule now also distinguishes unknown all-gap bridge keys from known zero add-backs,
# retains literal embedded Markdown characters, and lets blocked outputs stop before registers.
# CP-1's prior hash was 8b5519c469b08ccee808f4f025db5bc3320a83382e303bd9afff3047b715d34a.
# S5 (QA root cause): scope restoration and sent heading, legal source and input corrections.
# S5 (QA root cause): repin the sent reader headings and screening boundaries.
# 2026-12-15 (number style wording): CP-4C (skill example E5) and CP-8 (cp8.md money style)
# repinned; runs before this are marked as answered under an earlier method for those two
# modules. Prior: CP-4C d4112193…, CP-8 e7e94745….
METHOD_TEXT_SHA256_AT_1B41E65 = {
    "CP-0": "43c6ebde43d34b524f4db46aa08f2b9c14bab5ae77a0a565fd264a808c73030a",
    "CP-1": "9f5aea9f9459063d9628f814fecbbde50ca7e8755a5c224c5609f42047c1b4ef",
    "CP-1A": "7fb21812f7229b380dd18cbfa31dbc4d4ffae45bcc160f3e8cafd50ceec5f1d6",
    "CP-1B": "eed7cacc00edf0a3b56ca19c9745ad4d8f14e22ef37cc0e4b556a21fcf4b7369",
    "CP-1C": "3950adb023d4224920042d813907c84f7d435e6699ba4e421d9990cb1fea2cb5",
    "CP-1D": "87b896a307a290af7b370f52e26ad73aebe68124246a7fcc097c3389a4c9179e",
    "CP-2": "697c13156b44101daa26d01afac74cfb19b23416434703132c878ce66d22b4c4",
    "CP-2A": "f171d550b5be3b66a23eabd0c2e68b3762e99e2fd6bbddcafeebe0ae97023c64",
    "CP-2D": "f06906777b66517386f1f5ac9a175dca7464436f2143bee9cd826e1ced4c9239",
    "CP-2E": "121f430b2f1c6d9b9f9bb5300ef288a8e33f7129b76bc7c34106581d9bebc844",
    "CP-2G": "0aad0f37a09764a8f66f98a4997b253c1ba132ed05407179771379a6f6be8185",
    "CP-2H": "e3a3aee1470a333244340965c3c0e43234323487035bcb4fad0f0dea27c20225",
    "CP-3": "565b66de8ce6293b48c7d946c36cd97bf9ce805e58f37dd3762684bd8c71fdbd",
    "CP-3C": "ca108970f167c5d8e60b5c0022dd20ee959c7170b393baa930fc6128ed0dd4d8",
    # S5 (D874): the market comparison and T3E.7 cite CP-2H when supplied.
    "CP-3D": "af2febf6d3438d61e2bd6193c1255d068fd634137b3349704bf63f4c7d8ac7f5",
    "CP-4": "f70de651dc63ebd425f686d3289b5312a6f2876a8272b7e6b80b1148fcb77008",
    "CP-4C": "d2d08d316bd8e1dbd0eb855a3acdac1e371810868a8ba7c2ab4de5816aeeb4e0",
    # CP-5 recomputed after the Automated QA validation match was narrowed (review, 2026-11-25)
    # Twelve pins recomputed on 2026-11-28 (OD-01): CP-1A, CP-DR, CP-2A, CP-2E, CP-3, CP-5, CP-6,
    # and the five zero-cut modules CP-2H, CP-3C, CP-3D, CP-4, CP-4C.
    "CP-5": "0e4258a5a487be067a61fac2dde5d507b43a92ca84cd49060ef84c3b46cb59ee",
    "CP-6": "56d08f7482ccb84b2a35fadf8923a3dc889e0c0f69bd8ec4f98893283ff8857b",
    "CP-8": "2da50d4d2861361c4d07382ddff57ba6c42ab5e1b3c32357ede90101cd260a32",
    "CP-DR": "b3066b507d05d773cdcee86d3e423b4640b0c3a99ec7abc5a5b222109476bf26",
    "CP-NEWS": "d2e1d45df50b5a9fc0632c0c89e715585ba52e8e823bdd91838e8d5274cde95a",
    "CP-L10": "db3c4a085cd58e0ebe9b4f4293a1d6b10c9aec621d4727f67c55046a5c9b4a18",
}


def test_the_method_block_is_pinned_so_a_past_run_is_marked_earlier_methods_only_on_purpose():
    now = {m: hashlib.sha256(cpos_launch.method_text(m).encode()).hexdigest() for m in METHODS}
    assert now == METHOD_TEXT_SHA256_AT_1B41E65


def react_module_names():
    source = (ROOT / "web/src/pages/connected/api.ts").read_text(encoding="utf-8")
    block = source.partition("const MODULE_NAMES: Readonly<Record<string, string>> = {")[2]
    block = block.partition("\n};")[0]
    return dict(re.findall(r'"(CP-[0-9A-Z]+)":\s*"([^"]+)"', block))


def test_module_names_equal_the_display_names_the_react_app_shows():
    names = react_module_names()
    assert {code: names[code] for code in cpos_launch.MODULE_NAMES} == cpos_launch.MODULE_NAMES
    assert len(cpos_launch.MODULE_NAMES) >= 20


def test_every_module_is_told_the_reader_vocabulary_names_sources_and_chart_notes(tmp_path):
    """Owner decisions 7, 8, 9 and 11 of 2026-11-12: shared text before the method."""
    _, texts = all_instructions(tmp_path, modules=tuple(m for m in METHODS if m != "CP-8"))
    for module, text in texts.items():
        head = text.partition(cpos_launch.METHOD_MARK)[0]
        assert "record each as not run" not in head, module
        for phrase in (
            "Never mention the scripts, the tooling or anything that could not be run",
            "Do not state a confidence score, a confidence band or a QA status",
            (
                "this overrides the method's `qa_status`, confidence score and band fields, its "
                "Audit Summary score and its helper-script steps, so leave those fields and "
                "steps out"
            ),
            (
                "say in the Limitations passage or under `## Gaps`, in plain words, what could "
                "not be established and why it matters, without naming the file, script or "
                "module code"
            ),
            "a register written as bullets or prose follows the sentence rules",
            "Basis lines and the chart, map, event and forecast input sections",
            'write "not established" in plain words instead of the tag',
            "In every sentence under `## Findings`, `## Calculations` and `## Gaps`",
            (
                '"handoff", "this transport", "the pack", "fact pack", "source pack", '
                '"canonical", "re-anchor", "helper script", "upstream module"'
            ),
            "snake_case",
            "Refer to another module only by its plain name from this list",
            "Financial foundation; Earnings changes; Short credit snapshot",
            "`Source | Document | Document date | sha256 | Use`",
            "exact file name as supplied",
            "not stated",
            "Do not list the run settings",
            "at most 45 words",
            "at most 180 words",
        ):
            assert phrase in head, (module, phrase)
        assert "with its exact name and sha256" not in head, module
        assert ("one sentence stating the main qualification" in head) == (
            "### Chart data:"
            in text.partition(cpos_launch.METHOD_MARK)[0].partition(
                "Report selectors, each exactly once"
            )[2]
        ), module
        assert ("at most 60 characters" in head) == (
            "### Map:" in head.partition("Report selectors, each exactly once")[2]
        ), module
    chart = [m for m, t in texts.items() if "one sentence stating the main qualification" in t]
    assert {"CP-1", "CP-2D"} <= set(chart) and any(
        "at most 60 characters" in t for t in texts.values()
    )
    assert all('"No qualification."' in texts[m] for m in chart)


def test_modules_run_after_the_handoffs_their_methods_consume(tmp_path):
    """Retained run cpos-tdg-sol-medium-all-001: CP-2E and CP-2A ran before CP-2, and CP-2A blocked
    with "Required fundamental handoff CP-2 is Not supplied"."""
    prepared, _ = all_instructions(tmp_path, modules=tuple(m for m in METHODS if m != "CP-8"))
    order = list(prepared.plan.instructions)
    for consumer, producers in {
        "CP-2A": ("CP-2", "CP-1B"),  # cp-2a SKILL.md: "Upstream: CP-1, CP-1B, CP-2"
        "CP-2E": ("CP-2", "CP-1", "CP-1A"),  # cp-2e SKILL.md: "Upstream: CP-1, CP-1A, CP-2"
        "CP-1C": ("CP-DR",),  # cpdr.md: CP-1C reads the peer pack
        "CP-2": ("CP-DR",),  # cpdr.md: CP-2 is a named receiver
        "CP-2G": ("CP-2A",),
    }.items():
        for producer in producers:
            assert order.index(producer) < order.index(consumer), (producer, consumer, order)


def test_cp2a_is_told_which_method_governs_the_stress_sizes(tmp_path):
    """The two CP-2A methods sent disagree: cp2a.md has the analyst choose the shock sizes as
    labelled assumptions, the SKILL forbids an "unsupported stress magnitude". Run
    tdg-forecast-005: CP-2A gave no shock, so no stress case was computed."""
    _, texts = all_instructions(tmp_path, modules=("CP-0", "CP-1", "CP-2A", "CP-2G"))
    head = texts["CP-2A"].partition(cpos_launch.METHOD_MARK)[0]
    assert "`CP-2A_STRESS_DESIGN_CPOS.md` governs" in head
    assert "cp2a.md" not in head
    assert "labelled analyst assumptions" in head and "anchored to a stated figure" in head
    assert "an EBITDA decline and a cash-interest rate increase" in head
    assert "at most four decimal places" in head
    assert "Stress design" not in texts["CP-2G"].partition(cpos_launch.METHOD_MARK)[0]


def test_cp1_is_asked_for_the_period_table_whenever_a_forecast_is_wanted(tmp_path):
    # A forecast is wanted with CP-2G, or with CP-MODEL (the layer-1 path, no CP-2G).
    for modules in (("CP-0", "CP-1", "CP-2A", "CP-2G"), ("CP-0", "CP-1", "CP-2A", "CP-MODEL")):
        folder = tmp_path / "-".join(modules)
        folder.mkdir()
        _, texts = all_instructions(folder, modules=modules)
        head = texts["CP-1"].partition(cpos_launch.METHOD_MARK)[0]
        for words in (
            "`| Period | Start | End |`",
            "YYYY-MM-DD",
            "exactly as you print it",
            "`9M 2025`",
            "add no figure",
        ):
            assert words in head
        assert all(
            "| Period | Start | End |" not in text for name, text in texts.items() if name != "CP-1"
        )


def test_cp1_is_asked_for_the_period_table_in_one_sentence_when_no_forecast_is_wanted(tmp_path):
    # R11: the acceptance check needs the table on every run; without a forecast the short
    # sentence asks for it, and no other module is asked.
    _, texts = all_instructions(tmp_path, modules=("CP-0", "CP-1", "CP-2A"))
    head = texts["CP-1"].partition(cpos_launch.METHOD_MARK)[0]
    assert cpos_launch.PERIOD_REQUIRED_BLOCK in head
    assert cpos_launch.PERIOD_TABLE_BLOCK not in head
    assert head.count("| Period | Start | End |") == 1
    assert all("| Period | Start | End |" not in t for n, t in texts.items() if n != "CP-1")


def test_cp1_is_told_to_print_the_period_table_once_when_a_forecast_is_wanted(tmp_path):
    _, texts = all_instructions(tmp_path, modules=("CP-0", "CP-1", "CP-2A", "CP-2G"))
    head = texts["CP-1"].partition(cpos_launch.METHOD_MARK)[0]
    assert cpos_launch.PERIOD_TABLE_BLOCK in head
    assert cpos_launch.PERIOD_REQUIRED_BLOCK not in head
    assert head.count("| Period | Start | End |") == 1


def test_the_presets_are_the_owners_answer_key():
    from deploy_vii.contracts import PATHWAY_MODULES as PRESETS

    assert {p: set(m) for p, m in PRESETS.items()} == {
        p: set(key.split()) for p, key in PRESET_ANSWER_KEY.items()
    }
    assert all(len(m) == len(set(m)) for m in PRESETS.values())


@pytest.mark.parametrize("pathway", sorted(PATHWAY_MODULES))
@pytest.mark.parametrize("peer_source", ["cp_dr_public", "user_list", "user_comps", "none"])
def test_cpdr_and_cp2e_are_in_every_pathway_and_run_in_order(tmp_path, pathway, peer_source):
    """Owner, 2026-11-11: "cp-dr should be on every run or cp-1c wont work. so should cp-2e."
    The peer source no longer adds or drops CP-DR; the preset carries it. Owner, 2026-11-25:
    "lite runs cp-dr too"; the lite credit assessment alone has no CP-2E (owner, 2026-11-13)."""
    prepared, _ = all_instructions(tmp_path, pathway, peer_source=peer_source)
    order = list(prepared.plan.instructions)
    assert order == list(PATHWAY_MODULES[pathway])
    assert "CP-DR" in order
    # Owner, 2026-11-25 (R12): the credit screening has CP-DR and no CP-2E, as the lite one.
    assert ("CP-2E" in order) is (pathway not in ("lite_credit_assessment", "credit_screening"))
    assert "CP-DR" in prepared.plan.run.requested_modules
    if "CP-1C" in order:
        assert order.index("CP-DR") < order.index("CP-1C")
    if "CP-2" in order and "CP-2E" in order:
        assert order.index("CP-2E") > order.index("CP-2")
    if "CP-2G" in order:
        assert order.index("CP-2A") < order.index("CP-2G")


@pytest.mark.parametrize("pathway", ["lite_credit_assessment", "credit_snapshot"])
@pytest.mark.parametrize("peer_source", ["cp_dr_public", "user_comps", "none"])
def test_cp1c_in_lite_and_full_reads_the_peer_pack_and_comparables_are_optional(
    tmp_path, pathway, peer_source
):
    """Owner, 2026-11-25: every layer 1 module in Lite and Full, and "lite runs cp-dr too, user
    only provides comps if they want to at launcher". With the run start page's default peer
    source CP-DR is asked for the peer pack and CP-1C reads it, as in Deep; any other peer source
    launches the same modules and asks for no pack."""
    prepared, texts = all_instructions(tmp_path, pathway, peer_source=peer_source)
    assert prepared.ordered == PATHWAY_MODULES[pathway]
    research = texts["CP-DR"].partition(cpos_launch.METHOD_MARK)[0]
    benchmark = texts["CP-1C"].partition(cpos_launch.METHOD_MARK)[0]
    asked = peer_source == "cp_dr_public"
    assert ("this run requests the peer pack" in research) is asked
    assert ("the peer set and its figures from the CP-DR handoff's TDR.4" in benchmark) is asked
    gaps = [i["id"] for i in prepared.expectations if i["id"].startswith("CP-1C:")]
    # The offline forecast names a run with no peer set.
    assert ("CP-1C:cp1c-no-peer-source" in gaps) is (peer_source == "none")


def test_explicit_modules_are_run_as_given(tmp_path):
    prepared, _ = all_instructions(
        tmp_path, "relative_value", modules=("CP-0", "CP-1", "CP-1A", "CP-2", "CP-1C")
    )
    assert "CP-DR" not in prepared.plan.instructions


def test_approved_preset_modules_keep_preset_classification(tmp_path, capsys):
    modules = (
        "CP-0",
        "CP-1",
        "CP-1A",
        "CP-1B",
        "CP-DR",
        "CP-NEWS",
        "CP-2E",
        "CP-1D",
        "CP-5",
        "CP-MODEL",
    )
    assert (
        main(
            launch(
                tmp_path,
                "--approved-preset-modules",
                *modules,
                pathway="earnings_update",
            )
        )
        == 0
    )
    plan = json.loads((tmp_path / "out" / "workflow.json").read_text())
    assert plan["selection"] == "preset"
    assert plan["preset_requested_modules"] == [m for m in modules if m != "CP-MODEL"]
    assert "CP-NEWS" in plan["run"]["requested_modules"]
    assert "CP-MODEL" not in plan["run"]["requested_modules"]
    assert capsys.readouterr().out


@pytest.mark.parametrize(
    ("peer_source", "modules", "asked"),
    [
        ("cp_dr_public", ("CP-0", "CP-1", "CP-1A", "CP-2", "CP-DR", "CP-1C"), True),
        ("cp_dr_public", ("CP-0", "CP-1", "CP-1A", "CP-2", "CP-DR"), False),
        ("none", ("CP-0", "CP-1", "CP-1A", "CP-2", "CP-DR", "CP-1C"), False),
    ],
)
def test_cpdr_is_asked_for_the_peer_pack_cp1c_reads_by_default(
    tmp_path, peer_source, modules, asked
):
    """Owner, 2026-11-10: "Cp-1c is supposed to get that information from cp-dr by default"."""
    _, texts = all_instructions(tmp_path, "relative_value", modules, peer_source)
    research = texts["CP-DR"].partition(cpos_launch.METHOD_MARK)[0]
    assert ("this run requests the peer pack" in research) is asked
    if asked:
        for phrase in ("TDR.4", "TDR.5", "TDR.6", "`revenue`, `ebitda`, `debt`, `interest`, `ffo`"):
            assert phrase in research, phrase
        assert "Name no peer and type no figure from memory" in research
        assert "cpdr.md" not in research  # CP-DR is no longer sent that file
        assert "as your method's PEER PACK section describes them" in research
        assert "that row cites its TDR.2 gap row" in research
        assert "whose `peer_id` is `none` (row header `none.none`)" in research
        assert "still write the three tables" in research
        benchmark = texts["CP-1C"].partition(cpos_launch.METHOD_MARK)[0]
        assert "take the peer set and its figures from the CP-DR handoff's TDR.4" in benchmark
        assert "You own inclusion, comparability, normalisation and every statistic" in benchmark
    elif "CP-1C" in texts:
        assert "CP-DR handoff's TDR.4" not in texts["CP-1C"].partition(cpos_launch.METHOD_MARK)[0]


def test_the_bottom_line_is_retained_in_the_accepted_handoff(tmp_path, provider):
    argv = launch(tmp_path, "--live", "--ruling", str(RULING))
    routes = list(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config="sol-medium",
            cap="15",
        ).plan.layout.routes
    )
    provider.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    folder = next((tmp_path / "out/deliveries").glob("*/delivery.json")).parent
    handoffs = [p for p in folder.rglob("*.md") if READER_BOTTOM_LINE in p.read_text()]
    assert handoffs, "no accepted handoff in the delivery folder carries the bottom line"


def strip_of(prepared, raw: str, tmp_path: Path, block: str):
    routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-1")
    own = prepared.layout.model_copy(
        update={
            "blocks": tuple(dict.fromkeys(r.block_id for r in routes)),
            "routes": routes,
            "front": (),
        }
    )
    (tmp_path / "cp-1.md").write_text(raw)
    handoff = HandoffInput(path="cp-1.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    request = DeliveryRequest(run=prepared.plan.run, handoffs={"CP-1": handoff}, layout=own)
    report = ReportView.model_validate_json(markdown_files(request, tmp_path)["report-view.json"])
    return next(b for b in report.blocks if b.block_id == block)


def test_cp1_chart_tables_become_the_report_chart_strip(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()
    figures = strip_of(prepared, raw, tmp_path, "model-chart-strip").figures
    assert [f.fig_id for f in figures] == ["S.1", "S.2", "S.3", "S.4"]
    assert [m.value for m in figures[0].chart.marks] == [
        Decimal("3.75"),
        Decimal("3.00"),
        Decimal("2.80"),
        Decimal("2.25"),
    ]
    assert [m.value for m in figures[3].chart.marks] == [Decimal(500), None, Decimal(1250)]
    assert figures[3].chart.marks[1].ref_id.startswith("G")


def test_the_strip_draws_every_period_in_the_one_order_and_states_the_unplaced(tmp_path):
    """Owner's ruling 2026-11-25, on the Markdown chart path: fiscal years oldest first, then LTM,
    then pro forma, then forecasts; a label with no period is drawn last and stated. Synthetic."""
    prepared, _, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    written = "| FY2023 | 3.75 | 3.00 | x | Synthetic. |\n| FY2024 | 2.80 | 2.25 | x | Synthetic. |"
    mixed = "\n".join(
        f"| {period} | {total} | {net} | x | Synthetic. |"
        for period, total, net in (
            ("FY2025E", "2.10", "1.60"),
            ("PF FY2024", "2.60", "2.05"),
            ("Run-rate", "2.50", "2.00"),
            ("LTM Jun 2025", "2.70", "2.15"),
            ("FY2024", "2.80", "2.25"),
            ("FY2023", "3.75", "3.00"),
        )
    )
    assert raw.count(written) == 1
    figures = strip_of(prepared, raw.replace(written, mixed), tmp_path, "model-chart-strip").figures
    leverage, cover = figures[0], figures[1]
    total = [m for m in leverage.chart.marks if m.series == "Total debt / EBITDA"]
    assert [(m.label, m.value) for m in total] == [
        ("FY2023", Decimal("3.75")),
        ("FY2024", Decimal("2.80")),
        ("LTM Jun 2025", Decimal("2.70")),
        ("PF FY2024", Decimal("2.60")),
        ("FY2025E", Decimal("2.10")),
        ("Run-rate", Decimal("2.50")),
    ]
    net = [m.value for m in leverage.chart.marks if m.series == "Net debt / EBITDA"]
    assert net == [Decimal(v) for v in ("3.00", "2.25", "2.15", "2.05", "1.60", "2.00")]
    # The shell draws a plotted chart's twin note under it; the summary of a figure placed above
    # is not drawn (tests/test_model_shell_browser.py reads both in Chrome).
    assert (leverage.placement, leverage.chart.reason) == ("above", None)
    assert leverage.chart.table_twin.note == (
        "Drawn last, in the order written, because no period could be read from the label: "
        "Run-rate."
    )
    assert cover.chart.table_twin.note is None  # every period placed: nothing more is said


def test_an_all_gaps_non_usd_issuer_passes_with_no_chart_values(tmp_path, monkeypatch):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    monkeypatch.setitem(
        CHART_TABLES, "Chart data: liquidity", NON_USD_TABLES["Chart data: liquidity"]
    )
    monkeypatch.setitem(
        CHART_TABLES, "Chart data: debt maturities", NON_USD_TABLES["Chart data: debt maturities"]
    )
    raw = answer(context, list(prepared.plan.layout.routes))
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()
    figures = strip_of(prepared, raw, tmp_path, "model-chart-strip").figures
    assert all(m.value is None for f in figures[2:] for m in f.chart.marks)


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        ("| 3.00 |", "| 3.00x |", "3.00x"),
        ("| 300 | 450 | US$m |", "| 300 | 450 | EUR m |", "EUR m"),
        ("| FY2023 | 3.20 | x | Synthetic. |", "| FY2023 | 3.20 | x |  |", "Basis and limitation"),
        ("### Chart data: liquidity", "### Liquidity data", "Chart data: liquidity"),
        ("| Period | Debt maturing |", "| Year | Debt maturing |", "Period"),
        ("| FY2026 | 500 |", "| FY2026 | Not supplied: |", "Not supplied: |"),
    ],
)
def test_checker_refuses_each_broken_chart_table(tmp_path, old, new, complaint):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


def _header(*columns: str) -> str:
    return (
        "`| " + " | ".join(("Period", *columns, "Reporting unit", "Basis and limitation")) + " |`"
    )


CHART_HEADERS = {
    "Chart data: leverage": _header("Total debt / EBITDA", "Net debt / EBITDA"),
    "Chart data: interest cover": _header("EBITDA / cash interest"),
    "Chart data: liquidity": _header("Cash", "Undrawn committed facilities"),
    "Chart data: debt maturities": _header("Debt maturing"),
}


@pytest.mark.parametrize(
    "pathway",
    [
        *("credit_snapshot", "earnings_update", "relative_value", "covenant_refinancing"),
        *("distressed_restructuring", "portfolio_decision", "short_snapshot"),
        "lite_credit_assessment",
    ],
)
def test_every_pathway_asks_cp1_for_the_four_chart_tables_and_requires_them(tmp_path, pathway):
    """Owner, 2026-11-12, "Yes, all pathways": CP-8's pack reads these tables on each one."""
    prepared, task, context = good_task(tmp_path, "CP-1", pathway)
    text = (tmp_path / "out" / prepared.plan.instructions["CP-1"].path).read_text()
    for heading, header in CHART_HEADERS.items():
        assert text.count(f"`### {heading}`") == 1, heading
        assert header in text, heading
    raw = answer(context, list(prepared.plan.layout.routes))
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()
    for heading in CHART_HEADERS:
        cut = raw.replace(f"### {heading}", "### Dropped")
        issues = _checked_handoff(task, cut.encode(), checker(prepared.layout))
        assert any(heading in issue for issue in issues), (heading, issues)


def test_the_instructions_give_the_exact_chart_table_header(tmp_path):
    prepared, *_ = good_task(tmp_path, "CP-1", "credit_snapshot")
    text = (tmp_path / "out" / prepared.plan.instructions["CP-1"].path).read_text()
    assert (
        "`| Period | Total debt / EBITDA | Net debt / EBITDA | Reporting unit | Basis and limitation |`"
        in text
    )
    assert "Not supplied: reported in <unit>" in text


def test_a_run_without_cp1_still_omits_the_chart_block(tmp_path):
    prepared = prepare(
        context_file(tmp_path, "credit_snapshot"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
        modules=("CP-1A",),
    )
    assert "CP-1" not in prepared.ordered
    assert "model-chart-strip" in prepared.omitted


def test_yield_against_maturity_stays_omitted(tmp_path):
    prepared = prepare(
        context_file(tmp_path, "relative_value"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    assert "yield-against-maturity" in prepared.omitted


def test_the_report_scope_no_longer_says_charts_are_unpublished(tmp_path):
    # Every preset now publishes a forecast (CP-MODEL, or CP-2G): earnings_update from CP-1's
    # run-rate figures (owner, 2026-11-11), credit_snapshot from CP-2G. The scope with no forecast
    # is read on an explicit module list.
    prepared, *_ = good_task(tmp_path, "CP-1", "earnings_update")
    assert "run-rate figures" in prepared.layout.scope
    assert "charts" not in prepared.layout.scope.lower()
    (tmp_path / "b").mkdir()
    bare = prepare(
        context_file(tmp_path / "b", "earnings_update"),
        issuer_folder(tmp_path / "b"),
        tmp_path / "b" / "out",
        config="sol-medium",
        cap="15",
        modules=("CP-1",),
    )
    assert "The HTML Model and calculation JSON are not published" in bare.plan.layout.scope
    (tmp_path / "f").mkdir()
    forecast, *_ = good_task(tmp_path / "f", "CP-1", "credit_snapshot")
    assert "A forecast table is published with the issuer report" in forecast.layout.scope
    assert "charts" not in forecast.layout.scope.lower()


def test_six_handoff_headings_are_still_enforced(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-0")
    raw = answer(context, []).replace("## Gaps", "## Risks").encode()
    assert "## " + HEADINGS[4] in _checked_handoff(task, raw, checker(prepared.layout))[0]


LIVE_MODULES = {"CP-0", "CP-1", "CP-1A"}


def assert_live_evidence(out: Path, cap: Decimal) -> None:
    """Actual provider calls, handoffs consumed downstream, and filed values in the report.

    Expected values were read from the visible text of the filed 10-K's statements, not from any
    run: NET SALES 7,940 and cash 6,261, USD millions, fiscal year ended September 30, 2024.
    """
    records = [json.loads(n) for n in (out / "live/calls.jsonl").read_text().splitlines()]
    assert {r["module_id"] for r in records} == LIVE_MODULES
    assert all(r["requested_model"] == "gpt-6.1-sol" for r in records)
    assert {r["reported_model"] for r in records} == {"gpt-6.1-sol"}
    assert all(r["request_id"] for r in records)
    charged = sum(Decimal(str(r["settled_usd"])) for r in records)
    assert 0 < charged <= cap
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert completed["execution"] == "live-provider"
    assert set(completed["module_execution"]) == LIVE_MODULES
    assert set(completed["module_execution"].values()) == {"live-provider"}
    report = next((out / "deliveries").glob("*/delivery.json"))
    assert verify_delivery(next(out.glob("delivery-*.json")), report.parent) == report
    handoffs = {m: (report.parent / f"{m}.md").read_bytes() for m in LIVE_MODULES}
    digest = {m: hashlib.sha256(raw).hexdigest().encode() for m, raw in handoffs.items()}
    assert digest["CP-0"] in handoffs["CP-1"]
    assert digest["CP-0"] in handoffs["CP-1A"] and digest["CP-1"] in handoffs["CP-1A"]
    for filed in (b"7,940", b"6,261"):
        assert filed in handoffs["CP-1"]
        assert filed in (report.parent / "report-view.json").read_bytes()
    view = json.loads((report.parent / "report-view.json").read_text())
    assert {b["block_id"]: b["state"] for b in view["blocks"]} == {
        "company-operating-model": "populated",
        "model-chart-strip": "populated",
        "financials-credit-metrics": "populated",
        "company-profile": "populated",
        "transaction-summary": "populated",
    }


def test_retained_direct_provider_evidence_is_readable():
    """Recheck an optional retained TDG FY2024 run without opening a provider session."""
    retained = os.environ.get("CPOS_RETAINED_DIRECT_RUN")
    if not retained:
        pytest.skip("historical verification: set CPOS_RETAINED_DIRECT_RUN to the retained folder")
    assert_live_evidence(Path(retained), Decimal(12))


COPILOT_RULING = (
    "lifts: live-provider-pause\nby: user\ndate: 2026-11-01\n"
    "configs: copilot-sol-medium copilot-opus-medium\n"
)


@pytest.fixture
def copilot_ruling(tmp_path, monkeypatch):
    root = tmp_path / "rulings"
    root.mkdir()
    ruling = root / "copilot.md"
    ruling.write_text(COPILOT_RULING, encoding="utf-8")
    monkeypatch.setattr("deploy_workflow.model.adapter.LIVE_RULINGS_ROOT", root)
    return ruling


def copilot_argv(tmp_path, config, *extra):
    argv = launch(tmp_path, *extra)
    argv[argv.index("--config") + 1] = config
    return argv


def test_launcher_reports_copilot_key_variable(tmp_path, monkeypatch, capsys, copilot_ruling):
    monkeypatch.delenv("COPILOT_GITHUB_TOKEN", raising=False)
    argv = copilot_argv(tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling))
    assert main(argv) == 2
    assert "COPILOT_GITHUB_TOKEN" in capsys.readouterr().err


def test_embedded_launcher_refuses_live_before_using_the_runtime(tmp_path, capsys):
    argv = launch(tmp_path, "--live")
    assert main(argv, allow_live=False) == 2
    assert "embedded Windows launcher supports offline preparation only" in capsys.readouterr().err


@pytest.mark.parametrize("config", ["sol-medium", "sol-high", "opus-medium", "deepseek-max"])
def test_real_cli_refuses_historical_http_routes_without_the_legacy_fixture(
    tmp_path, monkeypatch, capsys, config
):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    argv = launch(tmp_path, "--live", "--ruling", str(RULING))
    argv[argv.index("sol-medium")] = config
    assert main(argv) == 2
    assert "require a Copilot configuration" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_launcher_names_both_copilot_credentials_when_neither_is_set(
    tmp_path, monkeypatch, capsys, copilot_ruling
):
    monkeypatch.delenv("COPILOT_GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("COPILOT_USE_GH_LOGIN", "true")
    argv = copilot_argv(tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling))
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "COPILOT_GITHUB_TOKEN" in err and "COPILOT_USE_GH_LOGIN" in err


def test_copilot_gh_login_opt_in_passes_the_key_check(
    tmp_path, monkeypatch, capsys, copilot_ruling
):
    monkeypatch.delenv("COPILOT_GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("COPILOT_USE_GH_LOGIN", "1")
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    monkeypatch.setattr(cpos_launch, "run_live_handoffs", lambda m, d, **k: d / "delivery.json")
    argv = copilot_argv(tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling))
    assert main(argv) == 0


def test_copilot_config_without_live_sends_nothing_and_shows_the_plan(
    tmp_path, capsys, monkeypatch
):
    started = []
    monkeypatch.setattr(cpos_launch, "run_live_handoffs", lambda *a, **k: started.append(1))
    assert main(copilot_argv(tmp_path, "copilot-opus-medium")) == 0
    printed = capsys.readouterr().out
    assert "copilot-opus-medium" in printed and "claude-opus-5.5" in printed and started == []


def test_copilot_config_reaches_the_live_run_with_its_config(
    tmp_path, monkeypatch, capsys, copilot_ruling
):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    seen = {}

    def fake_run(manifest, directory, **kwargs):
        seen.update(kwargs)
        return directory / "delivery.json"

    monkeypatch.setattr(cpos_launch, "run_live_handoffs", fake_run)
    argv = copilot_argv(tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling))
    assert main(argv) == 0
    assert seen["config"] == "copilot-sol-medium" and seen["ruling"] == copilot_ruling


def test_live_copilot_without_a_runtime_path_is_refused_before_any_folder(
    tmp_path, monkeypatch, capsys, copilot_ruling
):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    monkeypatch.delenv("COPILOT_CLI_PATH", raising=False)
    argv = copilot_argv(tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling))
    assert main(argv) == 2
    assert "COPILOT_CLI_PATH" in capsys.readouterr().err
    assert not Path(argv[argv.index("--out") + 1]).exists()


def test_a_release_note_on_the_stop_is_shown_in_stderr(
    tmp_path, monkeypatch, capsys, copilot_ruling
):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))

    def stops(manifest, directory, **kwargs):
        error = RuntimeError("cpos_live_stopped: sent_unknown")
        error.add_note("adapter release also failed: stop failed: OSError")
        raise error

    monkeypatch.setattr(cpos_launch, "run_live_handoffs", stops)
    argv = copilot_argv(tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling))
    assert main(argv) == 1
    assert "adapter release also failed: stop failed: OSError" in capsys.readouterr().err


def test_the_launcher_layout_has_no_front_routes_now_the_reader_summary_is_retired(tmp_path):
    full = prepare(
        context_file(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    assert full.plan.layout.front == ()


# --- Expectations carried by prepare ---------------------------------------------------
KEY = json.loads((ROOT / "tests/fixtures/run-expectations/outcome-key.json").read_text())


def declared_context(tmp_path: Path, pathway: str, **attachments: object) -> Path:
    path = context_file(tmp_path, pathway)
    data = json.loads(path.read_text())
    data["attachments"].update(attachments)
    data["identity"]["issue_classification"] = "high_yield"
    path.write_text(json.dumps(data))
    return path


def report_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "annual-report-10-K.txt").write_text("FORM 10-K\nAnnual report for 2024.\n")
    return folder


def prepared_with(tmp_path: Path, context: Path, folder: Path, **extra):
    return prepare(context, folder, tmp_path / "out", config="sol-medium", cap="15", **extra)


def test_prepared_carries_each_pinned_sources_guess_and_the_expectations(tmp_path):
    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "agreement.txt").write_text("CREDIT AGREEMENT\nExecution Version\n")
    (folder / "misc.md").write_text("Net sales were 100.")
    prepared = prepared_with(tmp_path, declared_context(tmp_path, "covenant_refinancing"), folder)
    by_source = {d["source"]: d for d in prepared.documents}
    assert set(by_source) == {"agreement.txt", "misc.md"}
    assert set(by_source["agreement.txt"]) == {"source", "kind", "signal", "executed", "period_end"}
    assert by_source["agreement.txt"]["kind"] == "credit_agreement"
    assert by_source["agreement.txt"]["executed"] is True
    assert by_source["misc.md"]["kind"] == "unrecognised"
    assert by_source["misc.md"]["executed"] is None
    assert all(i["id"] and i["outcome"] for i in prepared.expectations)


def test_a_quotes_file_in_the_folder_clears_the_no_quotes_gaps_offline(tmp_path):
    schema = json.loads((ROOT / "tests/fixtures/market-data/schema.json").read_text("utf-8"))
    rules = tuple(schema["issuer"]["rules_cleared"])
    pack = ROOT / "tests/fixtures/market-data/issuer-quotes.txt"

    def gaps_for(name: str, with_quotes: bool):
        base = tmp_path / name
        base.mkdir()
        folder = report_folder(base)
        if with_quotes:
            shutil.copy(pack, folder / pack.name)
        prepared = prepared_with(base, declared_context(base, "relative_value"), folder)
        return prepared, {i["id"].rsplit(":", 1)[-1] for i in prepared.expectations}

    _, bare_gaps = gaps_for("bare", with_quotes=False)
    assert set(rules) <= bare_gaps  # control: both modules are in the pathway and both gaps fire
    prepared, quoted_gaps = gaps_for("quoted", with_quotes=True)
    row = next(d for d in prepared.documents if d["source"] == pack.name)
    assert row["kind"] == "market_quotes"
    assert not quoted_gaps & set(rules)


def test_html_guess_is_keyed_by_the_pinned_text_source_and_skips_the_file_name_header(tmp_path):
    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "credit agreement.html").write_text("<html><body><p>Net sales were 100.</p></body>")
    prepared = prepared_with(tmp_path, declared_context(tmp_path, "covenant_refinancing"), folder)
    (document,) = prepared.documents
    assert document["source"] == "credit agreement.html.jsonl"
    # The name says "credit agreement"; the page header naming the file is not cover text, and the
    # name is still a (weaker) signal.
    assert document["signal"].startswith("file name contains")


def test_only_the_first_three_pages_of_each_source_reach_the_guess(tmp_path, monkeypatch):
    seen = {}

    def spy(name, pages):
        seen[name] = list(pages)
        return real(name, pages)

    real = cpos_launch.guess_kind
    monkeypatch.setattr(cpos_launch, "guess_kind", spy)
    folder = tmp_path / "issuer"
    folder.mkdir()
    # Text files are cut into 12,000-character pages: this one has five.
    long = "".join(f"line {n} " + "x" * 3990 + "\n" for n in range(15))
    (folder / "long.txt").write_text(long)
    (folder / "short.md").write_text("Notes mature in 2030.")
    prepared_with(tmp_path, declared_context(tmp_path, "covenant_refinancing"), folder)
    assert len(_pages("long.txt", long.encode())) == 5
    assert seen["long.txt"] == _pages("long.txt", long.encode())[:3]
    assert seen["short.md"] == ["Notes mature in 2030."]


# Review of PR 45, finding 2: legal documents `none` now tells CP-4 its source gate. That paragraph
# is the only byte the declarations change here: Covenant & Refinancing has no block CP-4 shares
# with a later owner, so its routing does not move.
def test_the_declarations_change_no_instruction_byte_but_cp4s_source_gate(tmp_path):
    def instructions(legal: str, run_type: str) -> dict[str, bytes]:
        out = tmp_path / legal / run_type
        context = declared_context(tmp_path / legal, "covenant_refinancing", legal_documents=legal)
        data = json.loads(context.read_text())
        data["run"]["run_type"] = run_type
        context.write_text(json.dumps(data))
        prepared = prepare(
            context, report_folder(tmp_path / legal), out, config="sol-medium", cap="15"
        )
        return {m: (out / "instructions" / f"{m}.md").read_bytes() for m in prepared.ordered}

    (tmp_path / "executed").mkdir()
    (tmp_path / "none").mkdir()
    executed, none = instructions("executed", "research"), instructions("none", "secondary")
    gate = f"{cpos_launch._SOURCE_GATE}\n\n".encode()
    assert gate not in executed["CP-4"] and none["CP-4"].count(gate) == 1
    assert {**none, "CP-4": none["CP-4"].replace(gate, b"")} == executed


def without_of(prepared) -> list[dict]:
    return [
        {"module": m, "removes": r}
        for m, r in without_for(prepared.ordered, prepared.expectations).items()
    ]


def test_legal_none_will_refuse_offers_run_without_exactly_as_the_key_has_it(tmp_path):
    scenario = next(s for s in KEY["scenarios"] if s["id"] == "a-live-legal-none-will-refuse")
    (tmp_path / "x").mkdir()
    context = declared_context(tmp_path / "x", scenario["pathway"], legal_documents="none")
    prepared = prepared_with(tmp_path, context, report_folder(tmp_path / "x"))
    assert list(prepared.ordered) == scenario["modules"]
    assert without_of(prepared) == scenario["expected"]["without"]
    refusals = [i for i in prepared.expectations if i["outcome"] == "will_refuse"]
    assert [i["scope"] for i in refusals] == ["CP-4"]
    # Plan fact: the files and the refusal are unchanged by the forecast.
    assert prepared.plan.run.pathway == scenario["pathway"]


def test_without_removes_modules_that_require_the_refused_one(tmp_path):
    (tmp_path / "x").mkdir()
    context = declared_context(tmp_path / "x", "distressed_restructuring", legal_documents="none")
    prepared = prepared_with(tmp_path, context, report_folder(tmp_path / "x"))
    # methodology.json: CP-4C requires CP-4; CP-3 and CP-5 list CP-4 only as optional.
    assert "CP-4C" in prepared.ordered
    assert without_for(prepared.ordered, prepared.expectations) == {"CP-4": ["CP-4", "CP-4C"]}


def test_without_follows_required_dependencies_transitively_and_in_run_order():
    ordered = plan(("CP-0", "CP-1", "CP-2A", "CP-2G", "CP-2H", "CP-4C", "CP-5"))
    refused = Item(
        id="CP-2A:declared",
        scope="CP-2A",
        outcome="will_refuse",
        reason="",
        fix="",
        basis="",
        evidence="per method",
        counted=True,
        inherited_from=None,
    )
    # By hand from methodology.json `required`: CP-2G requires CP-2A; CP-2H and CP-4C require CP-2G.
    # CP-5 lists them only as optional and stays.
    expected = {"CP-2A", "CP-2G", "CP-2H", "CP-4C"}
    result = without_for(ordered, [refused])
    assert set(result["CP-2A"]) == expected
    assert result["CP-2A"] == [m for m in ordered if m in expected]
    inherited = Item(**{**refused, "id": "CP-2G:from:CP-2A", "inherited_from": ["CP-2A"]})
    assert without_for(ordered, [inherited]) == {}


def library_launch(tmp_path, monkeypatch, copilot_ruling, update):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    monkeypatch.setattr(
        cpos_launch,
        "run_live_handoffs",
        lambda manifest, directory, **k: directory / "delivery.json",
    )
    monkeypatch.setattr(cpos_launch, "update_library_at", update)
    argv = copilot_argv(tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling))
    argv[argv.index("--out") + 1] = str(tmp_path / "runs" / "x")
    return main(argv)


def test_completed_run_updates_the_library(tmp_path, monkeypatch, capsys, copilot_ruling):
    calls = []

    class Built:
        runs = ({"id": "x"},)

    def update(workspace):
        calls.append(workspace)
        return Built()

    assert library_launch(tmp_path, monkeypatch, copilot_ruling, update) == 0
    assert calls == [tmp_path] and "Library:" in capsys.readouterr().out


def test_library_failure_keeps_the_run(tmp_path, monkeypatch, capsys, copilot_ruling):
    def update(workspace):
        raise OSError("disk full")

    assert library_launch(tmp_path, monkeypatch, copilot_ruling, update) == 0
    captured = capsys.readouterr()
    assert "disk full" in captured.err
    assert f"python apps/issuer-library/update_library.py --workspace {tmp_path}" in captured.err
    assert f"Delivery: {tmp_path / 'runs' / 'x' / 'delivery.json'}" in captured.out


def test_refresh_library_loads_the_checkout_update_library(tmp_path, capsys):
    """The real file-location loader, no stand-in: an empty workspace gets its publication."""
    (tmp_path / "runs" / "x").mkdir(parents=True)
    cpos_launch._refresh_library(tmp_path / "runs" / "x")
    assert (tmp_path / "library" / "library.db").is_file()
    assert not (tmp_path / "library" / "index.html").exists()
    printed = capsys.readouterr().out
    assert "Library:" in printed and "(0 run(s))" in printed
    assert str(tmp_path / "library" / "library.db") in printed and "data.js" not in printed


def test_refresh_library_reports_a_real_refusal_and_keeps_going(tmp_path, capsys):
    (tmp_path / "runs" / "x").mkdir(parents=True)
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "library").symlink_to(tmp_path / "elsewhere")
    cpos_launch._refresh_library(tmp_path / "runs" / "x")
    err = capsys.readouterr().err
    assert "is a link or a file" in err and f"--workspace {tmp_path}" in err


# --- the CP-2G forecast delivery. Synthetic; not analytical review. -------------------------------
# Inputs the fake CP-2G handoff states. Every literal terminates in decimal, so the answer key
# below is exact in fractions; it re-expresses the lease's arithmetic and calls no production code.
BASE = {
    "revenue": "1000",
    "ebitda": "300",
    "interest": "36",
    "taxes": "20",
    "wc": "10",
    "capex": "40",
    "fcf": "194",
    "debt": "600",
    "cash": "100",
    "undrawn": "50",
}


def printed(key: str, amount: str) -> str:
    """How CP-1 prints a base operand. A working capital investment (the operand, an outflow) is
    printed negative, as CP-2G reads it (`Operands.from_cp1` reverses the sign): `(10)` for 10."""
    return f"({amount})" if key == "wc" else amount


PATHS = {
    "revenue_growth": ("0.05", "0.04", "0.03"),
    "ebitda_margin": ("0.30", "0.31", "0.32"),
    "capex_pct_revenue": ("0.04", "0.04", "0.04"),
    "tax_wc_pct_revenue": ("0.10", "0.10", "0.10"),
    "interest_rate": ("0.06", "0.06", "0.06"),
    "dividends": ("20", "20", "20"),
    "debt_repayment": ("50", "50", "50"),
}
# The usual `--out runs/<name>`: the folder name is not the run ID, and the library still shows the
# model under that run.
RUN_ID = "my-first-run"
SHOCK = {"ebitda_decline": "0.20", "rate_increase": "0.10"}
RATIOS = {"total_leverage", "net_leverage", "coverage", "fcf_to_debt"}


def forecast_block(**changes) -> str:
    inputs = {
        "schema_version": "cpos-forecast-inputs/2",
        "base": {k: {"amount": v, "reason": None} for k, v in BASE.items()},
        "base_drivers": {
            name: {
                "values": list(values),
                "category": "Analyst Interpretation",
                "rationale": "Synthetic.",
                "limitation": None,
            }
            for name, values in PATHS.items()
        },
        "downside_shock": SHOCK,
        "years": [
            {"year": 2025 + i, "start": f"{2025 + i}-04-01", "end": f"{2026 + i}-03-31"}
            for i in range(3)
        ],
        "scope_limits": ["Synthetic; not analytical review."],
        **changes,
    }
    if inputs["schema_version"] == "cpos-forecast-inputs/2" and inputs["downside_shock"]:
        drivers = {**inputs["base_drivers"], **(inputs.get("downside_drivers") or {})}
        rate = drivers.get("interest_rate", {}).get("values", [None])[0]
        debt = inputs["base"].get("debt", {}).get("amount")
        if rate is not None and debt is not None:
            interest = forward_interest(Fraction(debt), Fraction(rate), fixed_forecast_debt(inputs))
            places = 1 if inputs.get("scale") == 1000 else 2
            inputs["downside_shock"] = {
                "rate_increase_base": f"{interest:.{places}f}",
                **inputs["downside_shock"],
            }
    return f"### Forecast inputs (machine-readable)\n\n```json\n{json.dumps(inputs)}\n```\n"


def legacy_forecast_block(**changes) -> str:
    """Inputs-only fixture for layer 1 and tests of pre-rows-contract publication."""
    return forecast_block(schema_version="cpos-forecast-inputs/1", **changes)


def forecast_answer(
    context: dict, routes: list, block: str | None = None, cp1_block: str | None = None
) -> str:
    """CP-1 prints the base amounts (and ends with the layer-1 block when `cp1_block` is given);
    CP-2G ends its findings with the inputs block."""
    text = answer(context, routes)
    if context["module_id"] == "CP-1":
        rows = "\n".join(f"| {k} | {printed(k, v)} |" for k, v in BASE.items())
        # Above the owner's chart table, so the base amounts do not read as rows of that table.
        mark = "### Chart data: revenue and EBITDA"
        # Where another chart table sits above (the covenant pathway), or none, the base table
        # gets a heading of its own.
        alone = mark in text and "### Chart data: debt maturities" not in text
        lead = "" if alone else "### Base operands\n\n"
        mark = mark if mark in text else "## Calculations"
        text = text.replace(mark, f"{lead}| Base | FY2025 |\n| --- | --- |\n{rows}\n\n{mark}", 1)
        if cp1_block is not None:
            text = text.replace("## Calculations", f"{cp1_block}\n## Calculations", 1)
        return text
    if context["module_id"] == "CP-2G" and block is not None:
        return with_forecast(text, block, cp2a="CP-2A" in context["handoffs"])
    return text


def fixed_forecast_debt(
    inputs: dict, *, require_constant: bool = False
) -> tuple[Fraction, Fraction] | None:
    """Read opening principal and coupon. The raw block builder also feeds refusal tests."""
    facilities = inputs.get("facilities")
    if facilities is None:
        return None
    if require_constant:
        assert len(facilities) == 1, "forecast tables require exactly one stated facility"
        (facility,) = facilities
        assert facility.get("fixed_rate_pct") is not None and all(
            facility.get(term) is None for term in ("reference_rate", "spread_pct", "floor_pct")
        ), "forecast tables require a fixed-rate facility"
        assert Fraction(facility.get("annual_amortisation") or 0) == 0, (
            "forecast tables require a facility with no amortisation"
        )
        maturity = facility.get("maturity")
        if maturity is not None:
            assert date.fromisoformat(maturity) > max(
                date.fromisoformat(year["end"]) for year in inputs["years"]
            ), "forecast tables require a facility carried through the forecast"
        else:
            assert facility.get("treatment") is None, "facility treatment requires a maturity"
    fixed = [f for f in facilities if f.get("fixed_rate_pct") is not None]
    return (
        sum((Fraction(f["balance"]) for f in fixed), Fraction(0)),
        sum(
            (Fraction(f["balance"]) * Fraction(f["fixed_rate_pct"]) / 100 for f in fixed),
            Fraction(0),
        ),
    )


def forward_interest(
    debt: Fraction, rate: Fraction, fixed: tuple[Fraction, Fraction] | None
) -> Fraction:
    if fixed is None:
        return debt * rate
    principal, interest = fixed
    return max(debt - principal, Fraction(0)) * rate + interest


def key_case(
    shock: dict | None,
    paths: dict = PATHS,
    *,
    base: dict = BASE,
    fixed: tuple[Fraction, Fraction] | None = None,
) -> list[dict[str, Fraction]]:
    """The three forecast years from the stated inputs, in exact fractions."""
    p = {name: [Fraction(v) for v in values] for name, values in paths.items()}
    s, k = (
        (Fraction(shock["ebitda_decline"]), Fraction(shock["rate_increase"])) if shock else (0, 0)
    )
    revenue, debt, cash, undrawn = (
        Fraction(base[k]) for k in ("revenue", "debt", "cash", "undrawn")
    )
    years = []
    for t in range(3):
        revenue *= 1 + p["revenue_growth"][t]
        ebitda = revenue * p["ebitda_margin"][t] * (1 - s)
        interest = forward_interest(debt, p["interest_rate"][t], fixed) * (1 + k)
        tax_wc = revenue * p["tax_wc_pct_revenue"][t]
        capex = revenue * p["capex_pct_revenue"][t]
        cfo = ebitda - interest - tax_wc
        fcf = cfo - capex
        repayment = p["debt_repayment"][t] if fixed is None else Fraction(0)
        closing_debt = debt - repayment
        closing_cash = cash + fcf - p["dividends"][t] - repayment
        net_debt = closing_debt - closing_cash
        years.append(
            {
                "revenue": revenue,
                "ebitda": ebitda,
                "interest": interest,
                "tax_wc": tax_wc,
                "capex": capex,
                "cfo": cfo,
                "fcf": fcf,
                "opening_debt": debt,
                "repayment": repayment,
                "closing_debt": closing_debt,
                "opening_cash": cash,
                "dividends": p["dividends"][t],
                "closing_cash": closing_cash,
                "undrawn": undrawn,
                "liquidity": closing_cash + undrawn,
                "total_leverage": closing_debt / ebitda,
                "net_debt": net_debt,
                "net_leverage": net_debt / ebitda,
                "coverage": ebitda / interest,
                "fcf_to_debt": fcf / closing_debt,
            }
        )
        debt, cash = closing_debt, closing_cash
    return years


def forecast_tables(inputs: dict) -> dict[str, str]:
    """Write the AK-28 table shapes from the independent Fraction key. Grow revenue and roll
    debt and cash forward using the fixture's base and driver paths, overlay the written downside
    overrides and shock, and round only the rendered cells. Money stays in the block's unit.
    """
    drivers = inputs["base_drivers"]
    paths = {name: drivers.get(name, {}).get("values", ()) for name in PATHS}
    base = {name: cell["amount"] for name, cell in inputs["base"].items()}
    years = inputs["years"]
    if len(years) != 3 or not all(isinstance(year, dict) for year in years):
        return {}  # malformed inputs are passed to the checker as written
    if any(len(values) != 3 or None in values for values in paths.values()):
        return {}  # declined forecasts and driver-validation fixtures have no forecast rows
    fixed = fixed_forecast_debt(inputs)
    cases = {"Base": key_case(None, paths, base=base, fixed=fixed)}
    shock = inputs["downside_shock"]
    downside = inputs.get("downside_drivers")
    if shock or downside:
        overrides = {name: driver["values"] for name, driver in (downside or {}).items()}
        cases["Downside"] = key_case(shock, paths | overrides, base=base, fixed=fixed)
    unit = (
        f"{inputs.get('currency') or 'USD'} {'thousands' if inputs.get('scale') == 1000 else 'm'}"
    )
    headers = {
        "T2H.4": f"Revenue ({unit})|EBITDA ({unit})|margin|CFO ({unit})|Capex ({unit})|"
        f"FCF ({unit})|evidence/assumption IDs",
        "T2H.5": f"Opening debt / cash ({unit})|Issuance ({unit})|Repayment ({unit})|"
        f"Interest ({unit})|Closing debt / cash ({unit})|Accessible liquidity ({unit})",
        "T2H.6": "Gross / net leverage (x)|Coverage (EBITDA / cash interest, x)|FCF / debt|"
        "Liquidity runway|definition IDs",
    }
    tables = {}
    for ident, columns in headers.items():
        names = ["period", "case", *columns.split("|")]
        tables[ident] = (
            f"### {ident} - Forecast\n\n<!-- table-id: {ident} -->\n\n"
            + synthetic_table("| " + " | ".join(names) + " |")
            + "\n"
        )
    for case, values in cases.items():
        for year, row in zip(years, values, strict=True):
            money = {name: f"{amount:.6f}" for name, amount in row.items()}
            head = f"| FY{year['year']} | {case} |"
            tables["T2H.4"] += (
                f"{head} {money['revenue']} | {money['ebitda']} | "
                f"{100 * row['ebitda'] / row['revenue']:.4f}% | {money['cfo']} | "
                f"{money['capex']} | {money['fcf']} | Synthetic drivers |\n"
            )
            tables["T2H.5"] += (
                f"{head} {money['opening_debt']} / {money['opening_cash']} | 0 | "
                f"{money['repayment']} | {money['interest']} | {money['closing_debt']} / "
                f"{money['closing_cash']} | {money['liquidity']} |\n"
            )
            tables["T2H.6"] += (
                f"{head} {row['total_leverage']:.4f}x / {row['net_leverage']:.4f}x | "
                f"{row['coverage']:.4f}x | {100 * row['fcf_to_debt']:.4f}% | "
                "Not calculable: no dated liquidity uses | EBITDA / cash interest |\n"
            )
    return tables


def with_forecast(text: str, block: str, *, cp2a: bool) -> str:
    """Install the block and its tables in a canned CP-2G answer."""
    _, _, fenced = block.partition("```json\n")
    payload, _, supplied_tables = fenced.partition("\n```")
    inputs = json.loads(payload) if payload else {}
    if inputs.get("schema_version") == "cpos-forecast-inputs/2" and not supplied_tables.strip():
        fixed_forecast_debt(inputs, require_constant=True)
        scope = "The downside's interest was not checked against the stress case."
        # cp2a assumes the canned CP-2A has no readable Downside row in T2DS.1.
        if cp2a and inputs["downside_shock"] and inputs["scope_limits"][:1] != [scope]:
            inputs["scope_limits"].insert(0, scope)
            block = block.replace(payload, json.dumps(inputs), 1)
        for ident, table in forecast_tables(inputs).items():
            text = _without_placeholders(text, (ident,))
            block += f"\n{table}"
    return text.replace("## Calculations", f"{block}\n## Calculations", 1)


def forecast_run(  # noqa: PLR0913 - one keyword per scenario setting
    tmp_path,
    provider,
    capsys,
    block,
    modules=("CP-2G",),
    cp1_block=None,
    pathway="distressed_restructuring",
):
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway=pathway)
    argv[argv.index("--out") + 1] = str(tmp_path / "runs" / RUN_ID)
    argv += ["--modules", *modules]
    routes = list(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config="sol-medium",
            cap="15",
            modules=modules,
        ).plan.layout.routes
    )
    provider.answer = lambda context: forecast_answer(context, routes, block, cp1_block)
    code = main(argv)
    return code, tmp_path / "runs" / RUN_ID, capsys.readouterr()


def test_cp2g_run_publishes_model_delivery(tmp_path, provider, capsys):
    code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    receipt = json.loads((folder / "delivery.json").read_text())
    files = {"annual.md", "forecast.md", "forecast_exact.json", "calculation.json", "quarter.md"}
    assert receipt["cp_forecast_published"] is True and receipt["cp_model_published"] is False
    assert files <= set(receipt["files"])
    for name in files:  # hash-checked like the report
        assert receipt["files"][name] == hashlib.sha256((folder / name).read_bytes()).hexdigest()
    assert verify_delivery(next(out.glob("delivery-*.json")), folder) == folder / "delivery.json"
    exact = json.loads((folder / "forecast_exact.json").read_text())
    assert (
        exact["consumed"]["CP-1.md"]
        == hashlib.sha256((folder / "CP-1.md").read_bytes()).hexdigest()
    )
    assert (folder / "annual.md").read_bytes() == (folder / "CP-1.md").read_bytes()
    assert (folder / "forecast.md").read_bytes() == (folder / "CP-2G.md").read_bytes()
    calculation = json.loads((folder / "calculation.json").read_text())
    assert (
        calculation["forecast_exact_sha256"]
        == hashlib.sha256((folder / "forecast_exact.json").read_bytes()).hexdigest()
    )
    for case, shock in (("REFERENCE", None), ("DOWNSIDE", SHOCK)):
        published = exact["outputs"][case]["years"]
        for year, expected in zip(published, key_case(shock), strict=True):
            for name, want in expected.items():
                got = Fraction(year[name]["amount"])
                tolerance = abs(want) * Fraction(1, 10**30) if name in RATIOS else 0
                assert abs(got - want) <= tolerance, (case, year["year"], name)
    first = exact["outputs"]["REFERENCE"]["years"][0]  # hand-written year 1, base case
    for name, text in {
        "revenue": "1050",
        "ebitda": "315",
        "interest": "36",
        "tax_wc": "105",
        "capex": "42",
        "cfo": "174",
        "fcf": "132",
        "closing_debt": "550",
        "closing_cash": "162",
        "liquidity": "212",
    }.items():
        assert first[name]["amount"] == text, name
    down = exact["outputs"]["DOWNSIDE"]["years"][0]  # EBITDA x 0.8, interest x 1.1
    assert [down[n]["amount"] for n in ("ebitda", "interest", "fcf", "closing_cash")] == [
        "252",
        "39.6",
        "65.4",
        "95.4",
    ]
    assert (first["year"], first["planning_start"], first["planning_end"]) == (
        2026,
        "2026-04-01",
        "2027-03-31",
    )
    assert "Model not published" not in seen.err
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert completed["cp_forecast_published"] is True and completed["forecast_failure"] is None


# The flows are named under FY2025, so the forecast starts with FY2026.
AFTER_FY2025 = [
    {"year": 2026 + i, "start": f"{2026 + i}-04-01", "end": f"{2027 + i}-03-31"} for i in range(3)
]


def named_forecast_block(**changes) -> str:
    """CP-2G's block with every operand naming its CP-1 cell, as acceptance requires of a flow."""
    base = {k: {"amount": v, "reason": None, "row": k, "period": "FY2025"} for k, v in BASE.items()}
    return forecast_block(base=base, **{"years": AFTER_FY2025, **changes})


def layer1_block(**changes) -> str:
    """CP-1's block: each stated operand names the label and period header of the cell it read."""
    base = changes.pop("base", None) or {
        k: {"amount": v, "reason": None, "row": k, "period": "FY2025"} for k, v in BASE.items()
    }
    return legacy_forecast_block(
        downside_shock=None, base=base, **{"years": AFTER_FY2025, **changes}
    )


def _operand(amount, row="revenue", period="FY2025"):
    return {"amount": amount, "reason": None, "row": row, "period": period}


def _cp1_doc(revenue_table: str, key: str = "revenue", head: str = "", tail: str = "") -> str:
    """A CP-1 handoff: the other nine operands in a plain table, `key`'s in the given one."""
    rows = "\n".join(f"| {k} | {printed(k, v)} |" for k, v in BASE.items() if k != key)
    return (
        f"# CP-1\n\n## Findings\n\n### Bottom line\n\nText.\n\n### Base operands\n\n{head}"
        f"| Base | FY2025 |\n| --- | --- |\n{rows}\n\n{revenue_table}\n\n__BLOCK__\n"
        f"## Calculations\n\nNone.\n{tail}"
    )


def _parse_layer1(doc: str, key: str = "revenue", **operand):
    base = {k: _operand(v, k) for k, v in BASE.items()}
    base[key] = _operand(**{"row": key, **operand})
    full = doc.replace("__BLOCK__", layer1_block(base=base))
    return cpos_forecast.parse(full, full, "CP-1")


TWO_YEARS = "| Metric | FY2024 | FY2025 |\n| --- | --- | --- |\n| revenue | 900 | 1,000 |"


def test_a_layer1_operand_is_the_cell_at_its_row_and_period():
    inputs = _parse_layer1(_cp1_doc(TWO_YEARS), amount="1000", period="FY2025")
    assert inputs.base["revenue"].amount == "1000"
    # 900 is CP-1's FY2024 cell, but the other flows are named under FY2025: one block, one header.
    with pytest.raises(ValueError, match="different headers"):
        _parse_layer1(_cp1_doc(TWO_YEARS), amount="900", period="FY2024")


@pytest.mark.parametrize(
    ("table", "operand", "complaint"),
    [
        (TWO_YEARS, {"amount": "900", "period": "FY2025"}, "is not CP-1's cell"),
        (TWO_YEARS, {"amount": "1000", "period": "FY2024"}, "is not CP-1's cell"),
        (TWO_YEARS, {"amount": "1000", "period": "FY2023"}, "no table cell"),
        (
            "| Metric | FY2025 | Growth % |\n| --- | --- | --- |\n| revenue | 1,000 | 12 |",
            {"amount": "12", "period": "FY2025"},
            "is not CP-1's cell",
        ),
        (
            "| Metric | FY2025 | Growth % |\n| --- | --- | --- |\n| revenue | 1,000 | 12% |",
            {"amount": "12", "period": "Growth %"},
            "is not one number",
        ),
        ("| Metric | FY2025 |\n| --- | --- |\n| revenue | (1,000) |", {"amount": "1000"}, "is not"),
        ("| Metric | FY2025 |\n| --- | --- |\n| revenue | 1,000k |", {"amount": "1000"}, "number"),
        ("| Metric | FY2025 |\n| --- | --- |\n| revenue | 1,000m |", {"amount": "1000"}, "number"),
        ("| Metric | FY2025 |\n| --- | --- |\n| revenue | n.a. |", {"amount": "1000"}, "number"),
        (
            "| Metric | FY2025 |\n| --- | --- |\n| revenue | 1,000 |",
            {"amount": "1000", "row": "Revenue"},
            "no table cell",
        ),
        (
            "| Metric | FY2025 |\n| --- | --- |\n| revenue | 1,000 |\n| revenue | 1,100 |",
            {"amount": "1000"},
            "is not one number",
        ),
    ],
    ids=[
        "prior-period-cell",
        "neighbour-period",
        "unknown-period",
        "growth-column",
        "percent-cell",
        "bracket-negative",
        "k-suffix",
        "m-suffix",
        "not-a-number",
        "label-case",
        "ambiguous-label",
    ],
)
def test_a_layer1_operand_that_is_not_its_named_cell_is_refused(table, operand, complaint):
    with pytest.raises(ValueError, match=complaint) as caught:
        _parse_layer1(_cp1_doc(table), **operand)
    assert "CP-1: base revenue" in str(caught.value)


_ROW = "| Metric | FY2025 |\n| --- | --- |\n| revenue | 1234 |"


@pytest.mark.parametrize(
    "doc",
    [
        _cp1_doc("", head=f"```text\n{_ROW}\n```\n\n"),
        _cp1_doc("", tail=f"\n## Sources\n\n{_ROW}\n"),
        _cp1_doc("").replace("Text.", f"Text.\n\n{_ROW}"),
        _cp1_doc("| Metric | FY2025 |\n| revenue | 1234 |"),
        _cp1_doc("", head="Basis: revenue 1,234 per annual report\n\n"),
    ],
    ids=["fenced", "sources", "reader-passage", "no-delimiter", "prose"],
)
def test_a_layer1_operand_outside_cp1s_tables_is_refused(doc):
    with pytest.raises(ValueError, match="no table cell"):
        _parse_layer1(doc, amount="1234")


def test_a_layer1_table_under_a_later_heading_still_counts_after_sources_ends():
    row = "| Metric | FY2025 |\n| --- | --- |\n| revenue | 1,234 |"
    doc = _cp1_doc("", tail=f"\n## Sources\n\nx\n\n## Appendix\n\n{row}\n")
    assert _parse_layer1(doc, amount="1234")


def _wc_doc(cell: str) -> str:
    return _cp1_doc(f"| Metric | FY2025 |\n| --- | --- |\n| Working capital | {cell} |", "wc")


@pytest.mark.parametrize(
    ("cell", "amount"), [("(45)", "45"), ("-45", "45"), ("45", "-45"), ("+45", "-45")]
)
def test_a_layer1_working_capital_is_the_cell_sign_reversed_as_cp2g_reads_it(cell, amount):
    assert _parse_layer1(_wc_doc(cell), "wc", amount=amount, row="Working capital")


@pytest.mark.parametrize(("cell", "amount"), [("45", "45"), ("+45", "45"), ("(45)", "-45")])
def test_a_layer1_working_capital_release_read_as_an_outflow_is_refused(cell, amount):
    with pytest.raises(ValueError, match="is not CP-1's cell"):
        _parse_layer1(_wc_doc(cell), "wc", amount=amount, row="Working capital")


def test_a_layer1_table_in_a_tilde_fence_is_code_and_not_a_cell():
    doc = _cp1_doc("~~~\n" + TWO_YEARS + "\n~~~")
    with pytest.raises(ValueError, match="no table cell"):
        _parse_layer1(doc, amount="1000", period="FY2025")


def test_a_layer1_escaped_pipe_stays_inside_its_cell():
    table = "| Metric | Note | FY2025 |\n| --- | --- | --- |\n| revenue | a \\| 900 | 1,000 |"
    assert _parse_layer1(_cp1_doc(table), amount="1000", period="FY2025")
    with pytest.raises(ValueError, match="is not CP-1's cell"):
        _parse_layer1(_cp1_doc(table), amount="900", period="FY2025")


@pytest.mark.parametrize("printed", ["85", "-85", "(85)", "\u221285", "**(85)**"])
def test_a_layer1_outflow_is_stated_as_a_magnitude_however_cp1_prints_it(printed):
    doc = _cp1_doc(f"| Metric | FY2025 |\n| --- | --- |\n| Interest paid | {printed} |", "interest")
    assert _parse_layer1(doc, "interest", amount="85", row="Interest paid").base["interest"]


def test_a_layer1_outflow_stated_negative_is_refused():
    doc = _cp1_doc("| Metric | FY2025 |\n| --- | --- |\n| Interest paid | -85 |", "interest")
    with pytest.raises(ValueError, match="is not CP-1's cell"):
        _parse_layer1(doc, "interest", amount="-85", row="Interest paid")


@pytest.mark.parametrize(
    ("printed", "amount", "accepted"),
    [("(50)", "50", False), ("(50)", "-50", True), ("50", "-50", False), ("\u221250", "-50", True)],
)
def test_a_layer1_non_outflow_compares_with_its_sign(printed, amount, accepted):
    doc = _cp1_doc(f"| Metric | FY2025 |\n| --- | --- |\n| Free cash flow | {printed} |", "fcf")
    if accepted:
        assert _parse_layer1(doc, "fcf", amount=amount, row="Free cash flow")
    else:
        with pytest.raises(ValueError, match="is not CP-1's cell"):
            _parse_layer1(doc, "fcf", amount=amount, row="Free cash flow")


def test_a_layer1_label_is_compared_without_emphasis_and_a_repeated_row_that_agrees_is_one_cell():
    table = "| Metric | FY2025 |\n| --- | --- |\n|  **Net sales**  | 1,000 |\n| Net sales | 1000 |"
    assert _parse_layer1(_cp1_doc(table), amount="1000", row="Net sales")


@pytest.mark.parametrize(
    "operand",
    [
        {"amount": "1000", "reason": None},
        {"amount": "1000", "reason": None, "row": "revenue"},
        {"amount": None, "reason": "unknown", "row": "revenue", "period": "FY2025"},
    ],
)
def test_a_layer1_operand_must_name_its_cell_exactly_when_it_states_an_amount(operand):
    doc = _cp1_doc("| Metric | FY2025 |\n| --- | --- |\n| revenue | 1,000 |")
    base = {k: _operand(v, k) for k, v in BASE.items()} | {"revenue": operand}
    full = doc.replace("__BLOCK__", layer1_block(base=base))
    with pytest.raises(ValueError, match="CP-1: base revenue"):
        cpos_forecast.parse(full, full, "CP-1")


def _named_cp2g(doc: str, **operands):
    """A CP-2G block that names each operand's cell, parsed against the CP-1 document."""
    base = {k: _operand(v, k) for k, v in BASE.items()} | operands
    return cpos_forecast.parse(
        forecast_block(base=base, years=AFTER_FY2025), doc.replace("__BLOCK__", "")
    )


def test_a_cp2g_block_may_name_the_row_and_period_of_every_base_operand():
    inputs = _named_cp2g(_cp1_doc(TWO_YEARS))
    assert (inputs.base["revenue"].row, inputs.base["revenue"].period) == ("revenue", "FY2025")
    assert inputs.downside_shock is not None  # still CP-2G's block: the shock and cases stay


MUST_NAME = (
    "CP-2G: base revenue must name the `row` label and either the `period` header or the "
    "`column` header it was read from"
)


@pytest.mark.parametrize(
    ("operand", "complaint"),
    [
        (
            _operand("900"),
            "CP-2G: base revenue 900 is not CP-1's cell at row `revenue`, period `FY2025` (1,000)",
        ),
        (
            _operand("1000", "Revenue"),
            "CP-2G: base revenue: no table cell of CP-1 is at row `Revenue`, period `FY2025`",
        ),
        (
            _operand("1000", period="FY2023"),
            "CP-2G: base revenue: no table cell of CP-1 is at row `revenue`, period `FY2023`",
        ),
        ({"amount": "1000", "reason": None}, MUST_NAME),
        ({"amount": "1000", "reason": None, "row": "revenue"}, MUST_NAME),
        (
            {"amount": None, "reason": "unknown", "row": "revenue", "period": "FY2025"},
            "CP-2G: base revenue states no amount, so it names no row, period or column",
        ),
    ],
)
def test_a_named_cp2g_operand_that_is_not_its_cell_is_refused(operand, complaint):
    with pytest.raises(ValueError) as caught:
        _named_cp2g(_cp1_doc(TWO_YEARS), revenue=operand)
    assert str(caught.value) == complaint


def test_a_cp2g_block_naming_some_operands_is_refused_at_the_first_one_missing():
    unnamed = {key: {"amount": BASE[key], "reason": None} for key in ("taxes", "capex")}
    with pytest.raises(ValueError) as caught:
        _named_cp2g(_cp1_doc(TWO_YEARS), **unnamed)
    assert (
        str(caught.value)
        == "CP-2G: base taxes must name the `row` label and either the `period` header or the "
        "`column` header it was read from"
    )


def test_a_named_cp2g_amount_printed_only_in_prose_is_refused():
    doc = _cp1_doc("", head="Basis: revenue 1,234 per annual report\n\n").replace("__BLOCK__", "")
    unnamed = {k: {"amount": v, "reason": None} for k, v in BASE.items()}
    unnamed["revenue"] = {"amount": "1234", "reason": None}
    assert cpos_forecast.parse(forecast_block(base=unnamed), doc)  # printed somewhere: as before
    with pytest.raises(ValueError, match="CP-2G: base revenue: no table cell of CP-1"):
        _named_cp2g(doc, revenue=_operand("1234"))


def test_a_named_cp2g_operand_that_is_not_its_cell_is_sent_back_for_repair():
    cp1 = "| Base | FY2025 |\n| --- | --- |\n" + "\n".join(
        f"| {k} | {printed(k, v)} |" for k, v in BASE.items()
    )
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": cp1.encode()})
    base = {k: _operand(v, k) for k, v in BASE.items()}
    block = {"years": AFTER_FY2025}
    assert cpos_launch._forecast_issues(task, forecast_block(base=base, **block)) == ()
    base["capex"] = _operand("40", "Capex")
    (issue,) = cpos_launch._forecast_issues(task, forecast_block(base=base, **block))
    assert issue == (
        "Forecast inputs: CP-2G: base capex: no table cell of CP-1 is at row `Capex`, period "
        "`FY2025`. Correct the row, period, column or amount of capex; if you cannot, state "
        "capex as missing: amount null, no row, period or column, and the reason."
    )


def test_a_refusal_that_is_not_about_a_base_operand_keeps_the_null_every_driver_line():
    cp1 = "| Base | FY2025 |\n| --- | --- |\n" + "\n".join(
        f"| {k} | {printed(k, v)} |" for k, v in BASE.items()
    )
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": cp1.encode()})
    base = {k: _operand(v, k) for k, v in BASE.items()}
    (issue,) = cpos_launch._forecast_issues(task, forecast_block(base=base, years=[1]))
    assert issue.startswith("Forecast inputs: CP-2G: ") and "base " not in issue.split(". ")[0]
    assert issue.endswith(
        ". Correct the block; if you cannot, set every driver's values to "
        "[null, null, null] and say why in scope_limits."
    )


def test_a_cp2g_block_that_names_its_rows_publishes_their_history(tmp_path, provider, capsys):
    base = {k: _operand(v, k) for k, v in BASE.items()}
    code, out, seen = forecast_run(
        tmp_path, provider, capsys, forecast_block(base=base, years=AFTER_FY2025)
    )
    assert code == 0, seen.err
    assert "Model not published" not in seen.err
    (folder,) = (out / "deliveries").iterdir()
    record = json.loads((folder / "calculation.json").read_text())["history"]
    column = next(c for c in record["columns"] if c["id"] == "FY2025")
    assert column["values"]["revenue"] == {"amount": "1000", "reason": None}
    assert column["values"]["tax_wc"] == {"amount": "30", "reason": None}  # 20 + 10


def test_the_layer1_instruction_asks_for_the_row_and_period_not_for_extra_rows():
    block = cpos_launch.LAYER1_FORECAST_BLOCK
    assert '"row"' in block and '"period"' in block and "exact first-cell text" in block
    assert "Base operands" not in block and "positive magnitude" in block


def test_cp_model_without_cp2g_publishes_a_model_from_cp1s_block(tmp_path, provider, capsys):
    modules = ("CP-1", "CP-MODEL")
    code, out, seen = forecast_run(
        tmp_path,
        provider,
        capsys,
        None,
        modules=modules,
        # A new publication needs the block's unit (D-ORC-016); CP-1 prints `US$m`.
        cp1_block=layer1_block(scale=1, currency="USD"),
        pathway="covenant_refinancing",
    )
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    cp1 = hashlib.sha256((folder / "CP-1.md").read_bytes()).hexdigest()
    assert (folder / "forecast.md").read_bytes() == (folder / "CP-1.md").read_bytes()
    exact = json.loads((folder / "forecast_exact.json").read_text())
    assert exact["consumed"] == {"CP-1.md": cp1}  # no CP-2G handoff was consumed
    assert list(exact["outputs"]) == ["REFERENCE"]  # no case and no shock
    assert "run-rate inputs Financial foundation stated" in exact["scope_limits"][0]
    first = exact["outputs"]["REFERENCE"]["years"][0]  # the hand-written year 1 of the base case
    assert [first[n]["amount"] for n in ("revenue", "ebitda", "fcf", "closing_debt")] == [
        "1050",
        "315",
        "132",
        "550",
    ]
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert completed["cp_forecast_published"] is True and completed["forecast_failure"] is None


def test_cp2gs_block_wins_when_both_modules_state_one(tmp_path, provider, capsys):
    cp1_paths = {**PATHS, "revenue_growth": ("0.50", "0.50", "0.50")}  # would give 1500 in year 1
    cp1_block = layer1_block(
        base_drivers={
            n: {
                "values": list(v),
                "category": "Analyst Interpretation",
                "rationale": "x",
                "limitation": None,
            }
            for n, v in cp1_paths.items()
        }
    )
    code, out, seen = forecast_run(
        tmp_path,
        provider,
        capsys,
        named_forecast_block(),
        modules=("CP-2G", "CP-MODEL"),
        cp1_block=cp1_block,
    )
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    assert (folder / "forecast.md").read_bytes() == (folder / "CP-2G.md").read_bytes()
    exact = json.loads((folder / "forecast_exact.json").read_text())
    assert set(exact["consumed"]) == {"CP-1.md", "CP-2G.md"}
    assert exact["outputs"]["REFERENCE"]["years"][0]["revenue"]["amount"] == "1050"
    assert "DOWNSIDE" in exact["outputs"]
    assert "run-rate" not in exact["scope_limits"][0]


@pytest.mark.parametrize(
    "case",
    [
        (layer1_block(years=[]), "CP-1: forecast inputs: years"),
        (None, "CP-1: needs exactly one `### Forecast inputs (machine-readable)` heading"),
        (legacy_forecast_block(), "CP-1: a layer-1 forecast states no shock and no cases"),
        (
            layer1_block(
                base={k: _operand("1234" if k == "revenue" else v, k) for k, v in BASE.items()}
            ),
            "CP-1: base revenue 1234 is not CP-1's cell at row `revenue`, period `FY2025`",
        ),
        # D-ORC-016, over millions statements: no unit is inferred, so none is published.
        (layer1_block(), "the forecast inputs state no `scale` or `currency`"),
    ],
)
def test_a_bad_layer1_block_withholds_the_model_and_never_rejects_cp1(
    tmp_path: Path,
    provider: typing.Any,
    capsys: pytest.CaptureFixture[str],
    case: tuple[str | None, str],
) -> None:
    cp1_block, reason = case
    code, out, seen = forecast_run(
        tmp_path,
        provider,
        capsys,
        None,
        modules=("CP-1", "CP-MODEL"),
        cp1_block=cp1_block,
        pathway="covenant_refinancing",
    )
    assert code == 0, seen.err  # CP-1 was accepted; the run delivered
    (folder,) = (out / "deliveries").iterdir()
    assert (folder / "delivery.json").is_file() and not (folder / "forecast_exact.json").exists()
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert completed["cp_forecast_published"] is False
    assert reason in completed["forecast_failure"]
    assert f"Model not published: {completed['forecast_failure']}" in seen.err


def test_fresh_layer1_forecast_is_repaired_on_attempt_two_and_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.owners import cpos_launch_prompts

    use_legacy_handoff_contracts(monkeypatch)
    monkeypatch.setattr(
        cpos_launch, "LAYER1_FORECAST_BLOCK", cpos_launch_prompts.LAYER1_FORECAST_BLOCK
    )
    prepared = prepare(
        context_file(tmp_path, "covenant_refinancing"),
        issuer_folder(tmp_path),
        tmp_path / "prepared",
        config="sol-medium",
        cap="15",
        modules=("CP-1", "CP-MODEL"),
        prior="none",
    )
    plan = json.loads(prepared.manifest.read_text())
    plan.update(execution="synthetic", provider_cap_usd="0", max_attempts=2)
    manifest = prepared.directory / "synthetic.json"
    manifest.write_text(json.dumps(plan))
    routes = list(prepared.layout.routes)
    attempts: list[HandoffTask] = []

    def execute(task: HandoffTask) -> bytes:
        context = {
            "module_id": task.module_id,
            "run": task.run.model_dump(mode="json"),
            "sources": {
                name: hashlib.sha256(raw).hexdigest() for name, raw in task.sources.items()
            },
            "handoffs": {
                name: {"sha256": hashlib.sha256(raw).hexdigest()}
                for name, raw in task.handoffs.items()
            },
        }
        block = None
        if task.module_id == "CP-1":
            attempts.append(task)
            unit = {"scale": 1, "currency": "USD"}
            block = layer1_block(years=[], **unit) if task.attempt == 1 else layer1_block(**unit)
        return forecast_answer(context, routes, cp1_block=block).encode()

    out = tmp_path / "out"
    delivery = cpos.run_handoffs(manifest, out, execute=execute, check=checker(prepared.layout))
    assert [task.attempt for task in attempts] == [1, 2]
    pin = cpos_launch_prompts.LAYER1_FORECAST_CHECK_PIN
    assert isinstance(pin, str) and pin.strip() and pin in cpos_launch_prompts.LAYER1_FORECAST_BLOCK
    assert all(pin.encode() in task.instructions for task in attempts)
    feedback = [issue for issue in attempts[1].feedback if issue.startswith("Forecast inputs:")]
    assert len(feedback) == 1 and "years" in feedback[0], attempts[1].feedback
    (completed,) = out.glob("completed-*.json")
    assert json.loads(completed.read_text())["cp_forecast_published"] is True
    assert (delivery.parent / "forecast_exact.json").is_file()


def test_cp1_gets_the_layer_1_block_only_when_the_forecast_lacks_cp2g(tmp_path):
    def instructions(name, pathway, modules=None):
        folder = tmp_path / name
        folder.mkdir()
        prepared = prepare(
            context_file(folder, pathway),
            issuer_folder(folder),
            folder / "out",
            config="sol-medium",
            cap="15",
            modules=modules,
        )
        return prepared, (folder / "out/instructions/CP-1.md").read_text()

    marker = "### Forecast inputs (machine-readable)"
    for name, pathway, modules in (
        ("preset", "earnings_update", None),  # CP-MODEL in the preset, no CP-2G
        ("explicit", "covenant_refinancing", ("CP-1", "CP-MODEL")),
    ):
        prepared, text = instructions(name, pathway, modules)
        before, _, method = text.partition(cpos_launch.METHOD_MARK)
        assert marker in before and marker not in method, name
        assert prepared.plan.publish_forecast is True, name
        assert "CP-MODEL" not in prepared.ordered, name
    prepared, text = instructions("with-2g", "distressed_restructuring")  # CP-2G in the run
    assert marker not in text and prepared.plan.publish_forecast is True
    assert marker in (tmp_path / "with-2g/out/instructions/CP-2G.md").read_text()
    prepared, text = instructions("bare", "earnings_update", ("CP-1",))  # no CP-MODEL, no CP-2G
    assert marker not in text and prepared.plan.publish_forecast is False


def test_no_cp2g_publishes_no_model(tmp_path, provider, capsys):
    code, out, seen = forecast_run(tmp_path, provider, capsys, None, modules=("CP-2A",))
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    assert not {"forecast_exact.json", "calculation.json", "annual.md"} & {
        p.name for p in folder.iterdir()
    }
    receipt = json.loads((folder / "delivery.json").read_text())
    assert "cp_forecast_published" not in receipt
    assert "publish_forecast" not in json.loads((out / "workflow.json").read_text())
    assert (
        json.loads(next(out.glob("completed-*.json")).read_text())["cp_forecast_published"] is False
    )
    assert "Model not published" not in seen.err


def test_model_publish_failure_keeps_the_delivery(tmp_path, provider, capsys, monkeypatch):
    def refuse(cp1, handoff, source="CP-2G", *, history=False):
        raise ValueError("synthetic failure")

    monkeypatch.setattr(cpos_forecast, "model_files", refuse)
    code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0
    (folder,) = (out / "deliveries").iterdir()
    assert (folder / "delivery.json").is_file() and not (folder / "forecast_exact.json").exists()
    assert "Model not published: synthetic failure" in seen.err
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert completed["cp_forecast_published"] is False
    assert completed["forecast_failure"] == "synthetic failure"
    assert f"Delivery: {folder / 'delivery.json'}" in seen.out


@pytest.mark.parametrize(
    ("block", "reason"),
    [
        (None, "needs exactly one `### Forecast inputs (machine-readable)` heading"),
        (
            "### Forecast inputs (machine-readable)\n\nnone\n",
            "`### Forecast inputs (machine-readable)` needs exactly one fenced json block",
        ),
        (
            forecast_block().replace('"1000"', '"1001"', 1),
            "base revenue 1001 is not printed in CP-1",
        ),
        (forecast_block(years=[]), "forecast inputs: years"),
        (
            forecast_block(
                years=[
                    {"year": 2025 + i, "start": "2025-04-01", "end": "2028-03-31"} for i in range(3)
                ]
            ),
            (
                "forecast inputs: (root): Value error, each year must start the day after "
                "the previous one ends"
            ),
        ),
    ],
)
def test_an_invalid_or_missing_inputs_block_is_sent_back_for_repair_naming_why(
    tmp_path, block, reason
):
    """Live run tdg-forecast-004 (2026-11-10): a block delivery cannot parse used to be dropped
    after payment. The in-loop check now asks for a repair, or a declined block."""
    issues = cp2g_check(tmp_path, block)
    assert any(f"Forecast inputs: CP-2G: {reason}" in i for i in issues), issues
    ending = (
        "as missing: amount null, no row, period or column, and the reason."
        if "base " in reason
        else ("[null, null, null] and say why in scope_limits.")
    )
    assert all(i.endswith(ending) for i in issues if i.startswith("Forecast inputs")), issues


def test_without_a_shock_only_the_reference_case_is_published(tmp_path, provider, capsys):
    block = named_forecast_block(downside_shock=None)
    code, out, seen = forecast_run(tmp_path, provider, capsys, block)
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    assert list(json.loads((folder / "forecast_exact.json").read_text())["outputs"]) == [
        "REFERENCE"
    ]


def test_a_new_forecast_run_publishes_the_history_record(tmp_path, provider, capsys):
    code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    assert "history" in json.loads((folder / "calculation.json").read_text())
    (request,) = out.glob("delivery-*.json")
    assert json.loads(request.read_text())["history"] is True


def test_the_forecast_request_does_not_change_the_identity_of_other_plans(
    tmp_path, provider, capsys
):
    """Existing plans keep their identity.json: the flag is not part of it, and a plan without
    CP-2G does not even carry it."""
    code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0, seen.err
    identity = json.loads((out / "identity.json").read_text())
    assert "publish_forecast" not in identity and "forecast" not in identity


def test_the_forecast_instructions_come_before_the_method_block_and_leave_it_unchanged(tmp_path):
    prepared = prepare(
        tmp_path / "context.json"
        if (tmp_path / "context.json").exists()
        else context_file(tmp_path, "distressed_restructuring"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
        modules=("CP-2G",),
    )
    text = (tmp_path / "out/instructions/CP-2G.md").read_text()
    before, _, method = text.partition(cpos_launch.METHOD_MARK)
    assert "### Forecast inputs (machine-readable)" in before
    assert method == cpos_launch.method_text("CP-2G") + "\n"
    other = (tmp_path / "out/instructions/CP-1.md").read_text()
    assert "Forecast inputs" not in other
    assert prepared.plan.publish_forecast is True


UPSIDE = {"revenue_growth": ("0.10", "0.10", "0.10"), "ebitda_margin": ("0.35", "0.35", "0.35")}
DOWNSIDE = {"revenue_growth": ("0", "0", "0"), "dividends": ("0", "0", "0")}


def case_drivers(paths: dict) -> dict:
    return {
        name: {
            "values": list(values),
            "category": "Analyst Interpretation",
            "rationale": "Synthetic case.",
            "limitation": None,
        }
        for name, values in paths.items()
    }


def cased_block(**changes) -> str:
    return named_forecast_block(
        upside_drivers=case_drivers(UPSIDE), downside_drivers=case_drivers(DOWNSIDE), **changes
    )


def test_cp2g_upside_and_downside_drivers_are_computed_as_their_own_cases(
    tmp_path, provider, capsys
):
    """CP-2G's own upside and downside cases are computed from the drivers it changes, the
    rest inherited from base; by the owner ruling of 2026-11-13, which reverses 2026-11-10 on
    this point, CP-2A's shock is applied to CP-2G's downside drivers."""
    code, out, seen = forecast_run(tmp_path, provider, capsys, cased_block())
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    exact = json.loads((folder / "forecast_exact.json").read_text())
    assert sorted(exact["outputs"]) == ["DOWNSIDE", "DOWNSIDE_DRIVERS", "REFERENCE", "UPSIDE"]
    assert exact["downside_basis"] == "downside_drivers"
    for case, shock, paths in (
        ("REFERENCE", None, PATHS),
        ("UPSIDE", None, {**PATHS, **UPSIDE}),
        ("DOWNSIDE_DRIVERS", None, {**PATHS, **DOWNSIDE}),
        ("DOWNSIDE", SHOCK, {**PATHS, **DOWNSIDE}),
    ):
        for year, expected in zip(
            exact["outputs"][case]["years"], key_case(shock, paths), strict=True
        ):
            for name, want in expected.items():
                got = Fraction(year[name]["amount"])
                tolerance = abs(want) * Fraction(1, 10**30) if name in RATIOS else 0
                assert abs(got - want) <= tolerance, (case, year["year"], name)
    names = ("revenue", "ebitda", "interest", "tax_wc", "capex", "cfo", "fcf", "closing_cash")
    up = exact["outputs"]["UPSIDE"]["years"][0]  # hand-written: growth 0.10, margin 0.35
    assert [up[n]["amount"] for n in names] == [
        "1100",
        "385",
        "36",
        "110",
        "44",
        "239",
        "195",
        "225",
    ]
    down = exact["outputs"]["DOWNSIDE_DRIVERS"]["years"][0]  # hand-written: no growth, no dividends
    assert [down[n]["amount"] for n in names] == [
        "1000",
        "300",
        "36",
        "100",
        "40",
        "164",
        "124",
        "174",
    ]
    assert exact["upside_drivers"]["revenue_growth"]["values"] == ["0.10", "0.10", "0.10"]
    assert exact["downside_drivers"]["dividends"]["values"] == ["0", "0", "0"]


def test_without_case_drivers_the_forecast_record_is_unchanged(tmp_path, provider, capsys):
    code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0, seen.err
    (folder,) = (out / "deliveries").iterdir()
    exact = json.loads((folder / "forecast_exact.json").read_text())
    assert sorted(exact["outputs"]) == ["DOWNSIDE", "REFERENCE"]
    assert "upside_drivers" not in exact and "downside_drivers" not in exact


@pytest.mark.parametrize(
    ("changes", "complaint"),
    [
        ({"upside_drivers": {}}, "upside_drivers"),
        ({"downside_drivers": {"ebitda_margin": None}}, "downside_drivers"),
        (
            {"upside_drivers": case_drivers({"ebitda_margin": ("0.48022670", "0.4", "0.4")})},
            "upside_drivers.ebitda_margin",
        ),
        (
            {"upside_drivers": case_drivers({"leverage": ("1", "1", "1")})},
            "upside_drivers.leverage",
        ),
        (
            {"downside_drivers": case_drivers({"dividends": (None, None, None)})},
            "downside_drivers.dividends",
        ),
    ],
)
def test_a_case_override_must_name_a_driver_with_valid_values(changes, complaint):
    with pytest.raises(ValueError) as caught:
        cpos_forecast.parse(forecast_block(**changes), " ".join(BASE.values()))
    assert complaint in str(caught.value)


def test_the_cp2g_instruction_asks_for_the_row_and_period_of_every_base_operand():
    block = cpos_launch.FORECAST_BLOCK
    for words in (
        '"row": "<label>", "period": "<header>"',
        "exact first-cell text",
        "exact header text",
        "of one of the CP-1 handoff's tables",
        "Name the cell of every operand that has an amount by `row` and `period` and nothing else.",
        "positive magnitude",
        "with its sign reversed",
        "is not a cell",
        "under one twelve-month column (`FY2024` or an LTM column;",
        "A balance (debt, cash, undrawn) may be named under a quarter-end column",
        "`Q3 2025`, `H1 2025` or `9M 2025`",
    ):
        assert words in block, words
    assert "copied exactly as CP-1 prints it (outflows as positive magnitudes)" not in block


def test_the_forecast_instructions_ask_for_the_cases_as_driver_overrides():
    block = cpos_launch.FORECAST_BLOCK
    assert "`upside_drivers`" in block and "`downside_drivers`" in block
    assert "only the drivers that differ from base" in block


def test_the_library_lists_the_published_forecast_as_a_model(tmp_path, provider, capsys):
    """The launcher's own refresh builds the library: its real methodology check accepts the
    CP-2G instructions and the Forecast data carries the published figures."""
    code, _, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0 and "Library not updated" not in seen.err
    data = published_models(tmp_path)
    (model,) = (m for m in data["workspace"]["models"] if m["cashflow"] is not None)
    grid = model["cashflow"]
    assert [c["label"] for c in grid["columns"]][-6:] == ["FY2026E", "FY2027E", "FY2028E"] * 2
    assert [c["group"] for c in grid["columns"]][-6::3] == ["Base case", "Downside case"]


def published_models(workspace: Path) -> dict:
    with closing(library_store.open_db(workspace / "library", immutable=True)) as db:
        return {"workspace": {"models": json.loads(library_store.read_meta(db)["models_json"])}}


def test_the_library_shows_every_computed_case_in_order(tmp_path, provider, capsys):
    code, _, seen = forecast_run(tmp_path, provider, capsys, cased_block())
    assert code == 0 and "Library not updated" not in seen.err
    data = published_models(tmp_path)
    (model,) = (m for m in data["workspace"]["models"] if m["cashflow"] is not None)
    grid = model["cashflow"]
    assert [c["group"] for c in grid["columns"]][-6::3] == ["Base case", "Downside case"]
    assert [c["group"] for c in grid["other"]["columns"]][::3] == [
        "Upside",
        "Downside (CP-2G drivers)",
    ]
    revenue = next(r for r in grid["rows"] if r["label"] == "Revenue")
    other = next(r for r in grid["other"]["rows"] if r["label"] == "Revenue")
    assert [c["exact"] for c in other["cells"][:3]] == ["1100", "1210", "1331"]
    assert [c["exact"] for c in other["cells"][3:6]] == ["1000", "1000", "1000"]
    assert [c["exact"] for c in revenue["cells"][-6:-3]] == ["1050", "1092", "1124.76"]
    assert grid["limits"][0].startswith(
        "Every figure is arithmetic over inputs the Forward credit model stated"
    )


def test_a_run_without_cp2g_lists_no_model(tmp_path, provider, capsys):
    code, _, seen = forecast_run(tmp_path, provider, capsys, None, modules=("CP-2A",))
    assert code == 0 and "Library not updated" not in seen.err
    data = published_models(tmp_path)
    assert data["workspace"]["models"] == []


def test_delivery_fails_closed_when_the_pinned_handoff_no_longer_yields_the_forecast(
    tmp_path, provider, capsys
):
    """The publish step fails open; a delivery that asks for the forecast never does."""
    code, out, _ = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0
    manifest = next(out.glob("delivery-*.json"))
    request = DeliveryRequest.model_validate_json(manifest.read_text())
    assert request.forecast is True
    handoff = out / request.handoffs["CP-2G"].path
    handoff.write_text(handoff.read_text().replace('"1000"', '"1001"'))
    with pytest.raises(ValueError, match="Changed handoff: CP-2G"):
        markdown_files(request, out)
    for module in ("CP-1", "CP-2G"):  # the exact files are built from both handoffs, bytes equal
        assert module in request.handoffs


def _deep_run_in_the_library(tmp_path, provider, capsys) -> dict:
    """A SYNTHETIC deep run (fake provider, hand-written handoffs) launched into runs/ through the
    real launcher, delivery and library refresh; returns the library's data."""
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway="deep_credit_assessment")
    argv[argv.index("--out") + 1] = str(tmp_path / "runs" / RUN_ID)
    routes = prepare_routes(tmp_path, "sol-medium", None)
    provider.answer = lambda context: forecast_answer(context, routes, named_forecast_block())
    assert main(argv) == 0
    assert "Library not updated" not in capsys.readouterr().err
    with closing(library_store.open_db(tmp_path / "library", immutable=True)) as db:
        payload = library_store.get_run_payload(db, RUN_ID)
    assert payload is not None
    return {"run": payload["run"], "models": published_models(tmp_path)["workspace"]["models"]}


def test_a_deep_run_is_delivered_and_listed_by_the_library_with_every_module(
    tmp_path, provider, capsys
):
    """Ruling 2026-11-15-pathway-tiers-and-caps. Synthetic handoffs: this proves the wiring from
    the launcher to the library's data, not any analysis."""
    data = _deep_run_in_the_library(tmp_path, provider, capsys)
    deep = PATHWAY_MODULES["deep_credit_assessment"]
    assert_called(provider, deep)
    run = data["run"]
    assert run["pathway"] == "deep_credit_assessment"
    assert run["assessmentScope"] == "standard"
    assert run["publishedAt"].endswith("+00:00")
    held = {code for code, entry in run["modules"].items() if entry.get("outputs")}
    assert held == set(deep)  # all twenty handoffs reach the Modules pages
    (model,) = data["models"]  # the forecast is published: CP-1 and CP-2G ran
    assert model["cashflow"] is not None
    receipt = next((tmp_path / "runs" / RUN_ID / "deliveries").glob("*/delivery.json"))
    delivered = json.loads(receipt.read_text())
    assert "Deep credit assessment" in delivered["scope"]
    assert "Sections not produced: what-changed." in delivered["scope"]  # a first run: no CP-8
    report = ReportView.model_validate_json((receipt.parent / "report-view.json").read_text())
    blocks = tuple(block.block_id for block in report.blocks)
    assert set(FULL_BLOCKS) - {"what-changed"} <= set(blocks) and len(blocks) == 23
    assert {"recovery-by-class", "peer-positioning", "rating-triggers"} <= set(blocks)


def test_a_delivery_without_a_forecast_has_no_forecast_key_in_its_receipt(
    tmp_path, provider, capsys
):
    """Existing deliveries reproduce byte for byte: the key is written only when true."""
    code, out, _ = forecast_run(tmp_path, provider, capsys, None, modules=("CP-2A",))
    assert code == 0
    (folder,) = (out / "deliveries").iterdir()
    assert "cp_forecast_published" not in json.loads((folder / "delivery.json").read_text())
    assert "forecast" not in json.loads(next(out.glob("delivery-*.json")).read_text())


# Copied verbatim from the 2026-11-09 sol-medium run (runs/cpos-tdg-sol-medium-all-001, delivery
# abd687ca...c2baa, CP-2G.md): the model declined to forecast, so every driver is all null.
REAL_DECLINED_BLOCK = (
    Path(__file__).parent / "fixtures/sol_medium_run_2026_11_09/CP-2G-forecast-block.md"
).read_text(encoding="utf-8")


def test_a_handoff_that_declines_to_forecast_gets_one_plain_sentence():
    with pytest.raises(ValueError) as caught:
        cpos_forecast.parse(REAL_DECLINED_BLOCK, "CP-1 prints 7,940")
    assert str(caught.value) == (
        "CP-2G: the handoff gives no forecast drivers, so no forecast was computed "
        "(Blocked interface only: CP-2A is explicitly blocked and supplies no scenario; "
        "no forecast figures are submitted.)"
    )


def test_other_contract_failures_report_a_count_and_at_most_three_issues():
    bad = json.loads(forecast_block().split("```json\n")[1].split("\n```")[0])
    for driver in bad["base_drivers"].values():
        driver["category"] = "analyst_judgment"
    block = forecast_block(base_drivers=bad["base_drivers"])
    with pytest.raises(ValueError) as caught:
        cpos_forecast.parse(block, "CP-1 prints 1000 300 36 20 10 40 194 600 100 50")
    message = str(caught.value)
    assert message.startswith("CP-2G: forecast inputs: 7 problems; first: ")
    assert message.count("category") == 3


def test_a_few_problems_are_listed_whole_without_a_count():
    drivers = json.loads(forecast_block().split("```json\n")[1].split("\n```")[0])["base_drivers"]
    drivers["dividends"]["category"] = "analyst_judgment"
    with pytest.raises(ValueError) as caught:
        cpos_forecast.parse(
            forecast_block(base_drivers=drivers), "1000 300 36 20 10 40 194 600 100 50"
        )
    assert str(caught.value).startswith("CP-2G: forecast inputs: base_drivers.dividends.category: ")
    assert "problems" not in str(caught.value)


def test_the_forecast_instructions_name_every_allowed_category_and_the_value_format():
    from typing import get_args

    from deploy_vii.business_context import Category

    allowed = get_args(Category)
    assert len(allowed) == 4
    for value in allowed:
        assert f"`{value}`" in cpos_launch.FORECAST_BLOCK
    assert "three decimal strings" in cpos_launch.FORECAST_BLOCK
    assert "[null, null, null]" in cpos_launch.FORECAST_BLOCK


def test_the_forecast_instructions_lock_the_entry_values_the_method_would_ask_for():
    """Live run tdg-forecast-001 (2026-11-10): CP-2G declared a blocked forecast because the
    method's entry protocol found no forecast horizon and its helper scripts could not be run."""
    block = cpos_launch.FORECAST_BLOCK
    # The three entry stages of the method (forecast_horizon, base_period, cases) are given.
    assert "[forecast horizon: the three fiscal years after the base period]" in block
    assert "[base period: the current period the context names]" in block
    assert "[cases: base/upside/downside]" in block
    assert "do not ask for them or block the forecast on them" in block
    # The helper scripts are a transport mechanic here, not an analytical gate.
    for script in ("prepare_invocation.py", "validate_handoff.py"):
        assert script in block
    assert "is not a reason to block" in block
    # Owner, 2026-11-10 ("Yes, allow judgment"): run tdg-forecast-002 left every driver null for
    # want of numeric guidance. A driver without guidance is the analyst's labelled judgment,
    # anchored to a stated figure; null is kept for a driver nothing stated can anchor.
    assert "give your own judgment as `Analyst Interpretation`" in block
    assert "anchored to a stated figure" in block
    assert "name the anchor in `rationale`" in block and "in `limitation`" in block
    # Replaced 2026-11-16 (owner: fix all): never one driver null; see test_cpos_facilities.
    assert "Never write null for one driver or year" in block


def test_the_forecast_instructions_cap_driver_values_at_four_decimal_places():
    """Live run tdg-forecast-004 (2026-11-10): three ratios came at 38 decimal places."""
    assert "at most four decimal places" in cpos_launch.FORECAST_BLOCK


def cp2g_check(tmp_path, block):
    """The in-loop check of a CP-2G answer holding `block`, with a CP-1 that prints BASE."""
    prepared, task, context = good_task(tmp_path, "CP-2G", "distressed_restructuring")
    cp1 = _cp1_with_rows({}).encode()  # a table printing BASE, so a named block finds its cells
    task = dataclasses.replace(task, handoffs={"CP-1": cp1})
    context["handoffs"] = {"CP-1": {"sha256": hashlib.sha256(cp1).hexdigest()}}
    routes = list(prepared.plan.layout.routes)
    raw = forecast_answer(context, routes, block).encode()
    return _checked_handoff(task, raw, checker(prepared.layout))


def test_checker_asks_for_repair_of_an_over_precise_driver(tmp_path):
    drivers = json.loads(forecast_block().split("```json\n")[1].split("\n```")[0])["base_drivers"]
    drivers["ebitda_margin"]["values"][0] = "0.48022670025188916876574307304785894207"
    issues = cp2g_check(tmp_path, forecast_block(base_drivers=drivers))
    assert any("ebitda_margin" in i and "Forecast inputs" in i for i in issues), issues


FACILITY_ROW = {
    "name": "Notes",
    "balance": "400",  # CP-1 here prints no 400, so the row is refused
    "fixed_rate_pct": "6.00",
    "spread_pct": None,
    "floor_pct": None,
    "reference_rate": None,
    "annual_amortisation": None,
    "maturity": None,
}


def test_a_facility_refusal_is_told_it_may_write_facilities_as_null(tmp_path):
    """A row that cannot be corrected must not cost the whole forecast: the repair line offers
    dropping `facilities`, not only nulling every driver."""
    (issue,) = cp2g_check(tmp_path, forecast_block(facilities=[FACILITY_ROW]))
    assert issue == (
        "Forecast inputs: CP-2G: facility Notes balance 400 is not printed in CP-1. "
        "Correct the facilities; if you cannot, write `facilities` as null and keep the drivers."
    )


def test_a_scheduled_repayment_refusal_is_told_the_same():
    cp1 = (" ".join(BASE.values()) + " 700 6.00%").encode()
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": cp1})
    row = {**FACILITY_ROW, "balance": "700", "annual_amortisation": "300"}
    (issue,) = cpos_launch._forecast_issues(task, forecast_block(facilities=[row]))
    assert issue == (
        "Forecast inputs: CP-2G: scheduled repayments total 700, more than base debt 600. "
        "Correct the facilities; if you cannot, write `facilities` as null and keep the drivers."
    )


def test_a_schema_refusal_naming_a_facility_key_is_told_to_null_the_drivers():
    """The facilities line is for the refusals `_check_facilities` raises, not for any refusal whose
    path holds a model-written key containing `facilit`."""
    cp1 = " ".join(BASE.values()).encode()
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": cp1})
    (issue,) = cpos_launch._forecast_issues(task, forecast_block(facility_note="x"))
    assert issue.startswith("Forecast inputs: CP-2G: forecast inputs: facility_note")
    assert issue.endswith(
        "Correct the block; if you cannot, set every driver's values to "
        "[null, null, null] and say why in scope_limits."
    )


def test_checker_accepts_a_valid_or_declined_forecast_block(tmp_path):
    assert cp2g_check(tmp_path, named_forecast_block()) == ()
    (tmp_path / "declined").mkdir()
    assert cp2g_check(tmp_path / "declined", REAL_DECLINED_BLOCK) == ()


@pytest.mark.parametrize(
    "values", [[{"low": "0.05"}, None, None], [["0.05"], None, None], "null", [], 5, None]
)
def test_odd_driver_values_end_in_value_error_not_type_error(values):
    drivers = json.loads(forecast_block().split("```json\n")[1].split("\n```")[0])["base_drivers"]
    for driver in drivers.values():
        driver["values"] = [None, None, None]
    drivers["dividends"]["values"] = values
    with pytest.raises(ValueError):
        cpos_forecast.parse(forecast_block(base_drivers=drivers), "1000 300")


def test_a_non_object_driver_ends_in_value_error():
    with pytest.raises(ValueError):
        cpos_forecast.parse(forecast_block(base_drivers={"revenue_growth": 5}), "1000")


def test_no_library_flag_is_accepted_and_defaults_off():
    base = ["--context", "c.json", "--sources", "s", "--config", "sol-medium", "--cap", "20"]
    assert cpos_launch._parser().parse_args(base).no_library is False
    assert cpos_launch._parser().parse_args([*base, "--no-library"]).no_library is True


def test_standing_ruling_lifts_the_pause_for_sol_medium_only():
    ruling = cpos_launch.ROOT / "docs/rulings/2026-11-09-inbox-automation.md"
    check_ruling("sol-medium", ruling)
    with pytest.raises(LivePauseInForce):
        check_ruling("sol-high", ruling)


def test_f_the_entry_writes_its_pid_before_any_check(tmp_path, monkeypatch):
    target = tmp_path / "run.pid"
    monkeypatch.setenv("DEPLOY_WORKFLOW_PID_FILE", str(target))
    with pytest.raises(SystemExit):  # argparse refuses the missing arguments: an early check
        main(["--bogus"])
    assert target.read_text(encoding="utf-8") == str(os.getpid())
    assert [p.name for p in tmp_path.iterdir()] == ["run.pid"]  # no temporary file left


def test_g_an_unwritable_pid_file_stops_the_entry_before_anything_else(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("DEPLOY_WORKFLOW_PID_FILE", str(tmp_path / "missing" / "run.pid"))

    def reached(*_a, **_k):
        raise AssertionError("a step after the PID file ran")

    monkeypatch.setattr(cpos_launch, "check_ruling", reached)
    monkeypatch.setattr(cpos_launch, "prepare", reached)
    assert main(["--bogus"]) != 0  # argparse would have raised SystemExit if it had been reached
    assert capsys.readouterr().err.strip() != ""


def test_h_without_the_variable_no_file_is_written(tmp_path, monkeypatch):
    monkeypatch.delenv("DEPLOY_WORKFLOW_PID_FILE", raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        main(["--bogus"])
    assert list(tmp_path.iterdir()) == []


@pytest.mark.one_width  # calls run_live_handoffs itself, whose default is 1
def test_web_search_follows_the_ruling_and_reaches_only_the_research_module(
    tmp_path, provider, capsys
):
    root = tmp_path / "rulings"
    root.mkdir()
    for name, configs in (("on.md", "sol-medium, web-search"), ("off.md", "sol-medium")):
        lines = (
            "lifts: live-provider-pause",
            "by: user",
            "date: 2026-11-10",
            f"configs: {configs}",
        )
        (root / name).write_text("\n".join(lines) + "\n")
    assert main(launch(tmp_path, "--ruling", str(RULING), pathway="relative_value")) == 0
    assert "Web:      off" in capsys.readouterr().out  # RULING does not list web-search.
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: answer(context, routes)
    manifest = tmp_path / "out/workflow.json"
    layout = HandoffPlan.model_validate_json(manifest.read_bytes()).layout
    searched = {}
    for name in ("on.md", "off.md"):
        provider.searched.clear()
        cpos_launch.run_live_handoffs(
            manifest,
            tmp_path / name,
            ruling=root / name,
            check=checker(layout),
            max_turns=4,
            max_output_tokens=cpos_launch.MAX_OUTPUT_TOKENS,
            rulings_root=root,
        )
        searched[name] = list(provider.searched)
    assert searched == {"on.md": ["CP-DR"], "off.md": []}


@pytest.mark.parametrize("module", sorted(OWNER_HEADERS))
def test_the_instructions_ask_each_owner_for_its_own_chart_table(tmp_path, module):
    prepared, *_ = good_task(tmp_path, module)
    text = (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()
    assert f"`{OWNER_HEADERS[module]}`" in text
    # docs/rulings/2026-11-16-reporting-currency-from-sources.md: CP-2D, CP-3C and CP-4C use the
    # money unit, so the "reported in <unit>" sentence no longer applies to them.
    constrained = module in {"CP-1"}
    assert ("Not supplied: reported in <unit>" in text) is constrained


def test_a_module_with_no_owner_table_is_not_asked_for_one(tmp_path):
    prepared, *_ = good_task(tmp_path, "CP-5", "covenant_refinancing")
    text = (tmp_path / "out" / prepared.plan.instructions["CP-5"].path).read_text()
    assert "Chart data:" not in text


def test_the_bridge_instruction_states_the_opening_closing_and_sign_rules(tmp_path):
    prepared, *_ = good_task(tmp_path, "CP-2D", "covenant_refinancing")
    text = (tmp_path / "out" / prepared.plan.instructions["CP-2D"].path).read_text()
    for phrase in ("first row is the opening", "last row is the closing", "signed", "reconcile"):
        assert phrase in text, phrase


@pytest.mark.parametrize("module", sorted(OWNER_HEADERS))
def test_checker_accepts_each_owner_chart_table(tmp_path, module):
    prepared, task, context = good_task(tmp_path, module)
    raw = answer(context, list(prepared.plan.layout.routes)).encode()
    assert _checked_handoff(task, raw, checker(prepared.layout)) == ()


@pytest.mark.parametrize(
    ("module", "old", "new", "complaint"),
    [
        ("CP-1", "### Chart data: revenue and EBITDA", "### Revenue data", "revenue and EBITDA"),
        ("CP-1", "| FY2023 | 2,100 |", "| FY2023 | 2.1bn |", "2.1bn"),
        ("CP-1", "| 410 | US$m |", "| 410 | EUR m |", "EUR m"),
        ("CP-3C", "| Period | Debt maturing |", "| Year | Debt maturing |", "Period"),
        ("CP-3C", "| FY2026 | 500 | 300 |", "| FY2026 | 500 | 30% |", "30%"),
        ("CP-3C", "| 300 | US$m | Synthetic. |", "| 300 | US$m |  |", "Basis and limitation"),
        ("CP-2D", "### Chart data: liquidity bridge", "### Liquidity bridge", "liquidity bridge"),
        ("CP-2D", "| Step | Amount |", "| Item | Amount |", "Step"),
        ("CP-2D", "| -450 |", "| (450) |", "(450)"),
        ("CP-2D", "| 120 | US$m |", "| 120 | EUR m |", "EUR m"),
        ("CP-2D", "| 120 |", "| Not supplied: not stated |", "Not supplied"),
        ("CP-2D", "| 570 |", "| 560 |", "does not equal"),
        ("CP-2D", "| Debt repayment | -450 | US$m | Synthetic. |", "", "does not equal"),
        (
            "CP-2D",
            "| Free cash flow | 120 | US$m | Synthetic. |",
            "| Free cash flow | 120 | US$m |  |",
            "Basis",
        ),
    ],
)
def test_checker_sends_back_each_malformed_owner_chart_table(tmp_path, module, old, new, complaint):
    prepared, task, context = good_task(tmp_path, module)
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


def bridge_table(*amounts: str, unit: str = "US$m") -> str:
    rows = [f"| Step {i} | {a} | {unit} | Synthetic. |" for i, a in enumerate(amounts)]
    return "\n".join(
        [
            "### Chart data: liquidity bridge",
            "",
            "| Step | Amount | Reporting unit | Basis and limitation |",
        ]
        + ["| --- | --- | --- | --- |", *rows]
    )


def bridge_issues(*amounts: str, unit: str = "US$m") -> tuple[str, ...]:
    table = cpos_launch.OWNER_TABLES["CP-2D"][0]
    # docs/rulings/2026-11-16-reporting-currency-from-sources.md: a USD run's money unit.
    return cpos_launch.chart_issues(bridge_table(*amounts, unit=unit), table, money="US$m")


def test_a_bridge_reconciles_at_the_precision_the_table_states():
    assert bridge_issues("0.1", "0.2", "0.3") == ()  # Decimal, not float: 0.1 + 0.2 is 0.3.
    assert bridge_issues("1,000.5", "-200.25", "800.25") == ()
    assert bridge_issues("1,000", "-1", "999") == ()
    assert bridge_issues("1,000", "-1", "998.9") != ()


def test_a_bridge_needs_an_opening_and_a_closing_row():
    assert any("opening and a closing" in i for i in bridge_issues("900"))


def test_a_bridge_with_every_amount_not_supplied_is_accepted_and_a_mixed_one_is_not():
    gap = "Not supplied: reported in EUR m"
    assert bridge_issues(gap, gap, gap, unit="EUR m") == ()
    mixed = bridge_issues("900", gap, "900")
    assert any("Not supplied" in i for i in mixed), mixed


def add_back_issues(*rows: tuple[str, str]) -> tuple[str, ...]:
    """CP-1's EBITDA bridge from (Amount, Add-Back ID) rows, as the check reads it."""
    table = next(t for t in cpos_launch.OWNER_TABLES["CP-1"] if t.heading.endswith("EBITDA bridge"))
    lines = [f"| Step {i} | {a} | {b} | US$m | Synthetic. |" for i, (a, b) in enumerate(rows)]
    text = "\n".join(
        [
            f"### {table.heading}",
            "",
            "| Step | Amount | Add-Back ID | Reporting unit | Basis and limitation |",
            "| --- | --- | --- | --- | --- |",
            *lines,
        ]
    )
    return cpos_launch.chart_issues(text, table, money="US$m")


NA = "Not applicable"


def test_the_ebitda_bridge_ids_run_from_ab_1_in_row_order():
    assert add_back_issues(("10", NA), ("5", "AB-1"), ("-2", "AB-2"), ("13", NA)) == ()
    assert add_back_issues(("10", NA), ("10", NA)) == ()  # no add-back: opening is closing


def test_every_bad_id_of_a_bridge_is_listed_in_one_review():
    issues = add_back_issues(
        ("10", "AB-1"), ("5", "AB-3"), ("-2", NA), ("1", "AB-10"), ("14", "AB-2")
    )
    assert len(issues) == 5, issues
    assert all("Chart data: EBITDA bridge" in i and "Step " in i for i in issues)


def test_a_stated_bridge_refuses_not_applicable_on_a_middle_row_but_an_all_gap_one_allows_it():
    (issue,) = add_back_issues(("10", NA), ("5", NA), ("15", NA))
    assert "Step 1" in issue and "must be `AB-1`" in issue
    gap = "Not supplied: not stated"
    assert add_back_issues((gap, NA), (gap, NA), (gap, NA)) == ()
    assert add_back_issues((gap, NA), (gap, "AB-1"), (gap, NA)) == ()
    assert add_back_issues((gap, NA), (gap, "AB-2"), (gap, NA))


@pytest.mark.parametrize("short_at", [1, 3])
def test_a_short_bridge_row_gives_only_the_row_length_issue(short_at):
    table = next(t for t in cpos_launch.OWNER_TABLES["CP-1"] if t.heading.endswith("EBITDA bridge"))
    rows = [
        "| Step 0 | 10 | Not applicable | US$m | Synthetic. |",
        "| Step 1 | 5 | AB-1 | US$m | Synthetic. |",
        "| Step 2 | -2 | AB-2 | US$m | Synthetic. |",
        "| Step 3 | 13 | Not applicable | US$m | Synthetic. |",
    ]
    rows[short_at] = f"| Step {short_at} | 1 | US$m | Synthetic. |"
    text = "\n".join(
        [
            f"### {table.heading}",
            "",
            "| Step | Amount | Add-Back ID | Reporting unit | Basis and limitation |",
            "| --- | --- | --- | --- | --- |",
            *rows,
        ]
    )
    (issue,) = cpos_launch.chart_issues(text, table, money="US$m")
    assert "row needs 5 cells" in issue and f"Step {short_at}" in issue


def test_the_id_check_leaves_the_bridge_arithmetic_alone():
    issues = add_back_issues(("10", NA), ("5", "AB-1"), ("14", NA))
    assert len(issues) == 1 and "does not equal the closing" in issues[0]


def test_only_the_cp1_bridge_asks_for_an_add_back_id():
    ids = {
        m: [t.heading for t in tables if t.id_column]
        for m, tables in cpos_launch.OWNER_TABLES.items()
    }
    assert {m: h for m, h in ids.items() if h} == {"CP-1": ["Chart data: EBITDA bridge"]}


def test_a_bridge_check_names_the_stated_and_summed_amounts():
    (issue,) = bridge_issues("900", "-300", "700")
    assert "600" in issue and "700" in issue


@pytest.mark.parametrize(
    ("module", "phrases"),
    [
        ("CP-1", ("issuer-adjusted or house-adjusted", "must not mix durations")),
        ("CP-2D", ("restricted or trapped cash", "uncertain facility access", "own step")),
        ("CP-3C", ("only a suggested path", "double-counting")),
    ],
)
def test_each_owner_table_carries_its_catalogue_guard(tmp_path, module, phrases):
    prepared, *_ = good_task(tmp_path, module)
    text = (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()
    for phrase in phrases:
        assert phrase in text, phrase
    assert "in Basis and limitation" in text


def test_a_bridge_with_a_header_and_no_rows_is_sent_back():
    table = cpos_launch.OWNER_TABLES["CP-2D"][0]
    text = "### Chart data: liquidity bridge\n\n" + synthetic_table(
        "| Step | Amount | Reporting unit | Basis and limitation |"
    )
    assert any("opening and a closing" in i for i in cpos_launch.chart_issues(text, table))


@pytest.mark.parametrize("module", sorted(OWNER_HEADERS))
def test_delivery_presents_each_owner_table_as_a_plain_table_with_its_heading(tmp_path, module):
    """Owner tables are not report charts: delivery lists them as evidence tables, no new chart."""
    prepared, _, context = good_task(tmp_path, module)
    raw = answer(context, list(prepared.plan.layout.routes))
    routes = tuple(r for r in prepared.layout.routes if r.module_id == module)
    blocks = tuple(dict.fromkeys(r.block_id for r in routes))
    own = prepared.layout.model_copy(update={"blocks": blocks, "routes": routes, "front": ()})
    (tmp_path / "h.md").write_text(raw)
    handoff = HandoffInput(path="h.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    request = DeliveryRequest(run=prepared.plan.run, handoffs={module: handoff}, layout=own)
    files = markdown_files(request, tmp_path)
    for heading, table in OWNER_TABLES[module].items():
        listed = [
            e
            for e in json.loads(files["coverage.json"])["modules"][module]
            if e["heading"] == heading
        ]
        assert [(e["kind"], e["blocks"]) for e in listed] == [("table", ["evidence"])]
        assert "report.html" not in files
        view = files["view.json"].decode()
        assert heading in view
        for cell in table.splitlines()[2].strip("|").split("|"):
            assert cell.strip() in view


# ---- Package 2 (2026-11-10): the credit-structure tables. Every value is synthetic.
STRUCTURE_HEADERS = {
    "Chart data: debt stack": DEBT_STACK_HEAD,
    "Chart data: EBITDA bridge": (
        "| Step | Amount | Add-Back ID | Reporting unit | Basis and limitation |"
    ),
    "Chart data: covenant headroom": COVENANT_HEAD,
    "Chart data: rating triggers": TRIGGER_HEAD,
    "Chart data: portfolio limits": LIMITS_HEAD,
}
STRUCTURE_OWNERS = [
    ("CP-1", "Chart data: debt stack"),
    ("CP-1", "Chart data: EBITDA bridge"),
    ("CP-4", "Chart data: covenant headroom"),
    ("CP-2H", "Chart data: rating triggers"),
    ("CP-6", "Chart data: portfolio limits"),
]


def instruction_text(tmp_path: Path, module: str) -> str:
    prepared, *_ = good_task(tmp_path, module)
    return (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()


@pytest.mark.parametrize(("module", "heading"), STRUCTURE_OWNERS)
def test_each_credit_structure_table_is_asked_of_its_owner_with_its_fixed_header(
    tmp_path, module, heading
):
    text = instruction_text(tmp_path, module)
    assert f"`### {heading}`" in text
    assert f"`{STRUCTURE_HEADERS[heading]}`" in text


@pytest.mark.parametrize(
    ("module", "phrases"),
    [
        ("CP-1", ("legal rank", "positive common EBITDA denominator", "enterprise value")),
        ("CP-1", ("do not manufacture", "specified adjusted measure", "reconcile")),
        ("CP-4", ("strictness", "legal compliance opinion", "which side passes")),
        ("CP-2H", ("rating probability", "synthetic-source limitation", "agency")),
        ("CP-6", ("NAV denominator", "invented holdings", "interpretation")),
    ],
)
def test_each_credit_structure_table_carries_its_catalogue_guard(tmp_path, module, phrases):
    text = instruction_text(tmp_path, module)
    for phrase in phrases:
        assert phrase in text, phrase


@pytest.mark.parametrize(("module", "heading"), STRUCTURE_OWNERS)
def test_checker_accepts_each_credit_structure_table(tmp_path, module, heading):
    prepared, task, context = good_task(tmp_path, module)
    raw = answer(context, list(prepared.plan.layout.routes))
    assert heading in raw
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()


@pytest.mark.parametrize(
    ("module", "old", "new", "complaint"),
    [
        ("CP-1", "| Facility | Ranking |", "| Tranche | Ranking |", "Facility"),
        ("CP-1", "| Senior notes | 2 |", "| Senior notes | senior |", "Ranking"),
        (
            "CP-1",
            "| Senior secured term loan | 1 |",
            "| Senior secured term loan | 3 |",
            "rank order",
        ),
        ("CP-1", "| 1 | Yes |", "| 1 | Maybe |", "Secured"),
        ("CP-1", "| 1,200 |", "| 1.2bn |", "1.2bn"),
        ("CP-1", "| 800 | 4.0 | US$m |", "| 800 | 4.0 | EUR m |", "EUR m"),
        ("CP-1", "| 800 | 4.0 | US$m | Synthetic. |", "| 800 | 4.0 | US$m |  |", "Basis"),
        ("CP-1", "| 430 |", "| 440 |", "does not equal"),
        ("CP-4", "| Test | Threshold |", "| Covenant | Threshold |", "Test"),
        ("CP-4", "| 5.0 | 4.2 |", "| 5.0x | 4.2 |", "5.0x"),
        ("CP-4", "| Passes at or below |", "| Under |", "Direction"),
        ("CP-4", "| 0.8x |", "|  |", "Headroom"),
        (
            "CP-4",
            "| x | Synthetic. |\n| Interest",
            "|  | Synthetic. |\n| Interest",
            "Reporting unit",
        ),
        ("CP-2H", "| Passes below |", "| Passes sometimes |", "Direction"),
        ("CP-6", "| 5.0 |", "| 5% |", "5%"),
        ("CP-6", "| 3.0 | 4.0 |", "| 3.0 | 0.04 bn |", "0.04 bn"),
    ],
)
def test_checker_sends_back_each_malformed_credit_structure_table(
    tmp_path, module, old, new, complaint
):
    prepared, task, context = good_task(tmp_path, module)
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new, 1).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


def test_the_debt_stack_instruction_keeps_leverage_out_of_the_money_unit(tmp_path):
    text = instruction_text(tmp_path, "CP-1")
    assert "(Amount) are plain numbers in the money unit" in text
    assert "Cumulative leverage is a plain number in the unit its rule states" in text
    assert "(Amount, Cumulative leverage) are plain numbers in the money unit" not in text


# ---- Package 3 (2026-11-10): the comparison tables. Every value is synthetic.
COMPARISON_OWNERS = [
    ("CP-1B", "Chart data: prior and current results"),
    ("CP-1B", "Chart data: margin and KPI changes"),
    ("CP-1C", "Chart data: peer range — percent metrics"),
    ("CP-1C", "Chart data: peer range — multiples"),
    ("CP-3D", "Chart data: yield against maturity"),
]


@pytest.mark.parametrize(("module", "heading"), COMPARISON_OWNERS)
def test_each_comparison_table_is_asked_of_its_owner(tmp_path, module, heading):
    assert f"`### {heading}`" in instruction_text(tmp_path, module)


@pytest.mark.parametrize(
    ("module", "phrases"),
    [
        ("CP-1B", ("Pair only compatible quantities", "comparable perimeter", "percent panel")),
        ("CP-1B", ("percentage-point change", "not worked out here", "one pair")),
        ("CP-1C", ("excluded peers", "never zero", "settled observations")),
        ("CP-1C", ("do not calendarise", "multiples stay out of the percent table", "Peer count")),
        ("CP-3D", ("never mixed", "YTM, discount margin and spread", "source class")),
    ],
)
def test_each_comparison_table_carries_its_catalogue_guard(tmp_path, module, phrases):
    text = instruction_text(tmp_path, module)
    for phrase in phrases:
        assert phrase in text, phrase


@pytest.mark.parametrize(
    ("module", "old", "new", "complaint"),
    [
        ("CP-1B", "| 2,100 |", "| 2.1bn |", "2.1bn"),
        ("CP-1B", "| Measure | Prior period |", "| Item | Prior period |", "Measure"),
        (
            "CP-1B",
            "| Not supplied: not stated | US$m |",
            "| Not supplied: not stated | EUR m |",
            "one Reporting unit",
        ),
        ("CP-1B", "| 19.5 | FY2024 |", "| 19.5 | |", "Current period"),
        ("CP-1C", "| 12.0 | 18.5 | 26.0 |", "| 30.0 | 18.5 | 26.0 |", "order"),
        ("CP-1C", "| 7 | % |", "| seven | % |", "seven"),
        ("CP-1C", "| 2.5 | 3.4 | 5.1 |", "| 2.5 | 3.4 | 5.1x |", "5.1x"),
        ("CP-3D", "| 2028-06-15 |", "| June 2028 |", "June 2028"),
        ("CP-3D", "| 2028-06-15 |", "| 2028-02-31 |", "2028-02-31"),
        ("CP-3D", "| 6.4 |", "| 6.4% |", "6.4%"),
        ("CP-3D", "| 2028-06-15 |", "| 2024-01-01 |", "is before Quote date"),
        ("CP-1C", "| 7 | % |", "| -3 | % |", "whole number"),
        ("CP-1C", "| 7 | % |", "| 2.5 | % |", "whole number"),
        ("CP-3D", "| +310 bp |", "|  |", "Spread"),
        ("CP-3D", "| Dealer quote | % | Synthetic. |", "|  | % | Synthetic. |", "Source class"),
    ],
)
def test_checker_sends_back_each_malformed_comparison_table(tmp_path, module, old, new, complaint):
    prepared, task, context = good_task(tmp_path, module)
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new, 1).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


@pytest.mark.parametrize(
    ("module", "old", "new"),
    [
        ("CP-3D", "| 2028-06-15 |", "| Not supplied: no maturity stated |"),
        ("CP-1C", "| 12.0 | 18.5 | 26.0 |", "| Not supplied: none | 18.5 | 26.0 |"),
    ],
)
def test_a_stated_gap_is_accepted_for_a_maturity_date_and_for_a_peer_bound(
    tmp_path, module, old, new
):
    prepared, task, context = good_task(tmp_path, module)
    raw = answer(context, list(prepared.plan.layout.routes)).replace(old, new, 1)
    assert new in raw and _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()


# ---- Package 4 (2026-11-10): recovery by class and the value allocation waterfalls. Synthetic.
RECOVERY = "Chart data: recovery by class"
SCENARIO_THREE = "Chart data: value allocation \u2014 scenario 3"


def test_each_recovery_table_is_asked_of_cp_4c_and_only_supplied_scenarios_are(tmp_path):
    text = instruction_text(tmp_path, "CP-4C")
    for heading in (RECOVERY, ALLOCATION_ONE, ALLOCATION_TWO, SCENARIO_THREE):
        assert f"`### {heading}`" in text
    assert text.count("only if the handoff supplies") == 2  # Scenarios 2 and 3, not 1.


@pytest.mark.parametrize(
    "phrases",
    [
        (
            "never worked out here",
            "Recovery %",
            "only as the method caps it",
            "entity and collateral",
        ),
        (
            "not a complete multi-entity waterfall",
            "do not invent an absent downside or stress case",
        ),
        ("Scenario identity", "first row is the enterprise value", "no legal pool order"),
        ("last row is the value not distributed", "Available value", "negative change"),
    ],
)
def test_the_recovery_tables_carry_their_catalogue_guard(tmp_path, phrases):
    text = instruction_text(tmp_path, "CP-4C")
    for phrase in phrases:
        assert phrase in text, phrase


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        ("| 90 |", "| 90% |", "90%"),
        ("| 1,200 | 1,080 |", "| 1.2bn | 1,080 |", "1.2bn"),
        ("| Class | Scenario |", "| Tranche | Scenario |", "Class"),
        ("| Senior secured | Base |", "| Senior secured |  |", "Scenario"),
        ("| 120 | 15 | US$m |", "| 120 | 15 | % |", "one Reporting unit"),
        ("| -1,080 |", "| -1,070 |", "does not equal"),
        ("| Value not distributed | 700 |", "| Value not distributed | 0 |", "does not equal"),
        (
            "| Senior secured distribution | -1,080 | US$m | Synthetic. |\n",
            "",
            "does not equal",
        ),
        ("| Enterprise value | 2,000 |", "| Enterprise value | 2bn |", "2bn"),
        ("| Step | Amount |", "| Item | Amount |", "Step"),
    ],
)
def test_checker_sends_back_each_malformed_recovery_table(tmp_path, old, new, complaint):
    prepared, task, context = good_task(tmp_path, "CP-4C")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new, 1).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


def allocation_spec(scenario: int):
    return next(
        t for t in cpos_launch.OWNER_TABLES["CP-4C"] if t.heading.endswith(f"scenario {scenario}")
    )


def test_an_unsupplied_scenario_is_not_required_but_the_first_is():
    absent = "### Findings\n\nNo table."
    assert cpos_launch.chart_issues(absent, allocation_spec(2)) == ()
    assert cpos_launch.chart_issues(absent, allocation_spec(3)) == ()
    assert cpos_launch.chart_issues(absent, allocation_spec(1)) != ()


def test_a_scenario_table_that_is_present_is_checked_even_when_optional():
    # docs/rulings/2026-11-16-reporting-currency-from-sources.md: a USD run's money unit.
    text = f"### {ALLOCATION_TWO}\n\n" + synthetic_table(
        ALLOCATION_HEAD, "| Enterprise value | 1 | US$m | S. |"
    )
    assert any(
        "opening and a closing" in i
        for i in cpos_launch.chart_issues(text, allocation_spec(2), money="US$m")
    )


def test_a_scenario_with_every_amount_not_supplied_is_accepted():
    gap = "Not supplied: no valuation row"
    text = f"### {ALLOCATION_ONE}\n\n" + synthetic_table(
        ALLOCATION_HEAD,
        f"| Enterprise value | {gap} | US$m | S. |",
        f"| Value not distributed | {gap} | US$m | S. |",
    )
    assert cpos_launch.chart_issues(text, allocation_spec(1)) == ()


@pytest.mark.parametrize(
    "heading",
    [
        "Chart data: value allocation - scenario 2",
        "Chart data: value allocation \u2013 scenario 2",
        "chart data: Value Allocation \u2014  Scenario 2",
    ],
)
def test_a_misheaded_optional_scenario_is_sent_back_naming_the_exact_heading(heading):
    text = f"### {heading}\n\n" + synthetic_table(
        ALLOCATION_HEAD,
        "| Enterprise value | 1 | US$m | S. |",
        "| Value not distributed | 1 | US$m | S. |",
    )
    (issue,) = cpos_launch.chart_issues(text, allocation_spec(2))
    assert f"`### {ALLOCATION_TWO}`" in issue


def test_the_exact_heading_and_an_absent_one_are_not_a_misheading():
    absent = "### Chart data: value allocation \u2014 scenario 1\n\nx"
    assert cpos_launch.chart_issues(absent, allocation_spec(2)) == ()


def test_a_recovery_table_with_more_than_three_scenarios_is_sent_back():
    head = RECOVERY_HEAD
    rows = [f"| Senior | S{n} | 10 | 5 | 50 | US$m | S. |" for n in range(4)]
    text = f"### {RECOVERY}\n\n" + synthetic_table(head, *rows)
    spec = next(t for t in cpos_launch.OWNER_TABLES["CP-4C"] if t.heading == RECOVERY)
    assert any("at most 3" in i for i in cpos_launch.chart_issues(text, spec))
    assert cpos_launch.chart_issues(text.replace(rows[-1], ""), spec) == ()


# ---- Package 5 (2026-11-10): the calendar lanes. Every value is synthetic.
def event_spec(module: str):
    heading = f"Events: {EVENT_LANES[module][0]}"
    return next(t for t in cpos_launch.OWNER_TABLES[module] if t.heading == heading)


def event_text(module: str, *rows: str) -> str:
    return f"### Events: {EVENT_LANES[module][0]}\n\n" + synthetic_table(EVENT_HEAD, *rows)


def event_issues(*rows: str, module: str = "CP-1A") -> tuple[str, ...]:
    return cpos_launch.chart_issues(event_text(module, *rows), event_spec(module))


@pytest.mark.parametrize("module", sorted(EVENT_LANES))
def test_every_lane_owner_is_asked_for_its_event_table_with_its_guard(tmp_path, module):
    lane, guard = EVENT_LANES[module]
    if module in OWNER_PATHWAY or module in COVENANT_MODULES:
        prepared, *_ = good_task(tmp_path, module)
        text = (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()
    else:  # CP-2E is in no pathway: only an explicit --modules run reaches it.
        text = cpos_launch._selector(event_spec(module))
    assert f"`### Events: {lane}`" in text and f"`{EVENT_HEAD}`" in text
    assert guard in text and "YYYY-Qn" in text and "Not supplied: <reason>" in text


@pytest.mark.parametrize("module", sorted(EVENT_LANES))
def test_a_good_event_table_is_accepted_for_each_lane(module):
    assert event_issues(*EVENT_ROWS, module=module) == ()


@pytest.mark.parametrize(
    ("row", "complaint"),
    [
        (
            "| 2025-03 | day | 2024-11-07 | E | S | Src | R |",
            "Event date `2025-03` must be YYYY-MM-DD",
        ),
        ("| 2025-02-30 | day | 2024-11-07 | E | S | Src | R |", "must be YYYY-MM-DD"),
        ("| 2025-03-31 | month | 2024-11-07 | E | S | Src | R |", "must be YYYY-MM"),
        ("| 2025-13 | month | 2024-11-07 | E | S | Src | R |", "must be YYYY-MM"),
        ("| 2025-Q5 | quarter | 2024-11-07 | E | S | Src | R |", "must be YYYY-Qn"),
        ("| 2025-Q2 | year | 2024-11-07 | E | S | Src | R |", "must be YYYY"),
        ("| 2025 | week | — | E | S | Src | R |", "Date precision `week` must be one of"),
        ("| 2025-03-31 | day | May 2025 | E | S | Src | R |", "Published `May 2025`"),
        ("| 2025-03-31 | day | 2025-02-30 | E | S | Src | R |", "Published `2025-02-30`"),
        ("| 2025-03-31 | day | 2024-11-07 | | S | Src | R |", "Event is blank"),
        (
            "| 2025-03-31 | day | 2024-11-07 | E | S | Not supplied: none | R |",
            "Source is blank or not",
        ),
        (
            "| Not supplied: undated | day | 2024-11-07 | E | S | Src | R |",
            "Event date is blank or not",
        ),
    ],
)
def test_a_malformed_event_row_is_sent_back(row, complaint):
    issues = event_issues(EVENT_ROWS[0], row)
    assert any(complaint in i for i in issues), issues


# Published is the date of the publication the row is taken from (checker-loop-3, corrected). The
# 2033 maturity is taken from the FY2024 annual report, whose own date is 2024-11-07.
TEN_K_ROW = (
    "| 2033-06-15 | day | {} | 2033 senior secured notes mature | Scheduled \u2014 maturity "
    "| Annual report FY2024, p.145 | Wall |"
)


def test_the_instructions_for_an_events_module_state_the_published_rule():
    text = cpos_launch._selector(event_spec("CP-3"))
    assert "date of the publication the row is taken from" in text
    assert "only when that document states no date" in text


def test_a_published_equal_to_the_event_date_is_accepted_for_a_cited_document():
    row = (
        "| 2025-03-31 | day | 2025-03-31 | Results | Historical \u2014 released | 8-K p.1 | Wall |"
    )
    assert event_issues(row) == ()


def test_the_week_row_with_a_dash_is_refused_for_both_its_precision_and_its_published():
    issues = event_issues("| 2025 | week | \u2014 | E | S | Src | R |")
    assert any("Date precision `week` must be one of" in i for i in issues), issues
    assert any("Published `\u2014`" in i and "Not supplied: <reason>" in i for i in issues), issues


@pytest.mark.parametrize(
    "cell",
    [
        "\u2014",
        "-",
        "Not stated",
        "",
        " ",
        "n/a",
        "TBC",
        "Not supplied:",
        "Not supplied:   ",
        "07/11/2024",
        "2024-11-7",
        "November 7, 2024",
        "2024-11",
        "2024-02-30",
    ],
)
def test_a_published_that_is_not_a_date_or_a_reasoned_gap_is_refused_once_with_the_forms(cell):
    issues = event_issues(TEN_K_ROW.format(cell))
    assert len(issues) == 1 and "Not supplied: <reason>" in issues[0], issues


@pytest.mark.parametrize(
    "cell", ["2024-11-07", "2033-06-15", "Not supplied: the memo states no date"]
)
def test_a_published_date_or_a_reasoned_gap_is_accepted(cell):
    assert event_issues(TEN_K_ROW.format(cell)) == ()


def test_an_event_table_of_only_not_supplied_is_valid_and_a_mixed_one_is_not():
    gap = "Not supplied: the handoff states no dated event"
    assert event_issues(f"| {gap} |" + f" {gap} |" * 6) == ()
    assert event_issues(f"| {gap} |" + f" {gap} |" * 6, EVENT_ROWS[0]) != ()
    assert event_issues(f"| {gap} | day | 2024-11-07 | E | S | Src | R |") != ()


def test_an_event_table_needs_its_exact_header_and_a_row():
    wrong = "### Events: Legal\n\n" + synthetic_table(
        EVENT_HEAD.replace("Event date", "Date"), EVENT_ROWS[0]
    )
    assert any(
        "needs the table headed" in i for i in cpos_launch.chart_issues(wrong, event_spec("CP-4"))
    )
    assert any("at least one row" in i for i in event_issues())
    assert any(
        "Add `### Events: Legal`" in i for i in cpos_launch.chart_issues("x", event_spec("CP-4"))
    )


@pytest.mark.parametrize("heading", ["events: legal", "Events:  Legal", "EVENTS: LEGAL"])
def test_a_misheaded_event_table_is_sent_back_naming_the_exact_heading(heading):
    text = f"### {heading}\n\n" + synthetic_table(EVENT_HEAD, EVENT_ROWS[0])
    (issue,) = cpos_launch.chart_issues(text, event_spec("CP-4"))
    assert "`### Events: Legal`" in issue and heading in issue


def test_the_checker_sends_back_a_handoff_with_a_bad_event_precision(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-4")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert "| 2025-Q3 | quarter |" in raw
    bad = raw.replace("| 2025-Q3 | quarter |", "| 2025-Q3 | day |", 1)
    issues = _checked_handoff(task, bad.encode(), checker(prepared.layout))
    assert any("must be YYYY-MM-DD" in issue for issue in issues), issues
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()


@pytest.mark.parametrize(
    ("status", "ok"),
    [
        ("Historical — completed", True),
        ("Scheduled — due", True),
        ("Scenario — modelled downgrade trigger", True),
        ("Scheduled", False),
        ("Scheduled - due", False),
        ("Expected — due", False),
        ("scheduled — due", False),
        ("Scenario — ", False),
    ],
)
def test_an_event_status_starts_with_its_kind_and_a_dash(status, ok):
    issues = event_issues(f"| 2025-03-31 | day | 2024-11-07 | E | {status} | Src | R |")
    assert (issues == ()) is ok, issues
    assert ok or any("Status" in i for i in issues), issues


def test_a_published_date_equal_to_the_event_date_is_accepted_when_the_document_is_cited():
    # An 8-K or an earnings release is published on its event date: that is a legitimate row, so
    # the old refusal is gone (owner ruling, T1 follow-up). The instruction states the rule.
    assert (
        event_issues("| 2025-03-31 | day | 2025-03-31 | E | Scheduled — due | 8-K p.1 | R |") == ()
    )
    assert event_issues("| 2025-03-31 | day | 2025-03-30 | E | Scheduled — due | Src | R |") == ()
    assert event_issues("| 2025-03 | month | 2025-03-31 | E | Scheduled — due | Src | R |") == ()


def test_a_period_table_unit_and_second_table_get_the_same_advice():
    spec = cpos_launch.OWNER_TABLES["CP-1"][0]
    head = PERIOD_HEAD.format("Revenue | Adjusted EBITDA")
    row = "| FY2024 | 100 | 20 | {} | Basis. |"
    heading = f"### {spec.heading}\n\n"
    issues = cpos_launch.chart_issues(
        heading + synthetic_table(head, row.format("US$m; per year")), spec, money="US$m"
    )
    assert len(issues) == 2  # one per number cell, as before
    assert all("must be exactly `US$m`" in i and "Basis and limitation" in i for i in issues)
    other = cpos_launch.chart_issues(
        heading + synthetic_table(head, row.format("EUR m")), spec, money="US$m"
    )
    assert len(other) == 2 and all("write `Not supplied: reported in EUR m`" in i for i in other)
    second = "| Other | Date |\n| --- | --- |\n| x | 2024-10-18 |"
    text = heading + synthetic_table(head, row.format("US$m")) + "\n" + second
    (two,) = cpos_launch.chart_issues(text, spec, money="US$m")
    assert "a second table under this heading: give it its own ### heading" in two


def test_the_event_rules_say_record_once_and_the_status_kinds():
    text = cpos_launch._selector(event_spec("CP-2H"))
    assert "Record each event once, in the lane of the module that owns it" in text
    assert "another module refers to it in Credit relevance" in text
    assert "`Historical`, `Scheduled` or `Scenario`" in text


# ---- Package 6 (2026-11-10): the node/edge maps. Every value is synthetic.
def map_spec(heading: str):
    module = MAPS[heading][0]
    return next(t for t in cpos_launch.OWNER_TABLES[module] if t.heading == heading)


def map_issues(heading: str, *rows: str) -> tuple[str, ...]:
    text = f"### {heading}\n\n" + synthetic_table(EDGE_HEAD, *rows)
    return cpos_launch.chart_issues(text, map_spec(heading))


@pytest.mark.parametrize("heading", sorted(MAPS))
def test_every_map_owner_is_asked_for_its_edge_table_with_its_vocabulary_and_guard(heading):
    _, types, guards = MAPS[heading]
    text = cpos_launch._selector(map_spec(heading))
    assert f"`### {heading}`" in text and f"`{EDGE_HEAD}`" in text
    assert all(t in text for t in types) and all(g in text for g in guards)
    assert "Not supplied: <reason>" in text and "Basis and limitation" not in text


@pytest.mark.parametrize("heading", sorted(MAPS))
def test_a_good_edge_table_is_accepted_and_an_edge_type_outside_the_vocabulary_is_sent_back(
    heading,
):
    _, types, _ = MAPS[heading]
    good = [f"| A | rel | {t} | B | Src |" for t in types]
    assert map_issues(heading, *good) == ()
    (issue,) = map_issues(heading, "| A | rel | Weighted | B | Src |")
    assert "Edge type `Weighted` must be one of" in issue
    assert any("Edge type" in i for i in map_issues(heading, "| A | rel | ownership | B | Src |"))


def test_an_edge_table_of_only_not_supplied_is_valid_and_a_mixed_or_blank_one_is_not():
    heading = "Map: stress scenario"
    gap = "Not supplied: no scenario stated"
    assert map_issues(heading, f"| {gap} |" + f" {gap} |" * 4) == ()
    assert map_issues(heading, f"| {gap} |" + f" {gap} |" * 4, "| A | r | Assumption | B | S |")
    assert any("From is blank" in i for i in map_issues(heading, "| | r | Assumption | B | S |"))
    assert any(
        "Evidence is blank" in i for i in map_issues(heading, "| A | r | Assumption | B | |")
    )
    assert any("at least one row" in i for i in map_issues(heading))


def test_an_edge_table_needs_its_exact_header_and_a_misheaded_one_names_the_heading():
    heading = "Map: legal entities"
    wrong = f"### {heading}\n\n" + synthetic_table(EDGE_HEAD.replace("From", "Source"), "")
    assert any(
        "needs the table headed" in i for i in cpos_launch.chart_issues(wrong, map_spec(heading))
    )
    missing = cpos_launch.chart_issues("x", map_spec(heading))
    assert any(f"Add `### {heading}`" in i for i in missing)
    near = "### map: Legal entities\n\n" + synthetic_table(
        EDGE_HEAD, "| A | r | Ownership | B | S |"
    )
    (issue,) = cpos_launch.chart_issues(near, map_spec(heading))
    assert f"`### {heading}`" in issue


def test_the_cp4_map_rules_say_the_narrow_registers_alone_do_not_make_a_graph():
    for heading in ("Map: legal entities", "Map: intercreditor"):
        assert "narrow registers alone do not establish" in map_spec(heading).rules


@pytest.mark.parametrize("dash", ["—", "-", "–"])
def test_a_dash_is_not_edge_evidence_and_is_sent_back(dash):
    issues = map_issues("Map: stress scenario", f"| A | r | Assumption | B | {dash} |")
    assert any("Evidence" in i and "names its source" in i for i in issues), issues


# ---- Package 8 (2026-11-10): one "states none" escape for every row table. Synthetic values.
ROW_SPECS = [
    t for tables in cpos_launch.OWNER_TABLES.values() for t in tables if t.columns and not t.bare
]
NONE_GAP = "Not supplied: the handoff states none"


def none_text(spec, *, unit: str = "US$m", basis: str = "Synthetic.") -> str:
    header = cpos_launch._chart_header(spec)
    cells = [NONE_GAP] * (len(header) - 2) + [unit, basis]
    return f"### {spec.heading}\n\n" + synthetic_table(
        "| " + " | ".join(header) + " |", "| " + " | ".join(cells) + " |"
    )


@pytest.mark.parametrize("spec", ROW_SPECS, ids=lambda s: s.heading)
def test_every_row_table_accepts_one_all_gap_row_as_the_module_stating_none(spec):
    assert cpos_launch.chart_issues(none_text(spec), spec) == ()
    assert cpos_launch._selector(spec).count("states none") == 1


@pytest.mark.parametrize("spec", ROW_SPECS, ids=lambda s: s.heading)
def test_an_all_gap_row_still_states_its_unit_and_basis_and_is_not_mixed_with_real_rows(spec):
    assert cpos_launch.chart_issues(none_text(spec, basis=""), spec)
    assert cpos_launch.chart_issues(none_text(spec, unit=""), spec)
    mixed = none_text(spec)
    row = mixed.splitlines()[-1].replace(NONE_GAP, "x", 1)
    assert cpos_launch.chart_issues(mixed + "\n" + row, spec)


def test_a_debt_stack_left_with_no_ranked_facility_may_state_none():
    spec = next(t for t in ROW_SPECS if t.heading == "Chart data: debt stack")
    assert cpos_launch.chart_issues(none_text(spec), spec) == ()
    assert "left out" in spec.rules and "states none" in cpos_launch._selector(spec)


DEBT_UNIT_ROW = "| Term loan | 1 | Yes | 1871 | 4.72 | {} | Equal rank. |"


def debt_stack_issues(*rows: str) -> tuple[str, ...]:
    spec = next(t for t in ROW_SPECS if t.heading == "Chart data: debt stack")
    text = "### Chart data: debt stack\n\n" + synthetic_table(DEBT_STACK_HEAD, *rows)
    return cpos_launch.chart_issues(text, spec, money="US$m")


def test_a_unit_that_starts_with_the_chart_unit_is_told_to_keep_only_the_unit():
    (issue,) = debt_stack_issues(DEBT_UNIT_ROW.format("US$m; leverage in times"))
    assert "must be exactly `US$m`" in issue and "Basis and limitation" in issue
    assert "Not supplied" not in issue


def test_a_real_other_unit_keeps_the_gap_advice_and_the_issue_count():
    (issue,) = debt_stack_issues(DEBT_UNIT_ROW.format("EUR m"))
    assert "write `Not supplied: reported in EUR m`" in issue
    two = debt_stack_issues(
        DEBT_UNIT_ROW.format("US$m; leverage in times"), DEBT_UNIT_ROW.format("US$m; x")
    )
    assert len(two) == 2


@pytest.mark.parametrize(
    "unit",
    [
        "US$m / EUR m",
        "US$m; EUR amounts",
        "US$m (GBP)",
        "US$m (ILS)",
        "US$m; TWD amounts",
        "US$m / AED m",
        "US$m (SAR)",
    ],
)
def test_a_unit_cell_naming_another_currency_keeps_the_gap_advice(unit):
    (issue,) = debt_stack_issues(DEBT_UNIT_ROW.format(unit))
    assert f"write `Not supplied: reported in {unit}`" in issue
    assert "must be exactly" not in issue


@pytest.mark.parametrize(
    "unit", ["US$m (LTM)", "US$m; PIK interest accrued", "US$m, RCF drawn only", "US$m (TTM basis)"]
)
def test_a_three_letter_acronym_after_the_unit_is_not_another_currency(unit):
    (issue,) = debt_stack_issues(DEBT_UNIT_ROW.format(unit))
    assert "must be exactly `US$m`" in issue
    assert "Not supplied" not in issue


def test_a_second_table_under_one_heading_is_named_not_reported_as_malformed_rows():
    second = (
        "| Transaction-only balance | Date | Amount | Unit | Basis | Source |\n"
        "| --- | --- | ---: | --- | --- | --- |\n"
        "| Pro forma gross debt | 2024-10-18 | 25230.5 | USD millions | C29 | p.63 |"
    )
    spec = next(t for t in ROW_SPECS if t.heading == "Chart data: debt stack")
    first = DEBT_UNIT_ROW.format("US$m")
    text = (
        "### Chart data: debt stack\n\n" + synthetic_table(DEBT_STACK_HEAD, first) + "\n" + second
    )
    (issue,) = cpos_launch.chart_issues(text, spec, money="US$m")
    assert "a second table under this heading: give it its own ### heading" in issue
    assert "needs 7 cells" not in issue


def test_a_repeated_class_and_scenario_row_is_sent_back_but_a_repeated_class_is_not():
    spec = next(t for t in ROW_SPECS if t.heading == RECOVERY)
    one = "| Senior | Base | 100 | 50 | 50 | US$m | S. |"
    other = "| Senior | Downside | 100 | 20 | 20 | US$m | S. |"
    duplicate = f"### {RECOVERY}\n\n" + synthetic_table(RECOVERY_HEAD, one, one)
    assert any("Senior" in i and "twice" in i for i in cpos_launch.chart_issues(duplicate, spec))
    distinct = f"### {RECOVERY}\n\n" + synthetic_table(RECOVERY_HEAD, one, other)
    assert cpos_launch.chart_issues(distinct, spec) == ()


def test_a_user_reminder_status_the_cp6_guard_names_is_accepted_and_a_lookalike_is_not():
    row = "| 2026-01-15 | day | 2024-11-07 | Review | {} | Analyst note | Review date |"
    for status in ("User reminder", "User reminder — due"):
        assert event_issues(row.format(status), module="CP-6") == (), status
    for status in ("User reminders", "user reminder", "User reminder -"):
        assert event_issues(row.format(status), module="CP-6"), status
    guard = cpos_launch.EVENT_LANES["CP-6"][1]
    assert "labelled `User reminder` in Status" in guard


def test_the_currency_sentence_is_sent_only_with_a_unit_constraint():
    sentence = "reported in <unit>"
    for spec in ROW_SPECS:
        # CP-1's money tables state the money unit in the check block instead (C1).
        sent = bool(spec.chart_unit) and spec.chart_unit != cpos_launch.MONEY
        assert (sentence in cpos_launch._selector(spec)) is sent, spec.heading
    # docs/rulings/2026-11-16-reporting-currency-from-sources.md: no owner table is a fixed-unit
    # bridge now (they take the money unit); a ratio table still carries the sentence.
    ratio = cpos_launch.OwnerTable("Chart data: leverage", ("Total debt / EBITDA",), "x")
    assert sentence in cpos_launch._selector(ratio)


def test_the_value_allocation_rules_are_sent_once_to_their_module(tmp_path):
    text = instruction_text(tmp_path, "CP-4C")
    assert text.count("Scenario identity is the label of its source valuation row") == 1


@pytest.mark.parametrize("module", ["CP-1A", "CP-4"])
def test_shared_edge_rules_are_sent_once_per_module(tmp_path, module):
    text = instruction_text(tmp_path, module)
    assert text.count(cpos_launch.EDGE_RULES) == 1


# --- module_options reach CP-3 and CP-6 -------------------------------------------------------


def context_with_options(tmp_path: Path, **options: object) -> Path:
    path = context_file(tmp_path, "portfolio_decision")
    if options:
        data = json.loads(path.read_text())
        data["module_options"] = options
        path.write_text(json.dumps(data))
    return path


def test_the_chosen_cp3_mode_and_deep_debate_reach_their_instructions(tmp_path):
    prepared = prepare(
        context_with_options(tmp_path, cp3_mode="single_name_rv", cp6_deep_debate=True),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="20",
    )
    cp3 = (prepared.directory / "instructions/CP-3.md").read_text()
    cp6 = (prepared.directory / "instructions/CP-6.md").read_text()
    assert "The user selected the execution mode Single-Name RV" in cp3
    assert "Deep Debate Mode is ON" in cp6
    assert "Deep Debate Mode is ON" not in cp3


def test_without_options_the_instructions_carry_neither_block(tmp_path):
    prepared = prepare(
        context_with_options(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="20",
    )
    for path in (prepared.directory / "instructions").glob("*.md"):
        text = path.read_text()
        assert "The user selected the execution mode" not in text, path.name
        assert "Deep Debate Mode is ON" not in text, path.name


def test_options_only_change_the_instruction_they_name(tmp_path):
    texts = {}
    for name, options in (("plain", {}), ("chosen", {"cp3_mode": "clo_screening"})):
        base = tmp_path / name
        base.mkdir()
        prepared = prepare(
            context_with_options(base, **options),
            issuer_folder(base),
            base / "out",
            config="sol-medium",
            cap="20",
        )
        texts[name] = {
            p.name: p.read_text() for p in (prepared.directory / "instructions").glob("*.md")
        }
    assert texts["plain"].keys() == texts["chosen"].keys()
    changed = {n for n in texts["plain"] if texts["plain"][n] != texts["chosen"][n]}
    assert changed == {"CP-3.md"}


# --- the offline document reading on its own --------------------------------------------------


def test_read_documents_gives_what_prepare_gives(tmp_path):
    folder = issuer_folder(tmp_path)
    reading = cpos_launch.read_documents(folder)
    prepared = prepare(
        context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="20"
    )
    assert reading.documents == prepared.documents and reading.documents
    assert reading.ignored == prepared.ignored


def test_read_documents_lists_a_skipped_file_and_refuses_an_empty_one(tmp_path):
    folder = tmp_path / "mixed"
    folder.mkdir()
    (folder / "a.txt").write_text("Net sales were 100.")
    (folder / "deck.ppt").write_bytes(b"OLE2")
    (folder / "_notes.txt").write_text("private")
    reading = cpos_launch.read_documents(folder)
    assert reading.ignored == ("_notes.txt", "deck.ppt")
    assert [d["source"] for d in reading.documents] == ["a.txt"]
    assert sorted(p.name for p in folder.iterdir()) == ["_notes.txt", "a.txt", "deck.ppt"]
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "blank.txt").write_text("")
    with pytest.raises(LaunchRefused, match="blank.txt"):
        cpos_launch.read_documents(empty)


@pytest.mark.parametrize(
    ("mode", "label"),
    [
        ("clo_screening", "CLO Screening"),
        ("single_name_rv", "Single-Name RV"),
        ("capital_structure_rv", "Capital-Structure RV"),
        ("watchlist_monitoring", "Watchlist Monitoring"),
    ],
)
def test_each_cp3_mode_names_its_label(tmp_path, mode, label):
    prepared = prepare(
        context_with_options(tmp_path, cp3_mode=mode),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="20",
    )
    cp3 = (prepared.directory / "instructions/CP-3.md").read_text()
    assert f"The user selected the execution mode {label} (source" in cp3


def test_cp3_labels_cover_exactly_the_modes_the_context_allows():
    assert set(cpos_launch.CP3_MODE_LABELS) == set(typing.get_args(Cp3Mode)) - {""}


def test_instruction_states_the_reader_voice_rulings(tmp_path):
    texts = all_texts(tmp_path)
    for module, text in texts.items():
        head = text.partition(cpos_launch.METHOD_MARK)[0]
        assert "begins exactly `Not assessable: `" in head, module
        assert 'must not use the words "not assessable"' in head, module
    prose = next(t for m, t in texts.items() if m not in DATA_MODULE_IDS)
    head = prose.partition(cpos_launch.METHOD_MARK)[0]
    for phrase in (
        (
            "eighth-point 3-decimal bond coupons such as `6.375%`, `6.000%`, `5.875%`, `7.125%` "
            "are permitted"
        ),
        (
            "Every figure in a reader passage must also appear in the handoff's tables or "
            "`## Calculations` with the same sign, unit and scale."
        ),
        "the `[Insufficient Information]` tag belongs in tables only",
        (
            "A reader amount may be rounded (`$29.5bn` or `€29.5bn` where a table holds "
            "`29,544` in `USD millions` or `EUR millions`), and so may ratios"
        ),
        "while full exact figures stay in tables and `## Calculations`",
        "basis points, percentage points, pp, times, notch(es), day(s), week(s)",
        "does not belong in a reader sentence",
        "- No limitation changes the conclusions of <plain module name>.",
        "column headed `ID` or ending ` ID`",
        "exact table header with one row stating not assessable",
        "govern over the reader layer's table rules (6 columns and 8 body rows)",
        "Start it with a word, not a figure or a symbol",
        "on one line",
    ):
        assert phrase in head, phrase


def test_checker_rejects_a_reader_number_the_handoff_does_not_hold(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-4")
    raw = answer(context, list(prepared.plan.layout.routes))
    wrong = raw.replace("cover is thin at 3.1x", "leverage is 9.87x")
    issues = _checked_handoff(task, wrong.encode(), checker(prepared.layout))
    assert any(i.startswith("Fidelity check, line ") and '"9.87x"' in i for i in issues)
    assert not any("Prose check 9" in i for i in issues)


# Live run, TransDigm as of 2024-09-30 (2026-11-16): CP-1D's bullet and calculation rows, exact.
# 22,967 / 3,871 = 5.9331 and 22,967 / 4,088 = 5.6181, so the effect is 0.315x; no calculation
# gives 0.39x, which only the note in D44's Result cell writes.
CP1D_STOCK_BULLET = (
    "- Stock and deferred compensation is challenged, not accepted: it is genuinely non-cash, but "
    "it is the largest add-back at USD 217 million, recurs in every period and is part of the "
    "compensation cost of the business. The cash-flow reconciliation confirms the non-cash "
    "character, so it does not affect the cash test. It does affect leverage, because the restated "
    "figure is an earnings measure; carrying it at nil in the supported figure lifts pro forma net "
    "leverage by about 0.39x on its own relative to an add-back view."
)
CP1D_STOCK_ROWS = (
    "| ID | Calculation | Inputs | Result | Period and unit | Source |\n"
    "|---|---|---|---|---|---|\n"
    "| D43 | Quality-adjusted EBITDA accepting stock compensation | 3871 + 217 | 4088 "
    "| FY2024, USD millions | calculation D1 |\n"
    "| D44 | Stock compensation effect on pro forma net leverage "
    "| 5.9331 − 22967 / 4088 (5.6181) "
    "| 0.3150 (about 0.39x measured against the 5.50x issuer basis less other items; see note) "
    "| FY2024 pro forma, x | calculation D43 |"
)


def cp1d_stock_handoff(tmp_path, bullet: str, rows: str):
    """A CP-1D answer with `bullet` in Key findings and `rows` after its Calculations table."""
    prepared, task, context = good_task(tmp_path, "CP-1D")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert "### Key findings\n\n" in raw and "\n\n## Gaps" in raw
    raw = raw.replace("### Key findings\n\n", f"### Key findings\n\n{bullet}\n\n", 1)
    raw = raw.replace("\n\n## Gaps", f"\n\n{rows}\n\n## Gaps", 1)
    return _checked_handoff(task, raw.encode(), checker(prepared.layout))


def test_checker_sends_back_a_prose_figure_held_only_in_a_note_inside_a_table_cell(tmp_path):
    issues = cp1d_stock_handoff(tmp_path, CP1D_STOCK_BULLET, CP1D_STOCK_ROWS)
    assert any(i.startswith("Fidelity check, line ") and '"0.39x"' in i for i in issues), issues


def test_checker_accepts_a_prose_figure_the_table_states_as_its_value(tmp_path):
    bullet = CP1D_STOCK_BULLET.replace("about 0.39x", "about 0.32x")
    note = "0.3150 (about 0.39x measured against the 5.50x issuer basis less other items; see note)"
    assert note in CP1D_STOCK_ROWS
    issues = cp1d_stock_handoff(tmp_path, bullet, CP1D_STOCK_ROWS.replace(note, "0.3150 (0.32x)"))
    assert not any("0.32x" in i or "0.39x" in i for i in issues), issues
    assert not any(i.startswith("Fidelity check") for i in issues), issues


def test_high_modules_outside_the_run_are_refused(tmp_path, capsys):
    assert main([*launch(tmp_path), "--modules", "CP-4", "--high-modules", "CP-1A"]) == 2
    assert "CP-1A" in capsys.readouterr().err


def test_high_modules_are_refused_when_the_config_already_runs_high(tmp_path, capsys):
    argv = [*launch(tmp_path), "--high-modules", "CP-4"]
    argv[argv.index("sol-medium")] = "sol-high"
    assert main(argv) == 2
    assert "--high-modules" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_balanced_and_high_modules_together_are_refused_before_any_folder(tmp_path, capsys):
    argv = [*launch(tmp_path), "--balanced", "--high-modules", "CP-4"]
    assert main(argv) == 2
    assert "--balanced" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_balanced_is_refused_when_the_config_already_runs_high(tmp_path, capsys):
    argv = [*launch(tmp_path), "--balanced"]
    argv[argv.index("sol-medium")] = "sol-high"
    assert main(argv) == 2
    assert "--balanced needs a config whose model allows high" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_balanced_is_refused_when_the_model_lacks_high(tmp_path, capsys):
    argv = [*launch(tmp_path), "--balanced"]
    argv[argv.index("sol-medium")] = "deepseek-max"
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "--balanced needs a config whose model allows high" in err
    assert "--high-modules" not in err
    assert not (tmp_path / "out").exists()


def test_balanced_sends_high_to_the_balanced_modules_in_the_run_only(tmp_path, capsys):
    assert main([*launch(tmp_path), "--balanced", "--modules", "CP-4"]) == 0
    out = capsys.readouterr().out
    assert "Effort:   high for CP-4; medium otherwise" in out


def test_balanced_with_no_balanced_module_in_the_run_prints_no_effort_line(tmp_path, capsys):
    assert main([*launch(tmp_path), "--balanced", "--modules", "CP-1"]) == 0
    assert "Effort:" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        (("--high-modules", "CP-4"), {"CP-4": "high"}),
        (
            ("--balanced",),
            {"CP-1A": "high", "CP-2": "high", "CP-2A": "high", "CP-3C": "high", "CP-4": "high"},
        ),
        ((), {}),
    ],
)
def test_an_accepted_run_hands_its_effort_map_to_run_live_handoffs(
    tmp_path, monkeypatch, copilot_ruling, flags, expected
):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    seen = {}

    def fake_run(manifest, directory, **kwargs):
        seen.update(kwargs)
        return directory / "delivery.json"

    monkeypatch.setattr(cpos_launch, "run_live_handoffs", fake_run)
    argv = copilot_argv(
        tmp_path, "copilot-sol-medium", "--live", "--ruling", str(copilot_ruling), *flags
    )
    assert main(argv) == 0
    assert seen["effort_by_module"] == expected


def test_run_live_handoffs_hands_the_effort_map_to_the_executor(tmp_path, monkeypatch):
    from deploy_workflow.model import handoff
    from deploy_workflow.owners import cpos

    seen = {}

    class Stop(Exception):
        pass

    def executor(*args, **kwargs):
        seen.update(kwargs)
        raise Stop

    monkeypatch.setattr(handoff, "HandoffExecutor", executor)
    monkeypatch.setattr(cpos, "live_adapter_for", lambda *a, **k: object())
    prepare(
        context_file(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    with pytest.raises(Stop):
        cpos.run_live_handoffs(
            tmp_path / "out/workflow.json",
            tmp_path / "live",
            ruling=RULING,
            check=lambda *_: (),
            effort_by_module={"CP-4": "high"},
        )
    assert seen["effort_by_module"] == {"CP-4": "high"}


@pytest.mark.parametrize(
    ("pathway", "cap", "ceiling"),
    [
        ("lite_credit_assessment", "25", 20),
        ("custom", "51", 50),
        ("lite_credit_assessment", "15", None),
        ("credit_snapshot", "25", None),
        ("custom", None, None),
    ],
)
def test_live_execution_enforces_the_pathway_ceiling(tmp_path, monkeypatch, pathway, cap, ceiling):
    from deploy_workflow.owners import cpos

    custom = pathway == "custom"
    prepared = prepare(
        context_file(tmp_path, pathway),
        issuer_folder(tmp_path),
        tmp_path / "prepared",
        config="copilot-sol-medium",
        cap=None if custom else "15",
        modules=("CP-1",) if custom else None,
    )
    plan = json.loads(prepared.manifest.read_text())
    if cap is not None:
        plan["provider_cap_usd"] = cap
    prepared.manifest.write_text(json.dumps(plan))

    def adapter(*args, **kwargs):
        raise LookupError("adapter reached")

    monkeypatch.setattr(cpos, "live_adapter_for", adapter)
    expected = pytest.raises(LookupError, match="adapter reached")
    if ceiling is not None:
        expected = pytest.raises(ValueError, match=rf"{pathway}.*{ceiling}")
    with expected:
        cpos.run_live_handoffs(
            prepared.manifest,
            prepared.directory,
            ruling=RULING,
            check=checker(prepared.layout),
            approved_cap_usd=prepared.plan.provider_cap_usd if custom and cap is None else None,
        )


def test_credit_screening_resume_reads_the_legacy_ceiling_without_authorizing_it(tmp_path):
    from deploy_workflow.owners import cpos
    from deploy_workflow.run_start import submissions

    prepared = prepare(
        context_file(tmp_path, "credit_screening"),
        issuer_folder(tmp_path),
        tmp_path / "retained",
        config="copilot-sol-medium",
        cap="10",
    )
    plan = json.loads(prepared.manifest.read_text())
    plan["provider_cap_usd"] = "20"
    raw = json.dumps(plan)
    prepared.manifest.write_text(raw)

    old_plan = submissions._read_old_plan(prepared.manifest.parent)
    assert old_plan.provider_cap_usd == Decimal(20)
    with pytest.raises(ValueError, match=r"credit_screening.*10"):
        cpos.HandoffPlan.model_validate_json(raw)


def test_run_live_handoffs_refuses_unverifiable_signal_archive_but_keeps_legacy_reader(
    tmp_path, monkeypatch
):
    from datetime import date

    from deploy_workflow.model import handoff
    from deploy_workflow.owners import cpos
    from deploy_workflow.owners.cpos import make_signal_story_search
    from deploy_workflow.research.weblookup import Refused, RunScope, WebLookup
    from deploy_workflow.signal import store as signal_store

    class ExecutorCaptured(Exception):
        pass

    seen = {}

    def capture_executor(*_args, **kwargs):
        seen.update(kwargs)
        raise ExecutorCaptured

    monkeypatch.setattr(handoff, "HandoffExecutor", capture_executor)
    monkeypatch.setattr(cpos, "live_adapter_for", lambda *_args, **_kwargs: object())
    signal = tmp_path / "signal"
    signal.mkdir()
    with closing(sqlite3.connect(signal / "signal.db")) as conn:
        conn.executescript(
            """
            CREATE TABLE sources (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE stories (id INTEGER PRIMARY KEY, source_id INTEGER, title TEXT,
                link TEXT, published_at TEXT, summary TEXT);
            INSERT INTO sources VALUES (1, 'Local archive');
            INSERT INTO stories VALUES (1, 1, 'Northbridge prior financing',
                'https://wire.example/legacy', '2025-04-01', 'The company refinanced.');
            """
        )

    prepare(
        with_case_kind(context_file(tmp_path), "public"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
    )
    with pytest.raises(ExecutorCaptured):
        cpos.run_live_handoffs(
            tmp_path / "out/workflow.json",
            tmp_path / "live",
            ruling=RULING,
            check=lambda *_: (),
            environ={},
            signal_root=tmp_path,
        )

    legacy_reader = make_signal_story_search(tmp_path)
    assert legacy_reader is not None
    assert legacy_reader("Northbridge", date(2025, 6, 30), 10)[0]["link"] == (
        "https://wire.example/legacy"
    )
    lookup = WebLookup(
        RunScope(tmp_path / "research", date(2025, 6, 30), "CP-DR"),
        seen["lookup_runtime"],
    )
    result = lookup.signal_search("Northbridge")
    assert isinstance(result, Refused)
    assert result.reason.startswith("signal_archive_unavailable:")

    modern_root = tmp_path / "modern"
    with closing(signal_store.open_db(modern_root)):
        pass
    verified_reader = make_signal_story_search(modern_root, require_authority=True)
    assert verified_reader is not None
    assert verified_reader("Northbridge", date(2025, 6, 30), 10) == []


def test_unreadable_signal_archive_is_reported_by_cpdr_tool(tmp_path, caplog) -> None:
    from datetime import date

    from test_handoff_loop import task

    from deploy_workflow.model.handoff import HOST_WEB_SEARCH_RULES, ModuleTools
    from deploy_workflow.owners.cpos import make_signal_story_search
    from deploy_workflow.owners.cpos_launch_prompts import CPDR_TWO_PASS_BLOCK
    from deploy_workflow.research.weblookup import RunScope, Runtime, WebLookup

    signal_dir = tmp_path / "signal"
    signal_dir.mkdir()
    (signal_dir / "signal.db").write_text("This local copy is incomplete.\n")
    signal_search = make_signal_story_search(tmp_path, require_authority=True)
    assert signal_search is not None
    lookup = WebLookup(
        RunScope(tmp_path / "research", date(2025, 6, 30), "CP-DR"),
        Runtime(signal_search=signal_search),
    )
    module_dir = tmp_path / "module"
    module_dir.mkdir()
    tools = ModuleTools(
        task(),
        module_dir,
        lambda *_: (),
        tmp_path / "events",
        lookup=lookup,
        lookup_dir=tmp_path / "research",
    )

    caplog.set_level("WARNING")
    assert tools.call("signal_search", {"query": "Northbridge"}) == (
        "ERROR: signal_archive_unavailable: local Signal archive cannot be read"
    )
    assert any(
        "signal_search could not verify the local archive" in record.getMessage()
        for record in caplog.records
    )
    for prompt in (HOST_WEB_SEARCH_RULES, CPDR_TWO_PASS_BLOCK):
        assert "ERROR: signal_archive_unavailable:" in prompt
        assert "handoff limitations" in prompt
    assert "continue with web_search and sec_efts_search" in HOST_WEB_SEARCH_RULES
    assert "continue with web/SEC and state it in handoff limitations" in CPDR_TWO_PASS_BLOCK


def test_the_service_standing_ruling_lists_web_search_so_runs_from_the_page_search():
    from deploy_workflow.inbox.startup import STANDING_RULING
    from deploy_workflow.owners.cpos import web_search_ruled

    assert not web_search_ruled(STANDING_RULING)  # standing Copilot route has no OpenAI grant
    assert not web_search_ruled(RULING)  # historical ruling lists only the config


def test_cp2g_is_told_how_to_state_facilities(tmp_path):
    _, texts = all_instructions(tmp_path, modules=("CP-0", "CP-1", "CP-2A", "CP-2G"))
    head = texts["CP-2G"].partition(cpos_launch.METHOD_MARK)[0]
    for word in (
        "`facilities`",
        "1.25 times base debt",
        "drawn principal",
        "fixed_rate_pct",
        "spread_pct",
        "floor_pct",
        "reference_rate",
        "annual_amortisation",
        "maturity",
        "exactly as CP-1 prints",
        "% sign",
        '"0.04"',
    ):
        assert word in head
    assert "`facilities`" not in texts["CP-1"]


def test_web_search_is_ruled_for_openai_configs_only(monkeypatch, tmp_path):
    # The standing ruling lists web-search and both providers' configs; search is OpenAI's tool.
    from deploy_workflow.owners.cpos import web_search_run

    grant = historical_search_ruling(tmp_path, monkeypatch)
    assert web_search_run("sol-medium", grant) is True
    assert web_search_run("opus-medium", grant) is False
    assert web_search_run("opus-high", grant) is False
    assert web_search_run("sol-medium", RULING) is False  # this ruling lists no web-search
    assert web_search_run("sol-medium", None) is False


def test_a_claude_run_under_a_ruling_that_lists_web_search_runs_with_search_off(
    tmp_path, monkeypatch
):
    from deploy_workflow.model import handoff
    from deploy_workflow.owners import cpos

    seen: dict[str, object] = {}

    class Stop(Exception):
        pass

    def recording(*args, **kwargs):
        seen["web_search"] = kwargs["web_search"]
        raise Stop

    monkeypatch.setattr(handoff, "HandoffExecutor", recording)
    monkeypatch.setattr(cpos, "live_adapter_for", lambda *args: object())
    monkeypatch.setattr(cpos, "_require_live_route", lambda config: None)
    monkeypatch.setattr(cpos, "_release", lambda adapter, executor: None)
    prepared = prepare(
        context_file(tmp_path),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="opus-medium",
        cap="15",
        modules=("CP-DR",),
    )
    ruling = historical_search_ruling(tmp_path, monkeypatch)
    for config, searching in (("opus-medium", False), ("sol-medium", True)):
        with pytest.raises(Stop):
            cpos.run_live_handoffs(
                prepared.manifest,
                tmp_path / config,
                ruling=ruling,
                check=lambda *_: (),
                config=config,
                environ={},
            )
        assert seen["web_search"] is searching


def test_a_claude_launch_says_search_is_off_and_holds_no_search_fee(tmp_path, capsys, monkeypatch):
    ruling = historical_search_ruling(tmp_path, monkeypatch, configs="opus-medium", grant=True)
    argv = launch(tmp_path, "--modules", "CP-DR", "--ruling", str(ruling))
    argv[argv.index("sol-medium")] = "opus-medium"
    with_case_kind(tmp_path / "context.json", "public")
    plain = prepare(
        tmp_path / "context.json",
        tmp_path / "issuer",
        tmp_path / "probe",
        config="opus-medium",
        cap="15",
        modules=("CP-DR",),
    )
    argv[argv.index("--cap") + 1] = str(plain.hold + Decimal("0.05"))  # a 0.16 fee would not fit
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "Web:      off: web search is offered on GPT Sol only, not on this config" in out
    assert "CP-DR searches the web" not in out


STANDING = ROOT / "docs/rulings/2026-11-11-run-start-submit.md"  # sol and opus configs


@pytest.mark.parametrize("config", ["copilot-opus-medium", "copilot-sol-medium"])
def test_the_copilot_launch_uses_the_model_output_limit(
    tmp_path, monkeypatch, config, copilot_ruling
):
    # A real run (tdg-proof-snapshot-opus-001, CP-4) lost its write_handoff call: Anthropic spends
    # thinking tokens out of the output limit, so 7,431 thinking plus the handoff did not fit in
    # 32,000 and the stream stopped on max_tokens inside the tool call. Anthropic configs ask for
    # 64,000; every other config keeps 32,000.
    seen = {}
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(key, "not-a-real-key")

    def capture(*args, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("stop before any provider call")

    monkeypatch.setattr(cpos_launch, "run_live_handoffs", capture)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    argv = copilot_argv(tmp_path, config, "--live", "--ruling", str(copilot_ruling))
    argv[argv.index("--config") + 1] = config
    main(argv)
    assert seen["max_output_tokens"] == 32000


def test_the_offline_hold_follows_the_larger_anthropic_output_limit(tmp_path, monkeypatch):
    # Opus output costs USD 20 per million tokens, so the 32,000 extra output tokens add exactly
    # 32,000 x 20 / 1,000,000 = USD 0.64 to the hold; the input part does not move.
    context, folder = context_file(tmp_path), issuer_folder(tmp_path)

    def hold(config: str, out: str) -> Decimal:
        return prepare(
            context, folder, tmp_path / out, config=config, cap="15", modules=("CP-4",)
        ).hold

    now = hold("opus-medium", "now")
    sol = hold("sol-medium", "sol")
    monkeypatch.setattr(cpos_launch, "output_limit", lambda config: 32000)
    assert now - hold("opus-medium", "old") == Decimal("0.64")
    assert hold("sol-medium", "sol-old") == sol


# --- a refusal quotes at most 80 characters of the block's text; the cell check is exact ---------
def test_a_refusal_quotes_a_long_row_and_period_cut_to_80_characters():
    doc = _cp1_doc(TWO_YEARS)
    long_row, long_period = "revenue" + "x" * 200_000, "FY" + "y" * 200_000
    with pytest.raises(ValueError) as caught:
        _named_cp2g(doc, revenue=_operand("1000", long_row, "FY2025"))
    message = str(caught.value)
    assert len(message) < 400
    assert message == (
        f"CP-2G: base revenue: no table cell of CP-1 is at row `{long_row[:77]}...`, "
        "period `FY2025`"
    )
    with pytest.raises(ValueError) as caught:
        _named_cp2g(doc, revenue=_operand("1000", "revenue", long_period))
    assert str(caught.value) == (
        f"CP-2G: base revenue: no table cell of CP-1 is at row `revenue`, "
        f"period `{long_period[:77]}...`"
    )


def test_a_refusal_quotes_a_long_cell_text_cut_to_80_characters():
    cell = "(" + "9" * 200 + ")"
    doc = _cp1_doc(f"| Metric | FY2025 |\n| --- | --- |\n| revenue | {cell} |")
    with pytest.raises(ValueError) as caught:
        _named_cp2g(doc, revenue=_operand("1000"))
    assert str(caught.value) == (
        "CP-2G: base revenue 1000 is not CP-1's cell at row `revenue`, period `FY2025` "
        f"({cell[:77]}...)"
    )


@pytest.mark.parametrize(
    ("key", "printed_cell", "amount"),
    [
        ("interest", "(45.00000000000000000000000000001)", "45"),  # 31 digits: abs() would round
        ("capex", "45.00000000000000000000000000001", "45"),
        ("wc", "45.00000000000000000000000000001", "-45"),  # the reversed sign rounds too
        ("ebitda", "45.00000000000000000000000000001", "45"),
    ],
)
def test_a_cell_of_more_than_28_digits_is_not_rounded_into_agreement(key, printed_cell, amount):
    doc = _cp1_doc(f"| Metric | FY2025 |\n| --- | --- |\n| {key} | {printed_cell} |", key=key)
    with pytest.raises(ValueError) as caught:
        _named_cp2g(doc, **{key: _operand(amount, key)})
    assert str(caught.value).startswith(
        f"CP-2G: base {key} {amount} is not CP-1's cell at row `{key}`, period `FY2025`"
    )


@pytest.mark.parametrize("name", ["", "   ", "**", " ` ` ", "_*_"])
@pytest.mark.parametrize("which", ["row", "period"])
def test_a_row_or_period_that_is_blank_once_plain_is_refused_as_unnamed(name, which):
    operand = _operand("1000") | {which: name}
    with pytest.raises(ValueError, match=re.escape(MUST_NAME)):
        _named_cp2g(_cp1_doc(TWO_YEARS), revenue=operand)


# --- the whole-branch review's fixes: the repair line, bounded cell lists, the surviving mutants --
OPERAND_END = "as missing: amount null, no row, period or column, and the reason."
FACILITY_END = "write `facilities` as null and keep the drivers."
BLOCK_END = "[null, null, null] and say why in scope_limits."


def _repair_issues(block: str, cp1: str) -> tuple[str, ...]:
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": cp1.encode()})
    return cpos_launch._forecast_issues(task, block)


def _named_base(**changes):
    base = {k: _operand(v, k) for k, v in BASE.items()}
    return base | changes


def _cp1_with_rows(rows: dict[str, str], extra: str = "") -> str:
    body = "\n".join(f"| {rows.get(k, k)} | {printed(k, v)} |" for k, v in BASE.items())
    return f"| Base | FY2025 |\n| --- | --- |\n{body}\n{extra}"


@pytest.mark.parametrize(
    ("key", "amount", "row"),
    [
        ("undrawn", "51", "Revolving credit facility"),  # CP-1's cell is 50
        ("undrawn", "51", "Undrawn committed facilities"),
        ("debt", "601", "Debt after scheduled repayments"),
        ("revenue", "1001", "Guidance gives no forecast drivers"),
    ],
)
def test_the_repair_line_of_a_refused_operand_is_chosen_by_the_refusal_not_the_quoted_row(
    key, amount, row
):
    cp1 = _cp1_with_rows({key: row})
    block = forecast_block(base=_named_base(**{key: _operand(amount, row)}))
    (issue,) = _repair_issues(block, cp1)
    assert issue.endswith(OPERAND_END)
    assert (
        f"Correct the row, period, column or amount of {key}; if you cannot, state {key} " in issue
    )


def test_an_operand_refusal_quoting_the_liquidity_chart_header_gets_the_operand_line():
    chart = (
        "\n| Period | Cash | Undrawn committed facilities | Reporting unit |\n"
        "| --- | --- | --- | --- |\n| FY2025 | 100 | 50 | US$m |\n"
    )
    block = forecast_block(
        base=_named_base(undrawn=_operand("51", "FY2025", "Undrawn committed facilities"))
    )
    (issue,) = _repair_issues(block, _cp1_with_rows({}, chart))
    assert issue.endswith(OPERAND_END) and "amount of undrawn;" in issue


def test_a_facilities_refusal_keeps_the_facilities_line():
    notes = [
        {"name": "Notes", "balance": "400", "fixed_rate_pct": "6.00", "spread_pct": None,
         "floor_pct": None, "reference_rate": None, "annual_amortisation": None,
         "maturity": None}
    ]  # fmt: skip
    block = forecast_block(base=_named_base(), years=AFTER_FY2025, facilities=notes)
    (issue,) = _repair_issues(block, _cp1_with_rows({}))
    assert issue.endswith(FACILITY_END) and issue.count("Correct the facilities;") == 1


def _facility_row(name="Notes", **changes):
    return {**FACILITY_ROW, "name": name, **changes}


SCHEMA_FACILITY_FAULTS = {
    "a coupon above the cap": [_facility_row(fixed_rate_pct="35")],
    "both rate forms stated": [_facility_row(spread_pct="2.5")],
    "a maturity that is not a date": [_facility_row(maturity="2029-02-30")],
    "duplicate facility names": [_facility_row(), _facility_row("NOTES")],
    "a negative balance": [_facility_row(balance="-400")],
    "a forty-first facility": [_facility_row(f"Loan {n}") for n in range(41)],
    "four faulty rows": [_facility_row(f"Loan {n}", balance="-1") for n in range(4)],
}


@pytest.mark.parametrize("name", SCHEMA_FACILITY_FAULTS)
def test_a_schema_refusal_inside_facilities_keeps_the_facilities_line(name):
    block = forecast_block(base=_named_base(), facilities=SCHEMA_FACILITY_FAULTS[name])
    (issue,) = _repair_issues(block, _cp1_with_rows({}))
    assert "forecast inputs: " in issue, issue
    assert issue.endswith(
        "Correct the facilities; if you cannot, write `facilities` as null and keep the drivers."
    )


def test_a_facility_fault_behind_another_schema_fault_keeps_the_block_line():
    block = forecast_block(
        base=_named_base(), years=[1], facilities=[_facility_row(balance="-400")]
    )
    (issue,) = _repair_issues(block, _cp1_with_rows({}))
    assert issue.endswith(BLOCK_END)


def test_a_block_refused_for_another_reason_keeps_the_null_every_driver_line():
    (issue,) = _repair_issues(forecast_block(base=_named_base(), years=[1]), _cp1_with_rows({}))
    assert issue.endswith(BLOCK_END)


def test_a_declined_block_is_accepted_without_an_issue():
    drivers = {name: {"values": [None, None, None], "reason": "no basis"} for name in PATHS}
    block = forecast_block(base=_named_base(), base_drivers=drivers)
    assert _repair_issues(block, _cp1_with_rows({})) == ()


def test_a_row_quoting_the_declined_message_is_still_refused_with_an_issue():
    block = forecast_block(
        base=_named_base(revenue=_operand("1000", "Guidance gives no forecast drivers"))
    )
    with pytest.raises(ValueError, match="gives no forecast drivers"):
        cpos_forecast.parse(block, _cp1_with_rows({}))
    assert len(_repair_issues(block, _cp1_with_rows({}))) == 1


def test_the_not_one_number_refusal_lists_at_most_five_cells_and_the_true_count():
    tables = "\n\n".join(
        f"| T{i} | FY2025 |\n| --- | --- |\n| revenue | {1000 + i} |" for i in range(500)
    )
    doc = _cp1_doc(tables).replace("__BLOCK__", "")
    with pytest.raises(ValueError) as caught:
        _named_cp2g(doc)
    shown = [str(1000 + i) for i in range(5)]
    assert str(caught.value) == (
        "CP-2G: base revenue: row `revenue`, period `FY2025` is not one number in CP-1 "
        f"(500 cells: {shown} and 495 more)"
    )
    assert len(_repair_issues(forecast_block(base=_named_base()), doc)[0]) < 700


def test_exactly_five_cells_are_all_listed():
    tables = "\n\n".join(
        f"| T{i} | FY2025 |\n| --- | --- |\n| revenue | {1000 + i} |" for i in range(5)
    )
    doc = _cp1_doc(tables).replace("__BLOCK__", "")
    with pytest.raises(ValueError) as caught:
        _named_cp2g(doc)
    assert str(caught.value) == (
        "CP-2G: base revenue: row `revenue`, period `FY2025` is not one number in CP-1 "
        "(5 cells: ['1000', '1001', '1002', '1003', '1004'])"
    )


def test_the_cells_of_a_not_one_number_refusal_are_cut_like_every_other_quote():
    a, b = "1" * 200 + " (a)", "2" * 200 + " (b)"
    doc = _cp1_doc(
        f"| Metric | FY2025 |\n| --- | --- |\n| revenue | {a} |\n\n"
        f"| Other | FY2025 |\n| --- | --- |\n| revenue | {b} |"
    )
    with pytest.raises(ValueError) as caught:
        _named_cp2g(doc)
    assert str(caught.value) == (
        "CP-2G: base revenue: row `revenue`, period `FY2025` is not one number in CP-1 "
        f"(2 cells: {[a[:77] + '...', b[:77] + '...']})"
    )


@pytest.mark.parametrize("named", ["row", "period"])
def test_a_block_that_states_only_rows_or_only_periods_is_a_named_block_and_is_refused(named):
    # plan ruling A2: naming some operands but not all is refused; one name on every operand is
    # naming, so the operand missing its other half is the first one named in the message
    base = {k: {"amount": v, "reason": None, named: _operand(v, k)[named]} for k, v in BASE.items()}
    with pytest.raises(ValueError) as caught:
        cpos_forecast.parse(forecast_block(base=base), _cp1_doc(TWO_YEARS).replace("__BLOCK__", ""))
    assert str(caught.value) == MUST_NAME


def test_a_layer1_block_that_names_nothing_is_refused_even_when_every_amount_is_printed():
    plain = {k: {"amount": v, "reason": None} for k, v in BASE.items()}
    full = _cp1_doc(TWO_YEARS).replace("__BLOCK__", layer1_block(base=plain))
    with pytest.raises(ValueError) as caught:
        cpos_forecast.parse(full, full, "CP-1")
    assert str(caught.value) == MUST_NAME.replace("CP-2G", "CP-1", 1)


@pytest.mark.parametrize(
    ("key", "amount"), [("capex", "45"), ("wc", "-45"), ("interest", "45"), ("taxes", "45")]
)
def test_a_cell_of_more_than_38_digits_is_refused_with_a_value_error_and_sent_back(key, amount):
    long = "45." + "0" * 40 + "1"
    doc = _cp1_doc(f"| Metric | FY2025 |\n| --- | --- |\n| {key} | {long} |", key=key)
    doc = doc.replace("__BLOCK__", "")
    block = forecast_block(base=_named_base(**{key: _operand(amount, key)}))
    with pytest.raises(ValueError) as caught:  # nothing but ValueError leaves parse
        cpos_forecast.parse(block, doc)
    assert str(caught.value).startswith(
        f"CP-2G: base {key} {amount} is not CP-1's cell at row `{key}`, period `FY2025`"
    )
    assert len(_repair_issues(block, doc)) == 1


def test_a_refusal_that_mentions_base_later_in_its_text_is_not_an_operand_refusal():
    base = {k: v for k, v in _named_base().items() if k != "fcf"}
    (issue,) = _repair_issues(forecast_block(base=base), _cp1_with_rows({}))
    assert issue.endswith(BLOCK_END)


def test_both_forecast_instructions_ask_for_the_scale():
    forward, layer1 = cpos_launch.FORECAST_BLOCK, cpos_launch.LAYER1_FORECAST_BLOCK
    assert "`scale` is `1` for millions and `1000` for thousands" in forward
    assert "Python publishes its calculations in millions" in forward
    assert (
        "block's stated currency and scale without rounding or shifting a decimal point" in forward
    )
    assert "`1` when they print millions of it and `1000` when they print thousands" in layer1
    assert "Python divides by `scale`" in layer1
    assert "so every published figure is millions of that currency" in layer1
    for block, tables in ((forward, "CP-1's"), (layer1, "your")):
        for words in (
            (
                "`currency` is the three-letter code of the currency "
                f"{tables} statement tables are printed in (`USD`, `GBP`, `EUR`), and `scale` is "
            ),
            'a cell printing 2,620,995 is `"2620995"`',
            "at most nine digits and one decimal place",
            "only in the other unit",
            "every other driver is a ratio and is never scaled",
        ):
            assert words in block, words
        assert "ten operands in USD millions" not in block and "in millions;" not in block
    assert "`balance` is in the block's unit" in cpos_launch.FORECAST_BLOCK
    assert "`annual_amortisation` is in the block's unit, a year" in cpos_launch.FORECAST_BLOCK
    assert "USD millions a year" not in cpos_launch.FORECAST_BLOCK


def test_both_forecast_instructions_state_what_the_unit_check_enforces():
    for block in (cpos_launch.FORECAST_BLOCK, cpos_launch.LAYER1_FORECAST_BLOCK):
        assert (
            "State `currency` and `scale` in every block, as the statements print them (`1000` for "
            "thousands, `1` for millions), and state every amount in the block in that one unit "
            "exactly as printed; an amount printed in the other unit is stated as missing, with "
            "the reason, not converted." in block
        )
        assert "or absent" not in block


def test_both_forecast_instructions_say_where_a_period_header_may_be_named():
    for block in (cpos_launch.FORECAST_BLOCK, cpos_launch.LAYER1_FORECAST_BLOCK):
        assert "name a column headed by a reporting period" in block


NET_DEBT_HEADER = (
    "`| Period | Gross debt | Cash | Net debt | Reporting unit | Basis and limitation |`"
)


@pytest.mark.parametrize(
    "pathway",
    [
        *("credit_snapshot", "earnings_update", "relative_value", "covenant_refinancing"),
        *("distressed_restructuring", "portfolio_decision", "short_snapshot"),
        "lite_credit_assessment",
    ],
)
def test_every_pathway_asks_cp1_for_the_net_debt_table_and_states_every_rule_the_checker_holds(
    tmp_path, pathway
):
    """Owner, 2026-11-12, "Yes, add it": gross debt in a fixed-label place for CP-8's pack."""
    prepared, task, context = good_task(tmp_path, "CP-1", pathway)
    text = (tmp_path / "out" / prepared.plan.instructions["CP-1"].path).read_text()
    assert text.count("`### Net debt data`") == 1
    assert NET_DEBT_HEADER in text
    assert "total debt principal as the issuer reports it" not in text
    for stated in (
        "Gross debt is total debt at balance-sheet carrying value (current plus long-term",
        "net of issuance costs and discounts), not principal",
        (
            "what gross debt includes (for example securitization and finance leases the issuer "
            "carries within its debt lines) and states the principal total"
        ),
        "beside it. Cash is",
        "the same figure as the Cash column of the `Chart data: liquidity` table",
        "Net debt is gross debt less cash, worked with `calculate`",
        "is refused if net debt differs from gross debt less cash by any amount",
        "refused if its cash differs from the liquidity table's for the same period",
        "`## Calculations`",
        "Not supplied: <reason>",
    ):
        assert stated in text, stated
    raw = answer(context, list(prepared.plan.layout.routes))
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()
    cut = raw.replace("### Net debt data", "### Dropped")
    issues = _checked_handoff(task, cut.encode(), checker(prepared.layout))
    assert any("Net debt data" in issue for issue in issues), issues


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        # 1500 - 300 = 1200: a net debt of 1199 is refused, naming the row.
        ("| FY2023 | 1500 | 300 | 1200 |", "| FY2023 | 1500 | 300 | 1199 |", "FY2023"),
        # Cash that differs from the liquidity table's 275 for FY2024 is refused.
        ("| FY2024 | 1400 | 275 | 1125 |", "| FY2024 | 1400 | 270 | 1130 |", "liquidity"),
        # `same_period` calls FY2024 and FY2024 / 2024-09-30 one period: the 270 is still refused.
        (
            "| FY2024 | 1400 | 275 | 1125 |",
            "| FY2024 / 2024-09-30 | 1400 | 270 | 1130 |",
            "liquidity",
        ),
        ("| Gross debt | Cash |", "| Total debt | Cash |", "Net debt data"),
        ("| 1500 | 300 | 1200 | US$m |", "| 1500 | 300 | 1200 | EUR m |", "EUR m"),
        ("| 1400 | 275 | 1125 |", "| 1,400.5 | 275 | 1125 |", "FY2024"),
    ],
)
def test_checker_refuses_each_broken_net_debt_table(tmp_path, old, new, complaint):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


def test_a_net_debt_row_with_a_stated_gap_is_accepted_in_the_form_the_rule_allows(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    gap = "Not supplied: the debt note was not read"
    reg = "| n / d | {} | annual.txt | {} | annual.txt | FY{} | USD | US$m | {} |"
    # Ties are two-sided (R1): a gap in the net debt table needs its balance-sheet line, the
    # register row worked from it and the chart figure beside it to be gaps too.
    for old, new in (
        ("| FY2023 | 1500 | 300 | 1200 |", f"| FY2023 | {gap} | 300 | {gap} |"),
        ("| FY2024 | 1400 | 275 | 1125 |", f"| FY2024 | 1400 | {gap} | {gap} |"),
        ("| Total Debt | 1500 | 1400 |", f"| Total Debt | {gap} | 1400 |"),
        ("| Cash & Equivalents | 300 | 275 |", f"| Cash & Equivalents | 300 | {gap} |"),
        (reg.format(1500, 400, 2023, "3.75"), reg.format(gap, 400, 2023, gap)),
        (reg.format(1200, 400, 2023, "3.00"), reg.format(gap, 400, 2023, gap)),
        (reg.format(1125, 500, 2024, "2.25"), reg.format(gap, 500, 2024, gap)),
        ("| FY2023 | 3.75 | 3.00 | x |", f"| FY2023 | {gap} | {gap} | x |"),
        ("| FY2024 | 2.80 | 2.25 | x |", f"| FY2024 | 2.80 | {gap} | x |"),
    ):
        assert old in raw
        raw = raw.replace(old, new)
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()


POST_BS_HEADING = "### Post-balance-sheet adjustments"
POST_BS_SENTENCE = "state the pro forma figure beside it"


@pytest.mark.parametrize(
    "pathway",
    [
        *("credit_snapshot", "earnings_update", "relative_value", "covenant_refinancing"),
        *("distressed_restructuring", "portfolio_decision", "short_snapshot"),
        "lite_credit_assessment",
    ],
)
def test_cp1_is_asked_for_the_post_balance_sheet_table_and_others_for_the_pro_forma_sentence(
    tmp_path, pathway
):
    """Decision 10 of 2026-11-12: the table is CP-1's; a module quoting year-end figures states
    the pro forma figure beside them; the chart and net debt table rules are unchanged."""
    prepared, _task, _context = good_task(tmp_path, "CP-1", pathway)
    text = (tmp_path / "out" / prepared.plan.instructions["CP-1"].path).read_text()
    assert text.count(f"`{POST_BS_HEADING}`") == 1
    assert f"`{POST_BS_HEADER}`" in text
    assert "None found in the sources read" in text
    assert text.index(POST_BS_HEADING) < text.index(cpos_launch.METHOD_MARK)
    assert NET_DEBT_HEADER in text  # the net debt table rule is unchanged
    assert "Pro forma" not in text.split("`### Net debt data`")[1].split("`### ")[0]
    for heading, columns, _unit in cpos_launch.CHART_TABLES.values():
        assert "Pro forma" not in " ".join(columns), heading
    assert not POST_BS_HEADING.startswith("### Chart data:")
    others = [m for m in prepared.plan.instructions if m != "CP-1"]
    assert others
    for module in others:  # every other module carries the sentence and is not asked for the table
        sent = (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()
        assert POST_BS_SENTENCE in sent, module
        assert POST_BS_HEADING not in sent, module
    assert POST_BS_SENTENCE in text


def test_cp1_handoff_without_the_post_balance_sheet_section_is_refused_naming_it(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    cut = raw.replace(POST_BS_HEADING, "### Dropped")
    issues = _checked_handoff(task, cut.encode(), checker(prepared.layout))
    assert any("Post-balance-sheet adjustments" in issue for issue in issues), issues


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        ("| Event | Date |", "| Item | Date |", "Post-balance-sheet adjustments"),
        ("| Pro forma net debt |", "| Net debt |", "Post-balance-sheet adjustments"),
        ("| Amount | Pro forma", "| Pro forma", "Post-balance-sheet adjustments"),
    ],
)
def test_checker_refuses_post_balance_sheet_table_with_wrong_columns(tmp_path, old, new, complaint):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert old in raw
    issues = _checked_handoff(task, raw.replace(old, new, 1).encode(), checker(prepared.layout))
    assert any(complaint in issue for issue in issues), issues


def test_post_balance_sheet_table_accepts_one_event_row_and_refuses_a_malformed_one(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    event = raw.replace(POST_BS_NONE, POST_BS_EVENT)
    assert event != raw
    assert _checked_handoff(task, event.encode(), checker(prepared.layout)) == ()
    bad_date = event.replace("2024-11-05", "5 November 2024")
    issues = _checked_handoff(task, bad_date.encode(), checker(prepared.layout))
    assert any("Date" in i and "YYYY-MM-DD" in i for i in issues), issues
    bad_number = event.replace("| 1625 |", "| about 1,600m |")
    issues = _checked_handoff(task, bad_number.encode(), checker(prepared.layout))
    assert any("Pro forma net debt" in i for i in issues), issues


PARTIAL_DATE_GAP = "Not supplied: the source states February 2025 only"


def test_post_balance_sheet_instructions_state_the_date_form_and_the_pro_forma_gap_sentence(
    tmp_path,
):
    """A source that gives only a month or quarter must not push the model to invent a day."""
    prepared, _task, _context = good_task(tmp_path, "CP-1", "credit_snapshot")
    text = (tmp_path / "out" / prepared.plan.instructions["CP-1"].path).read_text()
    assert "YYYY-MM-DD only when the source states the day" in text
    assert "Not supplied: the source states <what it gives> only" in text
    assert "month, quarter or year" in text
    assert "<month or quarter>" not in text
    assert "is unavailable; do not block the module for it" in text
    assert "is unavailable, and do not block the module for it" not in text
    assert "When Financial foundation does not state the pro forma figure" in text


def test_the_reader_layer_says_registers_are_tables_and_their_content_exact():
    passages = cpos_launch.PROSE_PASSAGES
    assert "registers are written as tables, and all of its content is exact" in passages
    assert "unchanged and exact" not in passages


def test_post_balance_sheet_partial_date_refusal_names_the_not_supplied_form(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    event = raw.replace(POST_BS_NONE, POST_BS_EVENT)
    partial = event.replace("2024-11-05", "February 2025")
    issues = _checked_handoff(task, partial.encode(), checker(prepared.layout))
    assert any(
        "Date" in i and "Not supplied: the source states <what it gives> only" in i for i in issues
    ), issues
    stated = event.replace("2024-11-05", PARTIAL_DATE_GAP)
    assert _checked_handoff(task, stated.encode(), checker(prepared.layout)) == ()


def test_post_balance_sheet_none_row_needs_its_unit_and_basis(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    blank = raw.replace(
        "| US$m | Synthetic; the annual report and its notes were read. |", "|  |  |"
    )
    issues = _checked_handoff(task, blank.encode(), checker(prepared.layout))
    assert any("Post-balance-sheet adjustments" in i for i in issues), issues


# ---- Task C3 (2026-11-12, decision 9): the confidence score is computed from a table of inputs.
CONFIDENCE_TEXT = f"### Confidence inputs\n\n| Input | Value |\n| --- | --- |\n{CONFIDENCE_ROWS}\n"


def confidence_spec(module: str):
    return next(t for t in cpos_launch.OWNER_TABLES[module] if t.heading == "Confidence inputs")


def test_the_modules_whose_method_carries_the_score_are_the_ones_asked_for_the_table():
    carrying = {m for m, paths in cpos_launch.METHODS.items() if cpos_launch._SCORE in paths}
    assert carrying == set(SCORED)
    for module in SCORED:
        assert confidence_spec(module)
    for module in UNSCORED:
        assert all(
            t.heading != "Confidence inputs" for t in cpos_launch.OWNER_TABLES.get(module, ())
        )


def test_the_table_is_asked_in_one_sentence_of_the_shared_text_and_only_of_scored_modules(tmp_path):
    _, texts = all_instructions(tmp_path, modules=tuple(m for m in METHODS if m != "CP-8"))
    for module in SCORED:
        head = texts[module].partition(cpos_launch.METHOD_MARK)[0]
        assert "`### Confidence inputs`" in head, module
        assert "computed from it" in head and "not sentence text" in head, module
        assert "| Input | Value |" in head and "Source gate" in head, module
    for module in set(UNSCORED) & set(texts):  # CP-8 is planned by CP-OS, not selected.
        head = texts[module].partition(cpos_launch.METHOD_MARK)[0]
        assert "Confidence inputs" not in head, module
    # The existing rule that a module states no score still stands, for every module.
    assert all("Do not state a confidence score" in t for t in texts.values())


def test_a_scoring_modules_draft_without_a_well_formed_table_is_refused():
    spec = confidence_spec("CP-2D")
    assert cpos_launch.chart_issues(CONFIDENCE_TEXT, spec) == ()
    assert cpos_launch.chart_issues("### Other\n\ntext\n", spec) == (
        "Add `### Confidence inputs` inside ## Findings, with its table.",
    )
    no_gate = CONFIDENCE_TEXT.replace("| Source gate | pass |\n", "")
    assert any("Source gate" in i for i in cpos_launch.chart_issues(no_gate, spec))
    word = CONFIDENCE_TEXT.replace("| Calculated | 2 |", "| Calculated | two |")
    assert any("Calculated" in i for i in cpos_launch.chart_issues(word, spec))
    zero = CONFIDENCE_TEXT.replace("| Fields total | 100 |", "| Fields total | 0 |")
    assert any("Fields total" in i for i in cpos_launch.chart_issues(zero, spec))
    other = CONFIDENCE_TEXT.replace("| Input | Value |", "| Name | Amount |")
    assert any("Input | Value" in i for i in cpos_launch.chart_issues(other, spec))
    score = CONFIDENCE_TEXT.replace("| MINOR | 1 |", "| MINOR | 1 |\n| Score | 89 |")
    assert any("Score" in i for i in cpos_launch.chart_issues(score, spec))


# ---- Whole-branch wave (H2): a blocked scoring module obeys the blocked rule and is accepted.
BLOCKED_BOTTOM = "## Findings\n\n### Bottom line\n\nNot assessable: no source file was read.\n\n"
ONE_ROW = (
    "### Confidence inputs\n\n| Input | Value |\n| --- | --- |\n"
    "| Not assessable | Not supplied: blocked |\n"
)


def test_a_blocked_scoring_module_writes_one_not_assessable_row_and_is_accepted():
    spec = confidence_spec("CP-2D")
    assert cpos_launch.chart_issues(BLOCKED_BOTTOM + ONE_ROW, spec) == ()
    assert cpos_launch.chart_issues(BLOCKED_BOTTOM + CONFIDENCE_TEXT, spec) == ()


def test_a_module_that_is_not_blocked_is_refused_for_the_not_assessable_row():
    spec = confidence_spec("CP-2D")
    text = "## Findings\n\n### Bottom line\n\nThe view is stable.\n\n" + ONE_ROW
    (issue,) = cpos_launch.chart_issues(text, spec)
    assert "Not assessable" in issue and "not an input" in issue


def test_the_confidence_text_says_what_a_blocked_module_writes_before_the_method(tmp_path):
    _, texts = all_instructions(tmp_path, modules=("CP-3",))
    head = texts["CP-3"].partition(cpos_launch.METHOD_MARK)[0]
    assert (
        "A blocked module writes one row in it instead, `| Not assessable | Not supplied: "
        "<reason> |`, and no score is computed." in head
    )


# ---- Whole-branch wave (L7): a front-matter score, band or QA status the module states itself.
@pytest.mark.parametrize(
    "key", ["confidence_score: 62", "confidence_band: Medium", "qa_status: Passed"]
)
def test_a_front_matter_score_band_or_qa_status_is_refused(tmp_path, key):
    front = f"---\nissuer_id: nbg\nmodule_id: CP-4\n{key}\n---\n\n"
    issues = prose_issues_of(tmp_path, "CP-4", lambda raw: front + raw)
    name = key.split(":")[0]
    assert any(name in i and "front matter" in i for i in issues), issues


def test_front_matter_without_those_keys_and_the_words_in_body_text_are_not_refused(tmp_path):
    front = "---\nissuer_id: nbg\nmodule_id: CP-4\n---\n\n"
    body = "\n\nThe qa_status: value is not stated.\n"
    issues = prose_issues_of(tmp_path, "CP-4", lambda raw: front + raw + body)
    assert not any("front matter" in i for i in issues), issues


# ---- Whole-branch wave (L4): wording gaps in the shared and per-table text.
def test_a_near_miss_none_row_is_refused_naming_the_exact_text(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert POST_BS_NONE in raw
    for near in ("None found in the sources read.", "none found in the sources read"):
        text = raw.replace("| None found in the sources read |", f"| {near} |")
        assert text != raw
        issues = _checked_handoff(task, text.encode(), checker(prepared.layout))
        assert any("exactly `None found in the sources read`" in i for i in issues), (near, issues)


def test_the_none_rule_names_the_tables_own_columns_and_the_sign_of_amount_is_stated(tmp_path):
    spec = cpos_launch.POST_BS
    rule = cpos_launch._none_rule(spec)
    assert "whose Date, Amount, Pro forma net debt and Pro forma net leverage are each" in rule
    assert "exactly `None found in the sources read` (no other punctuation or wording)" in rule
    assert cpos_launch._and_list(("A", "B", "C")) == "A, B and C"
    assert "without a sign when net debt rises and with a minus sign when it falls" in spec.rules
    assert "cash effect" not in spec.rules
    assert "net debt, net leverage or cash from Financial foundation" in cpos_launch.VOICE_RULES


def test_the_shared_text_names_no_confidence_script_and_separates_the_score_from_claim_labels(
    tmp_path,
):
    _, texts = all_instructions(tmp_path, modules=("CP-3",))
    head = texts["CP-3"].partition(cpos_launch.METHOD_MARK)[0]
    assert "confidence_score.py" not in head
    assert "Python computes any score and band the report shows" in head
    assert "a claim's own confidence label" in head
    assert (
        "list each issuer source it relied on in `## Sources`, naming the exact file and its "
        "sha256;" in head
    )
    assert "as a table with the columns `Source | Document | Document date | sha256 | Use`" in head
    assert "rejected unless it does all of this" in head


# --- Task E4 (2026-11-12 findings 1, 2, 4): the sent texts name `column` and `interest`
S5_SENTENCE = (
    "Name the cell of every operand that has an amount by `row` and `period` and nothing else. "
    "Take a balance from a row under a period column (`FY2024`, `H1 2025`), never from a column "
    "headed `LTM …` and never from a table with one row per period"
)
S5_TAIL = "where CP-1 prints the balance only there, state the operand as missing with that reason."
S5_TAIL_LAYER1 = (
    "where you print the balance only there, state the operand as missing with that reason."
)
INTEREST_SENTENCE = (
    "`interest` is interest paid in cash in the base period; where CP-1 prints only interest "
    "expense you may name that cell and must say in `scope_limits` that interest is interest "
    "expense, not cash paid."
)
BALANCE_SENTENCE = (
    "Print every balance the forecast needs (total debt, cash, undrawn committed facilities) as "
    "a row of a table whose columns are those period headers, each a plain number at that "
    "period's end: the `H1 2025` column holds the 30 June 2025 balance. Put the date in the row "
    "label or the Source, not in the cell. A column headed `LTM …` holds flows only, never a "
    "balance."
)


def _built_instruction(tmp_path, module, modules):
    prepared = prepare(
        context_file(tmp_path, "covenant_refinancing"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="15",
        modules=modules,
    )
    return (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()


def test_the_cp2g_instruction_sent_states_row_and_period_only_and_what_interest_is(tmp_path):
    text = _built_instruction(tmp_path, "CP-2G", ("CP-1", "CP-2G"))
    assert S5_SENTENCE in text and S5_TAIL in text and INTEREST_SENTENCE in text
    assert '`"column": "Cash"' not in text and "leave out `period` there" not in text


def test_the_layer1_forecast_instruction_sent_states_row_and_period_only_and_what_interest_is(
    tmp_path,
):
    text = _built_instruction(tmp_path, "CP-1", ("CP-1", "CP-MODEL"))
    assert S5_SENTENCE in text and S5_TAIL_LAYER1 in text and INTEREST_SENTENCE in text
    assert '`"column": "Cash"' not in text and "leave out `period` there" not in text


def test_the_period_table_instruction_sent_says_how_to_print_a_balance(tmp_path):
    for modules in (("CP-1", "CP-2G"), ("CP-1", "CP-MODEL")):
        (tmp_path / modules[1]).mkdir()
        text = _built_instruction(tmp_path / modules[1], "CP-1", modules)
        assert BALANCE_SENTENCE in text


COLUMN_CP1 = (
    "| Base | FY2025 |\n| --- | --- |\n"
    + "\n".join(f"| {k} | {printed(k, v)} |" for k, v in BASE.items() if k != "cash")
    + "\n\n| Period | Cash |\n| --- | --- |\n| FY2025 | 100 |\n"
)


def test_a_column_refusal_gets_the_row_period_column_or_amount_repair_line():
    base = _named_base(cash={"amount": "101", "reason": None, "row": "FY2025", "column": "Cash"})
    (issue,) = _repair_issues(forecast_block(base=base), COLUMN_CP1)
    assert "column `Cash`" in issue
    assert "Correct the row, period, column or amount of cash; if you cannot, state cash " in issue
    assert issue.endswith("as missing: amount null, no row, period or column, and the reason.")


def test_an_operand_naming_both_period_and_column_gets_its_own_repair_line():
    both = _operand("100", "FY2025", "FY2025") | {"column": "Cash"}
    (issue,) = _repair_issues(forecast_block(base=_named_base(cash=both)), COLUMN_CP1)
    assert issue.endswith("State either `period` or `column` for cash, not both.")
    assert "set every driver" not in issue


def test_several_operands_naming_both_period_and_column_are_all_named_in_the_repair_line():
    both = _operand("100", "FY2025", "FY2025") | {"column": "Cash"}
    base = _named_base(
        cash=both, undrawn=_operand("50", "FY2025", "FY2025") | {"column": "Undrawn"}
    )
    (issue,) = _repair_issues(forecast_block(base=base), COLUMN_CP1)
    assert issue.endswith("State either `period` or `column` for cash and undrawn, not both.")


def test_the_forecast_instruction_sentences_say_what_python_does():  # whole-branch review L3, L4
    table = cpos_launch.PERIOD_TABLE_BLOCK
    assert "check that the last twelve months are twelve months; add no figure to it." in table
    assert "LTM Qn YYYY" not in table and "to date a balance" not in table
    assert "only to check" not in table and "change no other table" not in table
    shown = "history only for a line named under a period header."
    for block in (cpos_launch.FORECAST_BLOCK, cpos_launch.LAYER1_FORECAST_BLOCK):
        assert shown in block
        assert "Those tables are in US$ million" not in block
        assert "`row` and `column`" not in block
    assert "(your `Chart data:` tables and `Net debt data`)" in cpos_launch.LAYER1_FORECAST_BLOCK
    assert "(CP-1's `Chart data:` tables" in cpos_launch.FORECAST_BLOCK


APPENDIX_RULE = (
    "Place all complete canonical registers below\n"
    "`### Analytical appendix — complete canonical registers` inside\n"
    "`## Findings`."  # S5 (QA root cause): the sent canon uses the transport's heading.
)


def test_prose_modules_are_sent_the_canon_analytical_appendix_rule_data_modules_not(tmp_path):
    """The reader-layer canon section stops at the next `####` heading, so the appendix rule that
    PROSE_PASSAGES says "still applies" was cut off and never sent (Task 6, item 1)."""
    for module, text in all_texts(tmp_path).items():
        method = text.partition(cpos_launch.METHOD_MARK)[2]
        assert (APPENDIX_RULE in method) == (module not in DATA_MODULE_IDS), module
        if module not in DATA_MODULE_IDS:
            assert "#### Analytical appendix\n" in method, module


APPENDIX_HEADING_NOTE = (
    "Where the canon's Analytical appendix section says `## Analysis`, this handoff's section is "
    "`## Findings`: write the appendix heading as a `###` heading there, after `### Limitations`; "
    "the other required `###` headings stay `###` and are not nested under it.\n\n"
)


def test_the_appendix_heading_note_goes_with_the_appendix_section_only(tmp_path):
    for module, text in all_texts(tmp_path).items():
        head = text.partition(cpos_launch.METHOD_MARK)[0]
        sent = CANON_APPENDIX_SECTION in METHODS[module]
        assert (APPENDIX_HEADING_NOTE in head) == sent == (module not in DATA_MODULE_IDS), module
        assert APPENDIX_HEADING_NOTE not in text.partition(cpos_launch.METHOD_MARK)[2], module


TABLE_ID = r"T2[A-Z]*\.[0-9]+"
OLD_CP2A_STALE = ("no r14 CP-2A text exists in the repo", "computed in Python")


def cp2a_table_definitions(tmp_path) -> list[str]:
    """Each table ID the sent CP-2A texts define: a bold `**ID Name:**` heading (the step files)
    or an `ID name` item of a `## Tables` list line (the short stress text)."""
    # "/cp2a.md" is the structured runtime's copy, whose T2B.n collide with the step file's: it
    # must not come back.
    sections = {
        name: text
        for name, text in cpos_launch.method_sections("CP-2A")
        if name.endswith(".md") and ("downside-pathway" in name or name.endswith("/cp2a.md"))
    }
    defined = []
    for text in sections.values():
        defined += re.findall(rf"^\*\*({TABLE_ID}) ", text, re.MULTILINE)
        for line in re.findall(r"^## Tables\n(.*)$", text, re.MULTILINE):
            defined += re.findall(rf"(?:^|, )({TABLE_ID}) [a-z]", line)
    return defined


def test_the_cp2a_instruction_defines_each_table_id_once(tmp_path):
    defined = cp2a_table_definitions(tmp_path)
    assert [i for i, n in Counter(defined).items() if n > 1] == []
    assert {f"T2B.{n}" for n in range(1, 10)} <= set(defined)  # the step file's nine
    assert {f"T2DS.{n}" for n in range(1, 10)} <= set(defined)  # the short text's nine


def test_the_cp2a_instruction_no_longer_carries_the_short_texts_stale_statements():
    assert "cp2a.md" not in [n.rsplit("/", 1)[-1] for n, _ in cpos_launch.method_sections("CP-2A")]
    text = cpos_launch.method_text("CP-2A")
    for stale in OLD_CP2A_STALE:
        assert stale not in text


def _appendix_handoff_issues(tmp_path, as_h2: bool):
    """The answer with a register under the canon's appendix heading: as a `###` heading after
    `### Limitations` (what the note tells the model), or as the `## Analysis` H2 the canon says."""
    prepared, task, context = good_task(tmp_path, "CP-2")
    raw = answer(context, list(prepared.plan.layout.routes))
    findings, calc = raw.split("\n## Calculations", 1)
    calc = "\n## Calculations" + calc
    register = (
        "### Analytical appendix — complete canonical registers\n\n"
        "| Register row | Value | Source |\n| --- | --- | --- |\n| Observed | 1 | annual.txt |\n\n"
    )
    if as_h2:
        raw = findings + "\n## Analysis\n\n" + register + calc
    else:
        head, rest = findings.split("### Limitations", 1)
        limitations, sep, tail = rest.partition("\n### ")
        raw = head + "### Limitations" + limitations + "\n" + register + (sep + tail).lstrip("\n")
        raw += calc
    return _checked_handoff(task, raw.encode(), checker(prepared.layout))


def test_the_appendix_as_a_findings_h3_is_accepted_and_as_an_analysis_h2_is_refused(tmp_path):
    """Review probe t6a: the note's reading of the canon passes CP-OS's checks; the canon's own
    `## Analysis` does not (no earlier test exercised either)."""
    (tmp_path / "h3").mkdir()
    (tmp_path / "h2").mkdir()
    assert _appendix_handoff_issues(tmp_path / "h3", as_h2=False) == ()
    issues = _appendix_handoff_issues(tmp_path / "h2", as_h2=True)
    assert issues and "exactly these six H2 headings" in issues[0]


NET_DEBT_PERIOD_SENTENCE = (
    "`Period` is `FY2024 / 2024-09-30` for a fiscal year end (fiscal year, space, slash, space, "
    "the year-end date) and the date alone (`2025-06-30`) for an interim balance sheet: one form "
    "for every row of the table, each period once, and no other word in the cell"
)
# Its example shows a non-USD unit beside USD
# (docs/rulings/2026-11-16-reporting-currency-from-sources.md).
UNIT_FORM_SENTENCE = (
    "Where a table states its unit, write it as the three-letter currency code and `millions` or "
    "`thousands` (`USD millions` or `GBP millions`), the same in every statement table; the "
    "`Chart data:` tables and `Net debt data` keep the unit their own rule gives."
)


def test_the_sent_instructions_prescribe_one_net_debt_period_form_and_the_unit_exemption(tmp_path):
    text = _built_instruction(tmp_path, "CP-1", ("CP-1", "CP-MODEL"))
    assert NET_DEBT_PERIOD_SENTENCE in text and UNIT_FORM_SENTENCE in text
    assert "the balance-sheet date `2024-09-30`, or both as" not in text
    assert "the same in every statement table. Python uses" not in text


def test_the_sent_forecast_instructions_offer_history_only_under_a_period_header_and_say_you(
    tmp_path,
):
    for module, modules in (("CP-2G", ("CP-1", "CP-2G")), ("CP-1", ("CP-1", "CP-MODEL"))):
        (tmp_path / module).mkdir(exist_ok=True)
        text = _built_instruction(tmp_path / module, module, modules)
        assert "history only for a line named under a period header." in text
        assert "labelled with one" not in text
    assert "where you print the balance only there" in text
    assert "where CP-1 prints the balance only there" not in text


def test_cp1_is_told_the_net_debt_period_forms_and_to_print_each_line_once():
    assert NET_DEBT_PERIOD_SENTENCE in cpos_launch.NET_DEBT.rules
    assert "and no other word in the cell (say `pro forma` or `reported` in the Basis" in (
        cpos_launch.NET_DEBT.rules
    )
    text = cpos_launch.PERIOD_TABLE_BLOCK
    assert "Print each statement line once, in one table that has a column for every period" in text
    assert "a line split across two tables cannot be combined" in text
    assert UNIT_FORM_SENTENCE in text


# --- the Net debt data Period is one the pack can order (F1, defect D2.1) -----------------------
def _net_debt_text(*periods):
    rows = "\n".join(f"| {p} | 1400 | 275 | 1125 | US$m | Synthetic. |" for p in periods)
    return (
        "### Net debt data\n\n"
        "| Period | Gross debt | Cash | Net debt | Reporting unit | Basis and limitation |\n"
        "| --- | --- | --- | --- | --- | --- |\n" + rows + "\n"
    )


@pytest.mark.parametrize("period", ["FY2024", "2024-09-30", "FY2024 / 2024-09-30"])
def test_each_stated_form_of_the_net_debt_period_is_accepted(period):
    assert cpos_launch._net_debt_issues(_net_debt_text(period)) == ()


@pytest.mark.parametrize(
    "periods",
    [
        ("FY2024 / 2024-09-30", "2025-06-30"),  # each carries its date
        ("FY2023", "FY2024", "LTM Jun 2025"),
        ("2024-09-30 reported",),  # the date is read; the extra word no longer stops the order
        ("PF FY2024", "FY2024 / 2024-09-30"),  # the reported row is the latest, not the pro forma
        ("Q3 2025", "FY2024", "FY2025E"),
    ],
)
def test_net_debt_periods_the_one_rule_orders_are_accepted_whatever_their_forms(periods):
    """Owner's ruling 2026-11-25: every supplied period orders (LTM, PF, quarters, forecasts)."""
    assert cpos_launch._net_debt_issues(_net_debt_text(*periods)) == ()


@pytest.mark.parametrize(
    ("periods", "cell"),
    [
        (("latest reported",), "latest reported"),
        (("FY2024", "Run-rate", "FY2023"), "Run-rate"),
        (("2024-02-31",), "2024-02-31"),
        (("FY2024", "FY2024"), "FY2024"),
        (("FY2024", "2025-06-30", "FY 2024"), "FY 2024"),  # a second spelling of one period
        (("PF FY2024", "FY2025E"), "PF FY2024"),  # no reported row: neither is the latest
        # Which of a fiscal year and a date is later depends on the year end (refused on main too).
        (("FY2024", "2025-06-30"), "2025-06-30"),
        (("FY2023 / 2023-09-30", "PF FY2024", "FY2024", "LTM Jun 2025"), "FY2024"),
        (("Q1 2025", "FY2024", "2024-12-31"), "2024-12-31"),
    ],
)
def test_a_net_debt_period_the_pack_cannot_order_is_refused_with_the_form_to_write(periods, cell):
    (issue,) = cpos_launch._net_debt_issues(_net_debt_text(*periods))
    assert issue == (
        f"`### Net debt data` Period `{cell}` keeps the latest reported row from being read. A "
        "Period is refused when no period can be read from it, when it states a period an "
        "earlier row states, when no row is a reported period (each is pro forma or a "
        "forecast), or when some reported rows carry their date and others do not (which is "
        "later then depends on the year end). Write `FY2024 / 2024-09-30` for a fiscal year end "
        "or the date alone (`2025-06-30`) for an interim balance sheet, each period once."
    )


# ---------------------------------------------------------------- compaction (T3)
#
# The compaction is the real CP-8 one of run tdg-full-copilot-sol-high-001-resume (tests/model/
# _compaction.py): 259,070 tokens before, a charge of 9,963,810,000 nano-AIU x 1E-11 = USD
# 0.0996381.
# Each fake module call is 10 input and 5 output tokens on sol-medium: (10 x 2.00 + 5 x 10.00) / 1M
# = USD 0.00007.

COMPACTED = Compaction(
    kind="complete",
    attempt_id="9adc3933-fffb-4810-a23a-717e91c08200",
    tokens_before=259070,
    tokens_after=42447,
    token_limit=272000,
    success=True,
    usd=Decimal("0.0996381"),
)
COMPACTING = Compaction(kind="start", attempt_id="9adc3933", tokens_before=241349)
REVIEW_CP4 = (
    "Review: CP-4 was written after GitHub Copilot summarised its context (259,070 tokens before); "
    "check its figures against the earlier modules."
)


def charged_line(out: str) -> Decimal:
    (line,) = [n for n in out.splitlines() if n.startswith("Charged:")]
    return Decimal(line.split("USD")[1])


def compacting_run(tmp_path, provider, *found):
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium")
    provider.answer = lambda context: answer(context, routes)
    provider.compactions = {"CP-4": found}
    return argv


def accepted_events(tmp_path):
    events = read_events(tmp_path / "out" / "events.jsonl")
    return {e["module"]: e for e in events if e["event"] == "module_accepted"}


def test_a_module_written_after_a_compaction_is_flagged_charged_and_listed(
    tmp_path, provider, capsys
):
    argv = compacting_run(tmp_path, provider, COMPACTING, COMPACTED)
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert out.count("Review:") == 1 and REVIEW_CP4 in out
    accepted = accepted_events(tmp_path)
    assert accepted["CP-4"]["written_after_compaction"] is True
    assert accepted["CP-4"]["compaction_tokens_before"] == 259070
    assert all("written_after_compaction" not in e for m, e in accepted.items() if m != "CP-4")
    # every call 0.00007, and the compaction once: the run's reported charge includes it
    assert charged_line(out) == Decimal("0.00007") * len(provider.calls) + Decimal("0.0996381")
    notes = list((tmp_path / "out/requests/CP-4").glob("*/*.compaction.json"))
    assert len(notes) == 1 and json.loads(notes[0].read_text())["tokens_before"] == 259070


def test_a_resumed_module_keeps_its_flag_and_its_charge_is_not_settled_twice(
    tmp_path, provider, capsys
):
    argv = compacting_run(tmp_path, provider, COMPACTING, COMPACTED)
    assert main(argv) == 0
    first = capsys.readouterr().out
    calls, spent = len(provider.calls), charged_line(first)
    ledger = sorted(p.name for p in (tmp_path / "out/live/owner-run-audit/reservations").iterdir())
    # the second launch resumes: every response is retained, so no call is made
    provider.answer = lambda context: pytest.fail("a retained module was sent again")
    assert main(argv) == 0
    second = capsys.readouterr().out
    assert len(provider.calls) == calls
    assert charged_line(second) == spent
    assert REVIEW_CP4 in second and second.count("Review:") == 1
    assert accepted_events(tmp_path)["CP-4"]["written_after_compaction"] is True
    assert ledger == sorted(
        p.name for p in (tmp_path / "out/live/owner-run-audit/reservations").iterdir()
    )


def test_a_compaction_that_only_started_is_recorded_but_flags_nothing(tmp_path, provider, capsys):
    argv = compacting_run(tmp_path, provider, COMPACTING)
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "Review:" not in out
    assert all("written_after_compaction" not in e for e in accepted_events(tmp_path).values())
    names = [e["event"] for e in read_events(tmp_path / "out/events.jsonl")]
    assert "context_compaction_started" in names and "context_compacted" not in names
    assert not list((tmp_path / "out/requests").glob("*/*/*.compaction.json"))
    assert charged_line(out) == Decimal("0.00007") * len(provider.calls)


def test_a_run_without_any_compaction_prints_no_review_line(tmp_path, provider, capsys):
    argv = compacting_run(tmp_path, provider)
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "Review:" not in out and "Context:" not in out
    assert all("written_after_compaction" not in e for e in accepted_events(tmp_path).values())


def test_an_unreadable_compaction_note_still_flags_the_module(tmp_path, provider, capsys):
    argv = compacting_run(tmp_path, provider, COMPACTED)
    assert main(argv) == 0
    (note,) = (tmp_path / "out/requests/CP-4").glob("*/*.compaction.json")
    note.write_text("{not json")
    # A launch killed before its completion record: the relaunch resumes and reads the note again
    # (a delivered run is not resumed; see the test below).
    (completed,) = (tmp_path / "out").glob("completed-*.json")
    completed.unlink()
    capsys.readouterr()
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "Review: CP-4 was written after GitHub Copilot summarised its context;" in out


def test_a_delivered_run_is_finished_and_its_relaunch_delivers_nothing_again(
    tmp_path, provider, capsys, monkeypatch
):
    """Delivering again added a second completion record whenever the bytes differed (a changed
    rendering, a forecast that now passes), and the library refuses a run with two as ambiguous."""
    argv = compacting_run(tmp_path, provider)
    assert main(argv) == 0
    out = tmp_path / "out"
    (completed,) = out.glob("completed-*.json")
    receipt = json.loads(completed.read_text())["delivery_sha256"]
    capsys.readouterr()
    provider.answer = lambda context: pytest.fail("a delivered run made a call")
    monkeypatch.setattr(
        "deploy_workflow.owners.cpos.delivery_files",
        lambda *args: pytest.fail("a delivered run was delivered again"),
    )
    assert main(argv) == 0
    printed = capsys.readouterr()
    assert list(out.glob("completed-*.json")) == [completed]
    (folder,) = (out / "deliveries").iterdir()
    assert hashlib.sha256((folder / "delivery.json").read_bytes()).hexdigest() == receipt
    assert f"Delivery: {folder / 'delivery.json'}" in printed.out
    assert "recorded by the earlier launch of this run; no new call" in printed.err


def test_a_second_launch_refused_at_its_settings_records_no_stop_in_the_running_runs_log(
    tmp_path, provider, capsys
):
    """A second launch against an active run folder is refused immediately at the folder lock
    with RunDirBusy; once released, a resume with contradicting loop settings is refused at
    live/loop.json before an executor is bound, leaving events.jsonl untouched in both cases."""
    from deploy_workflow.model.run_lock import _single_writer

    argv = compacting_run(tmp_path, provider)
    assert main(argv) == 0
    out = tmp_path / "out"
    before = read_events(out / "events.jsonl")
    with _single_writer(out):  # the first launch, still running
        assert main([*argv, "--max-turns", "40"]) != 0
    assert "is held by another run" in capsys.readouterr().err
    assert read_events(out / "events.jsonl") == before

    assert main([*argv, "--max-turns", "40"]) == 1
    assert "identity_mismatch" in capsys.readouterr().err
    assert read_events(out / "events.jsonl") == before


def test_a_replay_into_a_delivered_folder_is_refused_not_passed_unchecked(tmp_path, provider):
    """A replay checks bytes by delivering them; into a finished folder it would check nothing."""
    from deploy_workflow.owners.cpos import run_handoffs

    assert main(compacting_run(tmp_path, provider)) == 0
    out = tmp_path / "out"
    plan = json.loads((out / "workflow.json").read_text())
    plan["execution"], plan["provider_cap_usd"] = "synthetic", "0"  # non-live: no provider cap
    manifest = out / "synthetic.json"
    manifest.write_text(json.dumps(plan))
    answers = {
        path.parts[-3]: path.read_bytes() for path in (out / "requests").glob("*/*/1.response.md")
    }
    replay = tmp_path / "replay"

    def again() -> Path:
        return run_handoffs(
            manifest,
            replay,
            execute=lambda task: answers[task.module_id],
            check=lambda task, raw: (),
        )

    assert again().is_file()
    with pytest.raises(ValueError, match="cpos_delivered: the folder already holds its delivery"):
        again()


def test_a_folder_already_holding_two_completion_records_is_refused(tmp_path, provider, capsys):
    argv = compacting_run(tmp_path, provider)
    assert main(argv) == 0
    (completed,) = (tmp_path / "out").glob("completed-*.json")
    record = json.loads(completed.read_text())
    record["cp_forecast_published"] = not record["cp_forecast_published"]
    raw = json.dumps(record, indent=2).encode()
    (tmp_path / "out" / f"completed-{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    capsys.readouterr()
    assert main(argv) == 1
    assert "cpos_delivered: the folder holds more than one completion record" in (
        capsys.readouterr().err
    )


def test_a_stopped_run_still_lists_the_modules_written_after_a_compaction(
    tmp_path, provider, capsys
):
    """CP-0 is accepted after a compaction; CP-4 is then rejected and the run stops."""
    argv = compacting_run(tmp_path, provider)
    answers = provider.answer
    provider.answer = lambda context: (
        "## Request\n\nNot a handoff." if context["module_id"] == "CP-4" else answers(context)
    )
    provider.compactions = {"CP-0": (COMPACTED,)}
    assert main(argv) == 1
    err = capsys.readouterr().err
    assert err.startswith("Stopped:") and "Review: CP-0 was written after" in err
    assert "Review: CP-4" not in err


# ---------------------------------------------------------------- compaction, fix round 1

DISCLOSURE = (
    "Charged excludes 1 context summary with no reported charge (CP-4); Copilot may bill them."
)


def test_a_started_compaction_with_no_completion_is_disclosed_next_to_the_charge(
    tmp_path, provider, capsys
):
    argv = compacting_run(tmp_path, provider, COMPACTING)
    assert main(argv) == 0
    lines = capsys.readouterr().out.splitlines()
    at = next(i for i, n in enumerate(lines) if n.startswith("Charged:"))
    assert lines[at + 1] == DISCLOSURE
    assert "Review:" not in "\n".join(lines)


def test_the_disclosure_is_not_counted_again_when_the_run_is_relaunched(tmp_path, provider, capsys):
    argv = compacting_run(tmp_path, provider, COMPACTING)
    assert main(argv) == 0
    capsys.readouterr()
    provider.answer = lambda context: pytest.fail("a retained module was sent again")
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert out.count("Charged excludes") == 1 and DISCLOSURE in out


def test_no_uncharged_compaction_means_no_disclosure_line(tmp_path, provider, capsys):
    assert main(compacting_run(tmp_path, provider, COMPACTED)) == 0
    assert "Charged excludes" not in capsys.readouterr().out


def events_dir(tmp_path, *records):
    from deploy_workflow.run_events import append_event

    for name, fields in records:
        append_event(tmp_path, name, **fields)
    return tmp_path


def test_uncharged_summaries_are_counted_once_each_and_modules_listed_once(tmp_path):
    same = {
        "module": "CP-5",
        "call_index": 1,
        "reason": "started, no completion reported",
        "attempt_id": "a",
    }
    events_dir(
        tmp_path,
        ("compaction_uncharged", same),
        ("compaction_uncharged", same),  # the same attempt recorded again
        ("compaction_uncharged", {**same, "module": "CP-8", "call_index": 3, "attempt_id": "b"}),
        ("compaction_uncharged", {**same, "module": "CP-8", "call_index": 5, "attempt_id": "c"}),
    )
    assert cpos_launch._charge_notes(tmp_path) == (
        (
            "Charged excludes 3 context summaries with no reported charge (CP-5, CP-8); "
            "Copilot may bill them."
        ),
    )


def test_late_charges_are_totalled_and_the_modules_named(tmp_path):
    late = {"module": "CP-8", "call_index": 9, "usd": "0.0996381", "attempt_id": "a"}
    events_dir(
        tmp_path,
        ("compaction_charge_late", late),
        ("compaction_charge_late", late),  # again: a relaunch cannot count it twice
        (
            "compaction_charge_late",
            {**late, "module": "CP-6", "usd": "0.1112661", "attempt_id": "b"},
        ),
    )
    assert cpos_launch._charge_notes(tmp_path) == (
        (
            "Charged excludes USD 0.2109042 of context-summary charges reported after their "
            "module ended (CP-8, CP-6); they were not settled."
        ),
    )


def test_a_module_with_several_summaries_in_one_call_is_listed_for_review(tmp_path):
    events_dir(
        tmp_path,
        ("compaction_multiple", {"module": "CP-8", "call_index": 2, "completions": 2}),
    )
    assert cpos_launch._review_lines(tmp_path) == (
        (
            "Review: CP-8 had more than one context summary billed in one call; check the run's "
            "charge."
        ),
    )


def test_a_cash_bridge_flag_is_listed_for_review(tmp_path):  # G-29
    text = "FY2024: Net Cash from Operating Activities is written as 300 but the steps give 275."
    events_dir(tmp_path, ("module_accepted", {"module": "CP-1", "cash_bridge": [text]}))
    assert cpos_launch._review_lines(tmp_path) == (
        f"Review: CP-1 cash conversion bridge: {text} Check it against the sources.",
    )
    events_dir(tmp_path / "none", ("module_accepted", {"module": "CP-1"}))
    assert cpos_launch._review_lines(tmp_path / "none") == ()


def test_an_accepted_repair_that_dropped_values_is_listed_for_review(tmp_path):
    events_dir(
        tmp_path,
        ("values_dropped_on_repair", {"module": "CP-6", "count": 2}),
        ("values_dropped_on_repair", {"module": "CP-2", "count": 1}),
    )
    assert cpos_launch._review_lines(tmp_path) == (
        (
            "Review: CP-6 was accepted after a repair that removed 2 sourced values; the list is "
            "in that module's review.json (dropped_values). Check them."
        ),
        (
            "Review: CP-2 was accepted after a repair that removed 1 sourced value; the list is "
            "in that module's review.json (dropped_values). Check it."
        ),
    )


def test_a_failed_dropped_value_check_is_listed_for_review(tmp_path):
    events_dir(
        tmp_path,
        ("dropped_values_check_failed", {"module": "CP-4", "error": "ValueError: boom"}),
        ("dropped_values_check_failed", {"module": "CP-4", "error": "ValueError: boom"}),
    )
    assert cpos_launch._review_lines(tmp_path) == (
        (
            "Review: CP-4 had a repair whose removed values could not be checked "
            "(dropped_values_error in its review.json); compare the repair with the rejected "
            "draft."
        ),
    )


def test_a_failed_summary_and_an_unended_start_without_ids_are_two_summaries(tmp_path):
    events_dir(
        tmp_path,
        ("context_compaction_started", {"module": "CP-5", "call_index": 1}),
        ("context_compaction_started", {"module": "CP-5", "call_index": 2}),
        ("context_compacted", {"module": "CP-5", "call_index": 3, "usd": "unknown"}),
        (
            "compaction_uncharged",
            {"module": "CP-5", "call_index": 3, "reason": "failed, no usage reported"},
        ),
    )
    assert cpos_launch._charge_notes(tmp_path) == (
        (
            "Charged excludes 2 context summaries with no reported charge (CP-5); "
            "Copilot may bill them."
        ),
    )


def test_a_note_for_the_separate_cp8_comparison_prints_the_same_review_line(tmp_path, capsys):
    from deploy_workflow.owners import cpos

    response = tmp_path / "requests/CP-8/fp/1.response.md"
    response.parent.mkdir(parents=True)
    response.write_text("x")
    (response.parent / "1.compaction.json").write_text(json.dumps({"tokens_before": 259070}))
    cpos.report_compaction(tmp_path, str(response.relative_to(tmp_path)), "CP-8")
    assert capsys.readouterr().err.strip() == (
        "Review: CP-8 was written after GitHub Copilot summarised its context (259,070 tokens "
        "before); check its figures against the earlier modules."
    )
    cpos.report_compaction(tmp_path, "requests/CP-8/fp/2.response.md", "CP-8")
    assert capsys.readouterr().err == ""


# ---- Web lookup (CP-DR's fetch_page and SEC tools): the flag, the readiness lines and the
# hand-over to the live run. The rule itself is `web_lookup_offered`; the rest is in
# tests/test_web_lookup_tools.py.
SEC_AGENT_VARIABLE = "DEPLOY_WORKFLOW_SEC_USER_AGENT"
SEC_AGENT_VALUE = "Example Co person@example.invalid"


def lookup_output(tmp_path, capsys, kind, *flags, agent=None, monkeypatch=None):
    """Everything the launcher printed, read once: capsys is drained by the read."""
    if monkeypatch is not None:
        if agent is None:
            monkeypatch.delenv(SEC_AGENT_VARIABLE, raising=False)
        else:
            monkeypatch.setenv(SEC_AGENT_VARIABLE, agent)
    argv = launch(tmp_path, "--modules", "CP-DR", *flags)
    with_case_kind(tmp_path / "context.json", kind)
    assert main(argv) == 0
    out = capsys.readouterr()
    return out.out + out.err


def lookup_lines(tmp_path, capsys, kind, *flags, agent=None, monkeypatch=None):
    text = lookup_output(tmp_path, capsys, kind, *flags, agent=agent, monkeypatch=monkeypatch)
    return [line for line in text.splitlines() if line.startswith(("Lookup:", "SEC:"))]


@pytest.mark.parametrize(
    "case",
    [
        (
            "public",
            (),
            (
                "Lookup:   on: CP-DR may fetch allowlisted public pages and SEC EDGAR "
                "(public case default)"
            ),
        ),
        (
            "private",
            (),
            (
                "Lookup:   on: CP-DR may fetch allowlisted public pages and SEC EDGAR "
                "(private case default)"
            ),
        ),
        ("synthetic", (), "Lookup:   off: synthetic case (default); --web-lookup on forces it"),
        ("private", ("--web-lookup", "on"), "Lookup:   on (forced by --web-lookup on)"),
        ("public", ("--web-lookup", "off"), "Lookup:   off (forced by --web-lookup off)"),
        (
            "public",
            (
                "--web-lookup",
                "default",
                "--web-host",
                "ir.example.com",
                "--web-host",
                "Ir2.Example.com",
            ),
            (
                "Lookup:   on: CP-DR may fetch allowlisted public pages and SEC EDGAR "
                "(public case default); case hosts: ir.example.com, ir2.example.com"
            ),
        ),
    ],
)
def test_the_run_summary_says_whether_cpdr_may_look_things_up(tmp_path, capsys, monkeypatch, case):
    kind, flags, line = case
    text = lookup_output(
        tmp_path, capsys, kind, *flags, agent=SEC_AGENT_VALUE, monkeypatch=monkeypatch
    )
    assert [x for x in text.splitlines() if x.startswith(("Lookup:", "SEC:"))] == [line]
    assert SEC_AGENT_VALUE not in text


def test_the_sec_line_appears_when_lookup_is_on_and_the_contact_string_is_not_set(
    tmp_path, capsys, monkeypatch
):
    found = lookup_lines(tmp_path, capsys, "public", monkeypatch=monkeypatch)
    assert found[1] == (
        "SEC:      sec.gov lookups will be refused: DEPLOY_WORKFLOW_SEC_USER_AGENT is not set"
    )
    (tmp_path / "b").mkdir()
    off = lookup_lines(tmp_path / "b", capsys, "synthetic", monkeypatch=monkeypatch)
    assert len(off) == 1  # nothing to refuse while lookup is off


def test_the_lookup_line_is_printed_only_when_the_research_module_runs(tmp_path, capsys):
    assert main(launch(tmp_path, "--modules", "CP-4")) == 0
    assert "Lookup:" not in capsys.readouterr().out


def test_a_default_relaunch_of_a_run_started_without_lookup_resumes(tmp_path, provider):
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING))
    with_case_kind(tmp_path / "context.json", "public")
    routes = prepare_routes(tmp_path, "sol-medium")
    provider.answer = lambda context: answer(context, routes)
    assert main([*argv, "--web-lookup", "off"]) == 0
    sent = list(provider.calls)
    assert main(argv) == 0  # the default: no research module here, so loop.json stays as it was
    assert provider.calls == sent
    assert "web_lookup" not in json.loads((tmp_path / "out/live/loop.json").read_text())
    (tmp_path / "b").mkdir()
    argv = launch(tmp_path / "b", "--modules", "CP-4", "--live", "--ruling", str(RULING))
    with_case_kind(tmp_path / "b/context.json", "public")
    assert main(argv) == 0  # a default first launch writes no web_lookup key either
    assert "web_lookup" not in json.loads((tmp_path / "b/out/live/loop.json").read_text())


def test_a_run_started_with_lookup_off_keeps_it_off_on_relaunch(tmp_path, provider, capsys):
    argv = launch(tmp_path, "--modules", "CP-DR", "--live", "--ruling", str(RULING))
    with_case_kind(tmp_path / "context.json", "public")
    routes = prepare_routes(tmp_path, "sol-medium", modules=("CP-DR",))
    provider.answer = lambda context: answer(context, routes)
    assert main([*argv, "--web-lookup", "off"]) == 0
    sent = list(provider.calls)
    capsys.readouterr()
    assert main(argv) == 0
    assert provider.calls == sent
    out = capsys.readouterr().out
    assert "Lookup:   off (as recorded when this run folder was started)" in out
    assert main([*argv, "--web-lookup", "on"]) == 2
    assert "was off when this run folder was started" in capsys.readouterr().err
    assert provider.calls == sent


def test_an_identical_on_relaunch_of_a_run_without_cp_dr_resumes(tmp_path, provider):
    argv = launch(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING))
    with_case_kind(tmp_path / "context.json", "public")
    routes = prepare_routes(tmp_path, "sol-medium")
    provider.answer = lambda context: answer(context, routes)
    command = [*argv, "--web-lookup", "on"]
    assert main(command) == 0  # settles to off: no research module in this run
    sent = list(provider.calls)
    assert main(command) == 0  # the same command again compares what it settles to, not the flag
    assert provider.calls == sent


@pytest.mark.parametrize(
    "bad",
    [
        "https://ir.example.com",
        "ir.example.com/x",
        "ir.example.com:8443",
        "*.example.com",
        "10.1.2.3",
        "intranet",
    ],
)
def test_a_web_host_must_be_a_bare_host_name(tmp_path, capsys, bad):
    with pytest.raises(SystemExit) as stop:
        main(launch(tmp_path, "--modules", "CP-DR", "--web-host", bad))
    assert stop.value.code == 2
    assert "--web-host" in capsys.readouterr().err


def test_an_unknown_web_lookup_value_is_refused(tmp_path):
    with pytest.raises(SystemExit) as stop:
        main(launch(tmp_path, "--modules", "CP-DR", "--web-lookup", "maybe"))
    assert stop.value.code == 2


def test_the_live_run_is_handed_the_lookup_setting_hosts_and_cutoff(
    tmp_path, monkeypatch, copilot_ruling
):
    from datetime import date

    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    seen = {}

    def fake_run(manifest, directory, **kwargs):
        seen.update(kwargs)
        return directory / "delivery.json"

    monkeypatch.setattr(cpos_launch, "run_live_handoffs", fake_run)
    argv = copilot_argv(
        tmp_path, "copilot-sol-medium", "--modules", "CP-DR", "--live", "--ruling",
        str(copilot_ruling), "--no-library",
        "--web-lookup", "on", "--web-host", "ir.example.com",
    )  # fmt: skip
    assert main(argv) == 0
    assert (seen["web_lookup"], seen["web_hosts"]) == ("on", ("ir.example.com",))
    assert seen["lookup_cutoff"] == date(2025, 3, 31)  # the as-of date: the context sets no cutoff


def test_a_context_cutoff_before_the_as_of_date_is_the_lookup_cutoff(
    tmp_path, monkeypatch, copilot_ruling
):
    from datetime import date

    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    seen = {}
    monkeypatch.setattr(
        cpos_launch, "run_live_handoffs", lambda m, d, **k: seen.update(k) or d / "delivery.json"
    )
    argv = copilot_argv(
        tmp_path,
        "copilot-sol-medium",
        "--modules",
        "CP-DR",
        "--live",
        "--ruling",
        str(copilot_ruling),
        "--no-library",
    )
    path = tmp_path / "context.json"
    data = json.loads(path.read_text())
    data["run"]["cutoff"] = "2025-01-15"
    path.write_text(json.dumps(data))
    assert main(argv) == 0
    assert seen["lookup_cutoff"] == date(2025, 1, 15)


def test_run_live_handoffs_resolves_the_default_against_the_case_kind(tmp_path, monkeypatch):
    from deploy_workflow.model import handoff
    from deploy_workflow.owners import cpos

    class Stop(Exception):
        pass

    seen = {}

    def executor(*args, **kwargs):
        seen.update(kwargs)
        raise Stop

    for kind, expected in (("public", "on"), ("private", "on"), ("synthetic", "off")):
        monkeypatch.setattr(handoff, "HandoffExecutor", executor)
        monkeypatch.setattr(cpos, "live_adapter_for", lambda *a, **k: object())
        out = tmp_path / kind
        out.mkdir()
        prepare(
            with_case_kind(context_file(out), kind),
            issuer_folder(out),
            out / "out",
            config="sol-medium",
            cap="15",
        )
        with pytest.raises(Stop):
            cpos.run_live_handoffs(
                out / "out/workflow.json",
                out / "live",
                ruling=RULING,
                check=lambda *_: (),
                environ={SEC_AGENT_VARIABLE: SEC_AGENT_VALUE},
            )
        assert seen["web_lookup"] == expected
        assert seen["lookup_runtime"].env[SEC_AGENT_VARIABLE] == SEC_AGENT_VALUE


# A resumed run applies the web checks to a retained CP-DR handoff (Task 5, W5). The checker is the
# launcher's own (`checker(layout)`); the run is the one real loop with the fake provider.


def retained_cpdr(tmp_path, provider, kind="public"):
    """A finished CP-DR run, and its retained response pinned in a manifest for a second folder.
    Returns (manifest, layout, the response text, the second folder's live folder)."""
    argv = launch(tmp_path, "--modules", "CP-DR", "--live", "--ruling", str(RULING))
    with_case_kind(tmp_path / "context.json", kind)
    routes = prepare_routes(tmp_path, "sol-medium", modules=("CP-DR",))
    provider.answer = lambda context: answer(context, routes)
    assert main(argv) == 0
    out = tmp_path / "out"
    (record,) = out.glob("requests/CP-DR/*/1.request.json")
    asked = json.loads(record.read_text())
    response = (record.parent / "1.response.md").read_text()
    request = HandoffPlan.model_validate_json((out / "workflow.json").read_bytes())
    return request, asked, response, out


def resume_with(retained, response, again):
    request, asked, _, out = retained
    (orig_rev,) = out.glob("requests/CP-DR/*/1.review.json")
    req_bytes = orig_rev.with_name("1.request.json").read_bytes()
    rev_obj = json.loads(orig_rev.read_text())
    auth_bytes = orig_rev.with_name("1.signal_authority.json").read_bytes()
    resp_bytes = response.encode()
    resp_sha = hashlib.sha256(resp_bytes).hexdigest()
    rev_bytes = json.dumps(
        {**rev_obj, "response_sha256": resp_sha}, sort_keys=True, indent=2
    ).encode()
    path = "retained/CP-DR.md"
    req_path = "retained/CP-DR.request.json"
    rev_path, auth_path = "retained/CP-DR.review.json", "retained/CP-DR.signal_authority.json"
    (out / path).parent.mkdir(exist_ok=True)
    (out / path).write_bytes(resp_bytes)
    (out / req_path).write_bytes(req_bytes)
    (out / rev_path).write_bytes(rev_bytes)
    (out / auth_path).write_bytes(auth_bytes)
    pin = RetainedHandoff(
        path=path,
        sha256=resp_sha,
        source_hashes=asked["sources"],
        upstream=asked["handoffs"],
        origin_request=HandoffInput(path=req_path, sha256=hashlib.sha256(req_bytes).hexdigest()),
        review=HandoffInput(path=rev_path, sha256=hashlib.sha256(rev_bytes).hexdigest()),
        signal_authority=HandoffInput(
            path=auth_path, sha256=hashlib.sha256(auth_bytes).hexdigest()
        ),
    )
    manifest = out / "workflow-retained.json"
    manifest.write_text(
        request.model_copy(update={"retained_handoffs": {"CP-DR": pin}}).model_dump_json()
    )
    return cpos_launch.run_live_handoffs(
        manifest,
        again,
        ruling=RULING,
        check=checker(request.layout),
        max_turns=4,
        max_output_tokens=cpos_launch.MAX_OUTPUT_TOKENS,
    )


def cites_a_page(response: str, sid: str, url: str) -> str:
    from test_web_lookup_tools import row

    table = (
        "| Source | URL | Publisher | Stated date | Source type |\n|---|---|---|---|---|\n"
        f"{row(sid, url)}\n"
    )
    return response.replace("## Sources\n", "## Sources\n\n" + table, 1)


def retain_page(again: Path) -> tuple[str, str]:
    """Fetch the fake issuer page into ``again/live/web`` with the real lookup; its id and url."""
    from test_web_lookup_tools import HOST, PAGE, FakeNet, make, pages

    lookup = make(again / "scratch", FakeNet(pages()), case_hosts=frozenset({HOST}))
    item = lookup.fetch_page(PAGE)
    shutil.copytree(again / "scratch" / "run" / "web", again / "live" / "web")
    return item.source_id, PAGE


MISSING_PAGE = "web-0123456789ab"


def test_w5_a_retained_cpdr_handoff_citing_a_page_absent_from_the_index_is_rejected_on_resume(
    tmp_path, provider
):
    from test_web_lookup_tools import PAGE

    retained = retained_cpdr(tmp_path, provider)
    response = retained[2]
    again = tmp_path / "again"
    (again / "live" / "web").mkdir(parents=True)
    (again / "live" / "web" / "index.jsonl").write_text("")
    bad = cites_a_page(response, MISSING_PAGE, PAGE)
    with pytest.raises(ValueError, match="cpos_retained_rejected: CP-DR") as raised:
        resume_with(retained, bad, again)
    assert MISSING_PAGE in str(raised.value)
    assert "retained web pages could not be read" not in str(raised.value)


def test_w5_the_same_retained_handoff_with_its_page_in_the_index_is_accepted(tmp_path, provider):
    retained = retained_cpdr(tmp_path, provider)
    response = retained[2]
    again = tmp_path / "again"
    sid, url = retain_page(again)
    good = cites_a_page(response, sid, url)
    resume_with(retained, good, again)
    assert json.loads((again / "live" / "loop.json").read_text())["web_lookup"] is True


def test_w5_with_lookup_off_a_retained_handoff_is_checked_as_before(tmp_path, provider):
    from test_web_lookup_tools import PAGE

    retained = retained_cpdr(tmp_path, provider, kind="synthetic")
    response = retained[2]
    bad = cites_a_page(response, MISSING_PAGE, PAGE)
    resume_with(retained, bad, tmp_path / "again")
    assert "web_lookup" not in json.loads((tmp_path / "again/live/loop.json").read_text())


def test_w5_a_damaged_index_rejects_a_retained_cpdr_handoff_with_one_plain_issue(
    tmp_path, provider
):
    retained = retained_cpdr(tmp_path, provider)
    response = retained[2]
    again = tmp_path / "again"
    (again / "live" / "web").mkdir(parents=True)
    (again / "live" / "web" / "index.jsonl").write_text('{"bytes": "x"}\n{"bytes": 1}\n')
    from test_web_lookup_tools import PAGE

    with pytest.raises(ValueError, match="cpos_retained_rejected: CP-DR") as raised:
        resume_with(retained, cites_a_page(response, MISSING_PAGE, PAGE), again)
    assert "retained web pages could not be read" in str(raised.value)
    assert str(tmp_path) not in str(raised.value)


def test_w5_a_damaged_index_accepts_a_retained_cpdr_handoff_that_cites_no_web_page(
    tmp_path, provider
):
    retained = retained_cpdr(tmp_path, provider)
    again = tmp_path / "again"
    (again / "live" / "web").mkdir(parents=True)
    (again / "live" / "web" / "index.jsonl").write_text('{"bytes": "x"}\n{"bytes": 1}\n')
    resume_with(retained, retained[2], again)  # as the live write accepted it


def test_distinct_uncharged_starts_in_one_call_are_counted_apart_and_one_attempt_once(tmp_path):
    base = {"module": "CP-5", "call_index": 3, "reason": "started, no completion reported"}
    events_dir(
        tmp_path,
        ("compaction_uncharged", {**base, "attempt_id": "a"}),
        ("compaction_uncharged", {**base, "attempt_id": "b"}),
        ("compaction_uncharged", {**base, "attempt_id": "b"}),  # the same attempt again
    )
    (line,) = cpos_launch._charge_notes(tmp_path)
    assert line.startswith("Charged excludes 2 context summaries")


def test_a_malformed_late_amount_is_shown_as_unreadable_and_the_rest_still_totals(tmp_path):
    late = {"module": "CP-8", "call_index": 1}
    events_dir(
        tmp_path,
        ("compaction_charge_late", {**late, "usd": "unknown", "attempt_id": "a"}),
        ("compaction_charge_late", {**late, "usd": "0.25", "attempt_id": "b"}),
    )
    (line,) = cpos_launch._charge_notes(tmp_path)
    assert line == (
        "Charged excludes USD 0.25 of context-summary charges reported after their module ended "
        "(CP-8), and 1 amount that could not be read; they were not settled."
    )


def test_a_start_with_no_end_in_the_events_is_disclosed_though_the_run_was_killed(tmp_path):
    began = {"module": "CP-8", "call_index": 2}
    events_dir(
        tmp_path,
        ("context_compaction_started", {**began, "attempt_id": "a"}),
        ("context_compaction_started", {**began, "attempt_id": "b"}),
        ("context_compacted", {**began, "attempt_id": "b", "applied": True, "usd": "0.1"}),
    )
    (line,) = cpos_launch._charge_notes(tmp_path)
    assert line == (
        "Charged excludes 1 context summary with no reported charge (CP-8); Copilot may bill them."
    )


def test_a_start_already_disclosed_is_not_counted_again_from_its_start_event(tmp_path):
    began = {"module": "CP-8", "call_index": 2, "attempt_id": "a"}
    events_dir(
        tmp_path,
        ("context_compaction_started", began),
        ("compaction_uncharged", {**began, "reason": "started, no completion reported"}),
    )
    (line,) = cpos_launch._charge_notes(tmp_path)
    assert line.startswith("Charged excludes 1 context summary ")


def test_a_start_reported_uncharged_then_charged_late_is_only_the_late_charge(tmp_path):
    began = {"module": "CP-8", "call_index": 2, "attempt_id": "a"}
    events_dir(
        tmp_path,
        ("context_compaction_started", began),
        ("compaction_uncharged", {**began, "reason": "started, no completion reported"}),
        ("compaction_charge_late", {**began, "usd": "0.1"}),
    )
    (line,) = cpos_launch._charge_notes(tmp_path)
    assert line.startswith("Charged excludes USD 0.1 ")


def test_attemptless_starts_are_matched_to_attemptless_ends_by_count(tmp_path):
    began = {"module": "CP-8", "call_index": 2}
    events_dir(
        tmp_path,
        ("context_compaction_started", began),
        ("context_compaction_started", began),
        ("context_compacted", {**began, "applied": True, "usd": "0.1"}),
    )
    (line,) = cpos_launch._charge_notes(tmp_path)
    assert line.startswith("Charged excludes 1 context summary ")


# ---- C1 (owner ruling, 2026-11-13): CP-1's money tables are in the issuer's own currency.
def gbp(raw: str) -> str:
    return (
        raw.replace("| USD | US$m |", "| GBP | GBPm |")
        .replace("USD millions", "GBP millions")
        .replace("US$m", "GBPm")
    )


def test_a_gbp_issuers_cp1_handoff_is_accepted_and_its_strip_is_in_gbpm(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = gbp(answer(context, list(prepared.plan.layout.routes)))
    assert "US$" not in raw and "GBPm" in raw
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()
    block = strip_of(prepared, raw, tmp_path, "model-chart-strip")
    liquidity, ladder = block.figures[2], block.figures[3]
    assert liquidity.chart.unit == ladder.chart.unit == "GBPm"
    assert [m.value for m in liquidity.chart.marks][:2] == [Decimal(300), Decimal(450)]
    assert "US$" not in block.model_dump_json()


def test_a_gbp_strip_fact_states_gbp_and_never_usd(tmp_path):
    prepared, _task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = gbp(answer(context, list(prepared.plan.layout.routes)))
    routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-1")
    own = prepared.layout.model_copy(
        update={
            "blocks": tuple(dict.fromkeys(r.block_id for r in routes)),
            "routes": routes,
            "front": (),
        }
    )
    (tmp_path / "cp-1.md").write_text(raw)
    handoff = HandoffInput(path="cp-1.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    request = DeliveryRequest(run=prepared.plan.run, handoffs={"CP-1": handoff}, layout=own)
    files = markdown_files(request, tmp_path)
    view = json.loads(files["view.json"])
    typed = [
        f
        for m in view["modules"]
        for f in m["facts"]
        if f["table_id"].startswith("chart-") and f["status"] == "known" and f["unit"] == "MILLIONS"
    ]
    assert typed and {f["currency"] for f in typed} == {"GBP"}
    assert b"US$" not in files["report-view.json"]


def gapped_gbp_strip(prepared, context, monkeypatch):
    monkeypatch.setitem(
        CHART_TABLES, "Chart data: liquidity", NON_USD_TABLES["Chart data: liquidity"]
    )
    monkeypatch.setitem(
        CHART_TABLES, "Chart data: debt maturities", NON_USD_TABLES["Chart data: debt maturities"]
    )
    return gbp(answer(context, list(prepared.plan.layout.routes)))


def test_an_all_gap_strip_figure_on_a_gbp_handoff_is_labelled_gbpm_not_us_dollars(
    tmp_path, monkeypatch
):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = gapped_gbp_strip(prepared, context, monkeypatch)
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()
    block = strip_of(prepared, raw, tmp_path, "model-chart-strip")
    liquidity, ladder = block.figures[2], block.figures[3]
    assert all(m.value is None for f in (liquidity, ladder) for m in f.chart.marks)
    assert liquidity.chart.unit == ladder.chart.unit == "GBPm"
    assert "US$" not in block.model_dump_json()


def test_an_all_gap_strip_figure_with_no_single_statement_currency_has_no_unit(
    tmp_path, monkeypatch
):
    prepared, _task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = gapped_gbp_strip(prepared, context, monkeypatch).replace(
        "GBP millions", "Not supplied: no unit"
    )
    block = strip_of(prepared, raw, tmp_path, "model-chart-strip")
    assert block.figures[2].chart.unit is block.figures[3].chart.unit is None
    assert "US$" not in block.model_dump_json()


def test_a_strip_figure_in_two_units_is_refused_by_the_adapter(tmp_path):
    prepared, _task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = gbp(answer(context, list(prepared.plan.layout.routes)))
    mixed = raw.replace("| FY2024 | 275 | 400 | GBPm |", "| FY2024 | 275 | 400 | EURm |")
    assert mixed != raw
    with pytest.raises(ValueError, match="one unit"):
        strip_of(prepared, mixed, tmp_path, "model-chart-strip")


def test_gbp_tables_under_usd_statements_are_sent_back_naming_the_money_unit(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes)).replace("US$m", "GBPm")
    issues = _checked_handoff(task, raw.encode(), checker(prepared.layout))
    assert any("`US$m`" in i for i in issues), issues


def test_gbp_statements_with_us_dollar_tables_are_sent_back_naming_the_money_unit(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes)).replace("USD millions", "GBP millions")
    issues = _checked_handoff(task, raw.encode(), checker(prepared.layout))
    assert any("`GBPm`" in i for i in issues), issues


# docs/rulings/2026-11-16-reporting-currency-from-sources.md: the money tables of CP-2D, CP-3C and
# CP-4C take CP-1's money unit (K1-K5 of the PR 2 task 1 answer key).
MONEY_TABLES = {
    "CP-2D": ("Chart data: liquidity bridge",),
    "CP-3C": ("Chart data: refinancing need",),
    "CP-4C": (
        "Chart data: value allocation \u2014 scenario 1",
        "Chart data: value allocation \u2014 scenario 2",
        "Chart data: value allocation \u2014 scenario 3",
    ),
}
GBP_CP1 = UPSTREAM.replace(b"USD millions", b"GBP millions")
NO_UNIT_CP1 = UPSTREAM.replace(b"USD millions", b"n/a")


def money_table_issues(module, tmp_path, raw_edit, cp1):
    fresh = tmp_path / f"run{len(list(tmp_path.iterdir()))}"  # one prepared run per call
    fresh.mkdir()
    prepared, _task, context = good_task(fresh, module)
    raw = raw_edit(answer(context, list(prepared.plan.layout.routes)))
    routes = [r for r in prepared.plan.layout.routes if r.module_id == module]
    heads = tuple(f"### {h}" for h in MONEY_TABLES[module])
    return [
        i
        for i in cpos_launch._owned_issues(module, routes, raw, cp1)
        if any(h[4:] in i for h in heads)
    ]


@pytest.mark.parametrize("module", sorted(MONEY_TABLES))
def test_a_money_table_in_gbpm_passes_a_gbp_cp1_handoff_and_is_sent_back_by_a_usd_one(
    tmp_path, module
):
    def gbp_answer(raw):
        return raw.replace("US$m", "GBPm")

    assert money_table_issues(module, tmp_path, gbp_answer, GBP_CP1) == []
    sent_back = money_table_issues(module, tmp_path, gbp_answer, UPSTREAM)
    assert sent_back and any("`US$m`" in i for i in sent_back), sent_back


@pytest.mark.parametrize("module", sorted(MONEY_TABLES))
def test_a_usd_run_states_us_dollars_in_the_three_money_tables(tmp_path, module):
    assert money_table_issues(module, tmp_path, lambda raw: raw, UPSTREAM) == []


@pytest.mark.parametrize("module", sorted(MONEY_TABLES))
def test_a_money_table_in_two_units_is_sent_back(tmp_path, module):
    def two_units(raw):
        raw = raw.replace("US$m", "GBPm")
        head = f"### {MONEY_TABLES[module][0]}"
        start = raw.index(head)
        end = raw.find("\n### ", start + 1)
        end = len(raw) if end < 0 else end
        section = raw[start:end]
        cut = section.rindex("GBPm")
        return raw[:start] + section[:cut] + "EURm" + section[cut + 4 :] + raw[end:]

    issues = money_table_issues(module, tmp_path, two_units, GBP_CP1)
    assert any("EURm" in i for i in issues), issues


@pytest.mark.parametrize("module", sorted(MONEY_TABLES))
def test_with_no_money_unit_a_stated_number_is_sent_back_and_a_gap_table_passes(tmp_path, module):
    stated = money_table_issues(module, tmp_path, lambda raw: raw, NO_UNIT_CP1)
    assert stated and all(cpos_launch.NO_MONEY in i for i in stated), stated
    gap = "Not supplied: no money unit"

    def gapped(raw):
        out = []
        heads = {f"### {h}" for h in MONEY_TABLES[module]}
        inside = False
        for line in raw.splitlines():
            inside = line in heads if line.startswith("### ") else inside
            if inside and re.match(r"\| (?!Step|Period|---)", line):
                cells = line.split("|")[1:-1]
                cells = [cells[0].strip()] + [gap] * (len(cells) - 3) + ["n/a", "Synthetic."]
                line = "| " + " | ".join(cells) + " |"
            out.append(line)
        return "\n".join(out)

    assert money_table_issues(module, tmp_path, gapped, NO_UNIT_CP1) == []


def test_the_three_money_tables_say_the_money_unit_and_no_other_non_cp1_selector_changed():
    # docs/rulings/2026-11-16-reporting-currency-from-sources.md. The digest covers the selectors of
    # every OWNER_TABLES entry of a module other than CP-1 except the three money tables (CP-2D
    # liquidity bridge, CP-3C refinancing need, CP-4C value allocation 1-3); it is recomputed over
    # exactly that set, which is the old set's selectors minus those five.
    money = {h for hs in MONEY_TABLES.values() for h in hs}
    text = "\n".join(
        cpos_launch._selector(t)
        for module in sorted(cpos_launch.OWNER_TABLES)
        if module != "CP-1"
        for t in cpos_launch.OWNER_TABLES[module]
        if t.heading not in money
    )
    # 2026-11-25 (owner: "do the six fixes"; docs/sweeps/2026-11-25-instruction-length/REPORT.md,
    # pilot): CP-4's covenant headroom rule now names the four Direction words the check accepts.
    # Every first write of CP-4 in the pilot (8, 6 and 10 rows in groups A, B and C) was refused
    # for a Direction cell written as a sentence. The digest before that sentence was added was
    # e6bfd348c1203b10264690575bc35bcaf8238b92c4d05c3c633b7f28d174785d. The same day (owner: "fix
    # the CP-2H chart wording too") CP-2H's rating-trigger rule names the same four words: it had
    # the same gap, though no run had shown it. The digest between the two changes was
    # a1a72e49a5c219376701ecec6380aeb64fe84c7166110932964714110932ac41.
    digest = "3433458d02b7ec9c06249a59d304d1a82b19f8fdc12b00deae3863ebee9117c8"
    assert hashlib.sha256(text.encode()).hexdigest() == digest
    assert "the money unit" not in text
    for module, headings in MONEY_TABLES.items():
        for table in cpos_launch.OWNER_TABLES[module]:
            if table.heading not in headings:
                continue
            selector = cpos_launch._selector(table)
            # The definition (ruling 2026-11-16) is the only place `US$m` appears.
            bare = selector.replace(MONEY_UNIT_DEFINITION, "")
            assert "the money unit" in selector and "US$m" not in bare, table.heading
            assert cpos_launch.CURRENCY_RULE not in selector
    for table in cpos_launch.OWNER_TABLES["CP-1"]:
        if table.chart_unit != cpos_launch.MONEY:
            continue
        selector = cpos_launch._selector(table)
        assert "the money unit" in selector and "US$m" not in selector, table.heading
        assert cpos_launch.CURRENCY_RULE not in selector
    assert "The money unit is `US$m` when your statements are in USD" in cpos_launch.CP1_CHECK_BLOCK


# CP1_CHECK_BLOCK before the money-unit fix. Re-pinned 2026-11-16 (PR 46 review F3; ruling
# docs/rulings/2026-11-16-reporting-currency-from-sources.md): "A figure in another currency is
# `Not supplied: reported in <unit>`" gains "unless converted at a rate the sources state, as
# step 3 allows"; nothing else in the block changed (was 0e1cae26d664...).
# Re-pinned 2026-12-15 (CF-1): the block gains the one year-earlier sentence for the latest
# interim period of the income and cash flow statements (was cb7ecce13372...); nothing else changed.
CP1_CHECK_DIGEST = "77c6d2d58420f730ee42eab09b6118ed3d22506814259e6f1e3e082859b2d350"
MONEY_UNIT_DEFINITION = (
    "The money unit is the unit of Financial foundation's statements: `US$m` when they are in "
    "USD, else their currency code and `m` (`GBPm`, `EURm`, `CHFm`), in millions."
)


@pytest.mark.parametrize("module", sorted(MONEY_TABLES))
def test_the_instructions_of_the_three_money_modules_define_the_money_unit(tmp_path, module):
    # docs/rulings/2026-11-16-reporting-currency-from-sources.md: only CP-1's check block defined
    # it, so these three modules were told an undefined term.
    prepared, *_ = good_task(tmp_path, module)
    text = (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()
    assert text.count(MONEY_UNIT_DEFINITION) == 1


MONEY_UNIT_FOREIGN_FACILITY = (
    "A debt instrument in another currency enters at Financial foundation's T4.18 `Reporting "
    "Currency Amount`; an amount it does not state in its statements' currency is `Not supplied: "
    "<reason>`, and a total that needs it is not calculable with that reason, never partial. "
    "Never convert at a rate of your own."
)


@pytest.mark.parametrize("module", sorted(MONEY_TABLES))
def test_the_instructions_of_the_three_money_modules_say_how_a_foreign_facility_enters(
    tmp_path, module
):
    # Final review M1 (docs/rulings/2026-11-16-reporting-currency-from-sources.md): CP-3C and
    # CP-4C were never told, and CP-3C's method says to convert upstream.
    prepared, *_ = good_task(tmp_path, module)
    text = (tmp_path / "out" / prepared.plan.instructions[module].path).read_text()
    assert text.count(MONEY_UNIT_FOREIGN_FACILITY) == 1
    assert text.count(MONEY_UNIT_DEFINITION + " " + MONEY_UNIT_FOREIGN_FACILITY) == 1


def test_cp1_check_block_is_unchanged_by_the_money_unit_definition():
    assert MONEY_UNIT_DEFINITION not in cpos_launch.CP1_CHECK_BLOCK
    # The same ruling's method-text change (branch claude/reporting-currency-method-text) widened
    # only the block's unit example, `USD millions` to `UNIT_EXAMPLE`; put back, the block is the
    # one pinned.
    shown = f"({cp1_check.UNIT_EXAMPLE})"
    assert cpos_launch.CP1_CHECK_BLOCK.count(shown) == 1
    before = cpos_launch.CP1_CHECK_BLOCK.replace(shown, "(`USD millions`)")
    assert hashlib.sha256(before.encode()).hexdigest() == CP1_CHECK_DIGEST


def test_a_non_usd_reporting_currency_no_longer_limits_the_chart_strip():
    # The owner's C1 ruling reverses the expectation that the strip is US$m only.
    assert "chart-strip-usd" not in {rule.key for rule in RULES}
    key_text = (ROOT / "tests/fixtures/run-expectations/outcome-key.json").read_text()
    assert "chart-strip-usd" not in key_text and "US$m only" not in key_text


# ---- C2 (owner ruling, 2026-11-13): an issuer that states only an adjusted EBITDA heads the
# leverage and interest-cover columns with the adjusted names, tied to the adjusted register rows.
ADJ_LEVERAGE = ("Total debt / adjusted EBITDA", "Net debt / adjusted EBITDA")
ADJ_COVER = "Adjusted EBITDA / cash interest"


def adjusted_only_answer(raw: str, unit: str = "USD millions") -> str:
    """The checked fixture as an issuer states it that gives only an adjusted EBITDA: reported
    EBITDA a stated gap, the three register rows and both chart tables on the adjusted names."""
    reported = f"| EBITDA (Reported) | 400 | 500 | {unit} | Synthetic. | annual.txt |"
    adjusted = reported.replace("Reported", "Adjusted")
    swaps = (
        (reported, reported.replace("400 | 500", f"{GAP} | {GAP}") + "\n" + adjusted),
        ("| Total debt / EBITDA | n / d |", f"| {ADJ_LEVERAGE[0]} | n / d |"),
        ("| Net debt / EBITDA | n / d |", f"| {ADJ_LEVERAGE[1]} | n / d |"),
        ("| EBITDA / cash interest | n / d |", f"| {ADJ_COVER} | n / d |"),
        (
            "| Period | Total debt / EBITDA | Net debt / EBITDA |",
            f"| Period | {ADJ_LEVERAGE[0]} | {ADJ_LEVERAGE[1]} |",
        ),
        ("| Period | EBITDA / cash interest |", f"| Period | {ADJ_COVER} |"),
    )
    for old, new in swaps:
        assert old in raw, old
        raw = raw.replace(old, new)
    return raw


def test_chart_issues_accept_the_adjusted_names_for_the_two_ratio_tables_only():
    lev = (
        "### Chart data: leverage\n\n| Period | {} | {} | Reporting unit | Basis and limitation |\n"
    )
    lev += "| --- | --- | --- | --- | --- |\n| FY2024 | 5.96 | 4.46 | x | Synthetic. |\n"
    cover = "### Chart data: interest cover\n\n"
    cover += "| Period | {} | Reporting unit | Basis and limitation |\n"
    cover += "| --- | --- | --- | --- |\n| FY2024 | 3.60 | x | Synthetic. |\n"
    s1, s2 = (
        cpos_launch._chart_route("model-chart-strip", "S.1"),
        cpos_launch._chart_route("model-chart-strip", "S.2"),
    )
    assert cpos_launch.chart_issues(lev.format(*ADJ_LEVERAGE), s1) == ()
    assert cpos_launch.chart_issues(cover.format(ADJ_COVER), s2) == ()
    mixed = cpos_launch.chart_issues(lev.format("Total debt / EBITDA", ADJ_LEVERAGE[1]), s1)
    assert mixed and "needs the table headed" in mixed[0]
    # Any other table keeps its one header: liquidity has no adjusted twin.
    liquidity = cpos_launch._chart_route("model-chart-strip", "S.3")
    wrong = CHART_TABLES["Chart data: liquidity"].replace("| Cash |", "| Adjusted cash |")
    assert cpos_launch.chart_issues(
        f"### Chart data: liquidity\n\n{wrong}\n", liquidity, money="US$m"
    )


def test_the_check_block_says_when_the_adjusted_names_head_the_chart_columns():
    words = (
        "Where `EBITDA (Reported)` is `Not supplied:` in every period and `EBITDA (Adjusted)` is "
        "stated, head the leverage and interest-cover columns with the adjusted names instead; "
        "never mix the two."
    )
    block = cpos_launch.CP1_CHECK_BLOCK
    assert words in block
    adjusted = ", ".join(f"`{m.name}`" for m in cp1_check.METRICS[3:])
    assert block.index(adjusted) < block.index(words) < block.index("`Period` is the Period cell")


@pytest.mark.parametrize("currency", ["USD", "GBP"])
def test_an_adjusted_only_handoff_is_accepted_and_its_strip_says_adjusted(tmp_path, currency):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    raw = adjusted_only_answer(*((gbp(raw), "GBP millions") if currency == "GBP" else (raw,)))
    assert _checked_handoff(task, raw.encode(), checker(prepared.layout)) == ()
    block = strip_of(prepared, raw, tmp_path, "model-chart-strip")
    lead, cover = block.figures[0], block.figures[1]
    assert lead.chart.series == ADJ_LEVERAGE and cover.chart.series == (ADJ_COVER,)
    assert [m.value for m in lead.chart.marks] == [
        Decimal("3.75"),
        Decimal("3.00"),
        Decimal("2.80"),
        Decimal("2.25"),
    ]
    # The reported names label no adjusted figure anywhere in what delivery writes.
    routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-1")
    own = prepared.layout.model_copy(
        update={
            "blocks": tuple(dict.fromkeys(r.block_id for r in routes)),
            "routes": routes,
            "front": (),
        }
    )
    handoff = HandoffInput(path="cp-1.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    request = DeliveryRequest(run=prepared.plan.run, handoffs={"CP-1": handoff}, layout=own)
    (tmp_path / "cp-1.md").write_text(raw)
    for name, content in markdown_files(request, tmp_path).items():
        text = content.decode() if isinstance(content, bytes) else content
        assert "Total debt / EBITDA" not in text and "Net debt / EBITDA" not in text, name


def test_adjusted_names_beside_stated_reported_ebitda_are_sent_back(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    swapped = adjusted_only_answer(raw).replace(
        f"| EBITDA (Reported) | {GAP} | {GAP} |", "| EBITDA (Reported) | 400 | 500 |"
    )
    issues = _checked_handoff(task, swapped.encode(), checker(prepared.layout))
    assert any("so the chart columns are the reported ones" in i for i in issues), issues


@pytest.mark.parametrize(
    "unit",
    [
        "US$m (USD)",
        "US$m (USD millions)",
        "US$m, except per-share US$",
        "US$m (ALL figures)",
        "TOP line, US$m",
        "US$m (MOP-linked pegs, ALL sourced)",
    ],
)
def test_the_chart_units_own_currency_or_a_capitalised_word_is_not_another_currency(unit):
    (issue,) = debt_stack_issues(DEBT_UNIT_ROW.format(unit))
    assert "must be exactly `US$m`" in issue
    assert "Not supplied: reported in" not in issue


@pytest.mark.parametrize("unit", ["GBPm", "EUR millions", "£m", "US$m / GBPm", "US$m and EUR"])
def test_a_cell_with_a_different_currency_in_a_currency_position_keeps_the_gap_advice(unit):
    (issue,) = debt_stack_issues(DEBT_UNIT_ROW.format(unit))
    assert f"write `Not supplied: reported in {unit}`" in issue


# ---- fix round H (two reviews of the C1 and C2 changes)
def test_a_non_cp1_us_dollar_strip_route_keeps_currency_usd(tmp_path):
    """Only CP-1 states its own currency (C1); any other module's `US$m` route is in US dollars
    and its facts say so, as they did before C1 made it None."""
    prepared, _task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    routes = tuple(
        r.model_copy(update={"module_id": "CP-2D"})
        for r in prepared.layout.routes
        if r.module_id == "CP-1" and r.kind == "chart"
    )
    assert {r.chart_unit for r in routes} == {"x", "US$m"}
    own = prepared.layout.model_copy(
        update={
            "blocks": tuple(dict.fromkeys(r.block_id for r in routes)),
            "routes": routes,
            "front": (),
        }
    )
    (tmp_path / "cp-2d.md").write_text(raw)
    handoff = HandoffInput(path="cp-2d.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    request = DeliveryRequest(run=prepared.plan.run, handoffs={"CP-2D": handoff}, layout=own)
    view = json.loads(markdown_files(request, tmp_path)["view.json"])
    typed = [
        f
        for m in view["modules"]
        for f in m["facts"]
        if f["table_id"].startswith("chart-") and f["status"] == "known" and f["unit"] == "MILLIONS"
    ]
    assert typed and {f["currency"] for f in typed} == {"USD"}


def test_only_the_two_ratio_tables_say_the_adjusted_names_may_head_their_columns():
    allowed = "adjusted names where `Checked tables` allows"
    for figure in ("S.1", "S.2"):
        route = cpos_launch._chart_route("model-chart-strip", figure)
        assert allowed in cpos_launch._selector(route), figure
    for figure in ("S.3", "S.4"):
        route = cpos_launch._chart_route("model-chart-strip", figure)
        assert "adjusted" not in cpos_launch._selector(route), figure


# --- CP-6A within CP-6 (owner, 2026-11-15: "module cp-6A within cp-6 should be fully functional")
# The six postures as the method's Step 8 lists them (REF_CP-6A_08), copied by hand.
METHOD_POSTURES = (
    *("Include", "Avoid", "Resize-Reduce", "Resize-Increase", "Maintain-Hold"),
    "Requires More Work",
)


@pytest.mark.parametrize("pathway", ["credit_snapshot", "portfolio_decision"])
def test_cp6_is_asked_for_the_portfolio_debate_registers_and_posture(tmp_path, pathway):
    _, texts = all_instructions(tmp_path, pathway)
    head, _, method = texts["CP-6"].partition(cpos_launch.METHOD_MARK)
    opening = "Portfolio debate: the method's absorbed CP-6A phase is part of this run."
    assert head.count(opening) == 1
    assert "registers T6E.4, T6E.6, T6E.7 and T6E.11" in head
    assert "headed exactly `### Portfolio posture`, after `### Limitations`" in head
    assert "starts exactly `Final Sizing Posture: ` followed by one of" in head
    for posture in METHOD_POSTURES:
        assert posture in head.partition("followed by one of")[2].partition(".")[0], posture
    assert "ends with its Basis line" in head
    # The method is sent whole and its scope section no longer excludes CP-6A's registers.
    assert "=== docs/reuse/selected-methods/skills/cp-6-ic-debate-challenge/references/" in method
    assert "REF_CP-6A_STEPS.md sha256 " in method
    scope = method.rpartition("Register scope in this transport:")[2]
    assert "T6E" not in scope and "T6A.6" not in scope and "T6A.11" in scope
    for module, text in texts.items():
        if module != "CP-6":
            assert "Portfolio debate: the method's absorbed CP-6A" not in text, module


def cp6_checked(tmp_path: Path, edit=lambda raw: raw) -> tuple[str, ...]:
    prepared, task, context = good_task(tmp_path, "CP-6", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert "### Portfolio posture" in raw and "### T6E.4 - Register" in raw
    return _checked_handoff(task, edit(raw).encode(), checker(prepared.layout))


def test_a_complete_cp6_handoff_with_the_portfolio_debate_passes(tmp_path):
    assert cp6_checked(tmp_path) == ()


@pytest.mark.parametrize("posture", METHOD_POSTURES)
def test_each_method_posture_is_accepted(tmp_path, posture):
    issues = cp6_checked(
        tmp_path, lambda raw: raw.replace("Posture: Requires More Work.", f"Posture: {posture}.")
    )
    assert issues == ()


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        # The section is missing (a handoff written to the old scope).
        (
            "### Portfolio posture\n\nLead: The sizing posture requires more work\n"
            + CP6A_POSTURE
            + "\n",
            "",
            "under `### Portfolio posture`",
        ),
        # The heading is renamed.
        ("### Portfolio posture", "### Portfolio view", "under `### Portfolio posture`"),
        # The section is empty.
        (CP6A_POSTURE, "", "under `### Portfolio posture`"),
        # A posture outside the method's six.
        ("Posture: Requires More Work.", "Posture: Overweight.", "the method's formulation"),
        ("Posture: Requires More Work.", "Posture: Includes.", "the method's formulation"),
        ("Posture: Requires More Work.", "Posture: Resize.", "the method's formulation"),
        # The formulation is not the first sentence.
        ("Final Sizing Posture: ", "We hold that the Final Sizing Posture: ", "formulation"),
        # Lower-case wording is not the method's formulation.
        ("Final Sizing Posture: ", "final sizing posture: ", "the method's formulation"),
        # Only a Basis line: alone it ends no paragraph, so it is read as a sentence.
        (CP6A_POSTURE, "Basis: annual.txt, page 2", "portfolio debate's posture"),
        # A CP-6A register is left out.
        ("### T6E.7 - Register", "### Decision matrix", "Missing registers: T6E.7"),
    ],
)
def test_a_cp6_handoff_without_the_portfolio_debate_is_refused(tmp_path, old, new, complaint):
    issues = cp6_checked(tmp_path, lambda raw: raw.replace(old, new, 1))
    assert any(complaint in issue for issue in issues), issues


def test_a_source_reference_in_the_posture_sentence_instead_of_a_basis_line_is_refused(tmp_path):
    """The reader sentence rules hold the section as they hold every shown section: a page
    locator or module code in the sentence belongs in its Basis line."""
    issues = cp6_checked(
        tmp_path,
        lambda raw: raw.replace(
            "established.\nBasis: annual.txt, page 2",
            "established, as annual.txt page 2 and CP-3 show.",
        ),
    )
    assert any("no page locator" in i and "Portfolio posture" in i for i in issues), issues
    assert any("no module code" in i and "Portfolio posture" in i for i in issues), issues


@pytest.mark.parametrize(
    "written",
    [
        "**Final Sizing Posture: Avoid.**",
        "**Final Sizing Posture:** Avoid.",
        "Final Sizing Posture: **Avoid**.",
        "- Final Sizing Posture: `Avoid`.",
    ],
)
def test_emphasis_around_the_formulation_is_not_wording(tmp_path, written):
    issues = cp6_checked(
        tmp_path, lambda raw: raw.replace("Final Sizing Posture: Requires More Work.", written)
    )
    assert issues == ()


def test_a_blocked_cp6_owes_no_posture_section():
    blocked = "---\nmodule_status: Blocked\n---\n# CP-6\n\n## Findings\n\n### Bottom line\n"
    assert cpos_launch.posture_issues("CP-6", blocked) == ()
    assert cpos_launch.posture_issues("CP-6", blocked.replace("Blocked", "Complete")) != ()


def test_only_cp6_owes_the_posture_section():
    for module in METHODS:
        if module != "CP-6":
            assert cpos_launch.posture_issues(module, "## Findings\n") == (), module


# SYNTHETIC registers in the transport layout; the expected values are worked by hand in
# tests/test_method_scripts.py (USD m: 400 + 85 - 15 - 42 - 8 - 55 - 60 - 12 + 7 = 300).
T2E5 = """### T2E.5 - 12-Month Liquidity Bridge

| Bridge Item | Amount | Currency and Scale | Status | Source Trace |
|---|---|---|---|---|
| Beginning accessible liquidity | 400 | USD m | Calculated | S1 |
| Operating cash inflow/outflow | 85 | USD m | Reported | S1 |
| Working-capital impact | -15 | USD m | Reported | S1 |
| Cash interest | 42 | USD m | Reported | S1 |
| Cash taxes | 8 | USD m | Reported | S1 |
| Mandatory capex | 55 | USD m | Reported | S1 |
| Debt amortization/maturities | 60 | USD m | Reported | S1 |
| Other cash uses | 12 | USD m | Reported | S1 |
| Committed inflows | 7 | USD m | Reported | S1 |
| Ending accessible liquidity | {ending} | USD m | Calculated | S1 |

"""

# SYNTHETIC, EUR m, horizon 2 years: due 300 + 450 = 750; liquidity 220 + (400 - 150) = 470;
# gap 750 - (470 + 80) = 200 (worked in tests/test_method_scripts.py).
FUNDING = """### T3D.2 - Maturity Wall and Refinancing Register

| Instrument | Amount | Currency | Scale | Maturity Date | Years to Maturity | Seniority / Lien \
| Coupon / Margin | Fixed / Floating | Call Date | Refinancing Pressure | Credit Implication \
| Source Trace |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Term Loan A | 300 | EUR | m | 2026-09-30 | 1.5 | 1L | 5.0% | Floating | Non-call | High \
| Synthetic. | S1 |
| Senior Notes | 450 | EUR | m | 2027-03-31 | 2.0 | Senior | 6.5% | Fixed | 2026-03-31 | Medium \
| Synthetic. | S1 |
| Term Loan B | 900 | EUR | m | 2030-03-31 | 5.0 | 1L | 5.5% | Floating | Non-call | Low \
| Synthetic. | S1 |

### Funding gap

| Line | Amount | Drawn | Years | Committed | Currency | Scale |
|---|---|---|---|---|---|---|
| Horizon | — | — | 2 | — | — | — |
| Cash | 220 | — | — | — | EUR | m |
| Facility: RCF | 400 | 150 | 3.0 | Yes | EUR | m |
| Forecast free cash flow | 80 | — | — | — | EUR | m |
| Maturities due | 750 | — | — | — | EUR | m |
| Available liquidity | 470 | — | — | — | EUR | m |
| Funding gap | {ending} | — | — | — | EUR | m |

"""
SCRIPT_TABLES = {"CP-2D": (T2E5, "300", "310"), "CP-3C": (FUNDING, "200", "180")}


@pytest.mark.parametrize("module", ["CP-2D", "CP-3C"])
def test_the_checker_runs_the_method_script_and_sends_back_only_a_disagreement(tmp_path, module):
    (tmp_path / "texts").mkdir()
    assert method_scripts.NOTES[module] in all_texts(tmp_path / "texts")[module]
    prepared, task, context = good_task(tmp_path, module, "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    if module == "CP-3C":
        raw = _without_placeholders(raw, ("T3D.2",))
    # Nothing stated: every figure is not checked and nothing is sent back for it.
    assert not any("recomputes" in issue for issue in base)
    tables, good, bad = SCRIPT_TABLES[module]
    assert raw.count("\n## Calculations") == 1  # the registers go last in `## Findings`
    right = raw.replace("\n## Calculations", "\n" + tables.format(ending=good) + "## Calculations")
    wrong = raw.replace("\n## Calculations", "\n" + tables.format(ending=bad) + "## Calculations")
    # CP-2D: Ending agreed, Months to Empty not checked (no T2E.6 here); CP-3C: all three agreed.
    assert "agreed" in {o.status for o in method_scripts.run(module, right)}
    assert "disagreed" not in {o.status for o in method_scripts.run(module, right)}
    assert set(_checked_handoff(task, right.encode(), check)) - base == set()
    added = set(_checked_handoff(task, wrong.encode(), check)) - base
    (disagreed,) = [o for o in method_scripts.run(module, wrong) if o.status == "disagreed"]
    assert added == {method_scripts.issue(disagreed)}
    assert disagreed.stated == bad and f"recomputes {good} " in method_scripts.issue(disagreed)


# SYNTHETIC, USD m: unhedged 800 - 300 = 500, 500 / 2,000 = 25.0%, 500 x 1% = 5.0 (worked in
# tests/test_method_scripts.py). They replace the placeholder T2F.4 and T2F.5 the answer writes.
T2F4_T2F5 = """### T2F.4 - Unhedged Exposure Table

| Metric | Amount | Formula / Source | Status | Credit Implication | Source Trace |
|---|---|---|---|---|---|
| Total debt | USD 2,000m | T2F.2 | Reported | Synthetic. | S1 |
| Gross floating-rate debt | USD 800m | T2F.2 | Reported | Synthetic. | S1 |
| Hedged floating-rate debt | USD 300m | T2F.3 | Reported | Synthetic. | S1 |
| Unhedged floating-rate debt | USD {unhedged}m | Gross - hedged | Calculated | Synthetic. | S1 |
| Unhedged debt percentage | 25.0% | Unhedged / total | Calculated | Synthetic. | S1 |

### T2F.5 - Rate Sensitivity Table

| Sensitivity | Formula | Source Inputs | Estimated Cash Impact | FCF / Liquidity Implication \
| Status | Source Trace |
|---|---|---|---|---|---|---|
| +100 bps cash-interest impact | Unhedged x 1% | T2F.4 | USD 5.0m | Synthetic. | Calculated \
| S1 |

"""


@pytest.mark.parametrize("pathway", ["credit_snapshot", "earnings_update"])
def test_cp2e_is_checked_by_its_script_on_its_restored_registers(tmp_path, pathway):
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", pathway)
    head, _, method = texts["CP-2E"].partition(cpos_launch.METHOD_MARK)
    assert head.count(method_scripts.NOTES["CP-2E"]) == 1
    scope = method.rpartition("Register scope in this transport:")[2]
    assert "T2F.4" not in scope and "T2F.5" not in scope
    assert "T2F.2" not in scope and "T2F.8" in scope
    prepared, task, context = good_task(tmp_path, "CP-2E", pathway)
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    assert _checked_handoff(task, raw.encode(), check) == ()  # placeholders: not checked
    for ident in ("T2F.4", "T2F.5"):
        placeholder = f"### {ident} - Register\n\n| Item | Value |\n| --- | --- |\n"
        placeholder += "| Observed | Not supplied: nothing to report |\n\n"
        assert raw.count(placeholder) == 1
        raw = raw.replace(placeholder, "")
    right, wrong = (
        raw.replace("\n## Calculations", "\n" + T2F4_T2F5.format(unhedged=u) + "## Calculations")
        for u in ("500", "550")
    )
    assert [o.status for o in method_scripts.run("CP-2E", right)] == ["agreed"] * 3
    assert _checked_handoff(task, right.encode(), check) == ()
    (issue,) = _checked_handoff(task, wrong.encode(), check)
    assert "T2F.4 row `Unhedged floating-rate debt` states 550 USD m" in issue
    assert "recomputes 500 USD m" in issue
    # Hedged above gross is sent back as a contradiction (owner, 2026-11-15: "approved").
    over = right.replace(
        "| Hedged floating-rate debt | USD 300m |", "| Hedged floating-rate debt | USD 900m |"
    )
    (contradiction,) = _checked_handoff(task, over.encode(), check)
    assert "refuses them" in contradiction and "double-counted" in contradiction
    # Without its registers the handoff is refused for them, as for any in-scope register.
    (missing,) = _checked_handoff(task, raw.encode(), check)
    assert "Missing registers: T2F.4, T2F.5." in missing


def test_a_required_registers_missing_column_is_sent_back_by_the_launcher(tmp_path):
    """`completeness_check.py` through the launcher's checker: T2F.4 written without the method's
    `Credit Implication` column is sent back once, naming it; with it, nothing is added (SYNTHETIC,
    ruling 2026-11-15-method-script-checks.md)."""
    prepared, task, context = good_task(tmp_path, "CP-2E", "credit_snapshot")
    raw = _without_placeholders(answer(context, list(prepared.plan.layout.routes)), ("T2F.4",))
    check = checker(prepared.layout)
    full = T2F4_T2F5.format(unhedged="500").split("### T2F.5")[0]
    lacking = full.replace(" Credit Implication |", "").replace(" Synthetic. |", "")
    lacking = lacking.replace("|---|---|---|---|---|---|", "|---|---|---|---|---|")
    base = set(
        _checked_handoff(
            task, raw.replace("\n## Calculations", "\n" + full + "## Calculations").encode(), check
        )
    )
    assert not any("lacks the method's" in i for i in base)
    wrong = raw.replace("\n## Calculations", "\n" + lacking + "## Calculations")
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert added.startswith("T2F.4 lacks the method's column `Credit Implication`")


def _without_placeholders(raw: str, idents: tuple[str, ...]) -> str:
    """The synthetic answer less its `Not supplied` placeholder for each named register."""
    for ident in idents:
        placeholder = f"### {ident} - Register\n\n| Item | Value |\n| --- | --- |\n"
        placeholder += "| Observed | Not supplied: nothing to report |\n\n"
        assert raw.count(placeholder) == 1, ident
        raw = raw.replace(placeholder, "")
    return raw


# SYNTHETIC, USD m, one period and case: gross leverage 4,800 / 1,000 = 4.8x, net
# (4,800 - 500) / 1,000 = 4.3x, coverage 1,000 / 350 = 2.9x, FCF/debt 300 / 4,800 = 6.25%
# (worked in tests/test_method_scripts.py).
T2H456 = """### T2H.4 - Operating forecast outputs

| period | case | revenue (USD m) | EBITDA (USD m) | margin | CFO (USD m) | capex (USD m) \
| FCF (USD m) | evidence/assumption IDs |
|---|---|---|---|---|---|---|---|---|
| FY2025 | Base | Not supplied: synthetic | 1,000 | Not supplied: synthetic \
| Not supplied: synthetic | Not supplied: synthetic | 300 | A1 |

### T2H.5 - Financing and liquidity outputs

| period | case | opening debt/cash (USD m) | issuance (USD m) | repayment (USD m) \
| interest (USD m) | closing debt/cash (USD m) | accessible liquidity (USD m) |
|---|---|---|---|---|---|---|---|
| FY2025 | Base | 5,000 / 400 | 0 | 200 | 350 | 4,800 / 500 | Not supplied: synthetic |

### T2H.6 - Credit metrics outputs

| period | case | gross/net leverage | coverage | FCF/debt | liquidity runway | definition IDs |
|---|---|---|---|---|---|---|
| FY2025 | Base | {gross} / 4.3x | 2.9x | 6.25% | Not supplied: synthetic \
| EBITDA / cash interest |

"""


@pytest.mark.parametrize("pathway", ["credit_snapshot", "distressed_restructuring"])
def test_cp2g_is_checked_by_its_script(tmp_path, pathway):
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", pathway)
    assert (
        texts["CP-2G"].partition(cpos_launch.METHOD_MARK)[0].count(method_scripts.NOTES["CP-2G"])
        == 1
    )
    prepared, task, context = good_task(tmp_path, "CP-2G", pathway)
    raw = forecast_answer(context, list(prepared.plan.layout.routes), REAL_DECLINED_BLOCK)
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    assert not any("recomputes" in issue for issue in base)
    raw = _without_placeholders(raw, ("T2H.4", "T2H.5", "T2H.6"))
    right, wrong = (
        raw.replace("\n## Calculations", "\n" + T2H456.format(gross=g) + "## Calculations")
        for g in ("4.8x", "5.0x")
    )
    assert "agreed" in {o.status for o in method_scripts.run("CP-2G", right)}
    assert set(_checked_handoff(task, right.encode(), check)) == base
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert "T2H.6 row `Gross leverage (FY2025, Base)` states 5.0 x" in added


# SYNTHETIC: max-ratio headroom 5.00 - 4.20 = 0.80x, Compliant (worked in
# tests/test_method_scripts.py).
T4C4 = """### T4C.4 - Headroom Table

| Test | Test Type | Threshold | Current Basis | Formula | Headroom | Status | Limitation \
| Risk Mechanic | Credit Implication | Evidence ID |
|---|---|---|---|---|---|---|---|---|---|---|
| Net leverage | max-ratio | 5.00x | 4.20x | Threshold - current | {headroom} | Compliant \
| Synthetic. | Synthetic. | Synthetic. | E1 |

"""


@pytest.mark.parametrize("pathway", ["credit_snapshot", "covenant_refinancing"])
def test_cp4_is_checked_by_its_script(tmp_path, pathway):
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", pathway)
    head = texts["CP-4"].partition(cpos_launch.METHOD_MARK)[0]
    assert head.count(method_scripts.NOTES["CP-4"]) == 1
    prepared, task, context = good_task(tmp_path, "CP-4", pathway)
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    raw = _without_placeholders(raw, ("T4C.4",))
    right, wrong = (
        raw.replace("\n## Calculations", "\n" + T4C4.format(headroom=h) + "## Calculations")
        for h in ("0.80x", "0.70x")
    )
    assert [o.status for o in method_scripts.run("CP-4", right)] == ["agreed", "agreed"]
    assert set(_checked_handoff(task, right.encode(), check)) == base
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert "T4C.4 row `Headroom: Net leverage` states 0.70 x" in added


# SYNTHETIC, USD m: 900 available, TLB claim 600 -> allocation 600, residual 300 (worked in
# tests/test_method_scripts_rest.py).
T4E5_ONE = """### T4E.5 - Waterfall allocation

| scenario | entity | available value | priority claim | allocation | residual \
| currency and scale | legal evidence ID |
|---|---|---|---|---|---|---|---|
| Base | HoldCo | 900 | Senior secured TLB: 600 | {allocation} | 300 | USD m | L1 |

"""


def test_cp4c_is_checked_by_its_script(tmp_path):
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", "distressed_restructuring")
    head = texts["CP-4C"].partition(cpos_launch.METHOD_MARK)[0]
    assert head.count(method_scripts.NOTES["CP-4C"]) == 1
    prepared, task, context = good_task(tmp_path, "CP-4C", "distressed_restructuring")
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    raw = _without_placeholders(raw, ("T4E.5",))
    right, wrong = (
        raw.replace("\n## Calculations", "\n" + T4E5_ONE.format(allocation=a) + "## Calculations")
        for a in ("600", "550")
    )
    assert set(_checked_handoff(task, right.encode(), check)) == base
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert "T4E.5 row `Allocation: Senior secured TLB (Base, HoldCo)` states 550" in added


# SYNTHETIC: EV/EBITDA peers 9.0, 10.0, 12.0, 14.0x, N = 4: median (10 + 12) / 2 = 11.0x, min
# 9.0x, max 14.0x, no average (gate 5); worked in tests/test_method_scripts_rest.py.
T48_T46 = """### T4.8 - Trading comps

| Entity | EV/EBITDA | Comp Status |
|---|---|---|
| Peer A | 9.0x | Comparable |
| Peer B | 10.0x | Comparable |
| Peer C | 12.0x | Comparable |
| Peer D | 14.0x | Comparable |

### T4.6 - Summary statistics

| Metric | Borrower Value | Peer Avg | Median | Min | Max | Q1 | Q3 | N | Borrower Position |
|---|---|---|---|---|---|---|---|---|---|
| EV/EBITDA | 10.5x | Not calculable | {median} | 9.0x | 14.0x | 9.75x | 12.5x | 4 | Below |

"""


@pytest.mark.parametrize("pathway", ["relative_value", "distressed_restructuring"])
def test_cp1c_is_checked_by_its_script(tmp_path, pathway):
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", pathway)
    head = texts["CP-1C"].partition(cpos_launch.METHOD_MARK)[0]
    assert head.count(method_scripts.NOTES["CP-1C"]) == 1
    prepared, task, context = good_task(tmp_path, "CP-1C", pathway)
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    right, wrong = (
        raw.replace("\n## Calculations", "\n" + T48_T46.format(median=m) + "## Calculations")
        for m in ("11.0x", "12.0x")
    )
    assert set(_checked_handoff(task, right.encode(), check)) == base
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert "T4.6 row `Peer Median: EV/EBITDA` states 12.0 x" in added


# SYNTHETIC: a maximum 6.0x trigger against 5.2x has headroom 6.0 - 5.2 = 0.8x, Compliant (worked
# in tests/test_method_scripts_rest.py).
T2R4_ONE = """### T2R.4 - Quantitative trigger matrix

| agency | rating type | trigger direction | metric | threshold | case/period value | headroom \
| status |
|---|---|---|---|---|---|---|---|
| Moody's | CFR | maximum | Debt/EBITDA | 6.0x | Base FY2025: 5.2x | {headroom} | Compliant |

"""


def test_cp2h_is_checked_by_its_script(tmp_path):
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", "distressed_restructuring")
    head = texts["CP-2H"].partition(cpos_launch.METHOD_MARK)[0]
    assert head.count(method_scripts.NOTES["CP-2H"]) == 1
    prepared, task, context = good_task(tmp_path, "CP-2H", "distressed_restructuring")
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    raw = _without_placeholders(raw, ("T2R.4",))
    right, wrong = (
        raw.replace("\n## Calculations", "\n" + T2R4_ONE.format(headroom=h) + "## Calculations")
        for h in ("0.8x", "1.8x")
    )
    assert set(_checked_handoff(task, right.encode(), check)) == base
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert "T2R.4 row `Headroom: Debt/EBITDA` states 1.8 x" in added


# SYNTHETIC: Revenue 2,100 -> 2,250 is 2,250 / 2,100 - 1 = 7.1% (worked in
# tests/test_method_scripts_rest.py).
T46_CP1B = """### T4.6 - Variance register

| Metric | Comparison Basis | Prior Value | Current Value | Abs Change | % Change | Mgmt Driver \
| Analyst Driver | Credit Implication |
|---|---|---|---|---|---|---|---|---|
| Revenue | YoY | 2,100 | 2,250 | 150 | {change} | Price | Volume | Positive |

"""


def test_cp1b_is_sent_its_cell_format_note_and_checked_by_its_script(tmp_path):
    """CP-1B is sent `method_scripts_cp1b.CP1B_NOTE` (owner, 2026-11-16: fix all; the
    `earnings_update` ceiling is raised by its length); its own T4.6 is checked."""
    from deploy_workflow import method_scripts_cp1b

    assert "CP-1B" in method_scripts.CHECKS
    assert method_scripts.NOTES["CP-1B"] == method_scripts_cp1b.CP1B_NOTE
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", "earnings_update")
    assert method_scripts_cp1b.CP1B_NOTE in texts["CP-1B"]
    prepared, task, context = good_task(tmp_path, "CP-1B", "earnings_update")
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    right, wrong = (
        raw.replace("\n## Calculations", "\n" + T46_CP1B.format(change=c) + "## Calculations")
        for c in ("7.1%", "8.1%")
    )
    assert set(_checked_handoff(task, right.encode(), check)) == base
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert "T4.6 row `% Change: Revenue` states 8.1" in added


def test_cp1_free_name_rows_are_checked_by_its_script(tmp_path):
    # CP-1 is sent its note (owner: "approved"), in every pathway; the method's own T4.9 is read.
    assert "CP-1" in method_scripts.CHECKS and "CP-1" in method_scripts.NOTES
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", "earnings_update")
    head = texts["CP-1"].partition(cpos_launch.METHOD_MARK)[0]
    assert head.count(method_scripts.NOTES["CP-1"]) == 1
    prepared, task, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    base = set(_checked_handoff(task, raw.encode(), check))
    header = raw.index("| Metric Name | Formula | Numerator Value |")
    at = raw.index("\n", raw.index("\n", header) + 1) + 1  # after the separator row
    # SYNTHETIC: 150 / 2,000 = 0.075, written 7.5 (percent); 8.5 is not it.
    row = "| FCF / debt | FCF / Total debt | 150 | annual.txt | 2000 | annual.txt | FY2024 | USD | "
    row += "US$m | {value} | Calculated | Tier 3 | Synthetic. |\n"
    right, wrong = (raw[:at] + row.format(value=v) + raw[at:] for v in ("7.5", "8.5"))
    by = {o.figure: o.status for o in method_scripts.run("CP-1", right)}
    assert by["FCF / debt (FY2024)"] == "agreed"
    assert set(_checked_handoff(task, right.encode(), check)) == base
    (added,) = set(_checked_handoff(task, wrong.encode(), check)) - base
    assert "T4.9 row `FCF / debt (FY2024)` states 8.5" in added


# SYNTHETIC: EV 4.2x x EBITDA 100 = 420 in each case, copied from CP-1C's T4.10, whose multiple is
# its implied EV over its borrower metric (420 / 100 = 4.2x; a Low of 380 gives 3.8x, a mis-copy);
# with no claims, only the EV figures are recomputed.
CP3_FROM_T410 = """### Recovery waterfall

| Line | Amount | Low | Base | High | Currency | Scale |
| --- | --- | --- | --- | --- | --- | --- |
| Enterprise value | — | 420 | 420 | 420 | USD | m |
| EV multiple | — | 4.2x | 4.2x | 4.2x | — | — |
| EV metric | — | 100 | 100 | 100 | USD | m |
| EV basis | — | CP-1C T4.10 EV/EBITDA | CP-1C T4.10 EV/EBITDA | CP-1C T4.10 EV/EBITDA | — | — |

"""
T410_SENT = """## Findings

### T4.10 — Implied EV

| Method | Borrower Metric | Implied EV | Low (USD m) | Median (USD m) | High (USD m) | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Peer EV/EBITDA | EBITDA 100 | 420 | {low} | 420 | 420 | Calculated |
"""


@pytest.mark.parametrize(
    "pathway",
    ["credit_snapshot", "relative_value", "portfolio_decision", "deep_credit_assessment"],
)
def test_cp3_is_asked_for_its_waterfall_and_checked_against_the_t410_it_was_sent(tmp_path, pathway):
    (tmp_path / "texts").mkdir()
    _, texts = all_instructions(tmp_path / "texts", pathway)
    head = texts["CP-3"].partition(cpos_launch.METHOD_MARK)[0]
    assert head.count(method_scripts.NOTES["CP-3"]) == 1
    prepared, task, context = good_task(tmp_path, "CP-3", pathway)
    raw = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    assert _checked_handoff(task, raw.encode(), check) == ()  # no EV supportable: recorded only
    # No table and no statement: sent back.
    start = raw.index("### Recovery waterfall")
    bare = raw[:start] + raw[raw.index("\n\n", raw.index("| Enterprise value", start)) + 2 :]
    (missing,) = _checked_handoff(task, bare.encode(), check)
    assert "Write `### Recovery waterfall`" in missing
    # The T4.10 copy is compared with the CP-1C handoff the module was sent.
    cited = bare.replace("\n## Calculations", "\n" + CP3_FROM_T410 + "## Calculations")
    for low, sent_back in (("420", False), ("380", True)):
        sent = {**task.handoffs, "CP-1C": T410_SENT.format(low=low).encode()}
        issues = _checked_handoff(dataclasses.replace(task, handoffs=sent), cited.encode(), check)
        assert any("T4.10" in i and "recomputes 3.8 x" in i for i in issues) is sent_back, low


@pytest.mark.parametrize(("low", "accepted"), [("420", True), ("380", False)])
def test_in_the_deep_assessment_cp3_is_checked_against_the_t410_cp1c_wrote_in_the_run(
    tmp_path, provider, capsys, low, accepted
):
    """Ruling 2026-11-15-pathway-tiers-and-caps: in Deep, CP-1C runs before CP-3 and the launcher
    sends CP-3 the CP-1C handoff this run accepted, so the CP-3 check compares CP-3's T4.10 copy
    with it. SYNTHETIC handoffs: CP-1C states Low `low`; CP-3 copies 4.2x (420 / 100) for every
    case, so a Low of 380 (3.8x) is a mis-copy the check sends back."""
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway="deep_credit_assessment")
    routes = prepare_routes(tmp_path, "sol-medium", None)

    def respond(context):
        raw = answer(context, routes)
        if context["module_id"] == "CP-2G":
            return forecast_answer(context, routes, REAL_DECLINED_BLOCK)
        if context["module_id"] == "CP-1C":
            t410 = T410_SENT.format(low=low).removeprefix("## Findings\n\n")
            return raw.replace("\n## Calculations", "\n" + t410 + "\n## Calculations", 1)
        if context["module_id"] == "CP-3":
            start = raw.index("### Recovery waterfall")
            bare = (
                raw[:start] + raw[raw.index("\n\n", raw.index("| Enterprise value", start)) + 2 :]
            )
            return bare.replace("\n## Calculations", "\n" + CP3_FROM_T410 + "## Calculations", 1)
        return raw

    provider.answer = respond
    assert main(argv) == (0 if accepted else 1)
    called = [c[0] for c in provider.calls]
    assert called.index("CP-1C") < called.index("CP-3")
    sent_back = "row `EV multiple (Low) from CP-1C T4.10` states 4.2 x, but the method's"
    reviews = [
        json.loads(path.read_text())["issues"]
        for path in (tmp_path / "out/live/modules").glob("*/*.review.json")
        if (path.parent / "invocation.json")
        .read_text()
        .startswith('{"messages":[{"role":"system","text":"# CP-3 for ')
    ]
    assert reviews  # CP-3's drafts were reviewed
    flagged = [i for issues in reviews for i in issues if sent_back in i]
    if accepted:
        assert not flagged
        (record,) = (tmp_path / "out/requests/CP-3").glob("*/1.method-checks.json")
        copies = {
            c["figure"]: c["status"]
            for c in json.loads(record.read_text())["checks"]
            if c["figure"].endswith("from CP-1C T4.10")
        }
        assert set(copies.values()) == {"agreed"} and len(copies) == 3, copies
    else:  # each of CP-3's drafts is sent back for the mis-copy; the run stops at CP-3
        assert len(flagged) == len(reviews) == 3
        assert "recomputes 3.8 x" in flagged[0]
        assert "Stopped: cpos_live_not_accepted: CP-3" in capsys.readouterr().err


def test_each_attempt_keeps_its_method_script_checks_beside_its_review(tmp_path):
    _, task, _ = good_task(tmp_path, "CP-2D", "credit_snapshot")
    shell = "## Request\n\n## Sources\n\n## Findings\n\n{}## Calculations\n\n## Gaps\n\n"
    shell += "## Next module\n"
    first = shell.format(T2E5.format(ending="310")).encode()
    second = shell.format(T2E5.format(ending="300")).encode()
    answers = iter((first, second))

    def check(_task, raw):
        return method_scripts.issues("CP-2D", raw.decode())

    _handoff(task, tmp_path / "run", lambda _task: next(answers), check, 2)
    (folder,) = (tmp_path / "run/requests/CP-2D").iterdir()
    records = [json.loads((folder / f"{n}.method-checks.json").read_text()) for n in (1, 2)]
    for r in records:  # the module's own script; `completeness_check.py`'s outcomes follow
        r["checks"] = [c for c in r["checks"] if c["script"].endswith("liquidity_bridge.py")]
    assert [r["response_sha256"] for r in records] == [
        hashlib.sha256(first).hexdigest(),
        hashlib.sha256(second).hexdigest(),
    ]
    assert [[c["status"] for c in r["checks"]] for r in records] == [
        ["disagreed", "not checked"],  # no T2E.6: Months to Empty is not checked
        ["agreed", "not checked"],
    ]
    # A module no check applies to keeps its review only (CP-L10: no script of its own and no
    # SKILL.md for `completeness_check.py`; ruling 2026-11-15-method-script-checks.md).
    (tmp_path / "other").mkdir()
    _, other, _ = good_task(tmp_path / "other", "CP-L10", "short_snapshot")
    _handoff(other, tmp_path / "run1", lambda _task: shell.format("").encode(), lambda *_: (), 1)
    assert not list((tmp_path / "run1").rglob("*.method-checks.json"))


def test_the_check_lists_every_malformed_table_of_a_draft_in_one_review(tmp_path):
    """Live 2026-11-15: one refusal per table cost CP-1 two of its three writes. The issuer is
    named as the test's own, so the adapter reaches the tables and raises its first table error:
    that error is listed once, not also as a refusal of the adapter."""
    fixtures = Path(__file__).parent / "fixtures" / "live_2026_11_15"
    prepared, task, _ = good_task(tmp_path, "CP-1", "earnings_update")
    text = (fixtures / "earnings_update-CP-1-draft1.md").read_text(encoding="utf-8")
    raw = text.replace("TransDigm Group Incorporated", ISSUER, 1).encode()
    issues = _checked_handoff(task, raw, checker(prepared.layout))
    for line in (323, 382):
        mine = [i for i in issues if f"table header at line {line}:" in i]
        assert len(mine) == 1, (line, issues)
    assert not [i for i in issues if i.startswith("The report adapter refused")], issues


def test_an_adapter_refusal_that_is_only_a_prefix_of_a_listed_fault_is_still_named(tmp_path):
    from deploy_workflow.owners.cpos import _checked_handoff

    prepared, task, context = good_task(tmp_path, "CP-4")
    good = answer(context, list(prepared.plan.layout.routes))
    lines = good.split("\n")
    at = lines.index("## Gaps")
    group_a = ["", "| **Note table** |", "| A | B |", "|---|---|", "| 1 | 2", ""]
    bad_a = at + 5
    pad = 10 * bad_a - (at + len(group_a)) - 3
    group_b = [*[""] * pad, "| A | B |", "|---|---|", "| 1 | 2", ""]
    text = "\n".join([*lines[:at], *group_a, *group_b, *lines[at:]])
    bad_b = text.split("\n").index("| 1 | 2", bad_a) + 1
    assert str(bad_b).startswith(str(bad_a))
    review = _checked_handoff(task, text.encode(), cpos_launch.checker(prepared.layout))
    named = "boundary pipes: line "
    assert sum(i.endswith(f"{named}{bad_a}") for i in review) == 1, review
    assert sum(i.endswith(f"{named}{bad_b}") for i in review) == 1, review


# ---- --test-assume-distress: a screen-test-only launcher flag (owner, 2026-11-25) ----
# The two strings are the owner-approved answer key, written here independently of production.
DISTRESS_BLOCK_KEY = (
    "Test run, not a delivery. For this run only, treat the Phase 1 distress gate as passed by "
    "assumption: model a hypothetical restructuring of this issuer at the as-of date on the "
    "supplied sources and complete every later phase. Begin `### Bottom line` with `Test "
    "assumption, no distress is evidenced: ` and make `Test assumption: hypothetical distress; "
    "no trigger is evidenced.` the first item of `### Limitations`. Assume nothing else.\n\n"
)
DISTRESS_SCOPE_KEY = "Test run, not a delivery: CP-4C assumed a distress trigger. "
DISTRESS_RULING = (
    "lifts: live-provider-pause\nby: user\ndate: 2026-11-25\n"
    "configs: copilot-sol-medium test-assume-distress\n"
)


def distress_prep(tmp_path, name, *adaptations, pathway="distressed_restructuring"):
    return prepare(
        context_file(tmp_path, pathway),
        tmp_path / "issuer" if (tmp_path / "issuer").exists() else issuer_folder(tmp_path),
        tmp_path / name,
        config="sol-medium",
        cap="15",
        test_adaptations=adaptations,
    )


def instruction_bytes(prepared) -> dict[str, bytes]:
    folder = prepared.directory / "instructions"
    return {p.stem: p.read_bytes() for p in sorted(folder.glob("*.md"))}


def distress_ruling(tmp_path, monkeypatch, text=DISTRESS_RULING):
    root = tmp_path / "rulings"
    root.mkdir(exist_ok=True)
    ruling = root / "grant.md"
    ruling.write_text(text, encoding="utf-8")
    monkeypatch.setattr("deploy_workflow.model.adapter.LIVE_RULINGS_ROOT", root)
    return ruling


def distress_argv(tmp_path, *extra):
    argv = launch(tmp_path, *extra, "--test-assume-distress", pathway="distressed_restructuring")
    argv[argv.index("--config") + 1] = "copilot-sol-medium"
    return argv


def test_the_distress_block_reaches_cp4c_only_and_before_the_method(tmp_path):
    plain = instruction_bytes(distress_prep(tmp_path, "plain"))
    tested = distress_prep(tmp_path, "tested", "test-assume-distress")
    texts = instruction_bytes(tested)
    assert plain.keys() == texts.keys() and "CP-4C" in texts
    assert [m for m in texts if texts[m] != plain[m]] == ["CP-4C"]
    head, mark, method = texts["CP-4C"].partition(cpos_launch.METHOD_MARK.encode())
    assert mark and DISTRESS_BLOCK_KEY.encode() in head
    assert (
        plain["CP-4C"].partition(cpos_launch.METHOD_MARK.encode())[2] == method
    )  # the method alone is equal
    assert texts["CP-4C"].replace(DISTRESS_BLOCK_KEY.encode(), b"", 1) == plain["CP-4C"]


def test_without_the_flag_nothing_records_a_test_adaptation(tmp_path):
    prepared = distress_prep(tmp_path, "plain")
    manifest = (prepared.directory / "workflow.json").read_text()
    assert "test_adaptations" not in manifest and DISTRESS_SCOPE_KEY not in manifest
    assert prepared.plan.test_adaptations == ()
    assert all(b"Test run, not a delivery" not in t for t in instruction_bytes(prepared).values())


def test_the_flag_is_recorded_in_the_manifest_and_opens_the_scope_sentence(tmp_path):
    prepared = distress_prep(tmp_path, "tested", "test-assume-distress")
    saved = json.loads((prepared.directory / "workflow.json").read_text())
    assert saved["test_adaptations"] == ["test-assume-distress"]
    assert saved["layout"]["scope"].startswith(DISTRESS_SCOPE_KEY)
    plain = distress_prep(tmp_path, "plain")
    assert not plain.layout.scope.startswith("Test run")
    assert prepared.layout.scope == DISTRESS_SCOPE_KEY + plain.layout.scope


def test_the_distress_flag_is_refused_when_cp4c_is_not_in_the_run(tmp_path):
    with pytest.raises(LaunchRefused, match="CP-4C"):
        distress_prep(tmp_path, "x", "test-assume-distress", pathway="covenant_refinancing")
    assert not (tmp_path / "x").exists()


def test_an_unknown_test_adaptation_is_refused(tmp_path):
    with pytest.raises(LaunchRefused, match="no-such"):
        distress_prep(tmp_path, "x", "no-such")


def test_the_flag_runs_dry_under_a_ruling_that_lists_the_grant(tmp_path, monkeypatch, capsys):
    ruling = distress_ruling(tmp_path, monkeypatch)
    argv = distress_argv(tmp_path, "--ruling", str(ruling))
    assert main(argv) == 0
    saved = json.loads((tmp_path / "out" / "workflow.json").read_text())
    assert saved["test_adaptations"] == ["test-assume-distress"]
    assert "No provider was called" in capsys.readouterr().out


@pytest.mark.parametrize("ruled", [False, True])
def test_the_flag_is_refused_without_a_ruling_that_lists_the_grant(
    tmp_path, monkeypatch, capsys, ruled
):
    text = DISTRESS_RULING.replace(" test-assume-distress", "")
    ruling = distress_ruling(tmp_path, monkeypatch, text)
    argv = distress_argv(tmp_path, *(["--ruling", str(ruling)] if ruled else []))
    assert main(argv) == 2
    assert "test-assume-distress" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_no_environment_variable_enables_the_flag(tmp_path, monkeypatch, capsys):
    for name in ("TEST_ASSUME_DISTRESS", "CPOS_TEST_ASSUME_DISTRESS", "DEPLOY_WORKFLOW_TEST"):
        monkeypatch.setenv(name, "1")
    argv = distress_argv(tmp_path)
    assert main(argv) == 2
    assert not (tmp_path / "out").exists()
    argv.remove("--test-assume-distress")
    assert main(argv) == 0
    assert "test_adaptations" not in (tmp_path / "out" / "workflow.json").read_text()


def test_the_flag_is_refused_in_the_run_start_services_environment(tmp_path, monkeypatch, capsys):
    ruling = distress_ruling(tmp_path, monkeypatch)
    monkeypatch.setenv("DEPLOY_WORKFLOW_PID_FILE", str(tmp_path / "pid"))
    assert main(distress_argv(tmp_path, "--ruling", str(ruling))) == 2
    assert "run start service" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_the_flag_is_refused_by_a_launcher_that_cannot_go_live(tmp_path, monkeypatch, capsys):
    ruling = distress_ruling(tmp_path, monkeypatch)
    assert main(distress_argv(tmp_path, "--ruling", str(ruling)), allow_live=False) == 2
    assert not (tmp_path / "out").exists()


# --- CP-2's credit scorecard (owner ruling R9, 2026-11-25) ---------------------------------------
# Scope: synthetic handoffs and the instructions as built offline; no model wrote or read them.


@pytest.mark.parametrize("pathway", sorted(PATHWAY_MODULES))
def test_cp2_is_asked_for_the_credit_scorecard_in_every_pathway_that_runs_it(tmp_path, pathway):
    _, texts = all_instructions(tmp_path, pathway)
    opening = "Credit scorecard: also write the registers T2.13 and T2.14."
    for module, text in texts.items():
        if module != "CP-2":
            assert opening not in text, module
    assert ("CP-2" in texts) == ("CP-2" in PATHWAY_MODULES[pathway])
    if "CP-2" not in texts:
        return
    head, _, method = texts["CP-2"].partition(cpos_launch.METHOD_MARK)
    assert head.count(opening) == 1 and opening not in method
    block = cpos_launch.cp2_scorecard_block()
    assert block.startswith(opening) and head.count(block) == 1
    # Everything but the rubric table stays short.
    rubric = block[block.index("| # | Factor |") : block.index("Scale's thresholds are")]
    # 2,761 with the Scale currency rule (owner, 2026-11-25), 2,204 before it.
    assert len(block) - len(rubric) < 2_800
    assert_rubric(rubric)
    assert "`### T2.13 - Credit scorecard` (columns `Factor | Level | Basis`" in block
    assert "`### T2.14 - Credit assessment` (columns `Assessment | View | Basis`" in block
    assert "each a `###` heading in `## Findings`, after `### Limitations`, never nested as a" in (
        block
    )
    assert "`####` heading under the Analytical appendix heading or any other heading" in block
    assert "headed by that heading alone (no `table-id` tag)" in block
    # VOICE_RULES gives a table that cites sources a `Source` column; these two have none.
    assert "A table that cites sources has a column headed `Source`" in head
    assert "These two tables have no `Source` column: Basis carries the reference." in block
    assert f"exactly these 17 rows, named exactly: {', '.join(CP2_FACTORS)}." in block
    assert "1 (strongest) to 5 (weakest)" in block
    assert "1 Excellent, 2 Strong, 3 Satisfactory, 4 Weak, 5 Poor" in block
    assert "write `Not scored` as its Level, list the factor in `## Gaps` and never guess" in block
    assert "Write `Not assessed` as a View only when the sources and supplied handoffs hold no" in (
        block
    )
    assert "evidence for it, and list it in `## Gaps`." in block
    assert (
        "Every row has a Basis: one line of the evidence the Level or View rests on or, for "
        "`Not scored` and `Not assessed`, of what evidence is missing."
    ) in block
    assert "Management, Sector Outlook and Sponsor Quality, each Positive, Neutral or Negative" in (
        block
    )
    assert "Credit Direction, Improving, Stable or Deteriorating" in block
    assert "Basis is the only cell of these tables that may hold a source reference." in block
    assert "Do not write an overall credit score, a total or an average." in block
    assert "not the method's T2.7 Financial Profile Scorecard, which stays unwritten" in block
    assert "is refused unless the module is blocked" in block
    assert "Choose it by the house Risk Rubric, given in full below, which describes" in block
    # Owner, 2026-11-25: Scale "must be in any currency reported by the issuer". Typed by hand:
    # the rubric's USD thresholds are converted into the reporting currency at the sources' stated
    # rate (as ruling 2026-11-16-reporting-currency-from-sources.md does for a facility).
    scale_rule = (
        "Scale's thresholds are USD amounts, and Scale is scored in the currency CP-1's "
        "statements report in: for another currency, convert each threshold into it with "
        "calculate at the FX rate the source materials state for the reporting (for example "
        "$1bn at 0.92 EUR per USD is €920mm), never a rate looked up or derived, and compare "
        "the latest LTM reported EBITDA in the CP-1 handoff (the latest fiscal year where it "
        "gives no LTM); Basis gives the EBITDA, the converted threshold and the rate. With no "
        "stated rate, Scale is `Not scored` and listed in `## Gaps`."
    )
    assert scale_rule in block
    assert block.index(scale_rule) > block.index("| 17 | Financial policy |")
    # No file is named for the rubric: the table is the whole of it, and a named file that is not
    # supplied reads as a missing companion file.
    assert "portfolio-recommendation" not in texts["CP-2"]
    assert "docs/methodology" not in texts["CP-2"] and "docs/superpowers" not in texts["CP-2"]
    # The scope section CP-2 is sent still cuts T2.7, and names neither new register.
    scope = method.rpartition("Register scope in this transport:")[2]
    assert "T2.7 Financial Profile Scorecard" in scope
    assert "T2.13" not in method and "T2.14" not in method


def assert_rubric(rubric: str) -> None:
    """The Risk Rubric table as CP-2 is sent it. Cells typed by hand from the table in § 3 of
    docs/methodology/portfolio-recommendation.md (the owner's three amended cells included), never
    read through the loader; the paragraph under that table is not sent."""
    lines = rubric.rstrip("\n").split("\n")
    assert lines[0] == "| # | Factor | 1 Excellent | 2 Strong | 3 Satisfactory | 4 Weak | 5 Poor |"
    assert [line.split(" | ")[:2] for line in lines[1:]] == [
        [f"| {n}", f] for n, f in enumerate(CP2_FACTORS, 1)
    ]
    assert all(line.count(" | ") == 6 and line.endswith(" |") for line in lines[1:])
    assert lines[1] == RUBRIC_SCALE_ROW
    assert lines[6] == (
        "| 6 | Leverage | Low leverage (<3x), conservative structure | Moderate leverage (3–4x), "
        "ample headroom | Elevated leverage (4–5x), stable but stretched | High leverage (5–6x), "
        "limited covenant cushion | Very high leverage (>6x), fragile structure or covenant "
        "breach risk |"
    )
    assert lines[12] == (
        "| 12 | Market share | Dominant market leader (>30%) | Top 3 competitor, or 10–30% share | "
        "Mid-tier, 5–10% share | Small player, <5% share | Marginal presence or niche operator |"
    )
    assert lines[16] == (
        "| 16 | Interest cover | EBITDA/Interest >4.0x | 3.0–4.0x | 2.0–3.0x | 1.0–2.0x | <1.0x "
        "(interest not covered) |"
    )
    assert lines[17].split(" | ")[4] == (
        "Neutral or balanced policy. Leverage 3.5–4.5x; some shareholder bias."
    )
    unsent = ("amended", "High leverage (>5x)", "Mid-tier, <10%", "Probability of", "image")
    for words in unsent:
        assert words not in rubric, words


def test_the_rubrics_gaps_paragraph_is_in_no_modules_instructions(tmp_path):
    _, texts = all_instructions(tmp_path, "deep_credit_assessment")
    for module, text in texts.items():
        for unsent in ("Gaps in the rubric as written", "read here as 4 for 5–6x", 'was "High'):
            assert unsent not in text, (module, unsent)
    assert "Very high leverage (>6x)" in texts["CP-2"]
    assert "High leverage (>5x)" not in texts["CP-2"]  # the cell the owner amended


def test_sponsor_quality_names_registers_cp1a_writes_in_this_transport():
    """Hand-read from REF_CP-2C_STEPS.md (T2D.4 Behavior Flag Register, T2D.5 Capital Allocation
    Risk Table, T2D.9 Sponsor Risk Assessment Table) and CP-1A's SKILL.md (`ownership_register`).
    T2D.6 and T2D.7 remain cut by CP-1A's scope section, while T2D.2 and T2D.8 were restored by
    OD-01 (2026-11-28)."""
    block = cpos_launch.cp2_scorecard_block()
    written = cpos_launch.required_registers("CP-1A")
    for ident in ("ownership_register", "T2D.4", "T2D.5", "T2D.9"):
        assert ident in block and ident in written, ident
    for restored in ("T2D.2", "T2D.8"):
        assert restored in written and restored not in block, restored
    for cut in ("T2D.6", "T2D.7"):
        assert cut not in block and cut not in written, cut
    assert "T2D.4 Behavior Flag Register" in block
    assert "T2D.5 Capital Allocation Risk Table" in block
    assert "T2D.9 Sponsor Risk Assessment Table" in block


def cp2_checked(tmp_path: Path, edit=lambda raw: raw) -> tuple[str, ...]:
    prepared, task, context = good_task(tmp_path, "CP-2")
    raw = answer(context, list(prepared.plan.layout.routes))
    assert "### T2.13 - Credit scorecard" in raw and "### T2.12 - Register" in raw
    return _checked_handoff(task, edit(raw).encode(), checker(prepared.layout))


def test_a_complete_cp2_handoff_with_the_scorecard_passes_every_check(tmp_path):
    """Every check a handoff meets, the method's own included, accepts the two registers the
    method does not list; unscored and unassessed rows are accepted as written."""
    assert cp2_checked(tmp_path) == ()


@pytest.mark.parametrize(
    ("old", "new", "complaint"),
    [
        # Written to the old contract: neither register.
        ("### T2.13 - Credit scorecard", "### Scorecard", "The handoff has no T2.13 register."),
        ("### T2.14 - Credit assessment", "### Views", "The handoff has no T2.14 register."),
        # A level with its name, a missing factor, a view from the other vocabulary.
        ("| Leverage | 3 |", "| Leverage | 3 (Satisfactory) |", "T2.13 row `Leverage`: Level"),
        ("| Liquidity | 3 | annual.txt, page 2 |\n", "", "T2.13 is missing the row Liquidity"),
        ("| Management | Neutral |", "| Management | Stable |", "T2.14 row `Management`: View"),
        ("| Credit Direction | Stable |", "| Credit Direction | Positive |", "`Credit Direction`"),
        # A scored row with no evidence.
        ("| Scale | 3 | annual.txt, page 2 |", "| Scale | 3 | n/a |", "`Scale`: Basis states no"),
    ],
)
def test_a_cp2_handoff_with_a_faulty_scorecard_gets_a_targeted_repair(
    tmp_path, old, new, complaint
):
    issues = cp2_checked(tmp_path, lambda raw: raw.replace(old, new, 1))
    mine = [i for i in issues if i.startswith("Credit scorecard registers: ")]
    assert len(mine) == 1, issues
    assert complaint in mine[0]
    assert "Head them exactly `### T2.13 - Credit scorecard`" in mine[0]
    assert "`### T2.14 - Credit assessment`" in mine[0]


def test_a_blocked_cp2_and_other_modules_owe_no_scorecard():
    blocked = "---\nmodule_status: Blocked\n---\n# CP-2\n\n## Findings\n\n### Bottom line\n"
    assert cpos_launch.scorecard_issues("CP-2", blocked) == ()
    assert cpos_launch.scorecard_issues("CP-2", blocked.replace("Blocked", "Complete")) != ()
    for module in METHODS:
        if module != "CP-2":
            assert cpos_launch.scorecard_issues(module, "## Findings\n") == (), module


# --- the downside figures a module writes are the ones Python computes from its block ------------
# Real model answer of the offline TDG replay (run 20261125-162721-01): its tables hold cash
# interest flat while its block gives only `downside_shock`, so Python's downside differs.
REPLAY = Path(__file__).parent / "fixtures" / "live_2026_11_25"
PROOF_HANDOFFS = Path(__file__).parent.parent / "proof" / "handoffs"


def _replay_task(cp1: Path, cp2g: Path):
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": cp1.read_bytes()})
    return task, cp2g.read_text(encoding="utf-8")


def _replay():
    return _replay_task(REPLAY / "CP-1-replay-tdg.md", REPLAY / "CP-2G-replay-tdg.md")


def test_the_forecast_instruction_says_the_reader_is_shown_pythons_downside():
    block = cpos_launch.FORECAST_BLOCK
    wanted = [
        "The reader is shown the forecast this block defines, not your tables",
        "every downside figure in a table or in prose must follow from it",
        "you state in `downside_drivers`",
        (
            "each holds only the drivers that differ from base, in the same driver form "
            "(every other driver is inherited from base)"
        ),
    ]
    for words in wanted:
        assert words in block, words
    for driver in (
        "revenue_growth",
        "ebitda_margin",
        "capex_pct_revenue",
        "tax_wc_pct_revenue",
        "interest_rate",
        "dividends",
        "debt_repayment",
    ):
        assert driver in block, driver


_DOWNSIDE_NAMES = ("T2H.4", "T2H.5", "T2H.6")


def _downside_issue_text():
    task, text = _replay()
    (issue,) = cpos_launch._forecast_issues(task, text)
    return issue


def test_a_downside_table_that_differs_from_pythons_is_sent_back_once_quoting_both():
    issue = _downside_issue_text()
    assert issue.startswith(
        "Forecast inputs: the downside net leverage in the credit metrics table (T2H.6) differs "
        "from the one Python computes from your block: FY2025 6.66x against 6.8089x, FY2026 "
        "6.01x against 6.2851x, FY2027 5.43x against 5.8170x. "
    )


def test_the_downside_issue_names_the_remedy_that_converges():
    issue = _downside_issue_text()
    for words in (
        "the downside rows of T2H.4, T2H.5 and T2H.6 must all follow the path Python computes",
        "restating T2H.6 alone is sent back again",
        "`downside_shock` is applied on top of `downside_drivers`",
        "state `downside_drivers.interest_rate` before the shock",
        "or set `downside_shock` to null and state the whole downside case in `downside_drivers`",
        "If you cannot, set `downside_shock` and `downside_drivers` to null",
    ):
        assert words in issue, words


# Downside rows of T2H.4, T2H.5 and T2H.6 for two repairs of the real answer. The figures are
# typed by hand from the engine's own computation (cpos_forecast.model_files, run once in a
# scratch script) for the edited block, rounded to the displayed places; they are not derived
# here. (c): `downside_drivers.interest_rate` at 1158 / opening debt, shock kept.
# (d): shock null; `downside_drivers` ebitda_margin 0.3842, interest_rate 1554.036 / opening debt.
_ROWS_SHOCK_KEPT = {
    "FY2025": (
        "| FY2025 | Downside | 8,734.0 | 3,355.3 | 38.42% | 877.7 | 262.0 | 615.7 |",
        "| FY2025 | Downside | 24,880 / 6,261 | 0 | 93 | 1,552.6 | 24,787 / 2,435.7 | 3,441.7 |",
        "| FY2025 | Downside | 7.39x / 6.66x | 2.16x | 2.48% |",
    ),
    "FY2026": (
        "| FY2026 | Downside | 9,345.4 | 3,590.1 | 38.42% | 1,047.0 | 280.4 | 766.6 |",
        "| FY2026 | Downside | 24,787 / 2,435.7 | 0 | 92 | 1,553.4 | 24,695 / 3,110.4 | 4,116.4 |",
        "| FY2026 | Downside | 6.88x / 6.01x | 2.31x | 3.10% |",
    ),
    "FY2027": (
        "| FY2027 | Downside | 9,906.1 | 3,805.5 | 38.42% | 1,202.2 | 297.2 | 905.0 |",
        "| FY2027 | Downside | 24,695 / 3,110.4 | 0 | 92 | 1,554.3 | 24,603 / 3,923.4 | 4,929.4 |",
        "| FY2027 | Downside | 6.47x / 5.43x | 2.45x | 3.68% |",
    ),
}
_ROWS_SHOCK_NULL = {
    "FY2025": (
        "| FY2025 | Downside | 8,734.0 | 3,355.6 | 38.42% | 875.7 | 262.0 | 613.7 |",
        "| FY2025 | Downside | 24,880 / 6,261 | 0 | 93 | 1,555.0 | 24,787 / 2,433.7 | 3,439.7 |",
        "| FY2025 | Downside | 7.39x / 6.66x | 2.16x | 2.48% |",
    ),
    "FY2026": (
        "| FY2026 | Downside | 9,345.4 | 3,590.5 | 38.42% | 1,046.7 | 280.4 | 766.3 |",
        "| FY2026 | Downside | 24,787 / 2,433.7 | 0 | 92 | 1,554.1 | 24,695 / 3,108.0 | 4,114.0 |",
        "| FY2026 | Downside | 6.88x / 6.01x | 2.31x | 3.10% |",
    ),
    "FY2027": (
        "| FY2027 | Downside | 9,906.1 | 3,805.9 | 38.42% | 1,203.6 | 297.2 | 906.4 |",
        "| FY2027 | Downside | 24,695 / 3,108.0 | 0 | 92 | 1,553.3 | 24,603 / 3,922.3 | 4,928.3 |",
        "| FY2027 | Downside | 6.46x / 5.43x | 2.45x | 3.68% |",
    ),
}


def _downside_rows_replaced(text: str, rows: dict) -> str:
    """Each year's three rows replace the Downside row of T2H.4, T2H.5 and T2H.6 in turn; cells
    after the ones given (the evidence and definition ids) stay as the module wrote them."""
    sections = re.split(r"(?=<!-- table-id: )", text)
    for year, new_rows in rows.items():
        for name, new in zip(_DOWNSIDE_NAMES, new_rows, strict=True):
            (at,) = [
                i for i, sec in enumerate(sections) if sec.startswith(f"<!-- table-id: {name} -->")
            ]
            lines = sections[at].split("\n")
            (row,) = [
                i for i, line in enumerate(lines) if line.startswith(f"| {year} | Downside |")
            ]
            kept = lines[row].split("|")[len(new.split("|")) - 1 :]
            assert new != lines[row]
            lines[row] = new[:-1] + "|".join(["", *kept]) if kept[:-1] else new
            sections[at] = "\n".join(lines)
    return "".join(sections)


def _flat_interest_block(text: str, rates: list[str], *, shock: bool, margin: bool = False):
    margin_driver = (
        '"ebitda_margin": {"values": ["0.3842", "0.3842", "0.3842"], "category": "Analyst '
        'Interpretation", "rationale": "20% below base", "limitation": "None"}, '
    )
    driver = (
        f'"downside_drivers": {{{margin_driver if margin else ""}"interest_rate": '
        f'{{"values": {json.dumps(rates)}, "category": "Analyst Interpretation", '
        '"rationale": "Cash interest held flat in the downside", "limitation": "None"}}'
    )
    edited = text.replace('"downside_drivers": null', driver)
    if not shock:
        edited = edited.replace(
            '"downside_shock": {"ebitda_decline": "0.2000", "rate_increase": "0.3420"}',
            '"downside_shock": null',
        )
    assert edited != text
    return edited


def _both_checks(task, text):
    scripts = method_scripts.issues("CP-2G", text, {"CP-1": task.handoffs["CP-1"].decode("utf-8")})
    return cpos_launch._forecast_issues(task, text), tuple(scripts)


def test_a_downside_at_pre_shock_flat_interest_passes_both_checks():
    task, text = _replay()
    block = _flat_interest_block(text, ["0.0465", "0.0467", "0.0469"], shock=True)
    repaired = _downside_rows_replaced(block, _ROWS_SHOCK_KEPT)
    assert _both_checks(task, repaired) == ((), ())


def test_a_downside_stated_in_full_with_the_shock_null_passes_both_checks():
    task, text = _replay()
    block = _flat_interest_block(text, ["0.0625", "0.0627", "0.0629"], shock=False, margin=True)
    repaired = _downside_rows_replaced(block, _ROWS_SHOCK_NULL)
    assert _both_checks(task, repaired) == ((), ())


def test_restating_only_the_credit_metrics_table_is_refused_by_the_full_check():
    task, text = _replay()
    for stated, fixed in (("6.66x", "6.81x"), ("6.01x", "6.29x"), ("5.43x", "5.82x")):
        text = text.replace(f"/ {stated} |", f"/ {fixed} |")
    forecast, scripts = _both_checks(task, text)
    assert forecast == () and len(scripts) == 3
    assert all("recomputes" in issue for issue in scripts)


def test_the_flat_interest_rate_with_the_shock_kept_is_refused_with_the_remedy_named():
    task, text = _replay()
    block = _flat_interest_block(text, ["0.0625", "0.0627", "0.0629"], shock=True)
    (issue,) = cpos_launch._forecast_issues(task, block)
    assert "FY2025 6.66x against 6.8208x" in issue
    assert "state `downside_drivers.interest_rate` before the shock" in issue


def test_a_downside_within_one_unit_of_the_last_stated_place_is_accepted():
    task, text = _replay()
    for stated, fixed in (("6.66x", "6.80x"), ("6.01x", "6.29x"), ("5.43x", "5.8x")):
        text = text.replace(f"/ {stated} |", f"/ {fixed} |")
    assert cpos_launch._forecast_issues(task, text) == ()
    assert cpos_launch._forecast_issues(task, text.replace("/ 6.80x |", "/ 6.79x |")) != ()


def test_an_unreadable_downside_table_raises_nothing():
    task, text = _replay()
    unread = text.replace("Gross / net leverage (x)", "Leverage (x)")
    assert unread != text and cpos_launch._forecast_issues(task, unread) == ()


def test_a_blocked_module_owes_no_downside_figures():
    task, text = _replay()
    assert cpos_launch._forecast_issues(task, "---\nmodule_status: Blocked\n---\n" + text) == ()


def test_the_synthetic_proof_handoff_with_an_unread_downside_table_raises_nothing():
    task = types.SimpleNamespace(
        module_id="CP-2G", handoffs={"CP-1": (PROOF_HANDOFFS / "CP-1.md").read_bytes()}
    )
    handoff = (PROOF_HANDOFFS / "CP-2G.md").read_text("utf-8")
    assert cpos_launch._forecast_issues(task, handoff) == ()


def test_an_unnamed_cp2g_flow_block_is_sent_back_at_acceptance():
    """S04-2-1: a block that states revenue 270 and names no cell passed `_printed` against any
    CP-1 figure; acceptance asks for the cells to be named (parse itself still reads it)."""
    cp1 = (
        "| Reported label | Q3 2025 | FY2024 |\n| --- | --- | --- |\n| Net sales | 270 | 1,000 |\n"
    )
    base = {k: {"amount": None, "reason": "Not stated."} for k in BASE} | {
        "revenue": {"amount": "270", "reason": None}
    }
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": cp1.encode()})
    (issue,) = cpos_launch._forecast_issues(task, forecast_block(base=base))
    assert cpos_forecast.UNNAMED_FLOW in issue
    assert issue.endswith("and say why in scope_limits.")
    named = base | {
        "revenue": {"amount": "1000", "reason": None, "row": "Net sales", "period": "FY2024"}
    }
    assert (
        cpos_launch._forecast_issues(
            task,
            forecast_block(
                base=named,
                years=[
                    {"year": 2025 + i, "start": f"{2025 + i}-01-01", "end": f"{2025 + i}-12-31"}
                    for i in range(3)
                ],
            ),
        )
        == ()
    )


def _flow_block_under(header: str, cp1_end: str = "") -> tuple[str, str]:
    cp1 = (
        f"| Reported label | {header} | FY2024 |\n| --- | --- | --- |\n"
        f"| Net sales | 270 | 1,000 |\n| Adjusted EBITDA | 84 | 300 |\n{cp1_end}"
    )
    base = {k: {"amount": None, "reason": "Not stated."} for k in BASE} | {
        "revenue": {"amount": "270", "reason": None, "row": "Net sales", "period": header},
        "ebitda": {"amount": "84", "reason": None, "row": "Adjusted EBITDA", "period": header},
    }
    return forecast_block(base=base), cp1


@pytest.mark.parametrize("header", ["Q3 2025", "Q3 FY25", "H2 2025", "3Q25", "9M FY25"])
def test_a_part_year_flow_header_is_refused_whatever_its_spelling(header):
    """S04-2-2: a header `period_of` cannot read is a twelve-month column only as FY or LTM."""
    block, cp1 = _flow_block_under(header)
    with pytest.raises(ValueError, match="not twelve months|not a period the Forecast page"):
        cpos_forecast.parse(block, cp1)


def test_an_open_ended_period_end_is_a_value_error_not_an_overflow():
    """S04-2-3: the day after 9999-12-31 is not a date."""
    cp1 = (
        "| Reported label | FY2024 |\n| --- | --- |\n"
        "| Net sales | 1,000 |\n| Adjusted EBITDA | 300 |\n"
        "\n| Period | Start | End |\n| --- | --- | --- |\n| FY2024 | 2024-01-01 | 9999-12-31 |\n"
    )
    base = {k: {"amount": None, "reason": "Not stated."} for k in BASE} | {
        "revenue": {"amount": "1000", "reason": None, "row": "Net sales", "period": "FY2024"},
        "ebitda": {"amount": "300", "reason": None, "row": "Adjusted EBITDA", "period": "FY2024"},
    }
    with pytest.raises(ValueError, match="9999-12-31"):
        cpos_forecast.parse(forecast_block(base=base), cp1)


# --- a forecast whose first year CP-1 already reports (ADV-4; owner items 9) ---------------------
# Synthetic. Answer key by hand: CP-1 prints FY2023 and FY2024 revenue (1,000 and 1,100); a block
# naming FY2023 as its base and forecasting FY2024 forecasts a reported year.
_REPORTED_CP1 = (
    "## Findings\n\n| Period | Start | End |\n| --- | --- | --- |\n"
    "| FY2023 | 2023-01-01 | 2023-12-31 |\n| FY2024 | 2024-01-01 | 2024-12-31 |\n\n"
    "| Reported label | FY2023 | FY2024 |\n| --- | --- | --- |\n"
    "| Net sales | 1,000 | 1,100 |\n| Adjusted EBITDA | 300 | 330 |\n"
)


def _reported_year_issues(base_year: int):
    """The flows are named under ``base_year``; the forecast starts the year after it (the S04
    rule), so a base year before CP-1's last printed year forecasts a printed year."""
    amounts = {2023: ("1000", "300"), 2024: ("1100", "330")}[base_year]
    missing = {"amount": None, "reason": "CP-1 does not state it."}
    base = {key: missing for key in BASE}
    period = f"FY{base_year}"
    base["revenue"] = {"amount": amounts[0], "reason": None, "row": "Net sales", "period": period}
    base["ebitda"] = {
        "amount": amounts[1],
        "reason": None,
        "row": "Adjusted EBITDA",
        "period": period,
    }
    years = [
        {"year": y, "start": f"{y}-01-01", "end": f"{y}-12-31"}
        for y in range(base_year + 1, base_year + 4)
    ]
    block = forecast_block(base=base, years=years, downside_shock=None)
    task = types.SimpleNamespace(module_id="CP-2G", handoffs={"CP-1": _REPORTED_CP1.encode()})
    return cpos_launch._forecast_issues(task, block)


def test_a_forecast_starting_in_a_year_cp1_reports_is_sent_back():
    (issue,) = _reported_year_issues(2023)
    assert "CP-1 reports FY2024; start the forecast after it (from FY2025)" in issue


def test_a_forecast_starting_after_the_last_reported_year_is_accepted():
    assert _reported_year_issues(2024) == ()


# --- the none row of a row table names its own first column and case (CP-1 instruction PR) ------
# Expected text hand-copied from the request as sent before the pro forma table was added.
POST_BS_NONE_SENTENCE = (
    " If no such event is stated, write one row whose Event is exactly `None found in the "
    "sources read` (no other punctuation or wording), whose Date, Amount, Pro forma net debt "
    "and Pro forma net leverage are each `—`, with Reporting unit and Basis and limitation "
    "stated (say which sources were read)."
)
POST_BS_NEAR_NONE = (
    "`Post-balance-sheet adjustments`: to state that there is no event, write the Event exactly "
    "`None found in the sources read` and the other cells as asked; any other Event names an "
    "event."
)


def test_the_post_balance_sheet_none_sentence_and_near_none_issue_are_unchanged():
    from deploy_workflow.owners import cpos_launch_prompts, cpos_launch_tables

    spec = cpos_launch_tables.POST_BS
    assert cpos_launch_prompts._none_rule(spec) == POST_BS_NONE_SENTENCE
    assert cpos_launch_prompts._selector(spec).endswith(POST_BS_NONE_SENTENCE)
    assert cpos_launch_tables._near_none_issues(
        spec, spec.heading, "None found in the sources read."
    ) == [POST_BS_NEAR_NONE]
    none_text = "None found in the sources read"
    assert cpos_launch_tables._near_none_issues(spec, spec.heading, none_text) == []
    assert cpos_launch_tables._near_none_issues(spec, spec.heading, "Notes issued") == []


PRO_FORMA_NONE_SENTENCE = (
    " If no source states a pro forma interest, write one row whose As of is exactly "
    "`Not stated` (no other punctuation or wording), whose Pro forma interest, Interest measure, "
    "EBITDA and Pro forma interest cover are each `\u2014`, with Reporting unit and Basis and "
    "limitation stated (say which sources were read)."
)


def test_the_pro_forma_table_is_sent_the_none_sentence_naming_its_own_first_column():
    from deploy_workflow.owners import cpos_launch_prompts, cpos_launch_tables

    spec = cpos_launch_tables.PRO_FORMA
    assert cpos_launch_prompts._none_rule(spec) == PRO_FORMA_NONE_SENTENCE
    assert cpos_launch_prompts._selector(spec).endswith(PRO_FORMA_NONE_SENTENCE)
    assert "If no such event" not in cpos_launch_prompts._selector(spec)


def test_a_near_none_pro_forma_as_of_is_told_the_exact_text():
    from deploy_workflow.owners import cpos_launch_tables

    spec = cpos_launch_tables.PRO_FORMA
    expected = (
        "`Pro forma interest and cover`: to state that there is no pro forma interest, write "
        "the As of exactly `Not stated` and the other cells as asked; any other As of names "
        "a pro forma interest."
    )
    assert cpos_launch_tables._near_none_issues(spec, spec.heading, "not stated.") == [expected]
    assert cpos_launch_tables._near_none_issues(spec, spec.heading, "Not stated") == []
    assert cpos_launch_tables._near_none_issues(spec, spec.heading, "2024-11-05") == []


PRO_FORMA_ROW = (
    "| 2024-11-05 | 110 | cash interest | 500 | 4.55 | US$m | Reported EBITDA; the notes issue. |"
)
PRO_FORMA_ADJUSTED_ROW = (
    "| 2024-11-05 | 110 | cash interest | 550 | 5.00 | US$m | Adjusted EBITDA; the notes issue. |"
)


def _pro_forma_issues_of(tmp_path, *rows):
    home = tmp_path / f"case{len(list(tmp_path.iterdir()))}"
    home.mkdir()
    prepared, task, context = good_task(home, "CP-1", "credit_snapshot")
    raw = answer(context, list(prepared.plan.layout.routes))
    header, separator, _none = PRO_FORMA_NONE.splitlines()
    table = "\n".join([header, separator, *rows])
    changed = raw.replace(PRO_FORMA_NONE, table)
    assert changed != raw
    return _checked_handoff(task, changed.encode(), checker(prepared.layout))


def test_pro_forma_rows_with_a_stated_cover_only_beside_stated_figures_are_accepted(tmp_path):
    assert _pro_forma_issues_of(tmp_path, PRO_FORMA_ROW) == ()
    assert _pro_forma_issues_of(tmp_path, PRO_FORMA_ROW, PRO_FORMA_ADJUSTED_ROW) == ()
    gap = (
        "| 2024-11-05 | Not supplied: x | cash interest | 500 | Not supplied: x | US$m "
        "| Reported EBITDA; s. |"
    )
    assert _pro_forma_issues_of(tmp_path, gap) == ()


@pytest.mark.parametrize(
    "row",
    [
        (
            "| 2024-11-05 | Not supplied: x | cash interest | 500 | 4.55 | US$m "
            "| Reported EBITDA; s. |"
        ),
        (
            "| 2024-11-05 | Not supplied: x | cash interest | Not supplied: y | 4.55 | US$m "
            "| Reported EBITDA; s. |"
        ),
        (
            "| 2024-11-05 | 110 | cash interest | Not supplied: y | 4.55 | US$m "
            "| Reported EBITDA; s. |"
        ),
    ],
)
def test_a_pro_forma_cover_beside_a_stated_gap_is_refused_naming_the_row(tmp_path, row):
    issues = _pro_forma_issues_of(tmp_path, row)
    assert any(
        "Pro forma interest and cover" in i and "2024-11-05" in i and "Not supplied" in i
        for i in issues
    ), issues


@pytest.mark.parametrize("cover", ["4.545", "5", "4.5", "1,004.55"])
def test_a_pro_forma_cover_not_to_exactly_two_decimals_is_refused(tmp_path, cover):
    issues = _pro_forma_issues_of(tmp_path, PRO_FORMA_ROW.replace("4.55", cover))
    assert any("Pro forma interest cover" in i and "two decimal" in i for i in issues), issues


@pytest.mark.parametrize(
    ("rows", "words"),
    [
        (
            [PRO_FORMA_ROW.replace("Reported EBITDA", "Core earnings")],
            "Reported EBITDA` or `Adjusted EBITDA",
        ),
        ([PRO_FORMA_ROW, PRO_FORMA_ROW], "once"),
        ([PRO_FORMA_ADJUSTED_ROW, PRO_FORMA_ADJUSTED_ROW], "once"),
        ([PRO_FORMA_ADJUSTED_ROW, PRO_FORMA_ROW], "first"),
        (
            [PRO_FORMA_ROW, PRO_FORMA_ADJUSTED_ROW, PRO_FORMA_ADJUSTED_ROW.replace("5.00", "5.01")],
            "at most two",
        ),
        (
            [PRO_FORMA_ROW, PRO_FORMA_ADJUSTED_ROW.replace("cash interest", "interest expense")],
            "one Interest measure",
        ),
    ],
)
def test_pro_forma_rows_name_one_ebitda_basis_each_and_one_interest_measure(tmp_path, rows, words):
    issues = _pro_forma_issues_of(tmp_path, *rows)
    assert any("Pro forma interest and cover" in i and words in i for i in issues), issues


def test_a_pro_forma_shape_refusal_is_not_reported_twice(tmp_path):
    # Fails the shape check (Interest measure) and `_pro_forma_issues` (cover to three decimals).
    bad = PRO_FORMA_ROW.replace("cash interest", "interest paid").replace("4.55", "4.545")
    issues = [i for i in _pro_forma_issues_of(tmp_path, bad) if "Pro forma interest" in i]
    assert len(issues) == 1, issues


@pytest.mark.parametrize("cover", ["9.99", "4.54", "4.56"])
def test_a_pro_forma_cover_that_is_not_ebitda_over_interest_is_refused(tmp_path, cover):
    issues = _pro_forma_issues_of(tmp_path, PRO_FORMA_ROW.replace("4.55", cover))
    assert any(
        "Pro forma interest and cover" in i and "2024-11-05" in i and cover in i and "4.55" in i
        for i in issues
    ), issues


def test_a_pro_forma_cover_is_accepted_at_half_up_or_half_even(tmp_path):
    # 1 / 8 = 0.125 is a tie at two places: 0.13 half-up, 0.12 half-even.
    row = "| 2024-11-05 | 8 | cash interest | 1 | {} | US$m | Reported EBITDA; s. |"
    for cover in ("0.13", "0.12"):
        issues = _pro_forma_issues_of(tmp_path, row.format(cover))
        assert not any("expected cover" in i for i in issues), issues
    issues = _pro_forma_issues_of(tmp_path, row.format("0.14"))
    assert any("expected cover is 0.13" in i for i in issues), issues


def test_a_pro_forma_cover_stated_as_a_gap_beside_two_figures_is_refused_unless_interest_is_zero(
    tmp_path,
):
    gap = PRO_FORMA_ROW.replace("4.55", "Not supplied: not worked")
    issues = _pro_forma_issues_of(tmp_path, gap)
    assert any("Pro forma interest and cover" in i and "calculate" in i for i in issues), issues
    zero = PRO_FORMA_ROW.replace("| 110 |", "| 0 |")
    gap_zero = zero.replace("4.55", "Not supplied: interest is zero")
    assert not any("calculate" in i for i in _pro_forma_issues_of(tmp_path, gap_zero))
    issues = _pro_forma_issues_of(tmp_path, zero)
    assert any("Pro forma interest and cover" in i and "zero" in i for i in issues), issues


def test_a_pro_forma_ebitda_must_equal_t4_9s_latest_numerator_of_its_label(tmp_path):
    other = PRO_FORMA_ROW.replace("| 500 |", "| 501 |").replace("4.55", "4.55")
    issues = _pro_forma_issues_of(tmp_path, other)
    assert any(
        "Pro forma interest and cover" in i and "501" in i and "500" in i and "T4.9" in i
        for i in issues
    ), issues
    # The helper's register has no adjusted row: the adjusted row is untied.
    assert _pro_forma_issues_of(tmp_path, PRO_FORMA_ROW, PRO_FORMA_ADJUSTED_ROW) == ()


def test_a_lone_adjusted_pro_forma_row_is_refused(tmp_path):
    issues = _pro_forma_issues_of(tmp_path, PRO_FORMA_ADJUSTED_ROW)
    assert any("Pro forma interest and cover" in i and "Reported EBITDA" in i for i in issues)


def test_the_cp1_bridge_rule_names_no_subtotal_and_keeps_ids_in_the_column(tmp_path):
    prepared, *_ = good_task(tmp_path, "CP-1", "credit_snapshot")
    text = (tmp_path / "out" / prepared.plan.instructions["CP-1"].path).read_text()
    line = next(x for x in text.splitlines() if "Add-Back ID numbers" in x)
    assert "subtotal" not in line and "in this column only" in line, line


def test_every_prose_module_carries_the_2026_11_28_institutional_voice_rules(tmp_path):
    _, texts = all_instructions(tmp_path, "deep_credit_assessment")
    for module, text in texts.items():
        if module in DATA_MODULE_IDS or module == "CP-8":
            continue
        head = text.partition(cpos_launch.METHOD_MARK)[0]
        for phrase in (
            "active first-person plural credit-desk voice (`We view...`",
            "bold declarative first sentence (`**We view ...**`)",
            "bold 5–10 word thesis lead-in",
            "Never append tautological disclaimers",
            "**Upgrade triggers**",
            "**Downgrade triggers**",
            "Style exemplar (format only, not issuer evidence):",
            "6.375%",
            "MW, GW, tonnes",
            "€250mm",
            "`## Calculations`, one expression per row: numbers, `+ - × /`, grouping brackets",
            "Single cutoff disclosure:",
        ):
            assert phrase in head, (module, phrase)
    cp0_head = texts["CP-0"].partition(cpos_launch.METHOD_MARK)[0]
    assert "Single cutoff disclosure: `CP-0` (`Intake & scope`) owns" in cp0_head


def test_cp2_prose_scope_block_bans_textbook_headings_and_folds_5a_5b(tmp_path):
    _, texts = all_instructions(tmp_path, "deep_credit_assessment")
    cp2_head, _, cp2_method = texts["CP-2"].partition(cpos_launch.METHOD_MARK)
    assert cpos_launch.CP2_PROSE_SCOPE_BLOCK in cp2_head
    assert cpos_launch.CP2_PROSE_SCOPE_BLOCK not in cp2_method
    for phrase in (
        "Porter's Five Forces",
        "PESTEL",
        "SWOT",
        "Overall credit view",
        "CP-2 Completed.",
        "### Key findings",
        "### Business and operating leverage",
        "T2.10",
    ):
        assert phrase in cp2_head, phrase
    for module, text in texts.items():
        if module != "CP-2":
            assert cpos_launch.CP2_PROSE_SCOPE_BLOCK not in text, module


def test_cp3_and_cp6_desk_view_instructions(tmp_path):
    _, texts = all_instructions(tmp_path, "deep_credit_assessment")
    cp3_head, _, cp3_method = texts["CP-3"].partition(cpos_launch.METHOD_MARK)
    assert cpos_launch.CP3_DESK_VIEW_BLOCK in cp3_head
    assert cpos_launch.CP3_DESK_VIEW_BLOCK not in cp3_method
    assert "Neither wins overall" in cp3_head
    assert "**Conditional Desk View**" in cp3_head
    cp6_head, _, cp6_method = texts["CP-6"].partition(cpos_launch.METHOD_MARK)
    assert "Final Sizing Posture:" in cp6_head
    assert "**Conditional Desk View**" in cp6_head
    assert "**Conditional Desk View**" not in cp6_method
    for module, text in texts.items():
        if module != "CP-3":
            assert cpos_launch.CP3_DESK_VIEW_BLOCK not in text, module
        if module not in {"CP-3", "CP-6"}:
            assert "Conditional Desk View" not in text.partition(cpos_launch.METHOD_MARK)[0], module


def test_h02_prepare_refuses_held_run_directory_without_modifying_files(tmp_path, monkeypatch):
    from deploy_workflow.model.run_lock import RunDirBusy, _single_writer

    out, ctx, src = tmp_path / "out", context_file(tmp_path), issuer_folder(tmp_path)
    seen, real = [], cpos_launch.load_context
    monkeypatch.setattr(cpos_launch, "load_context", lambda b: (seen.append(1), real(b))[1])
    prepare(ctx, src, out, config="sol-medium", cap="15")
    assert len(seen) == 1
    before = ((out / "workflow.json").read_bytes(), (out / "instructions/CP-0.md").read_bytes())
    with _single_writer(out), pytest.raises(RunDirBusy):
        prepare(ctx, src, out, config="sol-medium", cap="10")
    assert (
        (out / "workflow.json").read_bytes(),
        (out / "instructions/CP-0.md").read_bytes(),
    ) == before


def test_handoff_schemas_is_stdlib_only_and_matches_launcher_and_reader_exports():
    import ast
    import sys

    from deploy_workflow import handoff_schemas as schemas
    from deploy_workflow.credit_os import handoff_fields as fields
    from deploy_workflow.owners import cpos_launch_tables as tables

    source_text = (ROOT / "src/deploy_workflow/handoff_schemas.py").read_text(encoding="utf-8")
    tree = ast.parse(source_text)
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported_roots.add(node.module.split(".", 1)[0])
    assert imported_roots <= sys.stdlib_module_names
    assert "deploy_workflow" not in imported_roots
    assert "deploy_vii" not in imported_roots

    assert fields.DIRECTIONS is schemas.DIRECTIONS is tables.DIRECTIONS is cpos_launch.DIRECTIONS
    assert fields.EVENT_PREFIX is schemas.EVENT_PREFIX
    assert fields.EVENT_HEADERS == list(schemas.EVENT_COLUMNS)
    assert tables.EVENT_COLUMNS is schemas.EVENT_COLUMNS is cpos_launch.EVENT_COLUMNS
    assert fields.EVENT_SHAPES is schemas.EVENT_SHAPES is tables.EVENT_SHAPES
    assert fields.EVENT_STATUS is schemas.EVENT_STATUS is tables.EVENT_STATUS
    assert fields.EVENT_STATUS is cpos_launch.EVENT_STATUS
    assert fields.MAP_PREFIX is schemas.MAP_PREFIX
    assert fields.MAP_HEADERS == list(schemas.EDGE_COLUMNS)
    assert tables.EDGE_COLUMNS is schemas.EDGE_COLUMNS
    assert fields.MAP_EDGES is schemas.MAP_EDGES is tables.MAP_EDGES
    assert tables.FACTS is schemas.FACTS and fields._FACTS is schemas.FACTS
    assert tables.DASHES is schemas.DASHES
    assert fields.CHART_PREFIX is schemas.CHART_PREFIX
    assert fields.CHART_LAST_COLUMNS == list(schemas.CHART_LAST_COLUMNS)
    assert tables.CHART_LAST_COLUMNS is schemas.CHART_LAST_COLUMNS
    assert fields.BRIDGE_HEADING is schemas.BRIDGE_HEADING
    assert fields.ALLOCATION_HEADING is schemas.ALLOCATION_HEADING
    assert fields.MONEY_UNIT is schemas.MONEY_UNIT is tables.MONEY_UNIT
    assert fields.PLAIN_AMOUNT is schemas.PLAIN_NUMBER is tables.PLAIN_NUMBER
    assert tables.PAIR_COLUMNS is schemas.PAIR_COLUMNS
    assert tables.PEER_COLUMNS is schemas.PEER_COLUMNS
    assert tables.YIELD_COLUMNS is schemas.YIELD_COLUMNS
    assert tables.RECOVERY_BY_CLASS is schemas.RECOVERY_BY_CLASS
    assert tables.DEBT_STACK_HEADING is schemas.DEBT_STACK_HEADING
    assert tables.MARKET_YIELD_HEADING is schemas.MARKET_YIELD_HEADING

    assert tables.NOT_SUPPLIED == "Not supplied:"
    assert not fields.STATED_GAP.match("Not calculable: negative EBITDA")
    assert fields.READER_STATED_GAP.match("Not calculable: negative EBITDA")


def test_checker_catches_source_table_error_and_avoids_duplicate_faults(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-4")
    good = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)
    assert _checked_handoff(task, good.encode(), check) == ()

    # Escaped backslash before pipe splits into 3 cells in source.py (2 in table_faults).
    escape_table = (
        "\n### Escaped backslash note\n\n"
        "| Col A | Col B |\n| --- | --- |\n| left \\\\| right | ok |\n"
    )
    bad_escape = good.replace("## Gaps\n\nNone.", f"## Gaps\n{escape_table}")
    escape_issues = _checked_handoff(task, bad_escape.encode(), check)
    assert any("Malformed table at line" in issue for issue in escape_issues), escape_issues

    # Body before first heading passes markdown_files when routes exist, but collapses store.
    preamble = "Stray body before first heading.\n\n" + good
    preamble_issues = _checked_handoff(task, preamble.encode(), check)
    assert any("Body before first heading" in issue for issue in preamble_issues), preamble_issues

    # A table already caught by table_faults is NOT duplicated with a second tableError message.
    mismatch_table = "\n### Mismatched note\n\n| Col A | Col B |\n| --- | --- |\n| only one |\n"
    bad_mismatch = good.replace("## Gaps\n\nNone.", f"## Gaps\n{mismatch_table}")
    mismatch_issues = _checked_handoff(task, bad_mismatch.encode(), check)
    assert any(
        "Markdown table row does not match its header at line" in issue for issue in mismatch_issues
    ), mismatch_issues
    assert not any("Malformed table at line" in issue for issue in mismatch_issues), mismatch_issues


def test_checker_catches_reader_fields_structural_error_without_duplicating_chart_issues(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-4")
    good = answer(context, list(prepared.plan.layout.routes))
    check = checker(prepared.layout)

    bad_summary = good.replace(
        "## Calculations",
        "### Reader summary\n\n| Bottom line | Confidence |\n| --- | --- |\n| x | High |\n\n"
        "## Calculations",
    )
    summary_issues = _checked_handoff(task, bad_summary.encode(), check)
    assert any("Reader summary is not in its two tables" in issue for issue in summary_issues), (
        summary_issues
    )

    unknown_chart = good.replace(
        "## Calculations",
        "### Chart data: unrecognized figure\n\n| Foo | Bar |\n| --- | --- |\n| 1 | 2 |\n\n"
        "## Calculations",
    )
    chart_err_issues = _checked_handoff(task, unknown_chart.encode(), check)
    assert any(
        "Chart data: unrecognized figure is not in its fixed table" in issue
        for issue in chart_err_issues
    ), chart_err_issues

    # Existing chart_issues refusal on Chart data: covenant headroom is not duplicated.
    bad_chart_val = good.replace("| 5.0 | 4.2 |", "| 5.0 | not_a_number |")
    headroom_issues = _checked_handoff(task, bad_chart_val.encode(), check)
    assert any("Chart data: covenant headroom" in issue for issue in headroom_issues)
    assert not any("is not in its fixed table" in issue for issue in headroom_issues), (
        headroom_issues
    )

    # Prefix collision guard: "Chart data: debt" is not suppressed by "Chart data: debt stack".
    (tmp_path / "cp1").mkdir()
    cp1_prep, cp1_task, cp1_ctx = good_task(tmp_path / "cp1", "CP-1")
    cp1_good = answer(cp1_ctx, list(cp1_prep.plan.layout.routes))
    cp1_prefix = re.sub(
        r"### Chart data: debt stack\n\n(?:\|.*\n)+",
        "### Chart data: debt\n\n| Foo | Bar |\n| --- | --- |\n| 1 | 2 |\n",
        cp1_good,
    )
    cp1_issues = _checked_handoff(cp1_task, cp1_prefix.encode(), checker(cp1_prep.layout))
    assert any("Chart data: debt stack" in issue for issue in cp1_issues), cp1_issues
    assert any("Chart data: debt is not in its fixed table" in issue for issue in cp1_issues), (
        cp1_issues
    )


def test_checker_skips_parser_parity_on_blocked_handoff(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-4", "covenant_refinancing")
    task = legal_declared(task, "none")
    routes = [r for r in prepared.plan.layout.routes if r.module_id == "CP-4"]
    blocked_text = blocked_cp4(context, routes)
    escape_table = (
        "\n### Escaped backslash note\n\n"
        "| Col A | Col B |\n| --- | --- |\n| left \\\\| right | ok |\n"
    )
    blocked_with_escape = blocked_text.replace("## Gaps\n\nNone.", f"## Gaps\n{escape_table}")
    check = checker(prepared.layout)
    blocked_issues = _checked_handoff(task, blocked_with_escape.encode(), check)
    assert blocked_issues == (), blocked_issues

    unblocked_task = legal_declared(task, "executed")
    unblocked_text = blocked_with_escape.replace(
        "module_status: Blocked", "module_status: Complete"
    )
    unblocked_issues = _checked_handoff(unblocked_task, unblocked_text.encode(), check)
    assert any("Malformed table at line" in issue for issue in unblocked_issues), unblocked_issues


def test_every_module_prompt_carries_pipe_escape_and_table_id_placement_without_duplication(
    tmp_path,
):
    _, texts = all_instructions(tmp_path, "lite_credit_assessment")
    assert texts
    placement = "on its own line immediately between the register heading and its pipe table"
    for module, text in texts.items():
        head = text.partition(cpos_launch.METHOD_MARK)[0]
        assert "`\\|`" in head and "Markdown table cell" in head, module
        assert "where used, place `<!-- table-id: ... -->`" in head, module
        assert head.count(placement) == 1, module
    assert "Nowhere write an HTML comment" in texts["CP-1"].partition(cpos_launch.METHOD_MARK)[0]

    pinned_dir = tmp_path / "pinned"
    pinned_dir.mkdir()
    settings = context_file(pinned_dir, "lite_credit_assessment")
    data = json.loads(settings.read_text())
    data["assumptions"]["cp2a"] = {
        "scenarios": [{"ebitda_decline_pct": "20", "interest_increase_pct": "10"}],
        "rationale": "Committee stress case",
    }
    settings.write_text(json.dumps(data))
    prepared = prepare(
        settings, issuer_folder(pinned_dir), pinned_dir / "out", config="sol-medium", cap="20"
    )
    cp2a_head = (
        (pinned_dir / "out" / prepared.plan.instructions["CP-2A"].path)
        .read_text()
        .partition(cpos_launch.METHOD_MARK)[0]
    )
    assert "<!-- table-id: T2DS.1 -->" in cp2a_head
    assert cp2a_head.count("on its own line") == 1
