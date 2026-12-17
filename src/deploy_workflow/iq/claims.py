"""Evaluate sheet claims and bind the inventory to the sheet's content."""

import hashlib
import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

Status = Literal["sourced", "accepted", "unresolved"]
_EDGE_PUNCTUATION = ".,;:!?()[]\"'"


@dataclass(frozen=True)
class PinnedRun:
    run_id: str
    digest: str


@dataclass(frozen=True)
class SourceRow:
    run_id: str
    digest: str
    issuer: str
    metric: str
    period: str
    unit: str
    value: str


class RowResolver(Protocol):
    def row(self, run: PinnedRun, address: str) -> SourceRow | None: ...


@dataclass(frozen=True)
class Sourced:
    id: str
    run: PinnedRun
    address: str
    issuer: str
    metric: str
    period: str
    unit: str
    value: str


@dataclass(frozen=True)
class Accepted:
    id: str
    statement: str
    accepted_by: int | None


Claim = Sourced | Accepted


@dataclass(frozen=True)
class Policy:
    quantity_words: tuple[str, ...]
    approved: bool


@dataclass(frozen=True)
class Evaluated:
    claim: Claim
    status: Status
    reason: str | None


@dataclass(frozen=True)
class Sheet:
    pinned: PinnedRun | None
    wording: tuple[str, ...]
    claims: tuple[Claim, ...]
    judgement: str

    def __post_init__(self) -> None:
        if not isinstance(self.wording, tuple):
            raise TypeError("Sheet wording must be a tuple")
        if len({claim.id for claim in self.claims}) != len(self.claims):
            raise ValueError("Duplicate claim id")


@dataclass(frozen=True)
class Quantity:
    kind: Literal["digit", "word"]
    text: str
    start: int


@dataclass(frozen=True)
class Ready:
    content_digest: str
    inventory: tuple[Evaluated, ...]


@dataclass(frozen=True)
class Refused:
    reasons: tuple[tuple[str, str], ...]
    inventory: tuple[Evaluated, ...]


def _source_failure(claim: Sourced, pinned: PinnedRun | None, resolver: RowResolver) -> str | None:
    if pinned is None:
        return "no_pinned_run"
    identity = (pinned.run_id, pinned.digest)
    if (claim.run.run_id, claim.run.digest) != identity:
        return "not_pinned_run"
    row = resolver.row(pinned, claim.address)
    if row is None:
        return "row_not_found"
    if (row.run_id, row.digest) != identity:
        return "row_not_in_pinned_run"
    for actual, expected, reason in (
        (row.issuer, claim.issuer, "issuer_mismatch"),
        (row.metric, claim.metric, "metric_mismatch"),
        (row.period, claim.period, "period_mismatch"),
        (row.unit, claim.unit, "unit_mismatch"),
        (row.value, claim.value, "value_mismatch"),
    ):
        if actual != expected:
            return reason
    return None


def evaluate(
    sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver
) -> tuple[Evaluated, ...]:
    """Evaluate each claim in sheet order. Policy approval is checked at sign-off."""
    inventory = []
    for claim in sheet.claims:
        if isinstance(claim, Sourced):
            reason = _source_failure(claim, sheet.pinned, resolver)
            item = Evaluated(claim, "sourced" if reason is None else "unresolved", reason)
        elif isinstance(claim, Accepted):
            if (
                type(claim.accepted_by) is int
                and type(signer_id) is int
                and claim.accepted_by == signer_id
            ):
                item = Evaluated(claim, "accepted", None)
            else:
                item = Evaluated(claim, "unresolved", "not_accepted")
        else:
            raise ValueError("Unsupported claim type")
        inventory.append(item)
    return tuple(inventory)


def _word_quantities(token: str, offset: int, words: set[str]) -> Iterator[Quantity]:
    start = None
    # The space closes a letter run that reaches the end of the token.
    for end, character in enumerate(token + " "):
        if character.isalpha():
            if start is None:
                start = end
        elif start is not None:
            word = token[start:end]
            if word.lower() in words:
                yield Quantity("word", word, offset + start)
            start = None


def quantities_in(text: str, words: Sequence[str]) -> tuple[Quantity, ...]:
    """Find digit-bearing tokens and listed words with offsets in the input text."""
    listed = set(words)
    quantities = []
    for match in re.finditer(r"\S+", text):
        token = match[0]
        if any(character.isdigit() for character in token):
            left_trimmed = token.lstrip(_EDGE_PUNCTUATION)
            start = match.start() + len(token) - len(left_trimmed)
            quantities.append(Quantity("digit", left_trimmed.rstrip(_EDGE_PUNCTUATION), start))
        else:
            quantities.extend(_word_quantities(token, match.start(), listed))
    return tuple(quantities)


def _run_body(run: PinnedRun) -> dict[str, str]:
    return {"run_id": run.run_id, "digest": run.digest}


def _claim_body(claim: Claim) -> dict[str, object]:
    body: dict[str, object]
    if isinstance(claim, Sourced):
        body = {
            "kind": "sourced",
            "run": _run_body(claim.run),
            "address": claim.address,
            "issuer": claim.issuer,
            "metric": claim.metric,
            "period": claim.period,
            "unit": claim.unit,
            "value": claim.value,
        }
    elif isinstance(claim, Accepted):
        body = {"kind": "accepted", "statement": claim.statement, "accepted_by": claim.accepted_by}
    else:
        raise ValueError("Unsupported claim type")
    return {**body, "id": claim.id}


def _canonical_json(body: dict[str, object]) -> str:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)


def content_digest(sheet: Sheet, inventory: Sequence[Evaluated]) -> str:
    """Hash the versioned canonical JSON of an inventory for this exact sheet."""
    items = tuple(inventory)
    if tuple(item.claim for item in items) != sheet.claims or any(
        item.claim is not claim
        and _canonical_json(_claim_body(item.claim)) != _canonical_json(_claim_body(claim))
        for item, claim in zip(items, sheet.claims, strict=True)
    ):
        raise ValueError("Inventory does not match the sheet")
    body: dict[str, object] = {
        "v": 1,
        "pinned": None if sheet.pinned is None else _run_body(sheet.pinned),
        "wording": sheet.wording,
        "judgement": sheet.judgement,
        "inventory": [
            {**_claim_body(item.claim), "status": item.status, "reason": item.reason}
            for item in items
        ],
    }
    return hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()


def _quantity_reasons(
    text: str, words: Sequence[str], digit_code: str, word_code: str
) -> Iterator[tuple[str, str]]:
    for quantity in quantities_in(text, words):
        yield (digit_code if quantity.kind == "digit" else word_code, quantity.text)


def check_sign_off(
    sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver
) -> Ready | Refused:
    """Check approval before resolving claims, then report every refusal in order."""
    if policy.approved is not True:
        return Refused((("owner_decisions_pending", ""),), ())

    inventory = evaluate(sheet, policy, signer_id, resolver)
    reasons = [(item.reason, item.claim.id) for item in inventory if item.reason is not None]
    words = policy.quantity_words
    for text in sheet.wording:
        reasons.extend(
            _quantity_reasons(text, words, "digit_outside_claim", "quantity_outside_claim")
        )
    reasons.extend(
        _quantity_reasons(sheet.judgement, words, "judgement_digit", "judgement_quantity_word")
    )
    if reasons:
        return Refused(tuple(reasons), inventory)
    return Ready(content_digest(sheet, inventory), inventory)
