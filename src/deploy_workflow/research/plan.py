"""CP-DR 2-pass research plan schema and persisted depth tracker (Task 1b.1)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from deploy_workflow.prose_checks import _physical_lines, _strip_comments
from deploy_workflow.research.contracts import ResearchError, write_bytes_atomic

log = logging.getLogger(__name__)

PLAN_SCHEMA_VERSION: Literal["cpdr-plan/1"] = "cpdr-plan/1"
DEPTH_SCHEMA_VERSION: Literal["cpdr-depth/1"] = "cpdr-depth/1"
PLAN_FILENAME = "research_plan.json"
DEPTH_STATE_FILENAME = "depth_state.json"

ResearchFocus = Literal[
    "credit_risk",
    "bear_case",
    "peers",
    "industry",
    "sponsor",
    "regulatory",
    "litigation",
    "liquidity",
    "other",
]

_QUESTION_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_FENCE_RE = re.compile(r"^[ \t]*(?:`{3,}|~{3,})")
_H2_OPEN_RE = re.compile(r"^## (.+?)[ \t]*$")
_ATX_H1_H2_RE = re.compile(r"^ {0,3}#{1,2}(?:[ \t]|$)")

_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "against",
        "all",
        "also",
        "and",
        "any",
        "are",
        "before",
        "being",
        "between",
        "both",
        "but",
        "can",
        "could",
        "did",
        "does",
        "doing",
        "during",
        "each",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "into",
        "its",
        "may",
        "might",
        "more",
        "most",
        "not",
        "other",
        "our",
        "over",
        "should",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "then",
        "this",
        "through",
        "under",
        "was",
        "were",
        "what",
        "when",
        "where",
        "whether",
        "which",
        "while",
        "who",
        "why",
        "will",
        "with",
        "would",
    }
)

_BEAR_WORD_KEYWORDS = frozenset(
    {
        "adverse",
        "attrition",
        "bankrupt",
        "bankruptcy",
        "bear",
        "breach",
        "breached",
        "breaches",
        "churn",
        "contraction",
        "decline",
        "declines",
        "default",
        "defaulted",
        "defaults",
        "disconfirming",
        "dispute",
        "distress",
        "distressed",
        "downgrade",
        "downgraded",
        "downgrades",
        "downside",
        "fine",
        "fines",
        "forbearance",
        "fraud",
        "headwind",
        "headwinds",
        "impairment",
        "insolvency",
        "insolvent",
        "investigation",
        "lawsuit",
        "lawsuits",
        "litigation",
        "loss",
        "losses",
        "maturities",
        "penalty",
        "penalties",
        "recall",
        "regulatory",
        "restructuring",
        "risk",
        "risks",
        "sanction",
        "sanctions",
        "shortfall",
        "weakness",
        "writedown",
    }
)

_BEAR_PHRASE_KEYWORDS = (
    "covenant breach",
    "going concern",
    "liquidity crunch",
    "margin compression",
    "negative outlook",
    "refinancing risk",
    "write-down",
)

QuestionId = Annotated[str, Field(pattern=_QUESTION_ID.pattern)]
QuestionText = Annotated[str, Field(min_length=10, max_length=400)]
SearchTerm = Annotated[str, Field(min_length=2, max_length=200)]
IssuerScope = Annotated[str, Field(min_length=1, max_length=200)]
BearHypothesis = Annotated[str, Field(min_length=10, max_length=400)]
PeerTarget = Annotated[str, Field(min_length=1, max_length=120)]


class ResearchQuestion(BaseModel):
    """One planned external diligence question for CP-DR Pass 1."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    id: QuestionId
    question: QuestionText
    focus: ResearchFocus
    is_bear_case: bool = False
    is_peer_discovery: bool = False
    search_terms: tuple[SearchTerm, ...] = Field(min_length=1, max_length=4)


class ResearchPlan(BaseModel):
    """Locked Pass-1 CP-DR research plan persisted in ``research_plan.json``."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    schema_version: Literal["cpdr-plan/1"] = PLAN_SCHEMA_VERSION
    issuer_scope: IssuerScope
    bear_case_hypothesis: BearHypothesis
    questions: tuple[ResearchQuestion, ...] = Field(min_length=4, max_length=6)
    peer_targets: tuple[PeerTarget, ...] = Field(default=(), max_length=10)

    @model_validator(mode="after")
    def _validate_plan_invariants(self) -> Self:
        seen_ids: set[str] = set()
        for item in self.questions:
            folded = item.id.casefold()
            if folded in seen_ids:
                raise ValueError(f"duplicate question id {item.id!r}")
            seen_ids.add(folded)
        if not any(item.is_bear_case for item in self.questions):
            raise ValueError("at least one planned question must set is_bear_case=True")
        return self


def validate_research_plan(
    raw: Mapping[str, Any], *, require_peers: bool = False
) -> ResearchPlan | str:
    """Validate raw plan fields into ``ResearchPlan`` or return a concise single-line error."""
    if not isinstance(raw, Mapping):
        return "research plan must be a mapping"
    try:
        plan = ResearchPlan.model_validate(raw)
    except ValidationError as exc:
        parts = [
            f"{'.'.join(str(loc) for loc in err['loc']) or 'plan'}: {err['msg']}"
            for err in exc.errors()[:3]
        ]
        return "; ".join(parts).replace("\n", " ")
    if (
        require_peers
        and not plan.peer_targets
        and not any(item.is_peer_discovery for item in plan.questions)
    ):
        return (
            "peer pack requires at least one peer_targets entry or a planned question with "
            "is_peer_discovery=True"
        )
    return plan


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    raw = (json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    write_bytes_atomic(path, raw)


def save_research_plan(path: Path, plan: ResearchPlan) -> None:
    """Atomically write ``plan`` as sorted UTF-8 JSON via temp file + ``os.replace``."""
    _write_json_atomic(path, plan.model_dump(mode="json"))


def load_research_plan(path: Path) -> ResearchPlan | None:
    """Load ``ResearchPlan`` from ``path``, or return ``None`` when absent."""
    if not path.exists():
        return None
    try:
        raw_text = path.read_text(encoding="utf-8")
        return ResearchPlan.model_validate_json(raw_text)
    except (OSError, ValueError, ValidationError) as exc:
        raise ResearchError(f"invalid research plan at {path.name}: {exc}") from exc


def _content_tokens(text: str, *, exclude: frozenset[str] = frozenset()) -> set[str]:
    return {
        tok
        for tok in _TOKEN_RE.findall(text.lower())
        if tok not in _STOPWORDS and tok not in exclude
    }


def _is_bear_query(query: str, plan: ResearchPlan | None) -> bool:
    lowered = " ".join(query.lower().split())
    if any(phrase in lowered for phrase in _BEAR_PHRASE_KEYWORDS):
        return True
    query_words = set(_TOKEN_RE.findall(lowered))
    if query_words & _BEAR_WORD_KEYWORDS:
        return True
    if plan is None:
        return False
    scope_tokens = frozenset(_TOKEN_RE.findall(plan.issuer_scope.lower()))
    query_tokens = _content_tokens(query, exclude=scope_tokens)
    for item in plan.questions:
        if not item.is_bear_case:
            continue
        target_text = " ".join((item.question, *item.search_terms))
        if len(query_tokens & _content_tokens(target_text, exclude=scope_tokens)) >= 2:
            return True
    return False


def _step_visible_line(raw: str, fenced: bool, in_comment: bool) -> tuple[str, bool, bool]:
    if fenced:
        if _H2_OPEN_RE.match(raw):
            return raw, False, False
        return "", _FENCE_RE.match(raw) is None, False
    if in_comment:
        text, in_comment = _strip_comments(raw, True)
        if in_comment:
            return "", False, True
    elif _FENCE_RE.match(raw):
        return "", True, False
    else:
        text, in_comment = _strip_comments(raw, False)
    if not in_comment and _FENCE_RE.match(text):
        return "", True, False
    return text, False, in_comment


def _visible_handoff_lines(markdown: str) -> list[str]:
    visible: list[str] = []
    fenced = False
    in_comment = False
    for raw in _physical_lines(markdown):
        line, fenced, in_comment = _step_visible_line(raw, fenced, in_comment)
        visible.append(line)
    return visible


def _split_h2_sections(markdown: str) -> tuple[dict[str, str], str]:
    visible = _visible_handoff_lines(markdown)
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in visible:
        if (match := _H2_OPEN_RE.match(line)) is not None:
            current = match.group(1).lower()
            sections.setdefault(current, [])
        elif _ATX_H1_H2_RE.match(line):
            current = None
        elif current is not None:
            sections[current].append(line)
    return {name: "\n".join(lines) for name, lines in sections.items()}, "\n".join(visible)


def _non_gaps_table_text(sections: Mapping[str, str], visible_markdown: str) -> str:
    if sections:
        lines = sections.get("findings", "").splitlines()
    else:
        lines = visible_markdown.splitlines()
        if any(_ATX_H1_H2_RE.match(ln) for ln in lines):
            return ""
    return "\n".join(line for line in lines if line.lstrip().startswith("|"))


def _question_covered(question_id: str, evidence_texts: tuple[str, ...], gaps_text: str) -> bool:
    return any(_token_present(question_id, text) for text in evidence_texts) or _token_present(
        question_id, gaps_text
    )


def _token_present(token: str, text: str) -> bool:
    if not token or not text:
        return False
    pattern = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(token)}(?![A-Za-z0-9_-])", re.IGNORECASE)
    return pattern.search(text) is not None


def _any_read_id_in_handoff(read_ids: Iterable[str], markdown: str) -> bool:
    return any(_token_present(source_id, markdown) for source_id in read_ids)


@dataclass(frozen=True)
class _DepthState:
    search_queries: tuple[str, ...] = ()
    executed_queries: tuple[str, ...] = ()
    bear_case_searched: bool = False
    read_source_ids: frozenset[str] = frozenset()
    depth_pushback_used: bool = False


def _parse_depth_state(path: Path) -> _DepthState:
    if not path.exists():
        return _DepthState()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise TypeError("depth_state.json must be a JSON object")
        if doc.get("schema_version") != DEPTH_SCHEMA_VERSION:
            raise TypeError("depth_state.json has unsupported schema_version")
        queries = doc.get("search_queries", [])
        # A state written before the two lists were kept apart cannot say which queries ran.
        executed = doc.get("executed_queries", queries)
        bear = doc.get("bear_case_searched", False)
        reads = doc.get("read_source_ids", [])
        pushback = doc.get("depth_pushback_used", False)
        if (
            not isinstance(queries, list)
            or not all(isinstance(q, str) for q in queries)
            or not isinstance(executed, list)
            or not all(isinstance(q, str) for q in executed)
            or type(bear) is not bool
            or not isinstance(reads, list)
            or not all(isinstance(sid, str) for sid in reads)
            or type(pushback) is not bool
        ):
            raise TypeError("depth_state.json has invalid field types")
        return _DepthState(
            search_queries=tuple(queries),
            executed_queries=tuple(executed),
            bear_case_searched=bear,
            read_source_ids=frozenset(reads),
            depth_pushback_used=pushback,
        )
    except (OSError, ValueError, TypeError) as exc:
        log.warning("corrupt %s; failing closed with empty depth state: %s", path.name, exc)
        return _DepthState()


class DepthTracker:
    """Persisted CP-DR Pass-1/Pass-2 research depth tracker stored in the attempt folder."""

    def __init__(
        self,
        folder: Path,
        *,
        require_peers: bool = False,
        plan: ResearchPlan | None = None,
        state: _DepthState | None = None,
    ) -> None:
        loaded = state or _DepthState()
        self.folder = folder
        self.require_peers = require_peers
        self.plan = plan
        self.search_queries: list[str] = list(loaded.search_queries)
        self.executed_queries: list[str] = list(loaded.executed_queries)
        self.bear_case_searched = loaded.bear_case_searched or any(
            _is_bear_query(q, plan) for q in self.executed_queries
        )
        self.read_source_ids: set[str] = set(loaded.read_source_ids)
        self.depth_pushback_used = loaded.depth_pushback_used

    @classmethod
    def load(cls, folder: Path, *, require_peers: bool = False) -> DepthTracker:
        """Deterministically reconstruct ``DepthTracker`` from ``folder``; fail closed on damage."""
        state = _parse_depth_state(folder / DEPTH_STATE_FILENAME)
        plan_path = folder / PLAN_FILENAME
        try:
            loaded = load_research_plan(plan_path)
        except ResearchError as exc:
            log.warning("corrupt %s; failing closed with plan=None: %s", PLAN_FILENAME, exc)
            return cls(folder, require_peers=require_peers, plan=None, state=state)
        if (
            loaded is not None
            and require_peers
            and not (loaded.peer_targets or any(q.is_peer_discovery for q in loaded.questions))
        ):
            log.warning("%s lacks required peer discovery target; failing closed", PLAN_FILENAME)
            return cls(folder, require_peers=require_peers, plan=None, state=state)
        return cls(folder, require_peers=require_peers, plan=loaded, state=state)

    def snapshot(self) -> _DepthState:
        """Return an immutable snapshot of the tracked search/read/pushback state."""
        return _DepthState(
            search_queries=tuple(self.search_queries),
            executed_queries=tuple(self.executed_queries),
            bear_case_searched=self.bear_case_searched,
            read_source_ids=frozenset(self.read_source_ids),
            depth_pushback_used=self.depth_pushback_used,
        )

    def restore(self, state: _DepthState) -> None:
        """Restore tracked fields from ``state`` and persist ``depth_state.json``."""
        self.search_queries = list(state.search_queries)
        self.executed_queries = list(state.executed_queries)
        self.bear_case_searched = state.bear_case_searched
        self.read_source_ids = set(state.read_source_ids)
        self.depth_pushback_used = state.depth_pushback_used
        self._save_state()

    def _save_state(self) -> None:
        _write_json_atomic(
            self.folder / DEPTH_STATE_FILENAME,
            {
                "schema_version": DEPTH_SCHEMA_VERSION,
                "search_queries": list(self.search_queries),
                "executed_queries": list(self.executed_queries),
                "bear_case_searched": self.bear_case_searched,
                "read_source_ids": sorted(self.read_source_ids),
                "depth_pushback_used": self.depth_pushback_used,
            },
        )

    def set_plan(self, plan: ResearchPlan) -> None:
        """Persist ``research_plan.json`` and update ``depth_state.json`` atomically."""
        save_research_plan(self.folder / PLAN_FILENAME, plan)
        self.plan = plan
        if not self.bear_case_searched and any(
            _is_bear_query(q, plan) for q in self.executed_queries
        ):
            self.bear_case_searched = True
        self._save_state()

    def record_search(self, query: str, *, executed: bool = True) -> None:
        """Record a non-blocked search query. Only an executed one counts toward the depth gate
        and bear-case coverage; one no provider ran is only kept as asked."""
        cleaned = query.strip()
        if not cleaned:
            return
        self.search_queries.append(cleaned)
        if executed:
            self.executed_queries.append(cleaned)
            if not self.bear_case_searched and _is_bear_query(cleaned, self.plan):
                self.bear_case_searched = True
        self._save_state()

    def record_read(self, source_id: str) -> None:
        """Record a ``web-*`` source ID read via ``read_pages`` or ``search_source``."""
        cleaned = source_id.strip()
        if not cleaned:
            return
        if cleaned not in self.read_source_ids:
            self.read_source_ids.add(cleaned)
            self._save_state()

    def mark_pushback_used(self) -> None:
        """Persist that the dedicated depth-pushback slot has been consumed."""
        self.depth_pushback_used = True
        self._save_state()

    def check_handoff(self, markdown: str) -> list[str]:
        """Return Pass-1/Pass-2 coverage issues for ``markdown``, or ``[]`` when satisfied."""
        if self.plan is None:
            return [
                (
                    "Pass 1 research plan missing: call write_research_plan with 4 to 6 targeted "
                    "credit questions before submitting."
                )
            ]
        issues: list[str] = []
        if not self.executed_queries and not self.read_source_ids:
            issues.append(
                "Run Pass 2 external searches (web_search, sec_efts_search, or signal_search) "
                "and read fetched web-* sources before submitting."
            )
        if not self.bear_case_searched:
            issues.append(
                "Run at least one explicit disconfirming / bear-case search query via "
                "web_search, sec_efts_search, or signal_search before submitting."
            )
        sections, visible_markdown = _split_h2_sections(markdown)
        findings_text = sections.get("findings", "")
        table_text = _non_gaps_table_text(sections, visible_markdown)
        gaps_text = sections.get("gaps", "")
        has_read_id = _any_read_id_in_handoff(
            self.read_source_ids, f"{findings_text}\n{table_text}"
        )
        evidence_texts = (findings_text, table_text) if has_read_id else ()
        gaps_target = gaps_text if self.executed_queries else ""
        uncovered = [
            q.id
            for q in self.plan.questions
            if not _question_covered(q.id, evidence_texts, gaps_target)
        ]
        if uncovered:
            missing = ", ".join(uncovered)
            issues.append(
                "Missing read evidence or searched-none-found ## Gaps coverage for planned "
                f"question(s): {missing}. Read fetched pages with read_pages/search_source or "
                "log searched gaps before submitting."
            )
        return issues
