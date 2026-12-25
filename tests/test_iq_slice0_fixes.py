"""Regression tests for IQ slice 0 backend hardening fixes (B08-07, B08-14)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import pytest

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq.store import InputRow
from react_frontend import iq


def _viewer(names: dict[int, str]) -> iq._View:
    account = Account(1, "k", "A", "a@x", None, None, "analyst", datetime.now(UTC), False)
    return iq._View(account=account, names=names, folders=frozenset({"P2"}), folder="P2")


def test_author_missing_account_returns_fallback_and_logs_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="react_frontend.iq"):
        author = iq._author(999, _viewer({1: "Analyst A"}))
    assert author == {"name": "Former account", "initials": "FA"}
    assert "999" in caplog.text


def test_published_suppresses_figures_unchecked_on_reviewed_rows() -> None:
    row = InputRow(
        7,
        1,
        "reviewed",
        1,
        "Legacy 6.2x",
        "P2",
        "2025-09-30",
        "d" * 64,
        "public",
        "public",
        "published",
        "2026-12-17T09:00:00Z",
        1,
        None,
        None,
        None,
    )
    assert iq._published(row, _viewer({1: "Analyst A"}))["figuresUnchecked"] is False
