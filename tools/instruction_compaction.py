"""Offline instruction compaction: what each module's first prompt would weigh if its method files
were indexed and read on demand, the way `compact-v1` already sends CP-3, CP-5 and CP-6 their
upstream handoffs. No provider call, no network; nothing here changes what a run sends.

    uv run python tools/instruction_compaction.py --prepare SCRATCH_DIR
    uv run python tools/instruction_compaction.py DIR [--json sizes.json]

`--prepare` builds the deep pathway's instructions offline (`cp1_check_proof.prepare_pathway`) and
measures them; DIR is any prepared run's `instructions` folder. Two variants:

- `refs`: the head, the first method file (the module's SKILL.md or own method) and every method
  file under 4 KiB stay inline; the other method files are indexed.
- `all`: the head and every method file under 4 KiB stay inline; every larger one is indexed.

An indexed file is listed with its sha256, size and headings at exact UTF-8 byte offsets
(`handoff_transport.heading_manifest`) and read back verbatim in 10 KiB chunks (`read_method`), never
summarised. Token counts are an ESTIMATE from bytes (`BYTES_PER_TOKEN_ESTIMATE`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from deploy_workflow.method_specs import without_notes
from deploy_workflow.model.copilot import prompt_tokens_estimate
from deploy_workflow.model.handoff_transport import (
    MAX_INDEXED_HEADINGS,
    heading_manifest,
    read_handoff,
)
from deploy_workflow.owners.cpos_launch_prompts import METHOD_MARK

VARIANTS = ("refs", "all")
SMALL_FILE_BYTES = 4096
PATHWAY = "deep_credit_assessment"
SENT_FILE = re.compile(r"^=== (.+?) sha256 ([0-9a-f]{64}) ===\n", re.MULTILINE)
COMPACT_RULE = (
    "\n\nCompact method transport: large method files are not inlined. `Method index` lists each "
    "one with its sha256, size and headings with exact byte offsets. The method still binds in "
    "full: before you rely on, skip or finish any step, register, schema, threshold or check that "
    "an indexed file governs, read its exact text with read_method(section, cursor) at the heading "
    "offset and follow next_cursor as needed. Do not reconstruct indexed text from memory.\n"
)


@dataclass(frozen=True)
class MethodFile:
    """One `=== name sha256 hex ===` method file as the instructions carry it."""

    name: str
    header: str
    body: str


def split_instructions(text: str) -> tuple[str, list[MethodFile]]:
    """The head (everything up to the method mark) and the method files, in instruction order."""
    head, mark, method = text.partition(METHOD_MARK)
    if not mark:
        raise ValueError("instructions carry no method mark")
    method = without_notes(method)
    found = list(SENT_FILE.finditer(method))
    files = []
    for index, match in enumerate(found):
        end = found[index + 1].start() if index + 1 < len(found) else len(method)
        files.append(MethodFile(match.group(1), match.group(0), method[match.end() : end]))
    return head + mark, files


def compact(text: str, variant: str) -> tuple[str, dict[str, bytes]]:
    """The compacted instructions and the indexed files they can read, keyed by section id."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}")
    head, files = split_instructions(text)
    method_block = text.partition(METHOD_MARK)[2]
    clean_len = len(without_notes(method_block))
    notes = method_block[clean_len:]
    inline: list[str] = []
    index: list[dict[str, object]] = []
    store: dict[str, bytes] = {}
    for number, sent in enumerate(files):
        raw = sent.body.encode()
        if len(raw) < SMALL_FILE_BYTES or (variant == "refs" and number == 0):
            inline.append(sent.header + sent.body)
            continue
        section = f"M{number}"
        store[section] = raw
        headings, heading_count = heading_manifest(raw)
        index.append(
            {
                "section": section,
                "name": sent.name,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "headings": headings,
                "heading_count": heading_count,
                "headings_truncated": heading_count > MAX_INDEXED_HEADINGS,
            }
        )
    if not index:
        return text, {}
    listing = json.dumps(index, separators=(",", ":"))
    body = "".join(inline) + "\n\nMethod index (read with read_method):\n" + listing
    if notes:
        body += "\n" + notes
    return head.removesuffix(METHOD_MARK) + COMPACT_RULE + METHOD_MARK + body, store


def read_method(store: Mapping[str, bytes], section: str, cursor: int) -> str:
    """One bounded verbatim chunk of an indexed method file (`read_handoff` semantics)."""
    if section not in store:
        return "ERROR: section is not an indexed method file"
    result = read_handoff(store, section, cursor)
    if result.startswith("ERROR:"):
        return result.replace("this handoff", "this method file", 1)
    if result.startswith("producer: "):
        return "section: " + result.removeprefix("producer: ")
    return result


def measure_folder(folder: Path) -> dict[str, dict[str, int]]:
    """Estimated tokens per module: full instructions and each variant's first-prompt text."""
    rows: dict[str, dict[str, int]] = {}
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        row = {"full": prompt_tokens_estimate(len(text.encode()))}
        for variant in VARIANTS:
            row[variant] = prompt_tokens_estimate(len(compact(text, variant)[0].encode()))
        rows[path.stem] = row
    return rows


def table(rows: Mapping[str, Mapping[str, int]]) -> str:
    """Largest module first, with each variant's saving against the full instructions."""
    lines = [f"{'module':7} {'full':>8} {'refs':>8} {'save':>5} {'all':>8} {'save':>5}"]
    totals = dict.fromkeys(("full", *VARIANTS), 0)
    for module, row in sorted(rows.items(), key=lambda item: -item[1]["full"]):
        for key in totals:
            totals[key] += row[key]
        lines.append(_line(module, row))
    lines.append(_line("TOTAL", totals))
    return "\n".join(lines)


def _line(name: str, row: Mapping[str, int]) -> str:
    full = row["full"]
    saves = [
        f"{row[v]:>8,} {1 - row[v] / full:>5.0%}" if full else f"{row[v]:>8,}   n/a"
        for v in VARIANTS
    ]
    return f"{name:7} {full:>8,} " + " ".join(saves)


def prepare(scratch: Path) -> Path:
    """The deep pathway's instructions, prepared offline on the synthetic issuer."""
    from tools.cp1_check_proof import prepare_pathway

    work, prepared = prepare_pathway(scratch, PATHWAY)
    folder = scratch / "instructions"
    folder.mkdir(parents=True, exist_ok=True)
    for module, spec in prepared.plan.instructions.items():
        (folder / f"{module}.md").write_bytes((work / "out" / spec.path).read_bytes())
    return folder


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("folder", nargs="?", type=Path, help="a prepared `instructions` folder")
    parser.add_argument("--prepare", type=Path, metavar="SCRATCH_DIR")
    parser.add_argument("--json", type=Path, help="also write the measures here")
    args = parser.parse_args()
    if (args.folder is None) == (args.prepare is None):
        parser.error("give either DIR or --prepare SCRATCH_DIR")
    folder = prepare(args.prepare.resolve()) if args.prepare else args.folder
    rows = measure_folder(folder)
    print(table(rows))
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
