"""Exact worst-case holds for IQ messages."""

from __future__ import annotations

import decimal
from collections.abc import Callable
from decimal import Decimal

from deploy_workflow.model import pricing

CAP = 8
ALLOWANCE = 2
CONTEXT_HELD = 1_050_000
OUTPUT_HELD = 128_000
DEFAULT_MODEL = "copilot-luna-xhigh"
ALLOWED_IQ_MODELS = (DEFAULT_MODEL,)
MODELS = (
    "copilot-luna-xhigh",
    "copilot-sol-medium",
    "copilot-sol-high",
    "copilot-opus-medium",
    "copilot-opus-high",
)
_EXACT_CONTEXT = decimal.Context(
    prec=decimal.MAX_PREC,
    Emin=decimal.MIN_EMIN,
    Emax=decimal.MAX_EMAX,
    clamp=0,
    traps=[
        decimal.InvalidOperation,
        decimal.DivisionByZero,
        decimal.Overflow,
        decimal.Inexact,
        decimal.Rounded,
    ],
)


class ModelUnavailable(ValueError):
    """The model cannot be priced or admitted."""


def require_admitted_model(config: str) -> None:
    if config not in ALLOWED_IQ_MODELS:
        raise ModelUnavailable("The selected model is not available.")


def _require_model(config: str) -> None:
    if config not in MODELS:
        raise ModelUnavailable("model has no IQ hold price")


def worst_case_call(config: str) -> Decimal:
    """Return the unrounded whole-context and output hold for one request."""
    _require_model(config)
    input_rate, output_rate = pricing.reservation_rates(config)
    with decimal.localcontext(_EXACT_CONTEXT):
        input_cost = (input_rate * CONTEXT_HELD).scaleb(-6)
        output_cost = (output_rate * OUTPUT_HELD).scaleb(-6)
        return input_cost + output_cost


def hold(
    config: str,
    cap: int,
    allowance: int,
    *,
    call: Callable[[str], Decimal] = worst_case_call,
) -> Decimal:
    """Multiply a model's unrounded per-call price by its request bounds."""
    _require_model(config)
    if isinstance(cap, bool) or not isinstance(cap, int):
        raise TypeError("cap must be an integer")
    if isinstance(allowance, bool) or not isinstance(allowance, int):
        raise TypeError("allowance must be an integer")
    if cap < 2 or allowance < 1:
        raise ValueError("cap and allowance are outside their allowed bounds")
    price = call(config)
    if not isinstance(price, Decimal):
        raise TypeError("call price must be a Decimal")
    if not price.is_finite() or price <= 0:
        raise ValueError("call price must be finite and positive")
    with decimal.localcontext(_EXACT_CONTEXT):
        return cap * allowance * price


def ceiling(seat_prompt_tokens: int | None) -> int:
    """Return the lower of the IQ context bound and the seat's prompt limit."""
    if seat_prompt_tokens is None:
        return CONTEXT_HELD
    if isinstance(seat_prompt_tokens, bool) or not isinstance(seat_prompt_tokens, int):
        raise TypeError("seat prompt limit must be an integer")
    if seat_prompt_tokens < 0:
        raise ValueError("seat prompt limit must be non-negative")
    return min(CONTEXT_HELD, seat_prompt_tokens)


def fits(config: str, context_bytes: int, ceiling_tokens: int = CONTEXT_HELD) -> bool:
    """Check the serialized context against the conservative token ceiling."""
    _require_model(config)
    if isinstance(ceiling_tokens, bool) or not isinstance(ceiling_tokens, int):
        raise TypeError("context ceiling must be an integer")
    if ceiling_tokens < 0:
        raise ValueError("context ceiling must be non-negative")
    return pricing.handoff_input_bound(config, context_bytes) <= ceiling_tokens
