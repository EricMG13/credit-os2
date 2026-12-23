"""Shared handoff task contract, headings, and request fingerprint (Layer 5)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, astuple, dataclass, field
from types import MappingProxyType

from deploy_vii.contracts import Contract, Hash, Identifier, Run
from deploy_vii.registry import is_audit_id, is_layer_audit_id
from deploy_workflow.valuation_engine.dtos import ReadinessBlocker

HEADINGS = ("Request", "Sources", "Findings", "Calculations", "Gaps", "Next module")
AUDIT_MARKER = "CP-5 per-module audit contract v1"
LAYER_AUDIT_MARKER = "CP-5 layer audit contract v1"
SIGNAL_AUTHORITY_NOTE = ".signal_authority.json"
LEGACY_RESUME_ORIGINS_VARIABLE = "DEPLOY_WORKFLOW_LEGACY_RESUME_ORIGINS"
_BLOCKERS_FIELD = "readiness_blockers"
_BLOCKERS_FRONT_MATTER = re.compile(r"readiness_blockers[ \t]*:[ \t]*(.*)")
_BLOCKER_ID_SEPARATOR = re.compile(r"[\s_-]+")


class ReadinessBlockersAbsent(ValueError):
    """The handoff did not record a readiness_blockers field."""


def _front_matter_blockers(text: str) -> str | None:
    """Read a single-line JSON value from the root of leading Markdown front matter."""
    lines = iter(text.replace("\r\n", "\n").split("\n"))
    if next(lines).rstrip() != "---":
        return None
    payload = None
    for line in lines:
        if line.rstrip() == "---":
            return payload
        if match := _BLOCKERS_FRONT_MATTER.fullmatch(line):
            if payload is not None:
                raise ValueError("readiness_blockers is written more than once")
            payload = match[1]
    if payload is not None:
        raise ValueError("The readiness_blockers front matter must close with ---")
    return None


def _unique_blocker_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate readiness_blockers JSON key: {key!r}")
        result[key] = value
    return result


def parse_readiness_blockers(text: str, *, required: bool = False) -> tuple[ReadinessBlocker, ...]:
    """Read blockers from handoff front matter or standalone JSON (object or array).

    Set required to distinguish a legacy handoff with no field from an explicit empty array.
    A malformed field raises even when the field is optional.
    """
    source = text.lstrip("\ufeff").lstrip()
    absent = object()
    data: object
    if source.startswith(("{", "[")):
        data = json.loads(source, object_pairs_hook=_unique_blocker_keys)
        if isinstance(data, dict):
            data = data.get(_BLOCKERS_FIELD, absent)
    else:
        payload = _front_matter_blockers(source)
        data = absent
        if payload is not None:
            data = json.loads(payload, object_pairs_hook=_unique_blocker_keys)
    if data is absent:
        if required:
            raise ReadinessBlockersAbsent("The handoff has no readiness_blockers field")
        return ()
    if not isinstance(data, list):
        raise ValueError("readiness_blockers must be a JSON array")
    return tuple(ReadinessBlocker.from_dict(row) for row in data)


def deduplicate_readiness_blockers(
    blockers: Iterable[ReadinessBlocker],
) -> tuple[ReadinessBlocker, ...]:
    """Keep the first report at the worst severity, in first-seen ID order."""
    deduped: dict[str, ReadinessBlocker] = {}
    for blocker in blockers:
        key = _BLOCKER_ID_SEPARATOR.sub("-", blocker.id.strip().casefold())
        existing = deduped.get(key)
        if existing is None or (
            existing.severity == "conditional" and blocker.severity == "blocking"
        ):
            deduped[key] = blocker
    return tuple(deduped.values())


def is_layer_audit_task(module_id: str, instructions: bytes) -> bool:
    """Whether a layer audit task carries its versioned contract marker."""
    return is_layer_audit_id(module_id) and LAYER_AUDIT_MARKER in instructions.decode(
        "utf-8", errors="replace"
    )


def is_audit_task(module_id: str, instructions: bytes) -> bool:
    """Whether the CP-5 audit id matches the versioned contract marker."""
    return is_layer_audit_task(module_id, instructions) or (
        is_audit_id(module_id)
        and not is_layer_audit_id(module_id)
        and AUDIT_MARKER in instructions.decode("utf-8", errors="replace")
    )


class LegacySignalOrigin(Contract):
    """The original approval's exact non-Signal attempt accepted for a Resume."""

    run_id: Identifier
    fingerprint: Hash
    request_sha256: Hash
    response_sha256: Hash
    review_sha256: Hash


class SignalAuthorityRevoked(RuntimeError):
    """Primary fail-closed stop when admitted Signal authority or excerpt sharing is revoked."""


@dataclass(frozen=True)
class AdmittedSignalItem:
    """Provenance and epoch binding for one admitted Signal source."""

    source_id: int
    source_kind: str
    source_url: str
    used_excerpt: bool
    ai_epoch: int
    excerpt_epoch: int


@dataclass(frozen=True)
class AdmittedSignalSet:
    """Canonical deduplicated set of admitted Signal sources for one store."""

    signal_store_id: str | None = None
    items: tuple[AdmittedSignalItem, ...] = ()

    def with_items(
        self, extra: Iterable[AdmittedSignalItem], *, signal_store_id: str | None = None
    ) -> AdmittedSignalSet:
        extra_items = tuple(extra)
        self_sid = s.strip() if isinstance(s := self.signal_store_id, str) and s.strip() else None
        other_sid = s.strip() if isinstance(s := signal_store_id, str) and s.strip() else None
        if (self.items and self_sid is None) or (extra_items and other_sid is None):
            raise SignalAuthorityRevoked("signal_store_id_mismatch")
        if self_sid is not None and other_sid is not None and self_sid != other_sid:
            raise SignalAuthorityRevoked("signal_store_id_mismatch")
        resolved = self_sid if self_sid is not None else other_sid
        merged = tuple(sorted({*self.items, *extra_items}, key=astuple))
        return AdmittedSignalSet(signal_store_id=resolved, items=merged)

    def add(
        self, item: AdmittedSignalItem, *, signal_store_id: str | None = None
    ) -> AdmittedSignalSet:
        return self.with_items((item,), signal_store_id=signal_store_id)

    def union(self, other: AdmittedSignalSet) -> AdmittedSignalSet:
        return self.with_items(other.items, signal_store_id=other.signal_store_id)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": "signal_authority/1",
            "signal_store_id": self.signal_store_id,
            "items": [asdict(item) for item in sorted(self.items, key=astuple)],
        }

    def to_bytes(self) -> bytes:
        return json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")

    @classmethod
    def from_dict(cls, data: object) -> AdmittedSignalSet:
        if not isinstance(data, Mapping) or data.get("schema") != "signal_authority/1":
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
        sid = data.get("signal_store_id")
        if sid is not None and (not isinstance(sid, str) or not sid.strip()):
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
        keys = frozenset(
            {"source_id", "source_kind", "source_url", "used_excerpt", "ai_epoch", "excerpt_epoch"}
        )
        parsed: list[AdmittedSignalItem] = []
        for entry in raw_items:
            if not isinstance(entry, Mapping) or set(entry) != keys:
                raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
            src_id, src_kind = entry["source_id"], entry["source_kind"]
            src_url, used_ex = entry["source_url"], entry["used_excerpt"]
            ai_ep, ex_ep = entry["ai_epoch"], entry["excerpt_epoch"]
            ints_ok = all(
                not isinstance(v, bool) and isinstance(v, int) and v >= 1
                for v in (src_id, ai_ep, ex_ep)
            )
            strs_ok = (
                isinstance(src_kind, str) and bool(src_kind.strip()) and isinstance(src_url, str)
            )
            if not (ints_ok and strs_ok and isinstance(used_ex, bool)):
                raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
            parsed.append(AdmittedSignalItem(src_id, src_kind, src_url, used_ex, ai_ep, ex_ep))
        return cls().with_items(parsed, signal_store_id=sid)

    @classmethod
    def from_bytes(cls, raw: bytes) -> AdmittedSignalSet:
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
        return cls.from_dict(obj)


SignalAuthorityVerifier = Callable[[AdmittedSignalSet], None]


def verify_admitted_signal(
    admitted: AdmittedSignalSet, verifier: SignalAuthorityVerifier | None
) -> None:
    if admitted.items:
        if verifier is None:
            raise SignalAuthorityRevoked("signal_authority_verifier_missing")
        verifier(admitted)


def _proceed() -> None:
    """Nothing stops a module that runs alone."""


def _unheard(error: Exception) -> None:
    """Nobody waits to hear of the failure of a module that runs alone: it is raised."""


def _admitted_unheard(admitted: AdmittedSignalSet) -> None:
    """Nobody keeps the Signal set a module admits as it runs: its own checks read it."""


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
    # The handoffs of this module's upstream chain (the modules it reads from, and those they read
    # from, transitively), in plan order, at every width (rule R3, ``cpos.check_reads``): read by
    # the checker alone (prose check 7), so it is not in the request fingerprint. Reading it
    # never waits.
    accepted: Mapping[str, bytes] = MappingProxyType({})
    # Raises ``ModuleHalted`` once the launch can no longer accept this module; the executor asks
    # before each paid exchange, so a module in flight stops at its next call.
    proceed: Callable[[], None] = _proceed
    # Called by the executor the moment this module's run is known to have failed: when a
    # reply is known bad, before the settlement and the log are written, and again with the
    # failure raised, before the session is drained. With modules in flight at once, nothing
    # starts after it. Only a revocation or a call that stopped the ledger also halts the modules
    # in flight; after a plain failure they finish and are accepted.
    failed: Callable[[Exception], None] = _unheard
    # Called with the module's whole admitted set each time the run admits Signal items, before the
    # content is used: the launch must know the set of a module that is halted before acceptance.
    # Runtime only, never fingerprinted.
    on_admitted_signal: Callable[[AdmittedSignalSet], None] = field(
        default=_admitted_unheard, repr=False, compare=False
    )
    # CP-8 reserves room for the assembled longitudinal pack before sending its first turn.
    first_turn_source: str | None = None
    # The issues an earlier check gave the response under check (empty: it accepted it), None
    # when it was never judged. A rule for newly written answers is repeated on a recheck only
    # where it was given then. Read by the checker alone: not in the fingerprint.
    prior_issues: tuple[str, ...] | None = None
    admitted_signal: AdmittedSignalSet = AdmittedSignalSet()
    protected_prose: tuple[str, ...] = ()
    run_local_filenames: tuple[str, ...] = ()
    withheld_vendor_prose: tuple[str, ...] = ()
    # Pinned PDF extract digests for the raw sources in this request.
    source_text_pins: Mapping[str, str] = MappingProxyType({})
    # Resolved by CP-OS for this task. Runtime only, never fingerprinted.
    signal_authority_verifier: SignalAuthorityVerifier | None = field(
        default=None, repr=False, compare=False
    )
    persistence: Callable[[], AbstractContextManager[None]] = field(
        default=nullcontext, repr=False, compare=False
    )

    def retain[T, **P](self, write: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs) -> T:
        """Run one artifact write under the launch's revocation barrier."""
        with self.persistence():
            return write(*args, **kwargs)

    def signal_verifier(
        self, fallback: SignalAuthorityVerifier | None
    ) -> SignalAuthorityVerifier | None:
        return (
            self.signal_authority_verifier
            if self.signal_authority_verifier is not None
            else fallback
        )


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
