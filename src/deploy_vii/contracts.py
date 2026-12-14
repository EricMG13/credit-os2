"""Versioned immutable evidence and report contracts. Decimal values serialize as strings."""

import hashlib
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Literal, NamedTuple, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from deploy_vii.prose import valid_syntax

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$", max_length=160)]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
# Task 7.0i: marks a hash binding Python fills before the journal validates (a field's
# `json_schema_extra`); the value names the binding kind `live.submission.prefill` resolves. The
# sent schema leaves the property out (`live.schema`, "drop-prefilled"); the stored contract still
# requires it, so the validators still check the value Python wrote.
PREFILLED_MARKER = "x-deploy-vii-prefilled"
Text = Annotated[str, Field(min_length=1)]
# Model prose: literal text plus {ref|unit} figure and [ref] chip references (decision 0005
# MC-2). The syntax is checked here; references resolve where the facts are (prose_issues).
RunText = Annotated[Text, AfterValidator(valid_syntax)]
Status = Literal[
    "unrun",
    "candidate",
    "accepted",
    "restricted",
    "blocked",
    "stale",
    "rejected",
    "not_in_pathway",
]
InputStatus = Literal["accepted", "restricted", "blocked"]
PathwayId = Literal[
    "credit_snapshot",
    "earnings_update",
    "relative_value",
    "covenant_refinancing",
    "distressed_restructuring",
    "portfolio_decision",
    "short_snapshot",
    "lite_credit_assessment",
    "deep_credit_assessment",
    "credit_screening",
    "custom",
]
# Requested module set per Pathway (decision 0009). Required producers are added when a view
# or plan is built (registry.dependencies), so these list the modules the Front Page asks for.
# A Pathway whose composition holds a Model-owned block lists CP-MODEL right after CP-1
# (``report_view.pathway_has_model_block`` names the rule). That is a convention, not an enforced
# invariant: the lite credit assessment deliberately holds Model-owned blocks, routed to CP-1,
# without CP-MODEL (ruling 2026-11-13).
_PRESETS: dict[PathwayId, tuple[str, ...]] = {
    # Owner, 2026-11-15: CP-3C is part of the full credit assessment; it requires CP-2D (ruling
    # 2026-11-15-full-assessment-cp3c-cp6a). Owner, 2026-11-25: "all credit assessment pathways
    # (lite, full and deep) should include all layer 1 modules": CP-1B, CP-1C and CP-1D join, in
    # Deep's order (docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md).
    "credit_snapshot": (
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
    ),
    # Owner, 2026-11-16: "Cp-1a should run most of the time. It describes the issuer." and "Add it
    # to Earnings Update" (docs/rulings/2026-11-16-earnings-update-cp1a.md).
    "earnings_update": (
        *("CP-0", "CP-1", "CP-MODEL", "CP-1A", "CP-1B", "CP-1D", "CP-DR", "CP-NEWS", "CP-2E"),
        "CP-5",
    ),
    "relative_value": (
        *("CP-0", "CP-1", "CP-MODEL", "CP-1C", "CP-DR", "CP-NEWS", "CP-2", "CP-2D", "CP-2E"),
        *("CP-3", "CP-3C", "CP-3D", "CP-5"),
    ),
    "covenant_refinancing": (
        *("CP-0", "CP-1", "CP-MODEL", "CP-1A", "CP-DR", "CP-NEWS", "CP-2", "CP-2A", "CP-2D"),
        *("CP-2E", "CP-2G", "CP-4", "CP-3C", "CP-5"),
    ),
    "distressed_restructuring": (
        *("CP-0", "CP-1", "CP-1A", "CP-1C", "CP-DR", "CP-NEWS", "CP-2", "CP-2A", "CP-2E"),
        *("CP-2G", "CP-2H", "CP-4", "CP-4C", "CP-5"),
    ),
    "portfolio_decision": (
        *("CP-0", "CP-1", "CP-MODEL", "CP-DR", "CP-NEWS", "CP-2", "CP-2E", "CP-3", "CP-5"),
        "CP-6",
    ),
    # Owner, 2026-11-11: its own pathway, one page; no CP-DR, CP-2E, CP-MODEL or CP-2G.
    "short_snapshot": ("CP-0", "CP-1", "CP-L10"),
    # The lite credit assessment: the credit snapshot's CP-1, CP-1A and CP-2 sections plus CP-2A's
    # two downside blocks. No CP-MODEL, so no forecast is published; the chart strip and credit
    # metrics blocks are routed to CP-1 (ruling 2026-11-13). Owner, 2026-11-25: the other layer 1
    # modules, CP-1B, CP-1C and CP-1D, join, and "lite runs cp-dr too, user only provides comps if
    # they want to at launcher": CP-DR joins, so CP-1C reads its peer pack as in Full and Deep when
    # the peer source is CP-DR's public peers, the default; with another peer source CP-DR still
    # runs and no pack is requested (ruling 2026-11-25-layer-1-in-all-assessment-pathways). Still
    # no CP-2E.
    "lite_credit_assessment": (
        *("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2", "CP-2A"),
    ),
    # Owner, 2026-11-15: "Deep = all" (ruling 2026-11-15-pathway-tiers-and-caps): the full credit
    # assessment plus the specialist modules it does not run (CP-2H, CP-3D and CP-4C since
    # 2026-11-25), in the registry's planned order. CP-1C and CP-DR
    # come before CP-2 and CP-3, so CP-3 reads CP-1C's peer multiples; CP-2H waits for CP-2G,
    # CP-3D for CP-2H, CP-3C for CP-2D and CP-4C for CP-4, CP-2G, CP-2A and CP-3C.
    "deep_credit_assessment": (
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
        *("CP-4", "CP-2A", "CP-2E", "CP-2D", "CP-2G", "CP-2H", "CP-3D", "CP-3C", "CP-4C"),
        *("CP-3", "CP-5", "CP-6"),
    ),
    # Owner, 2026-11-25 (ruling R12): the credit screening, a screen and not an issuer assessment:
    # CP-0 and CP-1 read the issuer, CP-DR adds public data, and CP-L10 writes the five screens
    # (the archived combined five-screen method) and names where a full assessment is needed.
    "credit_screening": ("CP-0", "CP-1", "CP-DR", "CP-NEWS", "CP-L10"),
    # Owner, 2026-11-26: custom routing with whole modules. The contract needs at least one module;
    # a custom run's modules are the analyst's explicit list, completed by the launcher.
    "custom": ("CP-0", "CP-1"),
}
PATHWAY_MODULES: Mapping[PathwayId, tuple[str, ...]] = MappingProxyType(_PRESETS)
# The provider cap per run folder, USD, by pathway: the one table the run start page, its summary,
# the service's launches and the launcher's default read (owner, 2026-11-15: "restructure the
# pathways: Deep max $40, Full $25 and Lite $15"; the five purpose pathways keep the USD 20 of
# ruling 2026-11-11-run-start-submit). Ruling 2026-11-15-pathway-tiers-and-caps. Owner, 2026-11-25:
# "raise cap to 20/30/50": Lite USD 20, Full 30, Deep 50; the others stay at USD 20 (ruling
# 2026-11-25-layer-1-in-all-assessment-pathways); the credit screening's USD 10 is ruled in
# 2026-11-25-deliverables-and-recommendations.
_CAPS_USD: dict[PathwayId, Decimal] = {
    "lite_credit_assessment": Decimal(20),
    "credit_snapshot": Decimal(30),
    "deep_credit_assessment": Decimal(50),
    "earnings_update": Decimal(20),
    "relative_value": Decimal(20),
    "covenant_refinancing": Decimal(20),
    "distressed_restructuring": Decimal(20),
    "portfolio_decision": Decimal(20),
    "short_snapshot": Decimal(20),
    "credit_screening": Decimal(10),
    # Owner, 2026-11-26: "Approve the cap", on "measured spend plus one hold, at most USD 50": the
    # ceiling. A custom run always launches at its computed cap (never above this one).
    "custom": Decimal(50),
}
PATHWAY_CAP_USD: Mapping[PathwayId, Decimal] = MappingProxyType(_CAPS_USD)


class ModuleEstimate(NamedTuple):
    """What one module costs on GPT Sol, USD, at medium and at high effort, and whether the figure
    was measured on a run (else it stands in for a module no run has measured)."""

    medium: Decimal
    high: Decimal
    measured: bool


# The per-module estimate of a custom run's spend (owner, 2026-11-26: "measured spend plus one
# hold, at most USD 50"), the figures of "Estimated spend against the caps" in
# docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md. Data only: if the owner supplies
# other figures this table changes and nothing else. CP-5 is scaled by the handoffs it reads (ten in
# the measured runs) and CP-8 likewise (twelve); that arithmetic is in `owners.cpos_custom`.
# CP-MODEL makes no model call, and CP-L10, CP-MEMO and CP-OS are not offered, so none is listed.
_MODULE_ESTIMATE_USD: dict[str, ModuleEstimate] = {
    # Ruling :147-151: measured, two 13 November Full runs on gpt-6.1-sol, medium / high.
    "CP-0": ModuleEstimate(Decimal("0.29"), Decimal("0.43"), measured=True),
    "CP-1": ModuleEstimate(Decimal("0.42"), Decimal("0.63"), measured=True),
    "CP-1A": ModuleEstimate(Decimal("0.55"), Decimal("0.66"), measured=True),
    "CP-DR": ModuleEstimate(Decimal("0.28"), Decimal("0.44"), measured=True),
    "CP-4": ModuleEstimate(Decimal("0.37"), Decimal("0.37"), measured=True),
    "CP-2": ModuleEstimate(Decimal("0.44"), Decimal("0.61"), measured=True),
    "CP-2A": ModuleEstimate(Decimal("0.62"), Decimal("0.80"), measured=True),
    "CP-2E": ModuleEstimate(Decimal("0.66"), Decimal("0.80"), measured=True),
    "CP-2G": ModuleEstimate(Decimal("0.41"), Decimal("0.77"), measured=True),
    "CP-3": ModuleEstimate(Decimal("0.80"), Decimal("0.97"), measured=True),
    "CP-5": ModuleEstimate(Decimal("2.26"), Decimal("2.80"), measured=True),
    "CP-6": ModuleEstimate(Decimal("0.73"), Decimal("0.99"), measured=True),
    "CP-8": ModuleEstimate(Decimal("0.79"), Decimal("1.08"), measured=True),
    # Ruling :152-155: CP-1B, CP-1C, CP-1D, the 10 November all-module run at medium; at high CP-1B
    # and CP-1C are 1.32 times, CP-1D the one high draft measured.
    "CP-1B": ModuleEstimate(Decimal("0.52"), Decimal("0.69"), measured=True),
    "CP-1C": ModuleEstimate(Decimal("0.35"), Decimal("0.46"), measured=True),
    "CP-1D": ModuleEstimate(Decimal("0.53"), Decimal("0.94"), measured=True),
    # Ruling :156-157: CP-2D and CP-3C, not yet run on current texts: "the mean measured analyst
    # module". Marked not measured, with every other offered module below (no figure exists).
    "CP-2D": ModuleEstimate(Decimal("0.51"), Decimal("0.67"), measured=False),
    "CP-3C": ModuleEstimate(Decimal("0.51"), Decimal("0.67"), measured=False),
    "CP-2H": ModuleEstimate(Decimal("0.51"), Decimal("0.67"), measured=False),
    "CP-3D": ModuleEstimate(Decimal("0.51"), Decimal("0.67"), measured=False),
    "CP-4C": ModuleEstimate(Decimal("0.51"), Decimal("0.67"), measured=False),
    "CP-NEWS": ModuleEstimate(Decimal("0.51"), Decimal("0.67"), measured=False),
}
MODULE_ESTIMATE_USD: Mapping[str, ModuleEstimate] = MappingProxyType(_MODULE_ESTIMATE_USD)
# Pathways that no longer take a new run. Their presets stay wired so retained runs still read and
# their instructions still build; only the launch entry points refuse
# (``cpos_launch.refuse_deactivated``).
DEACTIVATED_PATHWAYS: frozenset[PathwayId] = frozenset({"short_snapshot"})
DEACTIVATED_MESSAGE = "The short credit snapshot is deactivated. Use the lite credit assessment."


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)

    def content_hash(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


class Run(Contract):
    schema_version: Literal["run/2"] = "run/2"
    run_id: Identifier
    issuer_id: Identifier
    issuer_name: Text
    as_of: date
    method_version: Literal["deploy-v-r14"] = "deploy-v-r14"
    case_kind: Literal["public", "private", "synthetic"]
    pathway: PathwayId = "credit_snapshot"
    # Defaults to the Pathway's preset; an explicit value overrides it and is what executes.
    requested_modules: tuple[str, ...] = Field(
        min_length=1,
        default_factory=lambda data: PATHWAY_MODULES[data.get("pathway", "credit_snapshot")],
    )

    # Effective custom phases by parent. A missing parent uses the whole module.
    phase_selection: dict[str, tuple[str, ...]] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )


class Span(Contract):
    locator: Text
    text: str
    formula: str | None = None
    cached_value: str | None = None
    hidden: bool = False
    data_type: str | None = None
    number_format: str | None = None
    note: str | None = None


class Coverage(Contract):
    locator: Text
    status: Literal["retained", "unreadable", "empty"]
    limitation: str | None = None


class Source(Contract):
    schema_version: Literal["source/1"] = "source/1"
    source_id: Identifier
    name: Text
    status: Literal["ready", "missing", "unreadable"]
    sha256: Hash | None = None
    media_type: str | None = None
    spans: tuple[Span, ...] = ()
    limitation: str | None = None
    extractor: Text = "supplied-representation"
    extraction_status: Literal["complete", "degraded", "blocked"] = "degraded"
    coverage: tuple[Coverage, ...] = ()

    @model_validator(mode="after")
    def evidence_status(self) -> Self:
        if self.status == "ready" and (not self.sha256 or not self.spans):
            raise ValueError("ready source requires hash and located content")
        if self.status != "ready" and not self.limitation:
            raise ValueError("unavailable source requires limitation")
        if self.status == "missing" and (self.sha256 or self.spans):
            raise ValueError("missing source cannot have content")
        if len({span.locator for span in self.spans}) != len(self.spans):
            raise ValueError("duplicate source locators")
        if len({item.locator for item in self.coverage}) != len(self.coverage):
            raise ValueError("duplicate coverage locators")
        if self.status == "ready" and self.extraction_status == "blocked":
            raise ValueError("blocked extraction cannot supply ready evidence")
        if self.extraction_status == "complete" and (
            self.status != "ready" or any(item.status != "retained" for item in self.coverage)
        ):
            raise ValueError("complete extraction requires readable and retained coverage")
        return self


class Citation(Contract):
    source_id: Identifier
    source_sha256: Hash = Field(json_schema_extra={PREFILLED_MARKER: "source"})
    locator: Text
    quote: Text


class Input(Contract):
    """A bound input; a module input carries its producer's status (decision 0007)."""

    input_id: Identifier
    sha256: Hash
    status: InputStatus = "accepted"


class Fact(Contract):
    fact_id: Identifier
    label: Text
    table_id: Identifier = "summary"
    row_id: Identifier = "summary"
    field: Identifier = "value"
    amount: Decimal | None = None
    text: str | None = None
    status: Literal["known", "missing", "conflicting", "not_applicable"] = "known"
    unit: str | None = None
    currency: str | None = None
    scale: Decimal = Decimal(1)
    # Displayed decimal places of a per-unit amount (a share price keeps its cents); None means
    # the unit class's own precision, so statement lines stay at 0 dp. Ignored on the exact-text
    # path (no unit class, or an exponent beyond 100), where the exact decimal is shown.
    decimals: int | None = None
    period: str | None = None
    basis: str | None = None
    denominator: str | None = None
    citations: tuple[Citation, ...] = ()
    calculation_id: Identifier | None = None
    value_class: Literal["source", "normalized", "calculated", "analyst_judgment"] | None = None
    source_amount: Decimal | None = None
    stated_amount: Decimal | None = None
    calculation_status: Text | None = None
    formula: Text | None = None
    limitation: str | None = None

    @model_validator(mode="after")
    def value_semantics(self) -> Self:
        if self.scale <= 0:
            raise ValueError("scale must be positive")
        if self.decimals is not None and not 0 <= self.decimals <= 6:
            raise ValueError("decimals must be between 0 and 6")
        if self.amount is not None and self.text is not None:
            raise ValueError("fact cannot contain both amount and text")
        if self.status == "known" and self.amount is None and self.text is None:
            raise ValueError("known fact requires a value")
        if self.status != "known" and (self.amount is not None or self.text is not None):
            raise ValueError("unsettled fact cannot carry a settled value")
        if self.status != "known" and not self.limitation:
            raise ValueError("unsettled fact requires a limitation")
        if self.amount is not None and (not self.unit or not self.period):
            raise ValueError("numeric fact requires explicit unit and period")
        return self


class Claim(Contract):
    claim_id: Identifier
    text: RunText
    citations: tuple[Citation, ...]
    limitation: str | None = None


class Calculation(Contract):
    schema_version: Literal["calculation/1"] = "calculation/1"
    calculation_id: Identifier
    method: Text
    method_version: Text
    formula: Text
    inputs: tuple[Input, ...]
    output: Fact
    limitations: tuple[str, ...] = ()


class TableColumn(Contract):
    field: Identifier
    label: Text


class TableRow(Contract):
    row_id: Identifier
    label: Text
    fact_ids: tuple[Identifier, ...]
    # How the row is drawn; the layout declares it, the page never infers it from the label.
    row_kind: Literal["row", "subtotal", "total", "memo"] = "row"


class ReportTable(Contract):
    """Layout references canonical facts; it never stores replacement values."""

    table_id: Identifier
    title: Text
    columns: Annotated[tuple[TableColumn, ...], Field(min_length=1)]
    rows: tuple[TableRow, ...]
    row_header: Text | None = None
    interface_id: Identifier | None = None
    limitation: Text | None = None


def validate_tables(tables: tuple[ReportTable, ...], facts: tuple[Fact, ...]) -> None:
    """Validate declared layouts against canonical facts; permit undeclared tables."""
    if len({table.table_id for table in tables}) != len(tables):
        raise ValueError("Duplicate report table")
    interface_ids = [table.interface_id for table in tables if table.interface_id is not None]
    if len(interface_ids) != len(set(interface_ids)):
        raise ValueError("Duplicate table interface identity")
    facts_by_id = {fact.fact_id: fact for fact in facts}
    if len(facts_by_id) != len(facts):
        raise ValueError("Duplicate fact identity")

    ids_by_table: dict[str, set[str]] = {}
    for canonical in facts:
        ids_by_table.setdefault(canonical.table_id, set()).add(canonical.fact_id)

    for table in tables:
        if table.interface_id and (
            table.row_header is not None
            or any(column.label != column.field for column in table.columns)
        ):
            raise ValueError(
                "Interface table requires exact field headings without an extra row header"
            )
        column_fields = [column.field for column in table.columns]
        if len(column_fields) != len(set(column_fields)):
            raise ValueError("Duplicate report column")
        if len({row.row_id for row in table.rows}) != len(table.rows):
            raise ValueError("Duplicate report row")

        referenced_fact_ids: set[str] = set()
        for row in table.rows:
            if len(row.fact_ids) != len(column_fields):
                raise ValueError("Report row does not match its columns")
            for field, fact_id in zip(column_fields, row.fact_ids, strict=True):
                fact = facts_by_id.get(fact_id)
                if fact_id in referenced_fact_ids or fact is None:
                    raise ValueError("Report cell repeats or references an unknown fact")
                if (fact.table_id, fact.row_id, fact.field) != (table.table_id, row.row_id, field):
                    raise ValueError("Report cell differs from its canonical fact coordinates")
                referenced_fact_ids.add(fact_id)
        if referenced_fact_ids != ids_by_table.get(table.table_id, set()):
            raise ValueError("Declared report table omits canonical facts")


class Module(Contract):
    schema_version: Literal["module/5"] = "module/5"
    run_id: Identifier
    issuer_id: Identifier
    as_of: date
    method_version: Literal["deploy-v-r14"] = "deploy-v-r14"
    module_id: Identifier
    status: Status = "candidate"
    inputs: tuple[Input, ...] = ()
    facts: tuple[Fact, ...] = ()
    tables: tuple[ReportTable, ...] = ()
    claims: tuple[Claim, ...] = ()
    limitations: tuple[str, ...] = ()
    inherited_limitations: tuple[str, ...] = ()
    attempt: int = Field(default=0, ge=0, le=1)

    @model_validator(mode="after")
    def distinct_records(self) -> Self:
        validate_tables(self.tables, self.facts)
        for identities in (
            [fact.fact_id for fact in self.facts],
            [claim.claim_id for claim in self.claims],
            [item.input_id for item in self.inputs],
        ):
            if len(set(identities)) != len(identities):
                raise ValueError("duplicate artifact record identity")
        if self.status in {"restricted", "blocked", "stale", "rejected"} and not (
            self.limitations or self.inherited_limitations
        ):
            raise ValueError("limited artifact requires explicit limitations")
        if self.status in {"unrun", "not_in_pathway"} and (
            self.facts or self.claims or self.tables
        ):
            raise ValueError(f"{self.status} module cannot carry outputs")
        return self


class AuditMarker(Contract):
    """Findings CP-5 logged against a module, by severity, and the link to CP-5's page; no text."""

    counts: tuple[tuple[Text, int], ...]
    href: Text


class ModuleView(Contract):
    module_id: Identifier
    title: Text
    aliases: tuple[str, ...]
    status: Status = "unrun"
    artifact_sha256: Hash | None = None
    facts: tuple[Fact, ...] = ()
    tables: tuple[ReportTable, ...] = ()
    claims: tuple[Claim, ...] = ()
    limitations: tuple[str, ...] = ()
    audit_marker: AuditMarker | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def output_identity(self) -> Self:
        validate_tables(self.tables, self.facts)
        if (self.facts or self.claims or self.tables) and not self.artifact_sha256:
            raise ValueError("view outputs require an artifact hash")
        if self.status in {"unrun", "not_in_pathway"} and (
            self.facts or self.claims or self.tables or self.artifact_sha256
        ):
            raise ValueError(f"{self.status} view cannot contain outputs")
        return self


class View(Contract):
    schema_version: Literal["view/4"] = "view/4"
    run: Run
    mode: Literal["candidate", "accepted"]
    modules: tuple[ModuleView, ...]
    sources: tuple[Source, ...] = ()
    analytical_qualification: Literal["unrun", "partial", "qualified", "blocked"] = "unrun"
    native_host_qualification: Literal["unrun", "qualified", "blocked"] = "unrun"

    @model_validator(mode="after")
    def snapshot_status(self) -> Self:
        if len({module.module_id for module in self.modules}) != len(self.modules):
            raise ValueError("duplicate view module")
        if self.mode == "accepted" and any(
            module.status
            not in {"accepted", "restricted", "unrun", "not_in_pathway", "blocked", "stale"}
            for module in self.modules
        ):
            raise ValueError("accepted view cannot contain candidate or rejected outputs")
        return self
