"""ANALYTICAL-Q-013-r4: `U.S$` is US dollars, not Singapore dollars."""

from __future__ import annotations

import pytest

from deploy_workflow.statement_compose import _currency_matches


@pytest.mark.parametrize("text", ["(in U.S$ millions)", "U.S.$ millions", "US$ millions"])
def test_us_dollar_sign_with_dots_is_usd(text):
    assert _currency_matches("USD", text)
    assert not _currency_matches("SGD", text)


def test_singapore_dollar_sign_still_means_sgd():
    assert _currency_matches("SGD", "S$ millions")
    assert not _currency_matches("USD", "S$ millions")
    assert _currency_matches("SGD", "(in S$ millions)")
    assert _currency_matches("SGD", "SGD millions")
