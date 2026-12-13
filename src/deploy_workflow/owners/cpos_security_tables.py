"""CP-3's typed instrument and comparator rows for the report and Coverage."""

import re
from collections import Counter

from deploy_workflow.credit_os.handoff_fields import STATED_GAP
from deploy_workflow.credit_os.source import valid_date
from deploy_workflow.method_scripts import heading_table, register_table
from deploy_workflow.owners.cpos_cp1_check import _NUMBER
from deploy_workflow.prose_checks import ISO_4217

INSTRUMENTS = "Instrument data"
COMPARABLES = "Descriptive peer and benchmark evidence"
NO_INSTRUMENT = "No instrument assessed"
NO_COMPARABLE = "No comparable assessed"
AGENCIES = ("Moody's", "S&P", "Fitch")
UNITS = {
    "Rank": "text",
    "Coupon": "%",
    "Margin": "bp",
    "Maturity": "date",
    "Size": "money unit",
    "Price": "points",
    "Yield": "%",
    "DM": "bp",
    "Spread": "bp",
}
DECISION_COLUMNS = ("Fundamental", "RV", "Structural", "Bucket", "Rationale")
INSTRUMENT_COLUMNS = (
    "Instrument",
    "Period",
    "Rank",
    "Coupon",
    "Margin",
    "Margin index",
    "Maturity",
    "Size",
    "Size unit",
    "Price",
    "Price basis",
    "Yield",
    "Yield basis",
    "DM",
    "DM tenor",
    "Spread",
    "Spread basis",
    "Quote date",
    *AGENCIES,
    *DECISION_COLUMNS,
    "Basis",
)
COMPARABLE_COLUMNS = (
    "Comparator",
    "Kind",
    "Reference",
    "Rank",
    *AGENCIES,
    "Mat",
    "Size",
    "Size unit",
    "YTM",
    "3Y DM",
    "Δ vs reference",
    "Quote date",
    "Source",
)
KINDS = {"Issuer": 0, "Peer": 1, "Benchmark": 2}
EXTRA_AGENCY = re.compile(r"Rating \((\S(?:.*\S)?)\)")
COVERS = {
    "Margin": "Margin index",
    "Price": "Price basis",
    "Yield": "Yield basis",
    "DM": "DM tenor",
    "Spread": "Spread basis",
}
MATRIX_COLUMNS = (
    "Security / Issuer",
    "Fundamental View",
    "Relative-Value View",
    "Structural / Recovery View",
    "Final Matrix Bucket",
    "Rationale",
)
MONEY_UNIT = re.compile(r"([A-Z]{3}) (?:units?|thousand|million|billion)")
INSTRUCTIONS = (
    f"In Findings write one `### {INSTRUMENTS}` table headed "
    f"`| {' | '.join(INSTRUMENT_COLUMNS)} |`. One row per identified issuer "
    "instrument, using the exact T3.6 name and its five decision cells. Period is the assessment "
    "date. Coupon and Yield are in %, Margin, DM and Spread in bp, Price in points. Write "
    "the contractual margin index, price basis, yield basis (YTM, YTW or stated basis), "
    "DM tenor, spread basis and quote date in their own cells. No midpoint or quote "
    "attribution from an unconfirmed identity. Keep native size with currency and scale "
    "(500 with USD million); no par/carrying substitution. Append Rating (Agency) columns "
    "after Basis for other agencies. Keep source and qualifications in Basis. "
    f"Write one `### {COMPARABLES}` table headed `| {' | '.join(COMPARABLE_COLUMNS)} |`. "
    "For each compared instrument group, name its Reference and give its Issuer row first, "
    "then Peer and Benchmark rows. "
    "Use the exact Instrument data name as Reference, and as Comparator on the Issuer row. "
    "The Issuer row copies that instrument's Rank, ratings, Size, Size unit, Quote date and "
    "Maturity (as Mat), gaps included; it copies Yield as YTM only when the yield basis is "
    "YTM, and DM as 3Y DM only when the DM tenor is 3Y, and otherwise holds a reasoned gap. "
    "Δ vs reference needs a 3Y DM on both rows and is otherwise a reasoned gap. A quote not "
    "confirmed as a listed instrument's fills none of that instrument's cells in either table: "
    "say so in the gap's reason, and list the quote and its written differences in an appendix "
    "table under the source's own name for it. Confirmed quotes, and the peers' and benchmarks' "
    "own, stay. "
    "Keep YTM in %, 3Y DM and its written difference in bp. "
    "A contractual margin or other DM tenor is not 3Y DM. Keep the written difference, its "
    "sign and basis, never created; a positive one needs no `+`. Never pool aggregates into "
    "individual peers. Use "
    f"`Not supplied: <reason>` for unstated values. If a table has no assessable rows, use "
    f"one row named {NO_INSTRUMENT} or {NO_COMPARABLE}, with reasons as gaps except for "
    "the assessment Period and the Basis or Source."
)


def _agencies(header: list[str]) -> dict[str, str]:
    return {
        column: agency[1]
        for column in header[len(INSTRUMENT_COLUMNS) :]
        if (agency := EXTRA_AGENCY.fullmatch(column))
    } | dict(zip(AGENCIES, AGENCIES, strict=True))


def _instrument_header(header: list[str]) -> bool:
    if tuple(header[: len(INSTRUMENT_COLUMNS)]) != INSTRUMENT_COLUMNS:
        return False
    agencies = _agencies(header)
    return len(agencies) == len(header) - len(INSTRUMENT_COLUMNS) + len(AGENCIES) and len(
        {agency.casefold().replace("’", "'") for agency in agencies.values()}
    ) == len(agencies)


def table_rows(findings: str, heading: str) -> list[dict[str, str]] | str:
    if findings.splitlines().count(f"### {heading}") != 1:
        return "write one table under this exact heading in Findings"
    table = heading_table(findings, heading)
    if isinstance(table, str):
        return table
    header, body = table
    valid = (
        _instrument_header(header)
        if heading == INSTRUMENTS
        else tuple(header) == COMPARABLE_COLUMNS
    )
    if not valid or not body:
        return "write the exact typed header and at least one row"
    return [dict(zip(header, row, strict=True)) for row in body]


def coverage_values(instruments: list[dict[str, str]]) -> dict[str, tuple[str, str, str, str]]:
    """Field -> (period, value, unit, basis). Quote digits and evidence stay as written."""
    wanted: dict[str, tuple[str, str, str, str]] = {}
    for row in instruments:
        name, period = row["Instrument"], row["Period"]
        for column, unit in UNITS.items():
            if column == "Size" and not STATED_GAP.match(row["Size unit"]):
                unit = row["Size unit"]
            field = column if column == "DM" else column.lower()
            wanted[f"{field} ({name})"] = (period, row[column], unit, row["Basis"])
        for column, agency in _agencies(list(row)).items():
            wanted[f"rating ({name} / {agency})"] = (period, row[column], "text", row["Basis"])
    return wanted


def _missing(cell: str) -> bool:
    label = cell.casefold()
    return label in {"", "-", "—", "n/a", "not stated"} or label.startswith("not supplied")


def _reasoned_gap(cell: str) -> bool:
    return bool(STATED_GAP.match(cell)) and cell.partition(":")[2].strip() != "<reason>"


def _plain_number(column: str, cell: str) -> bool:
    if column == "Δ vs reference" and cell.startswith("+") and not cell.startswith("+-"):
        cell = cell[1:]
    return bool(_NUMBER.fullmatch(cell))


def _cell_issues(
    row: dict[str, str], numeric: tuple[str, ...], dates: tuple[str, ...]
) -> list[str]:
    issues = []
    for column, cell in row.items():
        if _reasoned_gap(cell):
            continue
        if _missing(cell):
            issues.append(f"{column} needs a value or a reasoned gap")
        elif column in numeric and not _plain_number(column, cell):
            issues.append(f"{column} needs one plain number or a reasoned gap")
        elif column in dates and not valid_date(cell):
            issues.append(f"{column} needs an ISO date or a reasoned gap")
    size = MONEY_UNIT.fullmatch(row["Size unit"])
    both_unknown = _reasoned_gap(row["Size"]) and _reasoned_gap(row["Size unit"])
    if not (both_unknown or (size and size[1] in ISO_4217)):
        issues.append("Size needs its own ISO currency and scale")
    evidence = row["Basis"] if "Basis" in row else row["Source"]
    if _missing(evidence):
        issues.append("give the row's evidence or gap basis")
    return issues


def _market_issues(row: dict[str, str]) -> list[str]:
    issues = [
        f"{measure} needs its quoted {basis.lower()}"
        for measure, basis in COVERS.items()
        if not _missing(row[measure]) and _missing(row[basis])
    ]
    if valid_date(row["Quote date"]) and row["Quote date"] > row["Period"]:
        issues.append("Quote date is after Period")
    if (
        valid_date(row["Maturity"])
        and valid_date(row["Quote date"])
        and row["Maturity"] < row["Quote date"]
        and any(not _missing(row[field]) for field in ("Price", "Yield", "DM", "Spread"))
    ):
        issues.append("a quote after maturity cannot supply current market fields")
    return issues


def _decision_sources(findings: str) -> dict[str, tuple[str, ...]]:
    table = register_table(findings, "T3.6")
    if isinstance(table, str):
        return {}
    header, rows = table
    if any(header.count(column) != 1 for column in MATRIX_COLUMNS):
        return {}
    name, *columns = (header.index(column) for column in MATRIX_COLUMNS)
    identities = Counter(row[name] for row in rows)
    return {
        row[name]: tuple(row[index] for index in columns)
        for row in rows
        if identities[row[name]] == 1
    }


def _placeholder_ok(
    rows: list[dict[str, str]], identity: str, placeholder: str, retained: tuple[str, ...]
) -> bool:
    return (
        len(rows) == 1
        and rows[0][identity] == placeholder
        and all(column in retained or _reasoned_gap(cell) for column, cell in rows[0].items())
    )


def instrument_issues(findings: str, rows: list[dict[str, str]], as_of: str | None) -> list[str]:
    issues = []
    numeric = ("Coupon", "Margin", "Size", "Price", "Yield", "DM", "Spread")
    names = [row["Instrument"] for row in rows]
    if len({name.casefold() for name in names}) != len(names):
        issues.append("give each instrument one distinct name")
    periods = {row["Period"] for row in rows}
    if len(periods) != 1 or not all(map(valid_date, periods)):
        issues.append("give all instruments one assessment Period as an ISO date")
    if as_of is not None and periods != {as_of}:
        issues.append(f"use the assessment date {as_of} as Period")
    if NO_INSTRUMENT in names:
        if not _placeholder_ok(
            rows, "Instrument", NO_INSTRUMENT, ("Instrument", "Period", "Basis")
        ):
            issues.append(f"use {NO_INSTRUMENT} only as the sole row with reasoned gaps")
    else:
        decisions = _decision_sources(findings)
        for row in rows:
            name = row["Instrument"]
            if _missing(name) or decisions.get(name) != tuple(row[c] for c in DECISION_COLUMNS):
                issues.append(f"{name}: name one distinct T3.6 instrument and copy its decisions")
    for row in rows:
        issues.extend(
            f"{row['Instrument']}: {issue}"
            for issue in _cell_issues(row, numeric, ("Maturity", "Quote date"))
            + _rating_issues(row, tuple(_agencies(list(row))))
            + _market_issues(row)
        )
    return issues


def _rating_issues(row: dict[str, str], columns: tuple[str, ...]) -> list[str]:
    return [
        f"{column} needs one agency rating"
        for column in columns
        if not _reasoned_gap(row[column]) and re.search(r"[/;]", row[column])
    ]


def _reference_issues(row: dict[str, str], origin: dict[str, str]) -> list[str]:
    if row["Kind"] != "Issuer":
        return []
    exact = ("Rank", *AGENCIES, "Size", "Size unit", "Quote date")
    source = {column: origin[column] for column in exact} | {"Mat": origin["Maturity"]}
    if origin["Yield basis"] == "YTM":
        source["YTM"] = origin["Yield"]
    if origin["DM tenor"] == "3Y":
        source["3Y DM"] = origin["DM"]
    issues = [
        _copy_issue(column, value, origin["Period"])
        + (f", replacing `{row[column]}`" if row["Comparator"] != row["Reference"] else "")
        for column, value in source.items()
        if row[column] != value
    ]
    issues.extend(
        f"give a gap for {column} without the required quote basis "
        f"(Instrument data has no {column} for `{origin['Instrument']}`)"
        for column in ("YTM", "3Y DM")
        if column not in source and not STATED_GAP.match(row[column])
    )
    return issues


def _copy_issue(column: str, value: str, period: str) -> str:
    if column == "Quote date" and valid_date(value) and value > period:
        field = "Quote date"
    elif column == "3Y DM" and not (_reasoned_gap(value) or _plain_number("DM", value)):
        field = "DM"
    else:
        return f"copy the reference instrument's {column} as `{value}`"
    return f"correct {field} `{value}` in Instrument data, then copy the corrected cell as {column}"


_DM_DIFFERENCE = "a 3Y DM difference needs written 3Y DM on both sides"
_COPY_ISSUER = (
    "Copy Rank, ratings, Size, Size unit, Quote date and Maturity (as Mat) from Instrument data, "
    "gaps included. Copy Yield as YTM only with a YTM yield basis and DM as 3Y DM only with a "
    "3Y DM tenor. Otherwise give a reasoned gap for that quote"
)


def _reference_label(reference: str, count: int) -> str:
    return f"Reference `{reference}` ({count} row{'s' if count != 1 else ''})"


def _unbound_reference_issues(
    unbound: Counter[str], instruments: list[dict[str, str]]
) -> list[str]:
    if not unbound:
        return []
    listed_names = {row["Instrument"] for row in instruments} - {NO_INSTRUMENT}
    issues = []
    unknown = []
    for reference, count in unbound.items():
        label = _reference_label(reference, count)
        if reference in listed_names:
            issues.append(
                f"{label} has no Issuer row. Add its Issuer row first, "
                f"using `{reference}` as Comparator and Reference. {_COPY_ISSUER}"
            )
        else:
            unknown.append(f"{label} is not an instrument in Instrument data")
    if not unknown:
        return issues
    if listed_names:
        listed = ", ".join(f"`{name}`" for name in sorted(listed_names))
        repair = (
            f"Unknown References. Instrument data lists {listed}. "
            "For each compared listed instrument, put one Issuer row first, using its exact name "
            "as Comparator and Reference. If that row already exists, keep it and remove the "
            "Issuer row under the unknown name. Otherwise add the listed Issuer row or replace "
            "the Issuer row under the unknown name. Follow it with its Peer and Benchmark rows, "
            "each with that same "
            f"Reference. {_COPY_ISSUER}. Keep a Δ vs reference only when both rows have 3Y DM and "
            "the source wrote that difference against this instrument's confirmed 3Y DM. "
            "Otherwise write a reasoned gap. Never compute a difference or reuse one measured "
            "against an unconfirmed or other quote. Keep confirmed Peer and Benchmark quotes. "
            "List any unconfirmed quote and its written differences in an appendix table under "
            "the source's own name for it. Each Quote date must be on or before the reference "
            "instrument's Period, or be a reasoned gap"
        )
    elif len(instruments) == 1:
        repair = (
            f"Instrument data lists no assessed instruments. Use the sole row `{NO_COMPARABLE}` "
            "with reasoned gaps except for Comparator and Source"
        )
    else:
        repair = "Write a valid Instrument data table before assigning References"
    return [*issues, repair, *unknown]


def comparable_issues(rows: list[dict[str, str]], instruments: list[dict[str, str]]) -> list[str]:
    issues = []
    names = {row["Comparator"] for row in rows}
    if NO_COMPARABLE in names and not _placeholder_ok(
        rows, "Comparator", NO_COMPARABLE, ("Comparator", "Source")
    ):
        issues.append(f"use {NO_COMPARABLE} only as the sole row with reasoned gaps")
    origins = {row["Instrument"]: row for row in instruments if row["Instrument"] != NO_INSTRUMENT}
    references = {row["Reference"] for row in rows if row["Kind"] == "Issuer"}
    seen: set[tuple[str, str]] = set()
    order: dict[str, int] = {}
    unbound: Counter[str] = Counter()
    issuer_dm_gaps: Counter[str] = Counter()
    for row in rows:
        name, reference = row["Comparator"], row["Reference"]
        problems = _cell_issues(
            row, ("Size", "YTM", "3Y DM", "Δ vs reference"), ("Mat", "Quote date")
        ) + _rating_issues(row, AGENCIES)
        if name != NO_COMPARABLE:
            origin = origins.get(reference)
            if origin is None or reference not in references:
                unbound[reference] += 1
            if origin is not None:
                problems += _comparable_identity(row, origin, seen, order, issuer_dm_gaps)
        issues.extend(f"{name}: {message}" for message in problems)
    issues.extend(_unbound_reference_issues(unbound, instruments))
    issues.extend(
        f"{_reference_label(reference, count)}: {_DM_DIFFERENCE}. "
        "Instrument data has no 3Y DM for the Issuer. Write a reasoned gap for each Δ vs reference"
        for reference, count in issuer_dm_gaps.items()
    )
    return issues


def _comparable_identity(
    row: dict[str, str],
    origin: dict[str, str],
    seen: set[tuple[str, str]],
    order: dict[str, int],
    issuer_dm_gaps: Counter[str],
) -> list[str]:
    name, reference, kind = (row[column] for column in ("Comparator", "Reference", "Kind"))
    issues = []
    issuer = kind == "Issuer"
    misnamed_issuer = issuer and name != reference
    valid_identity = kind in KINDS and not _missing(name) and (name == reference) == issuer
    if misnamed_issuer:
        issues.append(f"write `{reference}` as Comparator on this Issuer row")
    elif not valid_identity:
        issues.append("identify the Issuer reference, Peer or Benchmark")
    if valid_identity or misnamed_issuer:
        issues.extend(_reference_issues(row, origin))
        key = (reference.casefold(), (reference if misnamed_issuer else name).casefold())
        if key in seen or KINDS[kind] < order.get(reference, 0):
            issues.append("use distinct rows with the Issuer first, then Peers, then Benchmarks")
        if valid_identity:
            seen.add(key)
            order[reference] = KINDS[kind]
    if not _missing(row["Δ vs reference"]):
        if _missing(row["3Y DM"]):
            issues.append(
                f"{_DM_DIFFERENCE}. Since this row has no 3Y DM for Reference `{reference}`, "
                "write a reasoned gap for Δ vs reference"
            )
        if _missing(origin["DM"]) or origin["DM tenor"] != "3Y":
            issuer_dm_gaps[reference] += 1
    if valid_date(row["Quote date"]) and row["Quote date"] > origin["Period"]:
        issues.append("Quote date is after the reference assessment Period")
    return issues
