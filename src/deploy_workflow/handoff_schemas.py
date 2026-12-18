"""Pure-stdlib schema literals and regexes shared by launcher checks and library readers."""

import re

CHART_PREFIX = "Chart data: "
CHART_LAST_COLUMNS = ("Reporting unit", "Basis and limitation")
BRIDGE_HEADING = f"{CHART_PREFIX}EBITDA bridge"
DEBT_STACK_HEADING = f"{CHART_PREFIX}debt stack"
MARKET_YIELD_HEADING = f"{CHART_PREFIX}yield against maturity"
RECOVERY_BY_CLASS = f"{CHART_PREFIX}recovery by class"
ALLOCATION_HEADING = f"{CHART_PREFIX}value allocation"
REVENUE_EBITDA_HEADING = f"{CHART_PREFIX}revenue and EBITDA"
LIQUIDITY_BRIDGE_HEADING = f"{CHART_PREFIX}liquidity bridge"
REFINANCING_NEED_HEADING = f"{CHART_PREFIX}refinancing need"
PRIOR_RESULTS_HEADING = f"{CHART_PREFIX}prior and current results"
MARGIN_KPI_HEADING = f"{CHART_PREFIX}margin and KPI changes"

DIRECTIONS = ("Passes below", "Passes at or below", "Passes above", "Passes at or above")
SECURED_CHOICES = ("Yes", "No")

DEBT_STACK_COLUMNS = ("Facility", "Ranking", "Secured", "Amount", "Cumulative leverage")
COVENANT_COLUMNS = ("Test", "Threshold", "Current", "Headroom", "Direction")
TRIGGER_COLUMNS = ("Agency", "Trigger", "Threshold", "Current", "Direction")
LIMIT_COLUMNS = ("Limit", "Current exposure", "Proposed exposure", "Limit value")
PAIR_COLUMNS = ("Measure", "Prior period", "Prior", "Current period", "Current")
PEER_COLUMNS = ("Metric", "Issuer", "Peer low", "Peer median", "Peer high", "Peer count")
YIELD_COLUMNS = ("Instrument", "Maturity date", "Yield", "Spread", "Quote date", "Source class")
RECOVERY_COLUMNS = ("Class", "Scenario", "Claim", "Recovery", "Recovery %")

# Thousands are grouped in threes or not at all; shared by launcher and reader checks.
PLAIN_NUMBER = re.compile(r"-?(?:[1-9]\d{0,2}(?:,\d{3})+|\d+)(?:\.\d+)?")
# CP-1's money tables state the issuer's own currency: `US$m`, or its code and `m` (`GBPm`).
MONEY_UNIT = re.compile(r"US\$m|[A-Z]{3}m", re.ASCII)

EVENT_PREFIX = "Events: "
EVENT_COLUMNS = (
    *("Event date", "Date precision", "Published", "Event"),
    *("Status", "Source", "Credit relevance"),
)
EVENT_SHAPES: dict[str, re.Pattern[str]] = {
    "month": re.compile(r"\d{4}-(?:0[1-9]|1[0-2])", re.ASCII),
    "quarter": re.compile(r"\d{4}-Q[1-4]", re.ASCII),
    "year": re.compile(r"\d{4}", re.ASCII),
}
EVENT_STATUS = re.compile(
    r"(?:Historical|Scheduled|Scenario) \u2014 \S|User reminder(?: \u2014 \S|$)"
)

MAP_PREFIX = "Map: "
DASHES = ("\u2014", "-", "\u2013")  # An Evidence cell that is only a dash states nothing.
EDGE_COLUMNS = ("From", "Relationship", "Edge type", "To", "Evidence")
FACTS = ("Documentary Fact", "Management Language", "Analyst Interpretation")
MAP_EDGES: dict[str, tuple[str, ...]] = {
    "ownership and control": ("Ownership", "Legal control", "Guarantee", "Other stated"),
    "operating model to credit": (*FACTS, "Insufficient Information"),
    "credit-risk transmission": (*FACTS, "Insufficient Information"),
    "stress scenario": ("Assumption", "Test outcome", "Explanation"),
    "legal entities": ("Ownership", "Guarantee", "Security", "Structural claim"),
    "intercreditor": (
        "Payment rank",
        "Security rank",
        "Enforcement control",
        "Standstill",
        "Release",
    ),
    "support and contradiction": ("Supports", "Contradicts", "Unresolved"),
}
