"""Interactive sign-in and Admin account routes for one live server."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts import analyst_names, store

from .passcode_routes import MAX_BODY, PasscodeRoutes, _empty_body, _refused, _say, utc_now

_ACCOUNT_MUTATION = re.compile(
    r"/auth/accounts/([1-9][0-9]{0,17})/(disable|enable|profile-type)", re.ASCII
)
_ANALYST_NAME_MUTATION = re.compile(r"/auth/accounts/([1-9][0-9]{0,17})/analyst-name", re.ASCII)


class AuthRoutes:
    """Route interactive sign-in and account management for one account store."""

    def __init__(self, accounts: Path, page: bytes | None, assets: dict[str, Path]) -> None:
        self.accounts = accounts
        self._passcodes = PasscodeRoutes(accounts, page, assets)

    def is_open(self, method: str, path: str) -> bool:
        return self._passcodes.is_open(method, path)

    def get(
        self,
        handler: http_base.Handler,
        url: SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply | None:
        return self._passcodes.get(handler, url, account)

    def post(
        self,
        handler: http_base.Handler,
        url: SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply | None:
        match = _ACCOUNT_MUTATION.fullmatch(url.path)
        if match is not None:
            return self._post_account_mutation(handler, url, account, match)
        name_match = _ANALYST_NAME_MUTATION.fullmatch(url.path)
        if name_match is not None:
            return self._post_analyst_name_override(handler, url, account, name_match)
        return self._passcodes.post(handler, url, account)

    def _post_account_mutation(
        self,
        handler: http_base.Handler,
        url: SplitResult,
        account: store.Account | None,
        match: re.Match[str],
    ) -> http_base.Reply:
        if account is None or account.disabled:
            return _refused(401, "sign in first")
        if account.profile_type != "admin":
            return _refused(403, "only an Admin can do this")
        if url.query or url.fragment:
            return _refused(400, "invalid account request")
        return self._mutate_account(handler, account, int(match[1]), match[2])

    def _post_analyst_name_override(
        self,
        handler: http_base.Handler,
        url: SplitResult,
        account: store.Account | None,
        match: re.Match[str],
    ) -> http_base.Reply:
        if account is None or account.disabled:
            return _refused(401, "sign in first")
        if account.profile_type != "admin":
            return _refused(403, "only an Admin can do this")
        analyst_name = self._analyst_name_request(handler, url)
        if isinstance(analyst_name, http_base.Reply):
            return analyst_name
        account_id = int(match[1])
        db = store.open_db(self.accounts, create=False)
        try:
            try:
                summary = store.set_analyst_name_override_as_admin(
                    db, account.id, account_id, analyst_name, states_at=utc_now()
                )
            except (store.ActorDisabled, store.NotAdmin, store.Missing) as error:
                return self._mutation_refusal(error)
            except store.InvalidAnalystName:
                return _refused(400, "invalid analyst name")
            if summary is None:
                raise store.StoreError("the account summary could not be read back")
            return _say(200, {"account": {**summary, "analyst_name_override": analyst_name}})
        finally:
            db.close()

    @staticmethod
    def _analyst_name_request(
        handler: http_base.Handler, url: SplitResult
    ) -> str | http_base.Reply:
        if url.query or url.fragment:
            return _refused(400, "invalid analyst name")
        try:
            value = handler.json_body(MAX_BODY)
        except http_base.Reply:
            return _refused(400, "invalid analyst name")
        if (
            not isinstance(value, dict)
            or set(value) != {"analyst_name"}
            or not isinstance(value["analyst_name"], str)
            or len(value["analyst_name"]) > analyst_names.SUBMITTER_AT_MOST
            or not analyst_names.is_analyst_name(value["analyst_name"])
        ):
            return _refused(400, "invalid analyst name")
        return value["analyst_name"]

    def _mutate_account(
        self,
        handler: http_base.Handler,
        actor: store.Account,
        account_id: int,
        action: str,
    ) -> http_base.Reply:
        try:
            profile_type = self._profile_type_body(handler, action)
        except http_base.Reply:
            return _refused(400, "invalid account request")
        states_at = utc_now()
        db = store.open_db(self.accounts, create=False)
        try:
            try:
                if action == "disable":
                    summary = store.disable_account_as_admin(
                        db, actor.id, account_id, states_at=states_at, require_sign_in_admin=True
                    )
                elif action == "enable":
                    summary = store.enable_account_as_admin(
                        db, actor.id, account_id, states_at=states_at
                    )
                else:
                    assert profile_type is not None
                    summary = store.set_profile_type_as_admin(
                        db,
                        actor.id,
                        account_id,
                        profile_type,
                        states_at=states_at,
                        require_sign_in_admin=True,
                    )
            except (store.ActorDisabled, store.NotAdmin, store.LastAdmin, store.Missing) as error:
                return self._mutation_refusal(error)
            return _say(200, {"account": summary})
        finally:
            db.close()

    @staticmethod
    def _profile_type_body(handler: http_base.Handler, action: str) -> str | None:
        if action == "profile-type":
            value = handler.json_body(MAX_BODY)
            if (
                not isinstance(value, dict)
                or set(value) != {"profile_type"}
                or not isinstance(value["profile_type"], str)
                or value["profile_type"] not in store.PROFILE_TYPES
            ):
                raise _refused(400, "invalid account request")
            return value["profile_type"]
        if not _empty_body(handler):
            raise _refused(400, "invalid account request")
        return None

    @staticmethod
    def _mutation_refusal(error: store.StoreError) -> http_base.Reply:
        if isinstance(error, store.ActorDisabled):
            return _refused(401, "sign in first")
        if isinstance(error, store.NotAdmin):
            return _refused(403, "only an Admin can do this")
        if isinstance(error, store.LastAdmin):
            return _refused(409, "keep at least one enabled Admin")
        if isinstance(error, store.Missing):
            return _refused(404, "account not found")
        raise AssertionError("unexpected account refusal")
