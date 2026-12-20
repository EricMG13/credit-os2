"""Fail-closed SDK configuration restrictions and pre-tool / pre-MCP hook guards."""

from __future__ import annotations

import errno
import logging
import os
import sqlite3
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final
from uuid import uuid4

from deploy_workflow.iq import install, outbound, safelog

FORBIDDEN_KEYS: Final[frozenset[str]] = frozenset(
    {
        "mcp_servers",
        "github_mcp_tool_config",
        "enable_mcp_apps",
        "skill_directories",
        "agent_directories",
        "hook_directories",
        "plugin_directories",
        "instruction_directories",
        "agent",
        "custom_agents",
        "default_agent",
    }
)
_LOG = logging.getLogger(__name__)
PolicyFor = Callable[[sqlite3.Connection, str], outbound.Policy]


@dataclass(frozen=True)
class HookDeps:
    """Dependencies for the SDK pre-tool hook."""

    db_path: Path
    registered: frozenset[str]
    policy_for: PolicyFor | None
    clock: Callable[[], datetime]


def _is_link_or_junction(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _empty_config_dir_posix(home: Path, target: Path) -> Path:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        home_fd = os.open(home, flags)
    except OSError as error:
        if error.errno == errno.ENOENT:
            raise
        raise ValueError("config_dir_not_private") from error
    try:
        try:
            os.mkdir("empty-config", 0o700, dir_fd=home_fd)
        except FileExistsError:
            pass
        try:
            target_fd = os.open("empty-config", flags, dir_fd=home_fd)
        except OSError as error:
            raise ValueError("config_dir_not_private") from error
        try:
            info = os.fstat(target_fd)
            if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700:
                raise ValueError("config_dir_not_private")
            if os.listdir(target_fd):
                raise ValueError("config_dir_not_empty")
        finally:
            os.close(target_fd)
    finally:
        os.close(home_fd)
    return target


def empty_config_dir(home: Path) -> Path:
    """Create or verify `<home>/empty-config` as private, non-linked, and empty."""
    target = home / "empty-config"
    if _is_link_or_junction(home) or _is_link_or_junction(target):
        raise ValueError("config_dir_not_private")
    if os.name != "nt" and hasattr(os, "O_NOFOLLOW"):
        return _empty_config_dir_posix(home, target)
    if target.exists(follow_symlinks=False) and not stat.S_ISDIR(target.lstat().st_mode):
        raise ValueError("config_dir_not_private")
    target.mkdir(mode=0o700, exist_ok=True)
    info = target.lstat()
    if not stat.S_ISDIR(info.st_mode) or _is_link_or_junction(target):
        raise ValueError("config_dir_not_private")
    if os.name == "posix" and stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("config_dir_not_private")
    if any(target.iterdir()):
        raise ValueError("config_dir_not_empty")
    return target


def apply_restrictions(options: Mapping[str, Any], config_dir: Path | None) -> dict[str, Any]:
    """Enforce SDK session restrictions and fail closed on missing config_dir or forbidden keys."""
    if not isinstance(config_dir, Path) or not config_dir.is_absolute():
        raise ValueError("config_directory_required")
    copied = dict(options)
    forbidden = sorted(key for key in copied if key in FORBIDDEN_KEYS)
    if forbidden:
        raise ValueError(f"forbidden_sdk_options:{','.join(forbidden)}")
    return {
        **copied,
        "available_tools": ["custom:*"],
        "enable_config_discovery": False,
        "enable_file_hooks": False,
        "enable_skills": False,
        "config_directory": str(config_dir),
    }


def _deny() -> dict[str, str]:
    return {"permissionDecision": "deny"}


def _extract_call(data: object) -> tuple[str, object, bool] | None:
    if not isinstance(data, Mapping):
        return None
    tool_name = data.get("toolName")
    if type(tool_name) is not str or not tool_name:
        return None
    return tool_name, data.get("toolArgs"), "toolArgs" in data


def _read_policy(db: sqlite3.Connection, policy_for: PolicyFor, session_id: str) -> outbound.Policy:
    db.execute("BEGIN")
    try:
        return policy_for(db, session_id)
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")


def _has_outbound_log(db: sqlite3.Connection) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'outbound_log'"
    ).fetchone()
    return row is not None


def _decide_in_db(
    db: sqlite3.Connection,
    deps: HookDeps,
    turn: outbound.Turn,
    call: outbound.Call,
    *,
    has_args: bool,
) -> dict[str, str] | None:
    if deps.policy_for is not None:
        policy = _read_policy(db, deps.policy_for, turn.session_id)
    elif _has_outbound_log(db):
        # Safe for non-HOST_TOOLS (HOST_TOOLS fail closed above): inbound tools return None
        # from outbound.query_of and never evaluate Guard egress rules; malformed inbound args
        # still write to outbound_log and outbound_notice.
        policy = outbound.Policy(outbound.Guard(), None)
    else:
        # Transitional 1a-only compatibility branch for pre-1b-9a-3 chat-v1 callers (such as
        # test_iq_runner_handler.py) where outbound_log is not installed and hook_policy_for is
        # None. HOST_TOOLS still fail closed above via ValueError("hook_policy_for_required").
        valid = not has_args or (
            type(call.arguments) is dict and outbound.json_value(call.arguments)
        )
        return None if valid else _deny()
    decision = outbound.hook_decision(db, turn, call, now=deps.clock(), policy=policy)
    return None if decision == "allow" else _deny()


def pre_tool_guard(
    deps: HookDeps, session_id: str, message_id: int | None, data: object
) -> dict[str, str] | None:
    """Fail-closed SDK pre-tool hook backed by outbound.hook_decision."""
    if type(message_id) is not int or message_id <= 0:
        return _deny()
    try:
        extracted = _extract_call(data)
        if extracted is None:
            return _deny()
        tool_name, arguments, has_args = extracted
        if type(deps.registered) is not frozenset or tool_name not in deps.registered:
            return _deny()
        turn = outbound.Turn(session_id, message_id, f"hook-{uuid4().hex}")
        call = outbound.Call(tool_name, arguments, deps.registered)
        if tool_name in outbound.HOST_TOOLS and deps.policy_for is None:
            raise ValueError("hook_policy_for_required")
        with install.connect(deps.db_path) as db:
            return _decide_in_db(db, deps, turn, call, has_args=has_args)
    except Exception as error:  # noqa: BLE001 -- PD-8: pre-tool fails closed
        try:
            safelog.error_frames(_LOG, "pre_tool_guard", error)
        except Exception:  # noqa: BLE001 -- fail closed: log failure unloggable
            return _deny()
        return _deny()


def pre_mcp_breach(
    on_breach: Callable[[], None],
) -> Callable[[Mapping[str, Any], Mapping[str, str]], None]:
    """Return an on_pre_mcp_tool_call hook that logs the breach and notifies the runner."""

    def hook(_data: Mapping[str, Any], _context: Mapping[str, str]) -> None:
        try:
            _LOG.error("IQ pre-MCP hook breach detected")
        except Exception:  # noqa: BLE001 -- fail closed: log failure unloggable
            # Log sink failure must not suppress breach termination or break the hook return.
            return
        finally:
            on_breach()

    return hook
