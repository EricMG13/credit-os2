"""Advisory issuer matches for existing Signal story batches, never membership changes."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from deploy_workflow.signal import ai_labels
from deploy_workflow.signal.store import FILING, MARKET

SWITCH = "CREDIT_OS_SIGNAL_ISSUER_CHECK"
HEADER = "issuer_check_public:"
Scope = tuple[tuple[str, tuple[str, ...]], ...]


def scope(lines: Iterable[str]) -> Scope:
    """A single header containing explicit public names and approved literal phrases."""
    rows = [line.removeprefix(HEADER).strip() for line in lines if line.startswith(HEADER)]
    if len(rows) != 1 or len(rows[0]) > 16_384:
        return ()
    obj = ai_labels.load_object(rows[0])
    if not obj or len(obj) > 100:
        return ()
    if not all(_public_text(name) and _phrases(values) for name, values in obj.items()):
        return ()
    return tuple(sorted((name, tuple(sorted(values))) for name, values in obj.items()))


def _public_text(value: object) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= 120
        and value == value.strip()
        and ai_labels.plain(value)
        and any(ch.isalnum() for ch in value)
    )


def _phrases(values: object) -> bool:
    return isinstance(values, list) and 0 < len(values) <= 9 and all(map(_public_text, values))


@dataclass(frozen=True)
class Candidate:
    issuer: int
    revision: int
    opaque_id: str
    name: str
    phrase: str

    def wire(self) -> dict[str, str]:
        return {"id": self.opaque_id, "name": self.name, "phrase": self.phrase}


def _literal(approved: Iterable[str], texts: Sequence[str]) -> str | None:
    for phrase in sorted(approved, key=lambda item: (-len(item), item)):
        lowered_phrase = phrase.lower()
        # A rejected match must not hide a valid occurrence that overlaps it.
        pattern = re.compile(rf"(?<!\w)(?=({re.escape(phrase)})(?!\w))", re.IGNORECASE)
        for text in texts:
            for match in pattern.finditer(text):
                matched_phrase = match.group(1)
                if matched_phrase.lower() == lowered_phrase:
                    return matched_phrase
    return None


def candidates(
    db: sqlite3.Connection, allowed: Scope, texts: dict[int, tuple[str, str]], nonce: str
) -> dict[int, list[Candidate]]:
    """Read only existing text links and select at most six approved issuers per story."""
    if not allowed or not texts:
        return {}
    marks = ",".join("?" for _ in texts)
    rows = db.execute(
        f"""SELECT l.story_id, i.id, i.name, i.aliases, i.match_revision
              FROM issuer_stories l JOIN issuers i ON i.id=l.issuer_id
              JOIN stories s ON s.id=l.story_id JOIN sources src ON src.id=s.source_id
             WHERE l.story_id IN ({marks}) AND src.kind NOT IN (?,?)""",
        (*texts, FILING, MARKET),
    ).fetchall()
    rules = dict(allowed)
    result: dict[int, list[Candidate]] = {}
    number = 0
    for row in sorted(rows, key=lambda item: (str(item["name"]).casefold(), int(item["id"]))):
        sid, name = int(row["story_id"]), str(row["name"])
        if name not in rules or len(result.get(sid, ())) >= 6:
            continue
        known = {name, *json.loads(row["aliases"])}
        phrase = _literal(known.intersection(rules[name]), texts[sid])
        if phrase is not None:
            number += 1
            token = f"m-{nonce}-{number}"
            result.setdefault(sid, []).append(
                Candidate(int(row["id"]), int(row["match_revision"]), token, name, phrase)
            )
    return result


Matches = dict[int, list[Candidate]]
Verdicts = dict[int, list[tuple[Candidate, bool]]]
Labels = dict[int, ai_labels.Label | None]


def decode(text: str, ids: Sequence[int], sent: Matches) -> tuple[Labels | None, Verdicts]:
    if not sent:
        return ai_labels.read_labels(text, ids), {}
    body = ai_labels.load_object(text)
    if body is None or set(body) != {"stories"} or not isinstance(body["stories"], list):
        return None, {}
    entries: list[Any] = []
    extensions: dict[str, object] = {}
    for entry in body["stories"]:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            extensions[entry["id"]] = entry.get("about")
            entries.append({key: value for key, value in entry.items() if key != "about"})
        else:
            entries.append(entry)
    labels = ai_labels.labels_from_entries(entries, ids)
    verdicts: Verdicts = {}
    for sid, offered in sent.items():
        if labels[sid] is not None:
            verdict = _verdict(extensions.get(str(sid)), offered)
            if verdict is not None:
                verdicts[sid] = verdict
    return labels, verdicts


def _verdict(value: object, candidates: list[Candidate]) -> list[tuple[Candidate, bool]] | None:
    if not isinstance(value, list) or len(value) > len(candidates):
        return None
    if not all(isinstance(item, str) for item in value):
        return None
    ids = set(value)
    if len(ids) != len(value) or not ids <= {item.opaque_id for item in candidates}:
        return None
    return [(item, item.opaque_id in ids) for item in candidates]


def store(
    db: sqlite3.Connection,
    sid: int,
    verdicts: list[tuple[Candidate, bool]],
    config: str,
    stamp: str,
) -> None:
    db.executemany(
        """INSERT INTO issuer_story_ai(issuer_id,story_id,about,config_id,written_at)
           SELECT i.id,l.story_id,?,?,? FROM issuers i JOIN issuer_stories l ON l.issuer_id=i.id
           WHERE i.id=? AND i.match_revision=? AND l.story_id=?""",
        [(int(about), config, stamp, item.issuer, item.revision, sid) for item, about in verdicts],
    )


def doubts(db: sqlite3.Connection, ids: Sequence[int]) -> set[tuple[int, int]]:
    result: set[tuple[int, int]] = set()
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        marks = ",".join("?" for _ in part)
        rows = db.execute(
            f"""SELECT story_id,issuer_id FROM issuer_story_ai
                WHERE about=0 AND story_id IN ({marks})""",
            part,
        )
        result.update((int(row["story_id"]), int(row["issuer_id"])) for row in rows)
    return result


def counts(db: sqlite3.Connection) -> dict[int, dict[str, int]]:
    rows = db.execute(
        """SELECT a.issuer_id,count(*) AS checked,sum(1-a.about) AS doubted
           FROM issuer_story_ai a JOIN issuer_stories l USING(issuer_id,story_id)
           GROUP BY a.issuer_id"""
    )
    return {
        int(row["issuer_id"]): {"checked": int(row["checked"]), "doubted": int(row["doubted"])}
        for row in rows
    }
