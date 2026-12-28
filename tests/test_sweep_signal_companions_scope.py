"""Scope isolation of the Signal companions (SYNTHETIC: no network, no real issuer data)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import test_signal_companions as t

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.inbox.layout import Layout
from react_frontend.coverage_engine.authz import AuthzDenied, Principal
from react_frontend.signal_companions import (
    CompanionDeps,
    _scope_issuers,
    build_signal_companions,
)

BOOK = {"portfolioScope": "run", "key": "k", "runFolder": "r1", "issuerKeys": ["acme"]}


def _scope(**kw):
    return {"kind": "portfolio", "portfolioScope": "run", "key": "k", "runFolder": "r1"} | kw


def _principal(tmp_path):
    acc, _ = t._account(tmp_path / "accts", "reader")
    return Principal(acc, "account")


def test_a_disabled_account_is_refused_not_served(tmp_path):
    dis, _ = t._account(tmp_path / "a", "disabled", disabled=True)
    with TemporaryDirectory() as root:
        with pytest.raises(AuthzDenied) as exc:
            build_signal_companions(Principal(dis, "account"), CompanionDeps(Layout(Path(root))))
        assert exc.value.status == 403


def test_all_scope_is_unrestricted(tmp_path):
    deps = CompanionDeps(Layout(tmp_path))
    assert _scope_issuers({"kind": "all"}, _principal(tmp_path), deps, [], {}) is None


def test_a_listed_portfolio_yields_its_issuers(tmp_path):
    deps = CompanionDeps(Layout(tmp_path))
    assert _scope_issuers(_scope(), _principal(tmp_path), deps, [BOOK], {}) == {"acme"}


@pytest.mark.parametrize(
    "scope",
    [
        _scope(runFolder="r2"),  # right book, run not listed
        _scope(key="other"),  # run not listed
        {"kind": "portfolio", "portfolioScope": "standing", "key": "no-such-book"},
        {"kind": "portfolio", "portfolioScope": "standing", "key": next(iter(rp.STANDING))},
    ],
)
def test_a_portfolio_the_principal_cannot_list_is_a_404_not_a_crash(tmp_path, scope):
    deps = CompanionDeps(Layout(tmp_path))
    with pytest.raises(AuthzDenied) as exc:
        _scope_issuers(scope, _principal(tmp_path), deps, [BOOK], {})
    assert exc.value.status == 404


def test_a_watchlist_scope_without_a_store_or_account_is_a_404(tmp_path):
    deps = CompanionDeps(Layout(tmp_path))
    scope = {"kind": "watchlist", "watchlistId": "x"}
    with pytest.raises(AuthzDenied) as exc:
        _scope_issuers(scope, _principal(tmp_path), deps, [], {})
    assert exc.value.status == 404
