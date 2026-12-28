"""V4-O-01: the per-character invisible predicate is evaluated once per distinct character."""

from __future__ import annotations

import pytest

from deploy_vii import business_context, cp4_legal, prose

_ALPHABET = "abcdefghijklmnopqrstuvwxyz\u200bㅤ ."
_TEXT = (_ALPHABET * 20)[:512]


def _count(monkeypatch: pytest.MonkeyPatch, caches: tuple[object, ...]) -> list[int]:
    for cache in caches:
        if hasattr(cache, "cache_clear"):
            cache.cache_clear()
    calls = [0]
    real = prose.is_blank

    def counting(value: str) -> bool:
        calls[0] += 1
        return real(value)

    monkeypatch.setattr(prose, "is_blank", counting)
    return calls


def test_screen_texts_evaluates_predicate_once_per_distinct_character(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert len(_TEXT) == 512 and len(_ALPHABET) == 30
    calls = _count(monkeypatch, (getattr(business_context, "_invisible", None),))
    business_context.screen_texts(_TEXT)
    assert calls[0] <= 2 * len(set(_TEXT))


def test_cp4_visible_evaluates_predicate_once_per_distinct_character(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _count(monkeypatch, (getattr(cp4_legal, "_shown", None),))
    cp4_legal._visible(_TEXT)
    assert calls[0] <= 2 * len(set(_TEXT))


def test_screen_texts_readings_pinned() -> None:
    assert business_context.screen_texts("pri͏ce Weㅤrecommend") == (
        "price Werecommend",
        "pri ce We recommend",
    )


@pytest.mark.parametrize("c", ["a", " ", " ", "\u200b", "ㅤ", "͏", "⁠", "﻿", "\U000e0001", "\n"])
def test_cp4_visible_single_character(c: str) -> None:
    assert cp4_legal._visible(c) == ("" if (not c.isspace() and prose.is_blank(c)) else c)
