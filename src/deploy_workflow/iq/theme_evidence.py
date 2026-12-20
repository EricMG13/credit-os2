"""Evaluate a theme sheet's claims per issuer and apply D1228 to a theme sign-off.

Pure functions over slice 2's claim types (plan Task 15, PD-5, PD-20 to PD-24). Nothing
here parses a period, a value or a name, and nothing logs or puts a claim's text, an
issuer name or a key in an exception message.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from deploy_workflow.iq import claims, theme_sheet

CLAIM_REFUSALS = (
    "claim_repeated",
    "claim_issuer_unknown",
    "claim_issuer_differs",
    "claim_field_invalid",
)
KIND_NOT_STATED = "not stated"
_DIGEST_VERSION = "theme-1"


@dataclass(frozen=True)
class ThemeClaim:
    claim: claims.Claim
    issuer_key: str
    metric: str | None
    period_kind: str | None
    period_end: date | None


@dataclass(frozen=True)
class Keyed:
    issuer: str
    metric: str
    period: str
    unit: str
    value: str
    status: str


@dataclass(frozen=True)
class IssuerPart:
    key: str
    sheet: claims.Sheet
    inventory: tuple[claims.Evaluated, ...]
    stated: tuple[ThemeClaim, ...]


@dataclass(frozen=True)
class ThemeEvaluated:
    parts: tuple[IssuerPart, ...]
    evidence: tuple[theme_sheet.Evidence, ...]


@dataclass(frozen=True)
class ThemeDraft:
    criteria: tuple[theme_sheet.Criterion, ...]
    quarter: theme_sheet.Quarter
    names: tuple[theme_sheet.Name, ...]
    rows: tuple[ThemeClaim, ...]
    order: tuple[str, ...]
    pins: Mapping[str, claims.PinnedRun]
    drawn: tuple[str, ...]
    signed: str
    recorded: str | None


@dataclass(frozen=True)
class ThemeReady:
    content_digest: str
    sheet: theme_sheet.Sheet
    evaluated: ThemeEvaluated


class ClaimSetRefused(Exception):
    """A claim set was refused; `str()` holds the code only."""

    def __init__(self, code: str, keys: tuple[str, ...]) -> None:
        super().__init__(code)
        self.code = code
        self.keys = keys


def _is_two_periods(claim: claims.Claim) -> bool:
    return isinstance(claim, claims.Derived) and len(claim.periods) > 1


def _field_invalid(row: ThemeClaim) -> bool:
    claim = row.claim
    if not isinstance(claim, claims.Sourced | claims.Derived | claims.Accepted):
        return True  # refused here so no slice 2 call ever sees an unsupported claim type
    if row.period_kind is not None and row.period_kind not in theme_sheet.PERIOD_KINDS:
        return True
    if row.period_end is not None and type(row.period_end) is not date:
        return True
    stated_period = row.period_kind is not None or row.period_end is not None
    if stated_period and (isinstance(claim, claims.Accepted) or _is_two_periods(claim)):
        return True
    # An accepted claim has no metric of its own, so a non-empty metric is stated (PD-22,
    # S3C-4); no other claim states one.
    if isinstance(claim, claims.Accepted):
        return type(row.metric) is not str or not row.metric.strip()
    return row.metric is not None


def _issuer_differs(row: ThemeClaim, recorded: str) -> bool:
    claim = row.claim
    return isinstance(claim, claims.Sourced | claims.Derived) and claim.issuer != recorded


def _read_claim_id(row: ThemeClaim) -> tuple[bool, str]:
    """Read claim.id once, returning (is_valid_supported_id, safe_str_key)."""
    claim = row.claim
    raw_id = getattr(claim, "id", None)
    safe_key = raw_id if type(raw_id) is str else ""
    valid = (
        isinstance(claim, claims.Sourced | claims.Derived | claims.Accepted)
        and type(raw_id) is str
        and bool(raw_id.strip())
    )
    return valid, safe_key


def _validated_row_ids(rows: Sequence[ThemeClaim]) -> list[tuple[ThemeClaim, str]]:
    invalid_keys: set[str] = set()
    row_ids: list[tuple[ThemeClaim, str]] = []
    for row in rows:
        valid, claim_id = _read_claim_id(row)
        if valid:
            row_ids.append((row, claim_id))
        else:
            invalid_keys.add(claim_id)
    if invalid_keys:
        raise ClaimSetRefused("claim_field_invalid", tuple(sorted(invalid_keys)))
    return row_ids


def validate(rows: Sequence[ThemeClaim], names: Sequence[theme_sheet.Name]) -> None:
    """Refuse the whole claim set, with every claim id at fault, in PD-21's order."""
    row_ids = _validated_row_ids(rows)
    recorded: dict[str, str] = {}
    for name in names:
        recorded.setdefault(name.key, name.name)
    seen: set[str] = set()
    repeated: set[str] = set()
    for _, claim_id in row_ids:
        (repeated if claim_id in seen else seen).add(claim_id)
    unknown = [(row, claim_id) for row, claim_id in row_ids if row.issuer_key not in recorded]
    known = [(row, claim_id) for row, claim_id in row_ids if row.issuer_key in recorded]
    faults = (
        ("claim_repeated", repeated),
        ("claim_issuer_unknown", {claim_id for _, claim_id in unknown}),
        ("claim_field_invalid", {claim_id for row, claim_id in known if _field_invalid(row)}),
        (
            "claim_issuer_differs",
            {claim_id for row, claim_id in known if _issuer_differs(row, recorded[row.issuer_key])},
        ),
    )
    for code, ids in faults:
        if ids:
            raise ClaimSetRefused(code, tuple(sorted(ids)))


def _keyed(row: ThemeClaim, status: str) -> Keyed:
    claim = row.claim
    key = row.issuer_key
    if isinstance(claim, claims.Sourced):
        return Keyed(key, claim.metric, claim.period, claim.unit, claim.value, status)
    if isinstance(claim, claims.Derived):
        return Keyed(key, claim.metric, "; ".join(claim.periods), claim.unit, claim.result, status)
    if isinstance(claim, claims.Accepted):
        return Keyed(key, row.metric or "", "", "", "", status)
    raise ValueError("Unsupported claim type")


def _evidence_kind(row: ThemeClaim) -> str:
    if _is_two_periods(row.claim):
        return theme_sheet.TWO_PERIODS
    return KIND_NOT_STATED if row.period_kind is None else row.period_kind


def evaluate_theme(  # noqa: PLR0913 - signature fixed by plan Task 15
    rows: Sequence[ThemeClaim],
    names: Sequence[theme_sheet.Name],
    pins: Mapping[str, claims.PinnedRun],
    policy: claims.Policy,
    signer_id: int,
    resolver: claims.RowResolver,
) -> ThemeEvaluated:
    """Evaluate each issuer's claims in its own slice 2 sub-sheet (PD-20)."""
    validate(rows, names)
    parts: list[IssuerPart] = []
    evidence: list[theme_sheet.Evidence] = []
    done: set[str] = set()
    for name in names:
        if name.key in done:  # a repeated name is `build`'s refusal, not evaluated twice
            continue
        done.add(name.key)
        stated = tuple(row for row in rows if row.issuer_key == name.key)
        sub_sheet = claims.Sheet(
            pinned=pins.get(name.key),
            wording=(),
            claims=tuple(row.claim for row in stated),
            judgement="",
        )
        inventory = claims.evaluate(sub_sheet, policy, signer_id, resolver)
        parts.append(IssuerPart(name.key, sub_sheet, inventory, stated))
        evidence.extend(
            theme_sheet.Evidence(
                item.claim.id, _keyed(row, item.status), _evidence_kind(row), row.period_end
            )
            for row, item in zip(stated, inventory, strict=True)
        )
    return ThemeEvaluated(tuple(parts), tuple(evidence))


def _iso(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _stated_by_id(sheet: theme_sheet.Sheet, evaluated: ThemeEvaluated) -> dict[str, ThemeClaim]:
    stated: dict[str, ThemeClaim] = {}
    for part in evaluated.parts:
        for row in part.stated:
            claim_id = getattr(row.claim, "id", None)
            if type(claim_id) is not str or not claim_id.strip():
                raise ValueError("Invalid claim id in evaluated parts")
            if claim_id in stated:
                raise ValueError("Duplicate claim id in evaluated parts")
            stated[claim_id] = row
    for item in sheet.inventory:
        if type(item.claim_id) is not str or item.claim_id not in stated:
            raise ValueError("Sheet inventory claim id missing from evaluated parts")
    return stated


def theme_content_digest(
    sheet: theme_sheet.Sheet, order: Sequence[str], evaluated: ThemeEvaluated
) -> str:
    """Hash PD-20's canonical body; slice 2's own digest is called once per issuer."""
    stated = _stated_by_id(sheet, evaluated)
    ranked_keys = tuple(row.name.key for row in sheet.ranked)
    if ranked_keys != tuple(order):
        raise ValueError("Order does not match the sheet's ranked rows")
    body: dict[str, object] = {
        "v": _DIGEST_VERSION,
        "criteria": [
            [item.metric, item.unit, item.period_kind, item.direction] for item in sheet.criteria
        ],
        "quarter": [sheet.quarter.year, sheet.quarter.quarter],
        "order": list(order),
        "ranked": [
            [row.name.key, row.name.name, [item.claim_id for item in row.evidence]]
            for row in sheet.ranked
        ],
        "unranked": [
            [row.name.key, row.name.name, [[item.criterion, item.code] for item in row.reasons]]
            for row in sheet.unranked
        ],
        "inventory": [
            [
                item.claim_id,
                item.claim.issuer,
                stated[item.claim_id].period_kind,  # PD-20: the stated kind, not the evidence's
                _iso(stated[item.claim_id].period_end),
                item.claim.status,
            ]
            for item in sheet.inventory
        ],
        "issuers": [
            {
                "key": part.key,
                "digest": claims.content_digest(part.sheet, part.inventory),
                "stated": [
                    [
                        row.claim.id,
                        row.metric,
                        row.period_kind,
                        _iso(row.period_end),
                    ]
                    for row in part.stated
                ],
            }
            for part in evaluated.parts
        ],
    }
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _drawn_reasons(draft: ThemeDraft, evaluated: ThemeEvaluated) -> tuple[tuple[str, str], ...]:
    saved = {row.claim.id for row in draft.rows}
    drawn = set(draft.drawn)
    if not drawn <= saved:
        raise ValueError("A drawn claim id is no saved claim's")
    named = set(draft.order)
    return tuple(
        (item.reason, item.claim.id)
        for part in evaluated.parts
        if part.key in named
        for item in part.inventory
        if item.claim.id in drawn and item.reason is not None
    )


SHEET_CHANGED = "sheet_changed"  # PD-27: the evidence moved after the draft the analyst saw


def check_theme_sign_off(
    draft: ThemeDraft, policy: claims.Policy, signer_id: int, resolver: claims.RowResolver
) -> ThemeReady | claims.Refused:
    """Apply PD-24's refusal order exactly; slice 2's `check_sign_off` is not used."""
    if policy.approved is not True:
        return claims.Refused((("owner_decisions_pending", ""),), ())
    if not (  # S3C-6: both must be non-empty text and equal
        isinstance(draft.signed, str)
        and isinstance(draft.recorded, str)
        and draft.signed != ""
        and draft.signed == draft.recorded
    ):
        return claims.Refused((("draft_not_current", ""),), ())
    try:
        evaluated = evaluate_theme(draft.rows, draft.names, draft.pins, policy, signer_id, resolver)
    except ClaimSetRefused:
        # S3C-7: a set that was saved valid no longer validates at signing, so the stored
        # data is at fault. Fixed text: no code, id, name or key leaves this function.
        raise ValueError("The saved claim set no longer validates at signing") from None
    combined = tuple(item for part in evaluated.parts for item in part.inventory)
    reasons = _drawn_reasons(draft, evaluated)
    if reasons:
        return claims.Refused(reasons, combined)
    sheet = theme_sheet.build(
        draft.criteria, draft.quarter, draft.names, evaluated.evidence, draft.order
    )
    missing = tuple(
        ("criterion_without_claim", str(index))
        for index, criterion in enumerate(sheet.criteria)
        if not any(
            item.claim.metric == criterion.metric and item.claim.unit == criterion.unit
            for item in sheet.inventory
        )
    )
    if missing:
        return claims.Refused(missing, combined)
    digest = theme_content_digest(sheet, draft.order, evaluated)
    # PD-27, step 6a: sign the digest the analyst saw, or nothing. Fix-1 item 4: only an exact
    # `str` compared by `str.__eq__` counts, so a text type with its own `__eq__` cannot pass.
    if not (type(draft.signed) is str and str.__eq__(digest, draft.signed) is True):
        return claims.Refused(((SHEET_CHANGED, ""),), ())
    return ThemeReady(digest, sheet, evaluated)
