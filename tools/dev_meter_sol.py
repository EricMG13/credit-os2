"""Verified short-context Standard pricing for metered GPT-6.2 Sol requests."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from tools.dev_meter import Price

MODEL = "gpt-6.2-sol"
MAX_SHORT_INPUT = 272_000
_MODEL = re.compile(r"gpt-6\.2-sol(?:-[0-9]{4}-[0-9]{2}-[0-9]{2})?")
_CACHE_TTL = "30m"
_BILLING_FEATURES = (
    "background",
    "background_options",
    "context_management",
    "prompt_cache_retention",
)


def _breakpoint_allowed(value: object) -> bool:
    if not isinstance(value, dict) or value.keys() - {"mode", "ttl"}:
        return False
    return value.get("mode") == "explicit" and value.get("ttl", _CACHE_TTL) == _CACHE_TTL


def _breakpoints_allowed(value: object) -> bool:
    """Inspect nested input content without consuming the Python call stack."""
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            for name, field in item.items():
                if name == "prompt_cache_breakpoint" and not _breakpoint_allowed(field):
                    return False
                pending.append(field)
        elif isinstance(item, list):
            pending.extend(item)
    return True


def pin_request(body: dict[str, Any], input_bound: int) -> None:
    """Reject unpriced features and pin every cache write to the priced lifetime."""
    if not 0 < input_bound <= MAX_SHORT_INPUT:
        raise ValueError("Sol Standard policy exceeds the priced short-context bound")
    if any(body.get(key) not in (None, False) for key in _BILLING_FEATURES):
        raise ValueError("Sol Standard policy cannot price the requested billing features")
    options = body.get("prompt_cache_options")
    mode = "implicit"
    if options is not None:
        if not isinstance(options, dict) or options.keys() - {"mode", "ttl"}:
            raise ValueError("unsupported Sol Standard cache options")
        mode = options.get("mode", mode)
        if mode not in ("implicit", "explicit") or options.get("ttl", _CACHE_TTL) != _CACHE_TTL:
            raise ValueError("Sol Standard requires a priced 30-minute cache lifetime")
    if not _breakpoints_allowed(body):
        raise ValueError("Sol Standard requires explicit 30-minute cache breakpoints")
    body["prompt_cache_options"] = {"mode": mode, "ttl": _CACHE_TTL}


def _count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _partition(details: object) -> tuple[int, int] | None:
    if not isinstance(details, dict):
        return None
    cached, written = (
        _count(details.get("cached_tokens")),
        _count(details.get("cache_write_tokens")),
    )
    if cached is None or written is None:
        return None
    writes = details.get("cache_write_tokens_details")
    if writes is None:
        return (cached, 0) if written == 0 else None
    if not isinstance(writes, dict) or writes.keys() - {"ttl_30m_tokens", "ttl_12h_tokens"}:
        return None
    if _count(writes.get("ttl_30m_tokens")) != written or _count(writes.get("ttl_12h_tokens")) != 0:
        return None
    return cached, written


@dataclass(frozen=True)
class StandardBilling:
    price: Price
    max_input_tokens: int
    max_output_tokens: int

    def _cost(self, fresh: int, cached: int, written: int, output: int) -> int:
        # Official Standard rates: cache read = 1/20 and 30-minute write = 5/4 of fresh.
        # Integer USD thousandths, with a single ceiling on the aggregate charge.
        numerator = (20 * fresh + cached + 25 * written) * self.price.input_usd_per_million
        numerator += 20 * output * self.price.output_usd_per_million
        denominator = 20 * 1_000_000
        return (numerator + denominator - 1) // denominator

    def maximum(self) -> int:
        return self._cost(0, 0, self.max_input_tokens, self.max_output_tokens)

    def actual(self, response: dict[str, Any]) -> int | None:
        """Cost only with an observed Standard model and a complete, bounded partition."""
        model = response.get("model")
        if not isinstance(model, str) or not _MODEL.fullmatch(model):
            return None
        if response.get("service_tier") != "default":
            return None
        usage = response.get("usage")
        if not isinstance(usage, dict):
            return None
        input_tokens, output_tokens = (
            _count(usage.get("input_tokens")),
            _count(usage.get("output_tokens")),
        )
        if (
            input_tokens is None
            or output_tokens is None
            or input_tokens > self.max_input_tokens
            or output_tokens > self.max_output_tokens
        ):
            return None
        partition = _partition(usage.get("input_tokens_details"))
        if partition is None:
            return None
        cached, written = partition
        fresh = input_tokens - cached - written
        return self._cost(fresh, cached, written, output_tokens) if fresh >= 0 else None
