"""D997: CP-2H, CP-3D and CP-6 are told that an unconfirmed quote counts as not supplied, and
obeying that is never refused by the launcher's own checks. Synthetic names and figures only."""

import hashlib
import re
from collections.abc import Callable

import pytest

from deploy_workflow.context import CONTEXT_SOURCE_ID
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch_tables import (
    UNCONFIRMED_QUOTE_MODULES,
    UNCONFIRMED_QUOTE_RULE,
)
from proof.launcher import canned_handoff
from tests.test_cpos_launch import all_instructions

GAP = "Not supplied: quote identity unconfirmed"
PIN = "Unconfirmed quote contract R08 v1."
CHART = "Chart data: yield against maturity"
# The one issue every unchanged canned handoff already carries: the proof handoffs list no sources.
SOURCES_ISSUE = "List each issuer source relied on with its exact name and sha256."
LOAN = "Synthetic term loan"
LOAN_FIGURES = "Bid 99.25 points; YTM 6.08%; 3Y DM 260 bp"
LOAN_REASON = "The quoted currency and margin agree with no instrument in the filed debt."
RATING_REASON = (
    "The rating is relayed only on a dealer's quote line for the loan, not in an agency "
    "publication or a filing, and that quote is not confirmed as a filed instrument."
)


@pytest.fixture(scope="module")
def widest(tmp_path_factory):
    folder = tmp_path_factory.mktemp("quotes")
    return (*all_instructions(folder, "deep_credit_assessment"), folder / "context.json")


def test_only_cp_2h_cp_3d_and_cp_6_are_told_once(widest):
    _, texts, _ = widest
    assert set(texts) >= UNCONFIRMED_QUOTE_MODULES
    told = {m for m, t in texts.items() if PIN in t}
    assert told == {"CP-2H", "CP-3D", "CP-6"}
    for module in told:
        assert texts[module].count(UNCONFIRMED_QUOTE_RULE) == 1


def test_the_rule_names_what_went_wrong():
    flat = " ".join(UNCONFIRMED_QUOTE_RULE.split())
    assert "identify exactly one of the issuer's own instruments" in flat
    assert (
        "A name alone, bare terms such as maturity, or terms that fit more than one "
        "instrument do not confirm it." in flat
    )
    assert (
        "Where Security selection is supplied and confirms or rejects the quote, its "
        "finding decides." in flat
    )
    assert "Treat an unconfirmed quote as not supplied for the issuer" in flat
    assert "supports no figure, rating, comparison, label or conclusion" in flat
    assert "in any sentence, table, chart or calculation" in flat
    assert "calling it indicative does not change that" in flat
    assert "Keep it out of the method's registers, Chart data and Coverage data." in flat
    assert (
        "List unconfirmed quotes once, in an appendix table after the last register, under a "
        "heading `Unconfirmed quotes` of the same level as the registers' headings" in flat
    )
    assert (
        "Confirmed quotes stay, and so do the peers', indices' and benchmarks' own quotes, "
        "audited fair values, contractual terms, and ratings sourced directly from an agency "
        "publication or a filing" in flat
    )
    assert (
        "(a rating printed only with an unconfirmed quote in another source does not count)."
        in flat
    )
    assert "—" not in flat
    assert not re.search(r"\bCP-\w+", flat)
    assert UNCONFIRMED_QUOTE_RULE.endswith("\n\n")


# ---- editing a handoff the way the rule asks -------------------------------------------------

Row = dict[str, str]


def _cells(line: str) -> list[str]:
    return line.strip().removeprefix("|").removesuffix("|").strip().split(" | ")


def _edit(text: str, heading: str, edit: Callable[[Row], Row | None]) -> tuple[str, int]:
    """Apply `edit` to each row of the table under the heading (None removes the row); count the
    rows it changed, so a case proves it reached its cells."""
    lines = text.splitlines()
    start = next(
        i for i, line in enumerate(lines) if line == heading or line.startswith(f"{heading} ")
    )
    header = _cells(lines[start + 2])
    out, touched, i = lines[: start + 4], 0, start + 4
    while i < len(lines) and lines[i].startswith("|"):
        row = dict(zip(header, _cells(lines[i]), strict=True))
        new = edit(dict(row))
        touched += new != row
        if new is not None:
            out.append("| " + " | ".join(new[h] for h in header) + " |")
        i += 1
    return "\n".join([*out, *lines[i:]]) + "\n", touched


def _register(text: str, register: str, edit: Callable[[Row], Row | None]) -> tuple[str, int]:
    return _edit(text, f"#### {register}", edit)


def _gap(row: Row, columns: tuple[str, ...]) -> Row:
    return {k: (GAP if k in columns else v) for k, v in row.items()}


def _add_table(text: str, rows: tuple[tuple[str, str, str], ...], level: str = "####") -> str:
    table = "\n".join(
        [
            f"{level} Unconfirmed quotes",
            "",
            "| Quote | Written figures | Why unconfirmed |",
            "| --- | --- | --- |",
            *(f"| {a} | {b} | {c} |" for a, b, c in rows),
            "",
            "",
        ]
    )
    head, sep, tail = text.partition("## Calculations")
    assert sep, "no Calculations section to add the table before"
    return head + table + sep + tail


def _replace_block(text: str, old_start: str, new_block: str) -> str:
    """Replace the `Lead:` block that opens with `old_start` (up to the next blank line)."""
    start = text.index(old_start)
    end = text.index("\n\n", start)
    return text[:start] + new_block + text[end:]


def _answer(widest, module: str, build: Callable[[str], str]):
    prepared, texts, context = widest
    sources = {CONTEXT_SOURCE_ID: hashlib.sha256(context.read_bytes()).hexdigest()}
    case = f"{prepared.plan.run.issuer_name} as of {prepared.plan.run.as_of}."
    original = canned_handoff({"module_id": module, "sources": sources, "handoffs": {}}, case)
    changed = build(original)
    assert changed != original
    task = HandoffTask(
        run=prepared.plan.run,
        module_id=module,
        instructions=texts[module].encode(),
        sources={CONTEXT_SOURCE_ID: context.read_bytes()},
        handoffs={},
        attempt=1,
        feedback=(),
    )
    check = cpos_launch.checker(prepared.layout)
    return list(check(task, original.encode())), list(check(task, changed.encode()))


def _accepted(widest, module: str, build: Callable[[str], str], expected: list[str]):
    before, after = _answer(widest, module, build)
    assert before == expected, "the unchanged answer carries issues the case did not list"
    assert set(after) - set(before) == set()
    assert not any("report adapter refused" in issue for issue in before)


def _cp3d_one_unconfirmed(text: str) -> str:
    reached = {}
    text, reached["chart"] = _edit(
        text, f"### {CHART}", lambda r: None if r["Instrument"] == LOAN else r
    )
    for register in ("T3E.1", "T3E.2"):
        text, reached[register] = _register(
            text, register, lambda r: None if r["security_id"] == LOAN else r
        )
    assert all(n > 0 for n in reached.values()), reached
    text = _replace_block(
        text,
        "Lead: The loan bid has a separate quotation basis",
        "Lead: The loan quote is not confirmed as a filed instrument\n"
        "It supports no market view of the issuer and is listed once in the appendix.\n"
        "Basis: northbridge-filing.txt, lines 4 and 6",
    )
    return _add_table(text, ((LOAN, LOAN_FIGURES, LOAN_REASON),))


def test_cp_3d_one_unconfirmed_quote_is_left_out_everywhere_and_listed_once(widest):
    _accepted(widest, "CP-3D", _cp3d_one_unconfirmed, [SOURCES_ISSUE])


NO_ROW = (
    "| Not supplied: no confirmed issuer quote | Not supplied: no confirmed quote "
    "| Not supplied: no confirmed quote | Not supplied: no confirmed quote "
    "| Not supplied: no confirmed quote | Not supplied: no confirmed quote | % "
    "| Every issuer quote is unconfirmed, so no point is drawn. |"
)


def _cp3d_all_unconfirmed(text: str) -> str:
    reached = {}
    lines = text.splitlines()
    head = next(i for i, line in enumerate(lines) if line == f"### {CHART}")
    end = head + 4
    while lines[end].startswith("|"):
        end += 1
    reached["chart"] = end - (head + 4)
    text = "\n".join([*lines[: head + 4], NO_ROW, *lines[end:]]) + "\n"
    text, reached["T3E.1"] = _register(
        text, "T3E.1", lambda r: _gap(r, ("timestamp", "quote_type", "freshness"))
    )
    text, reached["T3E.2"] = _register(
        text,
        "T3E.2",
        lambda r: _gap(
            r,
            (
                "bid/mid/ask or evaluated price",
                "yield",
                "spread/OAS/DM",
                "duration",
                "benchmark",
                "observation ID",
            ),
        ),
    )
    text, reached["T3E.3"] = _register(
        text, "T3E.3", lambda r: _gap(r, ("spread/yield", "curve residual"))
    )
    text, reached["T3E.4"] = _register(
        text, "T3E.4", lambda r: _gap(r, ("spread/yield/price", "difference"))
    )
    text, reached["T3E.5"] = _register(
        text, "T3E.5", lambda r: _gap(r, ("implied default/loss/break-even", "limitation"))
    )
    text, reached["T3E.7"] = _register(text, "T3E.7", lambda r: _gap(r, ("market implication",)))
    assert all(n > 0 for n in reached.values()), reached
    for start, block in (
        (
            "Lead: The synthetic notes show different yields",
            (
                "Lead: No issuer quote is confirmed, so no market view is given\n"
                "Every issuer quote is unconfirmed and supports no figure or comparison.\n"
                "Basis: northbridge-filing.txt, lines 2–5"
            ),
        ),
        (
            "Lead: The loan bid has a separate quotation basis",
            (
                "Lead: The issuer quotes are listed once in the appendix\n"
                "They are unconfirmed and are not used in any finding.\n"
                "Basis: northbridge-filing.txt, lines 4 and 6"
            ),
        ),
        (
            "Lead: Comparable spread and duration could clarify the risk premium",
            (
                "Lead: A confirmed issuer quote would change the view\n"
                "A quote that agrees with one filed instrument would allow a comparison.\n"
                "Basis: northbridge-filing.txt, lines 2–6"
            ),
        ),
    ):
        text = _replace_block(text, start, block)
    text, reached["fundamentals"] = _edit(
        text,
        "### Market against fundamentals",
        lambda r: _gap(r, ("Market implication",)),
    )
    assert reached["fundamentals"] > 0
    return _add_table(
        text,
        (
            ("Synthetic secured notes", "Last 93.80 points; YTM 7.0100%", LOAN_REASON),
            ("Synthetic unsecured notes", "Last 88.12 points; YTM 8.9000%", LOAN_REASON),
            (LOAN, LOAN_FIGURES, LOAN_REASON),
        ),
    )


def test_cp_3d_all_issuer_quotes_unconfirmed_keeps_the_filed_instruments(widest):
    _accepted(widest, "CP-3D", _cp3d_all_unconfirmed, [SOURCES_ISSUE])


def _cp2h(text: str) -> str:
    loan = "Term Loan B"
    reached = {}
    text, reached["T2R.1"] = _edit(
        text,
        "### T2R.1 - Rating register",
        lambda r: None if r["Issuer/instrument"] == loan else r,
    )
    text, reached["Coverage data"] = _edit(
        text, "### Coverage data", lambda r: None if loan in r["Field"] else r
    )
    assert all(n > 0 for n in reached.values()), reached
    return _add_table(text, (("Term Loan B rating", "B1", RATING_REASON),), "###")


def test_cp_2h_instrument_rating_from_an_unconfirmed_quote_is_left_out_and_listed(widest):
    _accepted(widest, "CP-2H", _cp2h, [SOURCES_ISSUE])


def test_cp_6_accepts_the_added_table_at_its_registers_level(widest):
    # CP-6 writes its registers as `###`, so its added table is `###` too.
    _accepted(
        widest,
        "CP-6",
        lambda t: _add_table(t, (("Synthetic term loan", LOAN_FIGURES, LOAN_REASON),), "###"),
        [SOURCES_ISSUE],
    )


def test_control_cp_6_refuses_the_added_table_one_level_below_its_registers(widest):
    # Why the level matters: the completeness check reads a register until the next heading of
    # its own level or above, so a `####` table after CP-6's last `###` register (T6A.6, all gap
    # rows, not judged) is read as part of it; its columns are then judged and found missing.
    before, after = _answer(
        widest,
        "CP-6",
        lambda t: _add_table(t, (("Synthetic term loan", LOAN_FIGURES, LOAN_REASON),), "####"),
    )
    assert before == [SOURCES_ISSUE]
    (new,) = set(after) - set(before)
    assert new.startswith("T6A.6 lacks the method's columns")


def test_control_the_added_table_with_the_figures_left_in_the_chart_is_accepted(widest):
    # No check enforces the rule: the launcher accepts the table whether or not the quote's
    # figures were kept out of the chart. The rule is the instruction; the model must follow it.
    _accepted(
        widest,
        "CP-3D",
        lambda t: _add_table(t, ((LOAN, LOAN_FIGURES, LOAN_REASON),)),
        [SOURCES_ISSUE],
    )
