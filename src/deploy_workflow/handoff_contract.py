"""Shared handoff task contract, headings, and request fingerprint (Layer 5)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from deploy_vii.contracts import Run

HEADINGS = ("Request", "Sources", "Findings", "Calculations", "Gaps", "Next module")


def _proceed() -> None:
    """Nothing stops a module that runs alone."""


def _unheard(error: Exception) -> None:
    """Nobody waits to hear of the failure of a module that runs alone: it is raised."""


@dataclass(frozen=True)
class HandoffTask:
    """Exact local model inputs; bytes and mapping proxies prevent in-place edits."""

    run: Run
    module_id: str
    instructions: bytes
    sources: Mapping[str, bytes]
    handoffs: Mapping[str, bytes]
    attempt: int
    feedback: tuple[str, ...]
    draft: bytes | None = None  # Explicit targeted repair; never automatic retry of a sent call.
    # Every handoff accepted so far in the run: read by the checker alone (prose check 7), so it
    # is not in the request fingerprint. With modules in flight at once it is still every module
    # the plan lists before this one (``_Before``): reading it waits for them.
    accepted: Mapping[str, bytes] = MappingProxyType({})
    # Raises ``ModuleHalted`` once the launch can no longer accept this module; the executor asks
    # before each paid exchange, so a module in flight stops at its next call.
    proceed: Callable[[], None] = _proceed
    # Called by the executor the moment this module's run is known to have failed: when a
    # reply is known bad, before the settlement and the log are written, and again with the
    # failure raised, before the session is drained. With modules in flight at once, nothing
    # starts after it and no module after this one sends another call.
    failed: Callable[[Exception], None] = _unheard
    # CP-8 reserves room for the assembled longitudinal pack before sending its first turn.
    first_turn_source: str | None = None
    # The issues an earlier check gave the response under check (empty: it accepted it), None
    # when it was never judged. A rule for newly written answers is repeated on a recheck only
    # where it was given then. Read by the checker alone: not in the fingerprint.
    prior_issues: tuple[str, ...] | None = None


def _checked_handoff(
    task: HandoffTask,
    response: bytes,
    check: Callable[[HandoffTask, bytes], tuple[str, ...]],
) -> tuple[str, ...]:
    try:
        text = response.decode("utf-8")
    except UnicodeDecodeError:
        return ("The response must be UTF-8 Markdown.",)
    actual = tuple(line[3:] for line in text.splitlines() if line.startswith("## "))
    if actual != HEADINGS:
        return (
            "Use exactly these six H2 headings, once in this order: "
            + "; ".join("## " + heading for heading in HEADINGS)
            + ". All subsections must use ### or deeper, never ##. "
            + f"Received H2 headings: {actual!r}.",
        )
    issues = check(task, response)
    if type(issues) is not tuple or any(not isinstance(x, str) or not x.strip() for x in issues):
        raise ValueError("cpos_check: verifier must return a tuple of nonempty issue strings")
    return issues


def request_fingerprint(inputs: Mapping[str, object]) -> str:
    """The name of a module's request folder: the sha256 of everything the request was given,
    instructions included. Each ``<n>.request.json`` there holds these inputs plus its attempt and
    feedback, so a reader can check that the folder still holds what it was named for."""
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
