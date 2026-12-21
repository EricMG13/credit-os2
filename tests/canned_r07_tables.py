"""The R07 typed tables of the suite's canned module replies, for tests whose fake provider answers
the launcher's current instructions. Synthetic: they prove wiring, not analysis.

Every row is typed by hand. A figure is written only where the canned reply of
`test_cpos_launch` already states it (CP-2's scorecard levels and CP-4C's recoveries); everything
else is a reasoned gap. `test_cpos_launch.answer` itself stays as it was: its older tests strip
these contracts, and the pin tests rely on its reply being refused under the current ones."""

import re
import sys

from test_cpos_launch import AS_OF, CP2_FACTORS, ROOT, answer, covenant_answer

sys.path.insert(0, str(ROOT))  # Needed by the standalone fixture launchers.
from proof.launcher import _maybe_layer1_decline

GAP = "Not supplied: not stated in the synthetic canned reply"
BASIS = "Synthetic canned reply"


def _table(head: tuple[str, ...], *rows: tuple[str, ...]) -> str:
    return "\n".join(f"| {' | '.join(cells)} |" for cells in (head, ("---",) * len(head), *rows))


def _coverage(*rows: tuple[str, str, str], period: str = AS_OF) -> str:
    """Rows of (field, value, unit)."""
    return _table(
        ("Field", "Period", "Value", "Unit", "Basis"),
        *((field, period, value, unit, BASIS) for field, value, unit in rows),
    )


def _gaps(*fields: tuple[str, str], period: str = AS_OF) -> str:
    return _coverage(*((field, GAP, unit) for field, unit in fields), period=period)


# CP-3: no instrument and no comparison are assessed, so each typed table is its one gap row.
INSTRUMENT_HEAD = (
    *("Instrument", "Period", "Rank", "Coupon", "Margin", "Margin index", "Maturity", "Size"),
    *("Size unit", "Price", "Price basis", "Yield", "Yield basis", "DM", "DM tenor", "Spread"),
    *("Spread basis", "Quote date", "Moody's", "S&P", "Fitch", "Fundamental", "RV"),
    *("Structural", "Bucket", "Rationale", "Basis"),
)
COMPARABLE_HEAD = (
    *("Comparator", "Kind", "Reference", "Rank", "Moody's", "S&P", "Fitch", "Mat", "Size"),
    *("Size unit", "YTM", "3Y DM", "Δ vs reference", "Quote date", "Source"),
)
NO_INSTRUMENT = "No instrument assessed"
INSTRUMENT_FIELDS = (
    *(("rank", "text"), ("coupon", "%"), ("margin", "bp"), ("maturity", "date")),
    *(("size", "money unit"), ("price", "points"), ("yield", "%"), ("DM", "bp")),
    ("spread", "bp"),
)
CP3 = {
    "Instrument data": _table(
        INSTRUMENT_HEAD, (NO_INSTRUMENT, AS_OF, *(GAP,) * (len(INSTRUMENT_HEAD) - 3), BASIS)
    ),
    "Descriptive peer and benchmark evidence": _table(
        COMPARABLE_HEAD,
        ("No comparable assessed", *(GAP,) * (len(COMPARABLE_HEAD) - 2), BASIS),
    ),
    "Coverage data": _gaps(
        *((f"{field} ({NO_INSTRUMENT})", unit) for field, unit in INSTRUMENT_FIELDS),
        *((f"rating ({NO_INSTRUMENT} / {a})", "text") for a in ("Moody's", "S&P", "Fitch")),
    ),
}

SECTIONS: dict[str, dict[str, str]] = {
    # The levels of the canned T2.13: every factor 3 but the last, which it does not score.
    "CP-2": {
        "Coverage data": _coverage(
            *((factor, "3", "level") for factor in CP2_FACTORS[:-1]),
            ("Financial policy", GAP, "level"),
        )
    },
    "CP-2A": {
        "Coverage data": _gaps(
            ("stressed net leverage (Not assessed)", "x"),
            ("interest cover (Not assessed)", "x"),
            ("FCF / debt (Not assessed)", "%"),
        )
    },
    "CP-2D": {
        "Coverage data": _gaps(
            ("runway in months", "months"), ("FCF / debt", "%"), ("cash conversion", "%")
        )
    },
    "CP-2H": {
        "Coverage data": _gaps(
            ("rating (Not assessed)", "text"),
            ("outlook (Not assessed)", "text"),
            ("rating date (Not assessed)", "date"),
            ("notches to next trigger (Not assessed)", "notches"),
        )
    },
    "CP-3": CP3,
    "CP-3C": {
        "Coverage data": _gaps(
            ("maturities in the next 24 months", "US$m"),
            ("maturities over liquidity", "x"),
            ("LME likelihood", "text"),
        ),
        "Refinancing paths": _table(
            ("Path", "Feasibility", "Likelihood"),
            ("No path assessed", "Not assessed", "Not assessed"),
        ),
    },
    "CP-4": {
        "Coverage data": _gaps(
            ("tightest test", "text"),
            ("tightest test level", "x"),
            ("tightest test headroom", "x"),
            ("restricted-payment basket capacity", "US$m"),
            ("debt basket capacity", "US$m"),
            ("MFN", "text"),
            ("blocker (Not assessed)", "yes/no"),
        ),
        "Covenant baskets": _table(
            ("Basket", "Type", "Floor", "Share of EBITDA", "Ratio test"),
            ("No basket assessed", *(GAP,) * 4),
        ),
    },
    # The recoveries of the canned `Chart data: recovery by class`; it names no fulcrum.
    "CP-4C": {
        "Coverage data": _coverage(
            ("recovery (Base / Senior secured)", "90", "%"),
            ("recovery (Downside / Senior secured)", "60", "%"),
            ("recovery (Base / Unsecured)", "15", "%"),
            ("recovery (Downside / Unsecured)", "Not supplied: no downside value", "%"),
            ("fulcrum class (Not assessed)", GAP, "text"),
        )
    },
}

FORECAST_GAPS = (
    ("net leverage (Base)", "x"),
    ("interest cover (Base)", "x"),
    ("net leverage (Downside)", "x"),
    ("interest cover (Downside)", "x"),
)


def _forecast_coverage(text: str) -> str:
    """The canned CP-2G declines its forecast. The covenant reply's declined inputs block still
    names the fiscal years FY2025E and FY2026E; the plain reply has no block, so no horizon."""
    periods = ("FY2025E", "FY2026E") if "```json" in text else ("Not supplied",)
    tables = [_gaps(*FORECAST_GAPS, period=period) for period in periods]
    return "\n".join((tables[0], *(row for t in tables[1:] for row in t.splitlines()[2:])))


# CP-3D: the one numeric point of the canned yield chart (6.4% quoted 2024-12-31) gets the basis
# label and the two matching observation rows of its own registers.
T3E1_COLUMNS = (
    *("security_id", "issuer", "currency", "coupon", "maturity/call", "seniority", "source"),
    *("timestamp", "quote_type", "freshness"),
)
T3E2_COLUMNS = (
    *("security_id", "bid/mid/ask or evaluated price", "yield", "spread/OAS/DM", "duration"),
    *("benchmark", "observation ID"),
)


def _register(columns: tuple[str, ...], stated: dict[str, str]) -> str:
    return _table(columns, tuple(stated.get(column, GAP) for column in columns))


_YIELD_EDITS = (
    (
        r"(\| Synthetic 2028 note \|[^\n]*\| % \| )Synthetic\. \|",
        r"\g<1>Yield basis: YTM. Synthetic. |",
    ),
    (
        r"(### T3E\.1 - Register\n\n)(?:\|[^\n]*\n)+",
        r"\g<1>"
        + _register(T3E1_COLUMNS, {"security_id": "Synthetic 2028 note", "timestamp": "2024-12-31"})
        + "\n",
    ),
    (
        r"(### T3E\.2 - Register\n\n)(?:\|[^\n]*\n)+",
        r"\g<1>"
        + _register(T3E2_COLUMNS, {"security_id": "Synthetic 2028 note", "yield": "YTM 6.4%"})
        + "\n",
    ),
)


def _with_section(text: str, heading: str, body: str) -> str:
    """Write ``body`` under ``heading``: in place of a stub the reply already has under that report
    selector, otherwise as a new section at the end of Findings."""
    section = f"### {heading}\n\n{body}\n\n"
    stub = re.compile(rf"^### {re.escape(heading)}\n.*?(?=^##)", re.MULTILINE | re.DOTALL)
    if stub.search(text):
        return stub.sub(lambda _: section, text, count=1)
    before, mark, after = text.partition("## Calculations")
    if not mark:
        raise ValueError("the canned reply has no Calculations section")
    return before + section + mark + after


def with_r07_tables(text: str, module: str) -> str:
    sections = SECTIONS.get(module, {})
    if module == "CP-2G":
        sections = {"Coverage data": _forecast_coverage(text)}
    for heading, body in sections.items():
        text = _with_section(text, heading, body)
    if module == "CP-3D" and "Synthetic 2028 note" in text:
        for pattern, replacement in _YIELD_EDITS:
            text, count = re.subn(pattern, replacement, text)
            if count != 1:
                raise ValueError(f"the canned CP-3D reply has no single match for {pattern}")
    return text


def _with_decline(context: dict, text: str) -> str:
    has_pathway = context.get("run", {}).get("pathway")
    return _maybe_layer1_decline(context["module_id"], text, context) if has_pathway else text


def current_answer(context: dict, routes: list) -> str:
    return _with_decline(context, with_r07_tables(answer(context, routes), context["module_id"]))


def current_covenant_answer(context: dict, routes: list) -> str:
    text = with_r07_tables(covenant_answer(context, routes), context["module_id"])
    return _with_decline(context, text)
