"""Issuer identity and analyst mark projections for the admitted library."""

import logging
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import chain
from typing import Literal, NamedTuple

from deploy_workflow.credit_os.store import issuer_groups
from deploy_workflow.iq import direction, leading, topic_keys
from deploy_workflow.iq.direction import Differs, ModelCall
from deploy_workflow.iq.store import InputRow, RunMark, Snapshot, Topic

_EARLIEST = datetime.min.replace(tzinfo=UTC)
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunRef:
    folder: str
    issuer_id: str | None
    name: str | None
    as_of: str | None
    published_at: str | None
    digest: str
    case_kind: str | None
    label: Literal["public", "private"]


@dataclass(frozen=True)
class Issuer:
    key: str
    name: str
    runs: tuple[RunRef, ...]


class IssuerTopic(NamedTuple):
    id: int
    rev: int
    inputs: int


class Unmatched(NamedTuple):
    topics: tuple[int, ...]
    issuers: Mapping[str, IssuerTopic | None]


@dataclass(frozen=True)
class Mark:
    kind: Literal["recommendation", "note", "reviewed"] | None
    author_id: int | None
    dashed: bool
    others: int
    differs: bool = False


@dataclass(frozen=True)
class IssuerMark:
    latest: str
    mark: Mark
    has: bool
    needs: bool


def label_for(case_kind: str | None, *, checked: bool) -> Literal["public", "private"]:
    return "public" if case_kind == "public" or (case_kind is None and checked) else "private"


def _run_order(run: RunRef) -> tuple[bool, str, bool, datetime]:
    instant: datetime | None
    try:
        instant = datetime.fromisoformat(run.published_at or "")
    except ValueError:
        instant = None
    if instant is not None and instant.tzinfo is None:
        instant = None
    return run.as_of is not None, run.as_of or "", instant is not None, instant or _EARLIEST


def issuers(library: Sequence[RunRef]) -> dict[str, Issuer]:
    groups, _ = issuer_groups({run.folder: (run.name, run.issuer_id) for run in library})
    runs: dict[str, list[RunRef]] = defaultdict(list)
    names: dict[str, str] = {}
    # Stable sorting below preserves folder order for equal dates and publication times.
    for run in sorted(library, key=lambda row: row.folder):
        fields = groups[run.folder]
        key = fields["issuerKey"] or f"run:{run.folder}"
        names[key] = fields["issuerHeading"] or run.folder
        runs[key].append(run)
    return {
        key: Issuer(key, names[key], tuple(sorted(members, key=_run_order, reverse=True)))
        for key, members in runs.items()
    }


def issuer_of(folder: str, library: Sequence[RunRef]) -> Issuer:
    for group in issuers(library).values():
        if any(run.folder == folder for run in group.runs):
            return group
    raise KeyError(folder)


def latest_runs(library: Sequence[RunRef]) -> dict[str, str]:
    return {key: group.runs[0].folder for key, group in issuers(library).items()}


def topic_for(issuer_key: str, snap: Snapshot) -> Topic | None:
    return snap.topics.get(issuer_key)


def _recency(row: InputRow | RunMark) -> tuple[str, int]:
    return row.committed_at, row.id if isinstance(row, InputRow) else row.n


def _mark(
    folder: str,
    views: Sequence[InputRow],
    reviews: Sequence[InputRow | RunMark],
    *,
    model_call: ModelCall | None = None,
) -> Mark:
    lead = leading.leading(views)
    if lead is not None:
        by_id = {
            row.id: row
            for row in views
            if row.kind == "recommendation" and row.state == "published" and row.label == "public"
        }
        chosen = by_id[lead.leader.id]
        grade = chosen.grade or ""
        differs = isinstance(direction.compare(grade, model_call), Differs)
        others = {row.author_id for row in chain(views, reviews)} - {chosen.author_id}
        return Mark(
            "recommendation", chosen.author_id, chosen.run_id != folder, len(others), differs
        )
    notes = [row for row in views if row.kind in ("note", "research")]
    fallback = max(notes or reviews, key=_recency, default=None)
    if fallback is None:
        return Mark(None, None, False, 0)
    others = {row.author_id for row in chain(views, reviews)} - {fallback.author_id}
    kind: Literal["note", "reviewed"] = "note" if notes else "reviewed"
    return Mark(kind, fallback.author_id, fallback.run_id != folder, len(others))


def _published_by_topic(snap: Snapshot) -> dict[int, list[InputRow]]:
    by_topic: dict[int, list[InputRow]] = defaultdict(list)
    for row in snap.inputs:
        if row.label == "public" and row.state == "published":
            by_topic[row.topic_id].append(row)
    return by_topic


def _issuer_inputs(key: str, snap: Snapshot, rows: dict[int, list[InputRow]]) -> list[InputRow]:
    topic = topic_for(key, snap)
    return rows.get(topic.id, []) if topic is not None else []


def issuer_marks(
    library: Sequence[RunRef],
    snap: Snapshot,
    *,
    model_calls: Mapping[str, ModelCall | None] | None = None,
) -> dict[str, IssuerMark]:
    published = _published_by_topic(snap)
    result: dict[str, IssuerMark] = {}
    for key, group in issuers(library).items():
        latest = group.runs[0]
        public_run = latest.label == "public"
        rows = _issuer_inputs(key, snap, published)
        views = [row for row in rows if row.kind != "reviewed"]
        reviews = (
            [row for row in rows if row.kind == "reviewed" and row.run_id == latest.folder]
            if public_run
            else []
        )
        has = bool(views)
        needs = (
            not has
            if not public_run
            else not (reviews or any(row.run_id == latest.folder for row in views))
        )
        call = (model_calls or {}).get(latest.folder)
        result[key] = IssuerMark(
            latest.folder, _mark(latest.folder, views, reviews, model_call=call), has, needs
        )
    return result


def run_marks(
    library: Sequence[RunRef],
    snap: Snapshot,
    *,
    model_calls: Mapping[str, ModelCall | None] | None = None,
) -> dict[str, Mark]:
    published = _published_by_topic(snap)
    private_folders = {run.folder for run in library if run.label == "private"}
    private: dict[str, list[RunMark]] = defaultdict(list)
    for mark in snap.run_marks:
        if mark.run_id in private_folders and mark.state == "published":
            private[mark.run_id].append(mark)
    result: dict[str, Mark] = {}
    for key, group in issuers(library).items():
        rows = _issuer_inputs(key, snap, published)
        by_run: dict[str, list[InputRow]] = defaultdict(list)
        for row in rows:
            if row.run_id is not None:
                by_run[row.run_id].append(row)
        for index, run in enumerate(group.runs):
            local = by_run[run.folder]
            views = [row for row in (local if index else rows) if row.kind != "reviewed"]
            reviews: Sequence[InputRow | RunMark] = (
                private[run.folder]
                if run.label == "private"
                else [row for row in local if row.kind == "reviewed"]
            )
            call = (model_calls or {}).get(run.folder)
            result[run.folder] = _mark(run.folder, views, reviews, model_call=call)
    return result


def _is_unmatched_issuer_key(key: str) -> bool:
    try:
        return topic_keys.kind_of(key) == "issuer"
    except topic_keys.TopicRefused:
        _LOG.warning("Skipping refused topic kind in unmatched topics")
        return False
    except ValueError:
        _LOG.warning("Keeping non-conforming legacy topic key in unmatched topics")
        return True


def unmatched(library: Sequence[RunRef], snap: Snapshot) -> Unmatched:
    groups = issuers(library)
    # A topic holding only withdrawn inputs is still held, with a published count of zero.
    counts: Counter[int] = Counter()
    for row in snap.inputs:
        if row.label == "public":
            counts[row.topic_id] += row.state == "published"
    unassigned = sorted(
        topic.id
        for key, topic in snap.topics.items()
        if key not in groups and topic.id in counts and _is_unmatched_issuer_key(key)
    )
    matched: dict[str, IssuerTopic | None] = {}
    for key in groups:
        topic = topic_for(key, snap)
        matched[key] = (
            IssuerTopic(topic.id, topic.rev, counts[topic.id])
            if topic and topic.id in counts
            else None
        )
    return Unmatched(tuple(unassigned), matched)


def has_figures(text: str) -> bool:
    return any(character.isdigit() for character in text)


def initials(name: str) -> str:
    words = name.split()
    return (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper() if words else ""
