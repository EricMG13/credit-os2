"""Authorize Coverage scopes and recommendation references before use."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from deploy_workflow.accounts.screens import (
    SHARE_POLICY_MESSAGE,
    AccessUnavailable,
    ShareVerdict,
    ViewState,
)
from deploy_workflow.accounts.store import PROFILE_TYPES, Account, StoreError
from deploy_workflow.accounts.watchlists import Forbidden, Missing, WatchlistStore

_LOG = logging.getLogger(__name__)
# What a failing account, watchlist or run lookup raises: the account store's refusal, sqlite and
# the filesystem (OSError). Nothing else is caught. OSError is also the base of AuthzDenied
# (PermissionError), so every clause that names AuthzDenied lists it before this tuple: a denial is
# a verdict, not a failed lookup.
_LOOKUP_ERRORS = (StoreError, sqlite3.Error, OSError)
_PREVIEW = "Not available in preview mode."
_RUN_MISSING = "Run portfolio not found."
_WATCHLIST_MISSING = "Watchlist not found."
_SCOPE_INVALID = "Invalid scope."
_REFERENCE_INVALID = "Invalid recommendation reference."


class AuthzDenied(PermissionError):
    """A reader-safe denial suitable for an HTTP error response."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class SharePolicyError(ValueError):
    """A view references data that cannot be shared."""


@dataclass(frozen=True)
class Principal:
    account: Account | None
    mode: Literal["account", "local_user", "preview"]
    background: bool = False


def _check_principal(principal: Principal) -> None:
    account = principal.account
    if account is not None and account.disabled:
        raise AuthzDenied(403, "Account is disabled.")
    if principal.mode in ("local_user", "preview"):
        return
    if principal.mode != "account" or account is None:
        raise AuthzDenied(403, "Account required.")
    if account.profile_type not in PROFILE_TYPES:
        raise AuthzDenied(403, "Invalid account role.")


def _principal_refused(principal: Principal) -> bool:
    try:
        _check_principal(principal)
    except AuthzDenied:
        return True
    return False


def _require_portfolio_key(key: object, message: str) -> None:
    if not isinstance(key, str) or not key:
        raise AuthzDenied(403, message)


class CoverageAuthorizer:
    """Apply the Coverage access matrix to queries, sharing and alert evaluation."""

    def __init__(
        self,
        watchlist_store: WatchlistStore | None,
        run_owner_lookup: Callable[[str], int | None] | None = None,
    ) -> None:
        self._watchlists = watchlist_store
        self._run_owner_lookup = run_owner_lookup

    def _watchlist_is_private(self, principal: Principal, watchlist_id: object) -> bool:
        if (
            self._watchlists is None
            or principal.account is None
            or not isinstance(watchlist_id, str)
            or not watchlist_id
        ):
            raise AuthzDenied(404, _WATCHLIST_MISSING)
        try:
            return self._watchlists.get(principal.account, watchlist_id)["shared"] is False
        except Missing:
            raise AuthzDenied(404, _WATCHLIST_MISSING) from None

    def _authorize_run(self, principal: Principal, run_folder: object) -> None:
        lookup = self._run_owner_lookup
        if lookup is None or not isinstance(run_folder, str) or not run_folder:
            raise AuthzDenied(404, _RUN_MISSING)
        owner_id = lookup(run_folder)
        if owner_id is None and principal.mode == "local_user":
            return
        if owner_id is None or principal.account is None or owner_id != principal.account.id:
            raise AuthzDenied(404, _RUN_MISSING)

    def _scope_is_private(self, principal: Principal, scope: Mapping[str, object]) -> bool:
        _check_principal(principal)
        if not isinstance(scope, Mapping):
            raise AuthzDenied(403, _SCOPE_INVALID)
        kind = scope.get("kind")
        if kind in ("all", "sector"):
            return False
        if kind not in ("watchlist", "portfolio"):
            raise AuthzDenied(403, _SCOPE_INVALID)
        if principal.mode == "preview":
            raise AuthzDenied(404, _PREVIEW)
        if kind == "watchlist":
            return self._watchlist_is_private(principal, scope.get("watchlistId"))
        _require_portfolio_key(scope.get("key"), _SCOPE_INVALID)
        portfolio_scope = scope.get("portfolioScope")
        if portfolio_scope == "standing":
            return False
        if portfolio_scope != "run":
            raise AuthzDenied(403, _SCOPE_INVALID)
        self._authorize_run(principal, scope.get("runFolder"))
        return True

    def authorize_scope(self, principal: Principal, scope: Mapping[str, object]) -> None:
        self._scope_is_private(principal, scope)

    def authorize_recommendation_reference(
        self, principal: Principal, rec_ref: Mapping[str, object]
    ) -> None:
        self._reference_is_private(principal, rec_ref)

    def _reference_is_private(self, principal: Principal, rec_ref: Mapping[str, object]) -> bool:
        _check_principal(principal)
        if not isinstance(rec_ref, Mapping):
            raise AuthzDenied(403, _REFERENCE_INVALID)
        kind = rec_ref.get("kind")
        if kind == "none":
            return False
        if kind not in ("standing", "run", "watchlist"):
            raise AuthzDenied(403, _REFERENCE_INVALID)
        if principal.mode == "preview":
            raise AuthzDenied(404, _PREVIEW)
        if kind == "watchlist":
            return self._watchlist_is_private(principal, rec_ref.get("watchlistId"))
        _require_portfolio_key(rec_ref.get("key"), _REFERENCE_INVALID)
        if kind == "run":
            self._authorize_run(principal, rec_ref.get("runFolder"))
        return kind == "run"

    def authorize_query_request(
        self, principal: Principal, scope: Mapping[str, object], rec_ref: Mapping[str, object]
    ) -> None:
        self.authorize_scope(principal, scope)
        self.authorize_recommendation_reference(principal, rec_ref)

    def authorize_share_view(
        self,
        principal: Principal,
        *,
        scope: Mapping[str, object],
        rec_ref: Mapping[str, object],
        desk_default: bool = False,
        preset: bool = False,
    ) -> None:
        _check_principal(principal)
        if principal.mode == "preview":
            raise AuthzDenied(404, _PREVIEW)
        private_scope = self._scope_is_private(principal, scope)
        private_ref = self._reference_is_private(principal, rec_ref)
        if private_scope or private_ref:
            raise SharePolicyError(SHARE_POLICY_MESSAGE)
        account = principal.account
        if (desk_default or preset) and account is not None and account.profile_type != "admin":
            raise AuthzDenied(403, "Only an Admin can set desk default or preset.")

    def authorize_background_alert(
        self,
        owner: Account,
        *,
        scope: Mapping[str, object],
        rec_ref: Mapping[str, object],
        mode: Literal["account", "local_user"] = "account",
    ) -> tuple[bool, str | None]:
        try:
            self.authorize_query_request(Principal(owner, mode), scope, rec_ref)
        except AuthzDenied:
            return False, "Alert paused: referenced scope or portfolio is no longer accessible."
        return True, None

    def background_watchlists(
        self, principal: Principal, scope: Mapping[str, Any], ref: Mapping[str, Any]
    ) -> dict[str, dict[str, Any]]:
        self.authorize_query_request(principal, scope, ref)
        store, account = self._watchlists, principal.account
        ids = {s["watchlistId"] for s in (scope, ref) if s["kind"] == "watchlist"}
        return {key: store.get(account, key) for key in ids} if store and account else {}


def _standing(selector: Mapping[str, Any], kind: str) -> bool:
    key = selector.get("key")
    return selector.get("kind") == kind and isinstance(key, str) and bool(key)


def non_private_selectors(scope: Mapping[str, Any], reference: Mapping[str, Any]) -> bool:
    """True when the scope is all coverage, a sector or a standing portfolio and the reference is
    none or a standing portfolio: the selectors `CoverageAuthorizer` never judges private, so no
    watchlist, run or owner lookup can change the answer. Anything malformed is not."""
    if not isinstance(scope, Mapping) or not isinstance(reference, Mapping):
        return False
    public_scope = scope.get("kind") in ("all", "sector") or (
        _standing(scope, "portfolio") and scope.get("portfolioScope") == "standing"
    )
    return public_scope and (reference.get("kind") == "none" or _standing(reference, "standing"))


class ScreenAccessPolicy:
    """`accounts.screens.ScreenAccess` for saved screens, judged under the screen owner's
    principal (spec 4.2): a screen may be marked shared only when the owner's account is sound
    and `authorize_share_view` passes ("account" and "policy" refusals, "unknown" for a failed
    lookup), and a background alert runs only while `authorize_background_alert` does. An owner
    that cannot be found is neither. A view whose selectors are non-private stays shareable
    while its owner's account exists, whatever its state (disabled, say; owner ruling,
    2026-12-06); its background alert still pauses."""

    def __init__(
        self,
        authorizer: CoverageAuthorizer,
        account_lookup: Callable[[int], Account | None],
        local_user_id: int | None = None,
    ) -> None:
        self._authorizer = authorizer
        self._lookup = account_lookup
        self._local_user_id = local_user_id

    def _mode(self, owner: int) -> Literal["account", "local_user"]:
        return "local_user" if owner == self._local_user_id else "account"

    def view_state(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> ViewState:
        """May another account still see the screen? Non-private selectors skip the owner's
        account-state check, not the owner's existence. "unknown" is a failed lookup."""
        verdict = self._verdict(owner, scope, reference, viewing=True)
        if verdict == "shareable" or verdict == "unknown":
            return verdict
        return "denied"

    def authorize_query(
        self, viewer: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> None:
        """Forward a saved-screen requester's selectors through the existing query policy."""
        try:
            account = self._lookup(viewer)
        except _LOOKUP_ERRORS as error:
            _LOG.warning("screen query check failed closed for viewer %s: %r", viewer, error)
            raise AccessUnavailable("The access check could not be completed (503).") from error
        if account is None:
            raise AuthzDenied(404, "Screen not found.")
        principal = Principal(account, self._mode(viewer))
        self._authorizer.authorize_query_request(principal, scope, reference)

    def may_share(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> ShareVerdict:
        """May the owner mark the screen shared? The full check: "account" when the owner is
        missing, disabled or has an invalid role, whatever the selectors; "policy" when a selector
        is private, a scope or reference is malformed, or a watchlist or run is missing or
        unreadable; "unknown" when a lookup failed."""
        return self._verdict(owner, scope, reference, viewing=False)

    def _verdict(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any], *, viewing: bool
    ) -> ShareVerdict:
        try:
            account = self._lookup(owner)
            if account is None:
                return "account"
            if viewing and non_private_selectors(scope, reference):
                return "shareable"
            principal = Principal(account, self._mode(owner))
            if not viewing and _principal_refused(principal):
                return "account"
            self._authorizer.authorize_share_view(principal, scope=scope, rec_ref=reference)
        except (Forbidden, AuthzDenied, SharePolicyError) as error:
            # The owner's account refused (watchlists.Forbidden) is a verdict, not a fault.
            return "account" if isinstance(error, Forbidden) else "policy"
        except _LOOKUP_ERRORS as error:
            _LOG.warning("screen share check failed closed for owner %s: %r", owner, error)
            return "unknown"
        return "shareable"

    def alert_allowed(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> bool:
        return self.alert_pass()(owner, scope, reference)

    def alert_pass(self) -> Callable[[int, Mapping[str, Any], Mapping[str, Any]], bool]:
        """`alert_allowed` for one evaluator pass: each owner's account is read once, however
        many screens the owner has. A failing owner lookup pauses every alert of that owner for
        the pass, logged once; a failing watchlist or run read pauses only its own screen."""
        accounts: dict[int, Account | None] = {}
        failed: set[int] = set()

        def allowed(owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]) -> bool:
            if owner in failed:
                return False
            try:
                if owner not in accounts:
                    try:
                        accounts[owner] = self._lookup(owner)
                    except _LOOKUP_ERRORS:
                        failed.add(owner)
                        raise
                account = accounts[owner]
                if account is None:
                    return False
                ok, _status = self._authorizer.authorize_background_alert(
                    account, scope=scope, rec_ref=reference, mode=self._mode(owner)
                )
            except _LOOKUP_ERRORS as error:
                _LOG.warning(
                    "screen alert check failed, alert paused for owner %s: %r", owner, error
                )
                return False
            return ok

        return allowed
