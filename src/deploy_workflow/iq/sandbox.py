"""Define the gated sandbox contract and store its outputs as drafts."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from deploy_workflow.iq import drafts, gates
from deploy_workflow.iq.outbound import Label
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.signal_carry import ToolResult

NOT_CHECKED = "Figures below were computed by code in this chat and are not checked."
MAX_SECONDS = 60
MAX_CODE = 65_536

_LOGGER = logging.getLogger(__name__)


class SandboxRefused(ValueError):
    def __init__(self, code: Literal["bad_ask"]) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RunOutput:
    text: str
    files: Mapping[str, bytes]

    def __post_init__(self) -> None:
        if type(self.text) is not str or not isinstance(self.files, Mapping):
            raise SandboxRefused("bad_ask")


@dataclass(frozen=True)
class Limits:
    seconds: int
    output_bytes: int
    network: bool = False

    def __post_init__(self) -> None:
        if type(self.seconds) is not int or not 1 <= self.seconds <= MAX_SECONDS:
            raise ValueError("invalid sandbox duration")
        if type(self.output_bytes) is not int or not 1 <= self.output_bytes <= drafts.MAX_DRAFT:
            raise ValueError("invalid sandbox output limit")
        if self.network is not False:
            raise ValueError("sandbox network must be disabled")


@dataclass(frozen=True)
class Contract:
    limits: Limits

    def __post_init__(self) -> None:
        if type(self.limits) is not Limits:
            raise ValueError("invalid sandbox limits")


def _valid_code(code: object) -> bool:
    if type(code) is not str or not 1 <= len(code) <= MAX_CODE:
        return False
    try:
        return len(code.encode("utf-8")) <= MAX_CODE
    except UnicodeEncodeError:
        return False


@dataclass(frozen=True)
class Request:
    code: str
    inputs: tuple[int, ...]

    def __post_init__(self) -> None:
        if not _valid_code(self.code) or type(self.inputs) is not tuple:
            raise SandboxRefused("bad_ask")
        if any(type(value) is not int or not -(2**63) <= value < 2**63 for value in self.inputs):
            raise SandboxRefused("bad_ask")


def request_of(arguments: object) -> Request:
    if type(arguments) is not dict or any(type(key) is not str for key in arguments):
        raise SandboxRefused("bad_ask")
    if arguments.keys() != {"code", "inputs"}:
        raise SandboxRefused("bad_ask")
    code, inputs = arguments["code"], arguments["inputs"]
    if type(code) is not str or type(inputs) is not list:
        raise SandboxRefused("bad_ask")
    return Request(code, tuple(inputs))


class Runner(Protocol):
    def run(self, code: str, files: Mapping[str, bytes], limits: Limits) -> RunOutput: ...


@dataclass(frozen=True)
class SandboxResult:
    result: ToolResult
    drafts: tuple[drafts.Draft, ...]


def _session_label(place: drafts.Place) -> Label:
    session_id = drafts._session_id(place)
    try:
        if place.db.in_transaction:
            raise drafts.DraftRefused("damaged")
        return drafts._label(place.db, session_id)
    except sqlite3.Error as error:
        error_frames(_LOGGER, "sandbox session read", error)
    raise drafts.DraftRefused("damaged")


def _aware(now: object) -> bool:
    if type(now) is not datetime:
        return False
    try:
        return now.utcoffset() is not None
    except (OverflowError, TypeError, ValueError):
        return False


def _validated_outputs(output: object, limit: int) -> tuple[str, tuple[drafts.NewDraft, ...]]:
    if type(output) is not RunOutput:
        raise SandboxRefused("bad_ask")
    try:
        text_bytes = len(output.text.encode("utf-8"))
    except UnicodeEncodeError:
        raise SandboxRefused("bad_ask") from None
    if text_bytes > limit:
        raise SandboxRefused("bad_ask")
    raw_files = tuple(output.files.items())
    new_drafts = drafts.validate_many(
        drafts.NewDraft(name, content, "sandbox") for name, content in raw_files
    )
    if len({draft.name for draft in new_drafts}) != len(new_drafts):
        raise SandboxRefused("bad_ask")
    if text_bytes + sum(len(draft.content) for draft in new_drafts) > limit:
        raise SandboxRefused("bad_ask")
    return output.text, new_drafts


def handle(
    runner: Runner,
    place: drafts.Place,
    request: Request,
    *,
    contract: Contract,
    now: datetime,
) -> SandboxResult:
    """Run a validated request only through the explicitly supplied runner."""
    gates.require("sandbox")
    if not _aware(now):
        raise SandboxRefused("bad_ask")
    if type(request) is not Request or type(contract) is not Contract:
        raise SandboxRefused("bad_ask")
    if not callable(getattr(runner, "run", None)):
        raise SandboxRefused("bad_ask")

    input_ids = dict.fromkeys(request.inputs)
    resolved = [drafts.read(place, draft_id) for draft_id in input_ids]
    # The original count detects both repeated IDs and distinct IDs with the same name.
    if len({draft.name for draft, _ in resolved}) != len(request.inputs):
        raise SandboxRefused("bad_ask")

    label = _session_label(place)
    if label == "public" and any(draft.label == "private" for draft, _ in resolved):
        raise drafts.Missing
    files = {draft.name: content for draft, content in resolved}
    output = runner.run(request.code, files, contract.limits)
    text, new_drafts = _validated_outputs(output, contract.limits.output_bytes)
    written = drafts.write_many(place, new_drafts, now=now)
    if any(draft.label == "private" for draft in written):
        label = "private"
    # Drafts are session-scoped. The release funnel checks the session's existing sources.
    result = ToolResult(label, f"{NOT_CHECKED}\n\n{text}", (), "sandbox")
    return SandboxResult(result, written)
