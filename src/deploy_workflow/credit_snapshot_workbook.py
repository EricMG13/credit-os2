"""The Credit Snapshot workbook writer: the repository's one `.xlsx` writer.

`workbook_bytes(snapshot)` turns the `Snapshot` that `credit_snapshot.gather` builds into one file
with five sheets, `Snapshot`, `Model`, `Inputs`, `Matrix` and `Sources`. It provides the layout.
The methodology's constants, the Excel formulas that derive each proposal from them and the
dropdowns come from `credit_snapshot_formulas`, which names cells by (sheet, block, row, column)
and leaves it to this module, which knows where each landed, to turn those names into addresses.

Every cell a block holds is written where `SnapshotCell.sheet` says, once, and is listed once on
`Sources` (`Sheet | Cell | Kind | Block | Row | Column | Module | Section | Line | Handoff text |
Handoff sha256 | Run | As of`). A cell is one of the five kinds of `credit_snapshot` (copied, gap,
computed, entered at run start, analyst) or one of three the writer adds: `label` (a title,
header, row name or rubric text, never a number), `formula` (its text is the formula as written)
and `rule` (a methodology constant, a plain number or name). Module ids, source references
(file names, page locators), hashes and run codes are drawn on `Sources` only: module text that
holds them is drawn without them on the other sheets. A `Basis:` line is kept on `Sources` beside
its paragraph and is never a cell of the four reader sheets; a scorecard row's own Basis cell is
the comment on its level cell.

A computed figure is written as a number rounded to 15 significant digits (owner D144), with the
number format `credit_snapshot.figure` returns, so the cell shows the handoff's digits; every other
figure and all other cells are text, as before.
Analyst cells are blank, with a dotted blue bottom border and no fill; nothing on any sheet is
filled or conditionally formatted yellow. A formula cell holds no cached value (openpyxl stores
none), so a program that does not calculate shows it empty; the plain values the app computed
(Credit Score, medians) stay beside.
The function is pure in the sense that cell values, styles and `Sources` rows are a function of the
snapshot; the zip and document timestamps are not promised identical.

openpyxl ships no type information and the repository allows neither a stub dependency nor a
type-check suppression, so its modules are loaded with `importlib` and used as untyped objects.
"""

from __future__ import annotations

import importlib
import importlib.resources
import io
import itertools
import logging
import math
import re
import struct
import textwrap
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from functools import cache
from typing import Any, NamedTuple

from deploy_workflow import credit_os_chips as chips
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_formulas as fx
from deploy_workflow import credit_snapshot_model as pm
from deploy_workflow import credit_snapshot_template as tpl
from deploy_workflow import drawn_names as dn
from deploy_workflow.cp2_scorecard import NOT_SCORED
from deploy_workflow.credit_os_catalogue import cp1_currency
from deploy_workflow.credit_snapshot_axis import (
    CORNER,
    GROUP_ROW,
    HEADER_NAME,
    MIXED_CURRENCY,
    PERIOD_ROW,
    UNIT_ROW,
    _base_row,
    _ColumnTable,
    _compact_labels,
    _line_head,
    _model_sheet,
    _ModelSheet,
    _Origin,
    _period_groups,
    _row_origins,
    _row_styles,
    _unit_key,
)
from deploy_workflow.credit_snapshot_model_blocks import (
    ADJUSTMENTS,
    BRIDGE,
    CONFIRMATION,
    DEBT_FACILITIES,
    FINANCIALS,
    FORMULA,
    GAP_LINE_COLUMN,
    GAP_LINE_ROW,
    HEADER_BLOCK,
    INPUTS,
    INSTRUMENT_INPUTS,
    INSTRUMENTS,
    LABEL,
    MATRIX,
    MODEL,
    NEW_ISSUE,
    OPERATING_KPIS,
    REFERENCE_UNIT,
    RUBRIC,
    RULE,
    SCORECARD,
    SEGMENTS,
    SNAPSHOT,
    SOURCES,
    STRENGTHS,
    Row,
    _align_model_rows,
    _analyst,
    _blocks,
    _by_row,
    _clean,
    _clean_label,
    _debt_property,
    _is_gap_line,
    _model_handoff_blocks,
    _model_output_cells,
    _model_period_key,
    _model_periods,
    _model_source_financials,
    _ModelAxis,
    _period_field,
    _period_register,
    _period_table_cells,
    _segment_schedule_cells,
    rounded_figure,
)
from deploy_workflow.prose_checks import ISO_4217
from deploy_workflow.recommendation import RECOMMENDATION_NAMES

# Moved to `credit_snapshot_model_blocks` and `credit_snapshot_axis`; the writer's tests still
# reach these here (until R1).
__all__ = [
    "INSTRUMENT_INPUTS",
    "OPERATING_KPIS",
    "SEGMENTS",
    "_align_model_rows",
    "_debt_property",
    "_model_handoff_blocks",
    "_model_output_cells",
    "_model_sheet",
    "_model_source_financials",
    "_period_table_cells",
    "_segment_schedule_cells",
]

_LOG = logging.getLogger(__name__)
_xl = importlib.import_module("openpyxl")
_styles = importlib.import_module("openpyxl.styles")
_comments = importlib.import_module("openpyxl.comments")
_rules = importlib.import_module("openpyxl.formatting.rule")
_props = importlib.import_module("openpyxl.worksheet.properties")
_page = importlib.import_module("openpyxl.worksheet.page")
_breaks = importlib.import_module("openpyxl.worksheet.pagebreak")
_validation = importlib.import_module("openpyxl.worksheet.datavalidation")
_utils = importlib.import_module("openpyxl.utils")
_drawing_image = importlib.import_module("openpyxl.drawing.image")

LOGO_NAME = "ssim-logo-blue.png"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
LOGO_POINTS = (139, 21)  # CS-R13; openpyxl sizes in pixels: points x 4/3
LOGO_PIXELS = (LOGO_POINTS[0] * 4 / 3, LOGO_POINTS[1] * 4 / 3)  # 185.33 by 28 px
LOGO_COLUMNS = 6  # grid columns the logo covers; the issuer name starts in the next one
TITLE_COLUMNS = 28  # grid columns the issuer name spans; the sheet note takes the rest


def _logo_bytes() -> bytes:
    """The firm's logo PNG shipped with the package; refused unless it is a PNG."""
    data = (importlib.resources.files("deploy_vii") / "assets" / "brand" / LOGO_NAME).read_bytes()
    if data[:8] != PNG_SIGNATURE:
        raise ValueError(f"{LOGO_NAME} is not a PNG file")
    width, height = struct.unpack(">II", data[16:24])
    if (
        abs(width / height - LOGO_POINTS[0] / LOGO_POINTS[1])
        > 0.03 * LOGO_POINTS[0] / LOGO_POINTS[1]
    ):
        raise ValueError(f"{LOGO_NAME} is {width}x{height}, not the 139 by 21 shape it is drawn at")
    return data


def _logo_image(data: bytes, anchor: str) -> Any:
    """An openpyxl image from PNG bytes. Its base class needs Pillow, which is not installed, so
    the subclass (built with `type`, as the base is untyped) sets the fields the writer reads and
    returns the bytes itself."""

    def init(self: Any) -> None:  # no super().__init__: Pillow is absent
        self.ref = io.BytesIO(data)
        self.width, self.height = LOGO_PIXELS
        self.format = "png"
        self.anchor = anchor

    def raw(self: Any) -> bytes:
        return data

    kind = type("_LogoImage", (_drawing_image.Image,), {"__init__": init, "_data": raw})
    return kind()


SOURCES_HEADER = (
    *("Sheet", "Cell", "Kind", "Block", "Row", "Column", "Module", "Section", "Line"),
    *("Handoff text", "Handoff sha256", "Run", "As of"),
)
SOURCES_WIDTHS = (10, 8, 20, 26, 32, 24, 9, 24, 6, 70, 22, 30, 12)
TEXT_COLUMN = SOURCES_HEADER.index("Handoff text") + 1

# The app's blue accent and neutrals (DESIGN.md). An analyst cell has no fill: a dotted blue bottom
# border marks it.
INK, QUIET, GAP_INK = "0A0A0A", "6B6B74", "52525B"
BLUE, BLUE_DARK, BLUE_TINT, HAIRLINE, GAP_EDGE = "1D4ED8", "1E3A8A", "EFF6FF", "E4E4E7", "8E8E96"
MARKET_INK = "1E40AF"
QUIET_GAP, UNIT, PEER = "gap_quiet", "unit", "peer"  # look keys: RD22, RD24, RD31 V10
READER_SHEETS = (SNAPSHOT, MODEL)  # the sheets the visual rulings (RD21 on) look
# the base looks of a computed cell and a formula on every other sheet (Inputs, Matrix)
BASE_COMPUTED, BASE_FORMULA = "computed_base", "formula_base"
# RD24: the per-row unit columns, drawn quiet and on one line (block, column)
UNIT_COLUMNS = frozenset({("Capital structure", "Currency"), ("EBITDA bridge", "Reporting unit")})
_PEER_ROW = re.compile(r"Peer [0-9]+")
RATING_CELL = ("Corporate ratings", "Rating and outlook")
NOT_ENTERED = "Not entered at run start"  # RD8, RD51(b): an agency the run did not enter
GAP_LINE_COLUMNS = ("Text", "Bridge")  # the column of a wholly absent block's one gap line
NOT_AVAILABLE = "Not available for this run."  # RD23: a wholly absent block's one gap line
HEAT = ("BFDBFE", "F4F4F5", "FDBA74")  # level 1 (strongest), 3, 5 (weakest): blue, neutral, orange

TITLE_ROWS = 2
MODEL_LABEL_WIDTH = 38.0  # the Model's frozen label column
MODEL_PERIOD_WIDTH = 11.0
FIRST_BAND = 4
LINE_POINTS = 12.0
ROW_POINTS = 15.0  # RD26: a Model row and a card's text-row unit; the Snapshot's own is row_height
MAX_HEIGHT = 409.0
CHARS_PER_UNIT = 1.15
A3_PRINTABLE = (1154.6, 805.9)  # A3 landscape less 0.25 in margins, in points (CS-R14)
PRINT_MARGIN = 0.25  # inches, every side
SCALE_FLOOR = 0.60  # below this estimate the page is one wide and as tall as it needs
CAP_WEIGHT = 60
TAIL_COLUMNS = fx.TAIL_COLUMNS  # shown after the periods they describe
NO_HEADER = ("Value", "Text")  # a one-column block needs no header over its values

BALANCE_CREDIT = "Balance sheet and credit metrics"
# gathered and kept for the enterprise value's checks; the Model holds the figures (CS-R15)
GATHERED_TOTALS = ("Capital structure totals", "EBITDA measures")
AS_WRITTEN_COLUMNS = (*snap.IDENTIFIERS, "Facility id")  # never redrawn
EQUITY_CAPTIONS = {
    "Equity value": "Equity value (selected net debt reporting unit)",
    "EV multiple": "EV multiple (times)",
}
GLYPHS = (("Strength", "▲", "Strengths"), ("Weakness", "▼", "Weaknesses"))
CAPITAL, PEERS_RV, PEERS = "Capital structure", "Peers and relative value", "Peers"
CHART_BLOCK = "Net leverage and interest cover"  # the chart's block (CS-R12)
CHART_SERIES = (  # the Model rows the chart plots, and each line's colour (DESIGN.md)
    ("Credit metrics", "Net leverage", "1D4ED8"),
    ("Credit metrics", "Interest cover", "8E8E96"),
)
CHART_ROWS = 16  # grid rows the drawn chart takes under its head
CHART_COLUMN_CM = 36.5 / 37.8  # a grid column's width in centimetres: (4.5 * 7 + 5) pixels
GRID_COLUMNS, HALF = 48, 24  # the Snapshot's fixed grid (CS-1): two halves of 24 equal columns
# The text a card shows as its head where it is not the block's name (CS-1, CS-R10).
HEADS = {
    "Header": "Company profile",
    STRENGTHS: "Credit summary",
    "Near-term events": "Catalysts and near-term events",
    BRIDGE: ADJUSTMENTS,
    "Transaction summary": "Transaction summary and new issues",
}
# The rows of the Header block drawn in the title band's sub-line (CS-1, mock), in that order.
BAND_ROWS = ("Pathway", "Run date", "Run kind", "Issuer ID")
BAND_SPANS = {"Pathway": 9, "Run date": 5, "Run kind": 9, "Issuer ID": 5}
BAND_LABEL = 3
# Blocks every Snapshot has in its place; one with no content shows its one gap line (CS-1).
REQUIRED_BLOCKS = (
    *("Header", "Shareholders", "Corporate ratings", fx.RECOMMENDATION, fx.KEY_FIGURES),
    *("Transaction summary", CAPITAL, "Business description", "Investment thesis", STRENGTHS),
    *("Historical performance", "Near-term events", BRIDGE, SCORECARD, FINANCIALS),
    BALANCE_CREDIT,
)
MISSING_BLOCK = "{head} is not available for this run."
CHART_GAP = (
    "Chart not drawn: fewer than two periods report both net leverage and interest cover."  # RD18
)
MIRRORED_BLOCKS = (FINANCIALS, BALANCE_CREDIT)
PROFILE_LABEL = 5  # grid columns of a profile line's label
RATING_LABEL, RATING_COLUMN = 3, "Rating and outlook"
TILE_POINTS = 24
PEER_NAME = "Name"
PEER_COLUMNS_DRAWN = (
    *(PEER_NAME, "FIGI", "Ratings", "Margin", "Mid", "1M change", "YTD change", "3Y DM"),
    *("Net leverage", "EBITDA margin", "Position vs issuer"),
)
PEER_INDEX_ROW = "Index"
INDEX_SLOTS = ("FIGI", "Mid", "1M change", "YTD change", "3Y DM")
NEW_ISSUE_COLUMNS = (
    *("Instrument", "Borrower", "FIGI", "Debt type", "Tranche size, m", "Maturity"),
    *("Use of proceeds", "Talk spread low (bps)", "Talk spread high (bps)"),
    *("Talk OID low", "Talk OID high", "Expected ratings", "Covenant score", "Commit date"),
)
TALK_GROUPS = {
    "Guidance": ("Talk spread low (bps)", "Talk spread high (bps)"),
    "OID": ("Talk OID low", "Talk OID high"),
}
CATALYST_COLUMNS = {
    "Near-term events": (("Date / window", "Event", "Credit relevance"), frozenset({"Status"})),
    "Monitoring triggers": (
        ("Trigger", "Threshold / Signal"),
        frozenset({"Why It Matters", "Credit Impact"}),
    ),
}
CAPITAL_COLUMNS = (
    *("Instrument", "Currency", "Coupon or Margin", "Spread (bps)", "Maturity", "Principal"),
    *("Structuring multiple", "Multiple", fx.PERCENT_EV, "FIGI", "Facility rating", "Bid", "Ask"),
    *("Proposed recommendation", "Status", "Confirm"),
)
CAPITAL_HIDDEN = frozenset({"Type", "Ranking", "Drawn"})
CAPITAL_FIXED = ("Finance leases", "Total debt", "Cash", "Equity (implied)", "Enterprise value")
CAPITAL_BOLD = ("Total debt", "Enterprise value")  # RD46: labels as bold as the totals they name
BOLD_LABEL = "label_bold"
CAPITAL_HEADS = {"Principal": "Outstanding", "Facility rating": "Facility ratings"}
BRIDGE_TAG = "Tag"  # a narrow column ahead of the step names
BRIDGE_COLUMNS = (BRIDGE_TAG, "Step", "Amount", "Reporting unit", "Classification")
BRIDGE_NOT_DRAWN = ("Adjusted EBITDA",)
THESIS_ROWS = 4  # the analyst writes the investment thesis here: four standard rows (RD26)

# A band is the stacks drawn side by side: each is (the stack's blocks, its width in grid columns).
# A stack is one block name, or a tuple of cards drawn one under the other; a card is a block name
# or a tuple of block names drawn as one card.
Card = str | tuple[str, ...]
Band = tuple[tuple[Card | tuple[Card, ...], int], ...]

# What may not appear on Snapshot, Inputs or Matrix (also in a cell comment): a module id, a file
# name (a token ending in a dot and a 2-7 letter extension) or a hash, in any case. The run id is
# checked beside.
_LEAKS = re.compile(
    r"CP-\w+|\w\.[A-Za-z]{2,7}\b|\b[0-9a-f]{64}\b"
    r"|https?://\S+|(?:/Users|/home|/private|/tmp|/var/folders)/[^\s'\"]+"
    r"|[A-Za-z]:\\[^\s'\"]+",
    re.IGNORECASE,
)


def _leaks(text: str, run_id: str) -> bool:
    return _LEAKS.search(text) is not None or (bool(run_id) and run_id in text)


@dataclass(frozen=True)
class _Layout:
    sheet: str
    width: int  # grid columns
    column_width: float
    title: str
    note: str
    bands: tuple[Band, ...]
    row_height: float = ROW_POINTS  # a row holding one line of text, in points


LAYOUTS = (
    _Layout(
        SNAPSHOT,
        GRID_COLUMNS,
        4.5,
        "Credit Snapshot",
        "Dotted cells are for the analyst. Every cell is listed on the Sources sheet.",
        (
            # CS-1, layout A-prime: Company profile beside Recommendation
            (((("Header", "Shareholders", "Corporate ratings"),), HALF), (fx.RECOMMENDATION, HALF)),
            ((fx.KEY_FIGURES, GRID_COLUMNS),),
            (((("Transaction summary", NEW_ISSUE),), GRID_COLUMNS),),
            ((CAPITAL, GRID_COLUMNS),),
            (
                (
                    (
                        "Business description",
                        "Investment thesis",
                        STRENGTHS,
                        "Historical performance",
                        ("Near-term events", "Monitoring triggers"),
                        BRIDGE,
                    ),
                    HALF,
                ),
                ((SCORECARD, FINANCIALS, BALANCE_CREDIT, CHART_BLOCK), HALF),
            ),
            ((((PEERS_RV, PEERS),), GRID_COLUMNS),),
        ),
        13.5,
    ),
    _Layout(
        MODEL,
        25,
        MODEL_PERIOD_WIDTH,
        "Credit Snapshot Model",
        "Figures and periods are copied from the run, as the template's rows.",
        (),
    ),
    _Layout(
        INPUTS,
        12,
        14.0,
        "Inputs",
        "Dotted cells are for the analyst. Values the app computed are shown for reference.",
        (
            (("Credit Score", 3), (fx.CREDIT_SCORE, 3), (CONFIRMATION, 3), (REFERENCE_UNIT, 3)),
            ((INSTRUMENTS, 12),),
            (("Market data withheld", 12),),
            (("Market identifiers", 12),),
            (("Quotes as entered", 12),),
            (("Reference medians", 12),),
            ((fx.EQUITY, 12),),
            (("Assessments", 12),),
            (("Operating model", 12),),
        ),
    ),
    _Layout(
        MATRIX,
        12,
        14.0,
        "Matrix",
        "Reference levels are shown as stored, in the unit of the column the file used.",
        (
            (("Reference status", 12),),
            (("Reference medians", 12),),
            (("Issuer weight", 4), ("Breached sector limits", 4), ("Limits not read", 4)),
            (("Rating limits", 12),),
            (("Price floors", 6),),
            ((RUBRIC, 12),),
            ((fx.REC_TABLE, 6), (fx.SCALES, 6)),
            ((fx.BANDS, 4), (fx.CS_RULES, 4), (fx.ELIG_TYPES, 4)),
            ((fx.PORTFOLIO, 4),),
            ((fx.ELIGIBLE, 6), (fx.MEDIAN_BP, 6)),
            ((fx.DIFFERENCE, 6), (fx.VALUATION, 6)),
            ((fx.BREACH, 6), (fx.RESULT, 6)),
        ),
    ),
)


# --- Looks ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Look:
    font: Any
    fill: Any
    border: Any


def _font(color: str = INK, *, bold: bool = False, italic: bool = False, size: int = 9) -> Any:
    return _styles.Font(name="Arial", size=size, bold=bold, italic=italic, color=color)


def _fill(color: str | None) -> Any:
    return _styles.PatternFill() if color is None else _styles.PatternFill("solid", color, color)


def _box(style: str, color: str) -> Any:
    side = _styles.Side(style=style, color=color)
    return _styles.Border(left=side, right=side, top=side, bottom=side)


def _rule(style: str, color: str) -> Any:
    """A border with only a bottom side."""
    return _styles.Border(bottom=_styles.Side(style=style, color=color))


def _analyst_box() -> Any:
    """Hairline on three sides and a dotted accent line below: no fill marks an analyst cell."""
    side = _styles.Side(style="thin", color=HAIRLINE)
    dotted = _styles.Side(style="dotted", color=BLUE)
    return _styles.Border(left=side, right=side, top=side, bottom=dotted)


_BOX, _GAP_BOX = _box("thin", HAIRLINE), _box("dashed", GAP_EDGE)
_ANALYST_BOX = _analyst_box()
_LOOKS = {
    "banner": _Look(_font(bold=True, size=14), _fill(None), _rule("medium", BLUE)),
    "banner_left": _Look(_font(bold=True, size=14), _fill(None), _rule("medium", BLUE)),
    "band_note": _Look(_font(QUIET, italic=True), _fill(None), _rule("medium", BLUE)),
    "tile_head": _Look(_font(QUIET, bold=True), _fill(None), _rule("thin", HAIRLINE)),
    "tile_value": _Look(_font(INK, bold=True, size=14), _fill(None), _BOX),
    "tile_gap": _Look(_font(GAP_INK, bold=True, size=14), _fill(None), _BOX),
    "tile_note": _Look(_font(QUIET, italic=True), _fill(None), _BOX),
    "strip_short": _Look(_font(QUIET), _fill(None), _rule("thin", HAIRLINE)),
    "note": _Look(_font(QUIET, italic=True), _fill(None), _styles.Border()),
    "title": _Look(_font(bold=True), _fill(None), _rule("thin", INK)),
    "header": _Look(_font(QUIET, bold=True), _fill(None), _rule("thin", HAIRLINE)),
    "blank": _Look(_font(), _fill(None), _rule("thin", HAIRLINE)),
    LABEL: _Look(_font(QUIET), _fill(None), _BOX),
    snap.COPIED: _Look(_font(), _fill(None), _BOX),
    snap.ENTERED: _Look(_font(), _fill(None), _BOX),
    snap.COMPUTED: _Look(_font(), _fill(None), _BOX),
    snap.GAP: _Look(_font(GAP_INK, italic=True), _fill(None), _GAP_BOX),
    QUIET_GAP: _Look(_font(GAP_INK), _fill(None), _BOX),  # RD22: a gap in a Snapshot or Model table
    UNIT: _Look(_font(QUIET), _fill(None), _BOX),  # RD24: a per-row unit cell
    PEER: _Look(_font(bold=True), _fill(BLUE_TINT), _BOX),  # RD31 V10: the issuer's instrument row
    BOLD_LABEL: _Look(_font(bold=True), _fill(None), _BOX),  # RD46: a fixed row's total label
    snap.ANALYST: _Look(_font(), _fill(None), _ANALYST_BOX),
    "market": _Look(_font(MARKET_INK), _fill(None), _ANALYST_BOX),
    "placeholder": _Look(_font(GAP_EDGE, italic=True), _fill(None), _ANALYST_BOX),
    FORMULA: _Look(_font(), _fill(None), _BOX),
    BASE_COMPUTED: _Look(_font(BLUE_DARK), _fill(None), _BOX),
    BASE_FORMULA: _Look(_font(BLUE_DARK, bold=True), _fill(None), _BOX),
    RULE: _Look(_font(), _fill(None), _BOX),
}
# The colour of a recommendation chip by the name it shows, strongest overweight first: blue for
# overweight, neutral for market weight, orange for underweight; none of them yellow.
# The columns a terminal fills (CS-R11): an analyst cell with the `market` look, left empty.
MARKET_COLUMNS = frozenset(
    {*("Facility rating", "Bid", "Ask", "Mid", "3Y DM", "1M move", "YTD move")}
    | {"1M change", "YTD change"}
)
CHIP_COLOURS = ("93C5FD", "DBEAFE", "F4F4F5", "FED7AA", "FDBA74")
_LEFT = _styles.Alignment(horizontal="left", vertical="top", wrap_text=True)
_RIGHT = _styles.Alignment(horizontal="right", vertical="top", wrap_text=True)
_CENTRE = _styles.Alignment(horizontal="center", vertical="center", wrap_text=True)
# RD44: a scorecard short label wraps in its cell, on a row high enough for its lines
_SHORT = _styles.Alignment(horizontal="center", vertical="top", wrap_text=True)
# a look whose alignment is its own, not the figure/text/centred rule
_ALIGNED = {
    "banner_left": _styles.Alignment(horizontal="left", vertical="center"),
    "band_note": _styles.Alignment(horizontal="right", vertical="center", wrap_text=True),
    "tile_head": _LEFT,
    "tile_value": _styles.Alignment(horizontal="right", vertical="center", wrap_text=True),
    UNIT: _styles.Alignment(horizontal="left", vertical="top", wrap_text=True),  # RD50(f)
    "tile_gap": _styles.Alignment(horizontal="right", vertical="center", wrap_text=True),  # RD35a
    "tile_note": _LEFT,
    "strip_short": _SHORT,
}


# --- What goes into a cell and onto Sources -------------------------------------------------------


@dataclass(frozen=True)
class _Put:
    """One cell: where it is listed on Sources (`block`, `row`, `column`, `kind`), what it shows
    (`text`), how it looks (`look`) and the gathered item it came from, if any."""

    block: str
    row: str
    column: str
    kind: str
    text: str
    look: str
    item: snap.SnapshotCell | None = None
    shown: str | None = None  # the cell's text when it differs from the text Sources lists
    source: str | None = None
    written: str | None = None
    suffix: str = ""


@dataclass(frozen=True)
class _Frame:
    top: int
    left: int
    width: int


_MONEY = "#,##0"


def _is_figure(cell: Any) -> bool:
    return isinstance(cell.value, int | float) and not isinstance(cell.value, bool)


_MIRROR = re.compile(r"=Model!\$?[A-Z]{1,3}\$?[0-9]+")


def _is_figure_cell(cell: Any) -> bool:
    """RD22's figure column: a number, a `=Model!` mirror, or a formula shown as a number."""
    if _is_figure(cell):
        return True
    value = cell.value
    if isinstance(value, str) and value.startswith("="):
        return _MIRROR.fullmatch(value) is not None or cell.number_format not in ("General", "@")
    return False


_GAP_MARKER = re.compile(
    r"^(Not supplied|Not applicable|Not calculable)|^(–|n\.a\.|Not scored)$|source dash",
    re.IGNORECASE,
)


def _is_marker(spec: _Put) -> bool:
    """RD40, RD50(i), RD51(a): a copied or delivery-computed cell whose handoff text is a gap
    marker (`Not supplied: ...`, `Not applicable`, `Not calculable`, a dash, `n.a.`, a level
    `Not scored`, RD44), in any letter case. It is drawn as a gap; its text stays in the comment
    and on Sources as copied."""
    return (
        spec.kind in (snap.COPIED, snap.COMPUTED)
        and spec.shown is None
        and bool(_GAP_MARKER.search(spec.text))
    )


# RD42: the columns a block defines as figures, by name, whether or not a run holds a number there
FIGURE_COLUMNS = {
    "Capital structure": frozenset(
        {"Principal", "Spread (bps)", fx.PERCENT_EV, "Structuring multiple", "Multiple"}
        | {"Bid", "Ask"}
    ),
    "Peers and relative value": frozenset(
        {"Margin", "Mid", "1M change", "YTD change", "3Y DM", "Net leverage", "EBITDA margin"}
    ),
}


def _set_horizontal(cell: Any, horizontal: str) -> None:
    """The cell's alignment with only its horizontal part changed."""
    a = cell.alignment
    cell.alignment = _styles.Alignment(
        horizontal=horizontal,
        vertical=a.vertical,
        wrap_text=a.wrap_text,
        indent=a.indent,
        shrink_to_fit=a.shrink_to_fit,
    )


# RD48a: the Snapshot columns whose figures show the thousands separator on top of the number rule
THOUSANDS_COLUMNS = frozenset({(CAPITAL, "Principal"), (BRIDGE, "Amount"), (BRIDGE, "Value")})
_BARE_NUMBER = re.compile(r"(?<![#,0-9.])0(\.0+)?")


def _thousands(number_format: str) -> str:
    """RD46, RD48a: the format with thousands grouping added to each section (`0.0` ->
    `#,##0.0`, `0.0;(0.0)` -> `#,##0.0;(#,##0.0)`); decimals and sign are unchanged."""
    return ";".join(
        _BARE_NUMBER.sub(lambda m: f"#,##{m.group(0)}", part, count=1)
        for part in number_format.split(";")
    )


def _group_mirror(cell: Any, target: Any, placed: tuple[str, _Put]) -> None:
    """RD48a: a Snapshot mirror in a thousands column shows its Model cell's format with the
    grouping added. A mirror of a Model gap (`General`) shares the Model's own figure format with
    that gap, so the two agree."""
    sheet, spec = placed
    if sheet != SNAPSHOT or (spec.block, spec.column) not in THOUSANDS_COLUMNS:
        return
    if cell.number_format == "General":
        target.number_format = _bracketed("#,##0.0")
    cell.number_format = _thousands(target.number_format)


# RD43: a figure a handoff wrote as text (`(40.0)`, `11.9%`, `3.73x`) and a multiple's row label
_TEXT_FIGURE = re.compile(r"\(?-?[0-9][0-9,]*(\.[0-9]+)?\)?(%|x|m|bn|k)?")
_RATIO_LABEL = re.compile(
    r"/ (adjusted )?EBITDA\)?$|/ cash interest\)?$|interest cover", re.IGNORECASE
)


def _text_figure(spec: _Put, sheet: str) -> bool:
    """RD43, RD50(b): a figure written as text (a unit suffix allowed) in an As reported row, or in
    a period column of any Model row, is a figure, so it is right-aligned."""
    if _TEXT_FIGURE.fullmatch(spec.text) is None:
        return False
    return spec.block == pm.AS_REPORTED or (
        sheet == MODEL and _model_period_key(spec.column) is not None
    )


def _bracketed(number_format: str) -> str:
    return f"{number_format};({number_format})"


def _lines(text: str, chars: float) -> int:
    """RD39a: the lines `text` takes at `chars` characters a line, wrapped on word boundaries (a
    word longer than a line breaks across lines; a line break starts a new line)."""
    limit = max(chars, 1.0)
    total = 0
    for paragraph in text.split("\n"):
        used, lines = 0, 1
        for word in paragraph.split():
            need = len(word) + (1 if used else 0)
            if used and used + need > limit:
                lines, used = lines + 1, 0
                need = len(word)
            while need > limit:
                lines, need = lines + 1, need - int(limit)
            used += need
        total += lines
    return total


def _decimals(number_format: str) -> int:
    """The decimals the first section of a number format shows."""
    return len(number_format.split(";")[0].partition(".")[2])


def _cell_value(spec: _Put, figure: snap.Figure | None) -> int | float | str | None:
    if figure is not None:
        return figure.value
    if spec.kind == snap.ANALYST:
        if spec.look == "placeholder":
            return tpl.placeholder(spec.block, spec.row, spec.column)
        return None
    if spec.kind == FORMULA:
        return None
    item = spec.item
    if (
        spec.kind == snap.COPIED
        and item is not None
        and item.number_format == "0.00%"
        and snap._PLAIN.fullmatch(spec.text) is not None
    ):
        # Excel cannot apply its percentage format to exact fractions held as text.
        with localcontext() as context:
            context.prec = len(spec.text)
            return f"{Decimal(spec.text.replace(',', '')).scaleb(2):f}%"
    return spec.text


def _drawn_text(spec: _Put) -> str:
    """The text a cell shows, for its estimated line count: a figure, a formula or an empty cell
    is no text; a gap shows its face (RD23), never its reason."""
    if spec.kind == FORMULA:
        return ""
    if spec.shown is not None:
        return spec.shown
    if _is_marker(spec):
        return fx.DASH  # RD40: the module's text is the comment; the face is a dash
    if spec.kind == snap.GAP:
        if _is_gap_line_spec(spec):
            return spec.text if spec.text == CHART_GAP else NOT_AVAILABLE
        return fx.DASH
    figure = snap.figure(spec.text) if spec.kind == RULE else None
    if spec.item is not None:
        figure = spec.item.figure
        if figure is None and spec.item.kind == snap.COMPUTED:
            figure = rounded_figure(spec.item.text)
    shown = _cell_value(spec, figure)
    return shown if isinstance(shown, str) else ""


def _block_spans(
    ws: Any, sources: Sequence[tuple[str, str, _Put]], names: Sequence[str]
) -> list[tuple[int, int]]:
    """The first and last row of each named Snapshot block, from the cells it drew (a merged
    cell counts to the bottom of its merge), top to bottom. A block that drew no cell (the
    chart's room) has no span and is not a place to break."""
    vertical = [m for m in ws.merged_cells.ranges if m.max_row > m.min_row]
    spans: dict[str, tuple[int, int]] = {}
    for sheet, address, spec in sources:
        if sheet == SNAPSHOT and spec.block in names:
            row, col = _utils.coordinate_to_tuple(address)
            bottom = max(
                (
                    m.max_row
                    for m in vertical
                    if m.min_row <= row <= m.max_row and m.min_col <= col <= m.max_col
                ),
                default=row,
            )
            top, low = spans.get(spec.block, (row, bottom))
            spans[spec.block] = (min(top, row), max(low, bottom))
    return sorted(set(spans.values()))


def _page_breaks(
    heights: Mapping[int, float], spans: Sequence[tuple[int, int]], page: float
) -> list[int]:
    """The rows a page should start at, by the rule of CS-R14 (RD32): a break goes before a
    full-width block only when that block itself would straddle two pages where it falls, so it
    is moved whole to the next page. The sheet is walked row by row as a printer pages it (a page
    ends when the next row does not fit); the title band repeats on every page after the first
    and takes room there. A block taller than a page cannot be helped and is left to the
    printer."""
    last = max(heights)
    title = sum(heights[r] for r in range(1, TITLE_ROWS + 1))
    starts: list[int] = []
    tops = {top: bottom for top, bottom in spans}
    used = 0.0
    for row in range(1, last + 1):
        floor = title if starts else 0.0
        if row in tops and used > floor:
            block = sum(heights[r] for r in range(row, tops[row] + 1))
            if used + block > page and block + title <= page:
                starts.append(row)
                used = title
                floor = title
        if used + heights[row] > page and used > floor:
            used = title
        used += heights[row]
    return starts


def _split_label(text: str, suffix: str) -> tuple[str, str]:
    """Separate a synthesized `suffix` from the row's base name when `text` ends with it."""
    if suffix and text.endswith(suffix):
        return text[: -len(suffix)], suffix
    return text, ""


def _clean_suffix(suffix: str, names: Mapping[str, str]) -> str:
    """Clean source references inside a synthesized `row_suffix` while preserving its outer
    framing (such as ` (USD)` or ` (second ... value)`). Empty when only references remain."""
    if not suffix:
        return ""
    if suffix.startswith(" (") and snap._balanced_brackets(suffix)[-1:] == [(1, len(suffix))]:
        inner = snap.label_text(suffix[2:-1], names)
        return f" ({inner})" if inner else ""
    cleaned = snap.label_text(suffix.lstrip(), names)
    return f"{' ' if suffix[0].isspace() else ''}{cleaned}" if cleaned else ""


def _with_copy_number(text: str, number: int, suffix: str = "") -> str:
    """Append ` ({number})` before `suffix` and before any closing Bloomberg code so `Book.drawn`
    still strips the closing code and keeps the copy number."""
    if suffix and text.endswith(suffix):
        return f"{_with_copy_number(text[: -len(suffix)], number)}{suffix}"
    found = dn._closing(text)
    if found is None:
        return f"{text} ({number})"
    base = found[0]
    return f"{base} ({number}){text[len(base) :]}"


def _is_proposal_status(spec: _Put) -> bool:
    return (
        spec.kind == FORMULA
        and spec.column == "Status"
        and spec.block in (fx.RECOMMENDATION, CAPITAL)
    )


class _Page:
    """One sheet being written: the cells, their heights, and the Sources rows they add."""

    def __init__(self, book: _Book, ws: Any, layout: _Layout) -> None:
        self.book, self.ws, self.layout = book, ws, layout
        self.headers: Counter[str] = Counter()
        self.widths: dict[int, float] = {}  # a column wider than the layout's, by number
        # RD26: from this row down (the Snapshot, below the KPI strip) every row keeps the standard
        # height and a cell that needs more lines is merged over more standard rows
        self.standard_from: int | None = None
        self.names = chips.module_names(book.snapshot.pathway)
        self.captions: dict[tuple[str, str], dict[str, str]] = {}  # (block, axis) -> shown names
        self.taken_captions: dict[tuple[str, str], set[str]] = {}  # (block, axis) -> drawn names
        self.rounded: list[tuple[Any, tuple[str, str]]] = []  # rounded cells, formatted by settle
        self.numbers: dict[tuple[str, str], list[Any]] = {}  # the other number cells, by block, row

    def put(self, row: int, col: int, span: int, spec: _Put, rows: int = 1) -> str:
        """Write `spec` at (row, col), merged over `span` grid columns and `rows` rows; return its
        address. A name is drawn without its closing code (D216); Sources lists `spec` as
        written."""
        item = spec.item
        figure, rounded = self._cell_figure(spec)
        value, face, reasons, marker = self._cell_drawn(spec, figure)
        first = self.ws.cell(row=row, column=col)
        self._paint(row, col, (span, rows), spec, isinstance(value, int | float))
        if marker:
            font = first.font
            first.font = _font(GAP_INK, bold=bool(font.bold), size=int(font.size))
        first.value = value
        if isinstance(value, str):
            first.data_type = "s"  # copied text is never a formula or an error value
        ruled = self._apply_number_format(first, spec, figure, rounded)
        if rounded and (item is None or item.number_format is None) and ruled is None:
            self.rounded.append((first, (spec.block, spec.row)))
        elif isinstance(value, int | float):
            self.numbers.setdefault((spec.block, spec.row), []).append(first)
        shown = spec.text if spec.shown is None else spec.shown
        shown = shown if face is None else face
        drawn = (
            ""
            if (rounded and spec.kind != FORMULA)
            else self._height_text(spec)
            if spec.kind == FORMULA
            else shown
        )
        self._height(row, drawn, col, span)
        self._trace(first, spec, reasons)
        return str(first.coordinate)

    def _height_text(self, spec: _Put) -> str:
        """The text a cell shows for row height, including a proposal review tag or a mirrored
        `Recommendation` weight warning."""
        if _is_proposal_status(spec):
            label = self.book.snapshot.proposal_label
            return "" if label == "proposed" else label
        if (
            spec.kind == FORMULA
            and (spec.block, spec.column) == (fx.RECOMMENDATION, "Weight (%)")
            and spec.item is not None
        ):
            block = self.book.plan.found.get((MATRIX, "Issuer weight"))
            if block is not None:
                for cell in block.cells:
                    if (
                        cell.row == spec.row
                        and cell.column == "Weight (%)"
                        and cell.kind == snap.COMPUTED
                        and cell.figure is None
                        and cell.text
                    ):
                        return cell.text
        return _drawn_text(spec)

    def _cell_figure(self, spec: _Put) -> tuple[snap.Figure | None, bool]:
        item = spec.item
        if spec.kind == RULE:
            return snap.figure(spec.text), False
        figure = item.figure if item is not None else None
        if figure is None and item is not None and item.kind == snap.COMPUTED:
            figure = rounded_figure(item.text)  # D144: a computed figure is a number
            return figure, figure is not None
        return figure, False

    def _cell_drawn(
        self, spec: _Put, figure: snap.Figure | None
    ) -> tuple[int | float | str | None, str | None, list[str], bool]:
        value = spec.shown if spec.shown is not None else _cell_value(spec, figure)
        marker = _is_marker(spec) and self.layout.sheet in (SNAPSHOT, MODEL)
        if spec.kind == snap.GAP and spec.shown is None and self.layout.sheet in (SNAPSHOT, MODEL):
            face, reasons = self._gap_face(spec)
            return face, face, reasons, marker
        if marker:
            # RD40: the module's own text goes to the comment; a level's reason is its basis (RD44)
            reasons = [] if spec.text == NOT_SCORED else [spec.text]
            return fx.DASH, fx.DASH, reasons, True
        if isinstance(value, str):
            value = self.book.drawn(spec, value)
        return value, None, [], False

    def _apply_number_format(
        self, first: Any, spec: _Put, figure: snap.Figure | None, rounded: bool
    ) -> str | None:
        if figure is None:
            return None
        item, sheet, fmt = spec.item, self.layout.sheet, figure.number_format
        bracketed = spec.block in (FINANCIALS, BRIDGE) or sheet == MODEL
        if not rounded:
            first.number_format = _bracketed(fmt) if bracketed else fmt
        if item is not None and item.number_format is not None:
            first.number_format = item.number_format
        if sheet == SNAPSHOT and (spec.block, spec.column) in THOUSANDS_COLUMNS:
            first.number_format = _thousands(first.number_format)
        ruled = (
            tpl.display_format(spec.block, spec.row)
            if spec.kind == snap.COMPUTED and sheet == MODEL
            else None
        )
        if ruled is not None:
            first.number_format = ruled  # RC40: a ratio's display only
        return ruled

    def _trace(self, first: Any, spec: _Put, reasons: Sequence[str]) -> None:
        """What a cell owes Sources: the text as written, the basis (also in the cell's comment,
        after any note the cell already has) and its row."""
        item = spec.item
        if item is not None and item.written is not None:
            self.book.add_written(item)
        notes = [
            r
            for r in reasons
            if not (_leaks(r, self.book.snapshot.run_id) or snap.contains_reference(r))
        ]
        if item is not None and item.basis:
            self.book.add_basis(item)
            if not (
                _leaks(item.basis, self.book.snapshot.run_id) or snap.contains_reference(item.basis)
            ):
                notes.insert(0, item.basis)
        if spec.kind == snap.ANALYST and (spec.block, spec.column) == RATING_CELL:
            notes.append(NOT_ENTERED)  # RD51(b), RD8: the analyst cell says why it is empty
        snapshot = self.book.snapshot
        if (
            snapshot.proposal_note
            and snapshot.proposal_label == "proposed · to review"
            and _is_proposal_status(spec)
        ):
            notes.append(snapshot.proposal_note)
        if notes:
            held = [] if first.comment is None else [first.comment.text]
            self._comment(first, "\n".join([*held, *notes]))
        self.book.add_source(self.layout.sheet, first.coordinate, spec)

    def lead_comment(self, row: int, col: int, text: str) -> None:
        """Put `text` first in the comment of the cell at (row, col), ahead of any note it has."""
        cell = self.ws.cell(row=row, column=col)
        self._comment(cell, text if cell.comment is None else f"{text}\n{cell.comment.text}")

    def also(self, row: int, col: int, spec: _Put) -> None:
        """A passage drawn inside the cell at (row, col) (RD30): it keeps its own Sources row, as
        written and basis, and draws nothing more."""
        self._trace(self.ws.cell(row=row, column=col), spec, [])

    def rows_for(self, row: int, placed: Iterable[tuple[int, int, _Put]]) -> int:
        """RD26: how many standard rows the cells of one row of a card need, each `(column, span,
        spec)`. The estimate: a line holds `width * CHARS_PER_UNIT` characters (the width of the
        merge in grid columns, as `_height` judges it); n lines need `n * LINE_POINTS + 3` points
        and a standard row has the layout's row_height. A figure, a gap's dash or a row above the
        standard rhythm needs one."""
        if self.standard_from is None or row < self.standard_from:
            return 1
        need = 1
        for col, span, spec in placed:
            text = self._height_text(spec)
            width = sum(
                self.widths.get(c, self.layout.column_width) for c in range(col, col + span)
            )
            lines = _lines(text, width * CHARS_PER_UNIT)
            if lines > 1:
                need = max(need, math.ceil((LINE_POINTS * lines + 3) / self.layout.row_height))
        return need

    def _gap_face(self, spec: _Put) -> tuple[str, list[str]]:
        """RD23: a gap on the Snapshot or the Model shows `–`, or `Not available for this run.`
        when it is a wholly absent block's one line (the chart's own line stays). Its reason, the
        text it was gathered with, is never lost: it is a `Reason` row on Sources (CS-R2) and
        the cell's comment. Returns the face text and the reasons for the comment."""
        item = spec.item
        if spec.row == GAP_LINE_ROW or spec.column in GAP_LINE_COLUMNS:
            return (spec.text if spec.text == CHART_GAP else NOT_AVAILABLE), []
        reasons = []
        if item is not None:
            for reason in (spec.text, item.written):
                if reason and reason != fx.DASH and reason not in reasons:
                    reasons.append(reason)
            if spec.text != fx.DASH and spec.text and item.written != spec.text:
                self.book.add_written(
                    replace(item, written=spec.text, line=None)
                )  # the app's own text
        return fx.DASH, reasons

    def listed(self, row: int, col: int, spec: _Put) -> None:
        """A Sources row for the cell at (row, col) that draws nothing: the text the handoff wrote
        about the cell's row (a unit, a basis, an instrument's terms)."""
        if spec.item is not None and spec.item.written is not None:
            self.book.add_written(spec.item)
        self.book.add_source(self.layout.sheet, self.ws.cell(row=row, column=col).coordinate, spec)

    def _clean_caption(self, axis: str, text: str, raw_suffix: str) -> tuple[str, str, str]:
        raw_base, used_suffix = _split_label(text, raw_suffix)
        clean_base = snap.label_text(raw_base, self.names)
        drawn_suffix = _clean_suffix(used_suffix, self.names)
        base = clean_base or f"Unnamed {axis}, name on Sources"
        return f"{base}{drawn_suffix}", raw_base, drawn_suffix

    def _drawn_label(
        self, caption: str, axis: str, provenance: tuple[str | None, str | None, str]
    ) -> str:
        source, written, suffix = provenance
        if axis == "row":
            return self.book.names.label(caption, source, written, suffix=suffix)
        return self.book.names.label(caption, source, written)

    def _block_captions(self, block: str, axis: str) -> tuple[dict[str, str], set[str]]:
        if (block, axis) not in self.captions:
            handoffs = self.book.snapshot.handoff_names
            meta: dict[str, tuple[str | None, str | None, str]] = {}
            found = self.book.plan.found.get((MODEL, block))
            table = self.book.model_tables.get(block)
            cells: Iterable[snap.SnapshotCell]
            if found is not None:
                cells = found.cells
            elif table is not None:
                cells = (c for _, row_cells in table.rows for c in row_cells.values())
            else:
                cells = ()
            for cell in cells:
                key = getattr(cell, axis)
                prev = meta.get(key)
                if axis == "row":
                    module = (
                        cell.module
                        if cell.module in handoffs
                        else (prev[0] if prev else cell.module)
                    )
                    base = _base_row(cell)
                    cell_written = (
                        cell.written
                        if cell.kind in (snap.COPIED, snap.COMPUTED)
                        and cell.module is not None
                        and cell.written is not None
                        and cell.text == base
                        else (prev[1] if prev else None)
                    )
                    meta[key] = (module, cell_written, cell.row_suffix or (prev[2] if prev else ""))
                else:
                    meta.setdefault(key, (None, None, ""))
            shown: dict[str, str] = {}
            taken: set[str] = set()
            for name, (source, cell_written, raw_suffix) in meta.items():
                clean, _, drawn_suffix = self._clean_caption(axis, name, raw_suffix)
                if clean == name:
                    shown[name] = name
                    taken.add(self._drawn_label(name, axis, (source, cell_written, drawn_suffix)))
            self.captions[block, axis] = shown
            self.taken_captions[block, axis] = taken
        return self.captions[block, axis], self.taken_captions[block, axis]

    def heading(
        self,
        block: str,
        axis: str,
        text: str,
        provenance: tuple[str | None, str | None, str] = (None, None, ""),
    ) -> str:
        """A row name or column heading (`axis`) as shown. Model's are module text the writer
        copies: drawn without source references, and no two drawn names of a block alike (a later
        one is numbered). The Sources row keeps the name as written."""
        if self.layout.sheet != MODEL:
            if not text:
                return text
            clean, _, _ = self._clean_caption(axis, text, provenance[2])
            return clean
        shown, taken = self._block_captions(block, axis)
        if text not in shown:
            base, raw_base, drawn_suffix = self._clean_caption(axis, text, provenance[2])
            raw_written = provenance[1] or (raw_base if base != text else None)
            drawn_prov = (provenance[0], raw_written, drawn_suffix)
            caption, number = base, 1
            drawn = self._drawn_label(caption, axis, drawn_prov)
            while drawn in taken:
                number += 1
                caption = _with_copy_number(base, number, drawn_suffix)
                drawn = self._drawn_label(caption, axis, drawn_prov)
            shown[text] = caption
            taken.add(drawn)
        return shown[text]

    def held(self, row: int, col: int, span: int, item: snap.SnapshotCell, rows: int = 1) -> None:
        """An empty cell a formula may name and the analyst leaves empty: no fill, no Sources
        row."""
        self.blank(row, col, span, LABEL, rows)
        first = self.ws.cell(row=row, column=col)
        self.book.places[self.layout.sheet, item.block, item.row, item.column] = first.coordinate

    def blank(self, row: int, col: int, span: int, look: str, rows: int = 1) -> None:
        """A styled cell with nothing in it and no Sources row (a header corner)."""
        self._paint(row, col, (span, rows), _Put("", "", "", LABEL, "", look), False)

    def _paint(self, row: int, col: int, size: tuple[int, int], spec: _Put, number: bool) -> None:
        """Style the `size` (columns, rows) cells from (row, col), then merge them when more than
        one."""
        span, rows = size
        self._style(row, col, size, spec, number)
        if span > 1 or rows > 1:
            self.ws.merge_cells(
                start_row=row, start_column=col, end_row=row + rows - 1, end_column=col + span - 1
            )

    def _style(self, row: int, col: int, size: tuple[int, int], spec: _Put, number: bool) -> None:
        span, rows = size
        if spec.look.startswith(MODEL_LOOK):
            look, align = _model_look(spec.look)
            if (
                align is _RIGHT
                and not number
                and spec.kind != snap.GAP
                and not _text_figure(spec, self.layout.sheet)
            ):
                align = _LEFT  # a text a handoff gave (a margin written `SONIA + 2.50%`)
        else:
            look = _LOOKS[spec.look]
            if spec.look == snap.GAP and self.layout.sheet in (SNAPSHOT, MODEL):
                look = _LOOKS[QUIET_GAP]  # RD22: the dashed box stays on Inputs and Matrix
            if spec.look in (snap.COMPUTED, FORMULA) and self.layout.sheet not in READER_SHEETS:
                look = _LOOKS[BASE_COMPUTED if spec.look == snap.COMPUTED else BASE_FORMULA]
            centred = ("header", "banner", FORMULA)
            align = _ALIGNED.get(spec.look) or (
                _RIGHT if number else _CENTRE if spec.look in centred else _LEFT
            )
        for down in range(rows):
            for offset in range(span):
                cell = self.ws.cell(row=row + down, column=col + offset)
                cell.font, cell.fill, cell.border, cell.alignment = (
                    look.font,
                    look.fill,
                    look.border,
                    align,
                )

    def settle(self) -> None:
        """Give each rounded cell the number format of its row (its block's row): the one with the
        most decimals among the row's other number cells, else General. A percentage keeps its own
        format."""
        for cell, row in self.rounded:
            formats = [
                c.number_format for c in self.numbers.get(row, []) if c.number_format != "General"
            ]
            cell.number_format = max(formats, key=_decimals, default="General")
        self.rounded.clear()

    def _height(self, row: int, text: str, col: int, span: int) -> None:
        if self.standard_from is not None and row >= self.standard_from:
            return  # RD26: the row keeps the standard height; its cell spans more rows instead
        width = sum(self.widths.get(c, self.layout.column_width) for c in range(col, col + span))
        chars = width * CHARS_PER_UNIT
        lines = _lines(text, chars)
        floor = self.layout.row_height
        need = floor if lines == 1 else min(LINE_POINTS * lines + 3, MAX_HEIGHT)
        current = self.ws.row_dimensions[row].height or floor
        self.ws.row_dimensions[row].height = max(current, need)

    def _comment(self, cell: Any, text: str) -> None:
        comment = _comments.Comment(text, "Credit Snapshot")
        comment.width = 320
        comment.height = min(60 + 14 * _lines(text, 48), 400)
        cell.comment = comment

    def height_for(self, row: int, points: float) -> None:
        current = self.ws.row_dimensions[row].height or self.layout.row_height
        self.ws.row_dimensions[row].height = max(current, points)

    def tint(self, row: int, col: int, span: int, color: str, rows: int = 1) -> None:
        """Fill `span` by `rows` cells from (row, col): the selected column's accent tint."""
        for down in range(rows):
            for offset in range(span):
                self.ws.cell(row=row + down, column=col + offset).fill = _fill(color)

    def restyle(self, row: int, col: int, span: int, style: str, rows: int = 1) -> None:
        """A template row's look over `span` cells: subtotals bold, ratios italic, memos grey."""
        for offset, down in itertools.product(range(span), range(rows)):
            cell = self.ws.cell(row=row + down, column=col + offset)
            font = cell.font
            ink = (
                font.color.rgb[-6:]
                if font.color is not None and isinstance(font.color.rgb, str)
                else INK
            )
            cell.font = _font(
                QUIET if style == "memo" else ink,
                bold=font.bold or style == "subtotal",
                italic=font.italic or style == "ratio",
                size=int(font.size),
            )


# --- Splitting width and rows ---------------------------------------------------------------------


def _spans(weights: Sequence[float], total: int) -> list[int]:
    """Whole grid columns for each weight: at least one each, the rest by weight (largest
    remainder). More weights than columns gives one each; callers chunk before that."""
    count = len(weights)
    if count >= total:
        return [1] * count
    spare, whole = total - count, sum(weights) or 1.0
    exact = [w / whole * spare for w in weights]
    spans = [1 + int(x) for x in exact]
    order = sorted(range(count), key=lambda i: exact[i] - int(exact[i]), reverse=True)
    for i in order[: total - sum(spans)]:
        spans[i] += 1
    return spans


def _weight(texts: Iterable[str], low: int = 4, high: int = CAP_WEIGHT) -> float:
    return float(min(max(max((len(t) for t in texts), default=0), low), high))


def _chunks(count: int, room: int) -> list[range]:
    room = max(room, 1)
    return [range(start, min(start + room, count)) for start in range(0, count, room)]


Aligned = tuple[str, list[snap.SnapshotCell | None]]  # the same, one slot per table column


@dataclass(frozen=True)
class _Table:
    columns: list[str]
    rows: list[Aligned]


def _main(columns: Iterable[str]) -> set[str]:
    return {c for c in columns if c not in TAIL_COLUMNS}


def _joins(have: list[str], columns: list[str]) -> bool:
    """A row joins the table above when its columns (units aside) lie within the table's or
    the table's lie within the row's; otherwise it starts a table with its own header."""
    a, b = _main(have), _main(columns)
    if not a and not b:
        return bool(columns) and set(have) == set(columns)  # rows that are only a unit
    return bool(a) and bool(b) and (a <= b or b <= a)


def _union(have: list[str], columns: list[str]) -> list[str]:
    extra = Counter(columns) - Counter(have)
    merged = list(have)
    for column in columns:
        if extra[column] > 0:
            merged.append(column)
            extra[column] -= 1
    return merged


def _ordered(columns: list[str]) -> list[str]:
    """A unit (and the currency beside it) is read after the figures it describes; a currency
    column in a table with no unit (an instrument's currency) stays where the table put it."""
    if "Unit" not in columns:
        return columns
    return sorted(columns, key=lambda c: c in TAIL_COLUMNS)  # stable


def _align(columns: list[str], cells: list[snap.SnapshotCell]) -> list[snap.SnapshotCell | None]:
    pool = list(cells)
    slots: list[snap.SnapshotCell | None] = []
    for column in columns:
        found = next((i for i, c in enumerate(pool) if c.column == column), None)
        slots.append(None if found is None else pool.pop(found))
    return slots


def _tables_of(rows: list[Row]) -> list[_Table]:
    """Consecutive rows that share their columns make one table; a row with a column the table
    lacks widens it (rows without that column leave it empty)."""
    grouped: list[tuple[list[str], list[Row]]] = []
    for row in rows:
        columns = [c.column for c in row[1]]
        if grouped and _joins(grouped[-1][0], columns):
            grouped[-1] = (_union(grouped[-1][0], columns), [*grouped[-1][1], row])
        else:
            grouped.append((columns, [row]))
    tables = []
    for columns, members in grouped:
        ordered = _ordered(columns)
        tables.append(_Table(ordered, [(n, _align(ordered, cells)) for n, cells in members]))
    return tables


def _names_itself(row: Aligned) -> bool:
    """The row's name is already its first cell (a table whose first column is the row name)."""
    label, cells = row
    first = cells[0] if cells else None
    if (
        first is not None
        and first.block in (fx.RV_LOANS, fx.RV_BONDS)
        and first.column == "Instrument"
    ):
        return (
            True  # the Instrument cell supplies the visible caption for each reference or own row
        )
    return (
        first is not None
        and label in (first.text, first.written)  # drawn text may differ from the raw label
        and first.kind != snap.ANALYST
    )


# --- Rendering a block ----------------------------------------------------------------------------


def _title(page: _Page, frame: _Frame, name: str) -> int:
    head = HEADS.get(name, name)
    drawn = None  # RD45: a mirrored block's head also names the unit the Model corner draws
    if name in MIRRORED_BLOCKS and page.book.model_unit is not None:
        drawn = f"{head} ({page.book.model_unit})"
    spec = _Put(name, "(title)", "Title", LABEL, head, "title", shown=drawn)
    page.put(frame.top, frame.left, frame.width, spec)
    return frame.top + 1


def _gap_line(page: _Page, frame: _Frame, cell: snap.SnapshotCell) -> int:
    spec = _as_put(cell)
    down = page.rows_for(frame.top, [(frame.left, frame.width, spec)])
    page.put(frame.top, frame.left, frame.width, spec, down)
    return frame.top + down


def _as_put(cell: snap.SnapshotCell) -> _Put:
    look = cell.kind
    if cell.kind == snap.ANALYST:
        if cell.column in MARKET_COLUMNS:
            look = "market"
        elif tpl.placeholder(cell.block, cell.row, cell.column) is not None:
            look = "placeholder"
    elif (
        cell.sheet == SNAPSHOT
        and (cell.block, cell.column) in UNIT_COLUMNS
        and cell.kind in (snap.COPIED, snap.COMPUTED, snap.ENTERED, FORMULA)
    ):
        look = UNIT
    elif _is_instrument_row(cell.block, cell.row) and cell.kind != snap.GAP:
        look = PEER
    return _Put(cell.block, cell.row, cell.column, cell.kind, cell.text, look, cell)


def _is_gap_line_spec(spec: _Put) -> bool:
    return spec.row == GAP_LINE_ROW or spec.column in GAP_LINE_COLUMNS


def _model_row_style(item: tpl.SnapshotRow) -> str:
    """A Snapshot row mirrors a Model row and takes that row's weight, slant and ink (RD21)."""
    for section in tpl.MODEL_SECTIONS:
        for row in section.rows:
            if (section.title, row.label) == (item.section, item.row):
                return row.style
    return item.style


def _is_instrument_row(block: str, row: str) -> bool:
    """A row of Peers and relative value that is the issuer's own instrument: neither the index
    row nor a named peer (RD31 V10)."""
    return block == PEERS_RV and row != PEER_INDEX_ROW and _PEER_ROW.fullmatch(row) is None


@dataclass(frozen=True)
class _Part:
    """One table of a block, or one slice of it when it has more columns than the card is wide:
    the columns (indexes into the table's) it shows and whether a row-name column leads it."""

    table: _Table
    indexes: range
    labelled: bool
    header: bool


def _header_name(page: _Page, block: str) -> str:
    page.headers[block] += 1
    count = page.headers[block]
    return "(header)" if count == 1 else f"(header {count})"


def _weighed(cell: snap.SnapshotCell) -> str:
    """The text a column's width is judged by. A Snapshot Financials cell is judged as the
    mirror it is, so a cell that stays copied text (a unit the Model does not hold) does not move
    the columns."""
    if cell.sheet == SNAPSHOT and cell.block in MIRRORED_BLOCKS and cell.kind != FORMULA:
        return f"{fx.HANDLE}000"
    return cell.text


def _part_weights(part: _Part) -> list[float]:
    rows = part.table.rows
    weights = [_weight((r[0] for r in rows), high=14)] if part.labelled else []
    for i in part.indexes:
        texts = [_weighed(c) for _, cells in rows if (c := cells[i]) is not None]
        weights.append(_weight([*texts, part.table.columns[i]]))
    return weights


def _part_header(page: _Page, frame: _Frame, part: _Part, spans: list[int]) -> int:
    block = _block_of(part)
    name = _header_name(page, block)
    col, offset = frame.left, 0
    heads = []
    for i, span in zip(part.indexes, spans[1 if part.labelled else 0 :], strict=True):
        column = part.table.columns[i]
        heads.append((col + (spans[0] if part.labelled else 0), span, column))
        col += span
    puts = [(c, s, _Put(block, name, h, LABEL, h, "header")) for c, s, h in heads]
    down = page.rows_for(frame.top, puts)  # RD39: the standard rows the header text needs
    col = frame.left
    if part.labelled:
        page.blank(frame.top, col, spans[0], "blank", down)
        col, offset = col + spans[0], 1
    for i, span in zip(part.indexes, spans[offset:], strict=True):
        column = part.table.columns[i]
        if (block, column) == (fx.KEY_FIGURES, "Liquidity"):
            caption = _liquidity_caption(page, frame.top, span)
        else:
            caption = _debt_caption(page, block, column)
        page.put(frame.top, col, span, _Put(block, name, column, LABEL, caption, "header"), down)
        col += span
    return down


def _liquidity_caption(page: _Page, row: int, span: int) -> str:
    """The Liquidity tile heading, with the mirrored row's written unit (D258, RD11). The tile
    is narrow, so `row` is made tall enough for the heading wrapped at whole words."""
    unit = page.book.plan.cash_unit
    caption = "Liquidity" if unit is None else f"Liquidity ({unit})"
    chars = int(span * page.layout.column_width * CHARS_PER_UNIT)
    page.height_for(row, LINE_POINTS * len(textwrap.wrap(caption, max(chars, 1))) + 3)
    return caption


def _block_of(part: _Part) -> str:
    return next(c.block for _, cells in part.table.rows for c in cells if c is not None)


def _row_suffix(label: str, present: Sequence[snap.SnapshotCell]) -> str:
    for cell in present:
        if cell.row_suffix and label.endswith(cell.row_suffix):
            return cell.row_suffix
    if present:
        first = present[0]
        if label.startswith(first.row) and len(label) > len(first.row):
            extra = label[len(first.row) :]
            if first.row_suffix and first.row.endswith(first.row_suffix):
                return f"{first.row_suffix}{extra}"
            return extra
    return ""


def _row_provenance(
    page: _Page,
    label: str,
    cells: Sequence[snap.SnapshotCell | None],
    fallback: Sequence[snap.SnapshotCell] = (),
) -> tuple[str | None, str | None, str]:
    present = [cell for cell in cells if cell is not None]
    handoffs = page.book.snapshot.handoff_names
    pool = [*present, *fallback]
    source = next(
        (cell.module for cell in pool if cell.module in handoffs),
        next((cell.module for cell in pool if cell.module is not None), None),
    )
    suffix = _row_suffix(label, present) or (_row_suffix(label, fallback) if fallback else "")
    base = label[: -len(suffix)] if suffix and label.endswith(suffix) else label
    written = next(
        (
            cell.written
            for cell in present
            if cell.kind in (snap.COPIED, snap.COMPUTED)
            and cell.module is not None
            and cell.written is not None
            and cell.text == base
        ),
        None,
    )
    return source, written, suffix


def _part_label(
    page: _Page, block: str, label: str, cells: Sequence[snap.SnapshotCell | None] = ()
) -> _Put:
    """The row-name cell of a labelled part."""
    provenance = _row_provenance(page, label, cells)
    source, written, raw_suffix = provenance
    caption = (
        EQUITY_CAPTIONS.get(label, label)
        if block == fx.EQUITY
        else fx.RULE_CAPTIONS.get((block, label)) or page.heading(block, "row", label, provenance)
    )
    caption = page.book.labels.get((block, label), caption)  # a mirrored row's RC2b unit
    base, used_suffix = _split_label(label, raw_suffix)
    drawn_suffix = _clean_suffix(used_suffix, page.names)
    if written is None and caption != label:
        written = base
    own = PEER if _is_instrument_row(block, label) else LABEL
    return _Put(
        block,
        label,
        "Row label",
        LABEL,
        caption,
        own,
        source=source,
        written=written,
        suffix=drawn_suffix,
    )


def _part_row(
    page: _Page,
    frame: _Frame,
    part: _Part,
    spans: list[int],
    at: tuple[int, str, list[snap.SnapshotCell | None]],
) -> int:
    """One row of a part, standing on as many standard rows as its text needs (RD26); the next
    free row."""
    row, label, cells = at
    block = _block_of(part)
    mirrored = page.layout.sheet == SNAPSHOT and block in MIRRORED_BLOCKS
    offset = 1 if part.labelled else 0
    label_spec = _part_label(page, block, label, cells)
    placed: list[tuple[int, int, _Put]] = [(frame.left, spans[0], label_spec)] if offset else []
    col = frame.left + (spans[0] if offset else 0)
    for i, span in zip(part.indexes, spans[offset:], strict=True):
        if (cell := cells[i]) is not None and cell.kind != snap.BLANK:
            placed.append((col, span, _as_put(cell)))
        col += span
    down = page.rows_for(row, placed)
    if any(c.kind == snap.ANALYST and c.block == "Investment thesis" for c in cells if c):
        down = max(down, THESIS_ROWS)
    col = frame.left
    if offset:
        page.put(row, col, spans[0], label_spec, down)
        col += spans[0]
    for i, span in zip(part.indexes, spans[offset:], strict=True):
        cell = cells[i]
        if cell is None:
            page.blank(row, col, span, LABEL, down)
        elif cell.kind == snap.BLANK:
            page.held(row, col, span, cell, down)
        else:
            page.put(row, col, span, _as_put(cell), down)
        if mirrored and part.table.columns[i].startswith("LTM"):
            page.tint(row, col, span, BLUE_TINT, down)
        col += span
    if mirrored and (style := page.book.styles.get((block, label))) is not None:
        page.restyle(row, frame.left, frame.width, style, down)
    return row + down


def _part(page: _Page, frame: _Frame, part: _Part, spans: list[int] | None = None) -> int:
    if spans is None:
        spans = _spans(_part_weights(part), frame.width)
    row = frame.top
    mirrored = page.layout.sheet == SNAPSHOT and _block_of(part) in MIRRORED_BLOCKS
    if part.header:
        down = _part_header(page, frame, part, spans)
        if mirrored:
            _tint_selected(page, frame, part, spans, (row, down))
        row += down
    for label, cells in part.table.rows:
        row = _part_row(page, frame, part, spans, (row, label, cells))
    return row


def _tint_selected(
    page: _Page, frame: _Frame, part: _Part, spans: list[int], at: tuple[int, int]
) -> None:
    """The LTM column's header carries the accent tint, like its figures (Styling)."""
    col = frame.left + (spans[0] if part.labelled else 0)
    for i, span in zip(part.indexes, spans[1 if part.labelled else 0 :], strict=True):
        if part.table.columns[i].startswith("LTM"):
            page.tint(at[0], col, span, BLUE_TINT, at[1])
        col += span


def _tables(page: _Page, frame: _Frame, cells: Sequence[snap.SnapshotCell]) -> int:
    rows = _by_row(cells)
    row = frame.top
    for table in _tables_of(rows):
        width = len(table.columns)
        labelled = not all(_names_itself(r) for r in table.rows)
        header = not (width == 1 and table.columns[0] in NO_HEADER)
        for number, indexes in enumerate(_chunks(width, frame.width - (1 if labelled else 0))):
            part = _Part(table, indexes, labelled or number > 0, header)
            row = _part(page, replace(frame, top=row), part)
    return row


def _even_spans(words: Sequence[int], total: int) -> list[int]:
    """RD48(2): `total` columns shared out as evenly as whole columns allow (widths differ by at
    most one); the wider ones go to the longest words."""
    base, extra = divmod(total, len(words))
    wide = set(sorted(range(len(words)), key=lambda i: -words[i])[:extra])
    return [base + (i in wide) for i in range(len(words))]


def _strip(page: _Page, frame: _Frame, cells: Sequence[snap.SnapshotCell]) -> int:
    """The heat strip (CS-R10, RD25, RD44, RD48): one merged cell per factor, the cells tiling the
    frame's whole width, its level, the 3-colour scale on the levels and the fixed short label
    under each. A label that wraps stands on two merged standard rows (RD39), never one taller
    row. The full factor name is not drawn: it leads the level's comment, ahead of the row's
    basis."""
    row = frame.top
    for chunk in _chunks(len(cells), frame.width):
        shorts = [tpl.SCORECARD_SHORT_LABELS.get(cells[i].row, cells[i].row) for i in chunk]
        spans = _even_spans([max(len(w) for w in t.split()) for t in shorts], frame.width)
        starts = list(itertools.accumulate(spans, initial=frame.left))
        down = page.rows_for(
            row, [(starts[n], spans[n], _as_put(cells[i])) for n, i in enumerate(chunk)]
        )  # RD39: the level row stands on the rows its text needs
        wraps = any(
            _lines(
                short,
                sum(page.widths.get(c, page.layout.column_width) for c in range(at, at + span))
                * CHARS_PER_UNIT,
            )
            > 1
            for short, at, span in zip(shorts, starts, spans, strict=False)
        )
        under = 2 if wraps else 1
        for position, i in enumerate(chunk):
            cell = cells[i]
            col, span = starts[position], spans[position]
            page.put(row, col, span, _as_put(cell), down)
            page.lead_comment(row, col, cell.row)
            label = _Put(
                cell.block,
                cell.row,
                "Short label",
                LABEL,
                shorts[position],
                "strip_short",
                source=cell.module,
                suffix=cell.row_suffix,
            )
            page.put(row + down, col, span, label, under)
        first, end = (_utils.get_column_letter(n) for n in (frame.left, starts[-1] - 1))
        page.ws.conditional_formatting.add(f"{first}{row}:{end}{row + down - 1}", _heat())
        row += down + under + 1
    return row


def _heat() -> Any:
    low, mid, high = HEAT
    return _rules.ColorScaleRule(
        start_type="num",
        start_value=1,
        start_color=low,
        mid_type="num",
        mid_value=3,
        mid_color=mid,
        end_type="num",
        end_value=5,
        end_color=high,
    )


def _sides(rows: list[Row]) -> tuple[list[Row], list[Row]] | None:
    """Strength rows and weakness rows, or None when the block is not that shape."""
    strengths = [r for r in rows if r[0].startswith(GLYPHS[0][0])]
    weaknesses = [r for r in rows if r[0].startswith(GLYPHS[1][0])]
    if not rows or len(strengths) + len(weaknesses) != len(rows):
        return None
    if any(len(cells) != 2 for _, cells in rows):
        return None  # a merged or partial row is not the two-cell shape `_side` draws
    return strengths, weaknesses


def _facing(page: _Page, frame: _Frame, sides: tuple[list[Row], list[Row]]) -> int:
    """Strengths on the left, weaknesses on the right, a glyph column leading each side."""
    half = frame.width // 2
    frames = (
        replace(frame, width=half),
        replace(frame, left=frame.left + half, width=frame.width - half),
    )
    top, end = frame.top, frame.top + 1
    for (stem, glyph, heading), side, own in zip(GLYPHS, sides, frames, strict=True):
        page.put(
            top,
            own.left,
            own.width,
            _Put(STRENGTHS, f"({stem} heading)", "Heading", LABEL, heading, "header"),
        )
        end = max(end, _side(page, replace(own, top=top + 1), side, glyph))
    return end


def _side(page: _Page, frame: _Frame, rows: list[Row], glyph: str) -> int:
    spans = _spans([1, 3], frame.width - 1)
    row = frame.top
    for label, cells in rows:
        col, placed = frame.left + 1, []
        for cell, span in zip(cells, spans, strict=True):
            placed.append((col, span, _as_put(cell)))
            col += span
        down = page.rows_for(row, placed)
        page.put(row, frame.left, 1, _Put(STRENGTHS, label, "Glyph", LABEL, glyph, LABEL), down)
        for col, span, spec in placed:
            page.put(row, col, span, spec, down)
        row += down
    return row


def _body(page: _Page, inner: _Frame, block: snap.Block) -> int:
    """A card's content under its title: the gap line, the heat strip, the facing strengths and
    weaknesses or the block's tables; the next free row."""
    cells = block.cells
    if _is_gap_line(cells):
        return _gap_line(page, inner, cells[0])
    if block.name == SCORECARD:
        return _strip(page, inner, cells)
    rows = _by_row(cells)
    sides = _sides(rows) if block.name == STRENGTHS else None
    if sides is not None:
        return _facing(page, inner, sides)
    return _tables(page, inner, cells)


def _render(page: _Page, frame: _Frame, block: snap.Block) -> int:
    """Draw one card (its title, then its table or special form); return the next free row."""
    top = _title(page, frame, block.name)
    return _body(page, replace(frame, top=top), block)


# --- The Snapshot's special cards (CS-1, CS-R10) --------------------------------------------------


@dataclass(frozen=True)
class _GridRow:
    """One row of a `_grid`: its name on Sources, its cells by column, the caption of a `Row
    label` cell where no cell of the first column names the row, whether a `Row label` Sources row
    is also kept for the first cell, and the cells kept on Sources only."""

    name: str
    cells: Mapping[str, snap.SnapshotCell]
    caption: str | None = None
    tagged: bool = False
    kept: Sequence[snap.SnapshotCell] = ()


def _merged(
    cells: Iterable[snap.SnapshotCell],
) -> tuple[dict[str, dict[str, snap.SnapshotCell]], list[snap.SnapshotCell]]:
    """The cells by row name then column, in the order met; a second cell for one place is kept
    aside (never dropped) for Sources."""
    rows: dict[str, dict[str, snap.SnapshotCell]] = {}
    spare: list[snap.SnapshotCell] = []
    for cell in cells:
        held = rows.setdefault(cell.row, {})
        if cell.column in held:
            spare.append(cell)
        else:
            held[cell.column] = cell
    return rows, spare


def _kept(page: _Page, row: int, col: int, cell: snap.SnapshotCell) -> None:
    """A cell the Snapshot does not draw stays on Sources as context (CS-R10, CS-R15)."""
    spec = _Put(cell.block, cell.row, cell.column, CONTEXT, cell.text, "label", cell)
    page.listed(row, col, spec)


def _columns(
    wanted: Sequence[str], rows: Iterable[Mapping[str, snap.SnapshotCell]], skip: Iterable[str] = ()
) -> list[str]:
    """`wanted` that some row holds, then any other column the rows hold, in the order met."""
    present = list(dict.fromkeys(c for row in rows for c in row))
    hidden = set(skip)
    return [
        *(c for c in wanted if c in present),
        *(c for c in present if c not in wanted and c not in hidden),
    ]


class _Spec(NamedTuple):
    """A grid's block, its drawn columns, the header texts it rewrites and the column pairs one
    merged header covers."""

    block: str
    columns: Sequence[str]
    heads: Mapping[str, str] = {}
    groups: Mapping[str, tuple[str, str]] = {}


def _label_look(block: str, name: str) -> str:
    """The look of a grid row's name cell: the issuer's instrument tinted (RD31), a fixed total
    bold (RD46), any other quiet."""
    if _is_instrument_row(block, name):
        return PEER
    return BOLD_LABEL if block == CAPITAL and name in CAPITAL_BOLD else LABEL


def _grid_spans(table: _Spec, rows: Sequence[_GridRow], width: int) -> list[int]:
    """Each column's width in grid columns: by the length of its text; a grouped column is one."""
    columns, grouped = table.columns, {c for pair in table.groups.values() for c in pair}
    weights = []
    for i, column in enumerate(columns):
        texts = [] if column in grouped else [table.heads.get(column, column)]
        for r in rows:
            found = r.cells.get(column)
            if found is not None:
                texts.append(_weighed(found))
            elif i == 0 and r.caption is not None:
                texts.append(r.caption)
        weights.append(_weight(texts))
    free = [i for i, c in enumerate(columns) if c not in grouped]
    shares = iter(_spans([weights[i] for i in free], width - (len(columns) - len(free))))
    return [1 if c in grouped else next(shares) for c in columns]


def _grid_header(page: _Page, frame: _Frame, table: _Spec, spans: Sequence[int]) -> int:
    """The header row, standing on the standard rows its text needs (RD39); a merged header
    covers its two grouped columns. The rows it stands on."""
    columns, groups = table.columns, table.groups
    second = {pair[1] for pair in groups.values()}
    name = _header_name(page, table.block)
    col = frame.left
    heads: list[tuple[int, int, _Put]] = []
    for column, span in zip(columns, spans, strict=True):
        group = next((g for g, pair in groups.items() if pair[0] == column), None)
        if group is not None:
            wide = span + spans[columns.index(groups[group][1])]
            heads.append((col, wide, _Put(table.block, name, group, LABEL, group, "header")))
        elif column not in second:
            head = table.heads.get(column, column)
            heads.append((col, span, _Put(table.block, name, column, LABEL, head, "header")))
        col += span
    down = page.rows_for(frame.top, heads)
    for at, span, spec in heads:
        page.put(frame.top, at, span, spec, down)
    return down


def _note_neighbours(
    page: _Page,
    cell: tuple[str, str, snap.SnapshotCell],
    box: tuple[int, int, int, int],
    drawn: tuple[str, str],
) -> None:
    """RD46, RD50(e): a cell right of a figure column is noted for an indent when it is left-
    aligned (`_align_tables`); a gap on the issuer's Peers row keeps the row's tint."""
    block, name, item = cell
    row, col, span, down = box
    at, before = drawn
    if before in FIGURE_COLUMNS.get(block, ()):
        page.book.after_figure.append((page.layout.sheet, at))
    if item.kind == snap.GAP and _is_instrument_row(block, name):
        page.tint(row, col, span, BLUE_TINT, down)


def _grid_label_put(page: _Page, block: str, item: _GridRow) -> _Put:
    own = _label_look(block, item.name)
    present = [c for c in item.cells.values() if c is not None]
    source, written, raw_suffix = _row_provenance(page, item.name, present)
    if _is_instrument_row(block, item.name):
        cap = page.book.plan.found.get((SNAPSHOT, CAPITAL))
        if cap is not None:
            source = source or next(
                (c.module for c in cap.cells if c.row == item.name and c.module), None
            )
            raw_suffix = raw_suffix or next(
                (c.row_suffix for c in cap.cells if c.row == item.name and c.row_suffix),
                "",
            )
    raw = item.caption or item.name
    caption = page.heading(block, "row", raw, (source, written, raw_suffix))
    base, used_suffix = _split_label(item.name, raw_suffix)
    drawn_suffix = _clean_suffix(used_suffix, page.names)
    if written is None and caption != item.name:
        written = base
    return _Put(
        block,
        item.name,
        "Row label",
        LABEL,
        caption,
        own,
        source=source,
        written=written,
        suffix=drawn_suffix,
    )


def _grid(page: _Page, frame: _Frame, table: _Spec, rows: Sequence[_GridRow]) -> int:
    """A header row, then each row's cells in the table's columns (a column a row lacks is empty),
    spread over the frame's width by the length of their text. The next free row."""
    block, columns = table.block, table.columns
    spans = _grid_spans(table, rows, frame.width)
    row = frame.top + _grid_header(page, frame, table, spans)
    for item in rows:
        # each column's start, its cell and what it writes (its caption, its cell, or nothing)
        slots: list[tuple[int, int, snap.SnapshotCell | None, _Put | None]] = []
        col = frame.left
        for i, (column, span) in enumerate(zip(columns, spans, strict=True)):
            cell, put = item.cells.get(column), None
            if cell is None and i == 0 and item.caption is not None:
                put = _grid_label_put(page, block, item)
            elif cell is not None and cell.kind != snap.BLANK:
                put = _as_put(cell)
            slots.append((col, span, cell, put))
            col += span
        # RD26: the standard rows this row stands on
        down = page.rows_for(row, [(c, s, p) for c, s, _, p in slots if p is not None])
        for i, (col, span, cell, put) in enumerate(slots):
            if put is not None:
                at = page.put(row, col, span, put, down)
                if cell is not None:
                    _note_neighbours(
                        page,
                        (block, item.name, cell),
                        (row, col, span, down),
                        (at, columns[i - 1] if i else ""),
                    )
                    if i == 0 and item.tagged:
                        page.listed(
                            row, col, _Put(block, item.name, "Row label", LABEL, item.name, LABEL)
                        )
            elif cell is None:
                units = i == 0 and any((c.block, c.column) in UNIT_COLUMNS for c in item.kept)
                look = (
                    PEER if _is_instrument_row(block, item.name) else LABEL
                )  # RD46: no gap in the tint
                page.blank(row, col, span, UNIT if units else look, down)  # RD24: unit is listed
            else:
                page.held(row, col, span, cell, down)
        for cell in item.kept:
            _kept(page, row, frame.left, cell)
        row += down
    return row


def _title_band(page: _Page, found: Mapping[tuple[str, str], snap.Block]) -> None:
    """Rows 1 and 2 (CS-1, CS-3): the firm's logo, the issuer name left-aligned beside it, the
    sheet's note at the right, then the sub-line of the Header block's pathway, run date, run kind
    and issuer id."""
    layout, book = page.layout, page.book
    page.ws.add_image(_logo_image(_logo_bytes(), "A1"))
    page.blank(1, 1, LOGO_COLUMNS, "banner_left")
    text = f"{book.snapshot.issuer}: {layout.title}"
    title = _Put("Page", "(title)", "Title", LABEL, text, "banner_left")
    page.put(1, LOGO_COLUMNS + 1, TITLE_COLUMNS, title)
    note = _Put("Page", "(note)", "Note", LABEL, layout.note, "band_note")
    left = LOGO_COLUMNS + TITLE_COLUMNS + 1
    page.put(1, left, layout.width - left + 1, note)
    page.height_for(1, 26)
    header = found.get((SNAPSHOT, HEADER_BLOCK))
    rows, _ = _merged(header.cells if header is not None else ())
    col = 1
    for name in BAND_ROWS:
        cells = rows.get(name)
        if not cells:
            continue
        page.put(2, col, BAND_LABEL, _Put(HEADER_BLOCK, name, "Row label", LABEL, name, LABEL))
        for cell in cells.values():
            page.put(2, col + BAND_LABEL, BAND_SPANS[name], _as_put(cell))
        col += BAND_LABEL + BAND_SPANS[name]


def _field(
    page: _Page, frame: _Frame, row: int, key: tuple[str, str], cells: Sequence[snap.SnapshotCell]
) -> None:
    """A profile line: the row's label, then its value cells across the rest of the card."""
    block, name = key
    label = _Put(block, name, "Row label", LABEL, name, LABEL)
    page.put(row, frame.left, PROFILE_LABEL, label)
    values = [c for c in cells if c.kind != snap.BLANK]
    spans = _spans([1.0] * len(values), frame.width - PROFILE_LABEL)
    col = frame.left + PROFILE_LABEL
    for cell, span in zip(values, spans, strict=True):
        page.put(row, col, span, _as_put(cell))
        col += span


def _missing_row(page: _Page, frame: _Frame, row: int, cell: snap.SnapshotCell, home: str) -> int:
    """RD41: a row missing inside a present block (the shareholders in the company profile) is
    that row's label and a gap `–`, its reason in the comment and on Sources; no gap line without
    a head. `home` is the block the label is drawn in. The next free row."""
    named = replace(cell, row=cell.block, column="Value")
    _field(page, frame, row, (home, cell.block), [named])
    return row + 1


def _profile(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """Company profile (CS-R10): company, sector, country, the shareholders in one cell of lines,
    the three agencies' ratings in one row, then the issuer FIGI; the rest of the Header block's
    rows (the title band holds its sub-line) follow."""
    by_name = {b.name: b for b in blocks}
    row = _title(page, frame, HEADER_BLOCK)
    header, _ = _merged(by_name[HEADER_BLOCK].cells) if HEADER_BLOCK in by_name else ({}, [])
    drawn = {*BAND_ROWS, "Issuer FIGI"}
    for name in ("Company", "Sector", "Country"):
        if name in header:
            _field(page, frame, row, (HEADER_BLOCK, name), list(header[name].values()))
            row += 1
    for name in ("Shareholders", "Corporate ratings"):
        block = by_name.get(name)
        if block is None:
            continue
        inner = replace(frame, top=row)
        if _is_gap_line(block.cells):
            row = _missing_row(page, inner, row, block.cells[0], HEADER_BLOCK)
        elif name == "Shareholders":
            for label, cells in _by_row(block.cells):
                _field(page, frame, row, (name, label), cells)
                row += 1
        else:
            row = _ratings(page, inner, block)
    rest = [n for n in header if n not in {*drawn, "Company", "Sector", "Country"}]
    for name in ("Issuer FIGI", *rest):
        if name in header:
            _field(page, frame, row, (HEADER_BLOCK, name), list(header[name].values()))
            row += 1
    return row


def _ratings(page: _Page, frame: _Frame, block: snap.Block) -> int:
    """The agencies side by side in one row, each its label then its rating and outlook; a cell
    the card does not draw (the as-of date) stays on Sources."""
    rows = _by_row(block.cells)
    spans = _spans([1.0] * len(rows), frame.width)
    col = frame.left
    for (name, cells), span in zip(rows, spans, strict=True):
        label = _Put(block.name, name, "Row label", LABEL, name, LABEL)
        page.put(frame.top, col, RATING_LABEL, label)
        shown = [c for c in cells if c.column == RATING_COLUMN]
        for cell in shown:
            page.put(frame.top, col + RATING_LABEL, span - RATING_LABEL, _as_put(cell))
        for cell in cells:
            if cell.column != RATING_COLUMN:
                _kept(page, frame.top, col + RATING_LABEL, cell)
        col += span
    return frame.top + 1


def _tiles(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """The KPI strip (CS-1, CS-10): one tile per column of the Value row, its name over its figure
    and, where it has one, its second line. Every row below it keeps the standard height (RD26)."""
    end = _tiles_drawn(page, frame, blocks)
    page.standard_from = end
    return end


def _tiles_drawn(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    block = blocks[0]
    rows = dict(_by_row(block.cells))
    values = rows.get("Value")
    if not values or any(
        c.row == "Reading" and c.column not in {v.column for v in values} for c in block.cells
    ):
        return _tables(page, frame, block.cells)
    reading = {c.column: c for c in rows.get("Reading", [])}
    spans = _spans([1.0] * len(values), frame.width)
    name = _header_name(page, block.name)
    col, top = frame.left, frame.top
    for cell, span in zip(values, spans, strict=True):
        head = _liquidity_caption(page, top, span) if cell.column == "Liquidity" else cell.column
        page.put(top, col, span, _Put(block.name, name, cell.column, LABEL, head, "tile_head"))
        look = "tile_gap" if cell.kind == snap.GAP else "tile_value"
        page.put(top + 1, col, span, replace(_as_put(cell), look=look))
        line = reading.get(cell.column)
        if line is None:
            page.blank(top + 2, col, span, "tile_note")
        else:
            page.put(top + 2, col, span, replace(_as_put(line), look="tile_note"))
        col += span
    page.height_for(top + 1, TILE_POINTS)
    return top + 3


def _transaction(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """Transaction summary and new issues (CS-1): one head, the transactions, then the deal terms
    entered at run start (when there are any)."""
    row = _render(page, frame, blocks[0])
    for block in blocks[1:]:
        row = _new_issue(page, replace(frame, top=row), block)
    return row


def _new_issue(page: _Page, frame: _Frame, block: snap.Block) -> int:
    """The deal terms, one row each: the talk range of a spread and of an OID are two adjacent
    cells under one merged head (CS-R10)."""
    if _is_gap_line(block.cells):
        return _gap_line(page, frame, block.cells[0])
    rows, spare = _merged(block.cells)
    columns = _columns(NEW_ISSUE_COLUMNS, rows.values())
    grid = [
        _GridRow(name, cells, name, kept=spare if k == 0 else ())
        for k, (name, cells) in enumerate(rows.items())
    ]
    return _grid(page, frame, _Spec(block.name, columns, groups=TALK_GROUPS), grid)


def _catalysts(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """Catalysts and near-term events (CS-R10): the events (date or window, event, credit
    relevance), then the monitoring triggers (trigger, threshold or signal), each under its own
    header; the columns the sheet does not draw stay on Sources."""
    events = blocks[0]
    row = _title(page, frame, events.name)
    for block in blocks:
        inner = replace(frame, top=row)
        if _is_gap_line(block.cells):
            row = _gap_line(page, inner, block.cells[0])
            continue
        wanted, hidden = CATALYST_COLUMNS[block.name]
        rows, spare = _merged(block.cells)
        columns = _columns(
            wanted, [{c: v for c, v in r.items() if c not in hidden} for r in rows.values()]
        )
        grid = [
            _GridRow(
                name,
                {c: v for c, v in cells.items() if c not in hidden},
                name,
                kept=[v for c, v in cells.items() if c in hidden],
            )
            for name, cells in rows.items()
        ]
        row = _grid(page, inner, _Spec(block.name, columns), grid) if columns else row
        for cell in spare:
            _kept(page, row - 1, frame.left, cell)
    return row


def _capital(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """Capital structure (CS-R10): one row per instrument in the handoff's order, then the fixed
    rows; the principal is headed `Outstanding`. The columns the sheet does not draw (type,
    ranking, drawn amount) stay on Sources."""
    block = blocks[0]
    row = _title(page, frame, block.name)
    inner = replace(frame, top=row)
    if _is_gap_line(block.cells):
        return _gap_line(page, inner, block.cells[0])
    rows, spare = _merged(block.cells)
    instruments = [n for n, c in rows.items() if "Instrument" in c]
    fixed = [n for n in CAPITAL_FIXED if n in rows and n not in instruments]
    other = [n for n in rows if n not in instruments and n not in fixed]
    drawn = {n: {c: v for c, v in rows[n].items() if c not in CAPITAL_HIDDEN} for n in rows}
    columns = _columns(CAPITAL_COLUMNS, drawn.values(), CAPITAL_HIDDEN)
    grid = [
        _GridRow(
            n,
            drawn[n],
            None if n in instruments else n,
            kept=[v for c, v in rows[n].items() if c in CAPITAL_HIDDEN],
        )
        for n in (*instruments, *other, *fixed)
    ]
    heads = {
        c: f"{CAPITAL_HEADS.get(c, c)} ({u})"
        if (u := page.book.debt_units.get((block.name, c)))
        else CAPITAL_HEADS[c]
        for c in columns
        if c in CAPITAL_HEADS or (block.name, c) in page.book.debt_units
    }
    end = _grid(page, inner, _Spec(block.name, columns, heads), grid)
    for cell in spare:
        _kept(page, end - 1, frame.left, cell)
    return end


def _bridge(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """EBITDA adjustments (CS-7, CS-R10): reported EBITDA, each add-back, Structuring EBITDA, the
    unrealised deduction and Adj. EBITDA, each as a label, its amount, unit and classification;
    the issuer's own closing step stays on Sources (it equals Structuring EBITDA)."""
    block = blocks[0]
    row = _title(page, frame, block.name)
    inner = replace(frame, top=row)
    if _is_gap_line(block.cells):
        return _gap_line(page, inner, block.cells[0])
    rows, spare = _merged(block.cells)
    grid = []
    for name, cells in rows.items():
        if name in BRIDGE_NOT_DRAWN:
            grid.append(_GridRow(name, {}, None, kept=list(cells.values())))
            continue
        placed = {c: v for c, v in cells.items() if c not in ("Value", "Amount")}
        amount = cells.get("Amount") or cells.get("Value")
        if amount is not None:
            placed["Amount"] = amount
        label = snap.SnapshotCell(SNAPSHOT, block.name, name, "Row label", LABEL, "")
        if "Step" in placed:  # the copied step names the row; the tag cell holds its row label
            placed[BRIDGE_TAG] = label
        else:
            placed["Step"] = replace(label, text=name)
        grid.append(_GridRow(name, placed, None))
    kept = [g for g in grid if g.name in BRIDGE_NOT_DRAWN]
    drawn = [g for g in grid if g.name not in BRIDGE_NOT_DRAWN]
    columns = _columns(BRIDGE_COLUMNS, [g.cells for g in drawn])
    end = _grid(page, inner, _Spec(block.name, columns, {BRIDGE_TAG: ""}), drawn)
    units = [
        (p.row, a)
        for sheet, a, p in page.book.sources
        if sheet == SNAPSHOT and (p.block, p.column) == (block.name, "Reporting unit")
    ]
    for item in kept:
        # the unit the handoff wrote is listed at the Reporting unit cell of its own row; a row
        # the sheet does not draw (the issuer's closing step) takes the last drawn row's
        own = [a for r, a in units if r == item.name] or [a for _, a in units[-1:]]
        for cell in item.kept:
            at = _utils.coordinate_to_tuple(own[0]) if own else (end - 1, frame.left)
            row, col = at if (cell.block, cell.column) in UNIT_COLUMNS else (end - 1, frame.left)
            _kept(page, row, col, cell)
    for cell in spare:
        _kept(page, end - 1, frame.left, cell)
    return end


def _peers(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """Peers and relative value (CS-R10): the reference index row, the issuer's instruments, then
    each named peer, whose name is the Peers block's own cell; a peer list that could not be read
    is its gap line under the table."""
    table = blocks[0]
    peers = next((b for b in blocks[1:] if b.name == PEERS), None)
    row = _title(page, frame, table.name)
    inner = replace(frame, top=row)
    rows, spare = _merged(table.cells)
    named, _ = _merged(peers.cells if peers is not None else ())
    grid = []
    for name, cells in rows.items():
        issuer = named.get(name, {}).get(fx.PEER_ISSUER)
        placed = dict(cells) if issuer is None else {PEER_NAME: issuer, **cells}
        grid.append(_GridRow(name, placed, name if issuer is None else None))
    end = _grid(page, inner, _Spec(table.name, PEER_COLUMNS_DRAWN), grid)
    for cell in peers.cells if peers is not None else ():
        if cell.column == fx.PEER_ISSUER:
            continue
        if (cell.row, cell.column) == (GAP_LINE_ROW, GAP_LINE_COLUMN):
            # RD41: the peer list is a wholly absent block: its own head, then its one line
            end = _title(page, replace(frame, top=end), cell.block)
            end = _gap_line(page, replace(frame, top=end), cell)
        else:
            _kept(page, end - 1, frame.left, cell)
    for cell in spare:
        _kept(page, end - 1, frame.left, cell)
    return end


def _chart(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """The chart's block (CS-R12): its head, then room for the chart, which `_Book` draws once
    the Model sheet is written; the block's one gap line instead when no chart is drawn."""
    block = blocks[0]
    if block.cells:
        return _render(page, frame, block)
    top = _title(page, frame, block.name)
    page.book.chart_frame = _Frame(top, frame.left, frame.width)
    return top + CHART_ROWS


def _history(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """Historical performance (RD30): one merged cell holding the module-written passages exactly,
    the bottom lines first, then the key findings, one passage to a line and no row heads. Each
    passage keeps its own Sources row at the cell. A block that is a gap line, or holds a cell
    that is not copied or analyst text, is drawn as an ordinary card."""
    block = blocks[0]
    rows = _by_row(block.cells)
    plain = all(
        len(cells) == 1 and cells[0].kind in (snap.COPIED, snap.ANALYST) for _, cells in rows
    )
    if _is_gap_line(block.cells) or not plain or not rows:
        return _render(page, frame, block)
    ordered = sorted(
        rows, key=lambda r: r[0].startswith("Key findings")
    )  # stable: bottom lines first
    cells = [cells[0] for _, cells in ordered]
    top = _title(page, frame, block.name)
    specs = [_as_put(c) for c in cells]
    joined = "\n".join(spec.text for spec in specs if spec.text)
    shown = replace(specs[0], shown=joined) if joined else specs[0]
    down = page.rows_for(top, [(frame.left, frame.width, shown)])
    page.put(top, frame.left, frame.width, shown, down)
    for spec in specs[1:]:
        page.also(top, frame.left, spec)
    return top + down


_CARDS = {
    CHART_BLOCK: _chart,
    "Historical performance": _history,
    HEADER_BLOCK: _profile,
    fx.KEY_FIGURES: _tiles,
    "Transaction summary": _transaction,
    CAPITAL: _capital,
    BRIDGE: _bridge,
    "Near-term events": _catalysts,
    PEERS_RV: _peers,
}


def _card(page: _Page, frame: _Frame, blocks: Sequence[snap.Block]) -> int:
    """Draw the blocks of one card; the next free row. Only the Snapshot has special cards."""
    draw = _CARDS.get(blocks[0].name) if page.layout.sheet == SNAPSHOT else None
    if draw is not None:
        return draw(page, frame, blocks)
    row = frame.top
    for block in blocks:
        row = _render(page, replace(frame, top=row), block)
    return row


# --- The blocks the writer adds -------------------------------------------------------------------


def _gap_block(name: str, text: str) -> snap.Block:
    """A block that is one gap line, in its place."""
    cell = snap.SnapshotCell(SNAPSHOT, name, GAP_LINE_ROW, GAP_LINE_COLUMN, snap.GAP, text)
    return snap.Block(SNAPSHOT, name, (cell,))


def _peers_block(found: Mapping[tuple[str, str], snap.Block]) -> snap.Block:
    """The one Peers and relative value table (CS-R10): the reference index row, a row for each
    of the issuer's instruments, then the peer rows `gather` made. Every slot is the analyst's or a
    terminal's, except the FIGI, ratings and margin of an instrument the RV book's exact join has
    (RD19: copied and traced to the worksheet)."""
    capital = found.get((SNAPSHOT, CAPITAL))
    names = []
    if capital is not None:
        names = list(dict.fromkeys(c.row for c in capital.cells if c.column == "Instrument"))
    slots = ("FIGI", "Ratings", "Margin", "Mid", "1M change", "YTD change", "3Y DM")
    own = (*slots, "Net leverage", "EBITDA margin", "Position vs issuer")  # RD50(e)
    peers = found.get((SNAPSHOT, PEERS_RV))
    held = {(c.row, c.column): c for c in peers.cells if c.row in names} if peers else {}
    cells = (
        *(_analyst(SNAPSHOT, PEERS_RV, PEER_INDEX_ROW, c) for c in INDEX_SLOTS),
        *(
            held.get((name, c)) or _analyst(SNAPSHOT, PEERS_RV, name, c)
            for name in names
            for c in own
        ),
        *(c for c in (peers.cells if peers else ()) if c.row not in names),
    )
    return snap.Block(SNAPSHOT, PEERS_RV, cells)


def _arranged(
    found: dict[tuple[str, str], snap.Block], chart: bool
) -> dict[tuple[str, str], snap.Block]:
    """The Snapshot's blocks as layout A-prime holds them (CS-1, CS-R10, CS-R15): the old relative
    value blocks gone, the Recommendation's analyst name and date, the one Peers table, the chart's
    block, and a gap line in the place of any block every Snapshot has that the run lacks."""
    found = dict(found)
    for name in (fx.RV_LOANS, fx.RV_BONDS):
        found.pop((SNAPSHOT, name), None)
    rec = found.get((SNAPSHOT, fx.RECOMMENDATION))
    if rec is not None:
        analyst = tuple(
            _analyst(SNAPSHOT, fx.RECOMMENDATION, "Analyst", c) for c in ("Name", "Date")
        )
        found[SNAPSHOT, fx.RECOMMENDATION] = replace(rec, cells=rec.cells + analyst)
    found[SNAPSHOT, PEERS_RV] = _peers_block(found)
    # a drawn chart's block holds no cell: `_chart` leaves its room and `_Book` draws the chart
    found[SNAPSHOT, CHART_BLOCK] = (
        snap.Block(SNAPSHOT, CHART_BLOCK, ()) if chart else _gap_block(CHART_BLOCK, CHART_GAP)
    )
    for name in REQUIRED_BLOCKS:
        if (SNAPSHOT, name) not in found:
            found[SNAPSHOT, name] = _gap_block(
                name, MISSING_BLOCK.format(head=HEADS.get(name, name))
            )
    return found


# T4.18 columns that hold money, and how a figure in one starts when it is not money.
_DEBT_MONEY = {
    *("carryingvalue", "principal", "drawn", "drawnamount", "outstanding", "commitment"),
    *("reportingcurrencyamount", "annualamortisation", "annualamortization"),
}
_NOT_MONEY = re.compile(
    r"\s*[(+-]?[\d.,]+(?:\s*[-–]\s*[\d.,]+)?\)?\s*"
    r"(?:%|bps?\b|basis[\s-]+points?\b|percentage[\s-]+points?\b|pct\b|per ?cent\b)",
    re.IGNORECASE,
)


def _debt_units(
    snapshot: snap.Snapshot,
    found_blocks: Mapping[tuple[str, str], snap.Block],
    axis: _ModelAxis,
) -> dict[tuple[str, str], str]:
    """The debt money headings' written unit (`<unit>`), by `(block, raw_column)`.
    Capital structure takes it only from the handoff the run pinned."""
    raw = snapshot.model_handoffs.get("CP-1")
    if raw is None:
        return {}
    doc = snap._doc("CP-1", raw)
    rows = _debt_rows(doc)
    if rows is None:
        return {}
    declared = fx.debt_heading_unit(doc)
    units: dict[tuple[str, str], str] = {}
    if declared is not None and doc.sha256 == snapshot.handoff_sha256.get("CP-1"):
        capital = found_blocks.get((SNAPSHOT, fx.CAPITAL))
        cells = capital.cells if capital is not None else ()
        # Capital structure holds one balance date: its columns are never headed by period.
        found = _debt_column_units(cells, replace(rows, periods=None), declared)
        units = {(fx.CAPITAL, c): found[c] for c in ("Principal", "Drawn") if c in found}
    block = found_blocks.get((MODEL, DEBT_FACILITIES))
    if block is not None:
        found = _debt_column_units(block.cells, rows, declared, axis)
        units.update({(DEBT_FACILITIES, column): unit for column, unit in found.items()})
    return units


@dataclass(frozen=True)
class _DebtRows:
    """What T4.18 and its handoff write about the currency and unit of each debt row."""

    section: str  # T4.18 section name, distinguishing its cells from T4.14 date cells
    currency: dict[int | None, str]  # the `Currency` cell by T4.18 line
    periods: dict[int | None, tuple[str, str | None]] | None  # (label, T4.14 unit) by T4.18 line
    reporting: str  # the statements' currency code, empty when CP-1 states no single one
    noted: bool  # T4.18 carries prose of its own


def _debt_rows(doc: snap._Doc) -> _DebtRows | None:
    """`periods` is None for an undated table; None altogether when T4.18 cannot be read."""
    try:
        table = doc.register("T4.18")
    except (snap._Absent, ValueError):
        return None
    indexes = {_clean_label(header): index for index, header in enumerate(table.headers)}
    periods: dict[int | None, tuple[str, str | None]] | None = None
    if "periodid" in indexes:
        registered = _period_register(doc)
        periods = {
            row.line: (period.label, period.unit)
            for row in table.rows
            if (period := registered.get(_period_field(row, indexes, "periodid"))) is not None
        }
    return _DebtRows(
        table.section,
        {row.line: _period_field(row, indexes, "currency") for row in table.rows},
        periods,
        cp1_currency("\n".join(doc.lines)),
        fx.debt_noted(doc),
    )


def _debt_cell_money(
    cell: snap.SnapshotCell, rows: _DebtRows, declared: str | None
) -> tuple[bool, str, str | None]:
    """Whether `cell` is a debt money figure, its cleaned column term, and its candidate unit."""
    if rows.periods is None:
        term = _clean_label(cell.column)
        return term in _DEBT_MONEY, term, declared
    entry = rows.periods.get(cell.line) if cell.section == rows.section else None
    if entry is None:
        return False, "", None
    label, registered = entry
    if cell.column == label:
        term, money = "", True
    elif cell.column.startswith(f"{label} / "):
        term = _clean_label(cell.column[len(label) + 3 :])
        money = term in _DEBT_MONEY
    else:
        return False, "", None
    return money, term, _period_debt_unit(declared, registered, rows.noted)


def _debt_column_units(
    cells: Sequence[snap.SnapshotCell],
    rows: _DebtRows,
    declared: str | None,
    axis: _ModelAxis | None = None,
) -> dict[str, str]:
    """The unit of each debt money column among `cells`: a column gets one only when every figure
    in it is written in that unit. A dated table's columns take each row's own period, and Model
    columns are checked after `_dated_model_aliases` maps them to their rendered heading."""
    found: dict[str, set[str | None]] = {}
    for cell in cells:
        if cell.kind not in (snap.COPIED, snap.COMPUTED) or cell.module is None:
            continue
        money, term, unit = _debt_cell_money(cell, rows, declared)
        if not money:
            continue
        if unit is not None and (
            _NOT_MONEY.match(_strip_emphasis(cell.text))
            or not _in_row_currency(unit, rows, cell.line, term, declared is not None)
        ):
            unit = None
        display = axis.label(cell.column) if axis is not None else cell.column
        found.setdefault(display, set()).add(unit)
    return {
        column: unit
        for column, units in found.items()
        if len(units) == 1 and (unit := next(iter(units))) is not None
    }


def _period_debt_unit(declared: str | None, registered: str | None, noted: bool) -> str | None:
    """The T4.18 declaration, else the T4.14 period's currency and unit. None when the two write
    different money units, or T4.18 writes prose that declares none the parser reads."""
    period = snap._money_unit_parts(registered) if registered else None
    if declared is not None:
        return declared if period is None or snap._money_unit_parts(declared) == period else None
    return None if noted or period is None else registered


_CURRENCY_EXACT_NAMES = {
    "us dollar": "USD",
    "us dollars": "USD",
    "u.s. dollar": "USD",
    "u.s. dollars": "USD",
    "united states dollar": "USD",
    "united states dollars": "USD",
    "british pound": "GBP",
    "british pounds": "GBP",
    "pound sterling": "GBP",
    "pounds sterling": "GBP",
    "uk pound": "GBP",
    "uk pounds": "GBP",
    "euro": "EUR",
    "euros": "EUR",
}
_CURRENCY_EXACT_SYMBOLS = {"us$": "USD", "€": "EUR", "£": "GBP"}
_CURRENCY_WITH_QUALIFIER = re.compile(
    r"([A-Z]{3})\s+(?:"
    r"(?i:reporting\s+(?:currency|equivalent))"
    r"|(?i:\((?:millions?|m|mn|mm|billions?|bn|thousands?|k|units?)\))"
    r"|(?i:millions?|m|mn|mm|billions?|bn|thousands?|k|units?)"
    r")"
)


def _strip_emphasis(text: str) -> str:
    return re.sub(r"[*_`]", "", text).strip()


def _exact_row_currency(cell: str) -> str | None:
    """The single ISO 4217 currency code an explicit Currency cell names, else None."""
    cleaned = re.sub(r"\s+", " ", _strip_emphasis(cell))
    if not cleaned:
        return None
    if cleaned in ISO_4217:
        return cleaned
    if (matched := _CURRENCY_WITH_QUALIFIER.fullmatch(cleaned)) and matched[1] in ISO_4217:
        return matched[1]
    normalized = cleaned.casefold()
    if normalized in _CURRENCY_EXACT_SYMBOLS:
        return _CURRENCY_EXACT_SYMBOLS[normalized]
    return _CURRENCY_EXACT_NAMES.get(normalized)


def _in_row_currency(
    unit: str, rows: _DebtRows, line: int | None, term: str, declared: bool
) -> bool:
    """Whether the figure of T4.18 row `line` in column `term` is in `unit`'s currency. The
    reporting-currency amount is in the statements' currency; any other amount is in its row's own,
    which a declaration (`declared`) covers when the row leaves Currency blank, and a period unit
    does not."""
    parts = snap._money_unit_parts(unit)
    if parts is None:
        return False
    if term == "reportingcurrencyamount":
        return rows.reporting == parts[0]
    raw = rows.currency.get(line, "")
    if not raw.strip():
        return declared
    return _exact_row_currency(raw) == parts[0]


def _debt_caption(page: _Page, block: str, column: str) -> str:
    """The heading for `column`: stripped of source references and with its debt money unit."""
    shown = page.heading(block, "column", column)
    unit = page.book.debt_units.get((block, column))
    if unit is None:
        return shown
    candidate = f"{shown} ({unit})"
    if page.layout.sheet == MODEL:
        _, taken = page._block_captions(block, "column")
        number = 1
        while candidate in taken:
            number += 1
            candidate = f"{_with_copy_number(shown, number)} ({unit})"
        taken.add(candidate)
    return candidate


def _model_layout(layout: _Layout, axis: _ModelAxis) -> _Layout:
    """The Model's grid: the label column, then one column per period."""
    return replace(layout, width=max(layout.width, 1 + len(axis.periods)))


def _cards(stack: Card | tuple[Card, ...]) -> list[tuple[str, ...]]:
    """A stack as its cards, each a tuple of block names."""
    items = (stack,) if isinstance(stack, str) else stack
    return [(item,) if isinstance(item, str) else item for item in items]


def _bands(
    layout: _Layout, found: dict[tuple[str, str], snap.Block]
) -> list[list[tuple[list[list[snap.Block]], int]]]:
    """The bands of a sheet, each the stacks drawn side by side as (its cards, its width): absent
    blocks dropped, the stacks of a band widened to fill it, and any block no band names placed
    alone at the end (nothing gathered is left off the page)."""
    bands: list[list[tuple[list[list[snap.Block]], int]]] = []
    placed: set[str] = set()
    for band in layout.bands:
        stacks = []
        for stack, span in band:
            cards = [
                [found[layout.sheet, name] for name in names if (layout.sheet, name) in found]
                for names in _cards(stack)
            ]
            cards = [card for card in cards if card]
            if cards:
                stacks.append((cards, span))
        if not stacks:
            continue
        widths = _spans([span for _, span in stacks], layout.width)
        bands.append([(cards, w) for (cards, _), w in zip(stacks, widths, strict=True)])
        placed.update(block.name for cards, _ in stacks for card in cards for block in card)
    for (sheet, name), block in found.items():
        if sheet == layout.sheet and name not in placed:
            bands.append([([[block]], layout.width)])
    return bands


# --- The Model sheet from the template (C4) -------------------------------------------------------

MODEL_LOOK = "model|"  # a look key of the Model grid: model|<row style>|<cell kind>|<tint>
MODEL_GROUPS = {
    0: "Quarterly",
    1: "YTD",
    2: "Historic",
    3: "LTM",
    4: "PF",
    5: "Base",
    6: "Downside",
    7: "Forecast",
}
MODEL_TINTS = {4: "F4F4F5", 5: "F5F8FF", 6: "F5F8FF", 7: "F5F8FF"}
PERIOD_NOT_STATED = "Period not stated"  # the column a record with no period label is kept in
CONTEXT = "context"  # the Sources kind of the text a handoff wrote about a row (RC34)
CREDIT_METRICS_BASE = "on Adj. EBITDA; quarterly, YTD and prior YTD on trailing four quarters"
MODEL_LEGEND = (
    "Light blue columns are forecasts and grey is pro forma. A dash means no figure; its reason "
    "is on the Sources sheet."
)
_FIRST_PERIOD_COLUMN = 2
_GROUP_ROW_NUMBER, _PERIOD_ROW_NUMBER = 2, 3


@cache
def _model_look(key: str) -> tuple[_Look, Any]:
    """The look and alignment of a Model grid cell from its key `model|style|kind|tint`. Memo rows
    are grey, subtotals bold, ratios italic; a gap is in the gap ink; a forecast or pro forma
    column carries its tint."""
    _, style, kind, tint = key.split("|")
    colour = GAP_INK if kind == snap.GAP else QUIET if style == "memo" else INK
    fill = _fill(None if tint == "-" else tint)
    if kind == "group":
        return _Look(_font(BLUE, bold=True), fill, _rule("thin", BLUE)), _CENTRE
    font = _font(colour, bold=style == "subtotal", italic=style == "ratio" and kind != snap.GAP)
    look = _Look(font, fill, _rule("thin", HAIRLINE))
    if style == "line":
        return look, _LEFT
    if kind == LABEL:
        indent = 1 if style in ("indent", "ratio") else 0
        return look, _styles.Alignment(
            horizontal="left", vertical="top", indent=indent, wrap_text=True
        )  # RD50(f), RD51(d): a long label wraps within its own row, sized by `_height`
    return look, _RIGHT


def _model_key(style: str, kind: str, tint: str | None) -> str:
    return f"{MODEL_LOOK}{style}|{kind}|{tint or '-'}"


def _group_spans(axis: _ModelAxis) -> list[tuple[int, str, int, int]]:
    """The period groups in column order: (group number, head, first column, columns); a group
    with no column is not listed."""
    spans: list[tuple[int, str, int, int]] = []
    for offset, group in enumerate(_period_groups(axis).values()):
        if spans and spans[-1][0] == group:
            last = spans[-1]
            spans[-1] = (group, last[1], last[2], last[3] + 1)
        else:
            spans.append((group, MODEL_GROUPS[group], _FIRST_PERIOD_COLUMN + offset, 1))
    return spans


_GROUPS = {
    2: fx.FISCAL,
    1: fx.YTD,
    3: fx.LTM,
    4: fx.PF,
}  # `MODEL_GROUPS` numbers the Snapshot shows
_YEAR = re.compile(r"[0-9]{4}")


def _earlier_year(label: str) -> str:
    """The same period a year before: every year in the label one less (`9M 2025 / 2025-09-30`)."""
    return _YEAR.sub(lambda found: str(int(found.group()) - 1), label)


def _selection(axis: _ModelAxis) -> tuple[fx.Period, ...]:
    """CS-R9: the Model's latest three fiscal years, the prior year's YTD and the latest YTD, the
    LTM and the PF column, in that order; a column the Model lacks is not drawn."""
    groups = _period_groups(axis)
    shown = _compact_labels(axis.periods)
    in_group = {n: [p for p in axis.periods if groups[p] == n] for n in _GROUPS}
    ytd = in_group[1][-1:]
    prior = [p for p in in_group[1][:-1] if ytd and p == _earlier_year(ytd[0])]
    chosen = (
        (2, in_group[2][-3:]),
        (1, prior + ytd),
        (3, in_group[3][-1:]),
        (4, in_group[4][-1:]),
    )
    return tuple(fx.Period(shown[p], p, _GROUPS[n]) for n, found in chosen for p in found)


def _chart_periods(model: _ModelSheet) -> tuple[str, ...]:
    """The columns the chart plots (CS-R12): fiscal years oldest first, then LTM, then PF (never
    a part-year column), where the Model holds a figure for both Net leverage and Interest cover.
    Fewer than two: none."""
    groups = _period_groups(model.axis)
    order = [p for n in (2, 3, 4) for p in model.axis.periods if groups[p] == n]

    def has_figure(block: str, row: str, period: str) -> bool:
        cell = model.grid.get((block, row, period))
        return cell is not None and cell.kind != snap.GAP and cell.figure is not None

    found = tuple(p for p in order if all(has_figure(b, r, p) for b, r, _ in CHART_SERIES))
    return found if len(found) >= 2 else ()


def _model_ref(cells: Sequence[str]) -> str:
    """A chart reference to Model cells: each run of adjacent cells in one row is a range, and a
    gap between runs makes a union (`(Model!$B$7:$D$7,Model!$F$7)`)."""
    parts: list[list[str]] = []
    last = None
    for address in cells:
        column = _utils.column_index_from_string(re.sub(r"[0-9]+", "", address))
        if last is not None and column == last + 1:
            parts[-1].append(address)
        else:
            parts.append([address])
        last = column

    def absolute(a: str) -> str:
        return re.sub(r"([A-Z]+)([0-9]+)", r"$\1$\2", a)

    runs = [
        f"{MODEL}!{absolute(p[0])}" + (f":{absolute(p[-1])}" if len(p) > 1 else "") for p in parts
    ]
    return runs[0] if len(runs) == 1 else f"({','.join(runs)})"


def _model_view(blocks: Mapping[tuple[str, str], snap.Block], model: _ModelSheet) -> fx.ModelView:
    """Where the Model holds what the Snapshot mirrors: the selected periods, every Model cell by
    (section, row, period) with whether it holds a figure, and the Model cell of each Snapshot
    cell the enterprise value reads (RD3)."""
    cells = {
        key: (fx.At(MODEL, key[0], key[1], model.columns[key]), cell.kind != snap.GAP)
        for key, cell in model.grid.items()
    }
    operands = {}
    for name in (*GATHERED_TOTALS, FINANCIALS):
        for cell in blocks[SNAPSHOT, name].cells if (SNAPSHOT, name) in blocks else ():
            if name == FINANCIALS and (cell.row, cell.column) != ("EBITDA (Reported)", "Unit"):
                continue
            target = None if cell.kind == snap.GAP else model.mirror(cell)
            if (
                target is None
                and cell.column == "Unit"
                and model.unit is not None
                and cell.kind != snap.GAP
                and _unit_key(cell.text) == _unit_key(model.unit.text)
            ):  # the same unit written another way (`US$m` and `USD millions`, RC24)
                target = fx.At(MODEL, HEADER_NAME, UNIT_ROW, CORNER)
            if target is not None:
                operands[fx.At(cell.sheet, cell.block, cell.row, cell.column)] = target
    corner = fx.At(MODEL, HEADER_NAME, UNIT_ROW, CORNER) if model.unit is not None else None
    suffixes = {key: text for key, text in model.suffixes.items() if text}
    row_units = {
        key: unit.text
        for key, unit in model.units.items()
        if snap._money_unit_parts(unit.text) is not None
        and model.suffixes.get(key) != MIXED_CURRENCY
    }
    return fx.ModelView(_selection(model.axis), cells, operands, corner, suffixes, row_units)


# --- The book -------------------------------------------------------------------------------------


def _drawn_names(snapshot: snap.Snapshot, blocks: Iterable[snap.Block]) -> dn.Names:
    """Each handoff numbers its own names, as its page does. A name no handoff's table writes (a
    deal term entered at run start, a forecast facility) is numbered over all of them and then the
    workbook's own rows, so it never takes a handoff name's drawn form."""
    shown = [
        text
        for block in blocks
        for cell in block.cells
        for text in (_base_row(cell), cell.row, cell.written or cell.text)
    ]
    handoffs = snapshot.handoff_names
    every = [text for texts in handoffs.values() for text in texts]
    return dn.Names({**handoffs, "workbook": (*every, *shown)})


class _Book:
    def __init__(self, snapshot: snap.Snapshot) -> None:
        self.snapshot = snapshot
        self.debt_units: dict[tuple[str, str], str] = {}
        self.sources: list[tuple[str, str, _Put]] = []
        self.bases: list[snap.SnapshotCell] = []
        self.writtens: list[snap.SnapshotCell] = []
        self.workbook = _xl.Workbook()
        self.plan = fx.Plan({}, (), (), ())
        self.formula_text: dict[tuple[str, str], str] = {}
        self.places: dict[tuple[str, str, str, str], str] = {}  # cells with no Sources row
        self.labels: dict[tuple[str, str], str] = {}  # a mirrored row's drawn label (RD10)
        self.styles: dict[tuple[str, str], str] = {}  # a mirrored row's template style
        # the Model corner's unit, which the Snapshot's mirrored blocks name in their heads (RD45)
        self.model_unit: str | None = None
        self.chart_frame: _Frame | None = None  # where the Snapshot left room for the chart
        # cells drawn right of a figure column: a left-aligned one is indented off its neighbour
        self.after_figure: list[tuple[str, str]] = []
        self.names = dn.Names({})
        self.model_tables: dict[str, _ColumnTable] = {}

    def drawn(self, spec: _Put, text: str) -> str:
        """`text` of `spec` as its sheet draws it. Identifier cells, the market sheet's own rows
        and prose paragraphs are drawn as written."""
        item = spec.item
        if spec.column in AS_WRITTEN_COLUMNS or spec.block in snap._PROSE_BLOCKS:
            return text
        if item is None:
            if spec.source == snap.RV_MODULE:
                return text
            return self.names.label(text, spec.source, spec.written, suffix=spec.suffix)
        if item.module == snap.RV_MODULE:
            return text
        return self.names.draw(text, item.module, item.written)

    def add_source(self, sheet: str, cell: str, spec: _Put) -> None:
        self.sources.append((sheet, cell, spec))

    def add_basis(self, item: snap.SnapshotCell) -> None:
        self.bases.append(item)

    def add_written(self, item: snap.SnapshotCell) -> None:
        self.writtens.append(item)

    def build(self) -> bytes:
        blocks = _blocks(self.snapshot)
        axis = _model_periods(blocks)
        legacy = {key: block for key, block in blocks.items() if key[0] == MODEL}
        model = _model_sheet(self.snapshot, legacy, axis)
        view = _model_view(blocks, model)
        self.plan = fx.extend(self.snapshot, blocks, view)
        found = {key: block for key, block in self.plan.found.items() if key[0] != MODEL}
        found |= {(MODEL, block.name): block for block in model.blocks}
        for name in GATHERED_TOTALS:  # the Model holds these now; the Snapshot mirrors it (CS-R9)
            found.pop((SNAPSHOT, name), None)
        periods = _chart_periods(model)
        self.plan = replace(self.plan, found=_arranged(found, chart=bool(periods)))
        self._link_financials_to_model(view)
        if view.periods and model.unit is not None:
            self.model_unit = model.unit.text
        self.model_tables = {table.name: table for table in model.tables}
        self.names = _drawn_names(self.snapshot, (*self.plan.found.values(), *legacy.values()))
        debt_blocks = {
            **self.plan.found,
            **{k: v for k, v in blocks.items() if k == (MODEL, DEBT_FACILITIES)},
        }
        self.debt_units = _debt_units(self.snapshot, debt_blocks, axis)
        first = True
        for layout in LAYOUTS:
            ws = self.workbook.active if first else self.workbook.create_sheet()
            first = False
            ws.title = layout.sheet
            if layout.sheet == MODEL:
                page = _Page(self, ws, _model_layout(layout, axis))
                self._model_page(page, model)
                page.settle()
            else:
                page = _Page(self, ws, layout)
                self._sheet(page, self.plan.found)
                page.settle()
        self._draw_chart(model, periods)
        self._finish()
        self._sources(self.workbook.create_sheet(SOURCES))
        self.workbook.properties.creator = "Credit Snapshot"
        buffer = io.BytesIO()
        self.workbook.save(buffer)
        return buffer.getvalue()

    def _draw_chart(self, model: _ModelSheet, periods: tuple[str, ...]) -> None:
        """CS-R12: one line chart on the Snapshot, in the room `_chart` left, whose two series and
        categories are Model cells. A column the Model leaves out of the candidates, or whose
        figure is not a number there, is not plotted; a gap between plotted columns is a
        non-adjacent reference. Nothing is computed for it."""
        frame = self.chart_frame
        if not periods:
            return
        if frame is None:
            raise ValueError("the chart has no room on the Snapshot")
        where = {
            (spec.block, spec.row, spec.column): address
            for sheet, address, spec in self.sources
            if sheet == MODEL
        }
        ws = self.workbook[MODEL]
        chart_mod = importlib.import_module("openpyxl.chart")
        series_mod = importlib.import_module("openpyxl.chart.series")
        data = importlib.import_module("openpyxl.chart.data_source")
        marker_mod = importlib.import_module("openpyxl.chart.marker")
        drawing_mod = importlib.import_module("openpyxl.chart.shapes")
        chart = chart_mod.LineChart()
        chart.display_blanks = "gap"
        chart.legend.position = "b"
        chart.x_axis.delete = chart.y_axis.delete = False
        chart.y_axis.number_format = '0.0"x"'
        chart.width = frame.width * CHART_COLUMN_CM
        chart.height = CHART_ROWS * 13.5 / 72 * 2.54
        for number, (block, row, colour) in enumerate(CHART_SERIES):
            cells = [where[block, row, model.columns[block, row, p]] for p in periods]
            for address in cells:
                if not isinstance(ws[address].value, int | float):
                    raise TypeError(f"Model {address} is not a number: the chart cannot plot it")
            line = series_mod.Series(idx=number, order=number, smooth=False)
            line.tx = series_mod.SeriesLabel(
                strRef=data.StrRef(f=_model_ref([f"A{re.sub(r'[A-Z]+', '', cells[0])}"]))
            )
            line.val = data.NumDataSource(numRef=data.NumRef(f=_model_ref(cells)))
            line.cat = data.AxDataSource(
                strRef=data.StrRef(
                    f=_model_ref([f"{re.sub(r'[0-9]+', '', a)}{_PERIOD_ROW_NUMBER}" for a in cells])
                )
            )
            line.graphicalProperties.line.solidFill = colour
            line.graphicalProperties.line.width = 22225  # 1.75 pt, in EMU
            line.marker = marker_mod.Marker(symbol="circle", size=6)
            line.marker.graphicalProperties = drawing_mod.GraphicalProperties(solidFill=colour)
            line.marker.graphicalProperties.line.solidFill = colour
            chart.series.append(line)
        anchor = f"{_utils.get_column_letter(frame.left)}{frame.top}"
        self.workbook[SNAPSHOT].add_chart(chart, anchor)

    def _link_financials_to_model(self, view: fx.ModelView) -> None:
        """Make the Snapshot a view of the same figures the Model shows (CS-R9): Financials and
        Balance sheet and credit metrics are one `=Model!` mirror per template row and selected
        period, in the Model cell's number format. A cell the Model does not draw is a `–` gap,
        never a zero. With no period to show, the block the run gathered stays as it was."""
        if not view.periods:
            return
        formulas = list(self.plan.formulas)
        found = dict(self.plan.found)
        for name, rows in (
            (FINANCIALS, tpl.SNAPSHOT_FINANCIALS_ROWS),
            (BALANCE_CREDIT, tpl.SNAPSHOT_BALANCE_ROWS),
        ):
            cells = []
            for item in rows:
                suffix = view.suffixes.get((item.section, item.row))
                # RD10: the Snapshot has no Unit column, so the label carries the unit
                self.labels[name, item.row] = f"{item.label} ({suffix})" if suffix else item.label
                self.styles[name, item.row] = _model_row_style(item)
                for period in view.periods:
                    found_cell = view.cells.get((item.section, item.row, period.axis))
                    if found_cell is None:
                        cells.append(
                            snap.SnapshotCell(
                                SNAPSHOT, name, item.row, period.label, snap.GAP, fx.DASH
                            )
                        )
                        continue
                    source = found_cell[0]
                    formulas.append(fx.Formula("=⟦0⟧", (source,), mirror=source))
                    text = f"{fx.HANDLE}{len(formulas) - 1}"
                    cells.append(
                        snap.SnapshotCell(SNAPSHOT, name, item.row, period.label, FORMULA, text)
                    )
            found[SNAPSHOT, name] = snap.Block(SNAPSHOT, name, tuple(cells))
        self.plan = replace(self.plan, found=found, formulas=tuple(formulas))

    def _model_page(self, page: _Page, model: _ModelSheet) -> None:
        """The Model sheet: the title band, the two header rows (period groups, then periods),
        the template's sections, the legend, and below the print area the `As reported` block."""
        ws, layout = page.ws, page.layout
        self._set_up(ws, layout)
        page.widths[1] = MODEL_LABEL_WIDTH
        ws.column_dimensions["A"].width = MODEL_LABEL_WIDTH
        columns = {label: _FIRST_PERIOD_COLUMN + n for n, label in enumerate(model.axis.periods)}
        span = max(len(columns), 1)
        ws.add_image(_logo_image(_logo_bytes(), "A1"))
        page.blank(1, 1, 1, "banner")
        text = f"{self.snapshot.issuer}: {layout.title}"
        # RD29: one unwrapped row, left-aligned beside the logo, wide enough for the label column
        # and every period column (a column count: it starts after the label column)
        page.put(1, 2, span + 1, _Put("Page", "(title)", "Title", LABEL, text, "banner_left"))
        page.height_for(1, 26)
        self._model_heads(page, model, columns)
        row = _PERIOD_ROW_NUMBER + 1
        drawn = [block for block in model.blocks if block.name != pm.AS_REPORTED]
        for block in drawn:
            row = self._model_section(page, model, block, row, columns) + 1
        note = _Put("Page", "(legend)", "Legend", LABEL, MODEL_LEGEND, "note")
        page.put(row, 1, 1 + span, note)
        last = _utils.get_column_letter(1 + span)
        ws.print_area = f"A1:{last}{row}"
        ws.print_title_rows = f"1:{_PERIOD_ROW_NUMBER}"
        ws.print_title_cols = "A:A"
        ws.freeze_panes = f"B{_PERIOD_ROW_NUMBER + 1}"
        ws.page_setup.paperSize = 8  # A3 (CS-R14)
        ws.page_margins = _page.PageMargins(left=0.25, right=0.25, top=0.25, bottom=0.25)
        ws.print_options.horizontalCentered = True
        row += 2
        for block in model.blocks:
            if block.name == pm.AS_REPORTED:
                row = self._model_section(page, model, block, row, columns) + 1
        for table in model.tables:
            row = self._model_table(page, table, row) + 1

    def _model_heads(self, page: _Page, model: _ModelSheet, columns: Mapping[str, int]) -> None:
        """Header row 1, each period group's head merged over its columns and ruled in the
        accent; header row 2, the corner cell holding the shared unit and each period."""
        page.blank(_GROUP_ROW_NUMBER, 1, 1, "blank")
        for _, head, first, count in _group_spans(model.axis):
            spec = _Put(
                HEADER_NAME, GROUP_ROW, head, LABEL, head, _model_key("plain", "group", None)
            )
            page.put(_GROUP_ROW_NUMBER, first, count, spec)
        unit = model.unit
        if unit is None:
            page.blank(_PERIOD_ROW_NUMBER, 1, 1, "header")
        else:
            item = replace(unit, block=HEADER_NAME, row=UNIT_ROW, column=CORNER)
            corner = _Put(HEADER_NAME, UNIT_ROW, CORNER, LABEL, unit.text, "header", item)
            page.put(_PERIOD_ROW_NUMBER, 1, 1, corner)
        compact = _compact_labels(model.axis.periods)
        for label, col in columns.items():
            item = model.periods[label]
            period = _Put(
                HEADER_NAME,
                PERIOD_ROW,
                item.column,
                LABEL,
                item.text,
                "header",
                item,
                compact[label],
            )
            page.put(_PERIOD_ROW_NUMBER, col, 1, period)

    def _model_section(
        self,
        page: _Page,
        model: _ModelSheet,
        block: snap.Block,
        row: int,
        columns: Mapping[str, int],
    ) -> int:
        """One section: its title, then each row; the next free row."""
        span = 1 + max(len(columns), 1)
        title = _Put(block.name, "(title)", "Title", LABEL, block.name, "title")
        page.put(row, 1, span - 1 + 1, title)
        row += 1
        if block.name == pm.CM:  # RD55a: the block names its base once, under its head
            base = _Put(block.name, "(base)", "Legend", LABEL, CREDIT_METRICS_BASE, "note")
            page.put(row, 1, span, base)
            row += 1
        rows = _by_row(block.cells)
        styles = _row_styles(block.name, [name for name, _ in rows])
        lines: list[snap.SnapshotCell] = []
        for name, cells in rows:
            if _is_gap_line(cells):
                lines.append(cells[0])  # drawn after the section's rows, under its own head
            else:
                self._model_row(
                    page, model, (block.name, name), (cells, styles[name]), (row, columns)
                )
                row += 1
        extra = model.lines.get(block.name, [])
        bare = len(lines) == len(rows) and not extra  # only gap lines: the title is their head
        lines.extend(extra)
        for line in lines:
            head = _line_head(line, block.name)
            if not (bare and head == block.name):
                title = _Put(block.name, "(title)", "Title", LABEL, head, "title")
                page.put(row, 1, span, title)  # RD41a: an absent table draws its own head
                row += 1
            key = _model_key("line", snap.GAP, None)
            put = _Put(block.name, line.row, line.column, snap.GAP, line.text, key, line)
            page.put(row, 1, span, put)
            row += 1
        return row

    def _model_table(self, page: _Page, table: _ColumnTable, row: int) -> int:
        """Figures found in columns that are not periods, below the print area: a title, the
        attribute names, one row per reader's row; the next free row."""
        room = max(page.layout.width - 1, 1)
        # every column table sits below As reported, outside the print area (CS-R14)
        block = pm.AS_REPORTED
        for first in range(0, len(table.columns), room):
            columns = table.columns[first : first + room]
            title = f"{table.name} (continued)" if first else table.name
            page.put(
                row,
                1,
                1 + len(columns),
                _Put(block, f"({table.name})", "Title", LABEL, title, "title"),
            )
            row += 1
            for offset, column in enumerate(columns, start=2):
                caption = (
                    _debt_caption(page, table.name, column)
                    if table.name == DEBT_FACILITIES
                    else page.heading(table.name, "column", column)
                )
                head = _Put(block, f"({table.name} header)", column, LABEL, caption, "header")
                page.put(row, offset, 1, head)
            row += 1
            for name, cells in table.rows:
                key = _model_key("plain", LABEL, None)
                row_cells = list(cells.values())
                provenance = _row_provenance(page, name, row_cells)
                source, written, raw_suffix = provenance
                caption = page.heading(table.name, "row", name, provenance)
                base, used_suffix = _split_label(name, raw_suffix)
                drawn_suffix = _clean_suffix(used_suffix, page.names)
                if written is None and caption != name:
                    written = base
                label = _Put(
                    block,
                    name,
                    "Row label",
                    LABEL,
                    caption,
                    key,
                    source=source,
                    written=written,
                    suffix=drawn_suffix,
                )
                page.put(row, 1, 1, label)
                for offset, column in enumerate(columns, start=2):
                    cell = cells.get(column)
                    if cell is not None:
                        key = _model_key("plain", cell.kind, None)
                        spec = _Put(block, name, column, cell.kind, cell.text, key, cell)
                        page.put(row, offset, 1, spec)
                row += 1
            row += 1
        return row

    def _model_row(
        self,
        page: _Page,
        model: _ModelSheet,
        where: _Origin,
        what: tuple[list[snap.SnapshotCell], tuple[str, str]],
        at: tuple[int, Mapping[str, int]],
    ) -> None:
        title, name = where
        cells, (style, caption) = what
        row, columns = at
        unit = model.units.get(where)
        suffix = model.suffixes.get(where, "")
        origins = _row_origins(model.legacy, name, cells, model.statement_units.get(where))
        fallback = [c for origin in origins for c in model.legacy.cells.get(origin, ())]
        provenance = _row_provenance(page, name, cells, fallback)
        source, written, raw_suffix = provenance
        unrealised = style == "memo" and caption == f"{name} (unrealised)"
        base_caption = caption
        if caption == name:
            base_caption = page.heading(title, "row", name, provenance)
        elif unrealised:
            base_caption = f"{page.heading(title, 'row', name, provenance)} (unrealised)"
        clean_unit_suffix = _clean_suffix(suffix, page.names) if suffix else ""
        shown = f"{base_caption} ({clean_unit_suffix})" if clean_unit_suffix else base_caption
        base, used_suffix = _split_label(name, raw_suffix)
        drawn_suffix = _clean_suffix(used_suffix, page.names)
        if unrealised:
            drawn_suffix = f"{drawn_suffix} (unrealised)"
        if clean_unit_suffix:
            drawn_suffix = f"{drawn_suffix} ({clean_unit_suffix})"
        if written is None and base_caption != name:
            written = base
        page.put(
            row,
            1,
            1,
            _Put(
                title,
                name,
                "Row label",
                LABEL,
                shown,
                _model_key(style, LABEL, None),
                source=source,
                written=written,
                suffix=drawn_suffix,
            ),
        )
        groups = _period_groups(model.axis)
        by_period = {cell.column: cell for cell in cells}
        # RD52a: a gap record with no period fills every period cell of its row with `–`; each
        # keeps the record's reason and says the period was not stated
        unstated = next(
            (i for i in model.context.get(where, []) if i.column == PERIOD_NOT_STATED), None
        )
        for label, col in columns.items():
            tint = MODEL_TINTS.get(groups[label])
            cell = by_period.get(label)
            if (
                unstated is not None
                and unstated.kind == snap.GAP
                and (cell is None or cell.kind == snap.GAP)
            ):
                held = unstated.written
                cell = replace(
                    unstated,
                    column=label,
                    written=f"{PERIOD_NOT_STATED}: {held}" if held else PERIOD_NOT_STATED,
                )
            elif cell is None:
                # RD52: a period the handoff wrote nothing for is a gap, never a blank cell
                cell = snap.SnapshotCell(
                    MODEL,
                    title,
                    name,
                    label,
                    snap.GAP,
                    snap.NOT_IN_HANDOFF,
                    cells[0].module if cells else None,
                    cells[0].section if cells else None,
                )
            written = model.columns.get((title, name, label), label)
            key = _model_key(style, cell.kind, tint)
            spec = _Put(title, name, written, cell.kind, cell.text, key, cell)
            page.put(row, col, 1, spec)  # a gap's reason is its comment and its Sources row
        if unit is not None and (suffix or title == pm.AS_REPORTED):
            page.listed(row, 1, _Put(title, name, "Unit", CONTEXT, unit.text, "label", unit))
        for item in model.context.get(where, []):
            if item.column != PERIOD_NOT_STATED:  # its gap is drawn in each period cell (RD52a)
                page.listed(
                    row, 1, _Put(title, name, item.column, CONTEXT, item.text, "label", item)
                )

    def _finish(self) -> None:
        """Every cell is placed: write the formulas with their names turned into addresses, then
        the dropdowns and the chip colours."""
        where = {
            (sheet, spec.block, spec.row, spec.column): address
            for sheet, address, spec in self.sources
        } | self.places
        self._model_formats()
        rows: dict[str, list[str]] = {}
        for sheet, _, spec in self.sources:
            if sheet == MODEL:
                rows.setdefault(spec.block, []).append(spec.row)
        styles = {b: _row_styles(b, list(dict.fromkeys(n))) for b, n in rows.items()}
        for sheet, address, spec in self.sources:
            self._market_formatting(sheet, address, spec)
            if spec.kind != FORMULA:
                continue
            formula = self.plan.formulas[int(spec.text.removeprefix(fx.HANDLE))]
            cell = self.workbook[sheet][address]
            cell.value = self.formula_text[sheet, address] = fx.resolve(formula, where)
            if formula.mirror is not None and spec.look == "tile_value":
                self._mirror_tile_gap(cell, formula.mirror, where)
            elif formula.mirror is not None and spec.look != UNIT:
                self._mirror_style(cell, formula.mirror, where, styles, spec)
            if (sheet, spec.block, spec.column) == (SNAPSHOT, fx.RECOMMENDATION, "Recommendation"):
                cell.fill = _fill(BLUE_TINT)  # RD27: the recommendation tiles' tint
            if formula.mirror is not None:
                source, there = fx.place(formula.mirror, where)
                target = self.workbook[source][there]
                cell.number_format = target.number_format
                _group_mirror(cell, target, (sheet, spec))
                self._growth_formatting(sheet, address, spec, target.value)  # RC41, mirrored
            elif formula.number_format is not None:
                cell.number_format = formula.number_format
        self._align_tables(where)
        for dropdown in self.plan.dropdowns:
            self._dropdown(dropdown, where)
        for sheet, block, column in self.plan.chips:
            where_chips = [
                a
                for s, a, p in self.sources
                if (s, p.block, p.column, p.kind) == (sheet, block, column, FORMULA)
            ]
            self._chips(sheet, where_chips)

    def _mirror_tile_gap(self, cell: Any, target: fx.At, where: Mapping[Any, str]) -> None:
        """RD38(a): a KPI tile that mirrors a Model gap is a gap tile: gap ink, its bold 14 and
        right alignment kept. A tile that mirrors a figure keeps its own look."""
        source, there = fx.place(target, where)
        if self.workbook[source][there].value == fx.DASH:
            font = cell.font
            cell.font = _font(GAP_INK, bold=bool(font.bold), size=int(font.size))

    def _mirror_style(
        self,
        cell: Any,
        target: fx.At,
        where: Mapping[Any, str],
        styles: Mapping[str, Any],
        spec: _Put,
    ) -> None:
        """RD21: a mirror takes its Model row's weight, slant and quiet ink (CS-6). A mirror of a
        Model gap reads as a gap (RD22): gap ink, never italic."""
        # the style the whole block of the Model resolves for the row (an issuer-slot row takes its
        # slot's), as the Model drew it
        style = styles.get(target.block, {}).get(target.row, ("plain", ""))[0]
        source, there = fx.place(target, where)
        gap = self.workbook[source][there].value == fx.DASH
        font = cell.font
        issuer = spec.look == PEER  # RD50(e): on the issuer's Peers row RD31 beats RD21
        cell.font = _font(
            GAP_INK if gap else INK if issuer else QUIET if style == "memo" else INK,
            bold=issuer or style == "subtotal",
            italic=style == "ratio" and not gap and not issuer,
            size=int(font.size),
        )

    def _model_formats(self) -> None:
        """RD28: every numeric cell of a Model row, written or computed, in every period column,
        shows the row's one format: a ratio row its ruled display (percent, multiple, days), any
        other row the thousands separator with the row's own decimals. Display only: no value
        changes."""
        sheet = self.workbook[MODEL]
        rows: dict[tuple[str, str], list[Any]] = {}
        sections = {section.title for section in tpl.MODEL_SECTIONS}  # not `As reported`
        for name, address, spec in self.sources:
            cell = sheet[address]
            if (
                name == MODEL
                and spec.block in sections
                and spec.kind in (snap.COPIED, snap.COMPUTED)
                and _is_figure(cell)
            ):
                rows.setdefault((spec.block, spec.row), []).append(cell)
        self._as_reported_multiples(sheet)
        for (block, row), cells in rows.items():
            shown = tpl.display_format(block, row)
            if shown is None:
                formats = {c.number_format for c in cells}
                ruled = sorted(f for f in formats if "%" in f or "x" in f)
                decimals = max(len(f.split(";")[0].partition(".")[2]) for f in formats)
                shown = (
                    ruled[0]
                    if ruled
                    else _bracketed(_MONEY + (f".{'0' * decimals}" if decimals else ""))
                )
            for cell in cells:
                cell.number_format = shown

    def _as_reported_multiples(self, sheet: Any) -> None:
        """RD43, RD50(a), RD51(e): a numeric cell of an As reported row shows the multiple format
        when the row's written cells carry `x` or its label is a multiple, else (a percent
        excepted) its own decimals with the thousands separator; the text stays as written."""
        rows: dict[str, list[Any]] = {}
        for name, address, spec in self.sources:
            copied = spec.kind in (snap.COPIED, snap.COMPUTED)
            if name == MODEL and spec.block == pm.AS_REPORTED and copied:
                rows.setdefault(spec.row, []).append(sheet[address])
        for label, cells in rows.items():
            written = any(isinstance(c.value, str) and c.value.endswith("x") for c in cells)
            ratio = written or _RATIO_LABEL.search(label)
            for cell in cells:
                if not _is_figure(cell):
                    continue
                shown = cell.number_format
                if ratio:
                    cell.number_format = '0.00"x"'
                elif not any(mark in shown for mark in ("x", "%", "#,##")):
                    cell.number_format = _thousands("0" if shown == "General" else shown)

    def _align_tables(self, where: Mapping[Any, str]) -> None:
        """RD21, RD22, RD50(b, g, j): the one place a reader cell's horizontal alignment is settled
        once every cell and formula is placed. A gap or marker is right-aligned in a figure column
        (one a block names, one that holds a figure elsewhere in the run, any Model period column)
        and left-aligned in a text column; a formula that shows a figure (a mirror of a figure,
        a gap or a text figure, or a formula in a number format) is right-aligned; a mirror of
        other text (a unit) is left-aligned. A strip level is centred over its label."""
        for name in (SNAPSHOT, MODEL):
            sheet = self.workbook[name]
            figures = {
                (spec.block, spec.column)
                for at, address, spec in self.sources
                if at == name and spec.kind != snap.GAP and _is_figure_cell(sheet[address])
            }
            for at, address, spec in self.sources:
                if at == name and (spec.block, spec.column) == (SCORECARD, "Level"):
                    _set_horizontal(sheet[address], "center")  # RD50(g): over its label
                    continue
                if at != name or spec.look in _ALIGNED:
                    continue
                cell = sheet[address]
                gap = spec.kind == snap.GAP or _is_marker(spec)  # RD40: a marker is drawn as a gap
                if gap and not _is_gap_line_spec(spec):
                    right = (
                        (spec.block, spec.column) in figures
                        or spec.column in FIGURE_COLUMNS.get(spec.block, ())
                        or (name == MODEL and _model_period_key(spec.column) is not None)
                    )
                    _set_horizontal(cell, "right" if right else "left")
                elif spec.kind == FORMULA and (
                    spec.look != UNIT and self._shows_figure(spec, where)
                ):
                    _set_horizontal(cell, "right")  # RD21: a figure is right-aligned
                elif spec.kind == FORMULA and self._mirror_target(spec, where) is not None:
                    _set_horizontal(cell, "left")  # RD50(j): a unit text is not a figure
        for name, address in self.after_figure:
            cell = self.workbook[name][address]
            if cell.alignment.horizontal == "left" and not cell.alignment.indent:
                cell.alignment = _styles.Alignment(
                    horizontal="left",
                    vertical=cell.alignment.vertical,
                    wrap_text=cell.alignment.wrap_text,
                    shrink_to_fit=cell.alignment.shrink_to_fit,
                    indent=1,
                )

    def _mirror_target(self, spec: _Put, where: Mapping[Any, str]) -> Any:
        """The Model cell `spec` mirrors, if it mirrors one."""
        formula = self.plan.formulas[int(spec.text.removeprefix(fx.HANDLE))]
        if formula.mirror is None:
            return None
        source, there = fx.place(formula.mirror, where)
        return self.workbook[source][there]

    def _shows_figure(self, spec: _Put, where: Mapping[Any, str]) -> bool:
        """A formula that draws a figure: a number format, or a mirror of a number, a gap `–` or a
        text figure (a written `3.7x`)."""
        formula = self.plan.formulas[int(spec.text.removeprefix(fx.HANDLE))]
        if formula.mirror is None:
            return formula.number_format is not None
        value = self._mirror_target(spec, where).value
        return not isinstance(value, str) or (
            value == fx.DASH or _TEXT_FIGURE.fullmatch(value) is not None
        )

    def _growth_formatting(self, sheet: str, address: str, spec: _Put, value: Any) -> None:
        """RC41: a growth figure (a YoY row, the revenue-growth driver) shows a decline in red by
        the `1M move` rule: font colour only, no green; the value and its format are unchanged.
        `value` is the figure shown: the cell's own, or the Model cell a mirror copies."""
        growth = spec.row.endswith("YoY") or (
            spec.block == "Assumptions" and spec.row == "Revenue growth"
        )
        if sheet in (MODEL, SNAPSHOT) and growth and isinstance(value, int | float):
            guard = f"AND(ISNUMBER({address}),{address}<0)"
            self.workbook[sheet].conditional_formatting.add(
                address,
                _rules.FormulaRule(formula=[guard], font=_styles.Font(color="DC2626")),
            )

    def _market_formatting(self, sheet: str, address: str, spec: _Put) -> None:
        if sheet == MODEL:
            self._growth_formatting(sheet, address, spec, self.workbook[sheet][address].value)
        if spec.kind not in (FORMULA, snap.ANALYST):
            return
        formats = self.workbook[sheet].conditional_formatting
        if spec.block == fx.CAPITAL and spec.column == fx.PERCENT_EV:
            formats.add(
                address,
                _rules.DataBarRule(
                    start_type="num",
                    start_value=0,
                    end_type="num",
                    end_value=1,
                    color=BLUE,
                    showValue=True,
                    minLength=0,
                    maxLength=100,
                ),
            )
        elif spec.column in ("1M move", "YTD move", "1M change", "YTD change"):
            for sign, colour in ((">", "15803D"), ("<", "DC2626")):
                guard = f"AND(ISNUMBER({address}),{address}{sign}0)"
                formats.add(
                    address,
                    _rules.FormulaRule(formula=[guard], font=_styles.Font(color=colour)),
                )

    def _dropdown(self, dropdown: fx.Dropdown, where: dict[tuple[str, str, str, str], str]) -> None:
        cells = [
            address
            for sheet, address, spec in self.sources
            if (sheet, spec.block, spec.column) == (dropdown.sheet, dropdown.block, dropdown.column)
            and dropdown.row in (None, spec.row)
            and spec.kind in (snap.ANALYST, FORMULA)
        ]
        if not cells:
            return
        rule = _validation.DataValidation(
            type="list",
            formula1=fx.list_text(dropdown.items, where),
            allow_blank=True,
            showErrorMessage=True,
        )
        ws = self.workbook[dropdown.sheet]
        ws.add_data_validation(rule)
        for address in cells:
            rule.add(address)

    def _chips(self, sheet: str, addresses: list[str]) -> None:
        ws = self.workbook[sheet]
        for name, colour in zip(RECOMMENDATION_NAMES, CHIP_COLOURS, strict=True):
            rule = _rules.CellIsRule(operator="equal", formula=[f'"{name}"'], fill=_fill(colour))
            ws.conditional_formatting.add(" ".join(addresses), rule)

    def _sheet(self, page: _Page, found: dict[tuple[str, str], snap.Block]) -> None:
        layout, ws = page.layout, page.ws
        self._set_up(ws, layout)
        if layout.sheet == SNAPSHOT:  # the firm's logo, then the issuer name beside it
            _title_band(page, found)
        else:
            banner = _Put("Page", "(title)", "Title", LABEL, layout.title, "banner")
            page.put(1, 1, layout.width, banner)
            note = _Put("Page", "(note)", "Note", LABEL, layout.note, "note")
            page.put(2, 1, layout.width, note)
            page.height_for(1, 26)
        row = FIRST_BAND
        full: list[str] = []  # the cards that span the grid: where a page may break
        for band in _bands(layout, found):
            if len(band) == 1 and band[0][1] == layout.width:
                full += [card[0].name for card in band[0][0]]  # a card's tables stay together
            bottom, left = row, 1
            for cards, span in band:
                top = row
                for number, card in enumerate(cards):
                    top = _card(page, _Frame(top + (1 if number else 0), left, span), card)
                bottom = max(bottom, top)
                left += span
            row = bottom + 1
        if layout.sheet == SNAPSHOT:
            self._print_snapshot(page, row - 1, full)

    def _print_snapshot(self, page: _Page, last: int, full: Sequence[str]) -> None:
        """CS-R14: one A3 landscape page, centred, 0.25 in margins, the title band repeated.
        The scale is estimated from the sheet as drawn: width in points is the sum over the 48
        grid columns of (width * 7 + 5) * 0.75, height the sum of the row heights (a row with none
        takes the sheet's default height), against the printable area. At or above the floor the
        sheet fits one page; below it, it is one page wide with a break before each full-width
        block that would straddle a page, and the estimate is logged."""
        ws, layout = page.ws, page.layout
        ws.print_area = f"A1:{_utils.get_column_letter(layout.width)}{last}"
        ws.print_title_rows = f"1:{TITLE_ROWS}"
        ws.page_setup.paperSize = 8  # A3
        ws.page_setup.orientation = "landscape"
        ws.page_margins = _page.PageMargins(
            left=PRINT_MARGIN, right=PRINT_MARGIN, top=PRINT_MARGIN, bottom=PRINT_MARGIN
        )
        ws.print_options.horizontalCentered = True
        ws.page_setup.fitToWidth = 1
        default = ws.sheet_format.defaultRowHeight or layout.row_height
        heights = {r: ws.row_dimensions[r].height or default for r in range(1, last + 1)}
        width = 0.0
        for col in range(1, layout.width + 1):
            dim = ws.column_dimensions[_utils.get_column_letter(col)].width
            width += ((dim or layout.column_width) * 7 + 5) * 0.75
        printable_w, printable_h = A3_PRINTABLE
        estimate = min(printable_w / width, printable_h / sum(heights.values()), 1.0)
        if estimate >= SCALE_FLOOR:
            ws.page_setup.fitToHeight = 1
            return
        ws.page_setup.fitToHeight = 0
        _LOG.warning(
            "Credit Snapshot: the one-page scale estimate is %.2f, under the %.2f floor; the "
            "Snapshot prints one page wide and as many pages tall as it needs.",
            estimate,
            SCALE_FLOOR,
        )
        spans = _block_spans(ws, page.book.sources, full)
        for top in _page_breaks(heights, spans, printable_h * max(width / printable_w, 1.0)):
            ws.row_breaks.append(_breaks.Break(id=top - 1))

    def _set_up(self, ws: Any, layout: _Layout) -> None:
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = f"A{TITLE_ROWS + 1}"
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr = _props.PageSetupProperties(fitToPage=True)
        ws.print_title_rows = f"1:{TITLE_ROWS}"
        ws.sheet_properties.tabColor = BLUE
        if layout.row_height != ws.sheet_format.defaultRowHeight:
            ws.sheet_format.defaultRowHeight = layout.row_height
            ws.sheet_format.customHeight = True
        for col in range(1, layout.width + 1):
            ws.column_dimensions[_utils.get_column_letter(col)].width = layout.column_width

    def _sources(self, ws: Any) -> None:
        ws.append(list(SOURCES_HEADER))
        for cell in ws[1]:
            cell.font, cell.fill = _font("FFFFFF", bold=True), _fill(BLUE)
        for col, width in enumerate(SOURCES_WIDTHS, start=1):
            ws.column_dimensions[_utils.get_column_letter(col)].width = width
        for sheet, address, spec in self.sources:
            ws.append(self._source_row(sheet, address, spec))
        for line in self.snapshot.basis_lines:
            ws.append(self._basis_row(ws.max_row + 1, line))
        for item in (*self.bases, *self._undrawn_bases()):
            ws.append(self._row_basis(ws.max_row + 1, item, "Row basis", item.basis))
        for item in self._pro_forma_trace():
            ws.append(self._row_basis(ws.max_row + 1, item, item.column, item.text))
        for item in self.writtens:
            column = "Reason" if item.kind == snap.GAP else "As written"
            if item.sheet == MODEL and item.kind == snap.COMPUTED and item.module is None:
                column = "Operands"  # the cells a Model figure was worked from
            ws.append(self._row_basis(ws.max_row + 1, item, column, item.written))
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.font = _font()
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # exact text: never a formula or an error value
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    def _undrawn_bases(self) -> list[snap.SnapshotCell]:
        """The saved pro forma figures' basis (RD17): the Snapshot no longer draws `Capital
        structure totals` (CS-R15) and the Model's cells hold the figures, but a limitation the
        handoff wrote is never dropped, so its exact text is a Sources row."""
        held = (
            c
            for b in self.snapshot.blocks
            if (b.sheet, b.name)
            in {(SNAPSHOT, "Capital structure totals"), (MODEL, snap.PRO_FORMA_TABLE)}
            for c in b.cells
            if c.basis
        )
        found: dict[tuple[Any, ...], snap.SnapshotCell] = {}
        for c in held:  # one row per figure, whichever block holds it (RD55b)
            found.setdefault((c.row, c.module, c.section, c.line, c.basis), c)
        return list(found.values())

    def _pro_forma_trace(self) -> list[snap.SnapshotCell]:
        """The saved pro forma figures' Reporting unit and As of, as the table wrote them (RD55b):
        the Model draws the figure alone, so its unit and date stay on its trace."""
        return [
            c
            for b in self.snapshot.blocks
            if (b.sheet, b.name) == (MODEL, snap.PRO_FORMA_TABLE)
            for c in b.cells
            if c.column in ("Reporting unit", "As of")
        ]

    def _source_row(self, sheet: str, address: str, spec: _Put) -> list[Any]:
        item = spec.item
        module = item.module if item is not None else None
        text = None if spec.kind == snap.ANALYST else spec.text
        if spec.kind == FORMULA:
            text = self.formula_text[sheet, address]
        return [
            *(sheet, address, spec.kind, spec.block),
            fx.RULE_CAPTIONS.get((spec.block, spec.row), spec.row),
            spec.column,
            module,
            item.section if item is not None else None,
            item.line if item is not None else None,
            text,
            self._sha(item, module),
            self.snapshot.run_id,
            self.snapshot.as_of,
        ]

    def _sha(self, item: snap.SnapshotCell | None, module: str | None) -> str | None:
        """The sha256 of the handoff, or of the supplied file a worksheet cell was copied from."""
        if module is None:
            return None
        if module == snap.RV_MODULE and item is not None:
            return self.snapshot.source_sha256.get(item.section or "")
        if module == "Model output" and item is not None:
            return self.snapshot.source_sha256.get(f"model:{item.section}")
        return self.snapshot.handoff_sha256.get(module)

    def _row_basis(
        self, number: int, item: snap.SnapshotCell, column: str, text: str | None
    ) -> list[Any]:
        """A scorecard or assessment row's own Basis cell, a cell's value as the handoff wrote it
        (`**5**`, a module code, a source reference), exactly (the comment, when it is clean,
        repeats the Basis): on Sources only, copied and traced to its row's handoff line. The
        reason a gap could not be read is the app's own text: kind computed, no handoff line."""
        module = item.module
        kind = snap.COMPUTED if item.kind == snap.GAP or column == "Operands" else snap.COPIED
        return [
            *(SOURCES, f"{_utils.get_column_letter(TEXT_COLUMN)}{number}", kind),
            *(item.block, item.row, column, module, item.section, item.line, text),
            self._sha(item, module),
            self.snapshot.run_id,
            self.snapshot.as_of,
        ]

    def _basis_row(self, number: int, line: snap.BasisLine) -> list[Any]:
        """A `Basis:` line: on Sources only, as copied text, its cell being the Sources cell."""
        address = f"{_utils.get_column_letter(TEXT_COLUMN)}{number}"
        return [
            *(SOURCES, address, snap.COPIED, line.block, line.row, "Basis"),
            *(line.module, line.section, line.line, line.text),
            self.snapshot.handoff_sha256.get(line.module),
            self.snapshot.run_id,
            self.snapshot.as_of,
        ]


def workbook_bytes(snapshot: snap.Snapshot) -> bytes:
    """The Credit Snapshot workbook for `snapshot`, as the bytes of an `.xlsx` file: five sheets,
    `Snapshot`, `Model`, `Inputs`, `Matrix`, `Sources`."""
    return _Book(_clean(snapshot)).build()
