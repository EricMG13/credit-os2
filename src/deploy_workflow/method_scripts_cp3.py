"""CP-3's method scripts on its `### Recovery waterfall` table (harness:
`deploy_workflow.method_scripts`): `recovery_waterfall.py` for the allocation, and CP-1C's
`peer_statistics.py` for each case's enterprise value.

The SKILL names `recovery_waterfall.py` as the owner of "per-class recovery under each
enterprise-value case and the fulcrum in each", and CP-4B's runbook says "CP-3A owns the dollar
waterfall". No CP-3 register holds its inputs or results (T3B.2's Amount is carrying value, T3B.4
an ordinal, T3B.6 a label; no register holds an enterprise value), so CP-3 is asked for one table
(owner, 2026-11-15: "1. yes 2. yes 3. yes"):

| Line | Amount | Low | Base | High | Currency | Scale |
|---|---|---|---|---|---|---|
| Enterprise value | — | <EV> | <EV> | <EV> | USD | m |
| EV multiple | — | <x> | <x> | <x> | — | — |
| EV metric | — | <EBITDA> | <EBITDA> | <EBITDA> | USD | m |
| EV basis | — | <metric, period, multiple basis, source> | ... | ... | — | — |
| Cost: <label> | <amount> | — | — | — | USD | m |
| Claim: <instrument> | <claim> | <recovery %> | <recovery %> | <recovery %> | USD | m |
| Fulcrum | — | <instrument or None> | ... | ... | — | — |
| Residual to equity | — | <amount> | <amount> | <amount> | USD | m |

Where CP-3 receives CP-1C, the cases are CP-1C's T4.10 Low, Median and High implied EV (this
overrides CP-1C's own "NOT recovery estimate" rule for CP-3's use only); otherwise CP-3 states its
own cases with their basis, or `Not supplied: <reason>` where none can be supported (recorded, not
refused). Claims are allocated in row order, senior first, as the script takes them. A handoff
without the table, unless CP-3 stopped at its gate, is sent back.
"""

import re
import types
from dataclasses import dataclass, replace
from typing import Any

from deploy_workflow import method_scripts as core
from deploy_workflow import method_scripts_cp3_ev as cp3_ev
from deploy_workflow.method_scripts import (
    AMOUNT_STEP,
    ARCHIVE,
    Loaded,
    Outcome,
    Status,
    Table,
    Upstream,
    _cell_half,
    _Claim,
    _columns,
    _judged,
    _label,
    _NotChecked,
    _plain,
    _value,
    _Where,
    blank,
    currency_of,
    quotient_slack,
    said_none,
    scale_of,
    share,
)
from deploy_workflow.prose_checks import ISO_4217

RECOVERY = ARCHIVE + "skills/cp-4c-restructuring-fulcrum/scripts/recovery_waterfall.py"
WATERFALL_HEADING = "Recovery waterfall"
CASES = ("Low", "Base", "High")
WATERFALL_COLUMNS = ("Line", "Amount", *CASES, "Currency", "Scale")
EV, FULCRUM, RESIDUAL = "Enterprise value", "Fulcrum", "Residual to equity"
# No debt claim is the fulcrum: value covers all of them, or none recovers in part.
NO_FULCRUM = ("none", "no fulcrum", "n/a", "na", "not applicable", "equity", "nil")
RECOVERY_FORMULA = (
    "Recovery = min(claim, value left after the costs and every senior claim) / claim, value "
    "allocated in the table's row order (recovery_waterfall.py)"
)
FULCRUM_FORMULA = (
    "The fulcrum is the first claim, in row order, that recovers more than nothing and less than "
    "in full; a boundary or zero recovery is no fulcrum (recovery_waterfall.py)"
)
RESIDUAL_FORMULA = (
    "Residual to equity = enterprise value - costs - every claim's recovery, floored at 0; value "
    "the claims do not absorb is not left unallocated (recovery_waterfall.py)"
)
MULTIPLE, METRIC, BASIS = "EV multiple", "EV metric", "EV basis"
BASIS_ROWS = (MULTIPLE, METRIC, BASIS)
ALT_EV = "Alternative EV sensitivity"
_ALT_EV_LABELS = (
    "alternative ev sensitivity",
    "alt ev sensitivity",
    "alternative ev fulcrum sensitivity",
    "precedent ev sensitivity",
    "precedent m&a ev sensitivity",
    "public trading ev sensitivity",
)
_ALT_EV_INLINE_LINE = re.compile(
    r"^\s*(?:[-*•]\s+)?(?:\*\*\s*(?P<b>[^*]+?)\s*\*\*|`(?P<c>[^`]+?)`|(?P<p>[^:—–-]+?))"
    r"\s*(?P<sep>[:—–-])?\s*(?P<body>.*)$"
)
# A separately stated alternative EV is a money claim as well as a fulcrum claim.
_QUOTE_CODES = "|".join(sorted(ISO_4217))
_QUOTE_CURRENCY = rf"(?:US\$|[$€£]|(?:[A-Z]{{3}}|(?i:{_QUOTE_CODES}))(?![A-Za-z]))"
_QUOTE_SCALE = r"(?i:billions?|millions?|thousands?|bn|mn|mm|m|k)\b"
_QUOTE_UNIT = rf"(?:{_QUOTE_CURRENCY}|{_QUOTE_SCALE})"
_QUOTE_SUFFIX = rf"(?:{_QUOTE_UNIT}|\(\s*{_QUOTE_UNIT}(?:\s+{_QUOTE_UNIT})?\s*\))"
_EV_AMOUNT = re.compile(
    r"\b(?i:EV|enterprise value)\s*(?:of\s+|is\s+|[:=]\s*)?"
    rf"(?P<amount>(?P<prefix>{_QUOTE_CURRENCY}\s*)?"
    r"(?P<number>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    rf"(?P<suffix>(?:(?:\s*/\s*|\s*){_QUOTE_SUFFIX})*))"
    r"(?![\w/%]|[.,]\d)",
)


_UNCHANGED_CUES = re.compile(
    r"\bunchanged\b|\bsame\s+fulcrum\b|\bno\s+(?:fulcrum\s+)?(?:change|shift)\b"
    r"|\bfulcrum\s+(?:remains?|stays?)\s+(?:the\s+same|unchanged)\b"
    r"|\bremains?\s+(?:the\s+)?fulcrum\b",
    re.IGNORECASE,
)
_NEG_UNCHANGED_RE = re.compile(
    r"\bnot\s+unchanged\b"
    r"|\bno\s+longer\s+(?:the\s+)?fulcrum\b"
    r"|\b(?:(?:does|do|would|will|can)\s+not|doesn't|don't|wouldn't|won't|cannot|can't|"
    r"not|never)\s+(?:remain|stay)s?\s+(?:the\s+)?(?:same|unchanged|fulcrum)\b",
    re.IGNORECASE,
)
_NEG_SHIFT_RE = re.compile(
    r"\b(?:(?:does|do|would|will|can)\s+not|doesn't|don't|wouldn't|won't|cannot|can't|"
    r"not|never|without)\s+(?:a\s+)?(?:shifts?|shifting|changes?|changing|moves?|moving|"
    r"flips?|flipping|alters?|altering)\b[^.;]*\bfulcrum\b"
    r"|\bfulcrum\b[^.;]*?\b(?:(?:does|do|would|will|can)\s+not|doesn't|don't|wouldn't|"
    r"won't|cannot|can't|not|never)\s+(?:shifts?|changes?|moves?|flips?|alters?)\b"
    r"|\bno\s+(?:fulcrum\s+)?(?:shift|change|move|flip)\b(?:\s+in\s+(?:the\s+)?fulcrum\b)?"
    r"|\bwithout\s+(?:a\s+)?(?:shift|change|move|flip)\s+in\s+(?:the\s+)?fulcrum\b",
    re.IGNORECASE,
)
# A negative destination alone does not identify the actual fulcrum or say it stayed put.
_NEGATED_DESTINATION = re.compile(
    r"(?:\bfulcrum\s+)?\b(?:(?:does|do|would|will|can)\s+not|doesn't|wouldn't|won't|"
    r"cannot|can't|never|not)\s+(?:shift|move|change|flip)s?\s+"
    r"(?:(?:the\s+)?fulcrum\s+)?(?:from\s+[^.;]+?\s+)?to\s+[^.;]+",
    re.IGNORECASE,
)
_SHIFT_CUES = re.compile(
    r"\b(?:shifts?|changes?|moves?|flips?)\b[^.;]*\bfulcrum\b"
    r"|\bfulcrum\s+(?:shifts?|changes?|moves?|flips?|becomes?)\b"
    r"|\bbecomes?\s+(?:the\s+)?fulcrum\b"
    r"|\bis\s+now\s+(?:the\s+)?fulcrum\b"
    r"|\bnew\s+fulcrum\b",
    re.IGNORECASE,
)
_SHIFT_CLAUSE_RE = re.compile(r"\b(?:shifts?|changes?|moves?|flips?)\b([^.;]+)", re.IGNORECASE)
_ARROW_TO_RE = re.compile(r"(?:->|→)\s*([^.;]+)")
_FULCRUM_IS_RE = re.compile(
    r"\bfulcrum\s*(?:(?:is(?:\s+now)?|becomes?|remains?|stays?)\b|[:=])\s*([^.;]+)",
    re.IGNORECASE,
)
_FULCRUM_BARE_RE = re.compile(r"\b(?:new\s+)?fulcrum\s+([^.;()]+)", re.IGNORECASE)
_TARGET_BECOMES_RE = re.compile(
    r"\b([^.;,:]+?)\s+(?:becomes?|remains?|stays?|is\s+now)\s+(?:the\s+)?fulcrum\b",
    re.IGNORECASE,
)
_REMAINS_TARGET_RE = re.compile(r"\b(?:remains?|stays?)\s+([^.;,()]+)", re.IGNORECASE)
_NO_FULCRUM_RE = re.compile(r"\bno\s+fulcrum\b", re.IGNORECASE)
_HEADING = f"`### {WATERFALL_HEADING}`"


def _where(figure_name: str, script: str = RECOVERY) -> _Where:
    return _Where("CP-3", script, figure_name, _HEADING)


@dataclass(frozen=True)
class _Waterfall:
    """The table as the script reads it."""

    claims: list[dict[str, Any]]  # in row order; a claim named twice is kept, for the script
    stated: dict[str, list[str]]  # claim name -> its row, as written
    costs: list[dict[str, Any]]
    ev: dict[str, float | None]  # case -> enterprise value (None: stated none)
    fulcrum: list[str] | None
    residual: list[str] | None
    unit: str
    cols: dict[str, int]
    halves: dict[str, float]  # `costs`, `claim:<name>`, `ev:<case>`: displayed rounding
    basis: dict[str, list[str] | None]  # the EV multiple, metric and basis rows, as written
    ev_cells: dict[str, str]  # case -> the Enterprise value cell, as written
    skipped: tuple[str, ...]  # rows the check does not read (a total, a subtotal), named
    alt_ev_row: list[str] | None = None


def _is_alt_ev_label(kind: str) -> bool:
    cleaned = re.sub(r"\balt\.", "alt", kind)
    stem = re.sub(r"\s*(?:\([^)]*\)|[—–].*)$", "", cleaned).strip()
    return stem in _ALT_EV_LABELS or any(cleaned.startswith(lbl) for lbl in _ALT_EV_LABELS)


def _kind(line: str) -> tuple[str, str]:
    """(`claim` | `cost` | the row's label, the name after `Claim:` / `Cost:`)."""
    head, colon, rest = _plain(line).partition(":")
    if colon and _label(head) in ("claim", "cost"):
        return _label(head), rest.strip()
    return _label(line), ""


def _is_total(label: str) -> bool:
    """A total or subtotal row: it sums claims already in the table, so reading past it is safe."""
    return re.match(r"(?:(?:sub|grand) ?)?totals?\b|sum\b|aggregate\b", label) is not None


def _states_gap(cell: str) -> bool:
    """A unit cell that states a gap in the module's own wording (`Not supplied: <reason>`,
    `Not calculable: <reason>`), as the T3.3 every-row-states-a-gap check reads it. Twin of
    `_GAP_FORM` in method_scripts_completeness.py (not importable here: the layers forbid it)."""
    text = _plain(cell).casefold()
    return text.startswith(core.GAP_WORDS) or bool(
        re.match(r"(?:not calculable|not assessable|unavailable|not applicable)\s*:", text)
    )


def _unit(rows: list[list[str]], cols: dict[str, int]) -> str:
    """The table's one money unit; a row that states neither currency nor scale (`—`) takes it."""
    stating = [r for r in rows if _plain(r[cols["Currency"]]) not in ("", *core.NOT_APPLICABLE)]
    rows = stating or rows
    pairs = {(currency_of(r[cols["Currency"]]), scale_of(r[cols["Scale"]])) for r in rows}
    if len(pairs) != 1 or None in next(iter(pairs)):
        gaps = {_plain(c) for r in rows for c in (r[cols["Currency"]], r[cols["Scale"]])}
        gaps = {c for c in gaps if _states_gap(c)}
        if gaps:  # a stated gap (the module's own wording) is not a unit that differs
            left = {
                (currency_of(r[cols["Currency"]]), scale_of(r[cols["Scale"]]))
                for r in rows
                if not any(_states_gap(r[cols[c]]) for c in ("Currency", "Scale"))
            }
            if len(left) <= 1 and None not in next(iter(left), ()):
                raise _NotChecked(
                    f"{_HEADING} rows state a gap ({'; '.join(sorted(gaps))}), so recovery is "
                    "not recomputed"
                )
        shown = "; ".join(sorted({f"{r[cols['Currency']]} {r[cols['Scale']]}" for r in rows}))
        raise _NotChecked(
            f"{_HEADING} rows state different or unread currencies or scales: {shown}"
        )
    currency, scale = next(iter(pairs))
    return f"{currency} {scale}"


def _single(rows: dict[str, list[list[str]]], name: str) -> list[str] | None:
    found = rows.get(_label(name), [])
    if len(found) > 1:
        raise _NotChecked(f"{_HEADING} has {len(found)} `{name}` rows")
    return found[0] if found else None


def _read(table: Table, tables: types.ModuleType) -> _Waterfall:
    cols = _columns(table, WATERFALL_COLUMNS, _HEADING)
    if isinstance(cols, str):
        raise _NotChecked(cols)
    claims, costs, money = [], [], []
    halves: dict[str, float] = {"costs": 0.0}
    stated: dict[str, list[str]] = {}
    labelled: dict[str, list[list[str]]] = {}
    skipped: list[str] = []
    for row in table[1]:
        kind, name = _kind(row[cols["Line"]])
        if _is_alt_ev_label(kind):
            kind = _label(ALT_EV)
        if kind == "claim":
            claims.append(
                {"claim_id": name, "class": name, "amount": _value(row[cols["Amount"]], tables)}
            )
            stated[name] = row
            halves[f"claim:{name}"] = _cell_half(row[cols["Amount"]], tables)
        elif kind == "cost":
            costs.append({"label": name, "amount": _value(row[cols["Amount"]], tables)})
            halves["costs"] += _cell_half(row[cols["Amount"]], tables)
        elif kind not in (_label(n) for n in (EV, FULCRUM, RESIDUAL, ALT_EV, *BASIS_ROWS)):
            if any("%" in row[cols[c]] for c in CASES):  # it may be a claim not marked `Claim:`
                raise _NotChecked(
                    f"{_HEADING} has a row the check does not read: `{row[cols['Line']]}`"
                )
            amount = row[cols["Amount"]]
            if not _is_total(kind) and not (blank(amount, tables) or said_none(amount)):
                raise _NotChecked(  # a claim or cost left out would make every recovery wrong
                    f"{_HEADING} has a row with an amount the check does not read: "
                    f"`{row[cols['Line']]}`"
                )
            skipped.append(_plain(row[cols["Line"]]))
            continue
        else:
            labelled.setdefault(kind, []).append(row)
        if kind not in (_label(n) for n in (FULCRUM, MULTIPLE, BASIS, ALT_EV)):
            money.append(row)
    ev_row = _single(labelled, EV)
    if ev_row is None:
        raise _NotChecked(f"{_HEADING} has no `{EV}` row")
    ev = {case: _value(ev_row[cols[case]], tables) for case in CASES}
    halves |= {f"ev:{case}": _cell_half(ev_row[cols[case]], tables) for case in CASES}
    return _Waterfall(
        claims,
        stated,
        costs,
        ev,
        _single(labelled, FULCRUM),
        _single(labelled, RESIDUAL),
        _unit(money, cols),
        cols,
        halves,
        {name: _single(labelled, name) for name in BASIS_ROWS},
        {case: ev_row[cols[case]] for case in CASES},
        tuple(skipped),
        _single(labelled, ALT_EV),
    )


def _recoveries(
    case: str, w: _Waterfall, result: dict[str, Any], tables: types.ModuleType
) -> list[Outcome]:
    out = []
    above = w.halves[f"ev:{case}"] + w.halves["costs"]  # rounding of the value left for a claim
    for row in result["claims"]:
        name = row["claim_id"]
        own = w.halves.get(f"claim:{name}", 0.0)
        where = _where(f"Recovery: {name} ({case})")
        cell = w.stated[name][w.cols[case]]
        if blank(cell, tables):
            out.append(
                where(
                    "not checked", stated=cell, reason=f"no recovery is stated for {name} in {case}"
                )
            )
        elif row["recovery_pct"] is None:
            why = result.get("note") or f"{name}'s claim is 0, so it has no recovery percentage"
            out.append(where("not checked", stated=cell, reason=str(why)))
        else:
            slack = quotient_slack(row["recovered"], above, row["amount"], own)
            claim = _Claim(where, cell, row["recovery_pct"], 0.0, "", RECOVERY_FORMULA)
            out.append(share(replace(claim, slack=slack), tables))
        above += own  # a junior claim's value is what is left after this one
    return out


def _stripped(text: str) -> list[str]:
    """The forms of a name once its note is taken off: a trailing bracket, a dash note, both."""
    unbracketed = re.sub(r"\s*\([^)]*\)\s*$", "", text)
    forms = [text, unbracketed, re.split(r"\s+[-—–]\s+", text, maxsplit=1)[0]]
    forms.append(re.split(r"\s+[-—–]\s+", unbracketed, maxsplit=1)[0])
    forms.append(re.sub(r"\s*\([^)]*\)\s*$", "", forms[2]))
    return list(dict.fromkeys(_label(f) for f in forms))


def _full(cell: str) -> str:
    """A claim's name as written (a leading `Claim:` aside), compared as a label."""
    return _label(re.sub(r"^\s*claim\s*:\s*", "", _plain(cell), flags=re.IGNORECASE))


def _extends(claim: str, form: str) -> bool:
    """The claim, as written, is ``form`` with a note after it (`Senior Notes (2027)`, `Senior
    Notes - 2027`), not a longer name that merely begins with it (`Debt Facility` for `Debt`).
    The dash is read before `_label` turns it into a space."""
    text = re.sub(r"^\s*claim\s*:\s*", "", _plain(claim), flags=re.IGNORECASE)
    head = re.split(r"\s+[-—–]\s+|\s*\(", text, maxsplit=1)[0]
    return _label(head) == form and head != text


def _bracketed(claim: str) -> tuple[str, str] | None:
    """A claim written `Name - note` as (`name (note)` label, its `_full` name): the bracketed
    form a fulcrum cell may use for it (`Senior Notes - 2029` is `Senior Notes (2029)`)."""
    text = re.sub(r"^\s*claim\s*:\s*", "", _plain(claim), flags=re.IGNORECASE)
    parts = re.split(r"\s+[-—–]\s+", text, maxsplit=1)
    return (_label(f"{parts[0]} ({parts[1]})"), _full(claim)) if len(parts) == 2 else None


def _named(cell: str, claims: list[str]) -> str | None:
    """The claim (its `_full` name) or the no-fulcrum word a fulcrum cell names, None when it
    names neither or more than one. The full name is compared first; a trailing note (after a
    dash, or in brackets: `Debt (66.7%)`, `Debt - 66.7% recovery` name `Debt`) is taken off only
    where what is left is not the start of another claim's name (`Senior Notes (2029)` is not
    `Senior Notes`, where `Senior Notes (2027)` is also a claim)."""
    full = {_full(c) for c in claims}
    forms = _stripped(re.sub(r"^\s*claim\s*:\s*", "", _plain(cell), flags=re.IGNORECASE))
    dashed = dict(filter(None, map(_bracketed, claims)))
    for i, form in enumerate(forms):
        if i == 0 and form in dashed and form not in full:  # `Senior Notes (2029)` for `... - 2029`
            return dashed[form]
        if form in full or form in NO_FULCRUM:
            others = [c for c in claims if _full(c) != form and _extends(c, form)]
            if i == 0 or form in NO_FULCRUM or not others:
                return form
    exact = {f for f in forms[1:] if f in full}  # a claim's own name, once the note is off
    if exact:
        return exact.pop() if len(exact) == 1 else None
    noted = {_full(c): _stripped(_plain(c)) for c in claims}  # a claim written with a note
    found = {k for k, v in noted.items() if any(f in v[1:] for f in forms)}
    return found.pop() if len(found) == 1 else None


def _fulcrum(case: str, w: _Waterfall, result: dict[str, Any]) -> Outcome:
    where = _where(f"{FULCRUM} ({case})")
    cell = None if w.fulcrum is None else w.fulcrum[w.cols[case]]
    if cell is None or _plain(cell) in ("", *core.NOT_APPLICABLE):
        return where("not checked", stated=cell, reason=f"{_HEADING} states no fulcrum for {case}")
    if result["status"] != "complete":
        return where("not checked", stated=cell, reason=str(result.get("note")))
    found, name = result["fulcrum_claim_id"], _named(cell, [c["claim_id"] for c in w.claims])
    if name is None:
        why = f"`{cell}` names no claim of the table and none of {', '.join(NO_FULCRUM)}"
        return where("not checked", stated=cell, reason=why)
    agreed = name in NO_FULCRUM if found is None else name == _full(found)
    label = "no fulcrum" if found is None else str(found)
    status: Status = "agreed" if agreed else "disagreed"
    return where(status, stated=cell, recomputed_label=label, reason=FULCRUM_FORMULA)


def _residual(
    case: str, w: _Waterfall, result: dict[str, Any], tables: types.ModuleType
) -> Outcome:
    where = _where(f"{RESIDUAL} ({case})")
    cell = None if w.residual is None else w.residual[w.cols[case]]
    if cell is None or blank(cell, tables):
        return where(
            "not checked", stated=cell, reason=f"{_HEADING} states no {RESIDUAL} for {case}"
        )
    if result["residual_to_equity"] is None:
        return where("not checked", stated=cell, reason=str(result.get("note")))
    claim = _Claim(where, cell, result["residual_to_equity"], AMOUNT_STEP, w.unit, RESIDUAL_FORMULA)
    claims = sum(h for k, h in w.halves.items() if k.startswith("claim:"))
    slack = w.halves[f"ev:{case}"] + w.halves["costs"] + claims  # a difference of all of them
    return _judged(replace(claim, slack=slack), tables)


def _ev_case(case: str, w: _Waterfall) -> cp3_ev.Case:
    def cell(name: str) -> str | None:
        row = w.basis.get(name)
        return None if row is None else row[w.cols[case]]

    return cp3_ev.Case(case, w.ev_cells[case], cell(MULTIPLE), cell(METRIC), cell(BASIS), w.unit)


def _case(case: str, w: _Waterfall, loaded: Loaded, upstream: Upstream) -> list[Outcome]:
    result = None
    if w.ev[case] is None:
        reason = f"{_HEADING} states no {EV} for {case} (missing, not zero)"
    else:
        result = loaded.script.waterfall(w.ev[case], w.claims, w.costs)
        reason = str(result.get("note"))  # a cost without an amount stops the whole case
    values = cp3_ev.outcomes(_ev_case(case, w), loaded, upstream)
    if result is None or "claims" not in result:
        names = [f"Recovery: {c['claim_id']} ({case})" for c in w.claims]
        names += [f"{FULCRUM} ({case})", f"{RESIDUAL} ({case})"]
        return [*values, *(_where(n)("not checked", reason=reason) for n in names)]
    return [
        *values,
        *_recoveries(case, w, result, loaded.tables),
        _fulcrum(case, w, result),
        _residual(case, w, result, loaded.tables),
    ]


MISSING_TABLE = (
    f"Write `### {WATERFALL_HEADING}` in `## Findings` as your instructions describe. Where no "
    f"enterprise value can be supported, write the table with each `{EV}` cell as `Not supplied: "
    "<reason>`; that is recorded, not refused."
)


_TITLE = re.compile(r"^\s*(?:#{1,6}\s+(?P<heading>.*?)\s*#*|\*\*(?P<bold>.+?)\*\*\s*:?)\s*$")


def _is_title(label: str) -> bool:
    """The label is the section's name: `Recovery waterfall` once a number in front, a colon, a
    bracketed note or a dash note is off it (not `Recovery waterfall limitations`)."""
    label = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", label)
    label = re.sub(r"\s*\([^)]*\)\s*$", "", label)
    return re.split(r"\s+[-—–]\s+", label.strip(" :"), maxsplit=1)[0].strip(" :") == (
        WATERFALL_HEADING.casefold()
    )


def _has_columns(table: Table | str | None) -> bool:
    wanted = {_label(c) for c in WATERFALL_COLUMNS}
    return isinstance(table, tuple) and wanted <= {_label(c) for c in table[0]}


def find_table(text: str) -> Table | str | None:
    """The waterfall table: under a heading (any level) or a bold line whose words include
    "recovery waterfall" (numbering and a trailing note aside), else the one table with its
    columns. Of several such lines, the ones that are the section's title, then the ones followed
    by the waterfall's columns, are the title. None when there is none; why, when there are two or
    it is unread."""
    lines = core._unfenced(text)
    titles: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        found = _TITLE.match(line)
        label = _label((found["heading"] or found["bold"] or "") if found else "")
        if "recovery waterfall" in label:
            titles.append((i, label))
    if len(titles) > 1:
        titles = [t for t in titles if _is_title(t[1])] or titles
    if len(titles) > 1:
        titles = [
            t for t in titles if _has_columns(core._table_after(lines, t[0], _HEADING))
        ] or titles
    if len(titles) > 1:
        return f"the handoff has {len(titles)} recovery waterfall headings"
    if titles:
        return core._table_after(lines, titles[0][0], _HEADING)
    wanted = {_label(c) for c in WATERFALL_COLUMNS}
    headers = [
        i
        for i, line in enumerate(lines)
        if line.lstrip().startswith("|") and wanted <= {_label(c) for c in core._cells(line)}
    ]
    if len(headers) > 1:
        return f"the handoff has {len(headers)} tables with the waterfall's columns"
    return core._table_after(lines, headers[0] - 1, _HEADING) if headers else None


def _inline_sensitivity_body(first: str, rest: list[str]) -> str:
    body = [first.strip()]
    for nxt in rest:
        stripped = nxt.strip()
        if not stripped or re.match(r"^(?:#{1,6}\s|[-*•]\s|\*\*|---)", stripped):
            break
        body.append(stripped)
    return " ".join(body)


def _heading_sensitivity_body(rest: list[str]) -> str | None:
    body: list[str] = []
    for nxt in rest:
        stripped = nxt.strip()
        if re.match(r"^(?:#{1,6}\s|<!--|---)", stripped):
            break
        if body and re.match(r"^\*\*[^*]+\*\*\s*:?\s*$", stripped):
            break
        if stripped:
            body.append(stripped)
    return " ".join(body) if body else None


def _is_alt_ev_heading_label(raw: str) -> bool:
    text = raw.strip().strip("*`").strip(" :")
    text = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", text)
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text)
    text = re.split(r"\s+[-—–]\s+", text, maxsplit=1)[0].strip(" :")
    cleaned = re.sub(r"\balt\.", "alt", _label(text))
    return cleaned in _ALT_EV_LABELS


def _slice_findings(lines: list[str]) -> list[str]:
    """Return lines strictly inside `## Findings` when present; always exclude non-Findings `##`."""
    start = next(
        (
            i
            for i, ln in enumerate(lines)
            if re.match(
                r"^\s*##\s+(?:\d+[.)]\s*)?(?:\*\*|`)?\s*findings\b", ln.strip(), re.IGNORECASE
            )
        ),
        None,
    )
    if start is not None:
        out: list[str] = []
        for ln in lines[start + 1 :]:
            if re.match(r"^\s*#{1,2}(?!#)\s+", ln):
                break
            out.append(ln)
        return out
    out, in_excluded = [], False
    for ln in lines:
        if re.match(r"^\s*#{1,2}(?!#)\s+", ln):
            in_excluded = bool(
                re.search(r"\b(?:gaps|limitations|sources|contrary)\b", ln, re.IGNORECASE)
            )
            continue
        if not in_excluded:
            out.append(ln)
    return out


def _match_alt_ev_line(line: str) -> tuple[str, str] | None:
    if hm := re.match(r"^\s*#{1,6}\s+(?P<h>.+?)\s*#*\s*$", line):
        return ("heading", "") if _is_alt_ev_heading_label(hm["h"]) else None
    im = _ALT_EV_INLINE_LINE.match(line)
    if im is None:
        return None
    raw_lbl = im["b"] or im["c"] or im["p"] or ""
    if not _is_alt_ev_heading_label(raw_lbl):
        return None
    body = im["body"].strip()
    if body:
        return "inline", body
    if im["b"] or im["c"] or im["sep"] == ":":
        return "heading", ""
    return None


def _prose_sensitivity(text: str) -> str | None:
    """Explicit `Alternative EV sensitivity` line, paragraph or section in `## Findings`."""
    lines = _slice_findings(core._unfenced(text))
    for i, line in enumerate(lines):
        matched = _match_alt_ev_line(line)
        if matched is None:
            continue
        kind, body = matched
        if kind == "inline":
            return _inline_sensitivity_body(body, lines[i + 1 :])
        if heading_body := _heading_sensitivity_body(lines[i + 1 :]):
            return heading_body
    return None


def _sensitivity_statement(text: str, w: _Waterfall, tables: types.ModuleType) -> str | None:
    if w.alt_ev_row is not None:
        cells = [
            _plain(w.alt_ev_row[w.cols[col]])
            for col in ("Amount", *CASES)
            if not blank(w.alt_ev_row[w.cols[col]], tables)
            and _plain(w.alt_ev_row[w.cols[col]]) not in ("", *core.NOT_APPLICABLE)
        ]
        if cells:
            return "; ".join(cells)
    return _prose_sensitivity(text)


def _balanced_parens(text: str) -> list[str]:
    """Top-level balanced parenthetical contents inside `text` (preserving nested parens)."""
    out: list[str] = []
    depth = start = 0
    for i, ch in enumerate(text):
        if ch == "(":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
            if depth == 0:
                out.append(text[start:i])
    return out


def _paren_after(prefix_pat: str, text: str) -> list[str]:
    """Balanced `( ... )` contents immediately following `prefix_pat`."""
    out: list[str] = []
    for m in re.finditer(rf"{prefix_pat}\s*\(", text, re.IGNORECASE):
        depth, start = 1, m.end()
        for i in range(start, len(text)):
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    out.append(text[start:i])
                    break
    return out


def _trim_target_candidates(phrase: str) -> list[str]:
    """Full phrase first, then progressive trims before `->`, `from`, commas, semicolons, dashes."""
    text = phrase.strip()
    while text.endswith(")") and text.count(")") > text.count("("):
        text = text[:-1].rstrip()
    seeds = [text]
    for sep_re in (r"\s*(?:->|→)\s*", r"\s+\bfrom\b\s+"):
        seeds.append(re.split(sep_re, text, maxsplit=1, flags=re.IGNORECASE)[0].strip())
    cands: list[str] = []
    for seed in dict.fromkeys(s for s in seeds if s):
        cands.append(seed)
        cur = seed
        while re.search(r"[,;]|\s+[—–]\s+", cur):
            parts = list(re.finditer(r"[,;]|\s+[—–]\s+", cur))
            cur = cur[: parts[-1].start()].strip()
            if cur:
                cands.append(cur)
                no_from = re.split(r"\s+\bfrom\b\s+", cur, maxsplit=1, flags=re.IGNORECASE)[
                    0
                ].strip()
                if no_from:
                    cands.append(no_from)
            else:
                break
    return list(dict.fromkeys(cands))


def _resolve_target(phrase: str, claim_ids: list[str]) -> str | None:
    for cand in _trim_target_candidates(phrase):
        if (resolved := _named(cand, claim_ids)) is not None:
            return resolved
    if _NO_FULCRUM_RE.search(phrase):
        return "no fulcrum"
    for paren in _balanced_parens(phrase):
        if (inner := _named(paren, claim_ids)) is not None:
            return inner
    return None


def _mask_claims(stmt: str, claim_ids: list[str]) -> str:
    """Replace occurrences of known claim names (longest first) so cue words inside claim names
    like `Notes (Unchanged Terms)` never trigger cue regexes."""
    masked = stmt
    for claim in sorted({_plain(c) for c in claim_ids if _plain(c)}, key=len, reverse=True):
        prefix = r"(?<!\w)" if claim[0].isalnum() else ""
        suffix = r"(?!\w)" if claim[-1].isalnum() else ""
        masked = re.sub(
            f"{prefix}{re.escape(claim)}{suffix}", " __CLAIM__ ", masked, flags=re.IGNORECASE
        )
    return masked


def _strip_from_claim(tail: str, claim_ids: list[str]) -> str:
    """Strip `from <known claim>` before `to` so `'to'` inside a claim name is skipped."""
    for claim in sorted({_plain(c) for c in claim_ids if _plain(c)}, key=len, reverse=True):
        tail = re.sub(
            rf"\bfrom\s+{re.escape(claim)}(?=\s+\bto\b)",
            "from __CLAIM__",
            tail,
            flags=re.IGNORECASE,
        )
    return tail


def _paren_depth_at(text: str, pos: int) -> int:
    depth = 0
    for ch in text[:pos]:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
    return depth


def _shift_to_target(stmt: str, claim_ids: list[str]) -> str | None:
    for clause in _SHIFT_CLAUSE_RE.finditer(stmt):
        tail = _strip_from_claim(clause[1], claim_ids)
        hits = list(re.finditer(r"\bto\s+", tail, re.IGNORECASE))
        ordered = [m for m in hits if _paren_depth_at(tail, m.start()) == 0]
        ordered += [m for m in hits if m not in ordered]
        for hit in ordered:
            if (cand := _resolve_target(tail[hit.end() :], claim_ids)) is not None:
                return cand
    return None


def _pattern_target(stmt: str, claim_ids: list[str]) -> str | None:
    if (shifted := _shift_to_target(stmt, claim_ids)) is not None:
        return shifted
    clean_stmt = _NEG_UNCHANGED_RE.sub(" ", stmt)
    for pat in (_ARROW_TO_RE, _FULCRUM_IS_RE, _TARGET_BECOMES_RE, _REMAINS_TARGET_RE):
        for match in pat.finditer(clean_stmt):
            if (cand := _resolve_target(match[1], claim_ids)) is not None:
                return cand
    for match in _FULCRUM_BARE_RE.finditer(stmt):
        for cand_str in _trim_target_candidates(match[1]):
            if (cand := _named(cand_str, claim_ids)) is not None:
                return cand
    for inner in (*_paren_after(r"\bunchanged", stmt), *_paren_after(r"\bfulcrum", stmt)):
        if (cand := _resolve_target(inner, claim_ids)) is not None:
            return cand
    return None


def _parse_sensitivity_claim(stmt: str, claim_ids: list[str]) -> tuple[bool, bool, str | None]:
    stmt = _NEGATED_DESTINATION.sub(" ", stmt)
    masked = _mask_claims(stmt, claim_ids)
    for_unchanged = _NEG_UNCHANGED_RE.sub(" ", masked)
    for_shift = _NEG_SHIFT_RE.sub(" ", masked)
    unchanged = bool(_UNCHANGED_CUES.search(for_unchanged) or _NEG_SHIFT_RE.search(masked))
    shift = bool(_SHIFT_CUES.search(for_shift))
    target = _pattern_target(stmt, claim_ids)
    if target is None and _NO_FULCRUM_RE.search(masked):
        target = "no fulcrum"
    if target is None and not (unchanged or shift):
        target = _resolve_target(stmt, claim_ids)
    return unchanged, shift, target


def _matches_fulcrum(target: str, fulcra: set[str | None]) -> bool:
    return any((target in NO_FULCRUM if f is None else target == _full(f)) for f in fulcra)


def _run_alt_waterfalls(
    dual: cp3_ev.DualEvInfo, w: _Waterfall, loaded: Loaded
) -> tuple[list[dict[str, Any]], str]:
    assert dual.alt_ev is not None
    pts = [dual.alt_ev, max(0.0, dual.alt_ev - dual.alt_slack), dual.alt_ev + dual.alt_slack]
    try:
        results = [loaded.script.waterfall(ev, w.claims, w.costs) for ev in dict.fromkeys(pts)]
    except ValueError as err:
        return [], f"alternative EV is not valid for waterfall: {err}"
    if results[0].get("status") != "complete":
        return [], str(results[0].get("note"))
    return results, ""


def _evaluate_sensitivity(
    stmt: str,
    w: _Waterfall,
    primary_result: dict[str, Any] | None,
    dual: cp3_ev.DualEvInfo,
    loaded: Loaded,
) -> Outcome:
    where = _where(ALT_EV)
    if primary_result is None or primary_result.get("status") != "complete":
        why = str((primary_result or {}).get("note") or "primary Base waterfall is not complete")
        return where("not checked", stated=stmt, reason=why)
    claim_ids = [c["claim_id"] for c in w.claims]
    unchanged, shift, target = _parse_sensitivity_claim(stmt, claim_ids)
    if not (unchanged or shift or target is not None):
        why = (
            f"{ALT_EV} (`{stmt}`) does not state whether the {dual.alt_pool} alternative EV leaves "
            "the fulcrum unchanged or shifts it to a named claim (or `None`)"
        )
        return where("missing", stated=stmt, reason=why)
    if dual.alt_ev is None:
        return where("not checked", stated=stmt, reason=dual.reason)
    alt_results, err = _run_alt_waterfalls(dual, w, loaded)
    if err:
        return where("not checked", stated=stmt, reason=err)
    primary_fulcrum = primary_result["fulcrum_claim_id"]
    alt_fulcrum = alt_results[0]["fulcrum_claim_id"]
    alt_fulcra = {r["fulcrum_claim_id"] for r in alt_results if r.get("status") == "complete"}
    pri_label = "no fulcrum" if primary_fulcrum is None else str(primary_fulcrum)
    alt_label = "no fulcrum" if alt_fulcrum is None else str(alt_fulcrum)
    if unchanged and not shift:
        ok = primary_fulcrum in alt_fulcra and (
            target is None or _matches_fulcrum(target, {primary_fulcrum})
        )
    elif target is not None:
        eligible = alt_fulcra - {primary_fulcrum} if shift else alt_fulcra
        ok = not unchanged and _matches_fulcrum(target, eligible)
    elif primary_fulcrum not in alt_fulcra:
        why = (
            f"{ALT_EV} says the fulcrum shifts under {dual.alt_pool} EV {dual.alt_ev:g}, "
            "but must name the new fulcrum (`no fulcrum` or the claim name)"
        )
        return where("missing", stated=stmt, reason=why)
    else:
        ok = False
    reason = (
        f"Primary ({dual.anchored_pool}) Base fulcrum is `{pri_label}`; at CP-1C T4.10's "
        f"{dual.alt_pool} alternative EV ({dual.alt_ev:g} {w.unit}), recovery_waterfall.py "
        f"recomputes `{alt_label}`"
    )
    return where(
        "agreed" if ok else "disagreed",
        stated=stmt,
        recomputed_label=alt_label,
        reason=reason,
    )


def _quoted_ev_factor(match: re.Match[str], waterfall_unit: str) -> float:
    """Resolve every stated currency and scale before converting the quote to waterfall units."""
    labels = (match["prefix"] or "") + " " + match["suffix"]
    markers = re.findall(_QUOTE_UNIT, labels)
    codes = {currency_of(m.upper()) for m in markers if re.fullmatch(_QUOTE_CURRENCY, m)}
    scales = {scale_of(m) for m in markers if re.fullmatch(_QUOTE_SCALE, m)}
    if None in codes or len(codes) > 1 or len(scales) > 1:
        raise _NotChecked(f"`{match['amount']}` does not identify one currency and scale")
    # Present the checked markers in the spelling the existing unit converter reads.
    normalized = " ".join(marker for marker in (*codes, *scales) if marker)
    return cp3_ev._scale_factor(("", waterfall_unit), (match["number"], normalized))


def _stated_alternative_amount(
    stmt: str, dual: cp3_ev.DualEvInfo, unit: str, tables: types.ModuleType
) -> list[Outcome]:
    """Check a single explicit EV quote in the sensitivity note in the waterfall's money unit."""
    quotes = list(_EV_AMOUNT.finditer(stmt))
    where = _where("Alternative EV amount")
    if not quotes:
        return []
    if len(quotes) > 1:
        reason = "multiple EV quotes in the sensitivity note cannot be assigned to one case"
        return [where("not checked", stated=stmt, reason=reason)]
    match = quotes[0]
    if re.search(r"\b(?:primary|anchored|base)\s*$", stmt[: match.start()], re.IGNORECASE):
        return []
    quote = match["amount"].strip()
    if dual.alt_ev is None:
        return [where("not checked", stated=quote, reason=dual.reason)]
    try:
        factor = _quoted_ev_factor(match, unit)
        amount = core.figure(match["number"], tables)
        if isinstance(amount, str):
            raise _NotChecked(amount)
    except _NotChecked as err:
        return [where("not checked", stated=quote, reason=str(err))]
    ok, tolerance = core.compare(
        amount, dual.alt_ev / factor, AMOUNT_STEP / factor, dual.alt_slack / factor
    )
    return [
        where(
            "agreed" if ok else "disagreed",
            stated=quote,
            recomputed=dual.alt_ev,
            tolerance=tolerance * factor,
            unit=unit,
            reason=f"{dual.alt_pool} alternative enterprise value in the Base waterfall's unit",
        )
    ]


def _alt_ev_sensitivity(
    text: str, w: _Waterfall, loaded: Loaded, upstream: Upstream
) -> list[Outcome]:
    if "CP-1C" not in upstream or w.ev["Base"] is None:
        return []
    basis_row = w.basis.get(BASIS)
    metric_row = w.basis.get(METRIC)
    base_basis = None if basis_row is None else basis_row[w.cols["Base"]]
    base_metric = None if metric_row is None else metric_row[w.cols["Base"]]
    dual = cp3_ev.dual_ev_alternative(
        upstream["CP-1C"], base_basis, base_metric, w.unit, loaded.tables
    )
    if not dual.has_both:
        return []
    stmt = _sensitivity_statement(text, w, loaded.tables)
    if stmt is None:
        why = (
            f"CP-1C T4.10 supplies both Public Trading (T4.8) and Precedent M&A (T4.9) EVs, so "
            f"{_HEADING} must include an `{ALT_EV}` row or note stating whether the "
            f"{dual.alt_pool} alternative EV changes the fulcrum security"
        )
        return [_where(ALT_EV)("missing", reason=why)]
    primary_result = loaded.script.waterfall(w.ev["Base"], w.claims, w.costs)
    return [
        _evaluate_sensitivity(stmt, w, primary_result, dual, loaded),
        *_stated_alternative_amount(stmt, dual, w.unit, loaded.tables),
    ]


def check(text: str, loaded: Loaded, upstream: Upstream) -> list[Outcome]:
    """Each case's enterprise value (its basis, its arithmetic and its copy from CP-1C's T4.10),
    then recovery by claim, the fulcrum and the residual to equity, recomputed by the scripts from
    the table's own rows, plus Alternative EV sensitivity when CP-1C T4.10 provides both T4.8 and
    T4.9 EVs. An absent table is sent back unless CP-3 stopped at its gate."""
    table = find_table(text)
    if table is None:
        if core.blocked(text):
            return [_where(WATERFALL_HEADING)("not checked", reason="CP-3 stopped at its gate")]
        return [_where(WATERFALL_HEADING)("missing", reason=MISSING_TABLE)]
    try:
        if isinstance(table, str):
            raise _NotChecked(table)
        waterfall = _read(table, loaded.tables)
        skipped = [
            _where(f"Row: {name}")("not checked", reason="a row the check does not read")
            for name in waterfall.skipped
        ]
        return [
            *skipped,
            *(o for case in CASES for o in _case(case, waterfall, loaded, upstream)),
            *_alt_ev_sensitivity(text, waterfall, loaded, upstream),
        ]
    except _NotChecked as why:
        return [_where(WATERFALL_HEADING)("not checked", reason=str(why))]
    except ValueError as error:  # the script refuses: a claim named twice, a negative amount
        cause = f"the script refused the table: {error}"
        return [_where(WATERFALL_HEADING)("not checked", reason=cause)]


CP3_NOTE = (
    "Python checks your recovery waterfall after you answer, with the method's own "
    "`recovery_waterfall.py` and CP-1C's `peer_statistics.py` (you cannot run them). Write it in "
    f"`## Findings` as `### {WATERFALL_HEADING}` with the columns "
    f"`{' | '.join(WATERFALL_COLUMNS)}`: an `{EV}` row; `{MULTIPLE}`, `{METRIC}` (the EBITDA or "
    f"revenue it multiplies) and `{BASIS}` (that metric and its period, the multiple's basis and "
    "where each came from) rows; a `Cost: <label>` row per cost; a `Claim: <instrument>` row per "
    "claim, senior first, its claim in Amount and its recovery % in each case (claims that rank "
    "equally share one row naming them all); `Fulcrum` (the claim, or None); `Residual to "
    "equity`. Where you were sent CP-1C's T4.10, the cases are its Low, Median and High implied "
    "EV, each basis beginning `CP-1C T4.10 EV/EBITDA` (or its method); "
    "otherwise state your own cases with their basis from the evidence you were given. "
    "When CP-1C T4.10 reports both Public Trading (`T4.8`) and Precedent M&A (`T4.9`) EVs, "
    "anchor to `T4.8` (falling back to `T4.9` when no public peers exist), name `T4.8` or "
    "`T4.9` in `EV basis`, and add an `Alternative EV sensitivity` row or note stating the "
    "alternative EV and whether it shifts the fulcrum. Where no "
    f"enterprise value can be supported, write each `{EV}` cell `Not supplied: <reason>`: that is "
    "recorded, not refused. An implied EV from peer multiples is indicative, not a valuation: "
    "say in your limitations that the recoveries carry that limitation. A cell that does not "
    "apply is `—`. A figure that disagrees is sent back for repair, and so is a missing table.\n\n"
)
# Owner, 2026-11-15: "1. yes 2. yes 3. yes" (ruling 2026-11-15-method-script-checks.md).
core.register("CP-3", RECOVERY, check, CP3_NOTE)
