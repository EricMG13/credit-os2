"""Authorize Coverage scopes and recommendation references before use."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from deploy_workflow.accounts.store import PROFILE_TYPES, Account
from deploy_workflow.accounts.watchlists import Missing, WatchlistStore

SHARE_POLICY_MESSAGE = "Switch scope and recommendation reference to shared/public before sharing."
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

    def _watchlist(self, principal: Principal, watchlist_id: object) -> dict[str, Any]:
        if (
            self._watchlists is None
            or principal.account is None
            or not isinstance(watchlist_id, str)
            or not watchlist_id
        ):
            raise AuthzDenied(404, _WATCHLIST_MISSING)
        try:
            return self._watchlists.get(principal.account, watchlist_id)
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
            return self._watchlist(principal, scope.get("watchlistId"))["shared"] is False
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
            return self._watchlist(principal, rec_ref.get("watchlistId"))["shared"] is False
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
        watchlists: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[bool, str | None]:
        """Authorize and optionally retain the exact lists read for this evaluation."""
        principal = Principal(owner, mode)
        if watchlists is not None:
            watchlists.clear()
        try:
            _check_principal(principal)
            for selector, authorize in (
                (scope, self.authorize_scope),
                (rec_ref, self.authorize_recommendation_reference),
            ):
                if (
                    watchlists is None
                    or not isinstance(selector, Mapping)
                    or selector.get("kind") != "watchlist"
                ):
                    authorize(principal, selector)
                elif (
                    not isinstance(key := selector.get("watchlistId"), str) or key not in watchlists
                ):
                    record = self._watchlist(principal, key)
                    watchlists[record["id"]] = record
        except AuthzDenied:
            return False, "Alert paused: referenced scope or portfolio is no longer accessible."
        return True, None
