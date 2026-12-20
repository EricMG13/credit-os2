"""Model probe for instruction compaction: does a module still know its method when its method
files are indexed and read on demand (`tools/instruction_compaction.py`)? Calls a model; this is
a measurement, not a module run, and it reads no issuer source.

    uv run python tools/instruction_compaction.py --prepare SCRATCH_DIR
    uv run python tools/instruction_compaction_probe.py SCRATCH_DIR/instructions OUT_DIR \
        [--modules CP-4,CP-3] [--trials 2] [--model claude-sonnet-5-5] [--effort low]

Per module it asks:

- detail questions, generated once from passages compaction moves behind the index (4 from
  reference files, indexed in both variants; 2 from the first method file, indexed only in `all`),
  saved as OUT_DIR/<module>.probes.json and reused on later runs so variants and models compare;
- the register list: the ids it must write in this transport. The answer key is read from the
  instructions' own text (`required_register_ids` lines, less the ids its Register scope sentence
  cuts and the routing registers), not from production code.

Each module answers with its full instructions, then with each compact variant, which may read
indexed files through a JSON read protocol (`read_method`, 8 reads a round, 5 rounds). A grader at
a fixed effort marks each answer against the passage-derived key. Calls go through the `claude`
CLI on the session's own access; the grader is a model, so its marks are an estimate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.instruction_compaction import (
    SMALL_FILE_BYTES,
    VARIANTS,
    compact,
    read_method,
    split_instructions,
)

MODULES = ("CP-4", "CP-3", "CP-6", "CP-5", "CP-1A", "CP-2A", "CP-0", "CP-2G")
ROUTING = {"CP-0": {"T7", "T8"}, "CP-1A": {"T2D.10"}, "CP-2A": {"T2B.8", "T5.6"}}
MAX_ROUNDS, MAX_READS = 5, 8
GRADER_EFFORT = "medium"
REGISTER_ID = re.compile(r"\b[A-Z][A-Z0-9]*\d[A-Z]*\.\d+[A-Za-z]?\b|\b[TP]\d{1,2}\b(?!\.)")
SCOPE_CUT = re.compile(
    r"Register scope in this transport: do not write (.*?)\. Any figure", re.DOTALL
)
HEADING = re.compile(r"(?m)^#{2,6} .+$")
_MODULE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

QUESTION_WRITER = (
    "Below is one passage from a credit-analysis module's method. Write ONE question that the "
    "module would need this exact passage to answer correctly while doing its job: a specific "
    "rule, threshold, required field or column, ordering, condition or exception. Do not quote "
    "the heading verbatim; describe the topic so the module has to find it. The answer must be "
    'short and checkable. Reply only JSON: {"question": ..., "answer_key": ...}\n\n<passage>\n'
)
ASK = (
    "You are about to run as this module. Before running, answer these questions about what "
    "YOUR instructions require, exactly as they state it. Also list every register id you must "
    "write in this transport (after any Register scope or routing exclusions).\n{protocol}\n\n"
    "Questions:\n{questions}"
)
FULL_PROTOCOL = 'Reply only JSON: {"answers": {qid: answer}, "registers": [ids]}.'
COMPACT_PROTOCOL = (
    'To read indexed method text reply only JSON {"read": [{"section": "M3", "cursor": 0}, ...]} '
    f"(up to {MAX_READS} reads per round, {MAX_ROUNDS} rounds). When done reply only JSON: "
    '{"answers": {qid: answer}, "registers": [ids]}.'
)
GRADER = (
    "Grade each answer against its key (taken verbatim from the method). correct = states the "
    "key's substance; partial = some of it or vague; wrong = contradicts, misses or says not "
    'stated. Reply only JSON {qid: "correct"|"partial"|"wrong"}.\n\n'
)

Caller = Callable[[str, str, str], str]


@dataclass(frozen=True)
class Probe:
    """Where the instructions are, where results go, and how the module is asked."""

    folder: Path
    out: Path
    trials: int
    call: Caller
    effort: str


def _validate_module(module: str) -> str:
    if not module or ".." in module or not _MODULE_NAME.fullmatch(module):
        raise ValueError(f"invalid module name {module!r}")
    return module


def _validate_flag_value(name: str, value: str) -> str:
    if not value or value.startswith("-"):
        raise ValueError(f"invalid {name} {value!r}")
    return value


def parse_modules(raw: str) -> list[str]:
    """Split and validate a comma-separated `--modules` argument against path traversal."""
    modules = [_validate_module(part.strip()) for part in raw.split(",") if part.strip()]
    if not modules:
        raise ValueError("at least one module must be specified")
    return modules


def _cli_result(done: subprocess.CompletedProcess[str]) -> tuple[str | None, str]:
    """Extract the text result from a `claude -p --output-format json` run, or an error."""
    raw_error = done.stderr[-1500:] + done.stdout[-1500:]
    if done.returncode != 0:
        return None, raw_error
    try:
        envelope = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON from claude CLI: {exc}: {done.stdout[-1500:]}"
    if not isinstance(envelope, dict):
        return None, raw_error
    if envelope.get("is_error"):
        err_result = envelope.get("result")
        detail = str(err_result).strip()[:1500] if err_result is not None else ""
        return None, detail or raw_error
    result = envelope.get("result")
    return ("" if result is None else str(result)), ""


def claude_cli(model: str, retries: int = 3) -> Caller:
    """A caller that sends (prompt, system, effort) through `claude -p` with no tools."""
    _validate_flag_value("model", model)
    if retries < 1:
        raise ValueError("retries must be at least 1")

    def call(prompt: str, system: str, effort: str) -> str:
        _validate_flag_value("effort", effort)
        prompt_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", suffix=".txt", delete=False
            ) as handle:
                prompt_path = Path(handle.name)
                handle.write(system)
            command = ["claude", "-p", "--model", model, "--effort", effort, "--tools", ""]
            command += ["--system-prompt-file", str(prompt_path), "--output-format", "json"]
            error = ""
            for attempt in range(retries):
                done = subprocess.run(
                    command,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
                text, error = _cli_result(done)
                if text is not None:
                    return text
                if attempt + 1 < retries:
                    time.sleep(10 * (attempt + 1))
        finally:
            if prompt_path is not None:
                prompt_path.unlink(missing_ok=True)
        raise RuntimeError(error)

    return call


def parse_json(text: str) -> dict[str, Any]:
    """The last complete top-level JSON object in a reply, or {} when there is none. The last one
    wins because a model that corrects itself writes the corrected object after the first."""
    decoder = json.JSONDecoder()
    found: dict[str, Any] = {}
    position = text.find("{")
    while position != -1:
        try:
            value, end = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            position = text.find("{", position + 1)
            continue
        if isinstance(value, dict):
            found = value
        position = text.find("{", end)
    return found


def required_registers(module: str, text: str) -> list[str]:
    """The register ids this module must write, from its instructions' own text."""
    lines = text.splitlines()
    required: set[str] = set()
    for number, line in enumerate(lines):
        if "**required_register_ids**" not in line:
            continue
        follows = "structured below" in line and number + 1 < len(lines)
        required |= set(REGISTER_ID.findall(line + ("\n" + lines[number + 1] if follows else "")))
    cut = {i for found in SCOPE_CUT.findall(text) for i in REGISTER_ID.findall(found)}
    return sorted(required - cut - ROUTING.get(module, set()))


def _draw_key(seed: str, text: str) -> str:
    """A fixed pseudo-random sort key: the sha256 of the seed and the text."""
    return hashlib.sha256(f"{seed}\n{text}".encode()).hexdigest()


def _passages(body: str, seed: str, limit: int) -> list[str]:
    starts = [m.start() for m in HEADING.finditer(body)] + [len(body)]
    found = [body[a:b] for a, b in pairwise(starts)]
    usable = [p for p in found if 500 <= len(p) <= 3000 and re.search(r"\d|`", p)]
    return sorted(usable, key=lambda p: _draw_key(seed, p))[:limit]


def make_probes(module: str, text: str, call: Caller, effort: str) -> list[dict[str, str]]:
    """Detail questions from passages that compaction moves behind the index."""
    seed = f"{module}-probes"
    _, files = split_instructions(text)
    large = [(n, f) for n, f in enumerate(files) if len(f.body.encode()) >= SMALL_FILE_BYTES]
    pool = [(f.name, p, "reference") for n, f in large if n for p in _passages(f.body, seed, 3)]
    pool.sort(key=lambda item: _draw_key(seed, item[1]))
    picked = pool[:4] + [
        (f.name, p, "primary") for n, f in large if not n for p in _passages(f.body, seed, 2)
    ]

    def write(item: tuple[str, str, str]) -> dict[str, str]:
        name, passage, where = item
        reply = parse_json(call(QUESTION_WRITER + passage + "\n</passage>", "", effort))
        question = reply.get("question")
        answer_key = reply.get("answer_key")
        if not isinstance(question, str) or not question.strip():
            return {}
        if not isinstance(answer_key, (str, int, float, bool)):
            return {}
        if isinstance(answer_key, str) and not answer_key.strip():
            return {}
        return {
            "source": name,
            "where": where,
            "passage": passage,
            "question": question,
            "answer_key": str(answer_key),
        }

    with ThreadPoolExecutor(6) as pool_runner:
        probes = [p for p in pool_runner.map(write, picked) if p]
    return [{**p, "id": f"q{n}"} for n, p in enumerate(probes, 1)]


def _parse_reads(reply: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw_read = reply.get("read")
    if isinstance(raw_read, dict):
        return [raw_read]
    if isinstance(raw_read, list):
        return [r for r in raw_read if isinstance(r, dict)][:MAX_READS]
    return []


def answer(
    system: str,
    store: Mapping[str, bytes] | None,
    probes: Sequence[Mapping[str, str]],
    call: Caller,
    effort: str,
) -> tuple[dict[str, Any], str, int, int]:
    """The module's parsed last reply and its raw text, with how many reads it made and how many
    bytes they returned."""
    questions = "\n".join(f"{p['id']}: {p['question']}" for p in probes)
    protocol = COMPACT_PROTOCOL if store is not None else FULL_PROTOCOL
    convo = ASK.format(protocol=protocol, questions=questions)
    reads = read_bytes = 0
    for round_number in range(MAX_ROUNDS + 1):
        last = store is None or round_number == MAX_ROUNDS
        raw = call(
            convo + ("\n\nNo more reads: answer now." if last and store else ""), system, effort
        )
        reply = parse_json(raw)
        if "answers" in reply or last or store is None:
            return reply, raw, reads, read_bytes
        asked = _parse_reads(reply)
        results = [read_method(store, str(r.get("section")), r.get("cursor", 0)) for r in asked]
        reads += len(results)
        read_bytes += sum(len(r.encode()) for r in results)
        body = (
            "\n\n----\n\n".join(results)
            if results
            else 'ERROR: reply with {"read": [{"section": ..., "cursor": 0}]} or {"answers": ...}'
        )
        convo += f"\n\n<assistant>{json.dumps({'read': asked})}</assistant>\n<read_results>\n"
        convo += body + "\n</read_results>"
    return {}, "", reads, read_bytes


def grade(
    probes: Sequence[Mapping[str, str]], answers: Mapping[str, Any], call: Caller
) -> dict[str, Any]:
    """The grader's mark for each detail question."""
    items = [
        {
            "id": p["id"],
            "question": p["question"],
            "key": p["answer_key"],
            "answer": answers.get(p["id"], ""),
        }
        for p in probes
    ]
    return parse_json(call(GRADER + json.dumps(items, indent=1), "", GRADER_EFFORT))


def register_check(truth: Sequence[str], listed: object) -> dict[str, Any]:
    """Which required registers the module named, missed, or added."""
    if isinstance(listed, str):
        raw_text = listed
    elif isinstance(listed, list):
        raw_text = " ".join(map(str, listed))
    else:
        raw_text = ""
    named = set(REGISTER_ID.findall(raw_text))
    expected = set(truth)
    return {"missed": sorted(expected - named), "extra": sorted(named - expected)}


def probe_module(module: str, probe: Probe) -> dict[str, Any]:
    """Every variant and trial for one module, written to OUT/<module>.json."""
    _validate_module(module)
    folder, out, trials, call, effort = (
        probe.folder,
        probe.out,
        probe.trials,
        probe.call,
        probe.effort,
    )
    text = (folder / f"{module}.md").read_text(encoding="utf-8")
    saved = out / f"{module}.probes.json"
    if saved.exists():
        probes = json.loads(saved.read_text(encoding="utf-8"))
    else:
        probes = make_probes(module, text, call, GRADER_EFFORT)
        saved.write_text(json.dumps(probes, indent=1) + "\n", encoding="utf-8")
    truth = required_registers(module, text)
    variants: dict[str, tuple[str, dict[str, bytes] | None]] = {"full": (text, None)}
    variants |= {v: compact(text, v) for v in VARIANTS}

    def one(job: tuple[int, str]) -> dict[str, Any]:
        trial, variant = job
        system, store = variants[variant]
        reply, raw, reads, read_bytes = answer(system, store, probes, call, effort)
        answers = reply.get("answers", {}) if isinstance(reply.get("answers"), dict) else {}
        # A reply with no parsable answers is a transport failure, not a wrong answer: it is kept
        # with its raw text and left out of the totals.
        return {
            "trial": trial,
            "variant": variant,
            "valid": bool(answers),
            **({} if answers else {"raw_reply": raw[:4000]}),
            "answers": answers,
            "marks": grade(probes, answers, call) if answers and probes else {},
            "registers": register_check(truth, reply.get("registers")),
            "reads": reads,
            "read_bytes": read_bytes,
        }

    with ThreadPoolExecutor(6) as runner:
        runs = list(runner.map(one, [(t, v) for t in range(trials) for v in variants]))
    result = {"module": module, "effort": effort, "registers_required": truth, "runs": runs}
    (out / f"{module}.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


def _register_sets(run: Mapping[str, Any]) -> tuple[set[str], set[str]]:
    registers = run.get("registers", {})
    return set(registers.get("missed", ())), set(registers.get("extra", ()))


def _full_register_errors(valid_runs: Sequence[Mapping[str, Any]]) -> tuple[set[str], set[str]]:
    missed: set[str] = set()
    extra: set[str] = set()
    for run in valid_runs:
        if run["variant"] == "full":
            run_missed, run_extra = _register_sets(run)
            missed |= run_missed
            extra |= run_extra
    return missed, extra


def _variant_summary(results: Sequence[Mapping[str, Any]], variant: str) -> str:
    correct = asked = register_errors = read_bytes = runs = invalid = 0
    for result in results:
        valid = [r for r in result["runs"] if r.get("valid", True)]
        invalid += sum(r["variant"] == variant for r in result["runs"]) - sum(
            r["variant"] == variant for r in valid
        )
        full_missed, full_extra = _full_register_errors(valid)
        for run in (r for r in valid if r["variant"] == variant):
            marks = list(run["marks"].values())
            correct += marks.count("correct")
            asked += len(marks)
            runs += 1
            if variant != "full":
                missed, extra = _register_sets(run)
                if (missed - full_missed) or (extra - full_extra):
                    register_errors += 1
            read_bytes += run["read_bytes"]
    return (
        f"{variant:4} correct {correct}/{asked}  register errors {register_errors} runs  "
        f"read {read_bytes // max(runs, 1) // 1024} KB/run  invalid {invalid} runs"
    )


def summary(results: Sequence[Mapping[str, Any]]) -> str:
    """Correct marks, register errors not also made with full instructions, and read volume, over
    valid runs; runs whose reply had no parsable answers are counted separately."""
    return "\n".join(_variant_summary(results, variant) for variant in ("full", *VARIANTS))


def saved_results(out: Path) -> list[dict[str, Any]]:
    """Every module result in OUT, so a partial re-run still summarises the whole set."""
    paths = sorted(p for p in out.glob("*.json") if not p.name.endswith(".probes.json"))
    return [json.loads(p.read_text()) for p in paths]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("folder", type=Path, help="a prepared `instructions` folder")
    parser.add_argument("out", type=Path)
    parser.add_argument("--modules", default=",".join(MODULES))
    parser.add_argument("--trials", type=int, default=2)
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--effort", default="low")
    parser.add_argument("--summary-only", action="store_true", help="summarise OUT; call nothing")
    args = parser.parse_args()
    try:
        modules = parse_modules(args.modules)
        _validate_flag_value("model", args.model)
        _validate_flag_value("effort", args.effort)
    except ValueError as exc:
        parser.error(str(exc))
    args.out.mkdir(parents=True, exist_ok=True)
    if not args.summary_only:
        probe = Probe(args.folder, args.out, args.trials, claude_cli(args.model), args.effort)
        with ThreadPoolExecutor(3) as runner:
            list(runner.map(lambda m: probe_module(m, probe), modules))
    print(summary(saved_results(args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
