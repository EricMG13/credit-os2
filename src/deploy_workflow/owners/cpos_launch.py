"""Start a CP-OS run from a context file, an issuer folder and a selected model.

Without ``--live`` this only prepares: it pins the inputs, writes ``workflow.json`` with the module
instructions, prints the plan and calls no provider. ``--live`` passes that manifest to
``cpos.run_live_handoffs``, which keeps ordering, retention, resume, budget and delivery.

The generic check here covers handoff structure, issuer/date/source/upstream anchors and report
selectors. It has no independent expected values, so a passing run is not analytical review; every
report says so in its scope. CP-1 fills the chart strip from fixed tables. ponytail: the HTML Model
needs issuer-specific row selectors; add it when a run can derive those from CP-1's actual tables.

``--config host`` calls no provider: the session that launched it writes each module's answer
(`cpos_launch_host`). Each launch does one step: exit 3 prints the request to answer, 0 the
delivery, 1 a stopped run, 2 a refusal before anything is written.
"""

import argparse
import contextlib
import errno
import functools
import hashlib
import json
import logging
import os
import re
import stat
import sys
import tempfile
import textwrap
import warnings
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType
from typing import Any, NamedTuple, TypedDict, Unpack, cast

from pydantic import TypeAdapter

from deploy_vii.contracts import (
    DEACTIVATED_MESSAGE,
    DEACTIVATED_PATHWAYS,
    PATHWAY_CAP_USD,
    PATHWAY_MODULES,
    PathwayId,
    Run,
)
from deploy_vii.preparation import OCR_ADDED_MARK, OCR_MARK, has_ocr_unavailable_note
from deploy_vii.registry import HybridMode, hybrid_order, is_audit_id, modules, plan
from deploy_vii.report_view import _spec_of, pathways
from deploy_workflow import (
    method_scripts,
    method_scripts_completeness,
    platform_io,
    rv_history_pin,
)
from deploy_workflow import sector_rv_refresh as srv
from deploy_workflow.calc_checks import calc_issues
from deploy_workflow.changes import (
    DELIVERED_WHOLE,
    PACK_NAME,
    PRIOR_PREFIX,
    PriorRun,
    credit_direction_reservation_bytes,
    describe,
    describe_run,
    find_viable_priors,
    prior_sources,
    workspace_of,
)
from deploy_workflow.changes_check import cp8_issues
from deploy_workflow.context import CONTEXT_SOURCE_ID, RunContext, load_context
from deploy_workflow.cp2_scorecard import PLACEMENT as SCORECARD_PLACEMENT
from deploy_workflow.cp2_scorecard import scorecard_faults
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os_chips import BASIS as BASIS_LINE
from deploy_workflow.credit_os_chips import (
    BASIS_OCR,
    SOURCE_ID_HEADERS,
    KeyIndex,
    Resolved,
    _source_path_parts,
    key_index,
    module_names,
    scan,
)
from deploy_workflow.docx_text import docx_text
from deploy_workflow.handoff_contract import (
    AdmittedSignalSet,
    SignalAuthorityRevoked,
    request_fingerprint,
    verify_admitted_signal,
)
from deploy_workflow.handoff_delivery import (
    BLANK_SPLITS,
    DeliveryRequest,
    HandoffInput,
    MarkdownLayout,
    MarkdownRoute,
    comment_opener,
    heading_of,
    hide_comments,
    hide_fenced,
    physical_lines,
    refuse_structural_tail,
    section,
    table_faults,
)
from deploy_workflow.handoff_writers import held_writer, validate_host_writer
from deploy_workflow.html_text import convert_html
from deploy_workflow.intel.leak_guard import contains_portal_host
from deploy_workflow.intel.news_pack import (
    NEWS_PACK_FILENAME,
    NEWS_PACK_SEALED_NAME,
    NEWS_PACK_VIEW_NAME,
    is_news_pack_reserved,
    load_sealed_news_pack,
    module_sources,
)
from deploy_workflow.library_index import (
    _COMPLETED,
    json_object,
    read_inside,
    read_pinned,
    report_completion,
)
from deploy_workflow.library_index import Refused as LibraryRefused
from deploy_workflow.markdown_delivery import (
    STRIP_FIGURES,
    literal_module,
    markdown_files,
    require_issuer,
)
from deploy_workflow.method_scripts_cp1b import period_columns_pinned
from deploy_workflow.method_specs import (
    METHOD_MARK,
    _method_file,
    method_heading,
    without_notes,
)
from deploy_workflow.method_specs import (
    _scoped_sections as _base_scoped_sections,
)
from deploy_workflow.method_specs import (
    method_text as _base_method_text,
)
from deploy_workflow.model.adapter import (
    COPILOT_GH_LOGIN_VARIABLE,
    COPILOT_RUNTIME_VARIABLE,
    KEY_VARIABLES,
    LivePauseInForce,
    check_ruling,
)
from deploy_workflow.model.budget import Budget
from deploy_workflow.model.configs import CONFIGS
from deploy_workflow.model.handoff import (
    WEB_LOOKUP_MODULES,
    WEB_SEARCH_CALLS_PER_TURN,
    WEB_SEARCH_CASE_KINDS,
    WEB_SEARCH_MODULE,
    Check,
    _pages,
    first_handoff_reservation,
    pages_with_status,
    pdf_cover_pages,
    recorded_web_lookup,
    seed_page_cache,
    settled_web_lookup,
    web_lookup_modules,
    web_lookup_offered,
    web_search_offered,
)
from deploy_workflow.model.pricing import (
    ContextTooLong,
    handoff_reservation_usd,
    price_of,
    request_reservation_usd,
    web_search_usd,
)
from deploy_workflow.model.run_lock import RunDirBusy, _single_writer
from deploy_workflow.model.turn import MODEL_EFFORTS, dump_json
from deploy_workflow.module_display_names import MODULE_NAMES
from deploy_workflow.owners import (
    cp2g,
    cpos_cp5_plan,
    cpos_custom,
    cpos_forecast,
    cpos_history,
    cpos_launch_methods,
    cpos_periods,
    cpos_reader,
    pins,
)
from deploy_workflow.owners.cpos import (
    HOST_MODULE_WIDTH,
    MAX_MODULE_WIDTH,
    MODULE_WIDTH,
    TEST_DISTRESS_GRANT,
    WEB_SEARCH_GRANT,
    HandoffPlan,
    HandoffTask,
    _replace_view,
    _require_live_route,
    effective_hybrid_mode,
    effective_width,
    grant_ruled,
    make_signal_authority_verifier,
    run_live_handoffs,
    web_search_ruled,
    web_search_run,
    with_notes,
)
from deploy_workflow.owners.cpos_cp1_check import cp1_issues as _cp1_issues
from deploy_workflow.owners.cpos_cp1_check import money_unit
from deploy_workflow.owners.cpos_forecast_rows import share as _share
from deploy_workflow.owners.cpos_launch_carry import carry_issues, carry_rule, has_carry_marker
from deploy_workflow.owners.cpos_launch_forecast_check import (
    decline_issues,
    rows_issues,
    rows_marked,
    treatment_issues,
)
from deploy_workflow.owners.cpos_launch_host import (
    ANSWER_NEEDED,
    HOST,
    HOST_ATTEMPTS,
    HOST_MODULES,
    HOST_READING,
    HOST_USING,
    LIVE_READING,
    MODULE_SETS,
    _read_regular_bytes,
    expand_modules,
    for_host,
    host_instruction_pins,
    host_request,
    host_review_lines,
    run_host,
    sibling_prior,
)
from deploy_workflow.owners.cpos_launch_methods import (
    _APPENDIX,
    _SCORE,
    METHODS,
    NOT_ANALYTICAL,
    REGISTER_SCOPE,
    REGISTER_SCOPE_MODULES,
    SCREENING,
    TRIMMED_METHODS,
    has_scope,
    methods_for,
    pathway_method,
    trim_method,
)
from deploy_workflow.owners.cpos_launch_prompts import (
    APPENDIX_HEADING_NOTE,
    BASIS,
    CHART_NOTE_RULE,
    CONFIDENCE_RULE,
    CP0_BLOCK,
    CP1_CHECK_BLOCK,
    CP2_PROSE_SCOPE_BLOCK,
    CP2A_DESIGNATION_CONTRACT,
    CP2A_SCENARIOS_PIN,
    CP2A_SCHEDULED_PART_CONTRACT,
    CP2G_DOWNSIDE_COPY_CONTRACT,
    CP3_DESK_VIEW_BLOCK,
    CP3_MODE_BLOCK,
    CP3_MODE_LABELS,
    CP6A_BLOCK,
    CP8_BLOCK,
    CP8_TRAJECTORY_BLOCK,
    CPDR_PRIVATE_PEERS_BLOCK,
    CPDR_TWO_PASS_BLOCK,
    CURRENCY_RULE,
    DATA_PASSAGE,
    DEEP_DEBATE_BLOCK,
    FORECAST_BLOCK,
    H2_RULE,
    LAYER1_FORECAST_BLOCK,
    LAYER1_FORECAST_CHECK_PIN,
    MAP_TEXT_RULE,
    PEER_PACK_BLOCK,
    PEER_READER_BLOCK,
    PERIOD_REQUIRED_BLOCK,
    PERIOD_TABLE_BLOCK,
    POSTURE_HEADING,
    POSTURES,
    PRESENCE_RULE,
    PROSE_PASSAGES,
    READER_METADATA_PIN,
    READER_METADATA_RULES,
    READER_PERSONA,
    ROUTING_RULES,
    SOURCES_PROVENANCE_CONTRACT,
    SOURCES_RULES,
    STRESS_BLOCK,
    TEST_DISTRESS_BLOCK,
    TEST_SCOPE_PREFIX,
    TRANSPORT_RULES,
    UPSTREAM_SCOPE_NOTE,
    VOICE_RULES,
    _and_list,
    _none_rule,
    _selector,
    cp2_scorecard_block,
    cp2a_pinned_block,
    scoped_cp2_scorecard_block,
    transport_rules,
    voice_rules,
)
from deploy_workflow.owners.cpos_launch_review import _charge_notes, _print_review, _review_lines
from deploy_workflow.owners.cpos_launch_tables import (
    CAPITAL_STRUCTURE_PIN,
    CASH_BRIDGE_PIN,
    CHART_BLOCKS,
    CHART_TABLES,
    CURRENCY_CODES,
    DEBT_RECON,
    DIRECTIONS,
    EDGE_RULES,
    EVENT_COLUMNS,
    EVENT_LANES,
    EVENT_STATUS,
    MAPS,
    MARKET_YIELD_PIN,
    MARKET_YIELD_RULE,
    MONEY,
    NET_DEBT,
    NO_MONEY,
    OWNER_TABLES,
    POST_BS,
    PRO_FORMA,
    RATE_GRID_PIN,
    RATE_GRID_RULE,
    SPLIT_CELLS_PIN,
    UNCONFIRMED_QUOTE_MODULES,
    UNCONFIRMED_QUOTE_RULE,
    OwnerTable,
    _chart_header,
    _chart_route,
    _net_debt_issues,
    _owner_tables,
    _pro_forma_issues,
    chart_issues,
    coverage_instructions,
    coverage_issues,
    coverage_pin,
    market_yield_issues,
    rate_grid_issues,
    split_cell_instructions,
    split_cell_issues,
)
from deploy_workflow.portfolio_workbook import NOT_COLLECTED, PortfolioCheck
from deploy_workflow.portfolio_workbook import check as portfolio_check
from deploy_workflow.portfolio_workbook import instructions as portfolio_instructions
from deploy_workflow.portfolio_workbook import readiness_lines as portfolio_lines
from deploy_workflow.pptx_text import pptx_slides
from deploy_workflow.prose_checks import (
    DATA_MODULES,
    READER_HEADINGS,
    _strip_comments,
    figure_issues,
    findings_sentences,
    gap_severity_issues,
    key_figures_issues,
    lead_issues,
    prose_issues,
    screen_table_issues,
)
from deploy_workflow.research.intake import effective_cutoff
from deploy_workflow.research.weblookup import (
    USER_AGENT_ENV,
    Refused,
    _closes_fence,
    _fence_opener,
    _unwrap_line,
    bare_host_problem,
    usable_user_agent,
)
from deploy_workflow.research.websearch import (
    configured_provider,
    configured_search_depth,
    usable_search_key,
)
from deploy_workflow.run_events import CheckerReason, ReasonedIssue, append_event, stop_fields
from deploy_workflow.run_expectations import (
    Item,
    edges_for,
    expectations,
    guess_kind,
    no_legal_documents,
)
from deploy_workflow.rv_history_pin import RvSnapshotPin
from deploy_workflow.workflow import _put

log = logging.getLogger(__name__)
# Names moved to the cpos_launch_* modules that callers and tests still import from here. Patch
# a moved name in its own module: a patch here does not reach the moved code that reads it.
__all__ = [
    "ANSWER_NEEDED",
    "APPENDIX_HEADING_NOTE",
    "CHART_BLOCKS",
    "CHART_NOTE_RULE",
    "CHART_TABLES",
    "CONFIDENCE_RULE",
    "CP0_BLOCK",
    "CP1_CHECK_BLOCK",
    "CP2_PROSE_SCOPE_BLOCK",
    "CP3_DESK_VIEW_BLOCK",
    "CP3_MODE_BLOCK",
    "CP3_MODE_LABELS",
    "CP6A_BLOCK",
    "CP8_BLOCK",
    "CPDR_PRIVATE_PEERS_BLOCK",
    "CPDR_TWO_PASS_BLOCK",
    "CURRENCY_CODES",
    "CURRENCY_RULE",
    "DATA_PASSAGE",
    "DEBT_RECON",
    "DEEP_DEBATE_BLOCK",
    "DIRECTIONS",
    "EDGE_RULES",
    "EVENT_COLUMNS",
    "EVENT_LANES",
    "EVENT_STATUS",
    "FORECAST_BLOCK",
    "HOST",
    "HOST_ATTEMPTS",
    "HOST_MODULES",
    "HOST_READING",
    "LAYER1_FORECAST_BLOCK",
    "LIVE_READING",
    "MAPS",
    "MAP_TEXT_RULE",
    "METHODS",
    "METHOD_MARK",
    "MODULE_NAMES",
    "MODULE_SETS",
    "MONEY",
    "NET_DEBT",
    "NO_MONEY",
    "OWNER_TABLES",
    "PEER_PACK_BLOCK",
    "PEER_READER_BLOCK",
    "PERIOD_REQUIRED_BLOCK",
    "PERIOD_TABLE_BLOCK",
    "POSTURES",
    "POSTURE_HEADING",
    "POST_BS",
    "PRESENCE_RULE",
    "PROSE_PASSAGES",
    "PRO_FORMA",
    "READER_PERSONA",
    "REGISTER_SCOPE",
    "REGISTER_SCOPE_MODULES",
    "ROUTING_RULES",
    "SOURCES_RULES",
    "STRESS_BLOCK",
    "TRANSPORT_RULES",
    "TRIMMED_METHODS",
    "UPSTREAM_SCOPE_NOTE",
    "VOICE_RULES",
    "_APPENDIX",
    "_SCORE",
    "OwnerTable",
    "_and_list",
    "_charge_notes",
    "_chart_header",
    "_chart_route",
    "_method_file",
    "_net_debt_issues",
    "_none_rule",
    "_owner_tables",
    "_print_review",
    "_pro_forma_issues",
    "_review_lines",
    "_selector",
    "chart_issues",
    "cp2_scorecard_block",
    "expand_modules",
    "for_host",
    "has_scope",
    "host_request",
    "host_review_lines",
    "instructions",
    "method_heading",
    "method_sections",
    "methods_for",
    "pathway_method",
    "pin_rv_history_for_plan",
    "trim_method",
    "without_notes",
]

ROOT = Path(__file__).resolve().parents[3]
LAYER_1_RULING = "docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md"
CREDIT_SCREENING_CAP_RULING = "docs/rulings/2026-11-25-deliverables-and-recommendations.md"
CUSTOM_CAP_RULING = "docs/rulings/2026-11-26-custom-routing.md"
HTML_SUFFIXES = frozenset({".htm", ".html"})
# Converted to text pages, pinned as ``<name>.jsonl``: HTML filings, Word documents and decks.
CONVERTED_SUFFIXES = HTML_SUFFIXES | {".docx", ".pptx"}
PAGE_CHARS = 3000  # cp-os's page for an HTML filing: eight pages per read is at most about 24 KB.
MAX_SLIDE_CHARS = 32_000
SOURCE_SUFFIXES = frozenset(
    {
        ".pdf",
        ".htm",
        ".html",
        ".docx",
        ".pptx",
        ".txt",
        ".md",
        ".xlsx",
        ".csv",
        ".json",
        ".jsonl",
    }
)
FIRST_PAGES = 3  # Pages of each source kept for the offline document guess (page 1 is the cover).
# A source's file name, its first pages and whether any page of it holds readable text.
Cover = tuple[str, tuple[str, ...], bool]
MAX_OUTPUT_TOKENS = 32000  # What the retained live campaigns ran with.
# Anthropic spends thinking tokens out of the same limit: in tdg-proof-snapshot-opus-001 CP-4's
# 7,431 thinking tokens plus its handoff did not fit in 32,000, the turn stopped on max_tokens
# inside write_handoff and the module was lost. Documented model maximum 128,000
# (cases/pilot-fixes/limits.json); handoff.py bounds a request at 64,000.
ANTHROPIC_MAX_OUTPUT_TOKENS = 64000


def output_limit(config: str) -> int:
    """The output limit a launch asks of `config`; the per-call hold is priced from it too.
    The Copilot Anthropic config is not covered: its hold already uses the model maximum."""
    return (
        ANTHROPIC_MAX_OUTPUT_TOKENS
        if CONFIGS[config].provider == "anthropic"
        else MAX_OUTPUT_TOKENS
    )


# Report sections whose registered producer is the Model or nothing: the first module present in
# the run writes them. Everything else uses the section's registered producers. The order follows
# the routes the retained pathway reports actually published.
BLOCK_OWNERS: dict[str, tuple[str, ...]] = {
    "binding-limitations": ("CP-6",),
    "capital-structure": ("CP-4", "CP-3"),
    "compensation-preference": ("CP-3",),
    "covenant-levers": ("CP-4",),
    "credit-view": ("CP-2", "CP-3"),
    "distress-gate": ("CP-2A",),
    "ebitda-adjustments": ("CP-1D",),
    "funding-gap-lme": ("CP-3C", "CP-2G"),
    "historical-performance": ("CP-1D",),
    "instrument-decision": ("CP-3", "CP-6", "CP-4C"),
    "loan-hy-relative-value": ("CP-3",),
    "portfolio-fit": ("CP-3", "CP-6"),
    "portfolio-recommendation": ("CP-6",),
    "recommendation-portfolio-fit": ("CP-3",),
    "restructuring-paths": ("CP-4C",),
    "thesis-catalysts-challenge": ("CP-6",),
    "transaction-summary": ("CP-1A",),
    "watch-items": ("CP-1B",),
}
# CP-8 owns this section and compares two completed deliveries; a single run has nothing to compare.
SECOND_RUN_ONLY = "what-changed"
# A custom run is priced from GPT runs only (owner, 2026-11-26): the two configs the run start
# service launches GPT with, whose per-call hold the estimate is computed with.
CUSTOM_CONFIGS = ("copilot-sol-medium", "copilot-sol-high")
NOT_GPT = "A custom selection is estimated from GPT runs only; choose GPT."


def custom_owned_modules() -> frozenset[str]:
    """The modules that own a block of the custom composition, as `_layout` reads a block's owners.
    A module outside it owns no report section of its own."""
    preset = next(p for p in pathways() if p.id == "custom")
    return frozenset(
        module
        for block_id in preset.blocks
        for module in BLOCK_OWNERS.get(block_id, _spec_of(block_id).producers)
    )


def sent_at_high(
    config: str, high_modules: Sequence[str], ordered: Sequence[str]
) -> frozenset[str]:
    """The planned modules the live run sends at high effort: all of them on a config whose own
    effort is high, else the named ones (`main`'s ``--balanced`` and ``--high-modules``). A host
    session sends nothing at an effort."""
    if config == HOST:
        return frozenset()
    if CONFIGS[config].effort == "high":
        return frozenset(ordered)
    return frozenset(m for m in high_modules if m in ordered)


class LaunchRefused(ValueError):
    """The request cannot start; the message says what to change."""


class LaunchCostRefused(LaunchRefused):
    """A provider limit or reservation prevented preparation."""


class SourceReadRefused(LaunchRefused):
    """A named source could not be read. Only the parser detail can contain other diagnostics."""

    def __init__(self, name: str, detail: str | None = None) -> None:
        self.detail = detail or ""
        if detail is None:
            super().__init__(f"--sources: {name} has no extractable text (scanned image?)")
        else:
            super().__init__(f"--sources: cannot read {name}: {detail}")


def refuse_deactivated(pathway: str) -> None:
    """Refuse a new run of a deactivated pathway. The one refusal every launch entry point calls
    (the command line, the run-start summary and the inbox's submit); `prepare` and the readers of
    past runs do not, so retained runs and the pathway's instructions keep working."""
    if pathway in DEACTIVATED_PATHWAYS:
        raise LaunchRefused(DEACTIVATED_MESSAGE)


@dataclass(frozen=True)
class Prepared:
    directory: Path
    manifest: Path
    plan: HandoffPlan
    layout: MarkdownLayout
    ordered: tuple[str, ...]
    selected_modules: tuple[str, ...]
    ignored: tuple[str, ...]  # Files in the folder that no module can read.
    omitted: tuple[str, ...]  # Pathway report sections this run does not produce.
    hold: Decimal  # What one call of the largest module counts against the cap while in flight.
    documents: tuple[dict[str, Any], ...] = ()  # Each pinned source's guessed kind (offline).
    expectations: tuple[Item, ...] = ()  # What the run is expected to do (offline forecast).
    prior: PriorRun | None = None  # The earlier run CP-8 compares with, when one is listed.
    changes: str = ""  # The one line the run records about that comparison.
    portfolio: PortfolioCheck = NOT_COLLECTED  # The portfolio workbook found and its checks.
    estimate: cpos_custom.Estimate | None = None  # A custom run's estimate and cap; else None.
    sector_rv: srv.SectorRvCheck = srv.NOT_APPLICABLE  # Sector RV Bloomberg check/refresh.
    prior_workspace: Path | None = None
    public_changes: str = ""  # Figure-free comparison note for UI surfaces.

    @property
    def omitted_titles(self) -> tuple[str, ...]:
        """The reader-facing title of each omitted section, from the spec `_layout` reads."""
        return tuple(_spec_of(block_id).title for block_id in self.omitted)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _pptx_page_rows(name: str, raw: bytes) -> bytes:
    """A PowerPoint deck's text as one JSONL row per slide so ``page N`` matches ``Slide N``."""
    slides = pptx_slides(raw)
    if not any(slide.text.strip() for slide in slides):
        return b""
    identity = f"Text of {name}, sha256 {_sha(raw)}.\n"
    rows: list[str] = []
    for slide in slides:
        header = f"Slide {slide.number} [hidden]\n" if slide.hidden else f"Slide {slide.number}\n"
        body = slide.text
        if len(body) > MAX_SLIDE_CHARS:
            omitted = len(body) - MAX_SLIDE_CHARS
            body = f"{body[:MAX_SLIDE_CHARS]}\n[Truncated: {omitted} chars omitted]"
        prefix = identity if slide.number == 1 else ""
        rows.append(json.dumps({"page": slide.number, "text": f"{prefix}{header}{body}"}))
    return "\n".join(rows).encode() + b"\n"


def _html_page_rows(name: str, raw: bytes) -> bytes:
    """An HTML filing's, Word document's or deck's text as the page rows ``_pages`` reads, in
    cp-os's page size (or one row per slide for ``.pptx``) and headed by the file's identity.
    Empty when the file has no text."""
    if name.lower().endswith(".pptx"):
        return _pptx_page_rows(name, raw)
    word = name.lower().endswith(".docx")
    text = docx_text(raw) if word else convert_html(raw).text
    if not text.strip():
        return b""
    pages: list[str] = []
    page = f"{'Text' if word else 'Visible text'} of {name}, sha256 {_sha(raw)}.\n"
    for line in text.splitlines():
        # convert_html runs prose together on one line, so a line alone can exceed many pages.
        for piece in textwrap.wrap(line, PAGE_CHARS - 1, replace_whitespace=False):
            if len(page) + len(piece) + 1 > PAGE_CHARS:
                pages.append(page)
                page = ""
            page += piece + "\n"
    pages.append(page)
    return _page_rows(pages)


def _page_rows(pages: Sequence[str]) -> bytes:
    rows = (json.dumps({"page": n, "text": body}) for n, body in enumerate(pages, 1))
    return "\n".join(rows).encode("utf-8") + b"\n"


def _read_pinned_source_text(directory: Path, rel_name: str, expected_sha: str) -> list[str] | None:
    if not _source_path_parts(rel_name):
        return None
    try:
        raw = read_pinned(directory, f"source-text/{rel_name}", expected_sha)
        rows = [json.loads(line) for line in raw.decode("utf-8").split("\n") if line.strip()]
    except (OSError, LibraryRefused, ValueError, RecursionError):
        return None  # An unreadable or changed extract is a cache miss.
    pages = []
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict) or type(row.get("page")) is not int or row["page"] != number:
            return None
        body = row.get("text")
        if not isinstance(body, str) or "OCR failed:" in body or has_ocr_unavailable_note(body):
            return None
        pages.append(body)
    return pages if any(page.strip() for page in pages) else None


def _source_pages(key: str, readable: bytes, *, is_html: bool, cover_only: bool) -> list[str]:
    """The pages read to accept a file. A PDF's first pages suffice for the run-start page, unless
    they hold no text (a scan): then the pages the launch reads, through the OCR fallback, so the
    page refuses no file the launch would accept."""
    if cover_only and not is_html and readable.startswith(b"%PDF"):
        cover = pdf_cover_pages(readable, limit=FIRST_PAGES)
        if any(page.strip() for page in cover):
            return cover
    return _pages(key, readable)


_DEFAULT_SOURCE_PAGES = _source_pages


@dataclass(frozen=True)
class _PdfStage:
    directory: Path
    held: HandoffPlan | None
    pins_trusted: bool
    converted: dict[str, bytes]
    unpinned_pdfs: frozenset[str]
    expected_pins: Mapping[str, str]


def _pdf_source_pages(name: str, raw: bytes, stage: _PdfStage) -> list[str]:
    relative = f"source-text/{name}"
    held = stage.held
    pin = None if held is None else held.source_text_pins.get(name)
    if held is not None and stage.pins_trusted and pin is not None and pin.path == relative:
        source = held.sources.get(name)
        if (
            source is not None
            and source.sha256 == _sha(raw)
            and (cached := _read_pinned_source_text(stage.directory, name, pin.sha256)) is not None
        ):
            seed_page_cache(name, raw, cached)
            return cached
    pages, ocr_incomplete = pages_with_status(name, raw)
    expected = stage.expected_pins.get(name)
    if expected is None and (held is not None or name in stage.unpinned_pdfs):
        return pages
    rows = _page_rows(pages) if not ocr_incomplete and _source_path_parts(name) else None
    if expected is not None and (
        rows is None or (pin is not None and pin.path != relative) or _sha(rows) != expected
    ):
        raise ValueError(f"cpos_launch: staged PDF source text changed for {name}")
    if rows is not None:
        stage.converted[relative] = rows
    return pages


def _has_readable_text(pages: Sequence[str]) -> bool:
    """Some page holds a character a reader could see: not whitespace and not a control code.
    The launch refuses a file with none of even a non-blank character; this is stricter so that
    bytes such as a 3-byte "PDF" that merely decode as control codes are not counted as text."""
    return any(ch.isprintable() and not ch.isspace() for page in pages for ch in page)


def _folder_entries(folder: Path) -> list[Path]:
    """Everything under ``folder`` in name order. Refuses, naming each, any entry whose resolved
    path leaves the resolved ``folder``, whether or not the launcher would read it."""
    root = Path(os.path.realpath(folder))
    entries = sorted(folder.rglob("*"))
    if outside := [
        path.relative_to(folder).as_posix()
        for path in entries
        if not Path(os.path.realpath(path)).is_relative_to(root)
    ]:
        raise LaunchRefused(
            f"--sources: {', '.join(outside)}: a link leads outside the sources folder; remove "
            "the link, or put a copy of what it points to in the folder"
        )
    return entries


def _refuse_news_pack_alias(path: Path, canonical_pack: Path) -> None:
    if not path.is_symlink():
        return
    target = path.resolve()
    if is_news_pack_reserved(target.as_posix()) or (
        target.exists() and canonical_pack.is_file() and os.path.samefile(target, canonical_pack)
    ):
        raise LaunchRefused(f"--sources: {path.name} links to a reserved news pack file")


def _validate_news_pack_for_run(raw: bytes, run: Run) -> None:
    pack = load_sealed_news_pack(raw)
    if pack["issuer_id"].strip().casefold() != run.issuer_id.strip().casefold():
        raise LaunchRefused("--sources: the news pack was prepared for a different issuer")
    if date.fromisoformat(pack["as_of"]) > run.as_of:
        raise LaunchRefused("--sources: the news pack as-of date is later than the run as-of date")


def _pin_news_pack(
    path: Path,
    name: str,
    *,
    host: bool,
    converted: dict[str, bytes],
    pinned: dict[str, HandoffInput],
) -> None:
    if path.is_symlink():
        raise LaunchRefused(f"--sources: {name} must not be a symbolic link")
    if host and (not name.isprintable() or not os.path.realpath(path).isprintable()):
        raise LaunchRefused(f"--sources: {name!r} has a character that is not printable")
    raw = path.read_bytes()
    try:
        load_sealed_news_pack(raw)
    except (ValueError, TypeError) as error:
        raise LaunchRefused(f"--sources: cannot read {name}: {error}") from error
    converted[f"inputs/{NEWS_PACK_SEALED_NAME}"] = raw
    pinned[NEWS_PACK_SEALED_NAME] = HandoffInput(
        path=f"inputs/{NEWS_PACK_SEALED_NAME}", sha256=_sha(raw)
    )


def _pin_one_issuer_file(
    path: Path,
    name: str,
    *,
    host: bool,
    origins: dict[str, str],
    read_pages: Callable[[str, bytes, bool], list[str]],
) -> tuple[str, bytes, tuple[str, ...], bool, bool, int]:
    if host and (not name.isprintable() or not os.path.realpath(path).isprintable()):
        # A host session reads both the source name and its resolved path in the request block:
        # a line break or control character in either could forge a line of it.
        raise LaunchRefused(f"--sources: {name!r} has a character that is not printable")
    if not _source_path_parts(name):
        raise LaunchRefused(
            f"--sources: {name!r} has an unsupported path character; rename the file"
        )
    raw = path.read_bytes()
    is_html = path.suffix.lower() in CONVERTED_SUFFIXES
    key = f"{name}.jsonl" if is_html else name
    if key in origins:  # An HTML filing's text is pinned as `<name>.jsonl`, a real file name.
        raise LaunchRefused(
            f"--sources: {origins[key]} and {name} would both be source {key}; rename or remove one"
        )
    origins[key] = name
    try:
        readable = _html_page_rows(name, raw) if is_html else raw
        pages = read_pages(key, readable, is_html)
    except Exception as error:  # Any parser failure refuses, naming the file.
        raise SourceReadRefused(name, str(error)) from error
    if not any(page.strip() for page in pages):
        raise SourceReadRefused(name)
    return (
        key,
        (readable if is_html else raw),
        tuple(pages[:FIRST_PAGES]),
        _has_readable_text(pages),
        is_html,
        len(pages),
    )


class _IssuerFileOptions(TypedDict, total=False):
    page_counts: dict[str, tuple[str, int]]
    cover_only: bool
    host: bool
    unpinned_pdfs: frozenset[str]
    pinned_pdfs: Mapping[str, str]


def _pdf_stage(
    directory: Path, converted: dict[str, bytes], options: _IssuerFileOptions
) -> _PdfStage:
    cover_only = options.get("cover_only", False)
    held = None if cover_only else _held_manifest(directory)
    unpinned = options.get("unpinned_pdfs", frozenset())
    expected = dict(options.get("pinned_pdfs", {}))
    if held is not None:
        expected = {name: pin.sha256 for name, pin in held.source_text_pins.items()}
    elif not cover_only:
        staged_unpinned, staged_pins = _staged_pdf_pins(directory)
        unpinned |= staged_unpinned
        for name, digest in staged_pins.items():
            if expected.setdefault(name, digest) != digest:
                raise LaunchRefused(f"conflicting staged source text pin for {name}")
        if conflicts := unpinned.intersection(expected):
            raise LaunchRefused(f"conflicting staged source text pin for {min(conflicts)}")
    return _PdfStage(
        directory, held, _resume_pins_trusted(directory, held), converted, unpinned, expected
    )


def _issuer_files(
    folder: Path, context: Path, directory: Path, **options: Unpack[_IssuerFileOptions]
) -> tuple[dict[str, HandoffInput], dict[str, bytes], tuple[str, ...], dict[str, Cover]]:
    """Every readable file in ``folder``, the converted texts to write, the files left out and each
    pinned source's name and first pages (for the offline document guess). A
    file a module could not read stops the launch here, because the same failure during a run
    would come after the module was marked as started and could not be resumed."""
    if not folder.is_dir():
        raise LaunchRefused(f"--sources {folder}: not a folder")
    cover_only, host = options.get("cover_only", False), options.get("host", False)
    pinned: dict[str, HandoffInput] = {}
    converted: dict[str, bytes] = {}
    ignored: list[str] = []
    origins: dict[str, str] = {}
    covers: dict[str, Cover] = {}
    pdf_stage = _pdf_stage(directory, converted, options)

    def read_pages(key: str, raw: bytes, is_html: bool) -> list[str]:
        if (
            not (cover_only or is_html)
            and raw.startswith(b"%PDF")
            and _source_pages is _DEFAULT_SOURCE_PAGES
        ):
            return _pdf_source_pages(key, raw, pdf_stage)
        return _source_pages(key, raw, is_html=is_html, cover_only=cover_only)

    for path in _folder_entries(folder):
        name = path.relative_to(folder).as_posix()
        parts = path.relative_to(folder).parts
        _refuse_news_pack_alias(path, folder / NEWS_PACK_FILENAME)
        if any(part.startswith(".") for part in parts) or not path.is_file() or path == context:
            continue
        if name == NEWS_PACK_FILENAME:
            _pin_news_pack(path, name, host=host, converted=converted, pinned=pinned)
            continue
        if is_news_pack_reserved(name):
            raise LaunchRefused(f"--sources: {name} is a reserved news pack filename")
        # "~$" marks Office's lock file beside a document someone has open.
        if path.suffix.lower() not in SOURCE_SUFFIXES or any(
            p.startswith(("_", "~$")) for p in parts
        ):
            ignored.append(name)
            continue
        key, data, first_pages, readable_text, is_html, page_count = _pin_one_issuer_file(
            path, name, host=host, origins=origins, read_pages=read_pages
        )
        covers[key] = (name, first_pages, readable_text)
        if is_html:
            converted[f"source-text/{key}"] = data
            pinned[key] = HandoffInput(path=f"source-text/{key}", sha256=_sha(data))
        else:
            pinned[key] = HandoffInput(path=os.path.relpath(path, directory), sha256=_sha(data))
        if not cover_only and "page_counts" in options:
            options["page_counts"][key] = (pinned[key].sha256, page_count)
    if not covers:
        raise LaunchRefused(f"--sources {folder}: no readable issuer file")
    return pinned, converted, tuple(ignored), covers


def _source_text_pins(
    pinned: Mapping[str, HandoffInput], converted: Mapping[str, bytes], held: HandoffPlan | None
) -> dict[str, HandoffInput]:
    if held is not None:
        return dict(held.source_text_pins)
    # Existing document conversions are themselves source pins; PDFs have a separate text pin.
    return {
        name: HandoffInput(path=relative, sha256=_sha(converted[relative]))
        for name, source in pinned.items()
        if (relative := f"source-text/{name}") in converted and source.path != relative
    }


@dataclass(frozen=True)
class Reading:
    documents: tuple[dict[str, Any], ...]  # Each pinned source's guess, as Prepared.documents.
    ignored: tuple[str, ...]  # Names the launcher skips without reading.
    sector_rv: srv.SectorRvCheck = srv.NOT_APPLICABLE
    unread: tuple[str, ...] = ()  # Sources (as in ``documents``) from which no readable text came.


def _documents(
    covers: dict[str, Any],
) -> tuple[dict[str, Any], tuple[dict[str, Any], ...]]:
    """Each source's guess, and the same guesses as ``Prepared.documents`` rows."""
    guesses = {key: guess_kind(name, pages) for key, (name, pages, _) in covers.items()}
    rows = tuple(
        {
            "source": key,
            "kind": g.kind,
            "signal": g.signal,
            "executed": g.executed,
            "period_end": g.period_end,
        }
        for key, g in guesses.items()
    )
    return guesses, rows


def _portfolio_files(
    pinned: Mapping[str, HandoffInput], folder: Path, suffixes: tuple[str, ...] = (".xlsx", ".csv")
) -> dict[str, bytes]:
    """The bytes of each pinned `.xlsx` and `.csv` source (its name is its path in the issuer
    folder), as pinned: a file changed since it was hashed refuses the launch rather than be
    checked in a state the run would not read."""
    found: dict[str, bytes] = {}
    for name, pin in pinned.items():
        if name.lower().endswith(suffixes):
            raw = (folder / name).read_bytes()
            if _sha(raw) != pin.sha256:
                raise LaunchRefused(f"--sources: {name} changed while it was read; try again")
            found[name] = raw
    return found


def _verify_resume_snapshot(directory: Path, receipt: srv.RefreshReceipt) -> bytes:
    if receipt.snapshot_sha256 is None:
        raise LaunchRefused(
            f"--out {directory}: {srv.RECEIPT_FILENAME} has refreshed status without "
            f"snapshot_sha256 for {receipt.source_name}"
        )
    snap_path = directory / "inputs" / receipt.snapshot_sha256
    if snap_path.is_symlink() or not snap_path.is_file():
        raise LaunchRefused(
            f"--out {directory}: pinned Sector RV snapshot for {receipt.source_name} is missing"
        )
    snap_bytes = snap_path.read_bytes()
    if _sha(snap_bytes) != receipt.snapshot_sha256:
        raise LaunchRefused(
            f"--out {directory}: pinned Sector RV snapshot for {receipt.source_name} was "
            "tampered with (sha256 mismatch)"
        )
    return snap_bytes


def _verify_resume_receipt(
    directory: Path,
    receipt: srv.RefreshReceipt,
    book: srv.InspectedWorkbook,
    *,
    refresh_rv: bool,
) -> bytes | None:
    if receipt.original_sha256 != book.original_sha256:
        raise LaunchRefused(
            f"--out {directory}: Sector RV source {book.source_name} changed since this run started"
        )
    if receipt.status == "refreshed":
        return _verify_resume_snapshot(directory, receipt)
    if receipt.status == "not_applicable" and book.has_bloomberg_formulas and refresh_rv:
        raise LaunchRefused(
            f"--out {directory}: run folder was prepared offline without refreshing "
            f"formula-bearing Sector RV workbook {receipt.source_name}; choose a new --out"
        )
    if receipt.status == "replay_fixture" and book.has_bloomberg_formulas:
        raise LaunchRefused(
            f"--out {directory}: {srv.RECEIPT_FILENAME} marks formula-bearing "
            f"{receipt.source_name} as replay_fixture"
        )
    return None


def _resume_sector_rv(
    directory: Path, inspection: srv.SectorRvInspection, *, refresh_rv: bool
) -> srv.SectorRvCheck:
    receipt_path = directory / srv.RECEIPT_FILENAME
    if not (receipt_path.exists() or receipt_path.is_symlink()):
        if not inspection.workbooks:
            return inspection.as_check()
        if refresh_rv and any(book.has_bloomberg_formulas for book in inspection.workbooks):
            raise LaunchRefused(
                f"--out {directory}: run folder was prepared offline without a "
                f"{srv.RECEIPT_FILENAME} receipt for formula-bearing Sector RV workbook; "
                "choose a new --out"
            )
        return inspection.as_check()
    try:
        case_kind, configured, receipts = srv.load_receipt_document(receipt_path)
    except (ValueError, TypeError) as error:
        raise LaunchRefused(f"--out {directory}: invalid {srv.RECEIPT_FILENAME}: {error}") from None
    by_name = {book.source_name: book for book in inspection.workbooks}
    snapshots: dict[str, bytes] = {}
    seen: set[str] = set()
    for receipt in receipts:
        if receipt.source_name in seen:
            raise LaunchRefused(
                f"--out {directory}: duplicate entry for {receipt.source_name} in "
                f"{srv.RECEIPT_FILENAME}"
            )
        seen.add(receipt.source_name)
        book = by_name.get(receipt.source_name)
        if book is None:
            raise LaunchRefused(
                f"--out {directory}: {srv.RECEIPT_FILENAME} names {receipt.source_name}, which is "
                "not a Sector RV workbook in the source folder"
            )
        if (
            snap_bytes := _verify_resume_receipt(directory, receipt, book, refresh_rv=refresh_rv)
        ) is not None:
            snapshots[receipt.source_name] = snap_bytes
    if seen != set(by_name):
        raise LaunchRefused(
            f"--out {directory}: {srv.RECEIPT_FILENAME} is missing Sector RV workbooks from the "
            "source folder"
        )
    if not receipts:
        return inspection.as_check()
    return srv.SectorRvCheck(
        refused=inspection.refused,
        workbooks=receipts,
        snapshots=MappingProxyType(snapshots),
        case_kind=case_kind,
        refresh_configured=configured,
    )


def _sector_rv_check(  # noqa: PLR0913 - explicit run and refresher inputs
    directory: Path,
    held: HandoffPlan | None,
    table_sources: Mapping[str, bytes],
    run: Run,
    *,
    refresh_rv: bool,
    rv_refresher: srv.SectorRvRefresher | None,
    rv_cache: list[srv.SectorRvCheck] | None = None,
) -> srv.SectorRvCheck:
    if rv_cache:
        return rv_cache[0]
    xlsx_sources = {
        name: raw for name, raw in table_sources.items() if name.lower().endswith(".xlsx")
    }
    should_refresh = refresh_rv and (run.case_kind != "synthetic" or rv_refresher is not None)
    try:
        if held is not None:
            configured = srv.is_refresh_configured(os.environ)
            inspection = srv.inspect_sources(
                xlsx_sources, case_kind=run.case_kind, refresh_configured=configured
            )
            result = _resume_sector_rv(directory, inspection, refresh_rv=should_refresh)
        elif should_refresh:
            result = srv.prepare_sources(
                xlsx_sources,
                run_id=run.run_id,
                as_of=run.as_of.isoformat(),
                case_kind=run.case_kind,
                refresher=rv_refresher,
            )
        else:
            configured = (
                srv.is_refresh_configured(os.environ)
                if rv_refresher is None
                else not srv.is_unconfigured(rv_refresher)
            )
            result = srv.inspect_sources(
                xlsx_sources, case_kind=run.case_kind, refresh_configured=configured
            ).as_check()
    except ValueError as error:
        if isinstance(error, LaunchRefused):
            raise
        raise LaunchRefused(f"--sources: invalid Sector RV workbook: {error}") from None
    if rv_cache is not None:
        rv_cache.append(result)
    return result


def _apply_sector_rv(
    pinned: dict[str, HandoffInput],
    covers: dict[str, Cover],
    sector_rv: srv.SectorRvCheck,
) -> dict[str, bytes]:
    staged: dict[str, bytes] = {}
    for receipt in sector_rv.workbooks:
        if receipt.status == "refreshed" and receipt.snapshot_sha256 is not None:
            snap_bytes = sector_rv.snapshots[receipt.source_name]
            rel_path = f"inputs/{receipt.snapshot_sha256}"
            pinned[receipt.source_name] = HandoffInput(
                path=rel_path, sha256=receipt.snapshot_sha256
            )
            staged[rel_path] = snap_bytes
            snap_pages = _pages(receipt.source_name, snap_bytes)
            covers[receipt.source_name] = (
                receipt.source_name,
                tuple(snap_pages[:FIRST_PAGES]),
                _has_readable_text(snap_pages),
            )
        elif receipt.status == "failed":
            pinned.pop(receipt.source_name, None)
            covers.pop(receipt.source_name, None)
    if not covers:
        failed_reasons = "; ".join(
            f"{r.source_name}: {r.reason or 'refresh failed'}"
            for r in sector_rv.workbooks
            if r.status == "failed"
        )
        raise LaunchRefused(
            f"Sector RV Bloomberg refresh failed ({failed_reasons}) and no other issuer source "
            "remains"
        )
    return staged


def read_documents(folder: Path) -> Reading:
    """What the launcher makes of each file in ``folder``, before any context exists.

    Writes nothing; refuses a folder or file the launcher would refuse, with the launcher's own
    text. For PDFs it checks the PDF structure and reads the cover pages (continuing to the first
    non-empty page if leading pages are blank); full page-by-page validation runs at ``prepare()``.
    """
    source = Path(folder).expanduser().resolve()
    pinned, _, ignored, covers = _issuer_files(
        source, source.parent / ".no-context", source.parent, cover_only=True
    )
    try:
        inspection = srv.inspect_sources(
            _portfolio_files(pinned, source, (".xlsx",)),
            case_kind="",
            refresh_configured=srv.is_refresh_configured(os.environ),
        )
    except (OSError, ValueError) as error:
        raise LaunchRefused(f"--sources: cannot inspect Sector RV workbook: {error}") from error
    unread = tuple(key for key, (_, _, text_read) in covers.items() if not text_read)
    return Reading(_documents(covers)[1], ignored, inspection.as_check(), unread)


HTML_MODEL_SCOPE = "The HTML Model and calculation JSON are not published by this launcher."
LAYER1_FORECAST_SCOPE = (
    "The HTML Model is not published by this launcher. A forecast table is published with the "
    "issuer report in the library when the CP-1 handoff's run-rate inputs block validates; it "
    "comes from the financial foundation's run-rate figures, with no cases and no stress, and "
    "is better with CP-2G. Python computes its figures from the inputs the handoff states, and "
    "the inputs are not independently reviewed."
)
FORECAST_SCOPE = (
    "The HTML Model is not published by this launcher. A forecast table is published with the "
    "issuer report in the library when the CP-2G handoff's inputs block validates; Python "
    "computes its figures from the inputs the handoff states, and the inputs are not "
    "independently reviewed."
)


def _layout(
    run: Run, ordered: tuple[str, ...], config: str, *, forecast: bool, context: RunContext
) -> tuple[MarkdownLayout, tuple[str, ...]]:
    preset = next(p for p in pathways() if p.id == run.pathway)
    routes: list[MarkdownRoute] = []
    omitted: list[str] = []
    # With no legal documents CP-4 stops at its source gate (`checker`), so a block that lists a
    # later owner present in the run goes to that owner (owner, 2026-11-16: capital-structure).
    gated = no_legal_documents(context)
    for block_id in preset.blocks:
        spec = _spec_of(block_id)
        present = [
            m
            for m in BLOCK_OWNERS.get(block_id, spec.producers)
            if m in ordered
            and cpos_launch_methods.owns_report_block(m, block_id, run.phase_selection)
        ]
        if gated and "CP-4" in present[:-1]:
            present.remove("CP-4")
        owner = next(iter(present), None)
        if owner == "CP-1" and block_id in CHART_BLOCKS:
            routes += [_chart_route(block_id, figure) for figure in STRIP_FIGURES[block_id]]
            continue
        if block_id == SECOND_RUN_ONLY:  # CP-8's handoff is delivered whole, not routed here
            if "CP-8" not in ordered:
                omitted.append(block_id)
            continue
        if owner is None or spec.kind == "chart":
            omitted.append(block_id)
            continue
        routes.append(
            MarkdownRoute(
                module_id=owner,
                heading=spec.title,
                kind="prose" if spec.kind == "prose" else "table",
                block_id=block_id,
            )
        )
    if not routes:
        raise LaunchRefused(
            f"--modules {' '.join(ordered)}: fills no {preset.title} report section"
        )
    scope = (
        f"User-launched {preset.title} run for {run.issuer_name} as of {run.as_of}, using "
        f"{HOST_USING if config == HOST else config} on the selected issuer folder. Automated "
        "checks cover handoff structure, issuer and date anchors, source and upstream references "
        "and issuer-report section selectors; analytical "
        "accuracy has not been independently reviewed. "
        + (
            HTML_MODEL_SCOPE
            if not forecast
            else FORECAST_SCOPE
            if "CP-2G" in ordered
            else LAYER1_FORECAST_SCOPE
        )
        + (
            " " + " ".join(cpos_launch_methods.scope_label(p) for p in run.phase_selection.values())
            if run.phase_selection
            else ""
        )
        + f" Sections not produced: {', '.join(omitted) or 'none'}."
        + (DELIVERED_WHOLE if "CP-8" in ordered else "")
    )
    layout = MarkdownLayout(
        blocks=tuple(dict.fromkeys(r.block_id for r in routes)),
        routes=tuple(routes),
        scope=scope,
        title=f"{run.issuer_name} — {preset.title}",
        issuer_aliases=tuple(a for a in context.identity.aliases if a.strip()),
        front=(),
    )
    return layout, tuple(omitted)


def method_sections(module: str, pathway: str | None = None) -> list[tuple[str, str]]:
    return [
        (name, cpos_launch_methods.read_method_section(name, _method_file))
        for name in methods_for(module, pathway)
    ]


def method_text(module: str, pathway: str | None = None, phases: tuple[str, ...] = ()) -> str:
    """The method block exactly as a module's instructions carry it: each selected section under
    a heading that names it and the sha256 of its whole text, and, for a module in
    `TRIMMED_METHODS`, without the block's repeats (`trim_method`)."""
    return _base_method_text(module, pathway, phases, _sections_fn=method_sections)


def _scoped_sections(
    module: str, pathway: str | None, phases: tuple[str, ...]
) -> list[tuple[str, str]]:
    return _base_scoped_sections(module, pathway, phases, _sections_fn=method_sections)


def register_scope(module: str, pathway: str | None = None, phases: tuple[str, ...] = ()) -> str:
    """The registers a module's scope section says not to write, as the section names them
    (`<id> <title>; <id> <title>`); empty when the section cuts none."""
    section = dict(_scoped_sections(module, pathway, phases))[f"{REGISTER_SCOPE} § {module}"]
    return cpos_launch_methods.scope_cuts(section)


# The routing registers each module's scope section names (ROUTING_RULES tells it not to write
# them); the presence check never requires them. Per module: ids collide across modules.
ROUTING_REGISTERS = (
    ("CP-0", ("T7", "T8")),
    ("CP-1A", ("T2D.10", "downstream_readiness")),
    ("CP-2A", ("T2B.8", "T5.6")),
)
_REQUIRED_KEY = re.compile(r"^(\s*)- \*\*required_register_ids\*\*:(.*)$")
_REGISTER_ID = re.compile(r"[A-Za-z]\w*(?:\.\w+)*")
_MISSING_REGISTERS = (
    "Missing registers: {ids}. The method requires each of them and CP-OS does not cut them. "
    "Write each as its own register: a `###` heading that starts with its id (`### {first} - "
    "<title>`, the id may be in bold or backticks) or a `<!-- table-id: ... {first} -->` tag above "
    "its table. A register with nothing to "
    "report is still written, with one row `Not supplied: <reason>` (or the method's own "
    "placeholder row), never left out. A module that stops at its gate says so with "
    "`module_status: Blocked` in the front matter and writes the gate register only; it is not "
    "asked for the others."
)


def _listed_ids(lines: list[str]) -> list[str]:
    """The ids of every `required_register_ids` entry in a method file, in order (the entry is
    one `;` line or, as `structured below`, the deeper bullets under it)."""
    ids: list[str] = []
    for number, line in enumerate(lines):
        key = _REQUIRED_KEY.match(line)
        if not key:
            continue
        body = [key[2]]
        for later in lines[number + 1 :]:
            if not later.lstrip().startswith("- ") or len(later) - len(later.lstrip()) <= len(
                key[1]
            ):
                break
            body.append(later.lstrip()[2:])
        ids += [p.strip() for p in ";".join(body).split(";")]
    return [i for i in ids if _REGISTER_ID.fullmatch(i) and i != "none"]


def required_registers(
    module: str,
    pathway: str | None = None,
    phases: tuple[str, ...] = (),
    *,
    scope: tuple[str, str] | None = None,
) -> tuple[str, ...]:
    """The registers a module's handoff must carry: the method's `required_register_ids` (CP-0:
    less what CP0_BLOCK says the launcher did), less the module's scope section and the routing
    registers. Derived from the method text the module is sent in ``pathway``; empty outside the
    fifteen scoped modules and the modules with a pathway-specific method (`PATHWAY_METHODS`)."""
    pinned = scope if scope is not None else cpos_launch_methods.active_scope_cuts(module)
    return _required_registers(module, pathway, phases, pinned)


@functools.cache
def _required_registers(
    module: str, pathway: str | None, phases: tuple[str, ...], scope: tuple[str, str] | None
) -> tuple[str, ...]:
    scoped = has_scope(module, pathway)
    if not (scoped or phases):
        return ()
    listed: list[str] = []
    for name, text in _scoped_sections(module, pathway, phases):
        if not name.startswith(REGISTER_SCOPE):
            listed += _listed_ids(text.split("\n"))
    cuts = (
        scope[1] if scope is not None else register_scope(module, pathway, phases) if scoped else ""
    )
    out = {part.strip().split(" ")[0] for part in cuts.split(";")}
    if module == "CP-0":
        launcher = re.search(r"Do not write the registers ([^.]*)\.", CP0_BLOCK)
        if launcher is None:
            raise ValueError("CP0_BLOCK no longer says which registers the launcher made")
        out |= set(re.findall(r"\bP\d+\b", launcher[1]))
    out |= set(dict(ROUTING_REGISTERS).get(module, ()))
    return tuple(dict.fromkeys(i for i in listed if i not in out))


def _blocked_at_gate(text: str) -> bool:
    """`module_status: Blocked` in the front matter: the method's own stop ("Module Status =
    Blocked, STOP"); the retained CP-4 handoff writes its source gate and nothing else. One rule
    with the method-script checks (`method_scripts.blocked`)."""
    return method_scripts.blocked(text)


def _has_register(text: str, ident: str) -> bool:
    """A `###` heading that starts with the id (optionally after a number such as `1.`, and the id
    in bold or backticks), or with a list of ids that includes it, or a `<!-- table-id: ... -->` tag
    whose last part is the id. Each id in the list is id-shaped (a dotted id, a bare `T1`/`P3`, a
    snake_case slug): a prose word before it makes the heading another register's (`Table T2.1:`
    stays refused). An id in a table cell or mid-heading is a citation, not the register."""
    body = "\n".join(method_scripts._unfenced(text))
    return method_scripts.launcher_register_start(ident).search(body) is not None


def _register_text(text: str, module: str) -> str:
    """Only register headings and table-id lines outside code fences and multiline HTML comments."""
    fence = None
    comment_line = 0
    shown: list[str] = []
    for number, line in enumerate(physical_lines(text), 1):
        if fence is not None:
            if _closes_fence(line, fence):
                fence = None
            continue
        if comment_line:
            _, closed, line = line.partition("-->")
            if not closed:
                continue
            refuse_structural_tail(line, number, module)
            comment_line = 0
        if (fence := _fence_opener(line)) is not None:
            continue
        if (start := comment_opener(line)) is not None:
            comment_line = number
            line = line[:start]
        if line.startswith(("#", "<!-- table-id: ")):
            shown.append(line)
    if comment_line:
        raise ValueError(
            f"{module}: the HTML comment opened on line {comment_line} is never closed by -->"
        )
    return "\n".join(shown)


def register_issues(
    module: str,
    text: str,
    pathway: str | None = None,
    phases: tuple[str, ...] = (),
    *,
    instructions: bytes = b"",
) -> tuple[str, ...]:
    """One issue naming every in-scope required register the handoff lacks; none for a module
    outside the fifteen scoped modules (and a pathway's own scoped method) or one blocked at its
    gate. A register's body is not judged. A scoped output cannot add an omitted phase register."""
    scope = cpos_launch_methods.pinned_scope_cuts(module, instructions)
    required = required_registers(module, pathway, phases, scope=scope)
    if not (required or phases):
        return ()
    try:
        visible = _register_text(text, module)
    except ValueError as error:
        return (str(error),)
    outside = _outside_phase_registers(module, visible, phases)
    if not required or _blocked_at_gate(text):
        return outside
    missing = [i for i in required if not _has_register(visible, i)]
    if not missing:
        return outside
    return (_MISSING_REGISTERS.format(ids=", ".join(missing), first=missing[0]), *outside)


def _outside_phase_registers(module: str, text: str, phases: tuple[str, ...]) -> tuple[str, ...]:
    """An unticked phase's table is analytically outside the approved scope."""
    omitted = cpos_launch_methods.omitted_phases(module, phases) if phases else set()
    if not omitted:
        return ()
    declared = next((m.table_ids for m in modules() if m.module_id == module), ())
    outside = [
        ident
        for ident in declared
        if cpos_launch_methods.register_matches(ident, omitted) and _has_register(text, ident)
    ]
    return (f"Registers outside this analysis scope: {', '.join(outside)}.",) if outside else ()


_POSTURE = re.compile(rf"Final Sizing Posture: (?:{'|'.join(map(re.escape, POSTURES))})(?![\w-])")


def posture_issues(module: str, text: str) -> tuple[str, ...]:
    """CP-6's portfolio debate decision (`CP6A_BLOCK`): a `### Portfolio posture` section under
    `## Findings` whose first sentence is the method's `Final Sizing Posture: <posture>`
    formulation with one of its six postures, read with Markdown emphasis removed. None for any
    other module or a blocked CP-6."""
    if module != "CP-6" or _blocked_at_gate(text):
        return ()
    lines = findings_sentences(text, POSTURE_HEADING)
    if not lines:
        missing = (
            "Write the portfolio debate's posture, binding constraint and memo under "
            f"`### {POSTURE_HEADING}` in `## Findings`, after `### Limitations`."
        )
        return (missing,)
    if not _POSTURE.match(re.sub(r"[*_`]", "", lines[0]).lstrip()):  # emphasis is not wording
        unstated = (
            f"Start `### {POSTURE_HEADING}` with the method's formulation `Final Sizing Posture: "
            f"<posture>.`, the posture one of {', '.join(POSTURES)}."
        )
        return (unstated,)
    return ()


def screen_issues(module: str, text: str, pathway: str | None) -> tuple[str, ...]:
    """CP-L10's five reader tables in a credit screening (`SCREEN_TITLES`, header `SCREEN_HEADER`);
    none for any other module or pathway, or a module blocked at its gate."""
    if (pathway, module) != SCREENING or _blocked_at_gate(text):
        return ()
    return screen_table_issues(text)


def scorecard_issues(module: str, text: str) -> tuple[str, ...]:
    """CP-2's credit scorecard (`cp2_scorecard_block`): one issue listing every fault of its
    T2.13 and T2.14 registers, a missing register included, and how to head them. None for any
    other module or a blocked CP-2."""
    if module != "CP-2" or _blocked_at_gate(text):
        return ()
    faults = scorecard_faults(text)
    if not faults:
        return ()
    return (f"Credit scorecard registers: {' '.join(faults)} {SCORECARD_PLACEMENT}",)


def upstream_scope_note(
    ordered: Sequence[str], phase_selection: Mapping[str, tuple[str, ...]] | None = None
) -> str:
    """What CP-5 is told about the handoffs it audits: the registers each module of the run planned
    before it was told not to write. Empty when the run has no CP-5 or none of them has a scope
    section."""
    if "CP-5" not in ordered:
        return ""
    upstream = ordered[: ordered.index("CP-5")]
    lines = [
        f"- {m}: {cut}."
        for m in upstream
        if m in REGISTER_SCOPE_MODULES
        if (cut := register_scope(m, phases=(phase_selection or {}).get(m, ())))
    ]
    lines += [
        f"- {m}: {cpos_launch_methods.scope_label(phases)} Work outside this scope is not expected."
        for m, phases in (phase_selection or {}).items()
        if m in upstream
    ]
    return UPSTREAM_SCOPE_NOTE.format(lines="\n".join(lines)) if lines else ""


def _instructions(
    run: Run,
    module: str,
    routes: Sequence[MarkdownRoute],
    *,
    # CP-4's source gate reads its legal documents; Plan 3 (Primary scope) will read its run type.
    context: RunContext,
) -> bytes:
    return instructions(run, module, routes, context=context)


def instructions(
    run: Run,
    module: str,
    routes: Sequence[MarkdownRoute] = (),
    *,
    context: RunContext | None = None,
) -> bytes:
    """Assemble a module prompt, including report selectors when routes are supplied."""
    if module == "CP-4" and context is None:
        raise ValueError("CP-4 instructions require the run context")
    asked: list[MarkdownRoute | OwnerTable] = [r for r in routes if r.module_id == module]
    # A report selector named like a reader passage (CP-2's `Key findings`) is that passage: it
    # is written once, as the passage, or the section would repeat and delivery would refuse it.
    named = [r.heading for r in asked if r.heading in READER_HEADINGS]
    asked = [r for r in asked if r.heading not in named]
    phases = run.phase_selection.get(module, ())
    owed = _owner_tables(module, routes, run.pathway, phases)
    selectors = "\n".join(_selector(r) for r in (*asked, *owed))
    if named:
        selectors += (
            f"\n- {', '.join(f'`### {h}`' for h in named)}: the reader passage of that name is "
            "this report selector; write it once, not twice, and write it even if this module is "
            "blocked (state that nothing is assessable)."
        )
    first, shared, rest = selectors.partition(EDGE_RULES)
    selectors = first + shared + rest.replace(EDGE_RULES, "")
    methods = methods_for(module, run.pathway)
    method = (
        method_text(module, run.pathway, phases) if phases else method_text(module, run.pathway)
    )
    scope = (
        f"Custom method scope: {', '.join(phases)} with the parent core. These sections alone "
        "define the analytical work, even where legacy text refers to every phase. Do not "
        "perform or write registers for any omitted phase. Same run only: use this run's parent "
        "core and supplied handoffs. In `## Request`, include this standalone line exactly:\n"
        f"{cpos_launch_methods.scope_label(phases)}\n\n"
        if phases
        else ""
    )
    return (
        f"# {module} for {run.issuer_name} ({run.issuer_id}), as of {run.as_of}\n\n"
        f"Pathway: {run.pathway}. Run the complete selected method below on the supplied sources "
        "and current handoffs. Markdown overrides JSON, typed-ID, connector and fact-chip "
        "mechanics. Keep every analytical duty. Method issuers are examples, never evidence.\n\n"
        f"Source `{CONTEXT_SOURCE_ID}` gives dated run settings and inputs, never issuer evidence. "
        "A blank input is missing.\n\n"
        + (
            f"{_SOURCE_GATE}\n\n"
            if module == "CP-4" and context is not None and no_legal_documents(context)
            else ""
        )
        + LIVE_READING
        + transport_rules(module)
        + ROUTING_RULES
        + scope
        + (PRESENCE_RULE if phases or has_scope(module, run.pathway) else "")
        + "A handoff is rejected unless it does all of this:\n"
        f"- name {run.issuer_name} in `## Request`, and state the as-of date {run.as_of} there;\n"
        "- list each issuer source it relied on in `## Sources`, naming the exact file and its "
        "sha256;\n"
        "- list each supplied handoff in `## Sources`, with its module and exact sha256.\n\n"
        + SOURCES_RULES
        + READER_PERSONA
        + (DATA_PASSAGE if module in DATA_MODULES else PROSE_PASSAGES)
        + (APPENDIX_HEADING_NOTE if _APPENDIX in methods else "")
        + voice_rules(run.pathway)
        + READER_METADATA_RULES
        + coverage_instructions(module, phases)
        + split_cell_instructions(module, phases)
        + (RATE_GRID_RULE if module == "CP-2E" else "")
        + (MARKET_YIELD_RULE if module == "CP-3D" else "")
        + (UNCONFIRMED_QUOTE_RULE if module in UNCONFIRMED_QUOTE_MODULES else "")
        + (CHART_NOTE_RULE if "### Chart data:" in selectors else "")
        + (MAP_TEXT_RULE if "### Map:" in selectors else "")
        + (CONFIDENCE_RULE if _SCORE in methods else "")
        + (
            "Report selectors, each exactly once in `## Findings` under the exact headings, "
            f"place report content only:\n"
            f"{selectors}\n\n"
            if selectors
            else ""
        )
        + H2_RULE
        + carry_rule(module)
        + (BASIS if module in {"CP-2", "CP-2A", "CP-2D", "CP-3C", "CP-6"} else "")
        + f"{METHOD_MARK}{method}\n"
    ).encode()


def pathway_modules(settings: RunContext) -> tuple[str, ...]:
    """A pathway's analytical modules: its preset less the modules that have their own route.
    Owner, 2026-11-11: CP-DR and CP-2E are in every preset except ``short_snapshot``, which has
    neither, and ``lite_credit_assessment``, which has CP-DR (owner, 2026-11-25: "lite runs cp-dr
    too") and no CP-2E, so the context's peer source no longer adds a module. Owner, 2026-11-25
    (R12): ``credit_screening`` has CP-DR and no CP-2E. Explicit --modules are run as given."""
    return tuple(m for m in PATHWAY_MODULES[settings.run.pathway] if m not in NOT_ANALYTICAL)


UNAVAILABLE = "the earlier run named at approval is no longer available"
_RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
NO_PRIOR = "none"  # `--prior none`: the approval named no earlier run ("first run")
# Request bytes CP-8's first request holds beside the instructions and the inlined handoffs: the
# run record, the module roles, the tool list and the framing (an allowance, measured on no run).
REQUEST_ALLOWANCE = 16_384


def _held_workflow_bytes(directory: Path) -> bytes | None:
    manifest = directory / "workflow.json"
    if any(path.is_symlink() or path.is_junction() for path in (directory, manifest)):
        raise LaunchRefused(f"--out {directory}: the run and workflow.json must not be links")
    if not os.path.lexists(manifest):
        return None
    try:
        return read_inside(directory, "workflow.json")
    except (OSError, LibraryRefused) as error:
        raise LaunchRefused(f"--out {directory}: cannot read workflow.json: {error}") from error


def _held_manifest(directory: Path) -> HandoffPlan | None:
    """The workflow already held here, if it is a valid plan."""
    raw = _held_workflow_bytes(directory)
    if raw is None:
        return None
    try:
        return HandoffPlan.model_validate_json(raw)
    except ValueError:
        return None


def _identity_agrees(directory: Path, held: HandoffPlan) -> bool:
    name = "identity.json"
    if not os.path.lexists(directory / name):
        return True
    identity = json_object(read_inside(directory, name), name)
    pins = {key: pin.model_dump(mode="json") for key, pin in held.source_text_pins.items()}
    return bool(identity.get("source_text_pins") == pins)


def _request_agrees(directory: Path, path: Path, pins: Mapping[str, str]) -> bool:
    relative = path.relative_to(directory).as_posix()
    record = json_object(read_inside(directory, relative), relative)
    inputs = {k: v for k, v in record.items() if k not in {"attempt", "feedback"}}
    sources = record.get("sources")
    if not isinstance(sources, dict) or request_fingerprint(inputs) != path.parent.name:
        return False
    expected = {k: pins[k] for k in pins if k in sources}
    return bool(record.get("source_text_pins", {}) == expected)


def _request_records(folder: Path, depth: int) -> Iterator[Path]:
    if folder.is_symlink() or folder.is_junction():
        raise LibraryRefused(f"{folder.name} is a linked request folder")
    if not depth:
        yield from (path for path in folder.iterdir() if path.name.endswith(".request.json"))
        return
    for child in folder.iterdir():
        if child.is_symlink() or child.is_junction() or child.is_dir():
            yield from _request_records(child, depth - 1)


def _staged_pdf_pins(directory: Path) -> tuple[frozenset[str], dict[str, str]]:
    """Preserve the source-text digests and absence of pins in staged Resume requests."""
    root = directory / "requests"
    if not os.path.lexists(root):
        return frozenset(), {}
    seen: dict[str, str | None] = {}
    for path in _request_records(root, 2):
        if path.name != "1.request.json":
            continue
        relative = path.relative_to(directory).as_posix()
        record = json_object(read_inside(directory, relative), relative)
        sources, pins = record.get("sources"), record.get("source_text_pins", {})
        if (
            not isinstance(sources, dict)
            or not isinstance(pins, dict)
            or not set(pins).issubset(sources)
            or any(not isinstance(digest, str) or not digest for digest in pins.values())
        ):
            raise LaunchRefused(f"{relative}: invalid staged request sources or source text pins")
        for name in sources:
            digest = pins.get(name)
            if seen.setdefault(name, digest) != digest:
                raise LaunchRefused(f"{relative}: conflicting staged source text pin for {name}")
    return (
        frozenset(name for name, digest in seen.items() if digest is None),
        {name: digest for name, digest in seen.items() if digest is not None},
    )


def _requests_agree(directory: Path, held: HandoffPlan) -> bool:
    root = directory / "requests"
    if not os.path.lexists(root):
        return True
    pins = {k: pin.sha256 for k, pin in held.source_text_pins.items()}
    return all(_request_agrees(directory, path, pins) for path in _request_records(root, 2))


def _resume_pins_trusted(directory: Path, held: HandoffPlan | None) -> bool:
    if held is None or not held.source_text_pins:
        return False
    try:
        if any(_COMPLETED.match(entry) for entry in os.listdir(directory)):
            workflow = read_inside(directory, "workflow.json")
            if report_completion(directory).get("workflow_sha256") != _sha(workflow):
                return False
        return _identity_agrees(directory, held) and _requests_agree(directory, held)
    except (OSError, ValueError, RecursionError) as error:
        log.debug("PDF source-text provenance in %s unreadable: %s", directory, error)
        return False


def _cp8_hold(  # noqa: PLR0913 - the sizes of CP-8's first request
    config: str,
    cap: Decimal,
    instructions: int,
    ordered: Sequence[str],
    earlier: Mapping[str, bytes],
    frozen: bool,
    pack_bytes: int,
) -> Decimal:
    """Price CP-8's estimated first request using the live loop's reservation rule.
    A call that does not fit leaves CP-8 out of a new run and refuses a resumed one."""
    size = _cp8_request_bytes(instructions, ordered, earlier, pack_bytes)
    words = (
        f"CP-8's first request (about {size:,} request bytes, estimated from the earlier run's "
        "handoff sizes because this run's are not written yet)"
    )
    over_cap = False
    try:
        hold = handoff_reservation_usd(config, size, output_limit(config))
    except ContextTooLong as error:
        problem = f"{words} is over the model's context ({error})"
        public_problem = f"{words} is over the model's context"
    else:
        if hold <= cap:
            return hold
        over_cap = True
        problem = f"{words} would hold up to USD {hold:.2f}, over the cap USD {cap}"
        public_problem = f"{words} exceeds the run limit"
    if frozen:
        if over_cap:
            raise LaunchCostRefused(f"--cap: {problem}")
        raise LaunchRefused(f"--cap: {problem}")
    raise _Cp8DoesNotFit(
        f"changes: not compared: {problem}; the run is planned without CP-8",
        public_note=f"changes: not compared: {public_problem}; the run is planned without CP-8",
    )


def _earlier_run(  # noqa: PLR0913 - the identity of the run and the approved choice
    directory: Path,
    workspace: Path | None,
    held: HandoffPlan | None,
    *,
    issuer_id: str,
    issuer_name: str,
    case_kind: str,
    pathway: str,
    as_of: str,
    choice: str | None = None,
    approved: cpos_history.EarlierInputs | None = None,
    planned: Sequence[str] | None = None,
    phase_selection: Mapping[str, tuple[str, ...]] | None = None,
    host_context: RunContext | None = None,
) -> cpos_history.EarlierInputs:
    """The earlier run CP-8 compares with, the line recorded about it, and the pinned copies of its
    handoffs to write (source name -> bytes).

    ``choice`` is the approval's: ``NO_PRIOR`` ("first run"), the folder name of the run it named,
    or None (a launch from the command line, which searches). A named run is used exactly, if it is
    still listed and passes the same tests as a searched one; otherwise the run proceeds without
    CP-8 and says so. ``planned`` is this run's planned modules (the completed list, which holds no
    CP-8): a custom run is compared only with an earlier custom run that completed the same ones.

    ``held`` is the manifest the run folder already holds: it keeps what that manifest records, so
    a newer completed run appearing since cannot change it and get the relaunch refused; the copies
    are read back from the folder and checked against their pins. A manifest this launcher cannot
    read is not resumed here: the request built below then differs from it and is refused."""
    if held is not None:
        try:
            return cpos_history.from_plan(directory, held)
        except ValueError as exc:
            raise LaunchRefused(str(exc)) from exc
    if approved is not None or choice == NO_PRIOR:
        return approved or cpos_history.EarlierInputs(
            note="changes: not compared: comparison disabled"
        )
    if (directory / "workflow.json").is_file():
        return cpos_history.EarlierInputs()
    if workspace is None:
        return (
            sibling_prior(directory, choice, host_context)
            if host_context is not None and choice is not None
            else cpos_history.EarlierInputs(
                note="changes: not compared: the run folder is not inside a runs folder"
            )
        )
    skipped: list[str] = []
    found, overflow = find_viable_priors(
        workspace,
        folder=directory.name,
        issuer_id=issuer_id,
        issuer_name=issuer_name,
        case_kind=case_kind,
        pathway=pathway,
        as_of=as_of,
        only=choice,
        skipped=skipped,
        planned=planned,
        phase_selection=phase_selection,
    )
    why = f" (not used: {'; '.join(skipped)})" if skipped else ""
    if not found:
        head = f"changes: not compared: {UNAVAILABLE}" if choice is not None else describe(None)
        return cpos_history.EarlierInputs(note=head + why)
    note = describe(found[-1][0])
    if len(found) > 1:
        note += f"; trajectory covers {len(found)} earlier runs"
    if overflow:
        note += f"; {overflow} older eligible runs outside the window"
    return cpos_history.selected(found, overflow, note + why)


def _projected_pack_bytes(  # noqa: PLR0913 - what the pack is built from
    history: cpos_history.EarlierInputs,
    run: Run,
    selection: str | None,
    ordered: Sequence[str],
    frozen: bool,
    direction_comparison: bool,
) -> int:
    """Size the history pack using the immediate prior's handoffs as proxies. Credit Direction
    gets its own allowance when CP-2 is planned, including for a legacy pair. If the pack cannot
    be built, CP-8 is left out of a new run with a note, or the frozen plan is refused."""
    projected = {
        m: history.handoffs[f"{PRIOR_PREFIX}{m}.md"]
        for m in ordered
        if f"{PRIOR_PREFIX}{m}.md" in history.handoffs
    }
    try:
        direction_bytes = (
            credit_direction_reservation_bytes(history.handoffs.get(f"{PRIOR_PREFIX}CP-2.md"))
            if direction_comparison and "CP-2" in ordered
            else 0
        )
        if not history.runs:
            return direction_bytes
        build = cpos_history.comparison_builder(
            history.prior, run, selection, (history.runs, history.overflow_count), False
        )
        return len(build(history.handoffs, projected)) + direction_bytes
    except (ValueError, ArithmeticError) as error:
        problem = f"the comparison pack could not be built ({error})"
        log.warning("CP-8 is not planned: %s", problem)
        if frozen:
            raise LaunchRefused(f"changes: {problem}") from error
        raise _Cp8DoesNotFit(
            f"changes: not compared: {problem}; the run is planned without CP-8"
        ) from error


def _comparison_instructions(history: cpos_history.EarlierInputs) -> str:
    if history.prior is None:
        return ""
    block = CP8_BLOCK.format(prior=describe_run(history.prior))
    if history.runs:
        return block.replace("same issuer and pathway", "same issuer") + CP8_TRAJECTORY_BLOCK
    return block


def _complete_custom(config: str, requested: Sequence[str]) -> cpos_custom.Completion:
    """A custom selection completed by the registry's rules (`cpos_custom.complete`). Done before
    the earlier run is looked for, so that it can be found for the planned list. Refused: a config
    other than the GPT ones the estimate is priced on, and what cannot be completed."""
    if config not in CUSTOM_CONFIGS:
        raise LaunchRefused(NOT_GPT)
    try:
        return cpos_custom.complete(requested, owned=custom_owned_modules())
    except cpos_custom.CustomRefused as refused:
        raise LaunchRefused(f"--modules: {refused}") from None


def _custom_estimate(
    completion: cpos_custom.Completion | None,
    *,
    compared: bool,
    high: frozenset[str],
    hold: Decimal,
) -> cpos_custom.Estimate | None:
    """A custom run's estimate and cap; None for a preset pathway."""
    if completion is None:
        return None
    return cpos_custom.estimate(completion, compared=compared, high=high, hold=hold)


def _provider_cap(cap: Decimal | str | None, estimate: cpos_custom.Estimate | None) -> Decimal:
    """The cap the run's request records. A custom run launches at exactly its computed cap: none
    asked gives it and any other is refused, lower included (a cap below it could not cover the
    estimate, and the summary the analyst approved named this one). A preset takes the cap asked."""
    if estimate is None:
        if cap is None:
            raise LaunchCostRefused("--cap: this pathway's run needs a cap")
        return Decimal(cap)
    computed = Decimal(estimate.cap)
    if cap is not None and Decimal(cap) != computed:
        raise LaunchCostRefused(
            f"--cap {cap}: this custom selection's cap is USD {computed}; review the summary again"
        )
    return computed


def _cap_differs(held: HandoffPlan | None, request: HandoffPlan) -> str:
    """Why a run folder's request differs, when its cap is the cause: a folder started at another
    cap (the USD 20 before per-pathway caps) resumes only at that cap, never at a higher one."""
    if held is None or held.provider_cap_usd == request.provider_cap_usd:
        return ""
    return (
        f" (the folder was started at a cap of USD {held.provider_cap_usd}, not USD "
        f"{request.provider_cap_usd}; resume it with --cap {held.provider_cap_usd})"
    )


def _custom_resume_advice(
    held: HandoffPlan | None,
    request: HandoffPlan,
    estimate_for: Callable[[frozenset[str]], cpos_custom.Estimate],
    config: str,
    ordered: Sequence[str],
) -> str:
    """Why a custom run folder's request differs when its cap is the cause: the effort flags it
    was started with. A custom run's cap follows from them and never from ``--cap``, so the advice
    names the flags: none, ``--balanced``, or the ``--high-modules`` it was given. ``estimate_for``
    prices the modules sent at high effort before adding any audit costs."""
    if held is None or held.provider_cap_usd == request.provider_cap_usd:
        return ""
    options = (
        (sent_at_high(config, (), ordered), "without --balanced or --high-modules"),
        (sent_at_high(config, BALANCED_HIGH_MODULES, ordered), "with --balanced"),
    )
    advice = "with the --high-modules it was started with"
    mode = effective_hybrid_mode(request.cp5_hybrid, request.cp5_hybrid_mode)
    for high, words in options:
        estimate = estimate_for(high)
        candidate: cpos_custom.Estimate | None = estimate
        if mode is not None and config != HOST:
            try:
                candidate = cpos_cp5_plan.audited_estimate(
                    estimate, ordered, request.run, (high, estimate.hold), LaunchRefused, mode=mode
                )
            except LaunchRefused:
                continue  # An over-cap option could never have started this folder.
        if candidate is not None and candidate.cap == held.provider_cap_usd:
            advice = words
            break
    return (
        f" (the folder was started at a cap of USD {held.provider_cap_usd}, which the effort "
        f"flags it was started with give, not USD {request.provider_cap_usd}; resume it {advice})"
    )


class _Cp8DoesNotFit(Exception):
    """CP-8 cannot be planned (its first request would hold more than the cap, or its pack cannot
    be built); ``prepare`` plans the run without it."""

    def __init__(self, note: str, *, public_note: str | None = None) -> None:
        super().__init__(note)
        self.note = note
        self.public_note = note if public_note is None else public_note


def _cp8_request_bytes(
    instructions: int, ordered: Sequence[str], earlier: Mapping[str, bytes], pack_bytes: int
) -> int:
    """An estimate of the bytes of CP-8's first request.

    The loop inlines every handoff CP-8 is sent (this run's accepted ones, as JSON text) in its
    first request, and they are not written yet when the cap is checked. The earlier run's handoff
    of the same module stands in for each (the mean of the earlier handoffs for a module that run
    did not have); the instructions, the module roles and the tool list are `REQUEST_ALLOWANCE`."""
    sizes = {
        name: len(dump_json({"markdown": raw.decode("utf-8", "replace")}))
        for name, raw in earlier.items()
    }
    mean = sum(sizes.values()) // len(sizes) if sizes else 0
    inlined = sum(sizes.get(f"{PRIOR_PREFIX}{m}.md", mean) for m in ordered if m != "CP-8")
    return instructions + inlined + REQUEST_ALLOWANCE + pack_bytes


def _with_test_scope(
    layout: MarkdownLayout, ordered: tuple[str, ...], *, assumed: bool
) -> MarkdownLayout:
    """``layout``, its scope opened by `TEST_SCOPE_PREFIX` when CP-4C is told to assume distress."""
    if not assumed:
        return layout
    if "CP-4C" not in ordered:
        raise LaunchRefused(
            f"--test-assume-distress: CP-4C is not in this run ({' '.join(ordered)})"
        )
    return layout.model_copy(update={"scope": TEST_SCOPE_PREFIX + layout.scope})


# The screen-test changes `prepare` accepts; each needs its own grant on a ruling (`main`).
TEST_ADAPTATIONS = (TEST_DISTRESS_GRANT,)

# Each context pin slice, the module it is for and what it pins, in the analyst's words.
_PIN_SLICES = (
    ("cp2a", "CP-2A", "downside scenarios"),
    ("cp2d", "CP-2D", "liquidity horizon and minimum cash"),
    ("cp2e", "CP-2E", "rate shocks, FX shocks and hedge ratio"),
    ("cp3c", "CP-3C", "repricing step-up"),
    ("cp3d", "CP-3D", "recovery rate"),
    ("cp4c", "CP-4C", "EV multiple"),
)


def _refuse_unenforced_pins(settings: RunContext, ordered: Sequence[str]) -> None:
    """Refuse a context that pins a value no check will hold a handoff to (owner decision D157):
    only CP-2A's scenarios are held (`_pinned_scenario_issues`), and only on a run that includes
    CP-2A. One `<json.path>: <message>` problem per slice, joined as `ContextRefused` joins them,
    which the run start form reads."""
    names = module_names(settings.run.pathway)
    problems = []
    for key, module, what in _PIN_SLICES:
        if getattr(settings.assumptions, key) is None or (key == "cp2a" and module in ordered):
            continue
        why = (
            f"this run does not include {names[module]}, so it cannot enforce the pinned {what}."
            if key == "cp2a"
            else f"this run cannot enforce the pinned {what}: the {names[module]} report is not "
            "checked against the pin."
        )
        problems.append(
            f"assumptions.{key}: {why} Untick Pin {names[module]} under Scenario assumptions "
            "(in a context file, set this entry to null) and try again."
        )
    if problems:
        raise LaunchRefused("; ".join(problems))


def _refuse_provider_settings(given: Mapping[str, bool]) -> None:
    """Host mode calls no provider: refuse each given setting, all named in one message, in the
    order of ``given``."""
    if named := [name for name, on in given.items() if on]:
        raise LaunchRefused(f"--config host calls no provider and does not take {', '.join(named)}")


def _pricing_file(directory: Path, relative: str) -> bytes:
    # Issuer pins can start with ".." before the output directory exists.
    path = Path(os.path.abspath(directory / relative))
    for component in (*reversed(path.parents), path):
        if component.is_symlink() or component.is_junction():
            raise ValueError(f"pricing input crosses a symlink or junction: {component}")
    return _read_regular_bytes(path)


def _cp0_page_counts(
    directory: Path,
    sources: Mapping[str, HandoffInput],
    staged: Mapping[str, bytes],
    page_counts: Mapping[str, tuple[str, int]] | None = None,
) -> dict[str, int]:
    counts = {}
    for name, spec in sources.items():
        # Converted filings and refreshed workbooks are pinned before they reach disk.
        if Path(spec.path).is_absolute():
            raise ValueError(f"absolute pricing input path: {spec.path}")
        if page_counts is not None and name in page_counts:
            digest, count = page_counts[name]
            if digest == spec.sha256 and type(count) is int and count > 0:
                counts[name] = count
                continue
        raw = staged[spec.path] if spec.path in staged else _pricing_file(directory, spec.path)
        if _sha(raw) != spec.sha256:
            raise ValueError(f"cpos_input_changed: {name}")
        counts[name] = len(_pages(name, raw))
    return counts


def _first_call_hold(  # noqa: PLR0913 - the run and the pricing inputs
    config: str,
    run: Run,
    texts: Mapping[str, bytes],
    sources: Mapping[str, HandoffInput],
    *,
    directory: Path,
    staged: Mapping[str, bytes],
    high: frozenset[str],
    web_search: bool,
    page_counts: Mapping[str, tuple[str, int]] | None = None,
) -> Decimal:
    """What one call of the largest module counts against the cap while in flight. CP-0 can be
    sized now; later modules are estimated from their instructions, whose upstream handoffs are
    not yet available (the executor prices every request before sending). A host run is not
    priced: it makes no call."""
    if config == HOST:
        return Decimal(0)
    later_hold = max(
        request_reservation_usd(price_of(config), len(text) + 4096, output_limit(config))
        + (
            web_search_usd(WEB_SEARCH_CALLS_PER_TURN)
            if web_search_offered(web_search, module, run.case_kind)
            else 0
        )
        for module, text in texts.items()
        if module != "CP-8"
    )
    cp0_sources = module_sources(sources, "CP-0")
    first_hold = first_handoff_reservation(
        run,
        texts["CP-0"],
        {name: spec.sha256 for name, spec in cp0_sources.items()},
        source_pages=_cp0_page_counts(directory, cp0_sources, staged, page_counts),
        config=config,
        max_output=output_limit(config),
        effort="high" if "CP-0" in high else CONFIGS[config].effort,
    )
    return max(later_hold, first_hold)


def pin_rv_history_for_plan(
    market_db: Path, run_dir: Path, plan: HandoffPlan, *, issuer_names: Sequence[str] = ()
) -> tuple[RvSnapshotPin, ...]:
    """Opt in to RV pins for the current run and its frozen history."""
    admitted = plan.prior_runs or ((plan.prior,) if plan.prior is not None else ())
    return rv_history_pin.pin_run_rv_snapshots(
        market_db,
        run_dir,
        rv_history_pin.PinRequest(
            current_folder=run_dir.name,
            current_as_of=plan.run.as_of,
            prior_runs=tuple((prior.folder, date.fromisoformat(prior.as_of)) for prior in admitted),
            issuer_names=tuple(issuer_names) or (plan.run.issuer_name,),
        ),
    )


ResumeHybridPin = tuple[bool, HybridMode | None]
RESUME_HYBRID_PIN = "resume-cp5-hybrid.json"
RESUME_HYBRID_VARIABLE = "DEPLOY_WORKFLOW_RESUME_CP5_HYBRID"


def prepare(  # noqa: PLR0913 - one keyword per run setting
    context: Path,
    sources: Path,
    out: Path | None,
    *,
    config: str,
    cap: Decimal | str | None,
    modules: Sequence[str] | None = None,
    approved_preset_modules: Sequence[str] | None = None,
    web_search: bool = False,
    workspace: Path | None = None,
    prior: str | None = None,
    approved_history: str | None = None,
    test_adaptations: Sequence[str] = (),
    reading_notes: Path | None = None,
    high_modules: Sequence[str] = (),
    named_high: Sequence[str] = (),
    refresh_rv: bool = False,
    rv_refresher: srv.SectorRvRefresher | None = None,
    web_lookup: str = "default",
    signal_root: Path | None = None,
    register_scope_path: Path | None = None,
    host_writer: str | None = None,
    resume_hybrid: ResumeHybridPin | None = None,
    unpinned_pdfs: Collection[str] = (),
    pinned_pdfs: Mapping[str, str] | None = None,
) -> Prepared:
    """Check everything and write the manifest and instructions; a refusal writes nothing.

    ``prior`` is the approval's choice of earlier run (`_earlier_run`): ``NO_PRIOR``, the folder
    name of the run the approval named, or None to search. When CP-8's own first request would not
    fit the cap (`_cp8_request_bytes`), the run is planned without CP-8 and the note says so.

    ``workspace`` is where earlier runs are looked for (``<workspace>/runs``): by default the folder
    holding the ``runs`` folder the run folder is in. When the library lists an earlier run of the
    same issuer and case kind, CP-8 is planned last. It receives the frozen history and raw
    handoffs from the immediate prior alone; a run folder that already holds a manifest keeps the
    pins that manifest records.

    ``web_search`` is whether the run's ruling lists ``web-search``: the research module's calls
    then hold the search fee too, as the live loop holds it, so the cap is checked against the
    same hold.

    ``test_adaptations`` names screen-test-only changes to the instructions (`TEST_ADAPTATIONS`);
    it is empty for every delivery run, and then nothing about the run differs.

    A custom run (``cap`` None, or exactly its computed cap) is completed by the registry's rules
    (`cpos_custom.complete`), priced with the modules in ``high_modules`` at high effort (all of
    them on a config whose own effort is high), and launched at the cap that estimate gives; any
    other cap is refused. A preset needs ``cap`` and uses ``high_modules`` for hybrid pricing.

    ``resume_hybrid`` comes from the validated earlier manifest for preview, or from the
    scheduler's verified resume approval at launch.

    ``pinned_pdfs`` and ``unpinned_pdfs`` preserve the earlier PDF text pins during Resume preview.

    ``named_high`` is the operator's own ``--high-modules``: a name outside the planned run is
    refused. ``high_modules`` only prices the run and drops such a name, as the balanced map's
    modules outside a run are meant to be dropped.

    ``config="host"`` plans a run a host session answers. It accepts named module sets and
    refuses provider settings."""
    cpos_launch_methods.require_host_register_scope(register_scope_path, host=config == HOST)
    validate_host_writer(host_writer, host=config == HOST)
    if config == HOST:
        _refuse_provider_settings(
            {
                "cap": cap is not None,
                "web_search": web_search,
                "approved_history": approved_history is not None,
                "test_adaptations": bool(test_adaptations),
                "reading_notes": reading_notes is not None,
                "high_modules": bool(high_modules),
                "named_high": bool(named_high),
                "refresh_rv": refresh_rv,
                "web_lookup": web_lookup != "default",
            }
        )
        modules = expand_modules(modules)
    if unknown := [t for t in test_adaptations if t not in TEST_ADAPTATIONS]:
        raise LaunchRefused(f"test adaptation {', '.join(unknown)}: not one of {TEST_ADAPTATIONS}")
    if approved_preset_modules is not None and modules is not None:
        raise LaunchRefused("--approved-preset-modules cannot be combined with --modules")
    if prior is not None and prior != NO_PRIOR and not _RUN_NAME.fullmatch(prior):
        raise LaunchRefused(f"--prior: {prior!r} is neither `none` nor the name of a run folder")

    rv_cache: list[srv.SectorRvCheck] = []
    resolved = _target_directory(context, sources, out, config)
    directory = resolved[-1]
    prior_workspace = workspace.absolute() if workspace is not None else workspace_of(directory)

    def attempt(
        left_out: str | None,
        approved: cpos_history.EarlierInputs | None,
        write_stack: contextlib.ExitStack | None,
        *,
        public_left_out: str | None = None,
    ) -> Prepared:
        return _prepare(
            resolved,
            config=config,
            cap=cap,
            modules=modules,
            approved_preset_modules=approved_preset_modules,
            web_search=web_search,
            workspace=prior_workspace,
            choice=prior,
            approved=approved,
            left_out=left_out,
            public_left_out=public_left_out,
            test_adaptations=tuple(test_adaptations),
            reading_notes=reading_notes,
            high_modules=tuple(high_modules),
            named_high=tuple(named_high),
            refresh_rv=refresh_rv,
            rv_refresher=rv_refresher,
            _rv_cache=rv_cache,
            web_lookup=web_lookup,
            signal_root=signal_root,
            host_writer=host_writer,
            resume_hybrid=resume_hybrid,
            unpinned_pdfs=frozenset(unpinned_pdfs),
            pinned_pdfs=pinned_pdfs,
            _write_stack=write_stack,
        )

    with contextlib.ExitStack() as stack:
        stack.enter_context(
            cpos_launch_methods.register_scope_override(
                register_scope_path, directory, read_bytes=_read_regular_bytes
            )
        )
        write_stack: contextlib.ExitStack | None = stack
        if directory.is_dir():
            stack.enter_context(_single_writer(directory))
            write_stack = None
        approved = None
        if approved_history is not None:
            if prior is not None or prior_workspace is None:
                raise LaunchRefused(
                    "A reviewed comparison needs its workspace and one history choice."
                )
            approved = cpos_history.load_approved(
                prior_workspace,
                approved_history,
                _sha(resolved[2]),
                signal_authority_verifier=(
                    None if signal_root is None else make_signal_authority_verifier(signal_root)
                ),
            )
        try:
            return attempt(None, approved, write_stack)
        except _Cp8DoesNotFit as unfit:
            return attempt(unfit.note, approved, write_stack, public_left_out=unfit.public_note)


def _add_reading_notes(
    texts: dict[str, bytes],
    folder: Path | None,
    pinned: Mapping[str, HandoffInput],
    documents: Sequence[Mapping[str, Any]],
) -> None:
    """Put each module's first-pass reading notes after its instructions, where group D of the
    instruction-length trial placed them (`cpos_reader`). Nothing when no folder is named; a
    named folder that is missing, or gives no module notes, refuses (it would be off unseen)."""
    if folder is None:
        return
    if not folder.is_dir():
        raise LaunchRefused(f"--reading-notes: {folder} is not a folder")
    shas = {name: spec.sha256 for name, spec in pinned.items()}
    given = False
    for module in texts:
        if module not in cpos_reader.READERS:
            continue
        try:
            block = cpos_reader.notes_block(
                module, folder, shas, cpos_reader.reader_documents(module, documents)
            )
        except cpos_reader.NotesRefused as refused:
            raise LaunchRefused(f"--reading-notes: {refused}") from None
        texts[module] += block.encode()
        given = given or bool(block)
    if not given:
        raise LaunchRefused(f"--reading-notes: {folder} holds no notes for any module of this run")


def _workflow_absent_fd(root: int) -> bool:
    try:
        os.stat("workflow.json", dir_fd=root, follow_symlinks=False)
    except FileNotFoundError:
        return True
    return False


def _put_source_text_fd(
    directory: Path, parts: list[str], content: bytes, *, restore_pinned: bool
) -> None:
    flags = platform_io.flags("O_RDONLY", "O_DIRECTORY", "O_NOFOLLOW", "O_CLOEXEC")
    with contextlib.ExitStack() as stack:
        root = parent = os.open(directory, flags)
        stack.callback(os.close, root)
        replace = restore_pinned or _workflow_absent_fd(root)
        for part in parts[:-1]:
            with contextlib.suppress(FileExistsError):
                os.mkdir(part, dir_fd=parent)
            parent = os.open(part, flags, dir_fd=parent)
            stack.callback(os.close, parent)
        name = parts[-1]
        with contextlib.suppress(FileNotFoundError):
            if not stat.S_ISREG(os.lstat(name, dir_fd=parent).st_mode):
                raise LaunchRefused(f"{'/'.join(parts)}: PDF source text must be a regular file")
        _replace_view(Path(name), content, parent, replace=replace)
        os.fsync(parent)


def _require_source_text_directory(path: Path) -> None:
    if path.is_symlink() or path.is_junction() or not path.is_dir():
        raise LaunchRefused(f"{path}: PDF source text requires a regular directory")


def _put_source_text_path(
    directory: Path, parts: list[str], content: bytes, *, restore_pinned: bool
) -> None:
    current = directory
    _require_source_text_directory(current)
    for part in parts[:-1]:
        current /= part
        if not os.path.lexists(current):
            current.mkdir(exist_ok=True)
        _require_source_text_directory(current)
    target = current / parts[-1]
    if os.path.lexists(target) and (
        target.is_symlink() or target.is_junction() or not target.is_file()
    ):
        raise LaunchRefused(f"{target}: PDF source text must be a regular file")
    replace = restore_pinned or not os.path.lexists(directory / "workflow.json")
    _replace_view(target, content, None, replace=replace)
    platform_io.fsync_directory(current)


def _put_source_text(
    directory: Path, relative: str, content: bytes, *, restore_pinned: bool
) -> None:
    parts = _source_path_parts(relative)
    if len(parts) < 2 or parts[0] != "source-text":
        raise LaunchRefused("PDF source text must be inside source-text/")
    put = _put_source_text_fd if os.open in os.supports_dir_fd else _put_source_text_path
    try:
        put(directory, parts, content, restore_pinned=restore_pinned)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR):
            raise LaunchRefused(
                f"{relative}: PDF source text requires regular directories"
            ) from error
        raise


def _write_prepared_files(  # noqa: PLR0913 - explicit staged file groups
    directory: Path,
    manifest: Path,
    raw: bytes,
    *,
    converted: Mapping[str, bytes],
    earlier: Mapping[str, bytes],
    staged_rv: Mapping[str, bytes],
    texts: Mapping[str, bytes],
    held: HandoffPlan | None,
    sector_rv: srv.SectorRvCheck,
    pdf_text: set[str],
) -> None:
    for relative, content in (*converted.items(), *earlier.items(), *staged_rv.items()):
        if relative in pdf_text:
            _put_source_text(directory, relative, content, restore_pinned=held is not None)
        else:
            _put(directory / relative, content)
    for module, text in texts.items():
        _put(directory / "instructions" / f"{module}.md", text)
    if held is None and sector_rv.workbooks:
        _put(directory / srv.RECEIPT_FILENAME, srv.receipt_json_bytes(sector_rv))
    _put(manifest, raw)


def _out_has_symlink(raw_out: Path) -> bool:
    abs_out = Path(os.path.abspath(raw_out))
    if abs_out.is_symlink() or abs_out.is_junction():
        return True
    parent = abs_out.parent
    if len(parent.parts) > 2 and (parent.is_symlink() or parent.is_junction()):
        return True
    grandparent = parent.parent
    return (
        parent.name == "runs"
        and len(grandparent.parts) > 2
        and (grandparent.is_symlink() or grandparent.is_junction())
    )


def _target_directory(
    context: Path, sources: Path, out: Path | None, config: str
) -> tuple[Path, Path, bytes, RunContext, Path]:
    context_path = Path(context).expanduser().resolve()
    folder = Path(sources).expanduser().resolve()
    raw_context = context_path.read_bytes()
    settings = load_context(raw_context)
    run_id = f"{settings.identity.issuer_id}-{settings.run.as_of}-{settings.run.pathway}-{config}"
    raw_out = (ROOT / "runs" / run_id if out is None else Path(out)).expanduser()
    if _out_has_symlink(raw_out):
        raise LaunchRefused(f"--out {raw_out}: must not be or go through a symlink")
    directory = raw_out.resolve()
    if directory.is_relative_to(folder):
        raise LaunchRefused(f"--out {directory}: must be outside the issuer folder")
    if config == HOST:
        # A host session reads these paths in the request block it is shown (`Source:`, `Answer:`):
        # a line break or control character in any of them could forge a line of it.
        for flag, path in (
            ("--context", context_path),
            ("--out", directory),
            ("--sources", folder),
        ):
            if not str(path).isprintable():
                raise LaunchRefused(f"{flag}: {str(path)!r} has a character that is not printable")
    return context_path, folder, raw_context, settings, directory


def _lock_for_write(
    stack: contextlib.ExitStack | None,
    directory: Path,
    raw: bytes,
    request: HandoffPlan,
) -> None:
    if stack is None:
        return
    directory.mkdir(parents=True, exist_ok=True)
    stack.enter_context(_single_writer(directory))
    held_raw = _held_workflow_bytes(directory)
    if held_raw is not None and held_raw != raw:
        raise LaunchRefused(
            f"--out {directory}: holds a different request"
            f"{_cap_differs(_held_manifest(directory), request)}; choose a new --out"
        )


def _verified_historical_signal(
    workspace: Path | None,
    history: cpos_history.EarlierInputs,
    held: HandoffPlan | None,
    signal_root: Path | None,
    *,
    sibling_of: Path | None = None,
) -> dict[str, Any] | None:
    if history.prior is None:
        return None if held is None else held.historical_signal_authority
    hist_sig = AdmittedSignalSet()
    if held is not None and held.historical_signal_authority is not None:
        hist_sig = hist_sig.union(AdmittedSignalSet.from_dict(held.historical_signal_authority))
    if workspace is not None:
        hist_sig = hist_sig.union(
            cpos_history.historical_signal_authority(workspace, history.prior, history.runs)
        )
    elif sibling_of is not None and held is None:
        hist_sig = cpos_history.run_signal_authority(
            sibling_of.with_name(history.prior.folder), history.prior.manifest_sha256
        )
    elif signal_root is not None:
        raise SignalAuthorityRevoked("signal_authority_prior_unverifiable")
    if signal_root is not None and hist_sig.items:
        verify_admitted_signal(hist_sig, make_signal_authority_verifier(signal_root))
    if held is not None:
        return held.historical_signal_authority
    return hist_sig.to_dict() if hist_sig.items else None


def _verify_approved_preset_plan(approved: Sequence[str] | None, ordered: Sequence[str]) -> None:
    if approved is None:
        return
    approved_order = tuple(module for module in approved if module not in {"CP-MODEL", "CP-8"})
    planned_order = tuple(module for module in ordered if module != "CP-8")
    if approved_order != planned_order or ("CP-8" in ordered and ordered[-1] != "CP-8"):
        raise LaunchRefused(
            "the approved default module plan has changed; review the summary again"
        )


def read_resume_hybrid(directory: Path) -> ResumeHybridPin | None:
    """Read the audit contract staged with the accepted requests."""
    pin_path = directory / RESUME_HYBRID_PIN
    if not os.path.lexists(pin_path):
        return None
    return _validate_resume_hybrid(
        TypeAdapter(ResumeHybridPin).validate_json(_read_regular_bytes(pin_path), strict=True)
    )


def _validate_resume_hybrid(pin: ResumeHybridPin) -> ResumeHybridPin:
    if not pin[0] and pin[1] is not None:
        raise ValueError("resume cp5_hybrid_mode requires cp5_hybrid")
    return pin


def _launch_resume_hybrid(out: Path | None) -> ResumeHybridPin | None:
    raw = os.environ.pop(RESUME_HYBRID_VARIABLE, None)
    if raw is None:
        return None
    approved_out, pin = TypeAdapter(tuple[str, ResumeHybridPin]).validate_json(raw, strict=True)
    if out is None or out.expanduser().resolve() != Path(approved_out):
        raise LaunchRefused("resume approval belongs to another run folder")
    return _validate_resume_hybrid(pin)


def _hybrid_pin(
    pathway: str, held: HandoffPlan | None, ordered: Sequence[str], approved: ResumeHybridPin | None
) -> ResumeHybridPin:
    if held is not None:
        pin = (held.cp5_hybrid, held.cp5_hybrid_mode)
        if approved is not None and pin != approved:
            raise LaunchRefused("existing run manifest differs from the approved CP-5 contract")
        return pin
    if approved is not None:
        return _validate_resume_hybrid(approved)
    mode = cpos_cp5_plan.planned_mode(pathway, None, ordered)
    return mode is not None, mode


def _prepare(  # noqa: PLR0913, PLR0915 - `prepare`'s body: one keyword per setting
    target: tuple[Path, Path, bytes, RunContext, Path],
    *,
    config: str,
    cap: Decimal | str | None,
    modules: Sequence[str] | None,
    approved_preset_modules: Sequence[str] | None = None,
    web_search: bool,
    workspace: Path | None,
    choice: str | None,
    approved: cpos_history.EarlierInputs | None,
    left_out: str | None,
    public_left_out: str | None = None,
    test_adaptations: tuple[str, ...],
    reading_notes: Path | None = None,
    high_modules: tuple[str, ...] = (),
    named_high: tuple[str, ...] = (),
    refresh_rv: bool = False,
    rv_refresher: srv.SectorRvRefresher | None = None,
    _rv_cache: list[srv.SectorRvCheck] | None = None,
    web_lookup: str = "default",
    signal_root: Path | None = None,
    host_writer: str | None = None,
    resume_hybrid: ResumeHybridPin | None = None,
    unpinned_pdfs: frozenset[str] = frozenset(),
    pinned_pdfs: Mapping[str, str] | None = None,
    _write_stack: contextlib.ExitStack | None = None,
) -> Prepared:
    """`prepare`; ``left_out`` is the note of a run planned without CP-8 because its call did not
    fit the cap."""
    context_path, folder, raw_context, settings, directory = target
    host = config == HOST
    default_modules = tuple(PATHWAY_MODULES[settings.run.pathway])
    requested_modules = (
        approved_preset_modules
        if approved_preset_modules is not None
        else modules or pathway_modules(settings)
    )
    chosen = (
        tuple(approved_preset_modules)
        if approved_preset_modules is not None
        else tuple(modules)
        if modules
        else default_modules
    )
    # CP-MODEL means "publish the forecast" (owner, 2026-11-11); it makes no model call. A custom
    # run always plans it (owner, 2026-11-26), so CP-1 gets Deep's period block and the forecast is
    # published whether or not the request names it.
    custom = settings.run.pathway == "custom"
    model_wanted = "CP-MODEL" in chosen or custom
    requested = tuple(m for m in requested_modules if m != "CP-MODEL")
    completion = _complete_custom(config, requested) if custom else None
    requested = requested if completion is None else completion.modules
    phase_selection = {} if completion is None else completion.phases
    if "CP-8" in requested:
        raise LaunchRefused(
            "--modules: CP-8 is planned automatically when an eligible earlier run is listed; "
            "it cannot be selected"
        )
    run_id = f"{settings.identity.issuer_id}-{settings.run.as_of}-{settings.run.pathway}-{config}"
    held = _held_manifest(directory)
    host_writer = host_writer if held is None else held_writer(held.writer, host_writer)
    test_adaptations = cpos_launch_methods.register_scope_adaptations(
        test_adaptations, held.test_adaptations if host and held is not None else None
    )
    history = _earlier_run(
        directory,
        workspace,
        held,
        issuer_id=settings.identity.issuer_id,
        issuer_name=settings.identity.issuer_name,
        case_kind=settings.run.case_kind,
        pathway=settings.run.pathway,
        as_of=settings.run.as_of,
        choice=choice,
        approved=approved,
        planned=requested,
        phase_selection=phase_selection,
        host_context=settings if host else None,
    )
    if left_out is not None:
        history = cpos_history.EarlierInputs(note=left_out)
    prior, note, earlier = history.prior, history.note, history.handoffs
    # How the modules were chosen decides whether a later run may compare with this one; a run
    # folder that holds a manifest keeps what it records (an older one records nothing).
    preset = set(PATHWAY_MODULES[settings.run.pathway]) - {"CP-8"}
    selection = (
        held.selection
        if held is not None
        else "preset"
        if approved_preset_modules is not None
        else "explicit"
        if modules and set(modules) != preset
        else "preset"
    )
    # CP-8 follows every other module, so it is the last of the plan.
    requested = (*requested, *(("CP-8",) if prior is not None else ()))
    planned = plan((*requested, *(("CP-MODEL",) if model_wanted else ())))  # Refuses unknowns.
    ordered = tuple(m for m in planned if m != "CP-MODEL")
    hybrid, pinned_mode = _hybrid_pin(settings.run.pathway, held, ordered, resume_hybrid)
    mode = effective_hybrid_mode(hybrid, pinned_mode)
    host_pins = host_instruction_pins(
        directory,
        held if host else None,
        hybrid_order(ordered, mode=mode) if mode is not None else ordered,
    )
    requested = requested or ordered
    _refuse_stray_high(named_high, ordered)  # before the Sector RV refresh and any write
    if unknown := [m for m in ordered if m not in METHODS]:
        raise LaunchRefused(f"--modules: no launchable method for {', '.join(unknown)}")
    _verify_approved_preset_plan(approved_preset_modules, ordered)
    _refuse_unenforced_pins(settings, ordered)  # before anything is refreshed or written
    recorded_lookup = recorded_web_lookup(directory / "live" / "loop.json")
    effective_lookup = settled_web_lookup(
        web_lookup, ordered, settings.run.case_kind, recorded_lookup
    )
    run = Run(
        run_id=run_id,
        issuer_id=settings.identity.issuer_id,
        issuer_name=settings.identity.issuer_name,
        as_of=date.fromisoformat(settings.run.as_of),
        case_kind=settings.run.case_kind,
        pathway=settings.run.pathway,
        requested_modules=requested,
        phase_selection=phase_selection,
    )
    page_counts: dict[str, tuple[str, int]] = {}
    pinned, converted, ignored, covers = _issuer_files(
        folder,
        context_path,
        directory,
        page_counts=page_counts,
        host=host,
        unpinned_pdfs=unpinned_pdfs,
        pinned_pdfs=pinned_pdfs or {},
    )
    if sealed_pack := converted.get(f"inputs/{NEWS_PACK_SEALED_NAME}"):
        _validate_news_pack_for_run(sealed_pack, run)
    if clash := [name for name in pinned if name.startswith(PRIOR_PREFIX)]:
        raise LaunchRefused(
            f"--sources: {', '.join(clash)} would be taken for an earlier run's handoff; rename it"
        )
    table_sources = _portfolio_files(pinned, folder)
    portfolio = portfolio_check(
        table_sources,
        pathway=settings.run.pathway,
        declared=settings.attachments.portfolio_workbook,
        run_date=run.as_of,
    )
    sector_rv = _sector_rv_check(
        directory,
        held,
        table_sources,
        run,
        refresh_rv=refresh_rv,
        rv_refresher=rv_refresher,
        rv_cache=_rv_cache,
    )
    staged_rv = _apply_sector_rv(pinned, covers, sector_rv)
    forecast = "CP-1" in ordered and (model_wanted or "CP-2G" in ordered)
    layout, omitted = _layout(run, ordered, config, forecast=forecast, context=settings)
    assumed = TEST_DISTRESS_GRANT in test_adaptations
    layout = _with_test_scope(layout, ordered, assumed=assumed)
    texts = (
        {m: _instructions(run, m, layout.routes, context=settings) for m in ordered}
        if host_pins is None
        else {}
    )
    scope_note = upstream_scope_note(ordered, phase_selection)
    texts = (
        cpos_cp5_plan.with_audits(run, texts, ordered, scope_note, mode=mode)
        if mode is not None and texts
        else texts
    )
    options = settings.module_options
    peer_pack = settings.valuation.peer_source == "cp_dr_public" and {"CP-DR", "CP-1C"} <= set(
        ordered
    )
    for module, block, wanted in (
        ("CP-2G", FORECAST_BLOCK, forecast),
        ("CP-1", PERIOD_TABLE_BLOCK, forecast),
        ("CP-1", PERIOD_REQUIRED_BLOCK, not forecast),
        ("CP-1", CP1_CHECK_BLOCK, True),
        ("CP-1", LAYER1_FORECAST_BLOCK, forecast and "CP-2G" not in ordered),
        ("CP-0", CP0_BLOCK, True),
        ("CP-4C", TEST_DISTRESS_BLOCK, assumed),
        ("CP-5", scope_note, True),
        ("CP-2A", STRESS_BLOCK, True),
        ("CP-2A", cp2a_pinned_block(settings), True),  # empty without pins
        ("CP-DR", PEER_PACK_BLOCK, peer_pack),
        ("CP-DR", CPDR_PRIVATE_PEERS_BLOCK, peer_pack and settings.run.case_kind == "private"),
        (
            "CP-DR",
            CPDR_TWO_PASS_BLOCK,
            not host
            and CONFIGS[config].provider == "copilot"
            and settings.run.case_kind in WEB_SEARCH_CASE_KINDS
            and web_lookup_offered(effective_lookup, "CP-DR", settings.run.case_kind),
        ),
        ("CP-1C", PEER_READER_BLOCK, peer_pack),
        (
            "CP-3",
            CP3_MODE_BLOCK.format(label=CP3_MODE_LABELS[options.cp3_mode])
            if options.cp3_mode
            else "",
            bool(options.cp3_mode),
        ),
        ("CP-3", CP3_DESK_VIEW_BLOCK, True),
        ("CP-2", CP2_PROSE_SCOPE_BLOCK, True),
        ("CP-2", scoped_cp2_scorecard_block() if "CP-2" in texts else "", "CP-2" in texts),
        ("CP-6", CP6A_BLOCK, True),
        ("CP-6", DEEP_DEBATE_BLOCK, options.cp6_deep_debate),
        *(
            (m, note, cpos_launch_methods.method_check_enabled(m, phase_selection))
            for m, note in method_scripts.NOTES.items()
        ),
        *(
            (told, text, bool(text))
            for told in ("CP-0", "CP-3", "CP-6")
            if told != "CP-3" or cpos_launch_methods.phase_active("CP-3B", phase_selection)
            for text in (portfolio_instructions(portfolio, told, run.as_of),)
        ),
        *(
            (told, text, bool(text))
            for told in srv.TOLD
            for text in (srv.instructions(sector_rv, told),)
        ),
        (
            "CP-8",
            _comparison_instructions(history),
            prior is not None,
        ),
    ):
        if wanted and module in texts:
            head, mark, method = texts[module].partition(METHOD_MARK.encode())
            texts[module] = head + block.encode() + mark + method
    guesses, documents = _documents(covers)
    _add_reading_notes(texts, reading_notes, pinned, documents)
    if host and host_pins is None:
        texts = {m: for_host(text, module=m) for m, text in texts.items()}
    own_sources = {
        **pinned,
        CONTEXT_SOURCE_ID: HandoffInput(
            path=os.path.relpath(context_path, directory), sha256=_sha(raw_context)
        ),
    }
    high = sent_at_high(config, high_modules, ordered)
    hold = _first_call_hold(
        config,
        run,
        texts,
        own_sources,
        directory=directory,
        staged={**converted, **staged_rv, own_sources[CONTEXT_SOURCE_ID].path: raw_context},
        page_counts=page_counts,
        high=high,
        web_search=web_search,
    )
    frozen = held is not None or approved is not None
    direction_comparison = prior is not None
    if not host and prior is not None and history.runs:
        # The pack is part of CP-8's first request. Its hold joins the largest one here, before a
        # custom run's cap is computed from it, so the ceiling it is compared with is the pathway's.
        cp8_hold = _cp8_hold(
            config,
            Decimal(PATHWAY_CAP_USD["custom"]) if custom else _provider_cap(cap, None),
            len(texts["CP-8"]),
            ordered,
            earlier,
            frozen,
            _projected_pack_bytes(history, run, selection, ordered, frozen, direction_comparison),
        )
        hold = max(hold, cp8_hold)
    estimate = _custom_estimate(
        completion,
        compared=prior is not None,
        high=high,
        hold=hold,
    )
    # With the hybrid the audits count inside the pathway's cap, or the plan is refused.
    estimate = (
        cpos_cp5_plan.audited_estimate(
            estimate, ordered, run, (high, hold), LaunchRefused, mode=mode
        )
        if mode is not None and not host
        else estimate
    )
    provider_cap = Decimal(0) if host else _provider_cap(cap, estimate)
    items = expectations(
        ordered,
        tuple(guesses.values()),
        settings,
        edges_for(ordered),
        omitted=omitted,
        portfolio=portfolio,
        sector_rv=sector_rv,
    )
    request = HandoffPlan(
        run=run,
        source_text_pins=_source_text_pins(pinned, converted, held),
        sources={
            **own_sources,
            **{
                name: HandoffInput(path=path, sha256=_sha(earlier[name]))
                for name, path in (prior_sources(prior) if prior is not None else {}).items()
            },
        },
        instructions=host_pins
        if host_pins is not None
        else {
            m: HandoffInput(path=f"instructions/{m}.md", sha256=_sha(text))
            for m, text in texts.items()
        },
        layout=layout,
        publish_forecast=forecast,
        prior=prior,
        prior_runs=history.runs,
        rv_snapshot_pins=history.rv_snapshot_pins,
        overflow_count=history.overflow_count,
        changes_note=note,
        historical_signal_authority=_verified_historical_signal(
            workspace, history, held, signal_root, sibling_of=directory if host else None
        ),
        selection=selection,
        direction_comparison=direction_comparison,
        cp5_hybrid=hybrid,
        cp5_hybrid_mode=pinned_mode,
        test_adaptations=test_adaptations,
        preset_requested_modules=(
            tuple(m for m in chosen if m != "CP-MODEL")
            if approved_preset_modules is not None
            else pathway_modules(settings)
        )
        if held is None
        else held.preset_requested_modules,
        writer=host_writer,
        execution="host-session" if host else "live-provider",
        max_attempts=HOST_ATTEMPTS if host else 1,
        provider_cap_usd=provider_cap,
    )
    if request.provider_cap_usd < hold:
        raise LaunchCostRefused(f"--cap {cap}: one {config} call holds up to USD {hold:.2f}")
    estimate_hold = hold
    if not host and prior is not None and not history.runs:  # a pair: held to the run's cap
        hold = max(
            hold,
            _cp8_hold(
                config,
                request.provider_cap_usd,
                len(texts["CP-8"]),
                ordered,
                earlier,
                frozen,
                _projected_pack_bytes(
                    history, run, selection, ordered, frozen, direction_comparison
                ),
            ),
        )
    raw = request.model_dump_json(indent=2).encode()
    manifest = directory / "workflow.json"
    held_raw = _held_workflow_bytes(directory)
    if held_raw is not None and held_raw != raw:
        cap_advice = (
            _custom_resume_advice(
                held,
                request,
                lambda high: cpos_custom.estimate(
                    completion, compared=prior is not None, high=high, hold=estimate_hold
                ),
                config,
                ordered,
            )
            if completion is not None
            else _cap_differs(held, request)
        )
        raise LaunchRefused(
            f"--out {directory}: holds a different request{cap_advice}; choose a new --out"
        )
    _lock_for_write(_write_stack, directory, raw, request)
    _write_prepared_files(
        directory,
        manifest,
        raw,
        converted=converted,
        earlier=earlier,
        staged_rv=staged_rv,
        texts=texts,
        held=held,
        sector_rv=sector_rv,
        pdf_text={pin.path for pin in request.source_text_pins.values()},
    )
    return Prepared(
        directory,
        manifest,
        request,
        layout,
        ordered,
        chosen,
        ignored,
        omitted,
        hold,
        documents,
        tuple(items),
        prior,
        note or "",
        portfolio,
        estimate,
        sector_rv,
        prior_workspace=workspace,
        public_changes=public_left_out if public_left_out is not None else (note or ""),
    )


def without_for(ordered: Sequence[str], items: Sequence[Item]) -> dict[str, list[str]]:
    """For each declaration-based Will refuse module: itself and, transitively, every ordered module
    that requires it (a registry required dependency; optional and restricted consumers stay), in
    run order. An inherited Will refuse offers nothing: its producer does."""
    required = {m.module_id: set(m.required) for m in modules()}
    result: dict[str, list[str]] = {}
    for item in items:
        if item["outcome"] != "will_refuse" or item["inherited_from"] or item["scope"] == "run":
            continue
        removed = {item["scope"]}
        grew = True
        while grew:
            grew = False
            for module in ordered:
                if module not in removed and required.get(module, set()) & removed:
                    removed.add(module)
                    grew = True
        result[item["scope"]] = [m for m in ordered if m in removed]
    return result


def _owned_issues(
    module: str,
    routes: Sequence[MarkdownRoute],
    text: str,
    cp1: bytes | None = None,
    run: Run | None = None,
) -> list[str]:
    """The tables a module is asked for beside its report routes, checked; for CP-1 also the net
    debt table's arithmetic. A money table states CP-1's money unit: CP-1's own handoff is `text`,
    any other module's is `cp1` (its CP-1 handoff; none means no money unit, `NO_MONEY`)."""
    source = text if module == "CP-1" else cp1.decode("utf-8") if cp1 is not None else None
    money = money_unit(source) if source is not None else None
    issues: list[str] = []
    pathway = run.pathway if run is not None else None
    phases = run.phase_selection.get(module, ()) if run is not None else ()
    for owned in _owner_tables(module, routes, pathway, phases):
        found = chart_issues(text, owned, money=money)
        issues += found
        if owned is PRO_FORMA and not found:  # CP-1's own rows check, after the shape check
            issues += _pro_forma_issues(text)
    return (
        [*issues, *_net_debt_issues(text), *_cp1_issues(text, require_asset_type=True)]
        if module == "CP-1"
        else issues
    )


_FRONT_SCORE_KEY = re.compile(r"(confidence_score|confidence_band|qa_status)\s*:")


def _front_matter_score_issues(text: str) -> tuple[str, ...]:
    """The method's own front matter carries a score, band and QA status; the module states none
    (decision 9 of 2026-11-12: Python computes them). Only those three keys in the block that
    opens the handoff (`---` on its first line to the next `---`) are read, nothing in the body."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ()
    issues = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if found := _FRONT_SCORE_KEY.match(line):
            issues.append(
                f"Remove `{found[1]}` from the front matter: a module states no confidence "
                "score, band or QA status."
            )
    return tuple(issues)


_SOURCE_GATE = (
    "Write the method's blocked message and stop: Blocked: No executed governing document. The "
    "run's context declares no legal documents, so no executed credit agreement or indenture was "
    "supplied, and a filing's summary of the agreements is not one. State `module_status: "
    "Blocked` in the front matter, begin `### Bottom line` with `Not assessable: `, and write only "
    "the gate among the method registers. Write the gap-only Coverage and Covenant baskets tables "
    "and each report selector once: a table selector with its header and one not-assessable row, "
    "a prose selector with one sentence saying so."
)


def _source_gate_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """Check source-dependent restrictions before general handoff checks.

    CP-4's source gate (REF_CP-4_STEPS line 31: "Blocked: No executed governing document.
    Output blocked message and STOP."), by the forecast's own rule. Live run 2026-11-16: CP-4
    concluded covenant headroom from a 10-K's summary in a run that declared no legal documents."""
    if task.module_id == "CP-NEWS":
        if contains_portal_host(text):
            return ("Use the News Pack citation ID for vendor material.",)
        return (*_cpnews_structure_issues(text), *_cpnews_citation_issues(task, text))
    if task.module_id != "CP-4" or _blocked_at_gate(text):
        return ()
    if no_legal_documents(load_context(task.sources[CONTEXT_SOURCE_ID])):
        return (ReasonedIssue(_SOURCE_GATE, CheckerReason.NO_AGREEMENT_CHOSEN),)
    return ()


_CPNEWS_CITATION = re.compile(r"(?<![A-Za-z0-9_.:-])news_pack:[A-Za-z0-9._-]+")


def _cpnews_structure_issues(text: str) -> tuple[str, ...]:
    if _blocked_at_gate(text):
        return ()
    try:
        visible = hide_fenced(hide_comments(physical_lines(text), "CP-NEWS"))
    except ValueError as error:
        return (str(error),)
    headings = {line.rstrip() for line in visible if line.startswith("### ")}
    if re.search(
        r"(?m)^### Bottom line[ \t]*\n(?:[ \t]*\n|Lead:[^\n]*\n)*Not assessable:",
        "\n".join(visible),
    ):
        return ()
    issues = [
        f"Include the required CP-NEWS heading `{heading}`."
        for heading in ("### Credit event timeline", "### Events: Issuer news catalysts")
        if heading not in headings
    ]
    if headings.isdisjoint({"### Source coverage and gaps", "### Source coverage & gaps"}):
        issues.append("Include the required CP-NEWS heading `### Source coverage and gaps`.")
    return tuple(issues)


def _cpnews_citation_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    raw = task.sources.get(NEWS_PACK_VIEW_NAME)
    ids = (
        frozenset(
            "news_pack:" + item["id"].removeprefix("news_pack:")
            for item in json.loads(raw)["items"]
        )
        if raw is not None
        else frozenset()
    )
    return tuple(
        f"Resolve `{citation.rstrip('.')}` against the admitted News Pack items."
        for citation in sorted(set(_CPNEWS_CITATION.findall(text)))
        if citation not in ids and citation.rstrip(".") not in ids
    )


_OCR_SPLIT = re.compile(r"[^\s|]+")
_OCR_SCALE_SFX = r"k|m|mm|mn|mio|mln|b|bn|bln|t|tn"
_OCR_ISO_CI = (
    "usd|eur|cad|gbp|chf|aud|jpy|sek|nok|dkk|pln|czk|cny|rmb|hkd|sgd|"
    "nzd|mxn|brl|inr|krw|zar|huf|ron|twd"
)
_OCR_ISO_ALL = "|".join(sorted(CURRENCY_CODES | {"RMB", "BGN"}))
_OCR_ISO_TOK = (
    rf"(?:(?:{_OCR_SCALE_SFX})?(?-i:{_OCR_ISO_ALL})(?:{_OCR_SCALE_SFX})?"
    rf"|(?i:{_OCR_ISO_CI})(?:{_OCR_SCALE_SFX})?)"
)
_OCR_SYM_CCY = rf"(?:[$€£¥₹\uffe5]|(?:[A-Za-z]{{1,3}})\$)(?:{_OCR_SCALE_SFX})?"
_OCR_UNIT = re.compile(
    rf"^(?:%|pct|pp|bps?|basis|points?|percentage|x|times|{_OCR_SCALE_SFX}|"
    r"thousand|million|billion|trillion|years?|yrs?|months?|mos?|days?|notches?|"
    rf"percent|turns?|pts?|p\.a\.?|dollars?|euros?|pounds?|(?-i:SFr|Fr\.?)|{_OCR_ISO_TOK})$",
    re.IGNORECASE,
)
_OCR_CCY = re.compile(rf"^(?:[-+\u2212\u2013\u2014]|{_OCR_SYM_CCY})$", re.IGNORECASE)
_OCR_FRACTION = re.compile(r"^\d+/\d+%?$")
_OCR_QUARTER_TYPO = re.compile(r"^(?:o|qo)([1-4])$", re.IGNORECASE)
_OCR_HEADER_UNIT_CUE = re.compile(
    rf"\(\s*(?:in\s+)?(?:%|x|bps|years?|months?|(?:{_OCR_SYM_CCY}|{_OCR_ISO_TOK})"
    rf"(?:\s+(?:in\s+)?(?:{_OCR_SCALE_SFX}|(?:thousand|million|billion|trillion)s?))?)\s*\)"
    r"|\b(?:leverage|ebitda|coupon|tenor|margin|spread|yield|capex|revenue|debt|fcf"
    r"|dscr|ltv|interest\s+coverage|multiple|cash|liquidity|net\s+sales"
    r"|operating\s+profit|net\s+income|tier)\b",
    re.IGNORECASE,
)
_INVENTORY_H3_CF = frozenset(
    {"search log", "search coverage", "source coverage and gaps", "evidence search log"}
)
_INVENTORY_LABELS_CF = frozenset(
    {
        "supplied issuer documents",
        "supplied issuer documents and prior analyses",
        "supplied issuer reports",
        "discovery scope",
        "search scope",
        "search record",
        "scope",
    }
)
_INVENTORY_H4_SEARCH_CF = frozenset(
    {
        "search and disconfirmation record",
        "search record",
        "evidence search record",
        "search and source coverage",
        "evidence search and scope ledger",
        "search record and source reconciliation",
        "evidence coverage and data gate",
    }
)
_INVENTORY_H4_SOURCE_REG_CF = frozenset(
    {
        "t2 effective source register",
        "t4.1 source register",
    }
)
_INVENTORY_H4_CF = _INVENTORY_H4_SEARCH_CF | _INVENTORY_H4_SOURCE_REG_CF
_INVENTORY_BASIS_RE = re.compile(r"^\s*\*{0,2}basis\s*:", re.IGNORECASE)
_INVENTORY_FINANCIAL_RE = re.compile(
    rf"(?:{_OCR_SYM_CCY}\s*[-\u2212]?\d|\d\s*{_OCR_SYM_CCY}"
    rf"|(?:^|[^A-Za-z]){_OCR_ISO_TOK}\s*[-\u2212]?\d|\d\s*{_OCR_ISO_TOK}(?![A-Za-z])"
    rf"|\b(?-i:SFr|Fr\.?)\s*[-\u2212]?\d|\d\s*(?-i:SFr|Fr\.?)(?![A-Za-z])|\d\s*%"
    r"|\d\s*(?:pct|percent|bps?|basis\s+points?|x|times|dollars?|euros?|pounds?"
    r"|(?-i:m)|b|k|tn|mln|mio|bln|mm|mn|bn|thousand|million|billion|trillion)\b"
    r"|\bbps\b|\d{1,3}(?:,\d{3})+|\d+\.\d+)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _OcrContext:
    index: KeyIndex
    ocr_pages: Mapping[str, frozenset[int]]
    page_counts: Mapping[str, int]


class _OcrSegment(NamedTuple):
    line_no: int
    text: str
    row_src: str | None
    is_inventory_row: bool


def _clean_ocr_token(raw: str) -> str:
    tok = raw.lstrip("\"'“‘«„[{")
    while tok and (
        tok[-1] in ",;:?!\"'”’»„/"
        or (tok[-1] == "." and not re.search(r"\d\.\.$", tok))
        or (tok[-1] == ")" and tok.count(")") > tok.count("("))
        or (tok[-1] == "]" and tok.count("]") > tok.count("["))
    ):
        tok = tok[:-1]
    return tok


def _ocr_cue(tok: str) -> bool:
    return bool(tok and (_OCR_CCY.fullmatch(tok) or _OCR_UNIT.fullmatch(tok)))


def _join_ocr_token(tokens: Sequence[str], idx: int) -> tuple[bool, str]:
    tok = tokens[idx]
    prev_t = tokens[idx - 1] if idx > 0 else ""
    next_t = tokens[idx + 1] if idx + 1 < len(tokens) else ""
    prev_cue = prev_t if _ocr_cue(prev_t) else ""
    is_k_space = re.fullmatch(r"\d{1,3}", tok) and re.fullmatch(r"\d{3}(?:[,.]\d+)?", next_t)
    next_cue = next_t if (_ocr_cue(next_t) or _OCR_FRACTION.fullmatch(next_t) or is_k_space) else ""
    if re.fullmatch(r"[0-9]", tok) and not (prev_cue or next_cue):
        return True, tok
    return False, "|".join(p for p in (prev_cue, tok, next_cue) if p).replace("\u2212", "-").lower()


def _extract_ocr_tokens(
    text: str, *, skip_quarter_for: str | None = None
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tokens = [c for raw in _OCR_SPLIT.findall(text) if (c := _clean_ocr_token(raw))]
    plain = frozenset(tok.replace("\u2212", "-").lower() for tok in tokens)
    sig: set[str] = set()
    bare1: set[str] = set()
    for idx, tok in enumerate(tokens):
        if not re.search(r"\d", tok):
            continue
        prev_t = tokens[idx - 1] if idx > 0 else ""
        next_t = tokens[idx + 1] if idx + 1 < len(tokens) else ""
        if (
            skip_quarter_for is not None
            and not _ocr_cue(prev_t)
            and (qm := _OCR_QUARTER_TYPO.fullmatch(tok)) is not None
            and re.fullmatch(r"20\d\d", next_t)
            and re.search(rf"\bq{qm[1]}\s+{next_t}\b", skip_quarter_for, re.IGNORECASE) is not None
        ):
            continue
        is_b1, item = _join_ocr_token(tokens, idx)
        (bare1 if is_b1 else sig).add(item)
    return frozenset(sig), frozenset(bare1), plain


def _ocr_added_has_new_figure(page_text: str) -> bool:
    """True when no-text-layer (`OCR_MARK`) or OCR-added text introduces a new figure."""
    if f"[{OCR_MARK}" in page_text:
        return True
    marker = f"[{OCR_ADDED_MARK}"
    if marker not in page_text:
        return False
    native, rest = page_text.split(marker, 1)
    if "]" not in rest:
        return True
    ocr_added = rest.split("]", 1)[1]
    nat_sig, nat_b1, nat_plain = _extract_ocr_tokens(native)
    ocr_sig, ocr_b1, _ = _extract_ocr_tokens(ocr_added, skip_quarter_for=native)
    if ocr_sig - (nat_sig | nat_plain) or (ocr_b1 and _OCR_HEADER_UNIT_CUE.search(ocr_added)):
        return True
    new_b1 = ocr_b1 - nat_b1 - nat_plain
    return len(new_b1) >= 3 or bool(new_b1 and _OCR_HEADER_UNIT_CUE.search(native))


def _ocr_pages_and_counts(task: HandoffTask) -> tuple[dict[str, frozenset[int]], dict[str, int]]:
    found: dict[str, frozenset[int]] = {}
    counts: dict[str, int] = {}
    for name, raw in task.sources.items():
        if raw.startswith(b"%PDF"):
            ps = _pages(name, raw)
            if pages := frozenset(n for n, t in enumerate(ps, 1) if _ocr_added_has_new_figure(t)):
                found[name], counts[name] = pages, len(ps)
    return found, counts


def _ocr_pages(task: HandoffTask) -> dict[str, frozenset[int]]:
    return _ocr_pages_and_counts(task)[0]


_DEFAULT_OCR_PAGES = _ocr_pages


_TABLE_SEP = re.compile(r":?-{3,}:?")


def _marked_ocr(line: str) -> bool:
    """The segment (a Basis line or one table cell) carries `read by OCR` as its own item."""
    segment = line.strip()
    if segment.startswith(BASIS_LINE):
        items = segment.removeprefix(BASIS_LINE).removesuffix(".").split("; ")
    else:
        items = [item.removesuffix(".") for item in segment.split("; ")]
    return BASIS_OCR in (item.strip() for item in items)


def _ocr_marks(segment: str) -> tuple[bool, list[tuple[int, int]]]:
    """Return a whole-segment mark and the offsets of marked items inside parentheses."""
    if "(" not in segment or segment.strip().startswith(BASIS_LINE):
        return _marked_ocr(segment), []
    groups: list[tuple[int, int]] = []
    stack: list[tuple[int, list[tuple[int, int]]]] = []
    item_start = 0
    for token in re.finditer(r"[()]|; ", segment):
        if token[0] == "(":
            stack.append((token.end(), []))
        elif token[0] == ")" and stack:
            start, items = stack.pop()
            items.append((start, token.start()))
            for previous, (start, end) in pairwise(items):
                if segment[start:end].strip() == BASIS_OCR:
                    groups.append(previous)
        elif token[0] == "; ":
            if stack:
                start, items = stack[-1]
                items.append((start, token.start()))
                stack[-1] = (token.end(), items)
                continue
            if segment[item_start : token.start()].removesuffix(".").strip() == BASIS_OCR:
                return True, []
            item_start = token.end()
    return segment[item_start:].rstrip().removesuffix(".").strip() == BASIS_OCR, groups


def _table_cells(line: str) -> list[str]:
    inner = line.strip()[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return [cell.replace("\\|", "|").strip() for cell in re.split(r"(?<!\\)\|", inner)]


def _row_source(
    cells: Sequence[str], headers: Sequence[str] | None, sources: Mapping[str, str]
) -> str | None:
    if headers is not None:
        for index, header in enumerate(headers):
            if (
                header.strip("`* ").lower() in SOURCE_ID_HEADERS
                and index < len(cells)
                and (found := sources.get(" ".join(cells[index].strip("`* ").split())))
            ):
                return found
    return sources.get(" ".join(cells[0].strip("`* ").split())) if cells else None


def _update_ocr_headings(line: str, headings: dict[int, str]) -> None:
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) <= 3 and (heading := heading_of(stripped)) is not None:
        level, title = heading
        for lvl in range(level, 7):
            headings.pop(lvl, None)
        headings[level] = re.sub(r"[ \t]+#+[ \t]*$", "", title).strip().casefold()


def _is_inventory_row(cells: Sequence[str], headings: Mapping[int, str]) -> bool:
    if headings.get(2, "") != "findings" or len(cells) < 2:
        return False
    for cell in cells:
        if _INVENTORY_FINANCIAL_RE.search(cell) or _INVENTORY_BASIS_RE.match(cell):
            return False
    h3, first = headings.get(3, ""), cells[0].strip()
    first_cf = first.casefold()
    if h3 in _INVENTORY_H3_CF and headings.keys().isdisjoint((4, 5, 6)):
        return (first == "S00" and "search corpus" in cells[1].strip().casefold()) or (
            first_cf in _INVENTORY_LABELS_CF
        )
    if h3.startswith("analytical appendix") and headings.keys().isdisjoint((5, 6)):
        h4_norm = re.sub(r"[\s\-\u2013\u2014]+", " ", headings.get(4, "")).strip()
        return h4_norm in _INVENTORY_H4_CF or (
            h4_norm == "t6 evidence trace" and first_cf == "search record"
        )
    return False


def _ocr_segments(lines: Sequence[str], source_names: Mapping[str, str]) -> Iterator[_OcrSegment]:
    headers: list[str] | None = None
    headings: dict[int, str] = {}
    fence: tuple[str, int] | None = None
    in_comment = False
    for line_no, raw in enumerate(lines, 1):
        line, fence, in_comment = _unwrap_line(raw, fence, in_comment)
        if line is None:
            headers = None
            yield _OcrSegment(line_no, raw, None, False)
            continue
        if not line.lstrip().startswith("|"):
            headers = None
            _update_ocr_headings(line, headings)
            yield _OcrSegment(line_no, line, None, False)
            continue
        cells = _table_cells(line)
        if headers is None and line_no < len(lines) and lines[line_no].lstrip().startswith("|"):
            sep = _table_cells(lines[line_no])
            if len(sep) == len(cells) and all(_TABLE_SEP.fullmatch(c) for c in sep):
                headers = cells
                continue
        if all(_TABLE_SEP.fullmatch(c) for c in cells):
            continue
        row_src = _row_source(cells, headers, source_names)
        inv = _is_inventory_row(cells, headings)
        for col_index, cell in enumerate(cells):
            yield _OcrSegment(line_no, cell, row_src if col_index > 0 else None, inv)


def _citation_ends(segment: str, index: KeyIndex) -> dict[int, int]:
    """Map each `scan()` citation start offset in `segment` to its regex match end."""
    ends: dict[int, int] = {}
    for match in index.pattern.finditer(segment):
        spelled = match.groupdict().get("key")
        offset = len(spelled) - len(spelled.lstrip()) if isinstance(spelled, str) else 0
        ends[match.start() + offset] = match.end()
    return ends


def _bounded_citation_snippet(segment: str, pos: int, end_pos: int | None) -> str:
    raw = segment[pos : end_pos if end_pos is not None else min(len(segment), pos + 60)]
    cleaned = " ".join(raw.replace("`", "").replace("\r", " ").replace("\n", " ").split())
    return cleaned if len(cleaned) <= 60 else f"{cleaned[:57].rstrip()}..."


def _scan_ocr_segment(
    segment: _OcrSegment,
    context: _OcrContext,
    flagged: dict[tuple[str, int], list[tuple[int, str]]],
) -> None:
    marked, groups = _ocr_marks(segment.text)
    if marked:
        return
    ends = _citation_ends(segment.text, context.index)
    row_key = Resolved(segment.row_src, None, segment.row_src) if segment.row_src else None
    for pos, loc in scan(segment.text, context.index, row_key=row_key):
        if loc["kind"] != "issuer_page":
            continue
        target, first, page_end = loc["source"], loc["page"], loc["page_end"]
        if target is None or first is None or target not in context.ocr_pages:
            continue
        end_pos = ends.get(pos)
        group_end = end_pos if end_pos is not None else pos + 1
        if any(start < group_end <= end for start, end in groups):
            continue
        if (
            segment.is_inventory_row
            and not segment.text.strip().startswith(BASIS_LINE)
            and BASIS_LINE not in segment.text
            and first == 1
            and page_end is not None
            and page_end == context.page_counts.get(target)
            and page_end >= 3
        ):
            continue
        span = range(first, (page_end or first) + 1)
        site = (segment.line_no, _bounded_citation_snippet(segment.text, pos, end_pos))
        for number in sorted(context.ocr_pages[target]):
            if number in span and site not in (sites := flagged.setdefault((target, number), [])):
                sites.append(site)


def _format_ocr_issue(name: str, number: int, sites: Sequence[tuple[int, str]]) -> str:
    shown = ", ".join(f"line {line_no} ({snippet})" for line_no, snippet in sites[:3])
    extra = f", +{len(sites) - 3} more" if len(sites) > 3 else ""
    site_note = f" Unmarked citations: {shown}{extra}." if sites else ""
    return (
        f"`{name}` page {number} was read by OCR, so its figures may be misread: check each "
        "figure taken from it against the original's arithmetic or another page, then add "
        f"`; {BASIS_OCR}` as its own item after the citation in the Basis line or Source cell, "
        f"as in `{name}, page {number}; {BASIS_OCR}`.{site_note}"
    )


def _ocr_citation_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """A line or table cell that cites a page read by OCR, in any page form the issuer library
    draws as that file's page (`credit_os_chips` patterns, including table `row_source`), must
    carry `read by OCR` as its own item: OCR digits are not trusted unchecked (CP1H-R23.23). One
    issue per page. A recheck repeats it only where the answer's first judgement gave it
    (`HandoffTask.prior_issues`), as `_unstated_scale` does: an answer judged before OCR could
    read its page never saw OCR text."""
    prior = task.prior_issues
    if prior == ():
        return ()  # accepted before: nothing to repeat, and no page is read again for it
    if _ocr_pages is _DEFAULT_OCR_PAGES:
        ocr_pages, page_counts = _ocr_pages_and_counts(task)
    else:
        ocr_pages = _ocr_pages(task)
        page_counts = {
            name: len(_pages(name, raw))
            for name in ocr_pages
            if (raw := task.sources.get(name)) is not None and raw.startswith(b"%PDF")
        }
    if not ocr_pages:
        return ()
    context = _OcrContext(key_index(tuple(sorted(task.sources))), ocr_pages, page_counts)
    source_names = {" ".join(name.split()): name for name in task.sources}
    flagged: dict[tuple[str, int], list[tuple[int, str]]] = {}
    for seg in _ocr_segments(physical_lines(text), source_names):
        _scan_ocr_segment(seg, context, flagged)
    return tuple(
        _format_ocr_issue(name, number, sites)
        for (name, number), sites in sorted(flagged.items())
        if prior is None
        or any(i.startswith(f"`{name}` page {number} was read by OCR") for i in prior)
    )


def _visible_source_lines(text: str) -> Iterator[tuple[str, tuple[int, str] | None]]:
    fence = None
    in_comment = False
    for raw in physical_lines(text):
        line, fence, in_comment = _unwrap_line(raw, fence, in_comment)
        if line is None:
            continue
        # _unwrap_line preserves table-id comments for other consumers.
        line, _ = _strip_comments(line, False)
        stripped = line.lstrip()
        heading = heading_of(stripped) if len(line) - len(stripped) <= 3 else None
        yield line, heading


def _source_lines(text: str) -> tuple[list[str], list[str]]:
    """Keep subsections, ignoring hidden headings and examples."""
    ordinal_lines: list[str] = []
    handoff_lines: list[str] = []
    inside = False
    for line, heading in _visible_source_lines(text):
        if heading and heading[0] <= 2:
            if inside:
                break
            inside = heading == (2, "Sources")
        elif inside:
            ordinal_lines.append(line)
            handoff_lines.append("" if heading else line)
    return ordinal_lines, handoff_lines


_SOURCE_DIGEST = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
_PRODUCER_HEADERS = frozenset({"producer", "module", "handoff", "upstream", "code", "module code"})
_NON_OWNER_HEADERS = frozenset({"use", "notes", "note", "date", "document date"})
_LIST_ITEM = re.compile(r"^(\s*)(?:[-+*]|\d+[.)])\s")


def _is_table_separator(line: str) -> bool:
    stripped = line.strip()
    if "|" not in stripped:
        return False
    cells = _table_cells(stripped if stripped.startswith("|") else "|" + stripped)
    return bool(cells) and all(re.fullmatch(r":?-+:?", cell.strip()) for cell in cells)


def _is_descriptive_column(col: int, label: str, digest_col: int) -> bool:
    return label == "document" or (col < min(digest_col, 2) and label not in _NON_OWNER_HEADERS)


def _ordered_owners(cells: list[str], headers: list[str], index: int) -> tuple[str, str, str]:
    primary: list[str] = []
    source: list[str] = []
    fallback: list[str] = []
    for col, (label, cell) in enumerate(zip(headers, cells, strict=False)):
        if label in _PRODUCER_HEADERS:
            primary.append(cell)
        elif label == "source":
            source.append(cell)
        elif _is_descriptive_column(col, label, index):
            fallback.append(cell)
    return " ".join(primary), " ".join(source), " ".join(fallback)


def _table_source_fields(cells: list[str], headers: list[str]) -> tuple[str, str, str, str]:
    if headers:
        index = headers.index("sha256")
        owners = _ordered_owners(cells, headers, index)
        return *owners, cells[index] if index < len(cells) else ""
    # Historical rows put the digest before any use notes.
    for index, cell in enumerate(cells):
        if _SOURCE_DIGEST.search(cell):
            return "", "", " ".join(cells[: min(index, 2)]), cell
    return "", "", "", ""


def _line_indent(line: str) -> int:
    return len(line[: len(line) - len(line.lstrip())].expandtabs(4))


def _has_entity(line: str, producers: re.Pattern[str], pinned: re.Pattern[str] | None) -> bool:
    return bool(producers.search(_strip_pinned(line, pinned))) or bool(
        pinned and pinned.search(line)
    )


def _pop_stack(stack: list[tuple[int, bool, list[str]]], min_indent: int) -> Iterator[str]:
    while stack and stack[-1][0] >= min_indent:
        _, _, parts = stack.pop()
        yield " ".join(parts)


def _add_list_item(
    stack: list[tuple[int, bool, list[str]]],
    indent: int,
    bullet: re.Match[str],
    producers: re.Pattern[str],
    pinned: re.Pattern[str] | None,
) -> None:
    line = bullet.string
    owns = _has_entity(line, producers, pinned)
    # A Use property can mention a downstream producer without starting a handoff.
    is_use = line[bullet.end() :].lstrip().lower().startswith("use:")
    if is_use and not _SOURCE_DIGEST.search(line) and not (pinned and pinned.search(line)):
        owns = False
    if not owns and stack and stack[-1][1]:
        stack[-1][2].append(line.strip())
    else:
        stack.append((indent, owns, [line]))


def _join_list_items(
    lines: list[str], producers: re.Pattern[str], pinned: re.Pattern[str] | None
) -> Iterator[str]:
    stack: list[tuple[int, bool, list[str]]] = []
    for line in lines:
        if not line.strip() or "|" in line:
            yield from _pop_stack(stack, -1)
            yield line
            continue

        bullet = _LIST_ITEM.match(line)
        indent = len(bullet[1].expandtabs(4)) if bullet else _line_indent(line)
        yield from _pop_stack(stack, indent)
        if bullet:
            _add_list_item(stack, indent, bullet, producers, pinned)
        elif (
            stack
            and stack[-1][1]
            and not (producers.search(_strip_pinned(line, pinned)) and _SOURCE_DIGEST.search(line))
        ):
            stack[-1][2].append(line.strip())
        else:
            yield line
    yield from _pop_stack(stack, -1)


def _source_fields(
    lines: list[str], producers: re.Pattern[str], pinned: re.Pattern[str] | None
) -> Iterator[tuple[str, str, str, str]]:
    headers: list[str] = []
    for line in _join_list_items(lines, producers, pinned):
        if _is_table_separator(line):
            continue
        if "|" not in line or _LIST_ITEM.match(line):
            headers = []
            yield "", "", line, line
            continue
        cells = _table_cells(line if line.lstrip().startswith("|") else "|" + line)
        labels = [cell.strip("*_` ").lower() for cell in cells]
        if "sha256" in labels and not _SOURCE_DIGEST.search(line):
            headers = labels
            continue
        yield _table_source_fields(cells, headers)


def _pinned_pattern(names: Sequence[str]) -> re.Pattern[str] | None:
    ordered = sorted((name for name in names if name), key=len, reverse=True)
    if not ordered:
        return None
    escaped = "|".join(map(re.escape, ordered))
    return re.compile(
        rf"(?<![A-Za-z0-9./-])(?<![A-Za-z0-9]_)(?:{escaped})"
        rf"(?![A-Za-z0-9/-]|\.(?=[A-Za-z0-9_./-])|_(?=[A-Za-z0-9]))"
    )


def _strip_pinned(text: str, pattern: re.Pattern[str] | None) -> str:
    return pattern.sub(" ", text) if pattern else text


def _ordinal_issues(lines: list[str], sources: Mapping[str, bytes]) -> Iterator[str]:
    body = _strip_pinned("\n".join(lines), _pinned_pattern(list(sources)))
    locators = re.findall(r"(?<![A-Za-z0-9.-])(?<![A-Za-z0-9]_)input-\d+(?:/[^\s|`,)]*)?", body)
    for locator in dict.fromkeys(match.rstrip("*_") for match in locators):
        yield f"Replace `{locator}` in ## Sources with the module code or exact file name."


def _pinned_digests(
    owner: str, pinned: re.Pattern[str], sources: Mapping[str, bytes], hashes: dict[str, str]
) -> Iterator[tuple[int, str]]:
    for pin in pinned.finditer(owner):
        filename = pin.group()
        if filename not in hashes:
            hashes[filename] = _sha(sources[filename])
        yield pin.start(), hashes[filename]


def _discard_pinned_digests(
    owner: str,
    pins: Iterator[tuple[int, str]],
    digests: set[str],
    expected: str | None,
    producers: re.Pattern[str],
) -> None:
    for start, digest in pins:
        if digest == expected:
            continue
        digests.discard(digest)
        # A leading prior file owns the row even if its description repeats a code.
        if expected and not producers.search(owner[:start]):
            digests.discard(expected)


def _row_producer(
    primary: str,
    source: str,
    fallback: str,
    producers: re.Pattern[str],
    pinned: re.Pattern[str] | None,
) -> tuple[re.Match[str] | None, str]:
    explicit = producers.search(_strip_pinned(primary, pinned))
    if explicit:
        return explicit, "primary"
    if pinned and pinned.search(source):
        return None, ""
    match = producers.search(source)
    if match:
        return match, "source"
    match = producers.search(_strip_pinned(fallback, pinned))
    return (match, "fallback") if match else (None, "")


def _handoff_rows(
    lines: list[str], required: Mapping[str, str], sources: Mapping[str, bytes]
) -> Iterator[tuple[str, set[str]]]:
    codes = "|".join(map(re.escape, sorted(required, key=len, reverse=True)))
    producers = re.compile(
        rf"(?<![A-Za-z0-9/\\-])(?<![A-Za-z0-9][._])"
        rf"(?:{codes}|CP-[A-Z0-9]+(?:-[A-Z0-9]+)*)"
        rf"(?![A-Za-z0-9/\\-]|[._](?=[A-Za-z0-9]))"
    )
    pinned = _pinned_pattern(list(sources.keys() - required.keys() - {CONTEXT_SOURCE_ID}))
    pinned_hashes: dict[str, str] = {}
    for primary, source, fallback, field in _source_fields(lines, producers, pinned):
        producer, role = _row_producer(primary, source, fallback, producers, pinned)
        if not producer:
            continue
        name = producer.group()
        digests = set(_SOURCE_DIGEST.findall(field))
        expected = required.get(name)
        if pinned and role == "fallback":
            pins = _pinned_digests(fallback, pinned, sources, pinned_hashes)
            _discard_pinned_digests(fallback, pins, digests, expected, producers)
        yield name, digests


def _paired_handoff_issues(
    lines: list[str], required: Mapping[str, str], sources: Mapping[str, bytes]
) -> Iterator[str]:
    matched: set[str] = set()
    for name, digests in _handoff_rows(lines, required, sources):
        expected = required.get(name)
        if expected in digests:
            matched.add(name)
            digests.remove(expected)
        if digests and (expected or digests.intersection(required.values())):
            yield f"Correct the conflicting sha256 for {name} in ## Sources."
    for name in required:
        if name not in matched:
            yield f"List the current {name} handoff with its exact sha256."


def _handoff_source_issues(task: HandoffTask, text: str) -> Iterator[str]:
    instructions = task.instructions
    head = instructions if isinstance(instructions, str) else instructions.decode("utf-8")
    required = {name: _sha(raw) for name, raw in task.handoffs.items() if not is_audit_id(name)}
    if SOURCES_PROVENANCE_CONTRACT not in head:
        for name, digest in required.items():
            if digest not in text:
                yield f"List the current {name} handoff with its exact sha256."
        return
    ordinal_lines, handoff_lines = _source_lines(text)
    yield from _ordinal_issues(ordinal_lines, task.sources)
    if required:
        yield from _paired_handoff_issues(handoff_lines, required, task.sources)


def _checker_task(task: HandoffTask) -> HandoffTask:
    """The carry and method checks consume the original UTF-8 instruction bytes."""
    if isinstance(task.instructions, str):
        return HandoffTask(**{**vars(task), "instructions": task.instructions.encode("utf-8")})
    return task


def _source_issues(task: HandoffTask, text: str) -> list[str]:
    issues = list(_source_gate_issues(task, text))  # first: a gated draft is rewritten
    if task.run.as_of.isoformat() not in text:
        issues.append(f"State the as-of date {task.run.as_of} in ## Request.")
    issues.extend(_handoff_source_issues(task, text))
    evidence = {_sha(v) for k, v in task.sources.items() if k != CONTEXT_SOURCE_ID}
    if not any(digest in text for digest in evidence):
        issues.append("List each issuer source relied on with its exact name and sha256.")
    return issues


def _adapter_issue(
    layout: MarkdownLayout,
    task: HandoffTask,
    routes: tuple[MarkdownRoute, ...],
    raw: bytes,
    faults: Sequence[str],
) -> str | None:
    try:
        if routes:
            own = layout.model_copy(
                update={
                    "blocks": tuple(dict.fromkeys(r.block_id for r in routes)),
                    "routes": routes,
                    "front": tuple(r for r in layout.front if r.module_id == task.module_id),
                }
            )
            with tempfile.TemporaryDirectory() as temporary:
                (Path(temporary) / "answer.md").write_bytes(raw)
                answer = HandoffInput(path="answer.md", sha256=_sha(raw))
                delivery = DeliveryRequest(
                    run=task.run, handoffs={task.module_id: answer}, layout=own
                )
                markdown_files(delivery, Path(temporary))
        else:
            require_issuer(
                task.run, layout.issuer_aliases, task.module_id, raw.decode("utf-8").splitlines()
            )
            literal_module(task.module_id, raw)
    except ValueError as error:
        # its table error, listed below: the same text, or with the scan's hint after it
        listed = any(f in (str(error), str(error) + BLANK_SPLITS) for f in faults)
        if not listed:
            return f"The report adapter refused this handoff: {error}"
    return None


def checker(layout: MarkdownLayout) -> Check:
    """Anchors and report selectors for one module's answer, so a defect is repaired inside the
    module's loop rather than found at delivery after every module was paid for."""
    from deploy_workflow.owners.cpos_launch_tables import parser_parity_issues

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        text = raw.decode("utf-8")
        issues = _source_issues(task, text)
        task = _checker_task(task)
        issues += [
            *prose_issues(
                text,
                {m: v.decode("utf-8") for m, v in task.accepted.items()},
                exempt_blocked_repeats=has_carry_marker(task),
            ),
            *figure_issues(text, exact=task.module_id == "CP-8"),
            *_ocr_citation_issues(task, text),
            *calc_issues(text),
            *_front_matter_score_issues(text),
        ]
        if task.module_id == "CP-L10":
            issues += _key_figure_issues(task, text)
        if task.module_id == "CP-8":
            sent = [*task.handoffs.values()] + [
                raw for name, raw in task.sources.items() if name.startswith(PRIOR_PREFIX)
            ]
            issues += cp8_issues(
                text, json.loads(task.sources[PACK_NAME]), [item.decode("utf-8") for item in sent]
            )
        routes = tuple(r for r in layout.routes if r.module_id == task.module_id)
        faults = table_faults(text)  # every malformed table, so one review names them all
        refusal = _adapter_issue(layout, task, routes, raw, faults)
        if refusal:
            issues.append(refusal)
        issues += [
            *faults,
            *[
                issue
                for route in routes
                if route.kind == "chart"
                for issue in chart_issues(text, route, money=money_unit(text))
            ],
            *_owned_issues(task.module_id, routes, text, task.handoffs.get("CP-1"), task.run),
            *posture_issues(task.module_id, text),
            *screen_issues(task.module_id, text, task.run.pathway),
            *scorecard_issues(task.module_id, text),
            *_method_issues(task, text),
            *carry_issues(task, text),
            *_pinned_scenario_issues(task, text),
            *_designation_issues(task, text),
        ]
        if not (_blocked_at_gate(text) or refusal):
            issues += parser_parity_issues(text, faults, issues)
        pin = f"\n\n{cpos_forecast.FORECAST_LINES_PIN}.".encode()
        require_lines = pin in task.instructions.partition(METHOD_MARK.encode())[0]
        forecast = _forecast_issues(
            task, text, require_lines=require_lines, prior=task.prior_issues
        )
        return (*issues, *forecast)

    return check


def _method_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    instructions = task.instructions.partition(METHOD_MARK.encode())[0]
    phases = task.run.phase_selection.get(task.module_id, ())
    issues = list(
        register_issues(
            task.module_id, text, task.run.pathway, phases, instructions=task.instructions
        )
    )
    if phases:
        label = cpos_launch_methods.scope_label(phases)
        if not _has_scope_line(text, label):
            issues.append(f"Include this line in ## Request: {label}")
    if cpos_launch_methods.method_check_enabled(task.module_id, task.run.phase_selection):
        upstream = method_scripts.upstream_texts(task.handoffs)
        with cpos_launch_methods.judging_scope(task.instructions):
            issues += method_scripts.issues(
                task.module_id, text, upstream, fy_pairs=period_columns_pinned(task.instructions)
            )
    if f"\n\n{READER_METADATA_PIN}.".encode() in instructions:
        issues += lead_issues(task.module_id, text)
        issues += gap_severity_issues(task.module_id, text)
    if f"\n\n{coverage_pin(task.module_id)}.".encode() in instructions:
        source = text if task.module_id == "CP-1" else task.handoffs.get("CP-1", b"").decode()
        issues += coverage_issues(
            task.module_id,
            text,
            money=money_unit(source),
            cash_bridge=f"\n\n{CASH_BRIDGE_PIN}.".encode() in instructions,
            capital_structure=f"\n\n{CAPITAL_STRUCTURE_PIN}.".encode() in instructions,
        )
    if f"\n\n{SPLIT_CELLS_PIN}.".encode() in instructions:
        issues += split_cell_issues(task.module_id, text, as_of=task.run.as_of.isoformat())
    if task.module_id == "CP-3D" and f"\n\n{MARKET_YIELD_PIN}.".encode() in instructions:
        context = load_context(task.sources[CONTEXT_SOURCE_ID])
        cutoff = effective_cutoff(task.run.as_of, context.run.cutoff)
        issues += market_yield_issues(text, cutoff.isoformat())
    if task.module_id == "CP-2E" and f"\n\n{RATE_GRID_PIN}.".encode() in instructions:
        issues += rate_grid_issues(text)
    return (*issues, *_shared_method_issues(task, text, phases))


def _has_scope_line(text: str, label: str) -> bool:
    try:
        return any(line == label for _, line in section(text.splitlines(), "Request", (2,)))
    except ValueError:
        return False


def _shared_method_issues(task: HandoffTask, text: str, phases: tuple[str, ...]) -> tuple[str, ...]:
    with cpos_launch_methods.judging_scope(task.instructions):
        if not phases:
            return method_scripts.shared_issues(task.module_id, text, task.run.pathway)
        return tuple(
            method_scripts.issue(outcome)
            for outcome in method_scripts_completeness.scoped_outcomes(
                task.module_id, text, task.run.pathway, phases
            )
            if outcome.status in method_scripts.SENT_BACK
        )


def _key_figure_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """CP-L10's Key figures against the CP-1 handoff it was sent; none sent is a refusal."""
    if "CP-1" not in task.handoffs:
        missing = "Key figures cannot be checked against the financial foundation: no CP-1 handoff."
        return (missing,)
    return key_figures_issues(text, task.handoffs["CP-1"].decode("utf-8"))


# The refusals about a facility: the two `parse` raises itself (`_check_facilities`, `_to_millions`)
# and a schema refusal whose own first path is `facilities` (or the unique-names rule, which the
# schema reports at the root). A model-written key or quoted text that merely contains `facilit`
# is not one.
_FACILITY_REFUSAL = re.compile(
    r"^[\w-]+: (?:facility |scheduled repayments total |\w+_drivers states debt_repayment"
    r"|the facilities that leave have undrawn amounts totalling "
    r"|forecast inputs: (?:\d+ problems; first: )?"
    r"(?:facilities[.:]|\(root\): Value error, facility names must be unique))"
)
_BOTH_KEYS = re.compile(
    r"^[\w-]+: forecast inputs: (?:\d+ problems; first: )?base\.(\w+): Value error, an operand "
    r"names the `period` header or the `column` header, not both"
)
_BOTH_KEY_OPERAND = re.compile(
    r"base\.(\w+): Value error, an operand names the `period` header or the `column` header, "
    r"not both"
)
_UNNAMED_AT_SCALE = re.compile(r"^[\w-]+: a block at scale 1000 must name the row and period")


_NAME_THE_CELLS = (
    "Name the row and the period or column of each base operand; if you cannot, set every "
    "driver's values to [null, null, null] and say why in scope_limits."
)


def _unnamed_flow_issues(inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """The repair line when a flow operand states an amount and names no row, period or column.
    Acceptance only. `parse` and `model_files` are unchanged, so delivery reads a retained block
    as before; resume re-checks a retained CP-2G through acceptance (`cpos._handoff`), so one
    that names no cell is refused there (`cpos_retained_rejected`), fail-closed."""
    if all(
        inputs.base[key].amount is None
        or inputs.base[key].row
        or inputs.base[key].period
        or inputs.base[key].column
        for key in cpos_forecast.FLOWS
    ):
        return ()
    return (f"Forecast inputs: CP-2G: a block {cpos_forecast.UNNAMED_FLOW}. {_NAME_THE_CELLS}",)


def _reported_year_issues(
    task: HandoffTask, inputs: cpos_forecast.ForecastInputs
) -> tuple[str, ...]:
    """A forecast whose first year CP-1 already reports is sent back (owner items 9, amended
    ruling): the year meets the condition under which the history leaves it out and prints
    `IN_FORECAST` (`cpos_periods.reported_forecast_years`). Acceptance only: `parse` and
    `model_files` are unchanged, so delivery reads a retained block as before."""
    reported = cpos_periods.reported_forecast_years(task.handoffs["CP-1"].decode("utf-8"), inputs)
    if not reported:
        return ()
    last = int(reported[-1].removeprefix("FY"))
    advice = f"start the forecast after it (from FY{last + 1})."
    return (f"Forecast inputs: CP-1 reports {reported[-1]}; {advice}",)


def _base_operand_issue(message: str, name: str) -> str:
    return (
        f"Forecast inputs: {message.removesuffix('.')}. Correct the row, period, column or "
        f"amount of {name}; if you cannot, state {name} as missing: amount null, no row, "
        "period or column, and the reason."
    )


def _layer1_forecast_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    instructions = task.instructions.partition(METHOD_MARK.encode())[0]
    pin = f"{LAYER1_FORECAST_CHECK_PIN}. ".encode()
    if not (instructions.startswith(pin) or (b"\n\n" + pin) in instructions):
        return ()
    decline = (
        "To decline, set all seven drivers' values to [null, null, null] and give a reason "
        "in scope_limits."
    )
    try:
        cpos_forecast.require_layer1_acceptance(text)
    except cpos_forecast.BaseOperandError as error:
        return tuple(
            f"{_base_operand_issue(message, key)} {decline}" for key, message in error.problems
        )
    except ValueError as error:
        message = str(error).removesuffix(".")
        return (f"Forecast inputs: {message}. Correct the block. {decline}",)
    return ()


def _forecast_issues(
    task: HandoffTask,
    text: str,
    *,
    require_lines: bool = False,
    prior: tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    """Live run tdg-forecast-004 (2026-11-10): a forecast block delivery cannot parse is sent
    back for repair here, not dropped after payment. Declining (all null) stays the method's call
    and is accepted, so a model that cannot fix the block has a way to finish the run."""
    if task.module_id != "CP-2G" or "CP-1" not in task.handoffs:
        return _layer1_forecast_issues(task, text) if task.module_id == "CP-1" else ()
    try:
        inputs = cpos_forecast.parse(
            text, task.handoffs["CP-1"].decode("utf-8"), require_lines=require_lines
        )
    except cpos_forecast.BaseOperandError as error:
        return tuple(_base_operand_issue(message, key) for key, message in error.problems)
    except ValueError as error:
        message = str(error)
        stem = message.removesuffix(".")  # the sentences below add their own full stop
        operand = re.search(r"^[\w-]+: base (\w+)\b", message)
        if operand:  # a wrong row label should not cost the forecast
            return (_base_operand_issue(message, operand.group(1)),)
        if re.match(r"^[\w-]+: the handoff gives no forecast drivers", message):
            return ()  # declining stays the method's call
        both = _BOTH_KEYS.match(message)
        if both:
            names = list(dict.fromkeys(_BOTH_KEY_OPERAND.findall(message)))
            who = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
            advice = f"State either `period` or `column` for {who}, not both."
        elif _UNNAMED_AT_SCALE.match(message):
            advice = _NAME_THE_CELLS
        elif _FACILITY_REFUSAL.match(message):
            fallback = "write `facilities` as null and keep the drivers."
            advice = f"Correct the facilities; if you cannot, {fallback}"
        else:
            fix = "Correct the block; if you cannot, set every driver's values to "
            advice = f"{fix}[null, null, null] and say why in scope_limits."
        return (f"Forecast inputs: {stem}. {advice}",)
    return (
        _unnamed_flow_issues(inputs)
        or _reported_year_issues(task, inputs)
        or (
            *_unstated_scale(task, inputs, prior),
            *_unstated_currency(inputs),
            *_shock_issues(task, inputs),
            *_downside_issues(task, text, inputs),
        )
    )


_SCENARIO_MARKER = "<!-- table-id: T2DS.1 -->"
_MAX_LISTED_SCENARIOS = 8


def _t2ds_rows(cp2a: str) -> tuple[list[list[str]], str]:
    """The rows of table T2DS.1 (header, divider, data) and the reason when there are none."""
    lines = cp2a.replace("\r\n", "\n").split("\n")
    marker = [i for i, line in enumerate(lines) if line.strip() == _SCENARIO_MARKER]
    if len(marker) != 1:
        return [], f"the marker of table T2DS.1 appears {len(marker)} times"
    tail = lines[marker[0] + 1 :]
    rows: list[list[str]] = []
    for n, line in enumerate(tail):
        if line.startswith("|"):
            if "\\|" in line:
                return [], "a table line holds an escaped pipe"
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
        elif rows or line.strip():  # blank lines before the table are skipped
            if rows and "|" in next((after for after in tail[n:] if after.strip()), ""):
                return [], "a line with a pipe follows the table's last pipe line"
            break
    if len(rows) > 1 and not all(re.fullmatch(r"[-: ]+", cell) for cell in rows[1]):
        return [], "the second table row is not a divider"
    return rows, "" if len(rows) > 2 else "table T2DS.1 has no data rows"


def _t2ds_columns(header: list[str]) -> tuple[int, int] | None:
    cells = [cell.lower() for cell in header]
    found = [[i for i, cell in enumerate(cells) if name in cell] for name in _SCENARIO_COLUMNS]
    if any(len(each) != 1 for each in found) or found[0] == found[1]:
        return None
    return found[0][0], found[1][0]


_SCENARIO_COLUMNS = ("ebitda decline", "interest increase")


def _t2ds_pairs(rows: list[list[str]], columns: tuple[int, int]) -> list[tuple[str, str]] | str:
    """Every data row's two Shares, or the reason a row does not give them."""
    pairs = []
    for row in rows[2:]:  # the header and its divider are not scenarios
        read = [_share(row[i]) if i < len(row) else None for i in columns]
        if read[0] is None or read[1] is None:
            return f"a scenario row has a cell that does not open with a Share: {str(row)[:200]}"
        pairs.append((read[0], read[1]))
    return pairs


def _cp2a_scenarios(cp2a: str) -> tuple[tuple[str, str], ...]:
    """The (EBITDA decline, cash-interest increase) pairs of CP-2A's table T2DS.1, each as the
    Share its cell opens with. Empty (the check does not run) unless Python read the whole table
    without doubt: one marker, one cell for each column, every data row long enough and both its
    cells opening with a Share, and at least one row that is not the zero control. Documented
    fail-open: a repair round costs a paid call, so a block is sent back only for a table Python
    read completely; the reason is logged at WARNING."""
    rows, why = _t2ds_rows(cp2a)
    columns = _t2ds_columns(rows[0]) if not why else None
    if not why and columns is None:
        why = "the header lacks exactly one EBITDA decline cell and one interest increase cell"
    pairs = _t2ds_pairs(rows, columns) if columns else []
    if isinstance(pairs, str):
        why, pairs = pairs, []
    if not why and all(Decimal(s) == 0 and Decimal(k) == 0 for s, k in pairs):
        why = "no scenario row is other than the zero control"
    if why:
        log.warning("CP-2A scenarios not checked against downside_shock: %s", why)
        return ()
    return tuple(pairs)


def _written_shocks(text: str, *, skip_gaps: bool = False) -> list[dict[str, str]] | str:
    """T2DS.1's rows as `pins` compares them, or why they are not read. The columns are found by
    `_t2ds_columns`, the second also as `interest rate increase`. A cell `_share` does not read is
    passed on as typed: a plain decimal equal to the pin (`0.20000`) is accepted, anything else
    is a mismatch."""
    table = method_scripts.register_table(text, "T2DS.1")
    if isinstance(table, str):
        return table
    header, rows = table
    columns = _shock_columns(header)
    if columns is None:
        return "the header lacks exactly one EBITDA decline and one interest increase column"
    if skip_gaps:
        rows = [row for row in table[1] if not _gap_row(row, columns)]
    keys = ("ebitda_decline", "interest_increase")
    return [
        {k: _share(row[at]) or row[at] for k, at in zip(keys, columns, strict=True)} for row in rows
    ]


def _is_control(row: dict[str, str]) -> bool:
    return all(_share(cell) == cell and Decimal(cell) == 0 for cell in row.values())


def _pinned_scenario_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """CP-2A's T2DS.1 shocks equal the analyst's pinned scenarios (D-ORC-008). Asked only where
    the instructions state the pins, so a run prepared without them keeps its verdicts. Unlike
    `_cp2a_scenarios` this fails closed: an unread table would leave the pins unenforced. A module
    blocked at its gate that writes no T2DS.1 states no scenario."""
    instructions = task.instructions.partition(METHOD_MARK.encode())[0]
    if task.module_id != "CP-2A" or f"\n\n{CP2A_SCENARIOS_PIN}.".encode() not in instructions:
        return ()
    if _blocked_at_gate(text) and not _has_register(text, "T2DS.1"):
        return ()
    context = load_context(task.sources[CONTEXT_SOURCE_ID])
    rows = _written_shocks(text)
    if isinstance(rows, str):
        form = pins.form_from_context("CP-2A", context)
        pinned = cast("list[dict[str, str]]", form["scenarios"] if form else [])
        listed = "; ".join(f"{r['ebitda_decline']} / {r['interest_increase']}" for r in pinned)
        issue = (
            f"Pinned scenarios: table T2DS.1 cannot be compared with them ({rows}). Write it as "
            "the pinned scenarios section states. Pinned (EBITDA decline / cash-interest "
            f"increase): {listed}."
        )
        return (issue,)
    piece = context.assumptions.cp2a
    if piece is not None and len(rows) == len(piece.scenarios) + 1:
        control = next((i for i, row in enumerate(rows) if _is_control(row)), None)
        if control is not None:
            del rows[control]  # the unstressed control is not one of the analyst's scenarios
    return tuple(
        f"Pinned scenarios (CP-2A table T2DS.1): {line}."
        for line in pins.pin_issues_from_context("CP-2A", context, {"scenarios": rows})
    )


_DESIGNATIONS = ("control", "downside", "sensitivity")
_DESIGNATION_PREFIX = "Downside designation (CP-2A table T2DS.1): "


def _gap_cell(cell: str) -> bool:
    """A cell that opens with one of the method's gap words, or is blank."""
    text = re.sub(r"[*_`\s]+", " ", cell).strip().casefold()
    return not text or text.startswith(method_scripts.GAP_WORDS)


def _shock_columns(header: list[str]) -> tuple[int, int] | None:
    """The EBITDA decline and interest increase columns of a T2DS.1 header, as `pins` finds them
    (`interest rate increase` also reads)."""
    return _t2ds_columns([c.lower().replace("interest rate", "interest") for c in header])


def _gap_row(row: list[str], columns: tuple[int, int] | None = None) -> bool:
    """A data row that states a gap: its first filled cell opens with a gap word and, where the
    header's shock `columns` are known, its shock cells are gap wording or blank, so a row that
    states a shock is never a gap."""
    filled = [c for c in row if c.strip(" *_`")]
    if filled and not _gap_cell(filled[0]):
        return False
    return columns is None or all(_gap_cell(row[at]) for at in columns if at < len(row))


def _not_supplied(text: str) -> bool:
    """T2DS.1 is the method's gap: its table's data rows are all gap rows (`method_scripts.
    GAP_WORDS` or blank). A table that cannot be parsed counts when every filled cell on its pipe
    lines, header and separator apart, is gap wording. Nothing outside the table is read."""
    table = method_scripts.register_table(text, "T2DS.1")
    if not isinstance(table, str):
        columns = _shock_columns(table[0])
        return all(_gap_row(row, columns) for row in table[1])
    lines = method_scripts.register_table_lines(text, "T2DS.1")
    divided = len(lines) > 1 and all(
        re.fullmatch(r"[-: ]*", c.strip()) for c in lines[1].strip().strip("|").split("|")
    )
    cells = [
        c
        for line in (lines[2:] if divided else lines)
        for c in line.strip().strip("|").split("|")
        if c.strip()
    ]
    return bool(cells) and all(_gap_cell(c) for c in cells)


def _share_value(cell: str) -> Decimal | None:
    """The Share a shock cell reads as (`_share`), or None when it does not read as one."""
    read = _share(cell)
    return None if read is None else Decimal(read)


def _stressed(row: dict[str, str]) -> bool:
    """A row is stressed when a shock cell reads as a Share above 0 (`_share_value`)."""
    return any((v := _share_value(cell)) is not None and v > 0 for cell in row.values())


def _designation_rules(designations: list[str], shocks: list[dict[str, str]]) -> list[str]:
    """The rules the cells break; `shocks` holds each data row's shocks, aligned to the cells."""
    broken = [
        f"`{d}` is not Control, Downside or Sensitivity"
        for d in designations
        if d.casefold() not in _DESIGNATIONS
    ]
    flagged = [d.casefold() for d in designations]
    values = [[_share_value(cell) for cell in row.values()] for row in shocks]
    zero = [all(x == 0 for x in v) for v in values]  # an unreadable shock is not proof of zero
    stressed = [_stressed(row) for row in shocks]
    downside = flagged.count("downside")
    if downside != 1:
        broken.append(f"exactly one scenario must be `Downside`; found {downside}")
    if any(f == "downside" and z for f, z in zip(flagged, zero, strict=True)):
        broken.append("`Downside` is on the unstressed control row")
    controls = [st for f, st in zip(flagged, stressed, strict=True) if f == "control"]
    if len(controls) > 1:
        broken.append("more than one `Control` row")
    if any(controls):
        broken.append("`Control` is on a row with a shock")
    return broken


def _designation_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """CP-2A's T2DS.1, where the handoff writes one, designates exactly one
    `Downside` row, never on a row whose shocks both read as 0
    (`docs/rulings/2026-12-06-cp2a-downside-designation.md`). Asked only where
    the instructions carry `CP2A_DESIGNATION_CONTRACT`, so a run prepared without it keeps its
    verdicts. Silent for a handoff with no T2DS.1, a `Not supplied:` gap or no stressed row: the
    reader reports those gaps. A T2DS.1 the check cannot read (no table, prose gap, unparseable
    table, shock columns not found) gives no issue in any run: one WARNING, "CP-2A designation
    not checked: <reason>", a documented fail-open because a live run has one attempt (coordinator
    decision, brief 5). The pins' own check (`_pinned_scenario_issues`) stays fail-closed.
    A T2DS.1 with readable all-zero shocks is left to the reader. If no shock reads as positive
    and an unread shock cell means stress cannot be determined, one WARNING records why the
    designation check was not run. A table with a readable positive stress is checked closed:
    live runs allow one attempt, so the rules stay the ones the contract states."""
    head = task.instructions.partition(METHOD_MARK.encode())[0]
    if task.module_id != "CP-2A" or f"\n\n{CP2A_DESIGNATION_CONTRACT}.".encode() not in head:
        return ()
    if not _has_register(text, "T2DS.1") or _not_supplied(text):
        return ()
    asks_g = f"\n\n{CP2A_SCHEDULED_PART_CONTRACT}.".encode() in head
    problem = _designation_problem(text, asks_g=asks_g)
    return (f"{_DESIGNATION_PREFIX}{problem}",) if problem else ()


def _designation_problem(text: str, *, asks_g: bool = False) -> str:
    """What is wrong with the designations of the written T2DS.1, or an empty string. A table
    that cannot be read is no problem: documented fail-open, logged at WARNING with its reason.
    With `asks_g` the Downside row's `Scheduled Part g` is checked once the designations hold."""
    shocks = _written_shocks(text, skip_gaps=True)
    table = method_scripts.register_table(text, "T2DS.1")
    if isinstance(shocks, str) or isinstance(table, str):
        why = shocks if isinstance(shocks, str) else table
        log.warning("CP-2A designation not checked: T2DS.1 cannot be read (%s)", why)
        return ""
    header = table[0]
    columns = _shock_columns(header)
    rows = [row for row in table[1] if not _gap_row(row, columns)]  # a gap row is no scenario
    names = [cell.strip().casefold() for cell in header]
    if not any(_stressed(row) for row in shocks):
        if any(_share_value(cell) is None for row in shocks for cell in row.values()):
            log.warning(
                "CP-2A designation not checked: T2DS.1 stress cannot be determined because one "
                "or more shock cells are unreadable"
            )
        return ""  # no stressed row: the reader reports the gap
    if "designation" not in names:
        return (
            "the table has no `Designation` column. Add one, with `Control` on the unstressed "
            "row, `Downside` on exactly one stressed scenario and `Sensitivity` on every other."
        )
    at = names.index("designation")
    cells = [row[at].strip() if at < len(row) else "" for row in rows]
    broken = _designation_rules(cells, shocks)
    if broken:
        return f"{'; '.join(broken)}. Use `Control`, `Downside` or `Sensitivity`."
    if not asks_g:
        return ""
    at_row = [c.casefold() for c in cells].index("downside")
    return _scheduled_part_problem(header, rows[at_row], shocks[at_row]["interest_increase"])


_SCHEDULED_PART = "scheduled part g"


def _scheduled_part_problem(header: list[str], row: list[str], interest_increase: str) -> str:
    """What is wrong with the Downside row's `Scheduled Part g` (a fraction from 0 to the row's
    cash-interest increase k), or an empty string. A k that does not read as a Share (a fall in
    interest cannot be stated) leaves g unexamined."""
    found = [i for i, cell in enumerate(header) if cell.strip().casefold() == _SCHEDULED_PART]
    if len(found) != 1:
        return (
            "the table has no single `Scheduled Part g` column. Add it as the last column: how "
            "much of the `Downside` row's cash-interest increase the present debt terms already "
            "fix, as a fraction of the same base interest (0 when none)."
        )
    k = _share_value(interest_increase)
    if k is None:
        return ""
    g = _share_value(row[found[0]]) if found[0] < len(row) else None
    if g is None:
        return (
            "the `Downside` row's `Scheduled Part g` is not a fraction from 0 to the row's "
            f"cash-interest increase ({interest_increase}). Write it as a decimal fraction with at "
            "most four decimal places, 0 when none, not a percentage."
        )
    if g > k:
        return (
            f"the `Downside` row's `Scheduled Part g` ({row[found[0]]}) is above its cash-interest "
            f"increase ({interest_increase}). Write a fraction from 0 to {interest_increase}."
        )
    return ""


def _designated_downside(cp2a: str) -> tuple[str, str] | None:
    """The (EBITDA decline, cash-interest increase) Shares, as written, of the one T2DS.1 row
    whose `Designation` is `Downside`, read with `_written_shocks`; None unless the table has a
    `Designation` column, exactly one such row, both its shocks read as Shares and the row is
    stressed."""
    table = method_scripts.register_table(cp2a, "T2DS.1")
    shocks = _written_shocks(cp2a, skip_gaps=True)
    if isinstance(table, str) or isinstance(shocks, str):
        return None
    names = [cell.strip().casefold() for cell in table[0]]
    if "designation" not in names:
        return None
    at = names.index("designation")
    columns = _shock_columns(table[0])
    rows = [row for row in table[1] if not _gap_row(row, columns)]
    flagged = [row[at].strip().casefold() == "downside" if at < len(row) else False for row in rows]
    if len(rows) != len(shocks) or flagged.count(True) != 1:
        return None
    row = shocks[flagged.index(True)]
    if not _stressed(row):
        return None
    if _share(row["ebitda_decline"]) != row["ebitda_decline"] or (
        _share(row["interest_increase"]) != row["interest_increase"]
    ):
        return None
    return row["ebitda_decline"], row["interest_increase"]


def _shock_issues(task: HandoffTask, inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """The block's `downside_shock` must be one of CP-2A's stated scenarios (owner ruling
    2026-11-13), and the Downside row where the instructions carry `CP2G_DOWNSIDE_COPY_CONTRACT`
    and T2DS.1 designates exactly one
    (docs/rulings/2026-12-06-cp2a-downside-designation.md D3). Documented fail-open, logged at
    WARNING with its reason (`_cp2a_scenarios`), and only where the designated Downside row is
    not used:
    no marker, no `Designation` column, not exactly one Downside, an unreadable Downside row, or
    one that is not stressed. On that path, when CP-2A is not sent or Python did not read the
    whole of T2DS.1, nothing is checked and the block is not sent back."""
    stated = inputs.downside_shock
    if stated is None:
        return ()
    if "CP-2A" not in task.handoffs:
        log.warning("CP-2A scenarios not checked against downside_shock: CP-2A is not sent")
        return ()
    cp2a = task.handoffs["CP-2A"].decode("utf-8")
    if rows_marked(task):  # `rate_increase` is checked against its base, not copied
        downside = _designated_downside(cp2a)
        return decline_issues(stated, downside, _cp2a_scenarios(cp2a) if downside is None else ())
    return _copied_shock_issues(task, stated, cp2a)


def _copied_shock_issues(
    task: HandoffTask, stated: cpos_forecast.Shock, cp2a: str
) -> tuple[str, ...]:
    """`_shock_issues` where `downside_shock` is copied whole from a CP-2A scenario."""
    pair = (Decimal(stated.ebitda_decline), Decimal(stated.rate_increase))
    downside = _designated_downside(cp2a)
    if downside is not None:  # only now are the instructions asked for their marker
        head = task.instructions.partition(METHOD_MARK.encode())[0]
        if f"\n\n{CP2G_DOWNSIDE_COPY_CONTRACT}.".encode() not in head:
            downside = None
    if downside is not None:
        if pair == (Decimal(downside[0]), Decimal(downside[1])):
            return ()
        issue = (
            f"Forecast inputs: `downside_shock` ({stated.ebitda_decline} / "
            f"{stated.rate_increase}) is not CP-2A's Downside row. Copy the row of CP-2A's table "
            f"T2DS.1 whose `Designation` is `Downside` unchanged (EBITDA decline / cash-interest "
            f"increase: {downside[0]} / {downside[1]}), or set "
            "`downside_shock` to null."
        )
        return (issue,)
    scenarios = _cp2a_scenarios(cp2a)
    if not scenarios or pair in {(Decimal(s), Decimal(k)) for s, k in scenarios}:
        return ()
    shown = scenarios[:_MAX_LISTED_SCENARIOS]
    listed = "; ".join(f"{s} / {k}" for s, k in shown)
    if len(scenarios) > len(shown):
        listed += f"; and {len(scenarios) - len(shown)} more"
    issue = (
        f"Forecast inputs: `downside_shock` ({stated.ebitda_decline} / {stated.rate_increase}) "
        "is not a CP-2A scenario. It must copy one CP-2A scenario unchanged: `rate_increase` is "
        "that scenario's proportional increase in cash interest (0 to 1), never a yield change. "
        f"CP-2A's table T2DS.1 states (EBITDA decline / cash-interest increase): {listed}. "
        "If you cannot copy one of them, set `downside_shock` to null."
    )
    return (issue,)


_STATED_MULTIPLE = re.compile(r"(\d+(?:\.(\d+))?)\s*x?")
_ANNUAL_PERIOD = re.compile(r"(?i)(?:fy\s*)?(\d{4})e?")


def _computed_downside(task: HandoffTask, text: str) -> dict[int, Decimal]:
    """Python's downside net leverage by fiscal year, from the block it computes the forecast
    from (`cpos_forecast.model_files`), as delivery will publish it. The shock case when the
    block states a shock, else the downside-drivers case; empty when it states neither."""
    files = cpos_forecast.model_files(task.handoffs["CP-1"], text.encode("utf-8"), check_rows=False)
    outputs = json.loads(files["forecast_exact.json"])["outputs"]
    case = next((name for name in ("DOWNSIDE", "DOWNSIDE_DRIVERS") if name in outputs), None)
    if case is None:
        return {}
    years = outputs[case]["years"]
    return {
        year["year"]: Decimal(year["net_leverage"]["amount"])
        for year in years
        if year["net_leverage"]["amount"] is not None
    }


def _stated_downside(text: str) -> dict[int, str]:
    """The net-leverage figure of each annual Downside row of table T2H.6 as printed (`6.66x`),
    read as the method-script check reads that register (`method_scripts.register_table`,
    `column`). Empty, so nothing is checked, when the table, a column or a cell is not read."""
    table = method_scripts.register_table(text, "T2H.6")
    if isinstance(table, str):
        return {}
    try:
        period = method_scripts.column(table, "period", "T2H.6")[0]
        case = method_scripts.column(table, "case", "T2H.6")[0]
        leverage = method_scripts.column(table, "gross/net leverage", "T2H.6")[0]
    except method_scripts._NotChecked:
        return {}
    stated: dict[int, str] = {}
    for row in table[1]:
        parts = row[leverage].split("/")
        label = _ANNUAL_PERIOD.fullmatch(row[period].strip())
        if row[case].strip().casefold() == "downside" and label and len(parts) == 2:
            net = _STATED_MULTIPLE.fullmatch(parts[1].strip())
            if net:
                stated[int(label[1])] = net[0].strip()
    return stated


def _downside_issues(
    task: HandoffTask, text: str, inputs: cpos_forecast.ForecastInputs
) -> tuple[str, ...]:
    """The facility treatment issue alone (D659); once every treatment is stated, the rows
    contract's issues (D-A4) where the instructions carry its marker, else the downside net
    leverage's."""
    check = rows_issues if rows_marked(task) else _downside_net_issues
    return treatment_issues(task, inputs) or check(task, text, inputs)


def _downside_net_issues(
    task: HandoffTask, text: str, inputs: cpos_forecast.ForecastInputs
) -> tuple[str, ...]:
    """The reader is shown Python's downside, so the module's downside net leverage in T2H.6 must
    be Python's, to one unit in the last place stated. Live replay
    of TDG (2026-11-25): the module held cash interest flat in its tables but stated only
    `downside_shock`, and its 6.66x stood beside Python's 6.8089x. Documented fail-open, logged at
    WARNING: nothing is raised for a blocked module, for a block without a downside case, or when
    Python cannot read table T2H.6's period, case and net-leverage cells (no guess). An analyst
    overpayment also skips this comparison. CP-OS records the reason and withholds the forecast
    during delivery."""
    if inputs.downside_shock is None and inputs.downside_drivers is None:
        return ()
    if method_scripts.blocked(text):
        return ()
    stated = _stated_downside(text)
    if not stated:
        log.warning("downside net leverage not checked against Python's: T2H.6 is not read")
        return ()
    try:
        computed = _computed_downside(task, text)
    except cp2g.AnalystDebtOverpayment as error:
        log.warning("downside net leverage not checked against Python's: %s", error)
        return ()
    differing = []
    for year, printed in stated.items():
        python = computed.get(year)
        if python is None:
            continue
        figure = printed.rstrip("x ")
        places = len(figure.split(".")[1]) if "." in figure else 0
        # One unit in the last stated place, as the method-script checks allow (`compare`).
        if not method_scripts.compare((float(figure), places), float(python), 0.0)[0]:
            exact = python.quantize(Decimal("0.0001"))
            differing.append(f"FY{year} {figure}x against {exact}x")
    if not differing:
        return ()
    issue = (
        "Forecast inputs: the downside net leverage in the credit metrics table (T2H.6) differs "
        f"from the one Python computes from your block: {', '.join(differing)}. The reader is "
        "shown Python's figures, so the downside rows of T2H.4, T2H.5 and T2H.6 must all follow "
        "the path Python computes; restating T2H.6 alone is sent back again. `downside_shock` is "
        "applied on top of `downside_drivers`: it lowers EBITDA by `ebitda_decline` and raises "
        "cash interest by `rate_increase`. To hold cash interest flat, state "
        "`downside_drivers.interest_rate` before the shock (each year's flat interest divided by "
        "that year's opening debt and by 1 + `rate_increase`), or set `downside_shock` to null "
        "and state the whole downside case in `downside_drivers` (its `ebitda_margin` and "
        "`interest_rate`); then restate the downside rows of T2H.4, T2H.5 and T2H.6 so that "
        "they follow the block. If you cannot, set `downside_shock` and `downside_drivers` to "
        "null and remove the downside rows."
    )
    return (issue,)


def _unstated_currency(inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """Reading a block without `currency` stays USD (blocks that predate the field); a block
    written now that states `scale` says which currency its statements are printed in."""
    if inputs.scale is None or inputs.currency is not None:
        return ()
    asked = "state `currency`: the three-letter code of the currency CP-1 reports its figures in"
    return (f"Forecast inputs: {asked}.",)


def _unstated_scale(
    task: HandoffTask, inputs: cpos_forecast.ForecastInputs, prior: tuple[str, ...] | None
) -> tuple[str, ...]:
    """A new block without `scale` is read as millions: over a CP-1 in another unit it is sent
    back, whatever its pinned instructions asked (a run prepared before them and resumed). A
    response judged before (`prior`, its issues then) is given this one only if it was then."""
    if not cpos_forecast.unscaled_other_unit(inputs, task.handoffs["CP-1"].decode("utf-8")):
        return ()
    asked = (
        "CP-1 states figures in a unit other than millions and the block states no `scale`, so "
        "its amounts would be read as millions; state `scale` (1000 for amounts in thousands as "
        "CP-1 prints them, 1 for amounts in millions) and `currency`: the three-letter code of "
        "the currency CP-1 reports its figures in. If you cannot, set every driver's values to "
        "[null, null, null] and say why in scope_limits."
    )
    issue = f"Forecast inputs: {asked}"
    return (issue,) if prior is None or issue in prior else ()


def _cap(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"{text!r} is not an amount") from None
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError("the cap must be a positive amount in USD")
    return value


def run_cap(pathway: PathwayId, asked: Decimal | None) -> Decimal | None:
    """The cap a launch runs at: the pathway's (`PATHWAY_CAP_USD`), or a lower one asked for.
    A custom run has no fixed cap: none asked gives None (the launcher computes it from the
    estimate, `_provider_cap`), and the table's USD 50 is only the ceiling of what may be asked.

    Owner, 2026-11-15: "Hard cap per pathway". Every launch ends here (the run start service
    passes `--cap` too), so a cap above the pathway's is refused whoever asks; the pathway is the
    context's, which is what runs."""
    ceiling = PATHWAY_CAP_USD[pathway]
    if asked is None:
        return None if pathway == "custom" else ceiling
    if asked > ceiling:
        ruling = {"credit_screening": CREDIT_SCREENING_CAP_RULING, "custom": CUSTOM_CAP_RULING}.get(
            pathway, LAYER_1_RULING
        )
        advice = (
            "the cap is computed from the chosen modules, so leave --cap out"
            if pathway == "custom"
            else "a lower cap is allowed"
        )
        raise LaunchRefused(
            f"--cap {asked}: above the {pathway} cap of USD {ceiling} ({ruling}); {advice}"
        )
    return asked


def web_search_on(prepared: Prepared, config: str, ruling: Path | None) -> bool:
    """Whether this prepared run's research module searches the web: the one rule behind the
    ``Web:`` line (the module is in the run, the ruling lists search, the config is OpenAI's and
    the case kind is searchable)."""
    return (
        web_search_offered(
            web_search_run(config, ruling), WEB_SEARCH_MODULE, prepared.plan.run.case_kind
        )
        and WEB_SEARCH_MODULE in prepared.ordered
    )


class _WebLineOptions(TypedDict, total=False):
    web_lookup: str
    signal_root: Path | None


class _ReadinessLookup(_WebLineOptions, total=False):
    web_hosts: Sequence[str]


def _copilot_web_line(
    modules: tuple[str, ...],
    kind: str,
    env: Mapping[str, str] | None,
    *,
    recorded: str | None = None,
    **lookup: Unpack[_WebLineOptions],
) -> tuple[str, ...]:
    web_lookup = lookup.get("web_lookup", "default")
    label = " and ".join(modules)
    scope = f" for {label}" if "CP-NEWS" in modules else ""
    if web_lookup == "off":
        return (f"Web:      off: web lookup is off{scope} (--web-lookup off)",)
    if recorded == "off" and web_lookup == "default":
        return (
            (
                f"Web:      off: web lookup is off{scope} "
                "(as recorded when this run folder was started)"
            ),
        )
    if kind not in WEB_SEARCH_CASE_KINDS:
        return (f"Web:      off: {kind} case{scope}",)
    environ = os.environ if env is None else env
    search_provider = configured_provider(environ)
    key = usable_search_key(environ)
    depth = configured_search_depth(environ)
    if isinstance(search_provider, Refused):
        reason = "CREDIT_OS_SEARCH_PROVIDER is unsupported"
    elif isinstance(depth, Refused):
        reason = "CREDIT_OS_TAVILY_SEARCH_DEPTH is unsupported"
    elif key is None:
        reason = "set TAVILY_API_KEY or CREDIT_OS_SEARCH_API_KEY"
    else:
        verb = "searches" if len(modules) == 1 else "search"
        return (
            (
                f"Web:      {label} {verb} via host Search API ({search_provider}), "
                "SEC EDGAR, and public HTTPS fetch"
            ),
        )
    verb = "uses" if len(modules) == 1 else "use"
    edgar = "SEC EDGAR, local Signal archive," if modules == ("CP-DR",) else "SEC EDGAR"
    archive = (
        "; CP-DR can also search the local Signal archive"
        if len(modules) > 1 and lookup.get("signal_root") is not None
        else ""
    )
    return (f"Web:      {label} {verb} {edgar} and public HTTPS fetch ({reason}){archive}",)


def _web_line(
    prepared: Prepared,
    config: str,
    ruling: Path | None,
    env: Mapping[str, str] | None = None,
    **lookup: Unpack[_WebLineOptions],
) -> tuple[str, ...]:
    """Disclose Copilot host search or the separate OpenAI hosted-search grant."""
    provider = CONFIGS[config].provider
    modules = tuple(module for module in WEB_LOOKUP_MODULES if module in prepared.ordered)
    searches = bool(modules) if provider == "copilot" else WEB_SEARCH_MODULE in prepared.ordered
    if not searches:
        return ()
    kind = prepared.plan.run.case_kind
    if provider == "copilot":
        recorded = recorded_web_lookup(prepared.directory / "live" / "loop.json")
        return _copilot_web_line(modules, kind, env, recorded=recorded, **lookup)
    if web_search_ruled(ruling) and provider != "openai":
        return ("Web:      off: web search is offered on GPT Sol only, not on this config",)
    if web_search_ruled(ruling) and kind not in WEB_SEARCH_CASE_KINDS:
        return (f"Web:      off: {kind} case",)
    if web_search_on(prepared, config, ruling):
        return (f"Web:      CP-DR searches the web (the ruling lists {WEB_SEARCH_GRANT})",)
    why = "the ruling does not list" if ruling is not None else "no ruling lists"
    return (f"Web:      off: CP-DR reads only this run's files ({why} {WEB_SEARCH_GRANT})",)


def _lookup_lines(
    prepared: Prepared,
    setting: str,
    hosts: Sequence[str],
    env: Mapping[str, str],
    recorded: str | None = None,
) -> tuple[str, ...]:
    """Disclose access to public pages and SEC EDGAR under the current or recorded setting."""
    modules = tuple(module for module in WEB_LOOKUP_MODULES if module in prepared.ordered)
    if not modules:
        return ()
    label = " and ".join(modules)
    scope = f" for {label}" if "CP-NEWS" in modules else ""
    kind = prepared.plan.run.case_kind
    on = (
        recorded == "on"
        if recorded is not None
        else bool(web_lookup_modules(modules, setting, kind))
    )
    if recorded is not None:
        head = f"Lookup:   {recorded}{scope} (as recorded when this run folder was started)"
    elif setting == "default":
        why = f"{kind} case default"
        head = (
            f"Lookup:   on: {label} may fetch allowlisted public pages and SEC EDGAR ({why})"
            if on
            else f"Lookup:   off: {kind} case{scope} (default); --web-lookup on forces it"
        )
    else:
        head = f"Lookup:   {setting}{scope} (forced by --web-lookup {setting})"
    if on and hosts:
        head += f"; case hosts: {', '.join(hosts)}"
    refused = (
        (f"SEC:      sec.gov lookups will be refused: {USER_AGENT_ENV} is not set",)
        if on and usable_user_agent(env) is None
        else ()
    )
    return (head, *refused)


def _estimate_lines(estimate: cpos_custom.Estimate | None) -> tuple[str, ...]:
    """A custom run's estimate: its sum, hold and cap, then a line per module with its figure, the
    reason the launcher added it, and whether it owns no report section of its own."""
    if estimate is None:
        return ()
    margin = " " * 10
    return (
        (
            f"Estimate: USD {estimate.total} for {len(estimate.rows)} modules, hold USD "
            f"{estimate.hold}, cap USD {estimate.cap}"
        ),
        *(
            f"{margin}{row.module:<6} {row.name:<24} {row.figure:>5}"
            f"{' high' if row.high else ''}"
            f"{' (not measured)' if not row.measured else ''}"
            f"{' (No report section of its own)' if row.modules_page_only else ''}"
            f"{f' - {row.added}' if row.added else ''}"
            for row in estimate.rows
        ),
    )


def _readiness(
    prepared: Prepared,
    config: str,
    ruling: Path | None = None,
    **lookup: Unpack[_ReadinessLookup],
) -> str:
    run = prepared.plan.run
    names = (n for n in prepared.plan.sources if n != CONTEXT_SOURCE_ID)
    return "\n".join(
        (
            f"Run:      {run.run_id}",
            *_model_lines(prepared, config),
            f"Modules:  {', '.join(prepared.ordered)}",
            f"Sources:  {', '.join(names)}",
            f"Ignored:  {', '.join(prepared.ignored) or 'none'}",
            *portfolio_lines(prepared.portfolio),
            *srv.readiness_lines(prepared.sector_rv),
            f"Report:   {', '.join(prepared.layout.blocks)}",
            f"Omitted:  {', '.join(prepared.omitted) or 'none'}",
            f"Changes:  {prepared.changes.removeprefix('changes: ') or 'not recorded'}",
            f"Manifest: {prepared.manifest}",
            *_provider_lines(prepared, config, ruling, **lookup),
        )
    )


def _model_lines(prepared: Prepared, config: str) -> tuple[str, ...]:
    """The readiness lines for the model, its cap and the estimate; a host run names no model."""
    if config == HOST:
        return (
            "Model:    host = this session writes each module's answer; no provider call",
            "Cap:      none; nothing is charged",
        )
    selected = CONFIGS[config]
    return (
        f"Model:    {config} = {selected.provider} {selected.model}, effort {selected.effort}",
        f"Cap:      USD {prepared.plan.provider_cap_usd} (hold per call: {prepared.hold:.2f})",
        *_estimate_lines(prepared.estimate),
    )


def _provider_lines(
    prepared: Prepared,
    config: str,
    ruling: Path | None,
    **lookup: Unpack[_ReadinessLookup],
) -> tuple[str, ...]:
    """The readiness lines for web search and lookups; a host run does neither."""
    if config == HOST:
        return ()
    recorded = recorded_web_lookup(prepared.directory / "live" / "loop.json")
    setting = lookup.get("web_lookup", "default")
    return (
        *_web_line(
            prepared, config, ruling, web_lookup=setting, signal_root=lookup.get("signal_root")
        ),
        *_lookup_lines(prepared, setting, lookup.get("web_hosts", ()), os.environ, recorded),
    )


# Evidence: runs/tdg-mixed-effort-comparison.md. CP-1D and CP-2 measured gains, CP-1A modest; the
# rest (CP-2A, CP-3, CP-3C, CP-4, CP-4C, CP-6) are inferred judgement modules and untested.
# CP-0, CP-1, CP-1B, CP-1C, CP-DR measured adequate at medium; CP-2D, CP-2E, CP-2G, CP-2H, CP-3D
# and CP-5 stay at medium, untested.
BALANCED_HIGH_MODULES = (
    "CP-1A",
    "CP-1D",
    "CP-2",
    "CP-2A",
    "CP-3",
    "CP-3C",
    "CP-4",
    "CP-4C",
    "CP-6",
)


def _refuse_stray_high(modules: Sequence[str], ordered: Sequence[str]) -> None:
    if stray := [m for m in modules if m not in ordered]:
        raise LaunchRefused(f"--high-modules names modules outside this run: {', '.join(stray)}")


def _high_efforts(
    config: str,
    modules: Sequence[str],
    flag: str = "--high-modules",
) -> dict[str, str]:
    """The per-module effort map for ``flag``; refuses what the model cannot run."""
    selected = CONFIGS[config]
    if "high" not in MODEL_EFFORTS[selected.model] or selected.effort == "high":
        raise LaunchRefused(
            f"{flag} needs a config whose model allows high and runs another effort, not {config}"
        )
    return {m: "high" for m in modules}


def _web_host(text: str) -> str:
    """A ``--web-host`` value: a bare host name, in lower case."""
    problem = bare_host_problem(text)
    if problem is not None:
        raise argparse.ArgumentTypeError(problem)
    return text.lower()


DEFAULT_MAX_TURNS = 32  # model turns per module when --max-turns is not given


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m deploy_workflow.owners.cpos_launch",
        description="Prepare a CP-OS run; add --live and --ruling to start the paid run. "
        "With --config host no provider is called: exit 3 names the request to answer, and the "
        "same command run again checks it.",
    )
    parser.add_argument("--context", type=Path, required=True, help="context/1 JSON file")
    parser.add_argument("--sources", type=Path, required=True, help="folder of issuer files")
    parser.add_argument(
        "--config", choices=(*CONFIGS, HOST), required=True, help="model and effort, or host"
    )
    parser.add_argument(
        "--cap",
        type=_cap,
        help="USD ceiling for this run folder: at most, and by default, the pathway's cap",
    )
    parser.add_argument("--modules", nargs="+", help="default: the context's pathway preset")
    parser.add_argument(
        "--approved-preset-modules",
        nargs="+",
        help="frozen default module selection from the approved run-start summary",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=None,
        help=f"model turns per module (default {DEFAULT_MAX_TURNS})",
    )
    parser.add_argument("--out", type=Path, help="run folder; default runs/<run id>")
    parser.add_argument("--register-scope", type=Path, help="run-local register scope for host")
    parser.add_argument(
        "--host-writer", help="with --config host: the model and effort of the host session"
    )
    parser.add_argument("--live", action="store_true", help="make paid provider calls")
    parser.add_argument(
        "--reading-notes",
        type=Path,
        help="folder of first-pass reading notes (<module>/<source>.notes.md); off when absent",
    )
    parser.add_argument("--ruling", type=Path, help="docs/rulings/<file>.md naming this config")
    parser.add_argument(
        "--test-assume-distress",
        action="store_true",
        help="SCREEN TEST ONLY: tell CP-4C to assume a distress trigger; needs a --ruling that "
        f"lists {TEST_DISTRESS_GRANT}; never from the run start service",
    )
    parser.add_argument(
        "--prior",
        help="compare with this earlier run folder only, or `none` to skip the comparison "
        "(default: search every eligible earlier run)",
    )
    parser.add_argument("--approved-history", help="content address of the reviewed comparison set")
    parser.add_argument(
        "--web-lookup",
        choices=("default", "on", "off"),
        default="default",
        help="CP-DR's page and SEC EDGAR lookups: on for public and private cases by default, "
        "off for synthetic; on or off forces it",
    )
    parser.add_argument(
        "--web-host",
        action="append",
        default=[],
        type=_web_host,
        metavar="HOST",
        help="an investor-relations host of this case to add to the lookup allowlist (repeatable)",
    )
    parser.add_argument(
        "--signal-root",
        type=Path,
        default=None,
        help="workspace root containing signal/signal.db for read-only CP-DR story archive search",
    )
    parser.add_argument(
        "--high-modules",
        nargs="+",
        default=(),
        metavar="MODULE",
        help="send these modules at high effort; the rest keep the config's effort",
    )
    parser.add_argument(
        "--balanced",
        action="store_true",
        help="send high effort to the balanced effort map's modules in this run",
    )
    parser.add_argument(
        "--parallel-modules",
        type=int,
        choices=range(1, MAX_MODULE_WIDTH + 1),
        help=f"default {MODULE_WIDTH} (one at a time), or {HOST_MODULE_WIDTH} in host mode. "
        "At most N independent modules in flight at once (waiting requests count in host mode). "
        f"{PARALLEL_VARIABLE} overrides the default when no flag is given. "
        "Widths above one have yet to be tested against a live provider",
    )
    parser.add_argument(
        "--no-library",
        action="store_true",
        help="do not rebuild the library; the run start service does",
    )
    return parser


# The launching environment's setting for --parallel-modules, so the run start service, which
# passes no such flag, can opt into parallel modules without a code change.
PARALLEL_VARIABLE = "CREDIT_OS_PARALLEL_MODULES"


def module_width(
    asked: int | None, environ: Mapping[str, str], *, default: int | None = MODULE_WIDTH
) -> int | None:
    """Use the flag, then the environment, then the caller's default to set the width.

    Explicit settings outside 1 to the maximum are refused.
    """
    if asked is not None:
        if (
            isinstance(asked, bool)
            or not isinstance(asked, int)
            or not 1 <= asked <= MAX_MODULE_WIDTH
        ):
            raise LaunchRefused(
                f"--parallel-modules must be a whole number from 1 to {MAX_MODULE_WIDTH}, "
                f"not {asked!r}"
            )
        return asked
    if PARALLEL_VARIABLE not in environ:
        return default
    raw = environ[PARALLEL_VARIABLE]
    text = raw.strip()
    if (
        not text
        or not text.isascii()
        or not text.isdigit()
        or not 1 <= int(text) <= MAX_MODULE_WIDTH
    ):
        raise LaunchRefused(
            f"{PARALLEL_VARIABLE} must be a whole number from 1 to {MAX_MODULE_WIDTH}, not {raw!r}"
        )
    return int(text)


def parallel_line(
    width: int | None, retained: bool, *, per_module_audits: bool = False, host: bool = False
) -> str:
    """Describe the same effective width used by the run loop."""
    width, reason = effective_width(
        width, retained=retained, per_module_audits=per_module_audits, host=host
    )
    if reason:
        return f"Parallel: {reason}"
    if width is None:
        return (
            "Parallel: no limit; every module starts when its upstream is accepted; "
            f"ask for fewer with --parallel-modules or {PARALLEL_VARIABLE}"
        )
    return f"Parallel: up to {width} at once, as asked"


def update_library_at(workspace: Path) -> Any:
    """Rebuild ``workspace/library`` with ``deploy_workflow.update_library``."""
    from deploy_workflow import update_library

    return update_library.update_library(workspace)


def _library_command(workspace: Path) -> str:
    return f"Run: uv run python apps/issuer-library/update_library.py --workspace {workspace}"


def _refresh_library(directory: Path) -> None:
    """Rebuild the library once a run's report is published. Fail-open, by design: the report is
    already published and the run complete, so a library failure is printed to stderr with the
    manual command and never changes the exit code or the report. Only the failures a refused or
    failed build raises are caught: update_library refuses with library_index.Refused (a
    ValueError), and the build can raise OSError, ValueError or ImportError if it cannot load."""
    if directory.parent.name != "runs":
        print(f"Library not updated: {directory} is not inside a runs folder.")
        return
    workspace = directory.parent.parent
    try:
        library = update_library_at(workspace)
    except (OSError, ValueError, ImportError) as error:
        print(
            f"Library not updated: {error or type(error).__name__}\n{_library_command(workspace)}",
            file=sys.stderr,
        )
        return
    if library is not None:
        db_file = library_store.db_path(workspace / "library")
        print(f"Library:  {db_file} ({len(library.runs)} run(s))")


def _record_own_pid() -> None:
    """Write this process's ID to the file the run start service names, atomically (same folder)."""
    target = os.environ.get("DEPLOY_WORKFLOW_PID_FILE")  # the name inbox.runs sets
    if not target:
        return
    platform_io.write_atomic(Path(target), str(os.getpid()), sync=True)


def _offline_hint(prepared: Prepared) -> str:
    """What an offline launch says next. A formula-bearing Sector RV workbook it left unrefreshed
    (``not_applicable``) makes `_resume_sector_rv` refuse --live on this folder, for every case
    kind that --live refreshes (all but synthetic)."""
    unrefreshed = any(r.status == "not_applicable" for r in prepared.sector_rv.workbooks)
    if unrefreshed and prepared.plan.run.case_kind != "synthetic":
        return (
            "No provider was called. --live will refuse this folder: its formula-bearing Sector RV "
            "workbook was not refreshed. Start the paid run with --live --ruling <file> and a "
            "new --out."
        )
    return "No provider was called. Add --live --ruling <file> to start the paid run."


def _check_cli_route(config: str, live: bool, ruling: Path | None) -> None:
    if live:
        _require_live_route(config)
    if live and ruling is None:
        raise LaunchRefused(f"--live needs --ruling docs/rulings/<file>.md naming {config}")
    if ruling is not None:
        check_ruling(config, ruling)
    if not live:
        return
    key = KEY_VARIABLES["copilot"]
    if not (os.environ.get(key) or os.environ.get(COPILOT_GH_LOGIN_VARIABLE) == "1"):
        raise LaunchRefused(
            f"--live needs {key} (or {COPILOT_GH_LOGIN_VARIABLE}=1) in the launching environment"
        )
    if not Path(os.environ.get(COPILOT_RUNTIME_VARIABLE, "")).is_file():
        raise LaunchRefused(f"--live needs {COPILOT_RUNTIME_VARIABLE} to name an existing file")


def _test_adaptations(args: argparse.Namespace, *, allow_live: bool) -> tuple[str, ...]:
    """The screen-test changes this launch asks for, after the checks that let it have them.

    Refused unless a ruling lists the grant; refused in the run start service's environment and in
    a launcher that cannot go live. No environment variable can turn one on."""
    if not args.test_assume_distress:
        return ()
    if os.environ.get("DEPLOY_WORKFLOW_PID_FILE") or not allow_live:
        raise LaunchRefused("--test-assume-distress: not available from the run start service")
    if not grant_ruled(TEST_DISTRESS_GRANT, args.ruling):
        raise LaunchRefused(
            f"--test-assume-distress needs --ruling docs/rulings/<file>.md listing "
            f"{TEST_DISTRESS_GRANT}"
        )
    return (TEST_DISTRESS_GRANT,)


def _refuse_host_options(args: argparse.Namespace) -> None:
    """``--config host`` calls no provider, so every option that configures one is refused, all
    named in one message."""
    _refuse_provider_settings(
        {
            "--live": args.live,
            "--ruling": args.ruling is not None,
            "--cap": args.cap is not None,
            "--balanced": args.balanced,
            "--high-modules": bool(args.high_modules),
            "--web-lookup": args.web_lookup != "default",
            "--web-host": bool(args.web_host),
            "--signal-root": args.signal_root is not None,
            "--reading-notes": args.reading_notes is not None,
            "--approved-history": args.approved_history is not None,
            "--test-assume-distress": args.test_assume_distress,
            "--max-turns": args.max_turns is not None,
        }
    )


def _main_host(args: argparse.Namespace, *, allow_live: bool) -> int:
    """``--config host``: prepare, then one step of the host loop (`cpos_launch_host.run_host`).
    Reads the module width, uses no provider credentials and builds no adapter."""
    try:
        if not allow_live:
            raise LaunchRefused("the embedded Windows launcher supports offline preparation only")
        _refuse_host_options(args)
        width = module_width(args.parallel_modules, os.environ, default=HOST_MODULE_WIDTH)
        if width is None:
            raise LaunchRefused("host mode needs a bounded module width")
        context = load_context(Path(args.context).expanduser().read_bytes())
        refuse_deactivated(context.run.pathway)
        prepared = prepare(
            args.context,
            args.sources,
            args.out,
            config=HOST,
            cap=None,
            modules=args.modules,
            approved_preset_modules=args.approved_preset_modules,
            prior=args.prior,
            register_scope_path=args.register_scope,
            host_writer=args.host_writer,
        )
    except (SignalAuthorityRevoked, ValueError, OSError, LivePauseInForce) as error:
        print(error, file=sys.stderr)
        return 2
    print(_readiness(prepared, HOST), flush=True)
    if width > 1:
        print(
            parallel_line(
                width, bool(prepared.plan.retained_handoffs), host=prepared.plan.cp5_hybrid
            ),
            flush=True,
        )
    return run_host(
        prepared.manifest,
        prepared.directory,
        check=checker(prepared.layout),
        refresh_library=None if args.no_library else _refresh_library,
        width=width,
    )


def _record_prepare_stopped(
    args: argparse.Namespace, context: RunContext, error: SignalAuthorityRevoked
) -> int | None:
    run_id = f"{context.identity.issuer_id}-{context.run.as_of}-{context.run.pathway}-{args.config}"
    raw_dir = (ROOT / "runs" / run_id if args.out is None else Path(args.out)).expanduser()
    if _out_has_symlink(raw_dir):
        return None
    run_dir = raw_dir.resolve()
    if os.path.lexists(run_dir) and (run_dir.is_symlink() or not run_dir.is_dir()):
        return None
    try:
        if any(run_dir.glob("completed-*.json")):
            return None
        run_dir.mkdir(parents=True, exist_ok=True)
        with _single_writer(run_dir):
            if not any(run_dir.glob("completed-*.json")):
                append_event(run_dir, "stopped", **stop_fields(error))
    except RunDirBusy as busy:
        print(busy, file=sys.stderr)
        return 2
    except OSError as exc:
        warnings.warn(f"run event not recorded: stopped: {exc}", RuntimeWarning, stacklevel=2)
    return None


def _handle_launch_prepare_error(
    args: argparse.Namespace, context: RunContext | None, error: BaseException
) -> int:
    if isinstance(error, SignalAuthorityRevoked):
        if (
            args.live
            and context is not None
            and (busy_rc := _record_prepare_stopped(args, context, error)) is not None
        ):
            return busy_rc
        print(f"Stopped: {with_notes(error)}", file=sys.stderr)
        return 1
    print(error, file=sys.stderr)
    return 2


def _planned_efforts(args: argparse.Namespace, prepared: Prepared) -> dict[str, str]:
    efforts = (
        _high_efforts(
            args.config,
            [m for m in BALANCED_HIGH_MODULES if m in prepared.ordered],
            flag="--balanced",
        )
        if args.balanced
        else _high_efforts(args.config, args.high_modules)
        if args.high_modules
        else {}
    )
    mode = effective_hybrid_mode(prepared.plan.cp5_hybrid, prepared.plan.cp5_hybrid_mode)
    if mode is not None and efforts:
        efforts.update(
            dict.fromkeys(cpos_cp5_plan.high_audits(prepared.ordered, efforts, mode), "high")
        )
    return efforts


def _validate_launch_options(args: argparse.Namespace, *, allow_live: bool) -> int:
    cpos_launch_methods.require_host_register_scope(args.register_scope, host=False)
    validate_host_writer(args.host_writer, host=False)
    if args.live and not allow_live:
        raise LaunchRefused("the embedded Windows launcher supports offline preparation only")
    max_turns = DEFAULT_MAX_TURNS if args.max_turns is None else args.max_turns
    if not 1 <= max_turns <= 64:
        raise LaunchRefused("--max-turns must be a whole number from 1 to 64")
    _check_cli_route(args.config, args.live, args.ruling)
    if args.balanced and args.high_modules:
        raise LaunchRefused("--balanced and --high-modules cannot be combined")
    if args.balanced or args.high_modules:
        _high_efforts(
            args.config,
            args.high_modules,
            flag="--balanced" if args.balanced else "--high-modules",
        )
    return max_turns


def main(argv: Sequence[str] | None = None, *, allow_live: bool = True) -> int:
    try:  # first: a run that cannot be tracked must not start
        _record_own_pid()
    except OSError as error:
        print(f"cannot record this run's process ID: {error}", file=sys.stderr)
        return 2
    args = _parser().parse_args(argv)
    if args.config == HOST:
        return _main_host(args, allow_live=allow_live)
    context: RunContext | None = None
    try:
        max_turns = _validate_launch_options(args, allow_live=allow_live)
        adaptations = _test_adaptations(args, allow_live=allow_live)
        width = module_width(args.parallel_modules, os.environ)
        context = load_context(Path(args.context).expanduser().read_bytes())
        refuse_deactivated(context.run.pathway)
        prepared = prepare(
            args.context,
            args.sources,
            args.out,
            config=args.config,
            cap=run_cap(context.run.pathway, args.cap),
            modules=args.modules,
            approved_preset_modules=args.approved_preset_modules,
            web_search=web_search_run(args.config, args.ruling),
            prior=args.prior,
            approved_history=args.approved_history,
            test_adaptations=adaptations,
            reading_notes=args.reading_notes,
            high_modules=BALANCED_HIGH_MODULES if args.balanced else tuple(args.high_modules),
            named_high=tuple(args.high_modules),
            refresh_rv=bool(args.live),
            web_lookup=args.web_lookup,
            signal_root=args.signal_root,
            resume_hybrid=_launch_resume_hybrid(args.out) if args.live else None,
        )
        efforts = _planned_efforts(args, prepared)
        recorded = recorded_web_lookup(prepared.directory / "live" / "loop.json")
        lookup = settled_web_lookup(
            args.web_lookup, prepared.ordered, prepared.plan.run.case_kind, recorded
        )
    except (SignalAuthorityRevoked, ValueError, OSError, LivePauseInForce) as error:
        return _handle_launch_prepare_error(args, context, error)
    print(
        _readiness(
            prepared,
            args.config,
            args.ruling,
            web_lookup=args.web_lookup,
            web_hosts=args.web_host,
            signal_root=args.signal_root,
        ),
        flush=True,
    )
    if efforts:
        print(
            f"Effort:   high for {', '.join(efforts)}; {CONFIGS[args.config].effort} otherwise",
            flush=True,
        )
    if not args.live:
        print(_offline_hint(prepared))
        return 0
    mode = effective_hybrid_mode(prepared.plan.cp5_hybrid, prepared.plan.cp5_hybrid_mode)
    print(
        parallel_line(
            width, bool(prepared.plan.retained_handoffs), per_module_audits=mode == "per_module"
        ),
        flush=True,
    )
    try:
        receipt = run_live_handoffs(
            prepared.manifest,
            prepared.directory,
            ruling=args.ruling,
            check=checker(prepared.layout),
            max_turns=max_turns,
            max_output_tokens=output_limit(args.config),
            on_handoff=lambda task, _: print(f"Accepted: {task.module_id}", flush=True),
            config=args.config,
            effort_by_module=efforts,
            web_lookup=lookup,
            web_hosts=tuple(args.web_host),
            lookup_cutoff=effective_cutoff(prepared.plan.run.as_of, context.run.cutoff),
            module_width=width,
            signal_root=args.signal_root,
            prior_workspace=prepared.prior_workspace,
            approved_cap_usd=prepared.plan.provider_cap_usd,
        )
    except (ValueError, RuntimeError) as error:
        print(
            f"Stopped: {with_notes(error)}\nRetained work is in {prepared.directory}",
            file=sys.stderr,
        )
        _print_review(prepared.directory, sys.stderr)
        return 1
    spent = Budget(prepared.plan.provider_cap_usd, prepared.directory / "live").spent
    print(f"Delivery: {receipt}\nCharged:  USD {spent}")
    _print_review(prepared.directory, sys.stdout)
    if not args.no_library:
        _refresh_library(prepared.directory)
    print("Automated checks only: review the handoffs against the sources before relying on this.")
    return 0


if __name__ == "__main__":
    if (digest := os.environ.get("CREDIT_OS_INSTALL_LEASE_PAIR")) is not None:
        from windows.ownership import LeaseRefused, hold_writer

        try:
            hold_writer(Path(__file__).resolve().parents[3], digest)
        except LeaseRefused as error:
            print(error, file=sys.stderr)
            sys.exit(2)
    sys.exit(main())
