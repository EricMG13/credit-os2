"""The Credit Snapshot template's fixed text: placeholder words, Model and Snapshot row lists.

A placeholder (CS-R11) is a word shown in grey italic inside an analyst cell that no formula in the
workbook reads, naming what goes there. It is never stored as data: the `Sources` sheet lists the
cell as kind `analyst` with empty text. An analyst cell a formula reads stays empty and is left out
of this table.
"""

from __future__ import annotations

from typing import NamedTuple

# (block, column) of an analyst cell -> the word it shows. A talk range is two entered cells; with
# none entered they are analyst cells showing the unit (CS-R10).
PLACEHOLDERS: dict[tuple[str, str], str] = {
    ("New issue", "Talk spread low (bps)"): "bps",
    ("New issue", "Talk spread high (bps)"): "bps",
    ("New issue", "Talk OID low"): "px",
    ("New issue", "Talk OID high"): "px",
    ("New issue", "FIGI"): "FIGI",
    ("New issue", "Commit date"): "date",
    ("New issue", "Covenant score"): "score",
    ("Capital structure", "FIGI"): "FIGI",
    ("Peers and relative value", "FIGI"): "FIGI",
}
# the same by (block, row, column), for a cell whose word depends on its row.
PLACEHOLDERS_AT_ROW: dict[tuple[str, str, str], str] = {
    ("Header", "Issuer FIGI", "Value"): "FIGI",
    ("Corporate ratings", "S&P", "Rating and outlook"): "S&P",
    ("Corporate ratings", "Fitch", "Rating and outlook"): "Fitch",
    ("Recommendation", "Analyst", "Name"): "name",
    ("Recommendation", "Analyst", "Date"): "date",
}


# The fixed short label under each scorecard factor (CS-R10), by the factor's name.
SCORECARD_SHORT_LABELS: dict[str, str] = {
    "Scale": "Scale",
    "Market position": "Position",
    "Regulatory exposure": "Regul.",
    "Technology": "Tech",
    "Barriers to entry": "Barriers",
    "Leverage": "Lever.",
    "Free cash flow": "FCF",
    "Liquidity": "Liquid.",
    "Rating trend": "Rating trend",
    "Geographic diversification": "Geogr.",
    "Product diversification": "Mix",
    "Market share": "Share",
    "Customer concentration": "Cust.",
    "Market access": "Access",
    "Maturity profile": "Matur.",
    "Interest cover": "Cover",
    "Financial policy": "Policy",
}


def placeholder(block: str, row: str, column: str) -> str | None:
    """The word an analyst cell shows, or None when it stays empty."""
    return PLACEHOLDERS_AT_ROW.get((block, row, column)) or PLACEHOLDERS.get((block, column))


class ModelRow(NamedTuple):
    """A Model template row; `issuer` names the kind of issuer rows put here (else None)."""

    label: str | None
    display: str | None
    style: str
    source: str | None
    issuer: str | None
    when: str | None


class ModelSection(NamedTuple):
    """A Model sheet section: its title, the statement it draws from and its rows."""

    title: str
    statement: str
    rows: tuple[ModelRow, ...]


class SnapshotRow(NamedTuple):
    """A Snapshot row mirroring the Model row `row` of `section`."""

    label: str
    section: str
    row: str
    style: str


MODEL_SECTIONS: tuple[ModelSection, ...] = (
    ModelSection(
        "Income statement",
        "T4.4",
        (
            ModelRow(
                None,
                None,
                "indent",
                None,
                "segment",
                "one row per segment of the Segment schedule, each followed by its YoY "
                "row (style ratio, display YoY, label '<segment> YoY')",
            ),
            ModelRow("Revenue", "Revenue", "subtotal", "named:revenue", None, None),
            ModelRow("Revenue YoY", "YoY", "ratio", "computed:yoy", None, None),
            ModelRow(
                "Cost of sales",
                "Cost of sales",
                "plain",
                "labels:COGS|Cost of sales|Cost of goods sold",
                None,
                None,
            ),
            ModelRow("Gross profit", "Gross profit", "subtotal", "labels:Gross profit", None, None),
            ModelRow("Gross profit YoY", "YoY", "ratio", "computed:yoy", None, None),
            ModelRow("Gross profit margin", "Margin", "ratio", "computed:margin", None, None),
            ModelRow(
                "Operating expenses",
                "Operating expenses",
                "plain",
                "labels:Operating expenses|OPEX",
                None,
                None,
            ),
            ModelRow("EBIT", "EBIT", "subtotal", "labels:EBIT", None, None),
            ModelRow(
                "D&A",
                "D&A",
                "plain",
                "labels:D&A|Depreciation and amortisation|Depreciation and amortization",
                None,
                None,
            ),
            ModelRow(
                "EBITDA",
                "EBITDA",
                "subtotal",
                "fixed:EBITDA (Reported)|named:ebitda when it names EBITDA (Reported)",
                None,
                None,
            ),
            ModelRow(
                None,
                None,
                "indent",
                None,
                "realised add-back",
                "one row per add-back the bridge classifies realised",
            ),
            ModelRow(
                "Adjustments",
                "Adjustments",
                "subtotal",
                "computed:sum of the realised add-back rows",
                None,
                None,
            ),
            ModelRow("Adj. EBITDA", "Adj. EBITDA", "subtotal", "computed:CS-R8", None, None),
            ModelRow("Adj. EBITDA margin", "Margin", "ratio", "computed:margin", None, None),
            ModelRow("Adj. EBITDA YoY", "YoY", "ratio", "computed:yoy", None, None),
            ModelRow(
                None,
                None,
                "memo",
                None,
                "unrealised add-back",
                "one row per add-back the bridge classifies unrealised, tagged "
                "unrealised, then each add-back classified neither way with its label "
                "suffixed (unclassified) (RC10)",
            ),
            ModelRow(
                "Structuring EBITDA",
                "Structuring EBITDA",
                "memo",
                "fixed:EBITDA (Adjusted); EBITDA (Reported) when the issuer states none",
                None,
                None,
            ),
        ),
    ),
    ModelSection(
        "Cash flow",
        "T4.5",
        (
            ModelRow(
                "Adj. EBITDA",
                "Adj. EBITDA",
                "plain",
                "repeat:Income statement / Adj. EBITDA",
                None,
                None,
            ),
            ModelRow(
                "Cash interest",
                "Cash interest",
                "plain",
                "named:interest|fixed:Cash Interest Paid",
                None,
                None,
            ),
            ModelRow("Leases", "Leases", "plain", "labels:Leases|Lease payments", None, None),
            ModelRow(
                "Cash taxes",
                "Cash taxes",
                "plain",
                "named:taxes|labels:Cash taxes paid|Cash Taxes Paid",
                None,
                None,
            ),
            ModelRow("Other", "Other", "plain", "labels:Other", None, None),
            ModelRow("FFO", "FFO", "subtotal", "labels:FFO", None, None),
            ModelRow(
                "Change in working capital",
                "Change in working capital",
                "plain",
                "named:wc",
                None,
                None,
            ),
            ModelRow(
                "Cash taxes and working capital, combined",
                "Cash taxes and working capital, combined",
                "plain",
                "forecast:tax_wc, Base and Downside columns only (G3)",
                None,
                None,
            ),
            ModelRow(
                "CFO", "CFO", "subtotal", "fixed:Net Cash from Operating Activities", None, None
            ),
            ModelRow(
                "Capex and intangibles", "Capex and intangibles", "plain", "named:capex", None, None
            ),
            ModelRow("FCF", "FCF", "subtotal", "named:fcf", None, None),
            ModelRow("Acquisitions", "Acquisitions", "plain", "labels:Acquisitions", None, None),
            ModelRow(
                "Debt issued (repaid)",
                "Debt issued (repaid)",
                "plain",
                "labels:Debt issuance and repayment|Net debt issued (repaid)",
                None,
                None,
            ),
            ModelRow(
                "Equity issued (repurchased)",
                "Equity issued (repurchased)",
                "plain",
                "labels:Equity issuance and buyback|Net equity issued (repurchased)",
                None,
                None,
            ),
            ModelRow("Dividends", "Dividends", "plain", "labels:Dividends", None, None),
            ModelRow(
                "Net cash flow", "Net cash flow", "subtotal", "fixed:Net Cash Change", None, None
            ),
        ),
    ),
    ModelSection(
        "Balance sheet",
        "T4.6",
        (
            ModelRow("Cash", "Cash", "plain", "named:cash|fixed:Cash & Equivalents", None, None),
            ModelRow(
                "Undrawn revolver", "Undrawn revolver", "memo", "app model:undrawn", None, None
            ),
            ModelRow("Liquidity", "Liquidity", "memo", "app model:liquidity", None, None),
            ModelRow(
                "Revolver size",
                "Revolver size",
                "memo",
                "instrument table:Commitment of the one revolver",
                None,
                None,
            ),
            ModelRow(
                "Revolver margin",
                "Revolver margin",
                "memo",
                "instrument table:Coupon or Margin of the one revolver",
                None,
                None,
            ),
            ModelRow(
                None,
                None,
                "indent",
                None,
                "facility",
                "one row per instrument of the instrument table; a figure in the latest"
                " fiscal-year column only",
            ),
            ModelRow(
                "Finance leases",
                "Finance leases",
                "indent",
                "labels:Finance leases|Finance lease liabilities",
                None,
                None,
            ),
            ModelRow(
                "Secured debt",
                "Secured debt",
                "subtotal",
                "labels:Senior Secured Debt|Senior debt|Secured debt",
                None,
                None,
            ),
            ModelRow(
                "Unsecured debt",
                "Unsecured debt",
                "subtotal",
                "labels:Senior Unsecured Debt|Unsecured debt",
                None,
                None,
            ),
            ModelRow(
                "Total debt", "Total debt", "subtotal", "named:debt|fixed:Total Debt", None, None
            ),
            ModelRow("Net debt", "Net debt", "subtotal", "fixed:the net debt table", None, None),
            ModelRow(
                "Net receivables",
                "Net receivables",
                "plain",
                "labels:Trade Receivables|Net receivables",
                None,
                None,
            ),
            ModelRow("Inventories", "Inventories", "plain", "labels:Inventories", None, None),
            ModelRow("Payables", "Payables", "plain", "labels:Trade Payables|Payables", None, None),
        ),
    ),
    ModelSection(
        "Credit metrics",
        "T4.9",
        (
            ModelRow(
                "LTM Adj. EBITDA",
                "LTM Adj. EBITDA",
                "memo",
                "computed:window sum or own column",
                None,
                None,
            ),
            ModelRow(
                "Senior secured leverage",
                "Senior secured leverage",
                "plain",
                "computed:ratio",
                None,
                None,
            ),
            ModelRow("Total leverage", "Total leverage", "plain", "computed:ratio", None, None),
            ModelRow("Net leverage", "Net leverage", "subtotal", "computed:ratio", None, None),
            ModelRow("Interest cover", "Interest cover", "plain", "computed:ratio", None, None),
            ModelRow("FCF to debt", "FCF to debt", "ratio", "computed:ratio", None, None),
            ModelRow(
                "SG&A to revenue",
                "SG&A to revenue",
                "ratio",
                "computed:ratio; operand labels:SGA|SG&A",
                None,
                None,
            ),
            ModelRow("D&A to revenue", "D&A to revenue", "ratio", "computed:ratio", None, None),
            ModelRow("DSO", "DSO, days", "plain", "computed:days", None, None),
            ModelRow("DSI", "DSI, days", "plain", "computed:days", None, None),
            ModelRow("DPO", "DPO, days", "plain", "computed:days", None, None),
            ModelRow("Cash tax rate", "Cash tax rate", "ratio", "no definition ruled", None, None),
            ModelRow("Capex to revenue", "Capex to revenue", "ratio", "computed:ratio", None, None),
            ModelRow(
                None,
                None,
                "plain",
                None,
                "operating KPI",
                "RC5: one row per operating KPI of the Operating KPIs table, as "
                "written; a wholly absent table keeps its one-sentence gap line (row "
                "Gap, column Text)",
            ),
            ModelRow(
                "LTM Structuring EBITDA",
                "LTM Structuring EBITDA",
                "memo",
                "computed:window sum or own column",
                None,
                None,
            ),
            ModelRow(
                "Total leverage on Structuring EBITDA",
                "Total leverage on Structuring EBITDA",
                "memo",
                "computed:ratio",
                None,
                None,
            ),
            ModelRow(
                "Net leverage on Structuring EBITDA",
                "Net leverage on Structuring EBITDA",
                "memo",
                "computed:ratio",
                None,
                None,
            ),
            ModelRow(
                "Interest cover on Structuring EBITDA",
                "Interest cover on Structuring EBITDA",
                "memo",
                "computed:ratio",
                None,
                None,
            ),
            ModelRow(
                "Total-debt Structuring multiple",
                "Total-debt Structuring multiple",
                "memo",
                "computed:LTM column only",
                None,
                None,
            ),
            ModelRow(
                "Total-debt Multiple",
                "Total-debt Multiple",
                "memo",
                "computed:LTM column only",
                None,
                None,
            ),
        ),
    ),
    ModelSection(
        "Assumptions",
        "app model",
        (
            ModelRow(
                None, None, "plain", None, "driver", "one row per driver the app's model holds"
            ),
        ),
    ),
)

SNAPSHOT_FINANCIALS_ROWS: tuple[SnapshotRow, ...] = (
    SnapshotRow("Revenue", "Income statement", "Revenue", "subtotal"),
    SnapshotRow("YoY", "Income statement", "Revenue YoY", "ratio"),
    SnapshotRow("Gross profit", "Income statement", "Gross profit", "subtotal"),
    SnapshotRow("YoY", "Income statement", "Gross profit YoY", "ratio"),
    SnapshotRow("Margin", "Income statement", "Gross profit margin", "ratio"),
    SnapshotRow("Adj. EBITDA", "Income statement", "Adj. EBITDA", "subtotal"),
    SnapshotRow("YoY", "Income statement", "Adj. EBITDA YoY", "ratio"),
    SnapshotRow("Margin", "Income statement", "Adj. EBITDA margin", "ratio"),
    SnapshotRow("Cash interest", "Cash flow", "Cash interest", "plain"),
    SnapshotRow("Leases", "Cash flow", "Leases", "plain"),
    SnapshotRow("Cash tax", "Cash flow", "Cash taxes", "plain"),
    SnapshotRow("Other", "Cash flow", "Other", "plain"),
    SnapshotRow("FFO", "Cash flow", "FFO", "subtotal"),
    SnapshotRow("Working capital", "Cash flow", "Change in working capital", "plain"),
    SnapshotRow("CFO", "Cash flow", "CFO", "subtotal"),
    SnapshotRow("Capex", "Cash flow", "Capex and intangibles", "plain"),
    SnapshotRow("FCF", "Cash flow", "FCF", "subtotal"),
    SnapshotRow("Net change in cash", "Cash flow", "Net cash flow", "subtotal"),
)

SNAPSHOT_BALANCE_ROWS: tuple[SnapshotRow, ...] = (
    SnapshotRow("Cash", "Balance sheet", "Cash", "plain"),
    SnapshotRow("Total debt", "Balance sheet", "Total debt", "subtotal"),
    SnapshotRow("Net debt", "Balance sheet", "Net debt", "subtotal"),
    SnapshotRow("LTM Adj. EBITDA", "Credit metrics", "LTM Adj. EBITDA", "memo"),
    SnapshotRow("Senior secured leverage", "Credit metrics", "Senior secured leverage", "plain"),
    SnapshotRow("Net leverage", "Credit metrics", "Net leverage", "subtotal"),
    SnapshotRow("Interest cover", "Credit metrics", "Interest cover", "plain"),
    SnapshotRow("Liquidity", "Balance sheet", "Liquidity", "memo"),
)


# RC40 (owner D71): the display format of a computed ratio, by the quantity its template row is.
PERCENT_FORMAT = "0.0%;(0.0%)"
MULTIPLE_FORMAT = '0.00"x";(0.00"x")'
DAYS_FORMAT = "0;(0)"


def _has_segments(block: ModelSection) -> bool:
    return any(row.issuer == "segment" for row in block.rows)


def _quantity_format(row: ModelRow) -> str | None:
    """The display format of one template row by its source and style, or None."""
    source = row.source or ""
    quantity = source.removeprefix("computed:")
    percent = quantity in ("yoy", "margin") or (
        quantity.startswith("ratio") and row.style == "ratio"
    )
    if percent or source == "no definition ruled" and row.style == "ratio":
        return PERCENT_FORMAT  # a yoy, a margin, a ratio-style row, Cash tax rate
    if quantity == "days":
        return DAYS_FORMAT
    multiple = quantity.startswith("ratio") or quantity == "LTM column only"
    return MULTIPLE_FORMAT if multiple and quantity != source else None


def display_format(section: str, label: str) -> str | None:
    """The number format a computed cell of this template row shows, or None when the row is not a
    ratio: percent for a yoy, margin or `ratio`-style row, days for a days row, a multiple for the
    other ratio rows and the LTM-only multiples. Display only; the stored value is not rescaled."""
    for block in MODEL_SECTIONS:
        if block.title != section:
            continue
        fixed = {row.label: row for row in block.rows}
        if label in fixed:
            return _quantity_format(fixed[label])
        if label.endswith(" YoY") and _has_segments(block):
            return PERCENT_FORMAT  # a segment's year-on-year row
    return None
