"""The AI parts of the snapshot: a story's AI fields and the "AI" section of Settings.

Only while the pass is on (``settings.ai.state`` "on") does a story carry what the pass wrote for
it: ``ai`` (the AI line, and which fields the pass wrote: ``kind`` true when the story's kind is the
pass's, ``tags`` the tags it wrote; the page marks each AI), ``strength`` (marks and a word), its
kind from the pass (``kind``/``kindLabel``; "other" keeps the source's kind), its tags (the pass's
first, then the names of the topics it is in, a name not repeated, at most ``MAX_STORY_TAGS``; with
the pass off a story carries at most that many topic names), the case stage (``stage``, only when
the model returned one) and the rating moves (``ratingMoves``, only when it returned them, each with
a word written here, never by the model). Off or at the cap, no story carries any of it, as the
reader requires: the feed is as it was before the pass existed. Every field is plain text from a
fixed list or a checked sentence, delivered as data; nothing the model wrote becomes a link or
markup, and nothing of it is put where a colleague's words go.

Settings: the notice says why AI is off (to a writer or the owner each missing precondition in a
plain sentence, never a key, variable name or USD/cap figure; to anyone else the title and one fixed
sentence) or that it has reached its monthly limit; ``spend`` is always None in UI payloads;
``statusNote`` (writers and the owner) carries non-monetary operational diagnostics (daily digest
limit and failed-check story count); the three parts are shown as switches the page cannot change.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal, localcontext
from typing import Any

from pydantic import ValidationError

from deploy_workflow.signal import ai_gate, ai_labels
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.texts import plural

Json = dict[str, Any]

STRENGTH_WORDS = {1: "Light", 2: "Moderate", 3: "Strong"}
MAX_STORY_TAGS = 6  # tags delivered per story: the pass's first, then topic names
_KIND = {  # the pass's kind: (the reader's kind, its label)
    "news": ("news", "News"),
    "regulatory case": ("regulator", "Regulatory case"),
    "rating action": ("ratings", "Rating action"),
}
_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
STOPPED = "Stories arrive with no AI line and no signal strength, and digests are paused."
NOT_SET_UP = "The AI pass is not set up on this Signal service."
DAY_FULL = (
    "Digests have made today's {count} model calls, the most a day allows; the others are"
    " written after 00:00 UTC."
)
_CENT = Decimal("0.01")
SHOWN_UP_TO = Decimal(10) ** 12  # USD amounts from here up are shown as "more than ..."


@dataclass(frozen=True)
class StoryAi:
    """What the pass wrote for one story."""

    why: str
    signal: int
    tags: tuple[str, ...]
    kind: str
    stage: str | None
    moves: tuple[ai_labels.Move, ...]
    used_vendor_excerpt: bool = False


def load(db: sqlite3.Connection, ids: Sequence[int]) -> dict[int, StoryAi]:
    """The written answers of these stories (read in the caller's transaction)."""
    found: dict[int, StoryAi] = {}
    unique = sorted(set(ids))
    for start in range(0, len(unique), 500):
        part = unique[start : start + 500]
        rows = db.execute(
            "SELECT * FROM story_ai WHERE outcome='written' AND story_id IN"
            f" ({', '.join('?' * len(part))})",
            part,
        ).fetchall()
        for row in rows:
            try:
                moves = tuple(ai_labels.Move.model_validate(m) for m in json.loads(row["moves"]))
            except ValidationError:  # a move a later scale no longer reads: the row is not shown
                continue
            found[int(row["story_id"])] = StoryAi(
                row["why"],
                row["signal"],
                tuple(json.loads(row["tags"])),
                row["kind"],
                row["stage"],
                moves,
                bool(row["used_vendor_excerpt"]),
            )
    return found


def _stage(stage: str) -> Json:
    index = ai_labels.STAGES.index(stage)
    names = ai_labels.STAGE_NAMES
    return {
        "current": names[index],
        "label": f"Stage {index + 1} of {len(names)}",
        "position": (index + 1) / len(names),
        "stages": [{"name": name, "current": n == index} for n, name in enumerate(names)],
    }


def story_fields(found: StoryAi, kind: str, label: str, tags: Sequence[str]) -> Json:
    """The AI fields of a story card; `kind`, `label` and `tags` are what it has without them."""
    kind, label = _KIND.get(found.kind, (kind, label))
    held = {tag.casefold() for tag in found.tags}
    named = [*found.tags, *(tag for tag in tags if tag.casefold() not in held)]
    moves = sorted(found.moves, key=lambda move: move.outlook)  # the rating before the outlook
    return {
        "kind": kind,
        "kindLabel": label,
        "tags": named[:MAX_STORY_TAGS],
        # what the pass wrote, so the page can mark each such field AI: the line, whether the
        # kind is the pass's, and which of the tags are (strength, stage and rating moves are only
        # ever delivered from the pass)
        "ai": {"line": found.why, "kind": found.kind in _KIND, "tags": list(found.tags)},
        "strength": {"marks": found.signal, "word": STRENGTH_WORDS[found.signal]},
        "stage": _stage(found.stage) if found.stage is not None else None,
        "ratingMoves": [
            {"from": m.start, "to": m.end, "word": ai_labels.move_word(m)} for m in moves
        ],
    }


# Settings


def usd(amount: Decimal, *, up: bool = False) -> str:
    """ "USD 6.40": to the cent; `up` rounds up, so a spend is never shown below what it is. Any
    finite amount the ledger can hold is shown without raising: one of ``SHOWN_UP_TO`` or more
    (a reported cost no real call has, such as USD 1E+27) is "more than USD 999999999999.99"."""
    if amount >= SHOWN_UP_TO:
        return f"more than USD {SHOWN_UP_TO - _CENT}"
    with localcontext() as exact:
        exact.prec = 28  # room for every amount below SHOWN_UP_TO to the cent
        shown = amount.quantize(_CENT, rounding=ROUND_CEILING) if up else amount.quantize(_CENT)
    return f"USD {shown}"


def _next_month(now: datetime) -> str:
    at = now.astimezone(UTC)
    return _MONTHS[at.month % 12]


def capped_run(now: datetime) -> str:
    """What "Run once now" is answered at the monthly limit (it changes nothing then)."""
    month = _MONTHS[now.astimezone(UTC).month - 1]
    return (
        f"AI has reached its monthly limit for {month}, so no issue is written until"
        f" 1 {_next_month(now)}. Only the owner can adjust the limit."
    )


_STAMP = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC"
_CLEAR_TAIL = r"; only the owner can clear it \(signal ai clear\)\."
_UNSETTLED_CALL_RE = re.compile(
    rf"^The pass was switched off because a call reserved at ({_STAMP})"
    rf" was never settled{_CLEAR_TAIL}$"
)
_UNKNOWN_COST_RE = re.compile(
    rf"^The pass was switched off because the cost of a call made at ({_STAMP})"
    rf" is not known{_CLEAR_TAIL}$"
)
_OVER_HOLD_RE = re.compile(
    rf"^The pass was switched off because a call made at ({_STAMP})"
    rf" cost more than it held{_CLEAR_TAIL}$"
)
_SWITCH_OFF_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        _UNSETTLED_CALL_RE,
        (
            "The pass was switched off because a call reserved at {when} never settled;"
            " only the owner can clear it (signal ai clear)."
        ),
    ),
    (
        _UNKNOWN_COST_RE,
        (
            "The pass was switched off because the outcome of a call made at {when} is not known;"
            " only the owner can clear it (signal ai clear)."
        ),
    ),
    (
        _OVER_HOLD_RE,
        (
            "The pass was switched off because a prior call made at {when} ended with an"
            " unexpected settlement; only the owner can clear it (signal ai clear)."
        ),
    ),
)
_BOUND_LEFT = r"(?<![A-Za-z])"
_BOUND_RIGHT = r"(?![A-Za-z])"
_MONETARY_TOKEN_RE = re.compile(
    r"[£€$]"
    rf"|{_BOUND_LEFT}(?:"
    r"USD|EUR|GBP|cents?|dollars?|cap_usd|costs?|costing|spend(?:ing)?|spent|prices?|priced"
    r"|(?:monthly|ruled|spending)[\s_-]+cap|held"
    rf"){_BOUND_RIGHT}",
    re.IGNORECASE,
)
_SAFE_UI_FALLBACK = "The AI pass configuration requires owner review."


def _switch_off_reason(reason: str) -> str:
    """Map ledger switch-off reasons onto non-monetary UI sentences via strict allowlist."""
    for pattern, template in _SWITCH_OFF_RULES:
        if (match := pattern.fullmatch(reason)) is not None:
            return template.format(when=match.group(1))
    return "The pass was switched off; only the owner can clear it (signal ai clear)."


def _ui_reason(reason: str) -> str:
    """Rewrite monetary or USD cap wording in gate reasons for UI display (fail-closed)."""
    # UNREADABLE is a fixed non-monetary constant pinned by test_signal_ai_service.py:174.
    if reason == ai_gate.UNREADABLE:
        return reason
    cleaned = reason
    if reason == ai_gate.NO_CAP:
        cleaned = "The owner has not enabled the AI pass."
    elif reason.startswith("The pass was switched off"):
        cleaned = _switch_off_reason(reason)
    elif reason.startswith("The owner's monthly cap of "):
        cleaned = (
            "The AI configuration exceeds the standing ruling's limit; the owner must update it."
        )
    elif reason.startswith("The ruling ") and "cap_usd:" in reason:
        head = reason.split(":", 1)[0]
        if "purposes:" in reason:
            cleaned = (
                f"{head}: its purposes: line must sit directly below the required header"
                " limit line, with no blank line between them."
            )
        else:
            cleaned = f"{head}: a required header limit setting is missing or out of order."
    if _MONETARY_TOKEN_RE.search(cleaned) is not None:
        return _SAFE_UI_FALLBACK
    return cleaned


def _notice(status: ai_gate.Status | None, now: datetime, managing: bool) -> Json | None:
    """Why AI is not on. A writer or the owner is told each reason; anyone else (a reader, a
    viewer with no account) the title and one fixed sentence: no cap, ruling or file name."""
    if status is None:
        return {"title": "AI is off", "text": f"{NOT_SET_UP} {STOPPED}"}
    if status.state == "on":
        return None
    if status.state == "capped":
        month = _MONTHS[now.astimezone(UTC).month - 1]
        return {
            "title": f"AI has reached its monthly limit for {month}",
            "text": "Stories arrive with no AI line and no signal strength, and digests are"
            f" paused until 1 {_next_month(now)}. Only the owner can adjust the limit.",
        }
    if not managing:
        return {"title": "AI is off", "text": STOPPED}
    reasons = [_ui_reason(reason) for reason in status.gate.reasons]
    return {"title": "AI is off", "text": " ".join([*reasons, STOPPED])}


def _operational_note(status: ai_gate.Status | None) -> str | None:
    """Non-monetary operational diagnostics for writers and the owner."""
    if status is None:
        return None
    lines: list[str] = []
    if status.state == "on" and status.day_full:
        lines.append(DAY_FULL.format(count=status.digests_per_day))
    if status.invalid:
        many = plural(status.invalid, "story", "stories")
        lines.append(f"{many} this month had AI output that failed its check and show no AI line.")
    return " ".join(lines) or None


def _parts(state: str) -> list[Json]:
    on = state != "off"
    digest_hint = "Scheduled briefs." + (
        " A digest with nothing to report makes no call." if state == "on" else ""
    )
    return [
        {
            "id": "ai-line",
            "label": "AI line on stories",
            "hint": "One line on why a story matters, marked AI.",
            "on": on,
        },
        {
            "id": "strength",
            "label": "Signal strength",
            "hint": "Three marks and a word on each story.",
            "on": on,
        },
        {"id": "digests", "label": "Digests", "hint": digest_hint, "on": on},
    ]


def settings_ai(status: ai_gate.Status | None, user: User | None, now: datetime) -> Json:
    """``settings.ai`` for this viewer; `status` None: the service was given no AI status."""
    state = "off" if status is None else status.state
    managing = user is not None and user.role in ("writer", "owner")
    shown = status is not None and managing
    return {
        "state": state,
        "notice": _notice(status, now, managing),
        "spend": None,
        "statusNote": _operational_note(status) if shown else None,
        "parts": _parts(state) if shown else [],
    }
