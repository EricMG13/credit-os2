"""The CP-1 handoff builder and the hand-worked bridge cases of S7-T0 (shared by the cash bridge
answer keys). Plain string building; no production imports."""

from decimal import Decimal

ISSUER = "Example Synthetic Group"
OCF = "Net Cash from Operating Activities"
FCF = "Free Cash Flow"
NO_WC = "Not supplied: no working capital line is stated"
DATES = {
    "FY2023": ("2022-10-01", "2023-09-30"),
    "FY2024": ("2023-10-01", "2024-09-30"),
}
# The proof's own coverage values (proof/handoffs/CP-1.md), per period.
PROOF = {
    "FY2023": {
        "revenue": "2100",
        "debt": "1500",
        "net": "1200",
        "gross": "3.75",
        "netx": "3.00",
        "cover": "3.20",
        "cash": "300",
        "undrawn": "450",
    },
    "FY2024": {
        "revenue": "2250",
        "debt": "1400",
        "net": "1125",
        "gross": "2.80",
        "netx": "2.25",
        "cover": "4.00",
        "cash": "275",
        "undrawn": "400",
    },
}
NOT_STATED = "Not supplied: not stated"


_CELL_KEYS = ("reported", "adjusted", "interest", "taxes", "wc", "other", "ocf", "capex", "fcf")


def cells(*values: str) -> dict[str, str]:
    """The nine cells in order: reported, adjusted, interest, taxes, wc, other, ocf, capex, fcf."""
    return dict(zip(_CELL_KEYS, values, strict=True))


def handoff(periods: dict[str, dict[str, str]], working_capital: str | None = None) -> str:
    """A CP-1 handoff: the T4.5 cash flow table, the period table and the coverage data."""
    labels = list(periods)
    lines = ["# CP-1", "", "## Request", "", f"{ISSUER} as of 2025-04-30.", "", "## Sources", ""]
    lines += ["- annual.txt", ""]
    lines += ["## Findings", "", "### T4.5 Cash flow statement", ""]
    lines += [f"| Line item | {' | '.join(labels)} | Unit | Basis | Source |"]
    lines += [f"| --- | {' | '.join('---' for _ in labels)} | --- | --- | --- |"]
    rows = (
        ("Cash Interest Paid", "interest"),
        ("Cash Taxes Paid", "taxes"),
        ("Change in Working Capital", "wc"),
        ("Other Operating Items", "other"),
        (OCF, "ocf"),
        ("Capital Expenditures", "capex"),
        (FCF, "fcf"),
    )
    for name, key in rows:
        values = " | ".join(periods[label][key] for label in labels)
        lines.append(f"| {name} | {values} | USD millions | Synthetic. | annual.txt |")
    lines += ["", "### Period table", "", "| Period | Start | End |", "| --- | --- | --- |"]
    for label in labels:
        start, end = DATES.get(label, DATES["FY2024"])
        lines.append(f"| {label} | {start} | {end} |")
    lines += ["", "### Coverage data", ""]
    lines += ["| Field | Period | Value | Unit | Basis |", "| --- | --- | --- | --- | --- |"]
    for label in labels:
        p = PROOF.get(label, PROOF["FY2024"])
        end = DATES.get(label, DATES["FY2024"])[1]
        c = periods[label]
        coverage = [
            ("revenue", p["revenue"], "US$m", "Revenue and EBITDA table"),
            ("EBITDA reported", c["reported"], "US$m", "Income statement"),
            ("EBITDA adjusted", c["adjusted"], "US$m", "Revenue and EBITDA table"),
            ("EBITDA margin", NOT_STATED, "%", "Income statement"),
            ("capex", NOT_STATED, "US$m", "Cash flow statement"),
            ("FCF", NOT_STATED, "US$m", "Cash flow statement"),
            ("total debt", p["debt"], "US$m", "Balance sheet carrying value"),
            ("net debt", p["net"], "US$m", "Net debt data"),
            ("gross leverage", p["gross"], "x", "Leverage table"),
            ("net leverage", p["netx"], "x", "Leverage table"),
            ("secured leverage", NOT_STATED, "x", "Debt stack table"),
            ("interest cover", p["cover"], "x", "Interest cover table"),
            ("cash", p["cash"], "US$m", "Liquidity table"),
            ("undrawn committed facilities", p["undrawn"], "US$m", "Liquidity table"),
            ("fiscal year end", end, "date", "Period table"),
            ("period kind", "FY", "text", "Period table"),
            ("period end date", end, "date", "Period table"),
        ]
        if working_capital is not None:
            coverage.append(("working capital", working_capital, "US$m", "Cash flow statement"))
        lines += [f"| {f} | {label} | {v} | {u} | {b} |" for f, v, u, b in coverage]
    lines += ["", "## Calculations", "", "None.", "", "## Gaps", "", "None.", ""]
    lines += ["## Next module", "", "CP-1A.", ""]
    return "\n".join(lines)


def one(case: dict[str, str], label: str = "FY2024", wc: str | None = None) -> str:
    return handoff({label: case}, working_capital=wc)


A = cells("500", "520", "125", "60", "(40)", "(20)", "275", "(90)", "185")
B = cells("400", "410", "125", "45", "20", "(10)", "250", "(80)", "170")
C = {**A, "ocf": "300", "fcf": "210"}
D = {**A, "wc": "Not supplied: not stated"}
E_ADJUSTED = "Not supplied: adjusted EBITDA is not stated in the results table"
E = {**A, "adjusted": E_ADJUSTED}
F = B
G = cells("410", "400", "125", "45", "20", "(10)", "250", "(80)", "170")


def plain(value: Decimal | int) -> str:
    return format(Decimal(value), "f")
