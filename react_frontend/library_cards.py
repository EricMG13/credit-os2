"""The selected credit-view paragraph and its identity for a compact library card."""

from __future__ import annotations

import functools
import logging
import re
import sqlite3
from collections.abc import Iterator, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from deploy_workflow.bics_sectors import UNCLASSIFIED
from deploy_workflow.changes import custom_lead_order
from deploy_workflow.credit_os.handoff_fields import reader_fields, report_fields
from deploy_workflow.credit_os.source import structured
from deploy_workflow.credit_os_catalogue import is_reported, mixes_dated_and_fiscal, period_order
from deploy_workflow.library_index import without_reader_lead
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import PRICING_HEADERS
from deploy_workflow.signal.store import StoreError
from react_frontend import coverage_market, coverage_typed
from react_frontend import market as market_desk
from react_frontend.failure_streak import FailureStreak
from react_frontend.market import Snapshot

_METHOD_NOTE = re.compile(
    r"^(?:Module status|Two method texts)\b|^Confidence is \d|qa_status|committee_status"
    r"|\bbelongs in CP-[A-Z0-9]+\b",
    re.IGNORECASE,
)
_BASIS = re.compile(r"(?:\n|^)Basis: [^\n]*\Z")
_EVIDENCE_LOCATOR = re.compile(
    r"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\."
    r"(?:jsonl?|x?html?|xml|pdf|docx?|xlsx?|xlsm|csv|tsv|pptx?|txt|md|zip)\b"
    r"|\b(?=[0-9a-f]*[a-f])[0-9a-f]{32,}\b"
    r"|\bCP-[A-Z0-9]+-(?:GAP|MON|FACT|CALC|EVID|SRC|ASSUMPTION)-[A-Z0-9-]+\b"
    r"|∅\s*\[?G\d+\b|\b\d{8}-\d{6}-\d{2}\b|\bH\d+\s+table\s+\d+\b",
    re.IGNORECASE,
)
# Match the report reader's address forms so a hidden locator cannot displace a usable lead.
_ADDRESS_REFERENCE = re.compile(
    r"\b[a-z][a-z0-9+.-]*://|[a-z]:/\S|\bwww\."
    r"""|(?:^|[\s(`"':])(?:(?:~|\.{1,2})/\S|/{1,2}[^\s/]+/\S|[a-z]:\\\S|\\\\\S)""",
    re.IGNORECASE,
)
_PAGE = re.compile(r"(?<![\w&.-])(p|pg|pp|pages?)\.?\s*:?\s*\d+\b", re.IGNORECASE)
_LETTER = r"[^\W\d_]"
_DURATION = re.compile(
    rf"^\s+(?:{_LETTER}+(?:-{_LETTER}+)*\s+)*(?:days?|weeks?|months?|quarters?|years?)\b",
    re.IGNORECASE,
)
_NAMED_GAP = re.compile(
    rf"(?:\bgroup of {_LETTER}+(?:-{_LETTER}+)?|\b(?:economies|currencies)|"
    r"\b(?:series|class|gen|tranche)\s+[\w-]+(?:\s+[\w-]+)?)\s*$",
    re.IGNORECASE,
)
_QUANTITY = re.compile(r"(?:^|[,;:=]|\b(?:is|equals?))\s*\d+(?:\.\d+)?x\s*$", re.IGNORECASE)
_REF_LEAD = re.compile(r"\b(?:see|at|on|as)\s*$", re.IGNORECASE)
_DIGIT_END = re.compile(r"\d\s*$")
_LETTER_END = re.compile(rf"{_LETTER}\s*$")
_FRONT_PAGE = re.compile(r"\bfront\s+$", re.IGNORECASE)
_GAP_REF = re.compile(r"\(G\d+\)", re.IGNORECASE)
_EQUALS_AFTER = re.compile(r"\s*(?:=|equals?\b)", re.IGNORECASE)
_BULLET_LEAD = re.compile(r"^[-*] ")
_PUNCTUATION = r"[.!?][\"')”’]*"
_PUNCT_AFTER = re.compile(rf"^(?:\s*$|{_PUNCTUATION}(?:\s|$))")
_PUNCT_BEFORE = re.compile(rf"{_PUNCTUATION}\s?$")
_WS_OR_END = re.compile(r"\s|$")
_CITATION_TOKEN = re.compile(r"CP-[A-Z0-9]+|\bpp?\.|\bpages?\b|\b[A-Z]\d{1,3}\b|†|^【")
_CITATION_ITEM = re.compile(r" ?(\[[^\]]*\]|【[^】]*】)")
_CITATION_CLUSTER = re.compile(r"(?: ?(?:\[[^\]]*\]|【[^】]*】))+")
_SKILL_WORD = re.compile(r"\bSKILL\b")


def _bottom_line(sections: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The first text block in Findings > Bottom line, without altering its Basis line.
    Coverage reads it; the Library card's lead is chosen by ``_candidate``."""
    parent = ""
    for section in sections:
        level = section["level"]
        if level <= 2:
            parent = section["heading"] if level == 2 else ""
        if parent == "Findings" and level == 3 and section["heading"] == "Bottom line":
            return next((block for block in section["blocks"] if block["type"] == "text"), None)
    return None


def _finding_paragraphs(sections: list[dict[str, Any]], heading: str) -> Iterator[dict[str, Any]]:
    """The text blocks under a designated Findings heading, in their published order."""
    parent = ""
    for section in sections:
        level = section["level"]
        if level <= 2:
            parent = section["heading"] if level == 2 else ""
        if parent == "Findings" and level == 3 and section["heading"] == heading:
            yield from (block for block in section["blocks"] if block["type"] == "text")


def _page_reference(text: str, match: re.Match[str]) -> bool:
    before, after = text[: match.start()], text[match.end() :]
    marker = match[1].lower()
    if _REF_LEAD.search(before):
        return True
    if marker == "pp" and (
        _DIGIT_END.search(before) or (_LETTER_END.search(before) and _DURATION.match(after))
    ):
        return False
    return not (marker == "page" and _FRONT_PAGE.search(before))


def _contains_reference(text: str) -> bool:
    if (
        _EVIDENCE_LOCATOR.search(text)
        or _ADDRESS_REFERENCE.search(text)
        or any(_page_reference(text, m) for m in _PAGE.finditer(text))
    ):
        return True
    for gap in _GAP_REF.finditer(text):
        before, after = text[: gap.start()], text[gap.end() :]
        if not (
            _NAMED_GAP.search(before) or _QUANTITY.search(before) or _EQUALS_AFTER.match(after)
        ):
            return True
    return False


def _reader_body(text: str) -> str:
    """Strip the Basis line and the reader's trailing legacy citation clusters."""
    body, count = _BASIS.subn("", text)
    words = _BULLET_LEAD.sub("", " ".join(body.splitlines())).strip()
    if count:
        return words

    def cluster(match: re.Match[str]) -> str:
        before, after = words[: match.start()], words[match.end() :]
        if not (
            _PUNCT_AFTER.match(after) or (_PUNCT_BEFORE.search(before) and _WS_OR_END.match(after))
        ):
            return match[0]

        def citation(item: re.Match[str]) -> str:
            return (
                "" if _CITATION_TOKEN.search(item[1]) or _contains_reference(item[1]) else item[0]
            )

        return _CITATION_ITEM.sub(citation, match[0])

    return _CITATION_CLUSTER.sub(cluster, words)


@functools.lru_cache(maxsize=2048)
def _reader_visible_text(text: str) -> bool:
    stripped = text.strip()
    body = _reader_body(stripped).replace("**", "").replace("`", "")
    return bool(
        body.strip()
        and not _METHOD_NOTE.search(body)
        and not _SKILL_WORD.search(stripped)
        and not _contains_reference(body)
    )


def _reader_visible(paragraph: dict[str, Any]) -> bool:
    return _reader_visible_text(paragraph["text"])


def _designated_output(
    workspace: dict[str, Any], record: dict[str, Any], key: str, code: str
) -> dict[str, Any] | None:
    module = record.get("modules", {}).get(code, {})
    identifier = module.get("default")
    if not identifier or identifier not in module.get("outputs", []):
        return None
    output = workspace.get("outputs", {}).get(identifier)
    if (
        not isinstance(output, dict)
        or output.get("module") != code
        or output.get("id", identifier) != identifier
        or output.get("run") not in (None, "", key)
    ):
        return None
    return output


def _blocked(output: dict[str, Any], sections: list[dict[str, Any]]) -> bool:
    """The connected reader's declared-status rule, including its legacy fallback."""
    state = output.get("state")
    if isinstance(state, dict) and (
        state.get("declared") == "Blocked" or state.get("established") is False
    ):
        return True
    parent = ""
    for section in sections:
        if section["level"] <= 2:
            parent = section["heading"] if section["level"] == 2 else ""
        if section["level"] == 3 and section["blocks"]:
            if parent == "Findings" and section["heading"] == "Bottom line":
                paragraph = next(
                    (block for block in section["blocks"] if block["type"] == "text"), None
                )
                return bool(
                    paragraph is not None
                    and without_reader_lead(paragraph["text"]).startswith("Not assessable:")
                )
            break
    return False


def _candidate(
    workspace: dict[str, Any], record: dict[str, Any], key: str, code: str, heading: str
) -> dict[str, Any] | None:
    output = _designated_output(workspace, record, key, code)
    if output is None:
        return None
    sha256 = output.get("sha256")
    if not isinstance(sha256, str) or not sha256:
        return None
    sections = workspace.get("handoffs", {}).get(sha256, [])
    if output.get("parseError") or _blocked(output, sections):
        return None
    paragraph = next(
        (item for item in _finding_paragraphs(sections, heading) if _reader_visible(item)), None
    )
    if paragraph is None:
        return None
    return {
        "module": code,
        "output": output.get("id", record["modules"][code]["default"]),
        "sha256": sha256,
        "line": paragraph["line"],
        "text": paragraph["text"],
    }


# The card's lead is never a decision module's passage (`issuerEntry.leadIdentity`), so a custom
# run's lead order (ruling C16) loses these two; CP-6 still leads its Overview (`reportView.ts`).
DECISION_MODULES = frozenset({"CP-3", "CP-6"})


def _custom_candidates(record: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    """A custom run's lead candidates: CP-2 (either heading), else the planned modules in reverse
    planned order (the run's recorded request; its module order when none is recorded)."""
    asked = record.get("requested")
    planned = asked if isinstance(asked, list) else list(record.get("modules", {}))
    order = [code for code in custom_lead_order(planned) if code not in DECISION_MODULES]
    return (
        ("CP-2", "Bottom line"),
        ("CP-2", "Credit view"),
        *((c, "Bottom line") for c in order[1:]),
    )


def lead_summary(
    workspace: dict[str, Any], record: dict[str, Any], key: str
) -> dict[str, Any] | None:
    """Use a designated reader passage from a non-action analytical owner.

    Current Markdown publication does not separately qualify Committee or Relative Value prose
    for an actionable lead. The fundamental conclusion is independently owned by CP-2.
    """
    candidates = {
        "earnings_update": (
            ("CP-1B", "Bottom line"),
            ("CP-1B", "Earnings delta view"),
            ("CP-1B", "Variance mechanics and comparative credit evaluation"),
        ),
        "relative_value": (),
        "covenant_refinancing": (
            ("CP-4", "Bottom line"),
            ("CP-2D", "Liquidity view"),
            ("CP-3C", "Funding gap view"),
        ),
        "distressed_restructuring": (("CP-2A", "Distress gate"), ("CP-2A", "Bottom line")),
        "portfolio_decision": (),
        "short_snapshot": (("CP-L10", "Bottom line"),),
        "credit_screening": (("CP-L10", "Bottom line"),),
    }.get(record.get("pathway", ""), (("CP-2", "Bottom line"), ("CP-2", "Credit view")))
    if record.get("pathway") == "custom":
        candidates = _custom_candidates(record)
    return next(
        (
            summary
            for code, heading in candidates
            if (summary := _candidate(workspace, record, key, code, heading))
        ),
        None,
    )


_GAP_DECLARED = re.compile(r"^(?:Restricted|Draft Only)$", re.IGNORECASE)


def _has_gaps(chart_gaps: Any, state: Any) -> bool:
    if chart_gaps:
        return True
    declared = state.get("declared") if isinstance(state, dict) else None
    return isinstance(declared, str) and bool(_GAP_DECLARED.fullmatch(declared.strip()))


def _designated_sections(
    workspace: dict[str, Any], record: dict[str, Any], key: str
) -> Iterator[tuple[str, dict[str, Any], bool]]:
    for code in record.get("modules", {}):
        output = _designated_output(workspace, record, key, code)
        if output is None:
            continue
        sha256 = output.get("sha256")
        sections = (
            workspace.get("handoffs", {}).get(sha256, [])
            if isinstance(sha256, str) and sha256
            else []
        )
        yield code, output, _blocked(output, sections)


def not_assessable_modules(
    workspace: dict[str, Any], record: dict[str, Any], key: str
) -> list[str]:
    """Designated outputs the published reader marks as blocked or unreadable; no inference."""
    return [
        code
        for code, output, blocked in _designated_sections(workspace, record, key)
        if blocked or output.get("parseError")
    ]


def delivered_with_gaps_modules(
    workspace: dict[str, Any], record: dict[str, Any], key: str
) -> list[str]:
    """Designated assessable outputs carrying chart gaps or Restricted/Draft Only status."""
    return [
        code
        for code, output, blocked in _designated_sections(workspace, record, key)
        if not blocked
        and not output.get("parseError")
        and _has_gaps(output.get("chartGaps"), output.get("state"))
    ]


def response_assessment(raw: bytes) -> str:
    """Apply the connected reader's blocked and gap assessment rules before publication."""
    sections, problem = structured(raw, strict=False)
    reader = reader_fields(sections)
    fields = report_fields(sections, reader["summary"])
    if problem or _blocked(fields, sections):
        return "not-assessable"
    if _has_gaps(reader.get("chartGaps"), fields.get("state")):
        return "delivered-with-gaps"
    return "readable"


def _unplaced(facts: list[dict[str, Any]], reason: str) -> dict[str, Any]:
    """A written figure that cannot be placed: an explicit gap, never a silent None."""
    units = {fact["unit"] for fact in facts}
    return {
        "key": "secured_leverage",
        "period": None,
        "unit": units.pop() if len(units) == 1 else None,
        "gap": reason,
    }


def _reported_facts(facts: list[dict[str, Any]]) -> list[dict[str, Any]] | dict[str, Any]:
    """The reported (actual, YTD, LTM) facts oldest first, or the gap that stops their ordering."""
    keyed = [(period_order(fact["period"]), fact) for fact in facts]
    for key, fact in keyed:
        if key is None:
            return _unplaced(facts, f"periods cannot be ordered: {fact['period']}")
    placed = [(key, fact) for key, fact in keyed if key is not None]
    seen: set[tuple[int, ...]] = set()
    for key, fact in placed:
        if key in seen:
            return _unplaced(facts, f"two rows for {fact['period']}")
        seen.add(key)
    if mixes_dated_and_fiscal(fact["period"] for _, fact in placed):
        return _unplaced(facts, "reported periods mix dated and fiscal-labelled forms")
    reported = sorted((pair for pair in placed if is_reported(pair[0])), key=lambda pair: pair[0])
    if not reported:
        return _unplaced(facts, "no reported period")
    return [fact for _, fact in reported]


def _exact_change(current: str, prior: str) -> str | None:
    """current - prior in exact decimal text, places kept; None if either is not a plain amount."""
    if coverage_typed.number(current) is None or coverage_typed.number(prior) is None:
        return None
    return str(Decimal(current.replace(",", "")) - Decimal(prior.replace(",", "")))


def secured_leverage(sections: list[dict[str, Any]]) -> dict[str, Any] | None:
    """CP-1's "secured leverage" through coverage_typed.read("CP-1", sections), as written.

    Rulings O-18 (revised: Secured lev is drawn, from Financial foundation's "secured leverage")
    and Q7b (read through coverage_typed here; credit_os_catalogue is untouched). Current is the
    latest reported period (actual, YTD or LTM, never pro forma or forecast), prior the reported
    period before it; prior and the exact Decimal change are drawn only when the prior is supplied
    and its unit equals the current's. A stated gap in the current period is returned with its
    reason, never a zero. A table that is unreadable, periods that cannot be ordered, a period
    written twice, no reported period, or reported periods mixing dated and fiscal-labelled forms
    return an explicit gap with period None. None only when the run has no Coverage data section
    or the table has no unqualified secured leverage row."""
    typed = coverage_typed.read("CP-1", sections)
    if typed.state == coverage_typed.UNREADABLE:
        return {
            "key": "secured_leverage",
            "period": None,
            "unit": None,
            "gap": typed.reason,
        }
    facts = [
        fact
        for field, fact in coverage_typed.facts("CP-1", typed)
        if field["label"] == "secured leverage" and fact["row"] is None
    ]
    if typed.state != coverage_typed.TYPED or not facts:
        return None
    ordered = _reported_facts(facts)
    if isinstance(ordered, dict):
        return ordered
    current = ordered[-1]
    head = {
        "key": "secured_leverage",
        "unit": current["unit"],
        "period": current["period"],
        "line": current["line"],
    }
    if current["gap"]:
        return {**head, "gap": current["reason"]}
    result: dict[str, Any] = {"key": "secured_leverage", "value": current["text"]}
    result.update(unit=current["unit"], period=current["period"], line=current["line"])
    if len(ordered) > 1 and not ordered[-2]["gap"] and ordered[-2]["unit"] == current["unit"]:
        prior = ordered[-2]
        result["prior"] = {"value": prior["text"], "period": prior["period"]}
        if (change := _exact_change(current["text"], prior["text"])) is not None:
            result["change"] = change
    return result


def _unreadable_cp1(reason: str) -> dict[str, Any]:
    return {"key": "secured_leverage", "period": None, "unit": None, "gap": reason}


def run_secured_leverage(
    workspace: dict[str, Any], record: dict[str, Any], key: str
) -> dict[str, Any] | None:
    """`secured_leverage` over the run's CP-1 default output's handoff; an unreadable output or a
    missing handoff is an explicit gap, None only when the run has no CP-1 default output."""
    output = _designated_output(workspace, record, key, "CP-1")
    if output is None:
        return None
    if output.get("parseError"):
        return _unreadable_cp1("CP-1 output could not be read")
    sha256 = output.get("sha256")
    if not isinstance(sha256, str) or sha256 not in workspace.get("handoffs", {}):
        return _unreadable_cp1("CP-1 handoff missing")
    result = secured_leverage(workspace["handoffs"][sha256])
    if result is not None and "line" in result:
        identifier = record["modules"]["CP-1"]["default"]
        result["source"] = {"output": identifier, "sha256": sha256}
    return result


def _calendar_output(
    workspace: dict[str, Any], record: dict[str, Any], key: str, code: str
) -> dict[str, Any] | None:
    """The module's default output as the Calendar reader selects it, with its event descriptors."""
    output = _designated_output(workspace, record, key, code)
    if output is None or output.get("parseError") or not output.get("events"):
        return None
    return output


def _carried_output(code: str, identifier: str, output: dict[str, Any]) -> dict[str, Any]:
    """The fields the reader reads: id, module, sha256, established state and event descriptors."""
    carried: dict[str, Any] = {"id": identifier, "module": code}
    if "sha256" in output:
        carried["sha256"] = output["sha256"]
    state = output.get("state")
    if isinstance(state, dict) and "established" in state:
        carried["state"] = {"established": state["established"]}
    carried["events"] = [
        {name: event[name] for name in ("table", "lane", "gap") if name in event}
        for event in output["events"]
        if isinstance(event, dict)
    ]
    return carried


def _event_lines(outputs: list[dict[str, Any]]) -> set[int]:
    """The positive-integer table lines the outputs' event descriptors name."""
    return {
        event["table"]
        for output in outputs
        for event in output["events"]
        if isinstance(event.get("table"), int)
        and not isinstance(event["table"], bool)
        and event["table"] > 0
    }


def _event_tables(section: dict[str, Any], lines: set[int]) -> list[dict[str, Any]]:
    return [
        block
        for block in section["blocks"]
        if block.get("type") == "table" and block.get("line") in lines
    ]


def _reduced_handoff(sections: list[dict[str, Any]], lines: set[int]) -> list[dict[str, Any]]:
    """Sections the Calendar reader needs: the decider (first level-3 section with blocks) whole,
    the sections before it as skeletons (`blocked()` reads their headings and levels), and every
    section holding an event table, reduced to those tables."""
    decider = next((i for i, s in enumerate(sections) if s["level"] == 3 and s["blocks"]), None)
    kept = []
    for index, section in enumerate(sections):
        tables = _event_tables(section, lines)
        if index == decider:
            blocks = section["blocks"]
        elif tables or (decider is not None and index < decider):
            blocks = tables
        else:
            continue
        kept.append(
            {
                "heading": section["heading"],
                "level": section["level"],
                "line": section["line"],
                "blocks": blocks,
            }
        )
    return kept


def _tables_of(
    outputs: list[dict[str, Any]], handoffs: dict[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    reduced = {}
    for sha256 in dict.fromkeys(o["sha256"] for o in outputs if "sha256" in o):
        if sha256 not in handoffs:
            continue
        lines = _event_lines([o for o in outputs if o.get("sha256") == sha256])
        if sections := _reduced_handoff(handoffs[sha256], lines):
            reduced[sha256] = sections
    return reduced


def calendar_payload(workspace: dict[str, Any], run_key: str) -> dict[str, Any]:
    """What the Library's one Calendar reader (`nextDatedEvent`) reads of a run, and no more.

    Ruling C-D3-2: the run's folder, as-of date, pathway, the module defaults the reader selects,
    those outputs' event fields, and per handoff the decider and event tables (never a whole
    handoff, never the run folder's `files`). Raises KeyError for an unknown run key."""
    record = workspace["runs"][run_key]
    selected = {
        code: output
        for code in record.get("modules", {})
        if (output := _calendar_output(workspace, record, run_key, code)) is not None
    }
    outputs = [
        _carried_output(code, record["modules"][code]["default"], output)
        for code, output in selected.items()
    ]
    return {
        "folder": record["folder"],
        "asOf": record.get("asOf") or None,
        "pathway": record.get("pathway") or None,
        "modules": {
            code: {
                "outputs": [record["modules"][code]["default"]],
                "default": record["modules"][code]["default"],
            }
            for code in selected
        },
        "outputs": {output["id"]: output for output in outputs},
        "handoffs": _tables_of(outputs, workspace.get("handoffs", {})),
    }


_LOG = logging.getLogger(__name__)

DeskStatus = Literal["not configured", "unreadable", "last good", "configured"]


def library_desk(snapshot: Snapshot | None) -> DeskStatus:
    """The desk's state: no snapshot is not configured; never read is unreadable (even when
    stale); a stale book is the last good read."""
    if snapshot is None:
        return "not configured"
    if snapshot.read_at is None:
        return "unreadable"
    return "last good" if snapshot.stale else "configured"


def _library_entry(sector: Mapping[str, Any], rating: Mapping[str, str]) -> dict[str, Any]:
    entry: dict[str, Any] = {}
    level_one = sector["l1"]
    entry["sectorL1"] = level_one
    level_two = UNCLASSIFIED if level_one == UNCLASSIFIED else sector["l2"]
    if level_two is not None:
        entry["sectorL2"] = level_two
    if sector["reason"] is not None:
        entry["sectorReason"] = sector["reason"]
    for key in ("indexRating", "ratingReason"):
        if key in rating:
            entry[key] = rating[key]
    return entry


def library_sectors(
    desk: DeskStatus,
    sectors: Mapping[str, Mapping[str, Any]],
    ratings: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    """The Library's desk fields per issuer; none when the desk is not configured or unreadable."""
    if desk in ("not configured", "unreadable"):
        return {"desk": desk, "issuers": {}}
    return {
        "desk": desk,
        "issuers": {
            key: _library_entry(sector, ratings.get(key, {})) for key, sector in sectors.items()
        },
    }


_STORE_ERRORS = (sqlite3.Error, OSError, StoreError, market_desk.MarketStoreCorrupt)


def _match_details(
    snapshot: Snapshot, identities: tuple[MarketIssuer, ...]
) -> tuple[dict[str, Any], dict[str, dict[str, str]], set[str], dict[str, list[dict[str, Any]]]]:
    matched = None if snapshot.book is None else coverage_market._match(snapshot, identities)
    sectors = coverage_market._sectors(identities, matched)
    ratings = coverage_market._index_ratings(identities, matched)
    if matched is None:
        return sectors, ratings, set(), {}
    priced: set[str] = set()
    tranches: dict[str, list[dict[str, Any]]] = {}
    for k, m in matched.issuers.items():
        if m.matched_by is None or not m.rows:
            continue
        tranches[k] = [
            {"key": f"{k}:{r.tab}:{r.line}", "rv": {n: c.value for n, c in r.values.items()}}
            for r in m.rows
        ]
        if any(
            isinstance(c.value, Decimal)
            for r in m.rows
            for h in PRICING_HEADERS
            if (c := r.values.get(h)) is not None
        ):
            priced.add(k)
    return sectors, ratings, priced, tranches


def library_rv_with_pricing(
    desk: market_desk.Desk | None,
    publication: dict[str, Any],
    signal_root: Path | None,
    *,
    pinned: tuple[MarketIssuer, ...] = (),
) -> tuple[dict[str, Any], set[str] | None, dict[str, list[dict[str, Any]]]]:
    """Read `library_rv`, pricing keys, and matched tranches from one `desk.snapshot()` call."""
    if desk is None:
        return library_sectors("not configured", {}, {}), None, {}
    held = vars(desk)
    market: FailureStreak = held.setdefault("library_rv_market_failures", FailureStreak(_LOG))
    signal: FailureStreak = held.setdefault("library_rv_signal_failures", FailureStreak(_LOG))
    try:
        snapshot = desk.snapshot()
    except _STORE_ERRORS as error:
        market.failed(error, "Library: the market store could not be read")
        return library_sectors("unreadable", {}, {}), None, {}
    status = library_desk(snapshot)
    if status == "unreadable":
        market.succeeded("Library: the market store is readable again")
        return library_sectors(status, {}, {}), None, {}
    try:
        identities = (
            market_desk.issuer_identities(publication, signal_root, pinned=pinned)
            if pinned
            else market_desk.issuer_identities(publication, signal_root)
        )
    except _STORE_ERRORS as error:
        market.succeeded("Library: the market store is readable again")
        signal.failed(error, "Library: the Signal store could not be read for issuer identities")
        return library_sectors("unreadable", {}, {}), None, {}
    signal.succeeded("Library: the Signal store is readable again")
    try:
        sectors, ratings, priced, tranches = _match_details(snapshot, identities)
    except _STORE_ERRORS as error:
        market.failed(error, "Library: the market store could not be read")
        return library_sectors("unreadable", {}, {}), None, {}
    market.succeeded("Library: the market store is readable again")
    return library_sectors(status, sectors, ratings), priced, tranches


def library_rv(
    desk: market_desk.Desk | None,
    publication: dict[str, Any],
    signal_root: Path | None,
) -> dict[str, Any]:
    """The Library reply's `rv`: the desk's sectors and index ratings per identity key.

    The desk's snapshot is read once and the same object feeds the desk status and both S4
    readers; the identities are built once from the admitted `publication` and the route's
    `signal_root`. Documented fail-open: a failure of the market store or of the Signal store
    (`sqlite3.Error`, `OSError`, `StoreError`, `MarketStoreCorrupt`) gives `unreadable` with no
    issuers and the rest of the reply intact. It is logged, not silent: once per failure streak
    per store, the market store and the Signal store each with their own streak (held on the desk as
    `library_rv_market_failures` and `library_rv_signal_failures`), with one INFO per store when
    its reading recovers."""
    return library_rv_with_pricing(desk, publication, signal_root)[0]
