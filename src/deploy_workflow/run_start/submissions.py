"""Submissions: an analyst's uploaded files, the limits on them, the offline summary and the digest.

The start page's service is reachable from other machines, so every name and length that arrives
here is hostile. A name is cut into parts, each part is made safe, and nothing is ever joined into
a path outside the submission's own ``files`` folder. A refusal leaves no file behind.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from pathlib import Path, PurePath, PurePosixPath
from types import MappingProxyType
from typing import Any, BinaryIO, Literal, NotRequired, Self, TypedDict, cast

from deploy_vii.contracts import MODULE_ESTIMATE_USD, PATHWAY_CAP_USD, PathwayId
from deploy_vii.registry import (
    dependencies,
    hybrid_dependencies,
    hybrid_order,
    is_audit_id,
    is_layer_audit_id,
)
from deploy_vii.registry import plan as plan_modules
from deploy_workflow import changes, method_scripts, public_origin
from deploy_workflow import sector_rv_refresh as srv
from deploy_workflow.accounts.analyst_names import (
    ANALYST_NAME_RULE,
    SUBMITTER_AT_MOST,
    is_analyst_name,
)
from deploy_workflow.changes import PACK_NAME, PRIOR_PREFIX
from deploy_workflow.context import load_context
from deploy_workflow.handoff_contract import (
    SIGNAL_AUTHORITY_NOTE,
    AdmittedSignalSet,
    LegacySignalOrigin,
    SignalAuthorityRevoked,
    verify_admitted_signal,
)
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.filing import safe_name
from deploy_workflow.inbox.layout import MAX_ISSUER_ID, Layout
from deploy_workflow.inbox.runs import EFFORTS, MODELS, approved_summary_limits, config_for
from deploy_workflow.inbox.startup import STANDING_RULING
from deploy_workflow.intel.grounding import IssuerEntity, issuer_key, issuer_slug
from deploy_workflow.intel.news_pack import (
    DEFAULT_LOOKBACK_PRESET,
    LOOKBACK_PRESETS,
    NEWS_PACK_FILENAME,
    NEWS_PACK_SEALED_NAME,
    NewsPackPreview,
    RunLocalEmailItem,
    build_news_pack_model_view,
    build_sealed_news_pack,
    is_news_pack_reserved,
    load_sealed_news_pack,
    module_sources,
    parse_run_local_email,
    preview_news_pack,
    preview_news_pack_in_window,
    run_local_exclusion,
    update_sealed_run_local_attachments,
)
from deploy_workflow.intel.sanitize import QuarantineError
from deploy_workflow.intel.windows import DateWindow
from deploy_workflow.library_index import json_object, read_pinned
from deploy_workflow.model import budget, run_lock
from deploy_workflow.model.handoff import (
    WEB_LOOKUP_MODULES,
    settled_web_lookup,
    web_lookup_modules,
    web_lookup_offered,
    web_search_offered,
    web_source_issues,
)
from deploy_workflow.owners import cpos, cpos_cp5_plan, cpos_custom, cpos_history, cpos_launch
from deploy_workflow.owners.cpos import host_web_search_run, web_search_run
from deploy_workflow.owners.cpos_launch import (
    BALANCED_HIGH_MODULES,
    NO_PRIOR,
    LaunchCostRefused,
    LaunchRefused,
    Prepared,
    SourceReadRefused,
    _lookup_lines,
    checker,
    prepare,
    read_documents,
    refuse_deactivated,
    web_search_on,
)
from deploy_workflow.owners.cpos_launch_notice import request_notices
from deploy_workflow.platform_io import regular_open
from deploy_workflow.research import weblookup
from deploy_workflow.research.contracts import ResearchError
from deploy_workflow.research.weblookup import Refused as LookupRefused
from deploy_workflow.research.websearch import (
    configured_provider,
    configured_search_depth,
    usable_search_key,
)
from deploy_workflow.run_expectations import Item
from deploy_workflow.storage_core.caps import (
    RULED_CAPS_USD,
    CapResolutionError,
    admitted_run_ceiling,
    new_run_cap,
)

MAX_FILE = 50 * 1024 * 1024
MAX_FILES = 500
MAX_TOTAL = 512 * 1024 * 1024
STALE_SECONDS = 24 * 3600
# A draft untouched for this long (no upload, removal or reading) may be removed to make room
# when the open ceiling is reached; the page leaves a draft behind whenever a form is abandoned.
IDLE_SECONDS = 2 * 3600
# Ceiling on unsubmitted submissions at once: a peer cannot make more folders than this.
MAX_OPEN = 50
# Ceiling on the bytes held by all unsubmitted uploads together (stored plus in flight), so the
# per-submission limits cannot add up to more than this on disk.
MAX_STORE = 5 * 1024**3
_MAX_DEPTH = 8
_CHUNK = 1024 * 1024
_ID = re.compile(r"[0-9a-f]{32}")
_RUN_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,79}")
_DRIVE = re.compile(r"[A-Za-z]:")
_CONTEXT_NAME = "context.json"
_DRAFT_OWNER = "owner"
_NEWS_PACK_CACHE = ".news_pack_preview.json"
_MAX_NEWS_PACK_CACHE = 64 * 1024
# Beside ``files``, never in it: the submission's comparison portfolio (``reference_portfolio``),
# which is not a source document. Its bytes count toward the store's ceiling.
REFERENCE_FOLDER = "reference_portfolio"
_MODULES_AT_MOST = 40
_MODULE_NAME_AT_MOST = 12
_TURNS = (1, 64)
_LEVELS = ("basic", "standard", "advanced")
_SUBMITTER_AT_MOST = SUBMITTER_AT_MOST
_KEYS = {"context", "modules", "max_turns", "level", "submitted_by", "model", "effort"}
_NEWEST_DOCUMENT_DATE = "newest_document_date"
DEFAULT_MODEL, DEFAULT_EFFORT = "gpt", "balanced"  # the only pair below the Advanced level
_ADVANCED = "advanced"
CUSTOM: PathwayId = "custom"
ESTIMATE_LABEL = "Estimated from earlier runs"
_CHANGED = "the documents changed while the summary was being made; open the summary again"

log = logging.getLogger(__name__)

# One lock for the whole process: it guards the limit checks and the reservations of uploads still
# being written. Ceiling: it does not see a second service process on the same root, so the count
# and total limits hold per process only; the service runs as one process.
_LOCK = threading.Lock()
# Ceiling: one summary at a time. A summary re-reads every file and writes converted copies under
# the state folder, so parallel requests would multiply that disk and CPU use.
_SUMMARY_LOCK = threading.Lock()
_PENDING: dict[str, dict[str, tuple[str, int]]] = {}  # sid -> temporary name -> (stored name, size)


class Refused(ValueError):
    """The upload or request cannot be accepted; the message says why."""


class CostRefused(Refused):
    """A refusal whose message states a cost figure or cap. ``public`` is the figure-free text an
    account that may not see costs is shown instead (ruling F-5: no UI price for any role). A
    refusal is classed by this type where it is raised, never by what its text happens to say."""

    def __init__(self, message: str, public: str = "") -> None:
        super().__init__(message)
        self.public = public


class PreparationError(str):
    """Path-sanitized error with its cost classification retained until the UI projection.

    ``cost_check`` is the source parser's detail alone, or None for a known provider limit.
    The string value keeps the existing summary and resume error contract.
    """

    cost_check: str | None

    def __new__(cls, message: str, *, cost_check: str | None = None) -> Self:
        error = super().__new__(cls, message)
        error.cost_check = cost_check
        return error


class CapChanged(Refused):
    """The run's cap is not the one the summary showed; ``cap`` is the figure now ruled. Only a
    caller that may see costs puts it in the reply."""

    def __init__(self, message: str, cap: str) -> None:
        super().__init__(message)
        self.cap = cap


class DraftForbidden(Refused):
    """An authenticated account is accessing another account's draft."""


class NotFound(Refused):
    """The named run does not exist."""


def _valid_run_id(run_id: object) -> bool:
    return isinstance(run_id, str) and bool(_RUN_ID.fullmatch(run_id)) and run_id not in (".", "..")


def _require_run_id(run_id: object) -> str:
    if not _valid_run_id(run_id):
        raise Refused("unknown run")
    return cast(str, run_id)


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read_regular_bytes(path: Path) -> bytes:
    with open_regular(path) as handle:
        return handle.read()


def _walk_regular_tree(root: Path, label: str = "folder") -> dict[str, int]:
    if root.is_symlink() or not root.is_dir():
        raise Refused(f"{label} is not a plain folder")
    return _stored(root, strict=True, any_error=True)


def authorized_answers(answers: object, actor: RunActor | None) -> object:
    """Replace a client name for an actor, leaving malformed input to normal validation."""
    if actor is None or not isinstance(answers, dict):
        return answers
    return {**answers, "submitted_by": actor.analyst_name}


class Answers(TypedDict):
    context: dict[str, Any]  # a context/1 object, as the page's build() makes it
    modules: list[str]  # [] = the pathway's modules
    max_turns: int  # 32 unless Advanced changes it
    level: str  # "basic" | "standard" | "advanced"
    submitted_by: str
    model: str  # from runs.MODELS
    effort: str  # from the selected model's offered choices
    newest_document_date: NotRequired[str]  # The analyst's override, when supplied.


class HostSearchSummary(TypedDict):
    provider: Literal["tavily"] | None
    provider_label: str | None
    provider_status: Literal["configured", "unconfigured", "unsupported"]
    case_kind: Literal["public", "private"]
    destinations: list[str]
    signal_archive: bool


_PROVIDER_LABELS = {"tavily": "Tavily Search"}


@dataclass(frozen=True)
class DraftActor:
    """The authenticated account preparing a draft."""

    account_id: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.account_id, bool)
            or not isinstance(self.account_id, int)
            or self.account_id < 1
        ):
            raise ValueError("a run actor needs a positive account id")


@dataclass(frozen=True)
class RunActor(DraftActor):
    """The authenticated account and the server-selected name approving one run."""

    analyst_name: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if len(self.analyst_name) > _SUBMITTER_AT_MOST or not is_analyst_name(self.analyst_name):
            raise ValueError("a run actor needs a valid analyst name")


def _validate_newest_document_date(value: object) -> None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            date.fromisoformat(value)
            return
        except ValueError:
            pass
    raise Refused("Date of your newest file must be a valid date in YYYY-MM-DD form.")


def _validate_custom(answers: dict[str, Any]) -> None:
    """A custom run is offered at the Advanced level and estimated from GPT runs only (owner,
    2026-11-26); the launcher refuses any other config as well (`cpos_launch.CUSTOM_CONFIGS`)."""
    run = answers["context"].get("run")
    if not isinstance(run, dict) or run.get("pathway") != CUSTOM:
        return
    if answers["level"] != _ADVANCED:
        raise Refused("Custom selection is offered at the Advanced level.")
    if answers["model"] != DEFAULT_MODEL:
        raise Refused("A custom selection is estimated from GPT runs only; choose GPT.")


def custom_cap_ok(cap: object) -> bool:
    """Whether ``cap`` is a custom run's cap as the launcher issues it: whole USD from 1 to the
    pathway's ceiling, written without a sign, a zero in front or a decimal point."""
    if not (
        isinstance(cap, str)
        and cap.isascii()
        and len(cap) <= len(str(RULED_CAPS_USD[CUSTOM]))
        and cap.isdigit()
        and not cap.startswith("0")
    ):
        return False
    amount = int(cap)
    return amount == admitted_run_ceiling(amount, CUSTOM)


def validated(answers: object) -> Answers:
    """``answers`` as an ``Answers``, or ``Refused`` with a plain sentence."""
    if not isinstance(answers, dict) or set(answers) - {_NEWEST_DOCUMENT_DATE} != _KEYS:
        raise Refused(f"the answers need exactly these parts: {', '.join(sorted(_KEYS))}")
    if _NEWEST_DOCUMENT_DATE in answers:
        _validate_newest_document_date(answers[_NEWEST_DOCUMENT_DATE])
    if not isinstance(answers["context"], dict):
        raise Refused("the context must be an object")
    modules = answers["modules"]
    if not isinstance(modules, list) or len(modules) > _MODULES_AT_MOST:
        raise Refused(f"modules must be a list of at most {_MODULES_AT_MOST} names")
    if not all(isinstance(m, str) and len(m) <= _MODULE_NAME_AT_MOST for m in modules):
        raise Refused(f"each module name is text of at most {_MODULE_NAME_AT_MOST} characters")
    turns = answers["max_turns"]
    if not isinstance(turns, int) or isinstance(turns, bool) or not _TURNS[0] <= turns <= _TURNS[1]:
        raise Refused(f"max_turns is a whole number from {_TURNS[0]} to {_TURNS[1]}")
    if answers["level"] not in _LEVELS:
        raise Refused(f"level is one of {', '.join(_LEVELS)}")
    if answers["model"] not in MODELS:  # a list or None is not hashable-safe: compare as text
        raise Refused(f"model is one of {', '.join(MODELS)}")
    if answers["effort"] not in EFFORTS:
        raise Refused(f"effort is one of {', '.join(EFFORTS)}")
    try:
        config_for(answers["model"], answers["effort"])
    except ValueError:
        raise Refused("the selected model does not offer that reasoning effort") from None
    _validate_custom(answers)
    chosen = (answers["model"], answers["effort"]) != (DEFAULT_MODEL, DEFAULT_EFFORT)
    if chosen and answers["level"] != _ADVANCED:
        raise Refused("the model and effort can be changed only at the Advanced level")
    by = answers["submitted_by"]
    if not isinstance(by, str) or len(by) > _SUBMITTER_AT_MOST or not is_analyst_name(by):
        raise Refused(ANALYST_NAME_RULE)
    return answers  # type: ignore[return-value]


def _open_folders(layout: Layout) -> list[Path]:
    """The unsubmitted submissions: an id folder that has ``files`` and no ``sealed`` folder.

    What a submitted submission leaves behind (an ``issued`` file, an empty folder) is not one."""
    if not layout.uploads.is_dir():
        return []
    return [
        entry
        for entry in layout.uploads.iterdir()
        if _ID.fullmatch(entry.name)
        and not entry.is_symlink()
        and entry.is_dir()
        and (entry / "files").is_dir()
        and not (entry / "sealed").exists()
    ]


def _make_room(layout: Layout) -> None:
    """Remove the oldest abandoned drafts, as many as the ceiling needs (held under ``_LOCK``).

    A draft is abandoned when nothing has touched it for ``IDLE_SECONDS``. One with an upload in
    flight or an approval issued (the analyst reached the review) is never removed here; the
    24-hour sweep still ends those."""
    now = time.time()
    idle = sorted(
        (folder.stat().st_mtime, folder)
        for folder in _open_folders(layout)
        if folder.name not in _PENDING
        and not (folder / _ISSUED).exists()
        and now - folder.stat().st_mtime >= IDLE_SECONDS
    )
    excess = len(_open_folders(layout)) - MAX_OPEN + 1
    for _, folder in idle[: max(excess, 0)]:
        _remove(folder)


def new(layout: Layout, actor: DraftActor | None = None) -> str:
    """A fresh submission: 32 hex characters, with an empty ``uploads/<id>/files``."""
    sid = secrets.token_hex(16)
    with _LOCK:
        if len(_open_folders(layout)) >= MAX_OPEN:
            _make_room(layout)
        if len(_open_folders(layout)) >= MAX_OPEN:
            raise Refused(
                "too many unfinished submissions; continue an existing form, or try again after "
                "an unused draft has been idle for 2 hours (24 hours if it reached review)"
            )
        folder = layout.uploads / sid
        (folder / "files").mkdir(parents=True)
        _check_draft_owner(folder, actor, bind=True)
    return sid


def _folder(layout: Layout, sid: str) -> Path:
    if not isinstance(sid, str) or not _ID.fullmatch(sid):
        raise Refused("unknown submission")
    folder = layout.uploads / sid
    if folder.is_symlink():
        raise Refused("unknown submission")
    real = False
    for name in ("sealed", "files"):
        inside = folder / name
        if inside.is_symlink():  # a link planted here would be followed by every reader
            raise Refused("unknown submission")
        real = real or inside.is_dir()
    if real:
        return folder
    raise Refused("unknown submission")


def _check_draft_owner(folder: Path, actor: DraftActor | None, *, bind: bool) -> None:
    """Check the stable account ID and claim a legacy draft on an authenticated write."""
    if actor is None:
        return
    owner = folder / _DRAFT_OWNER
    if owner.is_symlink():
        raise DraftForbidden("the submission owner could not be verified")
    account_id = str(actor.account_id)
    if owner.exists():
        if _read_regular_bytes(owner) != account_id.encode("ascii"):
            raise DraftForbidden("this submission belongs to another account")
        return
    legacy_id = _parse_issued_lines(_issued_lines(folder)).actor_id
    if legacy_id is not None and legacy_id != actor.account_id:
        raise DraftForbidden("this submission belongs to another account")
    if bind:
        _write_issued_file(owner, ".owner-", account_id)


def authorize_draft(
    layout: Layout, sid: str, actor: DraftActor | None, *, bind: bool = False
) -> None:
    """Authorize a draft route before reading or writing its files."""
    if actor is not None:
        with _LOCK:
            folder = _folder(layout, sid)
            _check_draft_owner(folder, actor, bind=bind and not _is_sealed(folder))


def _is_sealed(folder: Path) -> bool:
    sealed = folder / "sealed"
    return sealed.is_dir() and not sealed.is_symlink()


def _active(folder: Path) -> Path:
    return folder / ("sealed" if _is_sealed(folder) else "files")


def files_folder(layout: Layout, sid: str) -> Path:
    return _active(_folder(layout, sid))


def seal(layout: Layout, sid: str, actor: RunActor | None = None) -> Path:
    """Freeze uploads after checking signed approval identity under the upload lock."""
    folder = _folder(layout, sid)
    with _LOCK:
        _check_draft_owner(folder, actor, bind=False)
        if actor is not None:
            approval = issued_approval(layout, sid)
            if not approval.digest:
                raise Refused(NO_SUMMARY_ISSUED)
            if (approval.actor_id, approval.actor_name) != (actor.account_id, actor.analyst_name):
                raise Refused(
                    "this summary was approved by another account or name; review the summary again"
                )
        if _is_sealed(folder):
            return folder / "sealed"
        if _PENDING.get(sid):
            raise Refused("an upload is still in progress")
        os.rename(folder / "files", folder / "sealed")
    return folder / "sealed"


def unseal(layout: Layout, sid: str) -> None:
    """Put a sealed submission's uploads back; nothing happens when it is not sealed."""
    folder = _folder(layout, sid)
    with _LOCK:
        if _is_sealed(folder):
            if (folder / "files").exists():
                raise Refused("this submission has uploads that a seal would overwrite")
            os.rename(folder / "sealed", folder / "files")


_NAME_AT_MOST = 80  # safe_name's own limit
_SUFFIX_AT_MOST = 10
_HASH_CHARS = 8


def _kept_suffix(original: str, *, folder: bool = False) -> str:
    """``safe_name`` of a part, with its suffix kept and made unique when it is cut.

    A folder part has no suffix to keep (``folder``); it is only made unique.

    ``safe_name`` cuts at 80 characters and so removes ``.pdf``, which the launcher needs, and
    gives two long names with one beginning one stored name. A name that would be cut becomes
    ``<stem>-<8 hex of the original's SHA-256><suffix>``, 80 characters at most. A name that
    would not be cut is returned as ``safe_name`` gives it."""
    full = safe_name(original, limit=10**6)
    if len(full) <= _NAME_AT_MOST:
        return full
    suffix = "" if folder else safe_name(PurePath(original).suffix, limit=10**6)
    if folder or not suffix.startswith(".") or len(suffix) > _SUFFIX_AT_MOST:
        suffix = ""
    tag = hashlib.sha256(original.encode("utf-8")).hexdigest()[:_HASH_CHARS]
    room = _NAME_AT_MOST - len(suffix) - len(tag) - 1
    return f"{full.removesuffix(suffix)[:room].rstrip('. ')}-{tag}{suffix}"


def _parts(name: str) -> list[str]:
    """The safe parts of an uploaded name, or ``Refused``."""
    if not isinstance(name, str) or not name:
        raise Refused("a file needs a name")
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        raise Refused("a file name must be valid text") from None
    raw = re.split(r"[/\\]", name)
    if _DRIVE.fullmatch(raw[0]):  # "C:" is the first part of "C:\x" once split
        raise Refused(f"{name!r} starts with a drive letter")
    if len(raw) > _MAX_DEPTH:
        raise Refused(f"{name!r} is nested more than {_MAX_DEPTH} folders deep")
    for part in raw:
        if part.strip() in ("", ".", ".."):
            raise Refused(f"{name!r} has an empty, '.' or '..' part")
    parts = [_kept_suffix(part, folder=True) for part in raw[:-1]]
    parts.append(_kept_suffix(raw[-1]))
    if len(parts) == 1 and parts[0].casefold() == _CONTEXT_NAME:
        raise Refused("context.json is made from the answers, not uploaded")
    if any(is_news_pack_reserved(p) for p in (*raw, *parts)):
        raise Refused(f"{name!r} is managed by the News Pack and cannot be uploaded")
    return parts


def _legacy_folders(folder: Path, name: str, parts: list[str]) -> list[str]:
    """``parts`` with each hashed folder part put back to its 80-character cut form when that
    folder is already stored and the hashed one is not (a run stored before folders were hashed
    keeps the cut form; a re-upload of the same document belongs in it)."""
    root = folder / "files"
    here = root
    out = list(parts)
    for i, raw in enumerate(re.split(r"[/\\]", name)[:-1]):
        cut = safe_name(raw)
        if out[i] != cut and not (here / out[i]).exists() and (here / cut).is_dir():
            out[i] = cut
        here = here / out[i]
    return out


def _stored(root: Path, *, strict: bool = False, any_error: bool = False) -> dict[str, int]:
    """Relative posix name -> size of each regular file under ``root``; links are not followed.

    With ``strict`` a link anywhere under ``root`` is a ``Refused``: the launcher follows links and
    the digest does not, so a link would let bytes change without the digest changing. With
    ``any_error`` (and ``strict``) every walk error is a ``Refused``, not only an unreadable folder:
    a folder that is never renamed under the walk (a source folder) has no vanishing to forgive."""
    found: dict[str, int] = {}

    def unreadable(error: OSError) -> None:
        # Only a folder that vanished (a seal renamed it) is forgiven, left to the callers' own
        # retry; any other error (EIO, ESTALE, ELOOP, not a directory, no permission) is refused.
        if not any_error and isinstance(error, FileNotFoundError):
            return
        try:
            shown = Path(error.filename).relative_to(root).as_posix() if error.filename else ""
        except ValueError:
            shown = ""
        shown = "" if shown == "." else shown
        shown = shown or "a folder"
        raise Refused(f"{shown!r} cannot be read")

    walk = os.walk(root, followlinks=False, onerror=unreadable if strict else None)
    for here, dirs, names in walk:
        linked = [d for d in dirs if (Path(here) / d).is_symlink()]
        if strict and linked:
            raise Refused(f"{linked[0]!r} is a link, not an uploaded file")
        dirs[:] = [d for d in dirs if not (Path(here) / d).is_symlink()]
        for n in names:
            path = Path(here) / n
            if path.is_symlink():
                if strict:
                    raise Refused(f"{n!r} is a link, not an uploaded file")
                continue
            found[path.relative_to(root).as_posix()] = path.lstat().st_size
    return found


def _touch(folder: Path) -> None:
    os.utime(folder)  # a submission's age is its last change; the sweep reads it


def _usable_root(folder: Path) -> Path:
    """``folder/files`` when it is a real, unsealed folder; call with ``_LOCK`` held."""
    if _is_sealed(folder):
        raise Refused("this submission has been submitted")
    root = folder / "files"
    if folder.is_symlink() or root.is_symlink() or not root.is_dir():
        raise Refused("unknown submission")
    return root


def _refuse_links(root: Path, parts: list[str]) -> None:
    """``Refused`` when any existing part of ``root/parts`` is a link."""
    here = root
    for part in parts:
        here = here / part
        if here.is_symlink():
            raise Refused(f"{'/'.join(parts)!r} goes through a link")
        if not here.exists():
            return


def _reference_bytes(folder: Path) -> int:
    """The bytes of a submission's comparison portfolio files; 0 when it has none."""
    root = folder / REFERENCE_FOLDER
    return 0 if root.is_symlink() or not root.is_dir() else sum(_stored(root).values())


def _refuse_fold_clash(stored: str, others: Collection[str]) -> None:
    """``Refused`` when ``stored`` is a different name from one already stored or in flight that
    the disk compares as the same (case, normalisation): the second would replace the first."""
    key = _folded(stored)
    for other in others:
        if other != stored and _folded(other) == key:
            raise Refused(
                f"{stored!r} is the same file name as {other!r} on a disk that folds case"
            )


def _news_pack_cache_size(folder: Path) -> int:
    cache = folder / _NEWS_PACK_CACHE
    return cache.stat().st_size if not cache.is_symlink() and cache.is_file() else 0


def _auxiliary_upload_bytes(folder: Path) -> int:
    return _reference_bytes(folder) + _news_pack_cache_size(folder)


def _check_upload_budget(layout: Layout, folder: Path, files_total: int, cache_size: int) -> None:
    own = _PENDING.get(folder.name, {})
    total = files_total + cache_size + sum(size for _, size in own.values())
    if total > MAX_TOTAL:
        raise Refused(f"more than {MAX_TOTAL // (1024 * 1024)} MB in total")
    store = total + _reference_bytes(folder)
    store += sum(
        size
        for other, held in _PENDING.items()
        if other != folder.name
        for _, size in held.values()
    )
    for other in _open_folders(layout):
        if other == folder:
            continue
        store += _auxiliary_upload_bytes(other)
        if not (other / "files").is_symlink():
            store += sum(_stored(other / "files").values())
    if store > MAX_STORE:
        raise Refused("the service's storage for uploads is full; try again later")


def _reserve(layout: Layout, folder: Path, sid: str, stored: str, length: int) -> str:
    """Check the limits against what is stored and in flight; record the reservation."""
    tmp = f".part-{uuid.uuid4().hex}"
    with _LOCK:
        root = _usable_root(folder)
        parts = stored.split("/")
        _refuse_links(root, parts)
        existing = _stored(root)
        own = _PENDING.get(sid, {})
        _refuse_fold_clash(stored, [*existing, *(name for name, _ in own.values())])
        count = len(set(existing) - {stored}) + len(own) + 1
        if count > MAX_FILES:
            raise Refused(f"more than {MAX_FILES} files")
        total = sum(v for k, v in existing.items() if k != stored) + length
        _check_upload_budget(layout, folder, total, _news_pack_cache_size(folder))
        _PENDING.setdefault(sid, {})[tmp] = (stored, length)
    return tmp


def _write(body: BinaryIO, target: Path, length: int) -> None:
    with target.open("xb") as out:
        left = length
        while left:
            chunk = body.read(min(_CHUNK, left))
            if not chunk:
                raise Refused(f"the upload ended {left} bytes short of its {length}")
            out.write(chunk)
            left -= len(chunk)


def _place(
    folder: Path,
    parts: list[str],
    temp_path: Path,
    *,
    replace: bool = True,
    carried: _Carried | None = None,
) -> None:
    """Move a finished upload into ``files``; the folder creation and the rename are one step.

    For a carry the placed file's identity is read in the same locked step, so it is the very
    file just created (``carried.placed``); a failed read removes that file and raises."""
    with _LOCK:
        root = _usable_root(folder)
        _refuse_links(root, parts)
        target = root.joinpath(*parts)
        stored = "/".join(parts)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_dir():
                raise Refused(f"{stored!r} is already a folder")
            if not replace and os.path.lexists(target):
                raise _Taken(f"{stored!r} is already stored")
            os.replace(temp_path, target)
            if carried is not None:
                try:
                    carried.stored_name = stored
                    carried.placed = _identity(target)
                except BaseException:
                    carried.stored_name = None
                    try:
                        target.unlink(missing_ok=True)  # still ours: the lock is held
                        _prune_empty_parents(target, root)
                    except OSError as unlink_err:
                        log.warning(
                            "carry: could not remove %s after identity failure (%s)",
                            stored,
                            unlink_err,
                        )
                    raise
        except (NotADirectoryError, FileExistsError) as error:
            raise Refused(f"{stored!r} clashes with a file or folder already stored") from error


def _unlink_temporary(temp_path: Path) -> None:
    try:
        temp_path.unlink(missing_ok=True)
    except OSError as error:
        # Not fail-open: the caller is refused. The leftover is outside ``files`` (not part of the
        # documents) and the sweep removes it with the folder.
        log.warning("could not remove the temporary upload %s (%s)", temp_path, error)
        raise Refused("the upload could not be cleaned up; try again") from error


@contextlib.contextmanager
def stage_file(
    layout: Layout, sid: str, name: str, body: BinaryIO, length: int
) -> Iterator[tuple[str, Callable[[], None]]]:
    """Write ``length`` bytes from ``body`` to a temp file and yield ``(stored, place)``."""
    folder = _folder(layout, sid)
    if _is_sealed(folder):
        raise Refused("this submission has been submitted")
    parts = _legacy_folders(folder, name, _parts(name))
    if not isinstance(length, int) or isinstance(length, bool) or length < 0:
        raise Refused("the upload has no valid length")
    if length > MAX_FILE:
        raise Refused(f"a file is at most {MAX_FILE // (1024 * 1024)} MB")
    stored = "/".join(parts)
    tmp = _reserve(layout, folder, sid, stored, length)
    temp_path = folder / tmp
    try:
        _write(body, temp_path, length)
        yield (
            stored,
            lambda: _place(
                folder,
                parts,
                temp_path,
                replace=not isinstance(body, _Carried),
                carried=body if isinstance(body, _Carried) else None,
            ),
        )
    finally:
        # The reservation is released first: a failed unlink must not hold it for the life of the
        # process (it blocks ``seal`` and the sweep).
        with _LOCK:
            held = _PENDING.get(sid, {})
            held.pop(tmp, None)
            if not held:
                _PENDING.pop(sid, None)
        _unlink_temporary(temp_path)
    _touch(folder)


def add_file(layout: Layout, sid: str, name: str, body: BinaryIO, length: int) -> str:
    """Store ``length`` bytes from ``body`` under a safe version of ``name``; return that name.

    The bytes go to a temporary name in the submission folder and are renamed into place on
    success, so a refusal or a cut-off upload leaves nothing behind. A name already stored is
    replaced, except for a file opened by ``open_regular`` (a carry), which is refused as taken."""
    with stage_file(layout, sid, name, body, length) as (stored, place):
        place()
    return stored


def _prune_empty_parents(target: Path, root: Path) -> None:
    """Remove empty folders between ``target`` and ``root`` without removing ``root``."""
    for parent in target.parents:  # no empty folder is left where a file was
        if parent == root or any(parent.iterdir()):
            break
        parent.rmdir()


def _unlink_stored_file(
    root: Path,
    parts: list[str],
    *,
    expected_identity: tuple[int, int, int, int] | None = None,
) -> None:
    """Remove ``root/parts`` and empty parent folders, optionally checking file identity."""
    if expected_identity is None:
        _refuse_links(root, parts)
    elif len(parts) > 1:
        _refuse_links(root, parts[:-1])
    target = root.joinpath(*parts)
    if expected_identity is not None:
        if target.is_symlink() or not target.is_file() or _identity(target) != expected_identity:
            return  # replaced since: no longer this call's file
    elif not target.is_file():
        raise Refused(f"{'/'.join(parts)!r} is not stored")
    target.unlink()
    _prune_empty_parents(target, root)


def remove_file(layout: Layout, sid: str, name: str) -> None:
    folder = _folder(layout, sid)
    parts = _parts(name)
    with _LOCK:
        root = _usable_root(folder)
        _unlink_stored_file(root, parts)
    _touch(folder)


def listing(source: Path) -> dict[str, int]:
    """Relative posix name -> size of each regular file under ``source``, but its own context.json.

    ``Refused`` when anything under ``source`` is a link or cannot be walked: a copy must never
    follow a link. A name with a part starting ``.`` (``.DS_Store``) is left out: the launcher
    does not read it, so it is neither carried nor counted."""
    stored = _stored(source, strict=True, any_error=True)
    if any(is_news_pack_reserved(name.rpartition("/")[0]) for name in stored):
        raise Refused("an earlier run's document path contains a reserved News Pack folder")
    return {
        name: size
        for name, size in stored.items()
        if name.casefold() != _CONTEXT_NAME
        and not is_news_pack_reserved(name)
        and not any(p.startswith(".") for p in name.split("/"))
    }


class _Taken(Refused):
    """A carried file's name is already stored; the carry keeps the stored file."""


class _Carried(io.BufferedReader):
    """A source file opened by ``open_regular``; ``add_file`` never replaces a file for one.
    ``placed`` is the identity of the file it stored, set by ``_place`` under the lock.

    Kept as a handle type, not a ``replace`` keyword: the tests' and probes' wrappers around
    ``add_file`` take its five positional arguments only."""

    placed: tuple[int, int, int, int] | None = None
    stored_name: str | None = None


def open_regular(path: Path, size: int | None = None) -> _Carried:
    """Open ``path`` for reading; ``Refused`` unless it is a regular file with one link (and
    ``size`` bytes when given). The last part is not followed if it is a link."""
    # O_NONBLOCK: opening a FIFO must not wait for a writer (regular_open then refuses it).
    # regular_open adds O_BINARY where the platform has it and refuses a reparse point.
    options = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = regular_open(path, options)
    except OSError as error:
        raise Refused(f"{path.name!r} cannot be read as a regular file") from error
    try:
        info = os.fstat(fd)
        if info.st_nlink != 1:
            raise Refused(f"{path.name!r} is a link, not an uploaded file")
        if size is not None and info.st_size != size:
            raise Refused(f"{path.name!r} changed while it was being copied")
        return _Carried(io.FileIO(fd, "rb"))
    except BaseException:
        os.close(fd)
        raise


def _folded(stored: str) -> str:
    """A stored name as a case- and normalisation-insensitive disk sees it."""
    return unicodedata.normalize("NFC", stored).casefold()


def _fold(name: str) -> str:
    return _folded("/".join(_parts(name)))


def _check_carry(root: Path, sid: str, wanted: dict[str, int]) -> tuple[list[str], list[str]]:
    """The names to copy and the names kept (in stored form), the limits checked against what is
    stored and in flight. A name is compared in its stored form, as the disk compares it."""
    existing = _stored(root)
    taken = {_fold(name) for name in existing}
    names: list[str] = []
    kept: list[str] = []
    for name in sorted(wanted):
        key = _fold(name)
        if key in taken:
            kept.append("/".join(_parts(name)))
        else:
            taken.add(key)
            names.append(name)
    for name in names:
        if wanted[name] > MAX_FILE:
            raise Refused(f"a file is at most {MAX_FILE // (1024 * 1024)} MB")
    own = _PENDING.get(sid, {})
    if len(existing) + len(own) + len(names) > MAX_FILES:
        raise Refused(f"more than {MAX_FILES} files")
    total = sum(existing.values()) + sum(size for _, size in own.values())
    if total + sum(wanted[name] for name in names) > MAX_TOTAL:
        raise Refused(f"more than {MAX_TOTAL // (1024 * 1024)} MB in total")
    return names, kept


def _identity(path: Path) -> tuple[int, int, int, int]:
    """Device, inode, size and modification time of the regular file at ``path``, as it is now."""
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _roll_back(layout: Layout, sid: str, made: list[tuple[str, tuple[int, int, int, int]]]) -> None:
    """Remove the files this carry created, each only while it is still the very file it wrote."""
    if not made:
        return
    try:
        folder = _folder(layout, sid)
        with _LOCK:
            root = _usable_root(folder)
            for stored, written in made:
                try:
                    _unlink_stored_file(root, stored.split("/"), expected_identity=written)
                except (Refused, OSError) as error:  # logged; caller sees the original failure
                    log.warning("carry %s: could not remove %s (%s)", sid, stored, error)
    except (Refused, OSError) as error:
        log.warning("carry %s: the files could not be rolled back (%s)", sid, error)
        return
    try:
        _touch(folder)
    except (Refused, OSError, KeyboardInterrupt) as error:
        # Best-effort timestamp refresh after rollback; do not mask the caller's exception.
        log.warning("carry %s: could not refresh submission timestamp (%s)", sid, error)


def _without_left_out(wanted: dict[str, int], leave_out: Collection[str]) -> dict[str, int]:
    """``wanted`` less the files named in ``leave_out`` (compared in folded form, as the disk
    compares them); ``Refused`` for a name that is not one of the earlier run's files."""
    folds = {_fold(name): name for name in wanted}
    gone: set[str] = set()
    for given in leave_out:
        key = _fold(given)
        if key not in folds:
            raise Refused(f"{given!r} is not a file of the earlier run")
        gone.add(folds[key])
    return {name: size for name, size in wanted.items() if name not in gone}


def _digest(path: Path, size: int) -> str:
    """SHA-256 of a regular file of ``size`` bytes (``Refused`` when it is not one)."""
    sha = hashlib.sha256()
    with open_regular(path, size) as handle:
        while chunk := handle.read(1 << 20):
            sha.update(chunk)
    return sha.hexdigest()


def _same_content(
    source: Path, root: Path, wanted: dict[str, int], held: dict[str, int]
) -> dict[str, str]:
    """Earlier file (stored form) -> stored name of a file already in the draft with the same
    bytes under another name. Only pairs of equal size are hashed, and the caller holds no lock.
    A stored file that cannot be read is logged and not compared."""
    held_keys = {_fold(name) for name in held}
    found: dict[str, str] = {}
    digests: dict[str, str | None] = {}
    for name in sorted(wanted):
        if _fold(name) in held_keys:
            continue  # same name: the carry keeps the stored file
        twins = [other for other in sorted(held) if held[other] == wanted[name]]
        if not twins:
            continue
        mine = _digest(source / name, wanted[name])
        for other in twins:
            if other not in digests:
                try:
                    digests[other] = _digest(root.joinpath(*other.split("/")), held[other])
                except Refused as error:
                    log.warning("carry: %s was not compared (%s)", other, error)
                    digests[other] = None
            if digests[other] == mine:
                found["/".join(_parts(name))] = other
                break
    return found


def carry(
    layout: Layout,
    sid: str,
    source: Path,
    leave_out: Collection[str] = (),
    before_copy: Callable[[list[str]], None] | None = None,
) -> dict[str, Any]:
    """Copy each file under ``source`` (but its context.json) into the submission.

    ``leave_out`` names earlier files not to copy (``Refused`` for an unknown name); they and the
    files not copied below do not count toward the limits. A name already stored is kept, never
    replaced, and is reported as kept. An earlier file with the same bytes as a file already in
    the draft under another name is not copied: ``same_content`` ({earlier name: stored name},
    present only when not empty) reports it. Only uploads made before the carry are compared.
    ``before_copy(names)``, when given, runs once before the first copy with the names to copy and
    may refuse (nothing is then copied). Nothing is copied when a link is found or a limit would be
    passed; a copy that fails
    part-way removes the files this call created. Returns the names carried and the names kept,
    each sorted."""
    folder = _folder(layout, sid)
    if source.is_symlink() or not source.is_dir():
        raise Refused("the earlier run's files are not a plain folder")
    wanted = _without_left_out(listing(source), leave_out)
    with _LOCK:
        stored_root = _usable_root(folder)
        held = _stored(stored_root)
    same = _same_content(source, stored_root, wanted, held)
    wanted = {name: size for name, size in wanted.items() if "/".join(_parts(name)) not in same}
    with _LOCK:
        root = _usable_root(folder)
        names, kept = _check_carry(root, sid, wanted)
    if before_copy is not None and names:
        before_copy(names)  # may refuse; the files' records go first, so none is copied without
    # ponytail: the pre-check and the copies are not one atomic step. Each copy is created without
    # replacing (``_place`` refuses a name taken since, and the file is then kept), ``add_file``
    # re-checks the limits, and a failure removes only what this call created. A seal landing
    # between two copies leaves the earlier ones in the sealed folder with their records
    # (``before_copy`` wrote them first).
    made: list[tuple[str, tuple[int, int, int, int]]] = []
    try:
        for name in names:
            _refuse_links(source, name.split("/"))
            with open_regular(source / name, wanted[name]) as handle:
                stored: str | None = None
                try:
                    stored = add_file(layout, sid, name, handle, wanted[name])
                except _Taken:
                    kept.append("/".join(_parts(name)))
                finally:
                    if handle.placed is not None:
                        made.append(
                            (stored or handle.stored_name or "/".join(_parts(name)), handle.placed)
                        )
                if stored is not None and handle.placed is None:
                    raise Refused(f"{stored!r} was stored without its identity")
    except BaseException:
        _roll_back(layout, sid, made)
        raise
    result: dict[str, Any] = {
        "carried": sorted(stored for stored, _ in made),
        "kept": sorted(set(kept)),
    }
    if same:
        result["same_content"] = same
    return result


def _rv_readiness(check: srv.SectorRvCheck) -> dict[str, Any]:
    """Only pre-submit inspection facts; refresh receipts exist after launch."""
    return {
        "refresh_configured": check.refresh_configured
        if check.workbooks
        else srv.is_refresh_configured(os.environ),
        "workbooks": [
            {
                "source_name": book.source_name,
                "classification": "replay_fixture"
                if book.status == "replay_fixture"
                else "formula_bearing",
                "observation_dates": list(book.observation_dates),
            }
            for book in check.workbooks
        ],
    }


def reading(layout: Layout, sid: str) -> dict[str, Any]:
    """What the launcher makes of each uploaded file; its refusal comes back as ``error``."""
    with _LOCK:
        root = files_folder(layout, sid)
        try:
            _touch(root.parent)  # lookup and refresh must precede any idle-eviction decision
        except OSError as error:
            log.warning("could not refresh submission %s (%s)", sid, error)
            raise Refused("the submission could not be kept active; try again") from error
    try:
        _stored(root, strict=True)
        got = read_documents(root)
    except (LaunchRefused, Refused) as refusal:
        return {"documents": [], "ignored": [], "error": _without_path(str(refusal), root)}
    return {
        "documents": list(got.documents),
        # The sources (as in ``documents``) from which the launcher's extraction read no text.
        "unread": list(got.unread),
        "ignored": list(got.ignored),
        "error": "",
        "sector_rv": _rv_readiness(got.sector_rv),
    }


_DOCUMENTS = "the uploaded documents"


def _without_path(text: str, root: Path) -> str:
    """``text`` with the server's path to the documents replaced: it is not the analyst's to see."""
    for shown in sorted({str(root), str(root.resolve())}, key=len, reverse=True):
        text = text.replace(shown, _DOCUMENTS)
    return text


def _preparation_error(refusal: Exception, files: Path, work: Path) -> str:
    """Keep the launcher's classification alongside the same path-safe refusal message."""
    message = _without_path(_without_path(str(refusal), files), work)
    if isinstance(refusal, LaunchCostRefused):
        return PreparationError(message)
    if isinstance(refusal, SourceReadRefused):
        detail = _without_path(_without_path(refusal.detail, files), work)
        return PreparationError(message, cost_check=detail)
    return message


def context_bytes(answers: Answers) -> bytes:
    text = json.dumps(answers["context"], indent=2, ensure_ascii=False) + "\n"
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        raise Refused("the context holds text that cannot be stored (a lone surrogate)") from None


def refuse_filed_elsewhere(layout: Layout, answers: Answers) -> None:
    """``Refused`` when the Issuer ID is already filed under another issuer's name.

    An ID is one issuer's. Runs record the name they were filed under; the ID is free when no run
    holds it, or when any run under it carries this name (compared by ``issuer_key``) or no name,
    so the same issuer keeps its ID, and an ID that two issuers already share (merged before this
    check) still takes either of them. Otherwise the latest run's name is the holder named. An
    unreadable record file is skipped, as `prior.issuer` skips it. Both the summary and
    ``digest`` (which Submit compares with the approval) call this, so no route passes it by."""
    identity = answers["context"].get("identity")
    if not isinstance(identity, dict):
        return
    issuer_id, name = identity.get("issuer_id"), identity.get("issuer_name")
    if not isinstance(issuer_id, str) or not isinstance(name, str):
        return
    held = [r for r in runs.load_readable(layout)[0] if r.issuer_id == issuer_id]
    mine = issuer_key(name)
    if not held or any(not r.issuer_name or issuer_key(r.issuer_name) == mine for r in held):
        return
    holder = max(held, key=lambda r: (r.as_of, r.id)).issuer_name
    raise Refused(
        f'Issuer ID "{issuer_id}" is filed under the name "{holder}", not "{name.strip()}". '
        "If that is this issuer under another name, type that name; "
        "otherwise use another Issuer ID."
    )


def refuse_filed_after_as_of(
    files: Path, as_of: str, records: list[public_origin.Record] | None = None
) -> None:
    """``Refused`` when a file fetched from the SEC was filed after the run's as-of date: one
    fetched under a later date, before the analyst moved the date earlier (ruling
    2026-11-30-public-filings-at-run-start, rule 5: such a filing is not offered). ``records``:
    the manifest records already read; read from the submission when None."""
    later = [
        o for o in public_origin.sec_only(_held(files, records, answers=False)) if o.filed > as_of
    ]
    if later:
        named = "; ".join(f"{o.name} (filed {o.filed})" for o in later)
        raise Refused(
            f"Filed after the as-of date {as_of}: {named}. Remove "
            f"{'it' if len(later) == 1 else 'them'}, or set a later as-of date."
        )


def _held(
    files: Path, records: list[public_origin.Record] | None, *, answers: bool
) -> list[public_origin.Record]:
    """``records`` (read from the submission when None) whose stored file still has the recorded
    bytes and, with ``answers``, whose answers are kept."""
    if records is None:
        return public_origin.submission_records(files, answers=answers)
    if answers:
        return public_origin.still_held(records, files, public_origin.submission_answers(files))
    return public_origin.file_held(records, files)


def _written_files(
    files: Path, records: list[public_origin.Record] | None, *, answers: bool
) -> list[public_origin.Written]:
    return [
        r for r in _held(files, records, answers=answers) if isinstance(r, public_origin.Written)
    ]


def refuse_written_for_other_as_of(
    files: Path, as_of: str, records: list[public_origin.Record] | None = None
) -> None:
    """``Refused`` when a file written from publishers' answers was written for another as-of
    date than the draft's (earlier or later): its rates or records are not the run date's."""
    other = [w for w in _written_files(files, records, answers=False) if w.as_of != as_of]
    if other:
        named = "; ".join(f"{w.name} (as of {w.as_of})" for w in other)
        one = len(other) == 1
        raise Refused(
            f"Written for another as-of date: {named}. Remove {'it' if one else 'them'} and add "
            f"{'it' if one else 'them'} again for {as_of}."
        )


def refuse_written_answers_missing(
    files: Path, records: list[public_origin.Record] | None = None
) -> None:
    """``Refused`` when a written file's kept answers are not all held (its bytes cannot be traced
    to what the publishers answered)."""
    held = {w.name for w in _written_files(files, records, answers=True)}
    lost = [w.name for w in _written_files(files, records, answers=False) if w.name not in held]
    if lost:
        one = len(lost) == 1
        raise Refused(
            f"Kept answers missing: {'; '.join(lost)}. Remove {'it' if one else 'them'} and add "
            f"{'it' if one else 'them'} again."
        )


def document_names(root: Path) -> list[str]:
    """The sorted relative names of the source documents the digest covers under ``root``: every
    stored file but the scheduler-written context.json. A link is a ``Refused``."""
    return sorted(rel for rel in _stored(root, strict=True) if rel != _CONTEXT_NAME)


class FolderDigestOptions(TypedDict, total=False):
    preset_modules: Sequence[str]
    cap: str


def legacy_folder_cap(pathway: object) -> Decimal | None:
    """The cap field encoded by historical digest callers that omit an explicit pin."""
    return PATHWAY_CAP_USD.get(cast(PathwayId, pathway)) if isinstance(pathway, str) else None


def folder_digest(
    root: Path,
    answers: Answers,
    *,
    preset_modules: Sequence[str] | None = None,
    file_manifest: Sequence[Sequence[str]] | None = None,
    cap: Decimal | str | None = None,
) -> str:
    """Bind the launch settings and source bytes, preserving the default cap digest format."""
    run = answers["context"].get("run")
    if cap is None and isinstance(run, dict):
        cap = legacy_folder_cap(run.get("pathway"))
    files = (
        [list(item) for item in file_manifest]
        if file_manifest is not None
        else document_manifest(root)
    )
    covered = {
        "context": hashlib.sha256(context_bytes(answers)).hexdigest(),
        "files": files,
        "modules": list(answers["modules"]),
        "max_turns": answers["max_turns"],
        "model": answers["model"],
        "effort": answers["effort"],
        "config": config_for(answers["model"], answers["effort"]),
        "cap": str(cap) if cap is not None else "",
    }
    if "newest_document_date" in answers:
        covered["newest_document_date"] = answers["newest_document_date"]
    if preset_modules is not None:
        covered["preset_modules"] = list(preset_modules)
    text = json.dumps(covered, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def document_manifest(root: Path) -> list[list[str]]:
    """Hash the stored source files once, excluding scheduler-written context.json."""
    files = []
    for rel in document_names(root):
        if rel == NEWS_PACK_FILENAME:
            files.append([rel, _sha256_bytes(_read_regular_bytes(root / rel))])
            continue
        sha = hashlib.sha256()
        with (root / rel).open("rb") as stream:
            while chunk := stream.read(_CHUNK):
                sha.update(chunk)
        files.append([rel, sha.hexdigest()])
    return files


def bound(value: str, prior: str) -> str:
    """``value`` (a digest) with the approved comparison folded in: the frozen history reference, a
    legacy run folder name or ``none`` (owner, 2026-11-12: what CP-8 compares with is part of what
    is approved). Older records without a choice retain their original digest."""
    if not prior:
        return value
    return hashlib.sha256(f"{value}\nprior={prior}".encode()).hexdigest()


def bound_cap(value: str, cap: str) -> str:
    """``value`` (a digest) with a custom run's issued cap folded in: its cap is computed by the
    launcher, so no table holds it and the approval must carry it (PR 7a). Only a custom run's
    digest is folded; every preset's is exactly what it was."""
    return hashlib.sha256(f"{value}\ncap={cap}".encode()).hexdigest()


def digest(
    layout: Layout,
    sid: str,
    answers: Answers,
    *,
    preset_modules: Sequence[str] | None = None,
    cap: Decimal | str | None = None,
) -> str:
    """SHA-256 over the context, each stored file's name and hash, the modules, the turns, the model
    and the effort, approved cap and the analyst's newest-document date override if supplied.

    ``level`` and ``submitted_by`` are not covered: they change what the page shows, not the run.
    The approval's digest is this one with the earlier run named at approval folded in (`bound`)."""
    answers = validated(answers)
    refuse_filed_elsewhere(layout, answers)
    root = files_folder(layout, sid)
    value = folder_digest(root, answers, preset_modules=preset_modules, cap=cap)
    if not root.is_dir():  # a seal renamed the folder before the walk: it saw nothing
        value = folder_digest(
            files_folder(layout, sid), answers, preset_modules=preset_modules, cap=cap
        )
    return value


def _remove(folder: Path) -> None:
    # Fail-open by design: the caller's result is correct whether or not the folder goes, and
    # ``sweep`` removes state/summary-* and stale uploads/<id> folders again, so a leftover is
    # retried. The failure is logged with the folder's name, not hidden.
    try:
        shutil.rmtree(folder)
    except OSError as error:
        log.warning("could not remove %s (%s); the sweep will try again", folder, error)


def release(layout: Layout, sid: str) -> None:
    """Remove ``uploads/<id>`` once its files have moved on to a run; what is left is ``issued``.

    Nothing is removed while ``files`` or ``sealed`` is still there. A failed removal is logged and
    the sweep tries again (see ``_remove``), so the open count is not what depends on it."""
    if not isinstance(sid, str) or not _ID.fullmatch(sid):
        return
    folder = layout.uploads / sid
    with _LOCK:
        if folder.is_symlink() or not folder.is_dir():
            return
        if any(os.path.lexists(folder / name) for name in ("files", "sealed")):
            return
        _remove(folder)


_ISSUED = "issued"


def _issued_lines(folder: Path) -> list[str]:
    path = folder / _ISSUED
    if path.is_symlink():
        return []
    try:
        return path.read_text(encoding="ascii", errors="replace").split()
    except FileNotFoundError:
        return []


def issued(layout: Layout, sid: str) -> str:
    """The digest the latest summary of this submission returned; empty when there is none."""
    return issued_approval(layout, sid).digest


CAP_CHANGED = "The run limit changed since this summary. Review the run again."
NO_SUMMARY_ISSUED = "review the summary again; no summary was issued for this run"
_CAP_LINE = "cap="
_LIMITS_LINE = "limits="
_PRESET_MODULES_LINE = "preset-modules="


@dataclass(frozen=True)
class IssuedApproval:
    digest: str
    prior: str
    cap: str
    encoded_limits: str | None
    preset_modules: tuple[str, ...] | None = None
    actor_id: int | None = None
    actor_name: str | None = None

    def limits(self) -> list[Item] | None:
        if self.encoded_limits is None:
            return None
        try:
            raw = bytes.fromhex(self.encoded_limits).decode("utf-8")
            return approved_summary_limits(json.loads(raw))
        except (ValueError, UnicodeError) as error:
            raise Refused(
                "approved summary limits could not be read; review the summary again"
            ) from error


def _parse_actor_identity(lines: list[str]) -> tuple[int | None, str | None]:
    identity_error = "approved summary identity could not be read; review the summary again"
    account_lines = [line.removeprefix("account=") for line in lines if line.startswith("account=")]
    name_lines = [line.removeprefix("name=") for line in lines if line.startswith("name=")]
    actor_id: int | None = None
    actor_name: str | None = None
    if len(account_lines) > 1 or len(name_lines) > 1:
        raise Refused(identity_error)
    if account_lines:
        raw_id = account_lines[0]
        if not raw_id.isascii() or not raw_id.isdigit() or len(raw_id) > 19:
            raise Refused(identity_error)
        actor_id = int(raw_id)
        if not 1 <= actor_id <= 2**63 - 1:
            raise Refused(identity_error)
    if name_lines:
        try:
            actor_name = bytes.fromhex(name_lines[0]).decode("utf-8")
        except (ValueError, UnicodeError) as error:
            raise Refused(identity_error) from error
        if len(actor_name) > SUBMITTER_AT_MOST or not is_analyst_name(actor_name):
            raise Refused(identity_error)
    if (actor_id is None) != (actor_name is None):
        raise Refused(identity_error)
    return actor_id, actor_name


def _parse_issued_lines(lines: list[str]) -> IssuedApproval:
    # Line 2 is a run folder name from `Scheduler._new_id` (digits and hyphens, never `account=`
    # or `name=`); tests/test_auth_scheduler_actor.py pins that format.
    prior = (
        lines[1] if len(lines) > 1 and not lines[1].startswith((_CAP_LINE, _LIMITS_LINE)) else ""
    )
    actor_id, actor_name = _parse_actor_identity(lines)
    preset_lines = [
        x.removeprefix(_PRESET_MODULES_LINE) for x in lines if x.startswith(_PRESET_MODULES_LINE)
    ]
    if len(preset_lines) > 1:
        raise Refused("approved preset modules could not be read; review the summary again")
    encoded_preset = preset_lines[0] if preset_lines else None
    preset_modules: tuple[str, ...] | None = None
    if encoded_preset is not None:
        try:
            decoded = json.loads(bytes.fromhex(encoded_preset).decode("utf-8"))
        except (ValueError, UnicodeError) as error:
            raise Refused(
                "approved preset modules could not be read; review the summary again"
            ) from error
        if (
            not isinstance(decoded, list)
            or not decoded
            or not all(isinstance(module, str) and module for module in decoded)
            or len(decoded) != len(set(decoded))
        ):
            raise Refused("approved preset modules could not be read; review the summary again")
        preset_modules = tuple(decoded)
    return IssuedApproval(
        digest=lines[0] if lines else "",
        prior=prior,
        cap=next((x.removeprefix(_CAP_LINE) for x in lines[1:] if x.startswith(_CAP_LINE)), ""),
        encoded_limits=next(
            (x.removeprefix(_LIMITS_LINE) for x in lines[1:] if x.startswith(_LIMITS_LINE)), None
        ),
        preset_modules=preset_modules,
        actor_id=actor_id,
        actor_name=actor_name,
    )


def issued_approval(layout: Layout, sid: str) -> IssuedApproval:
    """Read the current approval from one atomic version of the issued file."""
    return _parse_issued_lines(_issued_lines(_folder(layout, sid)))


def issued_prior(layout: Layout, sid: str) -> str:
    """The earlier run the latest summary named (a run folder name, or ``none`` for a first run);
    empty when there is none. It is part of the issued digest."""
    return issued_approval(layout, sid).prior


def issued_cap(layout: Layout, sid: str) -> str:
    """The USD cap the latest summary showed; empty when there is none (a summary made before
    per-pathway caps records none, ruling 2026-11-15-pathway-tiers-and-caps)."""
    return issued_approval(layout, sid).cap


def issued_summary_limits(layout: Layout, sid: str) -> list[Item] | None:
    """The exact non-ready decision items beside the latest issued digest; None for old metadata."""
    return issued_approval(layout, sid).limits()


def _issued_text(approval: IssuedApproval, actor: RunActor | None) -> str:
    encoded = approval.encoded_limits
    if encoded is None:
        encoded = json.dumps(None, ensure_ascii=False).encode("utf-8").hex()
    encoded_preset = (
        json.dumps(list(approval.preset_modules), ensure_ascii=True, separators=(",", ":"))
        .encode("ascii")
        .hex()
        if approval.preset_modules is not None
        else ""
    )
    lines = (
        approval.digest,
        approval.prior,
        _CAP_LINE + approval.cap if approval.cap else "",
        _LIMITS_LINE + encoded,
        _PRESET_MODULES_LINE + encoded_preset if encoded_preset else "",
        f"account={actor.account_id}" if actor else "",
        f"name={actor.analyst_name.encode('utf-8').hex()}" if actor else "",
    )
    return "".join(f"{x}\n" for x in lines if x)


def _write_issued_file(path: Path, temp_prefix: str, text: str) -> None:
    temp = path.parent / f"{temp_prefix}{uuid.uuid4().hex}"
    try:
        temp.write_text(text, encoding="ascii")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _record_issued(
    layout: Layout, sid: str, result: dict[str, Any], actor: RunActor | None = None
) -> None:
    """Replace the submission's issued digest (and the earlier run and the cap the summary showed)
    with ``value`` (none when empty), under the lock."""
    folder = _folder(layout, sid)
    value = result.get("digest", "")
    prior, cap = result.get("prior_choice", ""), result.get("cap", "")
    limits = [
        item
        for item in result.get("items", [])
        if item["outcome"] in ("will_refuse", "gap", "limited", "check")
    ]
    encoded_limits = (
        json.dumps(approved_summary_limits(limits), ensure_ascii=False).encode("utf-8").hex()
    )
    approval = IssuedApproval(
        digest=value,
        prior=prior,
        cap=cap,
        encoded_limits=encoded_limits,
        preset_modules=(
            tuple(result["preset_modules"]) if result.get("preset_modules") is not None else None
        ),
    )
    text = _issued_text(approval, actor)
    with _LOCK:
        if not folder.is_dir():  # the scheduler's release removed it after the check above
            raise Refused("unknown submission")
        if actor is not None and (_is_sealed(folder) or not (folder / "files").is_dir()):
            raise Refused("the submission is being submitted; review it again")
        path = folder / _ISSUED
        if not value:
            path.unlink(missing_ok=True)
            return
        _write_issued_file(path, ".issued-", text)


def summary(
    layout: Layout,
    sid: str,
    answers: object,
    actor: RunActor | None = None,
    *,
    host_private_dir: Path | None = None,
) -> dict[str, Any]:
    """The launcher's own forecast for these files and answers, with the digest to approve.

    The forecast is for the config the answers' model and effort launch with (``runs.config_for``)
    and at the resolved pathway cap, which the submission records beside the digest.
    Submit checks that the approval still agrees with the cap in force.

    The digest it returns is the one approval this service will accept for the submission: it is
    recorded in ``uploads/<id>/issued``, replaced by each later summary and removed when a summary
    returns an error. The context is written to a temporary folder and the run folder is another
    one; both are under the state folder, never in the files, and both are removed. A refusal
    comes back as ``error`` with no digest, and so does a change to the documents while the
    forecast was being made.

    A submission's comparison portfolio (``reference_portfolio``, optional and never a source
    document) is bound in last: the answer then shows it as ``reference_portfolio`` and the digest
    covers it; one that cannot be read is an ``error`` until it is replaced or removed."""
    # Imported here: that module is built on this one's uploads.
    from deploy_workflow.run_start import reference_portfolio

    authorize_draft(layout, sid, actor, bind=True)
    answers = authorized_answers(answers, actor)
    forecast = (
        _summarise(layout, sid, answers)
        if host_private_dir is None
        else _summarise(layout, sid, answers, host_private_dir=host_private_dir)
    )
    result = reference_portfolio.bind(layout, sid, forecast)
    if actor is not None and result.get("digest"):
        result["submitted_by"] = actor.analyst_name
    digest_issued = result.get("digest", "")
    try:
        _record_issued(layout, sid, result, actor)
    except Refused:
        if digest_issued:  # a digest was made for a submission that is not there: not possible
            raise
        # An error answer for an unknown submission has no issued digest to clear; the answer
        # (the refusal text) is still returned unchanged.
    return result


def _document_date_limits(
    answers: Answers, as_of: str, documents: tuple[dict[str, Any], ...]
) -> list[Item]:
    newest = answers.get("newest_document_date") or max(
        (doc["period_end"] for doc in documents if doc.get("period_end")), default=""
    )
    if newest <= as_of:
        return []
    return [
        Item(
            id="form:newest-document-date",
            scope="run",
            outcome="limited",
            reason=(
                f"The as-of date ({as_of}) is before your newest document ({newest}). "
                "Modules may set this document aside."
            ),
            fix="Use an as-of date on or after the newest document date.",
            basis="Date of your newest file",
            evidence="observed offline",
            counted=True,
            inherited_from=[],
        )
    ]


def _high_modules(answers: Answers) -> tuple[str, ...]:
    """The modules the launch sends at high effort when it adds ``--balanced`` (`runs.command`);
    on a config whose own effort is high the launcher sends all of them, so none are named."""
    return (
        BALANCED_HIGH_MODULES if runs.launch_options(answers["model"], answers["effort"])[1] else ()
    )


def _custom_estimate(prepared: Prepared) -> tuple[str, dict[str, Any]]:
    """A custom run's issued cap and the estimate the page shows: each module's figure to the
    cent, the sum, the hold and the cap, from the launcher's own estimate."""
    estimate = prepared.estimate
    if estimate is None:  # not reachable: `prepare` estimates every custom run
        raise Refused("the launcher gave no estimate for this custom selection")
    return str(estimate.cap), {
        "rows": [
            {
                "module": row.module,
                "name": row.name,
                "usd": f"{row.figure:.2f}",
                "measured": row.measured,
                "added": row.added,
                "modules_page_only": row.modules_page_only,
                **(
                    {"phases": [{"name": name, "added": added} for name, added in row.phases]}
                    if row.phases
                    else {}
                ),
            }
            for row in estimate.rows
        ],
        "sum": f"{estimate.total:.2f}",
        "hold": f"{estimate.hold:.2f}",
        "cap": str(estimate.cap),
        "label": ESTIMATE_LABEL,
    }


def _host_search_disclosure(
    case_kind: str, env: Mapping[str, str], *, has_signal: bool, research_modules: tuple[str, ...]
) -> tuple[str, HostSearchSummary]:
    """Build reader-facing host external-search disclosure without echoing secrets or raw values."""
    if case_kind not in {"public", "private"}:
        raise ValueError(f"host search disclosure requires public or private, got {case_kind!r}")
    kind: Literal["public", "private"] = "private" if case_kind == "private" else "public"
    boundary = (
        "For this private case, only the issuer name and public research queries leave; "
        "uploaded documents, file names, and private financial figures are blocked "
        "before any request."
        if kind == "private"
        else "Only the issuer name and public research queries leave; no uploaded document is sent."
    )
    provider = configured_provider(env)
    key = usable_search_key(env)
    depth = configured_search_depth(env)
    provider_name: Literal["tavily"] | None = None
    provider_label: str | None = None
    status: Literal["configured", "unconfigured", "unsupported"] = "unconfigured"
    subject = "CP-NEWS" if research_modules == ("CP-NEWS",) else "The research module"
    searches, uses = "searches", "uses"
    if len(research_modules) > 1:
        subject, searches, uses = "The research modules", "search", "use"
    fallback = f"{subject} {uses} SEC EDGAR and public HTTPS pages."
    if isinstance(provider, LookupRefused):
        status = "unsupported"
        headline = f"Host web search API provider is unsupported. {fallback}"
    elif isinstance(depth, LookupRefused):
        status = "unsupported"
        headline = f"Host web search API depth is unsupported. {fallback}"
    elif key is None:
        headline = f"Host web search API is not configured. {fallback}"
    else:
        provider_name = provider
        provider_label = _PROVIDER_LABELS[provider_name]
        status = "configured"
        headline = (
            f"{subject} {searches} via host Search API ({provider_label}), "
            "SEC EDGAR, and public HTTPS pages."
        )
    destinations = (
        [provider_label, "SEC EDGAR", "Public HTTPS pages"]
        if provider_label is not None
        else ["SEC EDGAR", "Public HTTPS pages"]
    )
    return (
        f"{headline} {boundary}",
        HostSearchSummary(
            provider=provider_name,
            provider_label=provider_label,
            provider_status=status,
            case_kind=kind,
            destinations=destinations,
            signal_archive=has_signal,
        ),
    )


def _host_search_fields(
    layout: Layout,
    prepared: Prepared,
    case_kind: str,
    config: str,
    *,
    web_lookup_on: bool,
) -> dict[str, Any]:
    research = tuple(module for module in WEB_LOOKUP_MODULES if module in prepared.ordered)
    if not (
        research
        and case_kind in {"public", "private"}
        and host_web_search_run(config)
        and web_lookup_on
    ):
        return {}
    has_signal = "CP-DR" in research and (layout.root / "signal" / "signal.db").is_file()
    disclosure, host_search = _host_search_disclosure(
        case_kind, os.environ, has_signal=has_signal, research_modules=research
    )
    return {"copilot_search": disclosure, "host_search": host_search}


def _check_custom_summary_cap(prepared: Prepared, limit: Decimal) -> None:
    if prepared.plan.run.pathway == CUSTOM and prepared.plan.provider_cap_usd > limit:
        raise Refused("This custom selection exceeds the configured run limit.")


def _summarise(
    layout: Layout, sid: str, answers: object, *, host_private_dir: Path | None = None
) -> dict[str, Any]:
    try:
        answers = validated(answers)
        config = config_for(answers["model"], answers["effort"])
    except Refused as refusal:
        return {"error": str(refusal)}
    files = files_folder(layout, sid)
    with _SUMMARY_LOCK:
        layout.state.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="summary-", dir=layout.state))
        try:
            try:
                run = load_context(context_bytes(answers))
                refuse_deactivated(run.run.pathway)
                new_cap = new_run_cap(
                    run.run.pathway,
                    host_private_dir=host_private_dir,
                    shared_root=layout.root,
                    fallback_caps=cast("Mapping[str, Decimal]", PATHWAY_CAP_USD),
                )
                custom = run.run.pathway == CUSTOM
                cap = None if custom else new_cap
                try:
                    before_manifest = document_manifest(files)
                    before = folder_digest(files, answers, file_manifest=before_manifest, cap=cap)
                except OSError as error:
                    log.warning("summary %s: the files could not be read: %s", sid, error)
                    return {"error": _CHANGED}
                refuse_filed_elsewhere(layout, answers)
                refuse_filed_after_as_of(files, run.run.as_of)
                refuse_written_for_other_as_of(files, run.run.as_of)
                refuse_written_answers_missing(files)
                if len(run.identity.issuer_id) > MAX_ISSUER_ID:
                    raise Refused(
                        f"issuer_id is {len(run.identity.issuer_id)} characters; "
                        f"use at most {MAX_ISSUER_ID}"
                    )
                context_dir = work / "context"
                context_dir.mkdir()
                context = context_dir / _CONTEXT_NAME
                context.write_bytes(context_bytes(answers))
                try:
                    prepared = prepare(
                        context,
                        files,
                        work / "run",
                        config=config,
                        cap=cap,
                        modules=answers["modules"] or None,
                        # What the launch will send at high effort: the launcher's own set
                        # (--balanced), so the summary and the launch compute one cap.
                        high_modules=_high_modules(answers),
                        web_search=web_search_run(config, STANDING_RULING),
                        # The summary prepares in a temporary folder, so it names where the
                        # earlier runs are: the launcher's own `_engine` folder.
                        workspace=layout.engine,
                        signal_root=layout.root,
                    )
                    after_manifest = document_manifest(files)
                    after = folder_digest(files, answers, file_manifest=after_manifest, cap=cap)
                    if before != after or before_manifest != after_manifest:
                        return {"error": _CHANGED}
                    _check_custom_summary_cap(prepared, new_cap)
                    preset_modules = (
                        tuple(m for m in prepared.ordered if m != "CP-8")
                        + (("CP-MODEL",) if "CP-MODEL" in prepared.selected_modules else ())
                        if not answers["modules"]
                        else None
                    )
                    approval_source_digest = (
                        folder_digest(
                            files,
                            answers,
                            preset_modules=preset_modules,
                            file_manifest=after_manifest,
                            cap=cap,
                        )
                        if preset_modules is not None
                        else after
                    )
                except OSError as error:  # a file went away while it was being read: it changed
                    log.warning("summary %s: the files could not be read: %s", sid, error)
                    return {"error": _CHANGED}
                # Bind the server's frozen comparison inputs into the approval digest.
                chosen = cpos_history.store_approved(
                    layout.engine,
                    prepared.directory,
                    prepared.plan,
                    _sha256_bytes(context_bytes(answers)),
                )
            except (
                CapResolutionError,
                SignalAuthorityRevoked,
                ValueError,
            ) as refusal:  # Refused, ContextRefused and LaunchRefused included
                return {"error": _preparation_error(refusal, files, work)}
            issued_cap_text, shown_estimate = _custom_estimate(prepared) if custom else ("", None)
            approved = bound(approval_source_digest, chosen)
            web_lookup_on = (
                settled_web_lookup("default", prepared.ordered, prepared.plan.run.case_kind, None)
                == "on"
            )
            return {
                "digest": bound_cap(approved, issued_cap_text) if custom else approved,
                "prior_choice": chosen,
                "prior_history": [
                    {"id": pin.folder, "as_of": pin.as_of, "pathway": pin.pathway}
                    for pin in prepared.plan.prior_runs
                ],
                "overflow_count": prepared.plan.overflow_count,
                "prior": None
                if prepared.prior is None
                else {
                    "id": prepared.prior.folder,
                    "as_of": prepared.prior.as_of,
                    "pathway": prepared.prior.pathway,
                },
                "error": "",
                "modules": list(prepared.ordered),
                **({"preset_modules": list(preset_modules)} if preset_modules is not None else {}),
                "items": [
                    *prepared.expectations,
                    *_document_date_limits(answers, run.run.as_of, prepared.documents),
                ],
                "documents": list(prepared.documents),
                "sector_rv": _rv_readiness(prepared.sector_rv),
                "ignored": list(prepared.ignored),
                "omitted": list(prepared.omitted),
                "omitted_titles": list(prepared.omitted_titles),
                "changes": (prepared.public_changes or prepared.changes).removeprefix("changes: "),
                # The launcher's own statement for this prepared run, under the setting Submit
                # launches with: `runs.command` passes no --web-lookup or --web-host, so the
                # default rule, no case hosts and the run folder not yet started. The SEC line
                # names the variable, never its value.
                "lookup": list(_lookup_lines(prepared, "default", (), os.environ)),
                # Whether the research module will have the lookup tools (fetch_page, the SEC
                # tools) in that run: the launcher's own rule under the same setting, so the
                # review can say what a lookup sends (finance.yahoo.com sees the ticker).
                "web_lookup": web_lookup_on,
                # Whether the research module searches the web, from the launcher's own rule
                # (`web_search_on`, the one behind its `Web:` line), for the review to state.
                "web_search": web_search_on(prepared, config, STANDING_RULING),
                **_host_search_fields(
                    layout,
                    prepared,
                    run.run.case_kind,
                    config,
                    web_lookup_on=web_lookup_on,
                ),
                "model": answers["model"],
                "effort": answers["effort"],
                "cap": issued_cap_text if custom else str(cap),
                **({"estimate": shown_estimate} if shown_estimate is not None else {}),
            }
        finally:
            _remove(work)


def _sweep_state_entry(entry: Path, now: float) -> None:
    if entry.is_symlink():
        return
    if entry.name.startswith("summary-") and entry.is_dir():
        if now - entry.stat().st_mtime >= STALE_SECONDS:
            _remove(entry)
    elif (
        entry.name.startswith(".resume-")
        and entry.name.endswith(".issued")
        and entry.is_file()
        and now - entry.lstat().st_mtime >= STALE_SECONDS
    ):
        try:
            entry.unlink(missing_ok=True)
        except OSError as error:
            # Documented fail-open: logged, and the next sweep retries.
            log.warning("could not remove stale %s (%s); the sweep will try again", entry, error)


def sweep(layout: Layout, now: float, keep: Collection[str] = ()) -> None:
    """Delete each ``uploads/<id>``, ``state/summary-*``, and stale ``.resume-*.issued`` not
    modified for ``STALE_SECONDS``.

    A submission with an upload in flight, or whose id is in ``keep`` (one the scheduler still
    holds a queued record for), is kept. Other entries are left."""
    if layout.uploads.is_dir():
        for entry in layout.uploads.iterdir():
            if not _ID.fullmatch(entry.name) or entry.is_symlink() or not entry.is_dir():
                continue
            with _LOCK:
                if _PENDING.get(entry.name) or entry.name in keep:
                    continue
                if now - entry.stat().st_mtime >= STALE_SECONDS:
                    _remove(entry)
    if layout.state.is_dir():
        for entry in layout.state.iterdir():
            _sweep_state_entry(entry, now)


@dataclass(frozen=True)
class AcceptedHandoff:
    module_id: str
    fingerprint: str
    folder: Path
    request_sha256: str
    response_sha256: str
    review_sha256: str
    compaction_sha256: str
    method_checks_sha256: str
    cash_bridge_sha256: str
    signal_authority_sha256: str = ""


_OPTIONAL_HANDOFF_NOTES = (
    f"1{cpos.COMPACTION_NOTE}",
    f"1{method_scripts.RECORD_SUFFIX}",
    f"1{cpos.CASH_BRIDGE_NOTE}",
    f"1{SIGNAL_AUTHORITY_NOTE}",
)


def _accepted_tuple(
    handoff: AcceptedHandoff,
) -> tuple[str, str, str, str, str, str, str, str, str]:
    return (
        handoff.module_id,
        handoff.fingerprint,
        handoff.request_sha256,
        handoff.response_sha256,
        handoff.review_sha256,
        handoff.compaction_sha256,
        handoff.method_checks_sha256,
        handoff.cash_bridge_sha256,
        handoff.signal_authority_sha256,
    )


@dataclass(frozen=True)
class ResumePlan:
    source_record: runs.Record
    context_bytes: bytes
    source_files: tuple[tuple[str, str], ...]
    ordered: tuple[str, ...]
    accepted: tuple[AcceptedHandoff, ...]
    remaining: tuple[str, ...]
    prior_choice: str
    prior_info: dict[str, str] | None
    config: str
    cap: Decimal
    cap_ceiling: Decimal
    previous_cap: Decimal
    hold: Decimal
    estimated_remaining: Decimal | None
    estimate_note: str
    previous_spent: Decimal | None
    previous_unsettled: Decimal | None
    live_web_files: tuple[tuple[str, str], ...]
    reference_portfolio_files: tuple[tuple[str, str], ...]
    approved_summary_limits: list[Item]
    web_lookup: bool
    web_search: bool
    digest: str
    prior_history: tuple[dict[str, str], ...] = ()
    overflow_count: int = 0
    prior_handoffs: tuple[tuple[str, str], ...] = ()
    resume_hybrid: cpos_launch.ResumeHybridPin | None = None


def _fp_dir_accepted_fast(fp_dir: Path, *, require_sealed: bool = False) -> bool:
    try:
        req = json.loads(_read_regular_bytes(fp_dir / "1.request.json"))
        resp = _read_regular_bytes(fp_dir / "1.response.md")
        review = json.loads(_read_regular_bytes(fp_dir / "1.review.json"))
    except (OSError, ValueError, TypeError):
        return False
    if not (
        isinstance(req, dict)
        and req.get("retained_response_sha256") is None
        and isinstance(review, dict)
        and review.get("issues") == []
        and review.get("response_sha256") == _sha256_bytes(resp)
    ):
        return False
    sig_path = fp_dir / f"1{SIGNAL_AUTHORITY_NOTE}"
    if "signal_authority_sha256" in review:
        if sig_path.is_symlink() or not sig_path.is_file():
            return False
        return bool(
            _sha256_bytes(_read_regular_bytes(sig_path)) == review["signal_authority_sha256"]
        )
    return not require_sealed and not os.path.lexists(sig_path)


def _first_planned_module(run_dir: Path, manifest: dict[str, Any] | None) -> str | None:
    workflow = (
        manifest
        if manifest is not None
        else json.loads(_read_regular_bytes(run_dir / "workflow.json"))
    )
    if not isinstance(workflow, dict):
        return None
    run_meta = workflow.get("run")
    if not isinstance(run_meta, dict):
        return None
    requested = run_meta.get("requested_modules")
    if not isinstance(requested, list) or not all(isinstance(m, str) for m in requested):
        return None
    planned = tuple(m for m in plan_modules(tuple(requested)) if m != runs.FORECAST_CODE)
    return planned[0] if planned else None


def can_resume_fast(
    layout: Layout,
    record: runs.Record,
    *,
    manifest: dict[str, Any] | None = None,
    states: Mapping[str, str] | None = None,
) -> bool:
    """Strictly O(1), read-only check whether ``record`` has at least one reusable first module."""
    try:
        if record.status not in runs.RESUMABLE_STATUSES or not _valid_run_id(record.id):
            return False
        refuse_deactivated(record.pathway)
        runs.cap_of(record)
        drop = layout.drops / record.id
        run_dir = layout.runs / record.id
        if (
            drop.is_symlink()
            or not drop.is_dir()
            or run_dir.is_symlink()
            or not run_dir.is_dir()
            or any(run_dir.glob("completed-*.json"))
            or os.path.lexists(run_dir / srv.RECEIPT_FILENAME)
        ):
            return False
        with open_regular(drop / _CONTEXT_NAME):
            pass
        with open_regular(run_dir / "workflow.json"):
            pass
        first = _first_planned_module(run_dir, manifest)
        req_root = run_dir / "requests"
        req_dir = req_root / (first or "")
        if (
            not first
            or (states is not None and states.get(first) != "done")
            or req_root.is_symlink()
            or not req_root.is_dir()
            or req_dir.is_symlink()
            or not req_dir.is_dir()
        ):
            return False
        return any(
            _fp_dir_accepted_fast(
                fp_dir,
                require_sealed=first == "CP-NEWS"
                or (record.signal_authority_required and first not in record.retained_modules),
            )
            for fp_dir in req_dir.iterdir()
            if not fp_dir.is_symlink() and fp_dir.is_dir()
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def _load_resumable_record(
    layout: Layout,
    run_id: str,
    *,
    copilot_models: Mapping[str, frozenset[str]] | None,
    active_pids_checked: bool,
) -> tuple[runs.Record, str, bool]:
    _require_run_id(run_id)
    record_path = layout.state / f"{run_id}.json"
    if not os.path.lexists(record_path):
        raise NotFound("unknown run")
    if record_path.is_symlink():
        raise Refused("unknown run")
    with open_regular(record_path):
        pass
    try:
        old_record = runs._load(record_path)
    except ValueError as err:
        raise Refused("this run's record could not be read") from err
    if old_record.status not in runs.RESUMABLE_STATUSES:
        raise Refused("Only a stopped, capped, or interrupted run can be resumed.")
    if not active_pids_checked and old_record.pid > 0 and runs.alive(old_record.pid):
        raise Refused("This run's process is still running.")
    try:
        runs._check_options(old_record)
        refuse_deactivated(old_record.pathway)
        runs.cap_of(old_record)
        config, balanced = runs.launch_options(old_record.model, old_record.effort)
    except ValueError as err:
        raise Refused(str(err)) from err
    if not old_record.config and copilot_models is not None:
        raise Refused(
            "This run predates Copilot routing and cannot be resumed; "
            "start a new run from these files instead."
        )
    if old_record.effort not in runs.available_choices(copilot_models).get(old_record.model, ()):
        raise Refused("This model and effort are unavailable on the Copilot seat.")
    return old_record, config, balanced


def _hash_drop_sources(drop: Path) -> tuple[tuple[str, str], ...]:
    stored = _walk_regular_tree(drop, "run drop")
    return tuple(
        (rel, _digest(drop / PurePosixPath(rel), stored[rel]))
        for rel in sorted(stored)
        if rel != _CONTEXT_NAME
    )


def _hash_regular_dir(root: Path, label: str) -> tuple[tuple[str, str], ...]:
    stored = _walk_regular_tree(root, label)
    return tuple((rel, _digest(root / PurePosixPath(rel), stored[rel])) for rel in sorted(stored))


def _inspect_drop_sources(
    layout: Layout, drop: Path, old_record: runs.Record, old_plan: cpos.HandoffPlan
) -> tuple[bytes, tuple[tuple[str, str], ...]]:
    context_raw = _read_regular_bytes(drop / _CONTEXT_NAME)
    try:
        ctx = load_context(context_raw)
        ctx_obj = json.loads(context_raw.decode("utf-8"))
    except (ValueError, UnicodeError) as err:
        raise Refused("The earlier run's context.json could not be read.") from err
    if not isinstance(ctx_obj, dict) or ctx.run.pathway != old_record.pathway:
        raise Refused("The earlier run's context.json does not match its run record.")
    refuse_filed_elsewhere(layout, cast(Answers, {"context": ctx_obj}))
    source_files = _hash_drop_sources(drop)
    xlsx_sources = {
        rel: _read_regular_bytes(drop / PurePosixPath(rel))
        for rel, _ in source_files
        if rel.lower().endswith(".xlsx")
    }
    if xlsx_sources:
        try:
            inspection = srv.inspect_sources(
                xlsx_sources, case_kind=old_plan.run.case_kind, refresh_configured=True
            )
        except ValueError as err:
            raise Refused(str(err)) from err
        if any(book.has_bloomberg_formulas for book in inspection.workbooks):
            raise Refused(
                "This run includes a Bloomberg-formula Sector RV workbook, which cannot be "
                "resumed; start a new run from these files instead."
            )
    return context_raw, source_files


def _verify_plan_parity(old_plan: cpos.HandoffPlan, prepared: Prepared) -> None:
    same = (
        prepared.plan.run == old_plan.run
        and prepared.plan.publish_forecast == old_plan.publish_forecast
        and prepared.plan.cp5_hybrid == old_plan.cp5_hybrid
        and prepared.plan.cp5_hybrid_mode == old_plan.cp5_hybrid_mode
        and prepared.plan.selection == old_plan.selection
        and prepared.plan.prior == old_plan.prior
        and prepared.plan.prior_runs == old_plan.prior_runs
        and prepared.plan.overflow_count == old_plan.overflow_count
        and prepared.plan.valuation_market == old_plan.valuation_market
        and {k: v.sha256 for k, v in prepared.plan.sources.items()}
        == {k: v.sha256 for k, v in old_plan.sources.items()}
        and {k: v.sha256 for k, v in prepared.plan.instructions.items()}
        == {k: v.sha256 for k, v in old_plan.instructions.items()}
    )
    if not same:
        raise Refused(
            "The run's source files, prior run, or instructions have changed since it ran; "
            "start a new run from these files instead."
        )


def _verify_live_state(
    old_run_dir: Path, prepared: Prepared, config: str, run_id: str
) -> tuple[str, bool, Decimal | None, Decimal | None, bool]:
    live_dir = old_run_dir / "live"
    if live_dir.is_symlink() or (live_dir / "web").is_symlink():
        raise Refused("The earlier run's live state contains a symbolic link.")
    if os.path.lexists(live_dir) and not live_dir.is_dir():
        raise Refused("The earlier run's live state is not a folder.")
    expected_web_lookup = settled_web_lookup(
        "default", prepared.ordered, prepared.plan.run.case_kind, None
    )
    expected_web_search = web_search_on(prepared, config, STANDING_RULING)
    loop_path = live_dir / "loop.json"
    require_search_counts = False
    if os.path.lexists(loop_path):
        try:
            loop_data = json.loads(_read_regular_bytes(loop_path).decode("utf-8"))
        except (ValueError, UnicodeError) as err:
            raise Refused("The earlier run's live loop.json could not be read.") from err
        if not isinstance(loop_data, dict):
            raise Refused("The earlier run's live loop.json is invalid.")
        require_search_counts = "web_search_accounting" in loop_data
        if require_search_counts and loop_data["web_search_accounting"] != "search_counts/1":
            raise Refused("The earlier run's web search accounting version is invalid.")
        recorded_lookup = "on" if loop_data.get("web_lookup") is True else "off"
        if (
            loop_data.get("config") != config
            or loop_data.get("execution") != "live-provider"
            or recorded_lookup != expected_web_lookup
        ):
            raise Refused(
                "The earlier run's configuration or web lookup setting changed; "
                "start a new run from these files instead."
            )
    previous_spent: Decimal | None = None
    previous_unsettled: Decimal | None = None
    if live_dir.is_dir():
        try:
            snaps = budget.read_reservation_snapshot(live_dir)
            settled = budget.exact_sum(
                m.settled_usd
                for m in snaps
                if m.status in ("settled", "overrun") and m.settled_usd is not None
            )
            previous_unsettled = budget.exact_sum(
                m.usd for m in snaps if m.status in ("unknown", None)
            )
            previous_spent = budget.exact_sum((settled, previous_unsettled))
        except (budget.BudgetError, OSError) as err:
            if isinstance(err, budget.BudgetError) and "symbolic link" in str(err):
                raise Refused("The earlier run's live state contains a symbolic link.") from err
            # Documented fail-open: historical spend is display-only on the resume summary.
            log.warning("resume %s: budget markers unreadable (%s)", run_id, err)
    return (
        expected_web_lookup,
        expected_web_search,
        previous_spent,
        previous_unsettled,
        require_search_counts,
    )


def _read_web_dir_hashes(
    web_dir: Path,
) -> tuple[dict[str, tuple[str, int]], dict[str, bytes]] | None:
    if web_dir.is_symlink():
        raise Refused("The earlier run's web artifacts contain a symbolic link.")
    if not web_dir.is_dir():
        return None
    web_files: dict[str, tuple[str, int]] = {}
    raw_files: dict[str, bytes] = {}
    for entry in web_dir.iterdir():
        if entry.is_symlink():
            raise Refused("The earlier run's web artifacts contain a symbolic link.")
        if entry.is_dir() or not entry.is_file():
            return None
        raw = _read_regular_bytes(entry)
        web_files[entry.name] = (_sha256_bytes(raw), len(raw))
        if entry.name in ("index.jsonl", weblookup.SEARCH_COUNTS_FILE) or entry.name.endswith(
            (".pdf", ".pdf.txt")
        ):
            raw_files[entry.name] = raw
    return web_files, raw_files


def _verify_pdf_sidecar(
    row: weblookup.Retained,
    web_files: Mapping[str, tuple[str, int]],
    raw_files: Mapping[str, bytes],
) -> str | None:
    sidecar = f"{row.sha256}.pdf.txt"
    sidecar_meta = web_files.get(sidecar)
    if row.pdf_text_sha256 is not None:
        if sidecar_meta is None or sidecar_meta[0] != row.pdf_text_sha256:
            raise ResearchError("Missing or altered PDF text sidecar")
    elif sidecar_meta is not None:
        expected = weblookup.legacy_pdf_sidecar_bytes(raw_files[f"{row.sha256}.pdf"])
        if raw_files[sidecar] != expected:
            raise ResearchError("Altered legacy PDF text sidecar")
    return sidecar if sidecar_meta is not None else None


def _verified_web_pages(
    web_files: Mapping[str, tuple[str, int]], raw_files: Mapping[str, bytes]
) -> set[str]:
    names = {"index.jsonl"}
    for row in weblookup.parse_retained_rows_bytes(raw_files["index.jsonl"]):
        body = weblookup._body_name(row.sha256, row.content_type)
        if web_files.get(body) != (row.sha256, row.bytes):
            raise ResearchError("Missing or altered web body")
        names.add(body)
        if body.endswith(".pdf"):
            sidecar = _verify_pdf_sidecar(row, web_files, raw_files)
            if sidecar is not None:
                names.add(sidecar)
    return names


def _verify_live_web_folder(
    live_dir: Path, *, require_search_counts: bool = False, required_modules: Collection[str] = ()
) -> tuple[tuple[str, str], ...] | None:
    web_dir = live_dir / "web"
    if not os.path.lexists(web_dir):
        return None if require_search_counts else ()
    scanned = _read_web_dir_hashes(web_dir)
    if scanned is None:
        return None
    web_files, raw_files = scanned
    counts_raw = raw_files.get(weblookup.SEARCH_COUNTS_FILE)
    if require_search_counts and counts_raw is None:
        return None
    allowed: set[str] = set()
    try:
        if counts_raw is not None:
            counts = weblookup.parse_search_counts_bytes(
                counts_raw, allowed_modules=WEB_LOOKUP_MODULES
            )
            if require_search_counts and not set(required_modules).issubset(counts):
                raise ResearchError("Missing planned web search counter")
            allowed.add(weblookup.SEARCH_COUNTS_FILE)
        if raw_files.get("index.jsonl", b"").endswith(b"\n"):
            allowed.update(_verified_web_pages(web_files, raw_files))
    except (ResearchError, OSError, ValueError):
        return None
    if not allowed or web_files.keys() != allowed:
        return None
    return tuple(sorted((name, sha) for name, (sha, _) in web_files.items()))


def _verify_module_web_citations(
    live_dir: Path,
    module_id: str,
    resp_bytes: bytes,
    *,
    hosted_search: bool,
) -> bool:
    try:
        known = weblookup.known_pages(live_dir, module=module_id)
    except (ResearchError, OSError):
        return False
    text = resp_bytes.decode("utf-8")
    return not (
        web_source_issues(text)
        or weblookup.web_handoff_issues(text, known, hosted_search=hosted_search)
    )


def _optional_artifact_sha(fp_dir: Path, filename: str) -> str:
    path = fp_dir / filename
    if path.is_symlink():
        raise Refused("The earlier run's request artifacts contain a symbolic link.")
    if not os.path.lexists(path):
        return ""
    return _sha256_bytes(_read_regular_bytes(path))


def _parse_signal_authority(
    raw: bytes | None,
    review: Mapping[str, Any],
    module_id: str,
    require_sealed: bool,
) -> tuple[str, AdmittedSignalSet] | None:
    if "signal_authority_sha256" in review:
        expected = review["signal_authority_sha256"]
        if not isinstance(expected, str) or raw is None or _sha256_bytes(raw) != expected:
            return None
        try:
            return expected, AdmittedSignalSet.from_bytes(raw)
        except SignalAuthorityRevoked:
            return None
    if raw is not None or module_id == "CP-NEWS" or require_sealed:
        return None
    return "", AdmittedSignalSet()


def _run_requires_signal_seal(req_root: Path) -> bool:
    if not req_root.is_dir():
        return False
    if os.path.lexists(req_root / "CP-NEWS") or any(
        p.is_symlink() or p.is_file() for p in req_root.glob(f"*/*/1{SIGNAL_AUTHORITY_NOTE}")
    ):
        return True
    for rev_path in req_root.glob("*/*/1.review.json"):
        if rev_path.is_file() and not rev_path.is_symlink():
            try:
                rev = json.loads(_read_regular_bytes(rev_path).decode("utf-8"))
            except (OSError, ValueError, UnicodeError):
                return True
            if isinstance(rev, dict) and "signal_authority_sha256" in rev:
                return True
    return False


def _legacy_attempt_source(
    layout: Layout, record: runs.Record, module_id: str, fingerprint: str
) -> tuple[str, Path] | None:
    """Trace a retained module to the approved run that originally accepted it."""
    if module_id == "CP-NEWS" or is_audit_id(module_id):
        return None
    seen = {record.id}
    while record.resumed_from and module_id in record.retained_modules:
        parent_id = record.resumed_from
        if not _valid_run_id(parent_id) or parent_id in seen:
            return None
        seen.add(parent_id)
        path = layout.state / f"{parent_id}.json"
        with open_regular(path):
            record = runs._load(path)
        if record.id != parent_id:
            return None
    if (
        record.signal_authority_required
        or not record.digest
        or not (record.submission or record.resumed_from)
    ):
        return None
    run_dir = layout.runs / record.id
    req_root = run_dir / "requests"
    module_dir = req_root / module_id
    attempt = module_dir / fingerprint
    for directory in (run_dir, req_root, module_dir, attempt):
        _require_plain_dir(directory, "legacy handoff origin")
    if _run_requires_signal_seal(req_root):
        return None
    return record.id, attempt


def _verified_legacy_attempt(
    layout: Layout, record: runs.Record, handoff: AcceptedHandoff
) -> str | None:
    source = _legacy_attempt_source(layout, record, handoff.module_id, handoff.fingerprint)
    if source is None:
        return None
    run_id, attempt = source
    for name, digest in (
        ("1.request.json", handoff.request_sha256),
        ("1.response.md", handoff.response_sha256),
        ("1.review.json", handoff.review_sha256),
    ):
        if _sha256_bytes(_read_regular_bytes(attempt / name)) != digest:
            return None
    return run_id


def _read_accepted_fp(
    fp_dir: Path,
    expected_req: bytes,
    *,
    module_id: str = "",
    require_sealed: bool = False,
) -> tuple[bytes, bytes, bytes, str, str, str, str, AdmittedSignalSet] | None:
    req_path = fp_dir / "1.request.json"
    resp_path = fp_dir / "1.response.md"
    review_path = fp_dir / "1.review.json"
    for path in (req_path, resp_path, review_path):
        if path.is_symlink():
            raise Refused("The earlier run's request artifacts contain a symbolic link.")
    if not all(os.path.lexists(path) for path in (req_path, resp_path, review_path)):
        return None
    req_bytes = _read_regular_bytes(req_path)
    resp_bytes = _read_regular_bytes(resp_path)
    review_bytes = _read_regular_bytes(review_path)
    if req_bytes != expected_req:
        return None
    try:
        review = json.loads(review_bytes.decode("utf-8"))
    except (ValueError, UnicodeError):
        return None
    if (
        not isinstance(review, dict)
        or review.get("issues") != []
        or review.get("response_sha256") != _sha256_bytes(resp_bytes)
    ):
        return None
    sig_path = fp_dir / f"1{SIGNAL_AUTHORITY_NOTE}"
    if sig_path.is_symlink():
        raise Refused("The earlier run's request artifacts contain a symbolic link.")
    sig = None
    sig_exists = os.path.lexists(sig_path)
    if not sig_exists or isinstance(review.get("signal_authority_sha256"), str):
        sig_raw = _read_regular_bytes(sig_path) if sig_exists else None
        sig = _parse_signal_authority(sig_raw, review, module_id, require_sealed)
    if sig is None:
        return None
    compaction_sha = _optional_artifact_sha(fp_dir, f"1{cpos.COMPACTION_NOTE}")
    method_checks_sha = _optional_artifact_sha(fp_dir, f"1{method_scripts.RECORD_SUFFIX}")
    cash_bridge_sha = _optional_artifact_sha(fp_dir, f"1{cpos.CASH_BRIDGE_NOTE}")
    return (
        req_bytes,
        resp_bytes,
        review_bytes,
        compaction_sha,
        method_checks_sha,
        cash_bridge_sha,
        sig[0],
        sig[1],
    )


def _module_task_sources(
    prepared: Prepared,
    module_id: str,
    sources: Mapping[str, bytes],
    supplied: Mapping[str, bytes],
    signal_root: Path | None,
) -> dict[str, bytes] | None:
    if module_id == "CP-8":
        if prepared.plan.prior is None:
            return None
        try:
            pack = prepared.plan.comparison_pack(sources, supplied)
        except (ValueError, ArithmeticError):
            return None
        return {**module_sources(sources, module_id), PACK_NAME: pack}
    non_prior = {k: v for k, v in sources.items() if not k.startswith(PRIOR_PREFIX)}
    sealed_raw = non_prior.get(NEWS_PACK_SEALED_NAME)
    if module_id == "CP-NEWS" and sealed_raw is not None:
        try:
            view_res = build_news_pack_model_view(sealed_raw, signal_root=signal_root)
        except (ValueError, TypeError):
            return None
        return module_sources(non_prior, module_id, news_pack_view=view_res.view_bytes)
    return module_sources(non_prior, module_id)


def _task_plan(prepared: Prepared) -> tuple[tuple[str, ...], dict[str, set[str]]]:
    producers = dependencies(prepared.ordered)
    mode = cpos.effective_hybrid_mode(prepared.plan.cp5_hybrid, prepared.plan.cp5_hybrid_mode)
    if mode is None:
        return prepared.ordered, producers
    return hybrid_order(prepared.ordered, mode=mode), hybrid_dependencies(producers, mode=mode)


def _module_task_inputs_with_signal(
    prepared: Prepared,
    module_id: str,
    pinned: tuple[Mapping[str, bytes], Mapping[str, bytes]],
    deps: tuple[Mapping[str, bytes], Mapping[str, set[str]]],
    signal_root: Path | None,
) -> tuple[dict[str, bytes], dict[str, bytes], str, bytes] | None:
    sources, instructions = pinned
    accepted_bytes, producers = deps
    task_order, _ = _task_plan(prepared)
    supplied = {m: accepted_bytes[m] for m in task_order if m in producers[module_id]}
    task_sources = _module_task_sources(prepared, module_id, sources, supplied, signal_root)
    if task_sources is None:
        return None
    inputs: dict[str, object] = {
        "run": prepared.plan.run.model_dump(mode="json"),
        "module_id": module_id,
        "instructions": instructions[module_id].decode("utf-8"),
        "sources": {k: _sha256_bytes(v) for k, v in task_sources.items()},
        "handoffs": {k: _sha256_bytes(v) for k, v in supplied.items()},
        "retained_response_sha256": None,
    }
    text_pins = {
        k: pin.sha256 for k, pin in prepared.plan.source_text_pins.items() if k in task_sources
    }
    if text_pins:
        inputs["source_text_pins"] = text_pins
    fp = cpos.request_fingerprint(inputs)
    task = cpos.HandoffTask(
        prepared.plan.run, module_id, instructions[module_id], task_sources, supplied, 1, ()
    )
    expected_req = json.dumps(
        {**inputs, "attempt": 1, "feedback": request_notices(task)}, sort_keys=True, indent=2
    ).encode()
    return task_sources, supplied, fp, expected_req


def _module_task_inputs(
    prepared: Prepared,
    module_id: str,
    pinned: tuple[Mapping[str, bytes], Mapping[str, bytes]],
    accepted_bytes: Mapping[str, bytes],
    producers: Mapping[str, set[str]],
) -> tuple[dict[str, bytes], dict[str, bytes], str, bytes] | None:
    return _module_task_inputs_with_signal(
        prepared, module_id, pinned, (accepted_bytes, producers), None
    )


def _verify_signal_sets(
    admitted_sets: Collection[AdmittedSignalSet], layout_root: Path | None
) -> None:
    try:
        admitted = AdmittedSignalSet()
        for admitted_set in admitted_sets:
            admitted = admitted.union(admitted_set)
        if admitted.items:
            verify_admitted_signal(admitted, cpos.make_signal_authority_verifier(layout_root))
    except SignalAuthorityRevoked as exc:
        raise Refused(str(exc)) from exc


@dataclass(frozen=True)
class _ReuseContext:
    prepared: Prepared
    task_order: tuple[str, ...]
    producers: Mapping[str, set[str]]
    pinned: tuple[Mapping[str, bytes], Mapping[str, bytes]]
    req_root: Path
    require_sealed: bool
    check_fn: Callable[[cpos.HandoffTask, bytes], tuple[str, ...]]
    expected_web_search: bool
    expected_web_lookup: str
    old_run_dir: Path
    origin: tuple[Layout, runs.Record] | None


def _reusable_module_handoff(
    ctx: _ReuseContext,
    module_id: str,
    accepted_bytes: Mapping[str, bytes],
) -> tuple[AcceptedHandoff, AdmittedSignalSet, bytes] | None:
    _, instructions = ctx.pinned
    layout_root = ctx.origin[0].root if ctx.origin else None
    built = _module_task_inputs_with_signal(
        ctx.prepared, module_id, ctx.pinned, (accepted_bytes, ctx.producers), layout_root
    )
    if built is None:
        return None
    task_sources, supplied, fp, expected_req = built
    mod_dir = ctx.req_root / module_id
    fp_dir = mod_dir / fp
    if mod_dir.is_symlink() or fp_dir.is_symlink():
        raise Refused("The earlier run's request artifacts contain a symbolic link.")
    loaded = (
        _read_accepted_fp(
            fp_dir, expected_req, module_id=module_id, require_sealed=ctx.require_sealed
        )
        if fp_dir.is_dir()
        else None
    )
    if loaded is None:
        return None
    req_bytes, resp_bytes, review_bytes, comp_sha, chk_sha, bridge_sha, sig_sha, sig_set = loaded
    task = cpos.HandoffTask(
        ctx.prepared.plan.run,
        module_id,
        instructions[module_id],
        MappingProxyType(task_sources),
        MappingProxyType(supplied),
        1,
        (),
        accepted=cpos.check_reads(ctx.task_order, ctx.producers, accepted_bytes, module_id),
        prior_issues=(),  # `_read_accepted_fp` returns only a response with no issues
    )
    case_kind = ctx.prepared.plan.run.case_kind
    if cpos._checked_task(
        replace(task, feedback=request_notices(task)), resp_bytes, ctx.check_fn
    ) or (
        web_lookup_offered(ctx.expected_web_lookup, module_id, case_kind)
        and not _verify_module_web_citations(
            ctx.old_run_dir / "live",
            module_id,
            resp_bytes,
            hosted_search=web_search_offered(ctx.expected_web_search, module_id, case_kind),
        )
    ):
        return None
    handoff = AcceptedHandoff(
        module_id=module_id,
        fingerprint=fp,
        folder=fp_dir,
        request_sha256=_sha256_bytes(req_bytes),
        response_sha256=_sha256_bytes(resp_bytes),
        review_sha256=_sha256_bytes(review_bytes),
        compaction_sha256=comp_sha,
        method_checks_sha256=chk_sha,
        cash_bridge_sha256=bridge_sha,
        signal_authority_sha256=sig_sha,
    )
    legacy_bad = (
        ctx.origin is not None
        and not sig_sha
        and _verified_legacy_attempt(*ctx.origin, handoff) is None
    )
    return None if legacy_bad else (handoff, sig_set, resp_bytes)


def _collect_reusable_accepted(
    old_run_dir: Path,
    prepared: Prepared,
    expected_web_search: bool,
    *,
    expected_web_lookup: str = "off",
    origin: tuple[Layout, runs.Record] | None = None,
) -> list[AcceptedHandoff]:
    """Every accepted module of the stopped run that can be reused, in plan order.

    A module is reused when its own answer is accepted and verified and every module it reads
    from the plan is reused too. One that cannot be reused is skipped, with everything that reads
    from it at any depth, and collection goes on (D1085)."""
    sources = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.sources)
    instructions = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.instructions)
    task_order, producers = _task_plan(prepared)
    check_fn = checker(prepared.layout)
    req_root = old_run_dir / "requests"
    if req_root.is_symlink():
        raise Refused("The earlier run's request artifacts contain a symbolic link.")
    layout_root = origin[0].root if origin else None
    require_sealed = origin is None and _run_requires_signal_seal(req_root)
    ctx = _ReuseContext(
        prepared=prepared,
        task_order=task_order,
        producers=producers,
        pinned=(sources, instructions),
        req_root=req_root,
        require_sealed=require_sealed,
        check_fn=check_fn,
        expected_web_search=expected_web_search,
        expected_web_lookup=expected_web_lookup,
        old_run_dir=old_run_dir,
        origin=origin,
    )
    accepted_bytes: dict[str, bytes] = {}  # only the reused modules
    accepted_list: list[AcceptedHandoff] = []
    accepted_signal_sets: list[AdmittedSignalSet] = []
    for module_id in task_order:
        if any(m in task_order and m not in accepted_bytes for m in producers[module_id]):
            continue  # reads a module that is not reused: never built on a missing upstream
        reused = _reusable_module_handoff(ctx, module_id, accepted_bytes)
        if reused is None:
            continue
        handoff, sig_set, resp_bytes = reused
        accepted_list.append(handoff)
        accepted_signal_sets.append(sig_set)
        accepted_bytes[module_id] = resp_bytes
    if not accepted_list:
        raise Refused(
            "No accepted modules from this run can be reused; "
            "start a new run from these files instead."
        )
    _verify_signal_sets(accepted_signal_sets, layout_root)
    return accepted_list


def _module_estimate_usd(
    module_id: str,
    audits: set[str],
    high_set: set[str],
    fan_in: Mapping[str, set[str]],
) -> Decimal:
    if module_id in audits:
        figures = MODULE_ESTIMATE_USD["CP-5"]
        figure = figures.high if module_id in high_set else figures.medium
    else:
        figures = MODULE_ESTIMATE_USD[module_id]
        figure = figures.high if module_id in high_set else figures.medium
        if module_id == "CP-5":
            figure = figure * len(fan_in[module_id]) / cpos_custom.CP5_MEASURED_HANDOFFS
        elif module_id == "CP-8":
            figure = figure * len(fan_in[module_id]) / cpos_custom.CP8_MEASURED_HANDOFFS
    return figure.quantize(cpos_custom.CENT, rounding=ROUND_HALF_UP)


def _estimate_remaining(
    old_record: runs.Record,
    prepared: Prepared,
    remaining: tuple[str, ...],
    balanced: bool,
) -> Decimal | None:
    ordered = prepared.ordered
    mode = cpos.effective_hybrid_mode(prepared.plan.cp5_hybrid, prepared.plan.cp5_hybrid_mode)
    audits = {aid for aid, _ in cpos_cp5_plan.audit_targets(ordered, mode)} if mode else set()
    if old_record.model != DEFAULT_MODEL or not all(
        m in MODULE_ESTIMATE_USD or m in audits for m in remaining
    ):
        return None
    if not remaining:
        return Decimal("0.00")
    high_set = (
        set(ordered)
        if old_record.effort == "high"
        else (set(BALANCED_HIGH_MODULES) if balanced else set())
    )
    if mode is not None:
        high_set.update(cpos_cp5_plan.high_audits(ordered, high_set, mode))
    fan_in = dependencies(ordered)
    return sum(
        (_module_estimate_usd(m, audits, high_set, fan_in) for m in remaining),
        Decimal("0.00"),
    )


def _compute_resume_budget(
    old_record: runs.Record,
    prepared: Prepared,
    remaining: tuple[str, ...],
    balanced: bool,
    cap_ceiling: Decimal,
) -> tuple[Decimal | None, Decimal, str]:
    estimated_remaining = _estimate_remaining(old_record, prepared, remaining, balanced)
    if old_record.pathway == CUSTOM:
        if prepared.estimate is None:
            raise Refused("the launcher gave no estimate for this custom selection")
        fresh_cap = Decimal(prepared.estimate.cap)
        if fresh_cap > cap_ceiling:
            raise CostRefused(
                "The custom selection's spending cap now exceeds the earlier run's cap; "
                "start a new run from these files instead.",
                "This run's limit configuration changed and needs review. "
                "Start a new run from these files instead.",
            )
        return (
            estimated_remaining,
            fresh_cap,
            (
                "Custom selections keep their computed spending cap; already-accepted modules are "
                "skipped without charging."
            ),
        )
    if estimated_remaining is not None:
        raw_cap = Decimal(
            int((estimated_remaining + prepared.hold).to_integral_value(ROUND_CEILING))
        )
        fresh_cap = min(cap_ceiling, raw_cap)
        if fresh_cap < prepared.hold:
            fresh_cap = cap_ceiling
        note = (
            "Delivery only: all analytical modules are already accepted and will be skipped "
            "without model calls."
            if not remaining
            else ""
        )
        return estimated_remaining, fresh_cap, note
    note = (
        "Per-module USD estimates are measured for GPT runs only; this resume uses the "
        "pathway's spending cap ceiling."
        if old_record.model != DEFAULT_MODEL
        else "One or more remaining modules are not in the measured estimate table; "
        "this resume uses the spending cap ceiling."
    )
    return None, cap_ceiling, note


@dataclass(frozen=True)
class _ResumeDigestInput:
    """Canonical inputs bound into the staged resume digest."""

    resumed_from: str
    context_sha256: str
    source_files: tuple[tuple[str, str], ...]
    modules: tuple[str, ...]
    max_turns: int
    model: str
    effort: str
    config: str
    prior_choice: str
    cap: str
    newest_document_date: str
    accepted_tuples: tuple[tuple[str, ...], ...]
    live_web_files: tuple[tuple[str, str], ...]
    reference_portfolio_files: tuple[tuple[str, str], ...]
    prior_handoffs: tuple[tuple[str, str], ...] = ()
    preset_modules: tuple[str, ...] | None = None
    resume_hybrid: cpos_launch.ResumeHybridPin | None = None
    resume_trust: tuple[str, ...] | None = None


def _resume_digest(data: _ResumeDigestInput) -> str:
    payload: dict[str, Any] = {
        "kind": "resume/1",
        "resumed_from": data.resumed_from,
        "context": data.context_sha256,
        "files": [[rel, sha] for rel, sha in sorted(data.source_files)],
        "modules": list(data.modules),
        "max_turns": data.max_turns,
        "model": data.model,
        "effort": data.effort,
        "config": data.config,
        "prior": data.prior_choice,
        "prior_handoffs": [[name, sha] for name, sha in sorted(data.prior_handoffs)],
        "cap": data.cap,
        "retained_modules": [item[0] for item in data.accepted_tuples],
        # The cash bridge and signal authority hashes join only where present, so a legacy folder
        # without them hashes identically to before they were added.
        "accepted_handoffs": [
            list(
                item[:9]
                if len(item) > 8 and item[8]
                else (item[:8] if any(item[7:8]) else item[:7])
            )
            for item in data.accepted_tuples
        ],
        "live_web": [[name, sha] for name, sha in sorted(data.live_web_files)],
        "reference_portfolio": [[rel, sha] for rel, sha in sorted(data.reference_portfolio_files)],
    }
    if data.newest_document_date:
        payload["newest_document_date"] = data.newest_document_date
    if data.preset_modules is not None:
        payload["preset_modules"] = list(data.preset_modules)
    if data.resume_hybrid is not None:
        payload["cp5_hybrid"] = data.resume_hybrid
    if data.resume_trust is not None:
        payload["trust_prompts"] = data.resume_trust
    text = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return _sha256_bytes(text.encode("ascii"))


def _ref_portfolio_files(layout: Layout, run_id: str) -> tuple[tuple[str, str], ...]:
    base = layout.engine / "reference_portfolios"
    runs_dir = base / "runs"
    ref_dir = runs_dir / run_id
    for folder in (base, runs_dir, ref_dir):
        if folder.is_symlink():
            raise Refused("The earlier run's reference portfolio contains a symbolic link.")
    if not os.path.lexists(ref_dir):
        return ()
    return _hash_regular_dir(ref_dir, "reference portfolio")


def _resume_limits(old_record: runs.Record, prepared: Prepared) -> list[Item]:
    date_answers = cast(
        Answers,
        {"newest_document_date": old_record.newest_document_date}
        if old_record.newest_document_date
        else {},
    )
    items = [
        *prepared.expectations,
        *_document_date_limits(
            date_answers, prepared.plan.run.as_of.isoformat(), prepared.documents
        ),
    ]
    return [item for item in items if item["outcome"] in ("will_refuse", "gap", "limited", "check")]


def _read_old_plan(old_run_dir: Path) -> cpos.HandoffPlan:
    workflow_path = old_run_dir / "workflow.json"
    if workflow_path.is_symlink():
        raise Refused("The earlier run's workflow.json is a symbolic link.")
    try:
        old_plan = cpos.HandoffPlan.validate_historical_json(_read_regular_bytes(workflow_path))
    except (ValueError, Refused) as err:
        raise Refused("The earlier run's workflow.json could not be read.") from err
    if (
        old_plan.execution != "live-provider"
        or old_plan.max_attempts != 1
        or old_plan.test_adaptations != ()
        or old_plan.retained_handoffs
    ):
        raise Refused("This run cannot be resumed.")
    return old_plan


def _prepare_resume_candidate(
    layout: Layout,
    work: Path,
    drop: Path,
    old_record: runs.Record,
) -> tuple[Prepared, str, bool, Decimal, Decimal]:
    if not old_record.modules and (old_record.preset_modules is None):
        raise Refused(
            "This default module approval cannot be verified. "
            "To continue, start a new run from these files instead."
        )
    try:
        config, balanced = runs.launch_options(old_record.model, old_record.effort)
        previous_cap = runs.cap_of(old_record)
        cap_ceiling = admitted_run_ceiling(previous_cap, old_record.pathway)
    except (ValueError, KeyError) as err:
        raise Refused(str(err)) from err
    high_modules = BALANCED_HIGH_MODULES if balanced else ()
    custom = old_record.pathway == CUSTOM
    old_plan = _read_old_plan(layout.runs / old_record.id)
    unpinned_pdfs = tuple(
        name for name in old_plan.sources if name not in old_plan.source_text_pins
    )
    pinned_pdfs = {name: pin.sha256 for name, pin in old_plan.source_text_pins.items()}
    try:
        ctx_sha = _sha256_bytes(_read_regular_bytes(drop / _CONTEXT_NAME))
        prior_arg = cpos_history.store_approved(
            layout.engine,
            layout.runs / old_record.id,
            old_plan,
            ctx_sha,
        )
        if prior_arg != "none":
            cpos_history.load_approved(
                layout.engine,
                prior_arg,
                ctx_sha,
                signal_authority_verifier=cpos.make_signal_authority_verifier(layout.root),
            )
        prepared = prepare(
            drop / _CONTEXT_NAME,
            drop,
            work / "run",
            config=config,
            cap=None if custom else cap_ceiling,
            modules=old_record.modules or None,
            approved_preset_modules=old_record.preset_modules,
            high_modules=high_modules,
            web_search=web_search_run(config, STANDING_RULING),
            workspace=layout.engine,
            approved_history=prior_arg,
            refresh_rv=False,
            signal_root=layout.root,
            resume_hybrid=(old_plan.cp5_hybrid, old_plan.cp5_hybrid_mode),
            resume_trust=cpos_launch.retained_trust_prompts(layout.runs / old_record.id, old_plan),
            unpinned_pdfs=unpinned_pdfs,
            pinned_pdfs=pinned_pdfs,
        )
    except (LaunchRefused, SignalAuthorityRevoked, ValueError) as err:
        raise Refused(_preparation_error(err, layout.runs / old_record.id, drop)) from err
    _verify_plan_parity(old_plan, prepared)
    return prepared, config, balanced, cap_ceiling, previous_cap


def _collect_live_web_files(
    old_run_dir: Path,
    prepared: Prepared,
    exp_lookup: str,
    require_search_counts: bool,
) -> tuple[tuple[str, str], ...]:
    live_dir = old_run_dir / "live"
    lookup_modules = web_lookup_modules(prepared.ordered, exp_lookup, prepared.plan.run.case_kind)
    has_web_module = any(module in WEB_LOOKUP_MODULES for module in prepared.ordered)
    if not (
        require_search_counts
        or lookup_modules
        or (has_web_module and os.path.lexists(live_dir / "web"))
    ):
        return ()
    verified = _verify_live_web_folder(
        live_dir,
        require_search_counts=require_search_counts,
        required_modules=tuple(m for m in prepared.ordered if m in WEB_LOOKUP_MODULES),
    )
    if verified is None:
        raise Refused(
            "The earlier run's web lookup artifacts are missing or invalid; "
            "start a new run from these files instead."
        )
    return verified


def _build_resume_plan(
    layout: Layout,
    old_record: runs.Record,
    context_raw: bytes,
    source_files: tuple[tuple[str, str], ...],
    work: Path,
) -> ResumePlan:
    old_run_dir = layout.runs / old_record.id
    drop = layout.drops / old_record.id
    prepared, config, balanced, cap_ceiling, previous_cap = _prepare_resume_candidate(
        layout, work, drop, old_record
    )
    exp_lookup, exp_search, prev_spent, prev_unsettled, require_search_counts = _verify_live_state(
        old_run_dir, prepared, config, old_record.id
    )
    accepted_list = _collect_reusable_accepted(
        old_run_dir,
        prepared,
        exp_search,
        expected_web_lookup=exp_lookup,
        origin=(layout, old_record),
    )
    live_web_files = _collect_live_web_files(
        old_run_dir, prepared, exp_lookup, require_search_counts
    )
    reused = {h.module_id for h in accepted_list}
    task_order, _ = _task_plan(prepared)
    remaining = tuple(m for m in task_order if m not in reused)
    est_rem, fresh_cap, est_note = _compute_resume_budget(
        old_record, prepared, remaining, balanced, cap_ceiling
    )
    ref_files = _ref_portfolio_files(layout, old_record.id)
    if (
        _hash_drop_sources(drop) != source_files
        or _read_regular_bytes(drop / _CONTEXT_NAME) != context_raw
    ):
        raise Refused(_CHANGED)
    accepted_tuples = tuple(_accepted_tuple(h) for h in accepted_list)
    prior_choice = cpos_history.store_approved(
        layout.engine, prepared.directory, prepared.plan, _sha256_bytes(context_raw)
    )
    prior_handoffs = tuple(
        sorted(
            (k, v.sha256) for k, v in prepared.plan.sources.items() if k.startswith(PRIOR_PREFIX)
        )
    )
    prior_info = (
        None
        if prepared.prior is None
        else {
            "id": prepared.prior.folder,
            "as_of": prepared.prior.as_of,
            "pathway": prepared.prior.pathway,
        }
    )
    resume_hybrid = (prepared.plan.cp5_hybrid, prepared.plan.cp5_hybrid_mode)
    digest_value = _resume_digest(
        _ResumeDigestInput(
            resumed_from=old_record.id,
            context_sha256=_sha256_bytes(context_raw),
            source_files=source_files,
            modules=old_record.modules,
            max_turns=old_record.max_turns,
            model=old_record.model,
            effort=old_record.effort,
            config=config,
            prior_choice=prior_choice,
            cap=str(fresh_cap),
            newest_document_date=old_record.newest_document_date,
            accepted_tuples=accepted_tuples,
            live_web_files=live_web_files,
            reference_portfolio_files=ref_files,
            prior_handoffs=prior_handoffs,
            preset_modules=old_record.preset_modules,
            resume_hybrid=resume_hybrid,
            resume_trust=cpos_launch.retained_trust_prompts(prepared.directory, prepared.plan),
        )
    )
    return ResumePlan(
        source_record=old_record,
        context_bytes=context_raw,
        source_files=source_files,
        ordered=prepared.ordered,
        accepted=tuple(accepted_list),
        remaining=remaining,
        prior_choice=prior_choice,
        prior_info=prior_info,
        prior_history=tuple(
            {"id": p.folder, "as_of": p.as_of, "pathway": p.pathway}
            for p in prepared.plan.prior_runs
        ),
        overflow_count=prepared.plan.overflow_count,
        config=config,
        cap=fresh_cap,
        cap_ceiling=cap_ceiling,
        previous_cap=previous_cap,
        hold=prepared.hold,
        estimated_remaining=est_rem,
        estimate_note=est_note,
        previous_spent=prev_spent,
        previous_unsettled=prev_unsettled,
        live_web_files=live_web_files,
        reference_portfolio_files=ref_files,
        approved_summary_limits=_resume_limits(old_record, prepared),
        web_lookup=exp_lookup == "on",
        web_search=exp_search,
        digest=digest_value,
        prior_handoffs=prior_handoffs,
        resume_hybrid=resume_hybrid,
    )


def inspect_resume(
    layout: Layout,
    run_id: str,
    *,
    actor: RunActor | None = None,
    copilot_models: Mapping[str, frozenset[str]] | None = None,
    active_pids_checked: bool = False,
) -> ResumePlan:
    """Verify and plan resuming a stopped run into a fresh run folder without mutating the old
    run directory."""
    del actor  # reserved for caller context; actor identity is bound in resume_preview
    with _SUMMARY_LOCK:
        old_record, _, _ = _load_resumable_record(
            layout, run_id, copilot_models=copilot_models, active_pids_checked=active_pids_checked
        )
        drop = layout.drops / run_id
        old_run_dir = layout.runs / run_id
        if (
            drop.is_symlink()
            or not drop.is_dir()
            or old_run_dir.is_symlink()
            or not old_run_dir.is_dir()
        ):
            raise Refused("The earlier run's source or run folder is missing.")
        try:
            lock_cm = run_lock._single_writer(old_run_dir)
            lock_cm.__enter__()
        except run_lock.RunDirBusy as err:
            raise Refused("This run is still active and cannot be resumed yet.") from err
        except OSError as err:
            raise Refused("The earlier run folder could not be locked for resume.") from err
        try:
            if any(old_run_dir.glob("completed-*.json")):
                raise Refused("This run already completed; open its report or start a new run.")
            if os.path.lexists(old_run_dir / srv.RECEIPT_FILENAME):
                raise Refused(
                    "This run used a refreshed Bloomberg Sector RV workbook and cannot be "
                    "resumed; start a new run from these files instead."
                )
            old_plan = _read_old_plan(old_run_dir)
            context_raw, source_files = _inspect_drop_sources(layout, drop, old_record, old_plan)
            layout.state.mkdir(parents=True, exist_ok=True)
            work = Path(tempfile.mkdtemp(prefix="summary-", dir=layout.state))
            try:
                return _build_resume_plan(layout, old_record, context_raw, source_files, work)
            finally:
                _remove(work)
        finally:
            lock_cm.__exit__(None, None, None)


def _resume_actor_tag(actor: RunActor | None) -> str:
    return f"a{actor.account_id}" if actor is not None else "local"


def _resume_issued_path(layout: Layout, run_id: str, actor: RunActor | None) -> Path:
    _require_run_id(run_id)
    return layout.state / f".resume-{run_id}-{_resume_actor_tag(actor)}.issued"


def _write_resume_issued(
    layout: Layout, run_id: str, plan: ResumePlan, actor: RunActor | None
) -> None:
    layout.state.mkdir(parents=True, exist_ok=True)
    path = _resume_issued_path(layout, run_id, actor)
    approval = IssuedApproval(
        digest=plan.digest,
        prior=plan.prior_choice,
        cap=str(plan.cap),
        encoded_limits=json.dumps(
            approved_summary_limits(plan.approved_summary_limits), ensure_ascii=False
        )
        .encode("utf-8")
        .hex(),
    )
    text = _issued_text(approval, actor)
    _write_issued_file(path, f".resume-{run_id}-{_resume_actor_tag(actor)}.tmp-", text)


def resume_preview(
    layout: Layout,
    run_id: str,
    *,
    actor: RunActor | None = None,
    copilot_models: Mapping[str, frozenset[str]] | None = None,
    active_pids_checked: bool = False,
) -> dict[str, Any]:
    """Inspect a stopped run, persist a per-actor resume approval, and return its summary."""
    plan = inspect_resume(
        layout,
        run_id,
        actor=actor,
        copilot_models=copilot_models,
        active_pids_checked=active_pids_checked,
    )
    _write_resume_issued(layout, run_id, plan, actor)
    rec = plan.source_record
    submitted_by = (
        actor.analyst_name
        if actor is not None
        else (rec.submitted_by if is_analyst_name(rec.submitted_by) else "")
    )
    return {
        "run_id": rec.id,
        "issuer_id": rec.issuer_id,
        "issuer_name": rec.issuer_name,
        "as_of": rec.as_of,
        "pathway": rec.pathway,
        "model": rec.model,
        "effort": rec.effort,
        "status": rec.status,
        "reason": rec.reason,
        "accepted_modules": [h.module_id for h in plan.accepted if not is_audit_id(h.module_id)],
        "remaining_modules": [m for m in plan.remaining if not is_audit_id(m)],
        "ordered_modules": list(plan.ordered),
        "cap": str(plan.cap),
        "cap_ceiling": str(plan.cap_ceiling),
        "previous_cap": str(plan.previous_cap),
        "hold": f"{plan.hold:.2f}",
        "estimated_remaining": (
            None if plan.estimated_remaining is None else f"{plan.estimated_remaining:.2f}"
        ),
        "estimate_note": plan.estimate_note,
        "previous_spent": None if plan.previous_spent is None else f"{plan.previous_spent:.2f}",
        "previous_unsettled": (
            None if plan.previous_unsettled is None else f"{plan.previous_unsettled:.2f}"
        ),
        "prior": plan.prior_info,
        "prior_history": list(plan.prior_history),
        "overflow_count": plan.overflow_count,
        "prior_choice": plan.prior_choice,
        "web_lookup": plan.web_lookup,
        "web_search": plan.web_search,
        "actor_locked": actor is not None,
        "submitted_by": submitted_by,
        "digest": plan.digest,
    }


def issued_resume_approval(
    layout: Layout, run_id: str, actor: RunActor | None = None
) -> IssuedApproval:
    """Read the per-actor issued resume approval for ``run_id``."""
    path = _resume_issued_path(layout, run_id, actor)
    if path.is_symlink() or not os.path.lexists(path):
        return _parse_issued_lines([])
    lines = _read_regular_bytes(path).decode("ascii", errors="replace").split()
    return _parse_issued_lines(lines)


def clear_resume_approval(layout: Layout, run_id: str, actor: RunActor | None = None) -> None:
    """Remove the per-actor issued resume approval for ``run_id``."""
    _resume_issued_path(layout, run_id, actor).unlink(missing_ok=True)


def _require_plain_dir(path: Path, label: str) -> None:
    if path.is_symlink() or not path.is_dir():
        raise Refused(f"{label} is missing or a symbolic link")


def _copy_verified(src: Path, dst: Path, expected_sha: str) -> None:
    if src.is_symlink():
        raise Refused(f"{src.name!r} is a symbolic link")
    dst.parent.mkdir(parents=True, exist_ok=True)
    raw = _read_regular_bytes(src)
    if _sha256_bytes(raw) != expected_sha:
        raise Refused(f"{src.name!r} changed while staging the resumed run")
    with dst.open("xb") as out:
        out.write(raw)


def _stage_accepted_handoffs(run_stage: Path, accepted: tuple[AcceptedHandoff, ...]) -> None:
    file_names = ("1.request.json", "1.response.md", "1.review.json", *_OPTIONAL_HANDOFF_NOTES)
    for handoff in accepted:
        _require_plain_dir(handoff.folder.parent, f"module folder {handoff.module_id}")
        _require_plain_dir(handoff.folder, f"handoff folder {handoff.module_id}")
        dst_fp = run_stage / "requests" / handoff.module_id / handoff.fingerprint
        for name, sha in zip(file_names, _accepted_tuple(handoff)[2:], strict=True):
            if sha:
                _refuse_links(handoff.folder, [name])
                _copy_verified(handoff.folder / name, dst_fp / name, sha)


def _unlink_or_rmtree(path: Path) -> None:
    if not os.path.lexists(path):
        return
    try:
        if path.is_symlink() or not path.is_dir():
            path.unlink(missing_ok=True)
        else:
            shutil.rmtree(path)
    except OSError as error:
        log.warning("resume cleanup: could not remove %s (%s)", path, error)


def cleanup_staged_resume(layout: Layout, new_id: str, *, include_ref: bool = True) -> None:
    """Remove all staged folders for ``new_id`` on rollback."""
    _require_run_id(new_id)
    targets = [layout.drops / new_id, layout.runs / new_id]
    targets.append(public_origin.run_file(layout.engine, new_id))
    targets.append(layout.engine / public_origin.FOLDER / new_id)
    if include_ref:
        targets.append(layout.engine / "reference_portfolios" / "runs" / new_id)
    for target in targets:
        _unlink_or_rmtree(target)


@dataclass(frozen=True)
class _StageTargets:
    """Staging folder paths for each resume tree."""

    drop_stage: Path
    run_stage: Path
    ref_stage: Path | None


def _copy_resume_trees(
    layout: Layout,
    plan: ResumePlan,
    old_id: str,
    targets: _StageTargets,
) -> None:
    targets.drop_stage.mkdir(parents=True)
    old_drop = layout.drops / old_id
    _require_plain_dir(old_drop, "earlier drop folder")
    _refuse_links(old_drop, [_CONTEXT_NAME])
    _copy_verified(
        old_drop / _CONTEXT_NAME,
        targets.drop_stage / _CONTEXT_NAME,
        _sha256_bytes(plan.context_bytes),
    )
    for rel, sha in plan.source_files:
        _refuse_links(old_drop, rel.split("/"))
        _copy_verified(old_drop / PurePosixPath(rel), targets.drop_stage / PurePosixPath(rel), sha)
    old_run = layout.runs / old_id
    _require_plain_dir(old_run, "earlier run folder")
    _require_plain_dir(old_run / "requests", "earlier requests folder")
    targets.run_stage.mkdir(parents=True)
    if plan.resume_hybrid is not None:
        (targets.run_stage / cpos_launch.RESUME_HYBRID_PIN).write_text(
            json.dumps(plan.resume_hybrid), encoding="utf-8"
        )
    _stage_accepted_handoffs(targets.run_stage, plan.accepted)
    if plan.live_web_files:
        old_live = old_run / "live"
        old_web = old_live / "web"
        _require_plain_dir(old_live, "earlier live folder")
        _require_plain_dir(old_web, "earlier live/web folder")
        new_web = targets.run_stage / "live" / "web"
        for name, sha in plan.live_web_files:
            _refuse_links(old_web, name.split("/"))
            _copy_verified(old_web / name, new_web / name, sha)
    if plan.reference_portfolio_files and targets.ref_stage is not None:
        ref_base = layout.engine / "reference_portfolios"
        ref_runs = ref_base / "runs"
        old_ref = ref_runs / old_id
        _require_plain_dir(ref_base, "reference portfolios folder")
        _require_plain_dir(ref_runs, "reference portfolio runs folder")
        _require_plain_dir(old_ref, "earlier reference portfolio folder")
        targets.ref_stage.mkdir(parents=True)
        for rel, sha in plan.reference_portfolio_files:
            _refuse_links(old_ref, rel.split("/"))
            _copy_verified(
                old_ref / PurePosixPath(rel), targets.ref_stage / PurePosixPath(rel), sha
            )


def stage_resume_files(
    layout: Layout, plan: ResumePlan, new_id: str
) -> tuple[Path, Path, Path | None]:
    """Atomically stage verified source, handoff, live/web, and reference portfolio files."""
    _require_run_id(new_id)
    old_id = _require_run_id(plan.source_record.id)
    if new_id.endswith(".json") or old_id.endswith(".json"):  # no record file can carry its name
        raise Refused("unknown run")
    ref_base = layout.engine / "reference_portfolios"
    ref_runs = ref_base / "runs"
    records = layout.engine / public_origin.FOLDER
    for check in (layout.engine, layout.drops, layout.runs, ref_base, ref_runs, records):
        if check.is_symlink():
            raise Refused("target storage contains a symbolic link")
    drop_final = layout.drops / new_id
    run_final = layout.runs / new_id
    include_ref = bool(plan.reference_portfolio_files)
    ref_final = (ref_runs / new_id) if include_ref else None
    kept_final = (public_origin.run_file(layout.engine, new_id), records / new_id)
    for final in (drop_final, run_final, ref_runs / new_id, *kept_final):
        if os.path.lexists(final):
            raise Refused(f"destination {final.name!r} already exists")
    tag = uuid.uuid4().hex
    drop_stage = layout.drops / f".stage-{new_id}-{tag}"
    run_stage = layout.runs / f".stage-{new_id}-{tag}"
    ref_stage = (ref_runs / f".stage-{new_id}-{tag}") if include_ref else None
    try:
        _copy_resume_trees(layout, plan, old_id, _StageTargets(drop_stage, run_stage, ref_stage))
        os.replace(drop_stage, drop_final)
        os.replace(run_stage, run_final)
        if ref_stage is not None and ref_final is not None:
            os.replace(ref_stage, ref_final)
        # The fetched files' origins go with the copied drop; each is re-checked when read.
        try:
            public_origin.copy_run(layout.engine, old_id, new_id)
        except public_origin.RecordsUnreadable as error:
            log.warning("resume %s: the kept records were not copied: %s", old_id, error)
            raise Refused(
                "The earlier run's origin records cannot be read, so it cannot be resumed."
            ) from None
        except public_origin.AnswersChanged as error:
            log.warning("resume %s: the kept records were not copied: %s", old_id, error)
            raise Refused(
                "The earlier run's kept answers are missing or changed, so it cannot be resumed."
            ) from None
        except OSError as error:
            log.warning("resume %s: the kept records were not copied: %s", old_id, error)
            raise Refused(
                "The earlier run's origin records could not be copied; try again."
            ) from None
        return drop_final, run_final, ref_final
    except BaseException:
        for temp_path in (drop_stage, run_stage, ref_stage):
            if temp_path is not None:
                _unlink_or_rmtree(temp_path)
        cleanup_staged_resume(layout, new_id, include_ref=include_ref)
        raise


def _read_staged_handoff(
    req_root: Path, module_id: str, *, require_sealed: bool = False
) -> tuple[AcceptedHandoff, AdmittedSignalSet]:
    mod_dir = req_root / module_id
    if mod_dir.is_symlink() or not mod_dir.is_dir():
        raise Refused("staged module folder missing")
    entries = list(mod_dir.iterdir())
    if len(entries) != 1 or entries[0].is_symlink() or not entries[0].is_dir():
        raise Refused("staged module must have one fingerprint folder")
    fp_dir = entries[0]
    required = {"1.request.json", "1.response.md", "1.review.json"}
    compaction_name, checks_name, bridge_name, sig_name = _OPTIONAL_HANDOFF_NOTES
    allowed = required | set(_OPTIONAL_HANDOFF_NOTES)
    hashes: dict[str, str] = {}
    raw_by_name: dict[str, bytes] = {}
    for item in fp_dir.iterdir():
        if item.is_symlink() or item.is_dir() or not item.is_file() or item.name not in allowed:
            raise Refused("unexpected entry in staged handoff folder")
        raw = _read_regular_bytes(item)
        raw_by_name[item.name] = raw
        hashes[item.name] = _sha256_bytes(raw)
    if not required <= hashes.keys():
        raise Refused("missing required staged handoff file")
    try:
        review = json.loads(raw_by_name["1.review.json"].decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise Refused("invalid staged review file") from exc
    if not isinstance(review, dict):
        raise Refused("invalid staged review file")
    sig = _parse_signal_authority(raw_by_name.get(sig_name), review, module_id, require_sealed)
    if sig is None:
        raise Refused("staged signal authority missing or invalid")
    return (
        AcceptedHandoff(
            module_id=module_id,
            fingerprint=fp_dir.name,
            folder=fp_dir,
            request_sha256=hashes["1.request.json"],
            response_sha256=hashes["1.response.md"],
            review_sha256=hashes["1.review.json"],
            compaction_sha256=hashes.get(compaction_name, ""),
            method_checks_sha256=hashes.get(checks_name, ""),
            cash_bridge_sha256=hashes.get(bridge_name, ""),
            signal_authority_sha256=sig[0],
        ),
        sig[1],
    )


def _read_staged_live_web(run_dir: Path) -> tuple[tuple[str, str], ...]:
    live_dir = run_dir / "live"
    if not os.path.lexists(live_dir):
        return ()
    _require_plain_dir(live_dir, "staged live dir")
    live_entries = list(live_dir.iterdir())
    if len(live_entries) != 1 or live_entries[0].name != "web":
        raise Refused("unexpected entry in staged live folder")
    web_dir = live_entries[0]
    _require_plain_dir(web_dir, "staged live/web")
    files: list[tuple[str, str]] = []
    for entry in web_dir.iterdir():
        if entry.is_symlink() or entry.is_dir() or not entry.is_file():
            raise Refused("invalid entry in staged live/web")
        files.append((entry.name, _sha256_bytes(_read_regular_bytes(entry))))
    if not files:
        raise Refused("staged live/web is empty")
    return tuple(sorted(files))


def _validate_staged_run_children(run_dir: Path) -> None:
    run_children = {entry.name: entry for entry in run_dir.iterdir()}
    run_children.pop(cpos_launch.RESUME_HYBRID_PIN, None)  # verified by read_resume_hybrid
    if not run_children.keys() <= {"requests", "live"} or "requests" not in run_children:
        raise Refused("unexpected entry in staged run folder")
    if any(entry.is_symlink() or not entry.is_dir() for entry in run_children.values()):
        raise Refused("invalid entry in staged run folder")


def _staged_prior_handoffs(
    layout: Layout, record: runs.Record, ctx: Any
) -> tuple[tuple[str, str], ...]:
    if record.prior == NO_PRIOR:
        return ()
    if cpos_history.APPROVED_SET.fullmatch(record.prior):
        digest = _sha256_bytes(_read_regular_bytes(layout.drops / record.id / _CONTEXT_NAME))
        try:
            frozen = cpos_history.load_approved(
                layout.engine,
                record.prior,
                digest,
                signal_authority_verifier=cpos.make_signal_authority_verifier(layout.root),
            )
        except SignalAuthorityRevoked as exc:
            raise Refused(str(exc)) from exc
        return tuple(sorted((k, _sha256_bytes(raw)) for k, raw in frozen.handoffs.items()))
    planned_custom: tuple[str, ...] | None = None
    phase_selection: Mapping[str, tuple[str, ...]] | None = None
    if record.pathway == CUSTOM:
        requested = tuple(
            m
            for m in (record.modules or cpos_launch.pathway_modules(ctx))
            if m != runs.FORECAST_CODE
        )
        try:
            completion = cpos_custom.complete(requested, owned=cpos_launch.custom_owned_modules())
        except cpos_custom.CustomRefused as err:
            raise Refused(str(err)) from err
        planned_custom = completion.modules
        phase_selection = completion.phases
    found = changes.find_prior(
        layout.engine,
        folder=record.id,
        issuer_id=ctx.identity.issuer_id,
        issuer_name=ctx.identity.issuer_name,
        case_kind=ctx.run.case_kind,
        pathway=ctx.run.pathway,
        as_of=ctx.run.as_of,
        only=record.prior,
        planned=planned_custom,
        phase_selection=phase_selection,
    )
    if found is None:
        raise Refused("the pinned prior run is no longer available")
    _, handoffs = found
    return tuple(
        sorted((f"{PRIOR_PREFIX}{m}.md", _sha256_bytes(raw)) for m, raw in handoffs.items())
    )


@dataclass(frozen=True)
class StagedResumeApproval:
    digest: str
    legacy_signal_origins: dict[str, LegacySignalOrigin]
    resume_hybrid: cpos_launch.ResumeHybridPin | None
    resume_trust: tuple[str, ...]


def resume_digest_for_staged(layout: Layout, record: runs.Record, drop: Path) -> str:
    """Recompute the canonical resume digest from staged files on disk for ``record``."""
    return staged_resume_approval(layout, record, drop).digest


def _staged_signal_origins(
    layout: Layout, record: runs.Record, handoffs: tuple[AcceptedHandoff, ...]
) -> dict[str, LegacySignalOrigin]:
    origins: dict[str, LegacySignalOrigin] = {}
    for handoff in handoffs:
        if handoff.signal_authority_sha256:
            continue
        run_id = _verified_legacy_attempt(layout, record, handoff)
        if run_id is None:
            raise Refused("staged signal authority missing or invalid")
        origins[handoff.module_id] = LegacySignalOrigin(
            run_id=run_id,
            fingerprint=handoff.fingerprint,
            request_sha256=handoff.request_sha256,
            response_sha256=handoff.response_sha256,
            review_sha256=handoff.review_sha256,
        )
    return origins


def _predecessor_resume_pin(
    parent: Path, plan: cpos.HandoffPlan, retained_modules: tuple[str, ...]
) -> cpos_launch.ResumeHybridPin:
    """Recover the older approval only from agreeing parent records and staged audit receipts."""
    hybrid, mode = plan.cp5_hybrid, plan.cp5_hybrid_mode
    identity = json.loads(_read_regular_bytes(parent / "identity.json"))
    if not isinstance(identity, dict) or (
        identity.get("cp5_hybrid", False) is not hybrid
        or identity.get("cp5_hybrid_mode") != mode
        or mode == "layer"
        or any(
            is_layer_audit_id(module) or (not hybrid and is_audit_id(module))
            for module in retained_modules
        )
    ):
        raise Refused("The earlier run's CP-5 contract does not match its approved audit records.")
    return hybrid, mode


def _verify_legacy_resume_trust(
    plan: cpos.HandoffPlan, accepted: tuple[AcceptedHandoff, ...]
) -> None:
    # Earlier digests bind the accepted request bytes. The parent manifest used to
    # recover their authority scope must agree with the instructions in those receipts.
    for handoff in accepted:
        if handoff.module_id not in {"CP-0", "CP-5"}:
            continue
        name = "1.request.json"
        request = json_object(read_pinned(handoff.folder, name, handoff.request_sha256), name)
        instructions = request.get("instructions")
        pin = plan.instructions.get(handoff.module_id)
        if (
            not isinstance(instructions, str)
            or pin is None
            or _sha256_bytes(instructions.encode("utf-8")) != pin.sha256
        ):
            raise Refused(
                "The earlier run's authority instructions differ from the staged request."
            )


def _staged_resume_prompt_pins(
    layout: Layout,
    record: runs.Record,
    data: _ResumeDigestInput,
    accepted: tuple[AcceptedHandoff, ...],
    origins: dict[str, LegacySignalOrigin],
) -> StagedResumeApproval:
    """Recover prompt scope from the predecessor named in the staged approval."""
    parent = layout.runs / record.resumed_from
    _require_plain_dir(parent, "earlier run folder")
    plan = _read_old_plan(parent)
    trust = cpos_launch.retained_trust_prompts(parent, plan)
    digest = _resume_digest(data)
    if digest == record.digest:
        _verify_legacy_resume_trust(plan, accepted)
    else:
        digest = _resume_digest(replace(data, resume_trust=trust))
    hybrid = data.resume_hybrid
    if hybrid is None and digest == record.digest:
        hybrid = _predecessor_resume_pin(parent, plan, record.retained_modules)
    return StagedResumeApproval(digest, origins, hybrid, trust)


def staged_resume_approval(layout: Layout, record: runs.Record, drop: Path) -> StagedResumeApproval:
    """Verify staged inputs, legacy attempt origins and the approved prompt scope."""
    _require_run_id(record.id)
    if (
        not record.resumed_from
        or not record.retained_modules
        or not record.prior
        or not record.config
    ):
        raise Refused("incomplete resume record")
    runs._check_options(record)
    refuse_deactivated(record.pathway)
    if record.pathway == CUSTOM:
        if not custom_cap_ok(record.cap):
            raise CostRefused("invalid custom cap")
    else:
        if not record.cap:
            raise CostRefused("missing cap")
        runs.cap_of(record)
    _require_plain_dir(drop, "staged drop")
    context_raw = _read_regular_bytes(drop / _CONTEXT_NAME)
    ctx_obj = json.loads(context_raw.decode("utf-8"))
    ctx = load_context(context_raw)
    if not isinstance(ctx_obj, dict) or ctx.run.pathway != record.pathway:
        raise Refused("staged context mismatch")
    refuse_filed_elsewhere(layout, cast(Answers, {"context": ctx_obj}))
    source_files = _hash_drop_sources(drop)
    run_dir = layout.runs / record.id
    _require_plain_dir(run_dir, "staged run folder")
    _validate_staged_run_children(run_dir)
    req_root = run_dir / "requests"
    _require_plain_dir(req_root, "staged requests folder")
    listed = set(record.retained_modules)
    for mod_entry in req_root.iterdir():
        if mod_entry.is_symlink() or not mod_entry.is_dir() or mod_entry.name not in listed:
            raise Refused("unexpected module in staged requests")
    staged_handoffs = tuple(_read_staged_handoff(req_root, m) for m in record.retained_modules)
    accepted = tuple(handoff for handoff, _ in staged_handoffs)
    origins = _staged_signal_origins(layout, record, accepted)
    accepted_tuples = tuple(_accepted_tuple(handoff) for handoff in accepted)
    _verify_signal_sets(tuple(item[1] for item in staged_handoffs), layout.root)
    live_web_files = _read_staged_live_web(run_dir)
    ref_files = _ref_portfolio_files(layout, record.id)
    prior_handoffs = _staged_prior_handoffs(layout, record, ctx)
    return _staged_resume_prompt_pins(
        layout,
        record,
        _ResumeDigestInput(
            resumed_from=record.resumed_from,
            context_sha256=_sha256_bytes(context_raw),
            source_files=source_files,
            modules=record.modules,
            max_turns=record.max_turns,
            model=record.model,
            effort=record.effort,
            config=record.config,
            prior_choice=record.prior,
            cap=record.cap,
            newest_document_date=record.newest_document_date,
            accepted_tuples=accepted_tuples,
            live_web_files=live_web_files,
            reference_portfolio_files=ref_files,
            prior_handoffs=prior_handoffs,
            preset_modules=record.preset_modules,
            resume_hybrid=cpos_launch.read_resume_hybrid(run_dir),
        ),
        accepted,
        origins,
    )


_MAX_RUN_LOCAL_COUNT = 50


def _parse_iso_date(raw: object, field: str) -> date:
    if isinstance(raw, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw.strip()):
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            pass
    raise Refused(f"{field} must be a valid YYYY-MM-DD date")


def _parse_str_list(raw: object, field: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise Refused(f"{field} must be a list of strings")
    return tuple(item.strip() for item in raw if item.strip())


def _parse_issuer_entity(raw: object, siblings: Mapping[str, object] | None = None) -> IssuerEntity:
    slug_aliases: tuple[str, ...] = ()
    if isinstance(raw, str):
        typed_name = raw.strip()
        if not typed_name:
            raise Refused("issuer name is required")
        fields = siblings or {}
        default_name = (
            re.sub(r"[-_]", " ", typed_name)
            if re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)+", typed_name)
            else typed_name
        )
        if default_name != typed_name:
            slug_aliases = (typed_name, default_name)
        raw = {
            "issuer_id": issuer_slug(typed_name) or issuer_key(typed_name),
            **fields,
            "canonical_name": fields.get("canonical_name")
            or fields.get("issuer_name")
            or default_name,
        }
    if not isinstance(raw, Mapping):
        raise Refused("issuer must be a name or an object")
    iid = raw.get("issuer_id")
    name = raw.get("canonical_name") or raw.get("issuer_name")
    if not isinstance(iid, str) or not iid.strip():
        raise Refused("issuer.issuer_id is required")
    if not isinstance(name, str) or not name.strip():
        raise Refused("issuer.canonical_name is required")
    borrowers = list(_parse_str_list(raw.get("legal_borrower_names"), "legal_borrower_names"))
    if isinstance(bn := raw.get("borrower_name"), str) and bn.strip():
        borrowers.append(bn.strip())
    tickers = list(_parse_str_list(raw.get("tickers"), "tickers"))
    if isinstance(tk := raw.get("ticker"), str) and tk.strip():
        tickers.append(tk.strip())
    cik_raw = raw.get("cik")
    if cik_raw is not None and not isinstance(cik_raw, str):
        raise Refused("issuer.cik must be text or null")
    aliases = _parse_str_list(raw.get("aliases"), "aliases")
    known_names = {value.strip().casefold() for value in (name, *aliases)}
    aliases += tuple(alias for alias in slug_aliases if alias.strip().casefold() not in known_names)
    return IssuerEntity(
        issuer_id=iid.strip(),
        canonical_name=name.strip(),
        aliases=aliases,
        legal_borrower_names=tuple(dict.fromkeys(borrowers)),
        tickers=tuple(dict.fromkeys(tickers)),
        cik=cik_raw.strip() or None if isinstance(cik_raw, str) else None,
        bloomberg_loan_ids=_parse_str_list(raw.get("bloomberg_loan_ids"), "bloomberg_loan_ids"),
    )


def _parse_news_pack_query(body: object) -> tuple[IssuerEntity, date, str, date | None]:
    if not isinstance(body, Mapping):
        raise Refused("news-pack request body must be an object")
    entity = _parse_issuer_entity(body.get("issuer"), body)
    as_of = _parse_iso_date(body.get("as_of"), "as_of")
    preset = body.get("lookback_preset", DEFAULT_LOOKBACK_PRESET)
    if preset is None:
        preset = DEFAULT_LOOKBACK_PRESET
    if not isinstance(preset, str) or preset not in LOOKBACK_PRESETS:
        raise Refused(f"unsupported lookback_preset: {preset!r}")
    prior_raw = body.get("prior_as_of")
    prior_as_of = None if prior_raw in (None, "") else _parse_iso_date(prior_raw, "prior_as_of")
    return entity, as_of, preset, prior_as_of


def _files_folder_digest(root: Path) -> str:
    files = [
        [rel, _sha256_bytes(_read_regular_bytes(root / PurePosixPath(rel)))]
        for rel in document_names(root)
    ]
    encoded = json.dumps(files, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return _sha256_bytes(encoded.encode("ascii"))


def _read_news_pack_locked(root: Path) -> tuple[bytes, dict[str, Any]] | None:
    _refuse_links(root, [NEWS_PACK_FILENAME])
    pack_path = root / NEWS_PACK_FILENAME
    if not os.path.lexists(pack_path):
        return None
    if pack_path.is_dir():
        raise Refused(f"{NEWS_PACK_FILENAME} is a folder")
    raw = _read_regular_bytes(pack_path)
    try:
        return raw, load_sealed_news_pack(raw)
    except (ValueError, TypeError) as exc:
        raise Refused(f"stored {NEWS_PACK_FILENAME} is invalid: {exc}") from exc


def _write_news_pack_locked(layout: Layout, root: Path, payload: bytes) -> dict[str, Any]:
    folder = root.parent
    if len(payload) > MAX_FILE:
        raise Refused(f"news pack exceeds maximum file size of {MAX_FILE // (1024 * 1024)} MB")
    try:
        sealed = load_sealed_news_pack(payload)
    except (ValueError, TypeError) as exc:
        raise Refused(f"invalid news pack: {exc}") from exc
    _refuse_links(root, [NEWS_PACK_FILENAME])
    target = root / NEWS_PACK_FILENAME
    if target.is_dir():
        raise Refused(f"{NEWS_PACK_FILENAME} is a folder")
    existing = _stored(root)
    if len(set(existing) - {NEWS_PACK_FILENAME}) + len(_PENDING.get(folder.name, {})) >= MAX_FILES:
        raise Refused(f"more than {MAX_FILES} files")
    total = sum(existing.values()) - existing.get(NEWS_PACK_FILENAME, 0) + len(payload)
    _check_upload_budget(layout, folder, total, _news_pack_cache_size(folder))
    _replace_draft_file(target, payload)
    _touch(folder)
    return sealed


def _replace_draft_file(target: Path, payload: bytes) -> None:
    temp = target.with_name(f".news-pack-{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def _write_news_pack_cache_locked(
    layout: Layout, folder: Path, root: Path, preview: NewsPackPreview
) -> None:
    cache_path = folder / _NEWS_PACK_CACHE
    _refuse_links(folder, [_NEWS_PACK_CACHE])
    # A preview records the query for a first attachment. Signal content must be queried live.
    query = build_sealed_news_pack(replace(preview, items=()))
    if len(query) > _MAX_NEWS_PACK_CACHE:
        raise Refused("news pack preview exceeds the cache size limit")
    _check_upload_budget(layout, folder, sum(_stored(root).values()), len(query))
    _replace_draft_file(cache_path, query)
    _touch(folder)


def _read_news_pack_cache_locked(folder: Path) -> dict[str, Any] | None:
    cache_path = folder / _NEWS_PACK_CACHE
    _refuse_links(folder, [_NEWS_PACK_CACHE])
    if not cache_path.exists():
        return None
    with open_regular(cache_path) as stream:
        raw = stream.read(_MAX_NEWS_PACK_CACHE + 1)
    if len(raw) > _MAX_NEWS_PACK_CACHE:
        raise Refused("news pack preview exceeds the cache size limit")
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict) and isinstance(legacy := obj.get("sealed_json"), str):
            raw = legacy.encode("utf-8")
        return load_sealed_news_pack(raw)
    except (ValueError, TypeError, RecursionError) as exc:
        raise Refused("news pack cache could not be read") from exc


def _public_local_attachment(att: Mapping[str, Any], as_of: date) -> dict[str, Any]:
    reason = run_local_exclusion(att["date_utc"], as_of)
    return {
        "id": str(att["id"]),
        "item_id": str(att["id"]),
        "sender_domain": str(att.get("sender_domain", "")),
        "item_kind": str(att.get("item_kind", "run_local_email")),
        "filename": str(att["filename"]),
        "date_utc": str(att["date_utc"]),
        "subject": str(att["subject"]),
        "summary": str(att["summary"]),
        "sha256": str(att["sha256"]),
        **({"excluded_reason": reason} if reason else {}),
    }


def _local_item_from_dict(att: Mapping[str, Any]) -> RunLocalEmailItem:
    return RunLocalEmailItem(
        id=str(att["id"]),
        sha256=str(att["sha256"]),
        filename=str(att["filename"]),
        date_utc=str(att["date_utc"]),
        subject=str(att["subject"]),
        summary=str(att["summary"]),
        protected_prose=str(att["protected_prose"]),
        item_kind=str(att.get("item_kind", "run_local_email")),
        sender_domain=str(att.get("sender_domain", "")),
    )


def _state_from_preview(
    preview: NewsPackPreview,
    deselected: Collection[str],
    attachments: Sequence[Mapping[str, Any]],
    folder_digest_val: str,
) -> dict[str, Any]:
    deselected_ids = set(deselected)
    items = [
        {
            **asdict(it),
            "item_id": it.id,
            "selected": it.id not in deselected_ids
            and (it.ai_permitted or it.source_kind == "filing"),
            "matched_fields": list(it.matched_fields),
        }
        for it in preview.items
    ]
    return {
        "signal_db_available": preview.signal_db_available,
        "signal_db_warning": preview.warning,
        "window_label": preview.window.label,
        "window_from": preview.window.from_date.isoformat(),
        "window_to": preview.window.to_date.isoformat(),
        "window_disclosure": preview.window.disclosure,
        "lookback_preset": preview.lookback_preset,
        "as_of": preview.as_of.isoformat(),
        "items": items,
        "deselected_item_ids": sorted({str(x).strip() for x in deselected if str(x).strip()}),
        "run_local_attachments": [
            _public_local_attachment(att, preview.as_of) for att in attachments
        ],
        "folder_digest": folder_digest_val,
    }


def _preview_from_sealed(layout: Layout, sealed: Mapping[str, Any]) -> NewsPackPreview:
    entity = _parse_issuer_entity(sealed.get("issuer_entity", sealed))
    return preview_news_pack_in_window(
        layout.root,
        entity,
        date.fromisoformat(sealed["as_of"]),
        sealed["lookback_preset"],
        DateWindow(
            date.fromisoformat(sealed["window_from"]),
            date.fromisoformat(sealed["window_to"]),
            sealed["window_label"],
            sealed.get("window_disclosure"),
        ),
    )


def _state_from_sealed(
    layout: Layout, sealed: Mapping[str, Any], folder_digest_val: str
) -> dict[str, Any]:
    live_preview = _preview_from_sealed(layout, sealed)
    state = _state_from_preview(
        live_preview,
        sealed["deselected_item_ids"],
        sealed["run_local_attachments"],
        folder_digest_val,
    )
    same_store = (
        bool(live_preview.signal_store_id)
        and sealed.get("signal_store_id") == live_preview.signal_store_id
    )
    sealed_selected_ids = {item["id"] for item in sealed["selected_items"]}
    for item in state["items"]:
        item["selected"] = (
            same_store
            and item["item_id"] in sealed_selected_ids
            and (item["ai_permitted"] or item["source_kind"] == "filing")
        )
    return state


def _news_pack_draft(layout: Layout, sid: str, actor: DraftActor | None) -> tuple[Path, Path]:
    """Check draft access before querying Signal. Call with the upload lock held."""
    folder = _folder(layout, sid)
    root = _usable_root(folder)
    _check_draft_owner(folder, actor, bind=True)
    return folder, root


def preview_submission_news_pack(
    layout: Layout, sid: str, body: object, actor: DraftActor | None = None
) -> dict[str, Any]:
    """Preview Signal matches for a submission without modifying ``files/_news_pack.json``."""
    entity, as_of, preset, prior_as_of = _parse_news_pack_query(body)
    with _LOCK:
        folder, root = _news_pack_draft(layout, sid, actor)
        existing = _read_news_pack_locked(root)
        preview = preview_news_pack(layout.root, entity, as_of, preset, prior_as_of=prior_as_of)
        _write_news_pack_cache_locked(layout, folder, root, preview)
        deselected = existing[1]["deselected_item_ids"] if existing is not None else []
        attachments = existing[1]["run_local_attachments"] if existing is not None else []
        fd = _files_folder_digest(root)
    return _state_from_preview(preview, deselected, attachments, fd)


def save_submission_news_pack(
    layout: Layout, sid: str, body: object, actor: DraftActor | None = None
) -> dict[str, Any]:
    """Persist ``files/_news_pack.json`` atomically from selection and return updated state."""
    if not isinstance(body, Mapping):
        raise Refused("news-pack request body must be an object")
    entity, as_of, preset, prior_as_of = _parse_news_pack_query(body)
    deselected = _parse_str_list(body.get("deselected_item_ids"), "deselected_item_ids")
    with _LOCK:
        _, root = _news_pack_draft(layout, sid, actor)
        existing = _read_news_pack_locked(root)
        attachments = existing[1]["run_local_attachments"] if existing is not None else []
        if {att["id"] for att in attachments} & set(deselected):
            raise Refused("run-local attachments must be removed via delete")
        preview = preview_news_pack(layout.root, entity, as_of, preset, prior_as_of=prior_as_of)
        payload = build_sealed_news_pack(
            preview,
            deselected_item_ids=deselected,
            run_local_attachments=map(_local_item_from_dict, attachments),
        )
        sealed = _write_news_pack_locked(layout, root, payload)
        fd = _files_folder_digest(root)
    return _state_from_preview(
        preview, sealed["deselected_item_ids"], sealed["run_local_attachments"], fd
    )


def _attachment_base(layout: Layout, folder: Path, root: Path) -> tuple[bytes, dict[str, Any]]:
    existing = _read_news_pack_locked(root)
    if existing is not None:
        return existing
    query = _read_news_pack_cache_locked(folder)
    if query is None:
        raise Refused("preview or save a news pack selection before attaching run-local emails")
    raw = build_sealed_news_pack(_preview_from_sealed(layout, query))
    return raw, load_sealed_news_pack(raw)


def _save_attachments(
    layout: Layout, root: Path, base_raw: bytes, attachments: Sequence[RunLocalEmailItem]
) -> dict[str, Any]:
    try:
        new_raw = update_sealed_run_local_attachments(base_raw, attachments)
    except (ValueError, TypeError) as exc:
        raise Refused(f"invalid news pack: {exc}") from exc
    sealed = _write_news_pack_locked(layout, root, new_raw)
    return _state_from_sealed(layout, sealed, _files_folder_digest(root))


def add_submission_news_pack_email(
    layout: Layout, sid: str, filename: str, raw: bytes, actor: DraftActor | None = None
) -> dict[str, Any]:
    """Sanitize a run-local .eml/.json email and store it inside ``files/_news_pack.json``."""
    try:
        item = parse_run_local_email(raw, filename=filename)
    except QuarantineError as exc:
        raise Refused(f"run-local email refused ({exc})") from exc
    with _LOCK:
        folder, root = _news_pack_draft(layout, sid, actor)
        base_raw, base_sealed = _attachment_base(layout, folder, root)
        merged = [_local_item_from_dict(att) for att in base_sealed["run_local_attachments"]]
        if len(merged) >= _MAX_RUN_LOCAL_COUNT:
            raise Refused(f"at most {_MAX_RUN_LOCAL_COUNT} run-local attachments are allowed")
        return _save_attachments(layout, root, base_raw, [*merged, item])


def delete_submission_news_pack_email(
    layout: Layout, sid: str, item_id: str, actor: DraftActor | None = None
) -> dict[str, Any]:
    """Remove a run-local email attachment from ``files/_news_pack.json``."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise Refused("a run-local attachment id is required")
    target_id = item_id.strip()
    with _LOCK:
        _, root = _news_pack_draft(layout, sid, actor)
        existing = _read_news_pack_locked(root)
        if existing is None:
            raise Refused("no run-local attachment is stored")
        base_raw, base_sealed = existing
        kept = [
            _local_item_from_dict(att)
            for att in base_sealed["run_local_attachments"]
            if str(att["id"]) != target_id
        ]
        if len(kept) == len(base_sealed["run_local_attachments"]):
            raise Refused(f"{target_id!r} is not stored")
        return _save_attachments(layout, root, base_raw, kept)
