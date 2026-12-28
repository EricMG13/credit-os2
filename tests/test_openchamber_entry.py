"""Explicit metered opt-in: off by default, refused when partial, key stays env-only."""

from __future__ import annotations

import pytest

from tools.openchamber_entry import OptIn, current_opt_in, session_identity


def test_opt_in_is_off_by_default() -> None:
    assert current_opt_in({}) is None
    assert current_opt_in({"CREDIT_OS2_METERED": "0"}) is None


def test_partial_opt_in_is_refused_not_guessed() -> None:
    with pytest.raises(ValueError, match="must be '1'"):
        current_opt_in({"CREDIT_OS2_METERED": "yes", "CREDIT_OS2_METERED_RUN": "r"})
    with pytest.raises(ValueError, match="RUN is required"):
        current_opt_in({"CREDIT_OS2_METERED": "1"})
    with pytest.raises(ValueError, match="KEY is required"):
        current_opt_in({"CREDIT_OS2_METERED": "1", "CREDIT_OS2_METERED_RUN": "r"})


def test_full_opt_in_resolves_run_and_key_from_environment() -> None:
    opt_in = current_opt_in(
        {
            "CREDIT_OS2_METERED": "1",
            "CREDIT_OS2_METERED_RUN": "run-a",
            "CREDIT_OS2_METERED_KEY": "sk-launcher",
        }
    )
    assert isinstance(opt_in, OptIn) and opt_in.enabled
    assert opt_in.run == "run-a" and opt_in.key == "sk-launcher"


def test_session_identity_never_carries_a_key_or_prompt() -> None:
    identity = session_identity("openchamber", "local")
    assert identity == {"client": "openchamber", "environment": "local", "metered": "responses-v1"}
    assert "key" not in identity and "sk-" not in " ".join(identity.values())
