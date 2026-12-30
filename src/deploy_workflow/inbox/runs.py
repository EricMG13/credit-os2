"""Run records and the launcher child process: save, load, launch, liveness, outcome."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal, TypedDict, Unpack, cast, get_args
from urllib.parse import unquote

from pydantic import TypeAdapter

from deploy_vii.contracts import PATHWAY_CAP_USD, PathwayId
from deploy_vii.registry import LAYER_AUDIT_IDS, audit_id, audited
from deploy_workflow import platform_io
from deploy_workflow.handoff_contract import LEGACY_RESUME_ORIGINS_VARIABLE, LegacySignalOrigin
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.model.configs import CONFIGS
from deploy_workflow.owners.cpos_history import APPROVED_SET
from deploy_workflow.owners.cpos_launch import (
    RESUME_HYBRID_VARIABLE,
    RESUME_TRUST_VARIABLE,
    ResumeHybridPin,
)
from deploy_workflow.owners.cpos_launch_methods import METHODS, PHASES
from deploy_workflow.run_events import EVENTS, progress, read_events
from deploy_workflow.run_expectations import Item
from deploy_workflow.storage_core.caps import RULED_CAPS_USD, admitted_run_ceiling

log = logging.getLogger(__name__)

Status = Literal["queued", "running", "finished", "failed", "capped", "rejected", "interrupted"]
RESUMABLE_STATUSES: frozenset[Status] = frozenset({"failed", "capped", "interrupted"})

_REGISTRY = "issuers.json"
DEFAULT_MAX_TURNS = 32
_TURNS = (1, 64)  # the range submissions.validated accepts
_PRIOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")  # a run folder name, or `none`
FORECAST_CODE = "CP-MODEL"  # in a module list: publish the forecast (cpos_launch.py)
MODELS = ("gpt", "claude", "luna")
EFFORTS = ("fast", "balanced", "high", "xhigh")
# Service launch configurations. Every name is checked against the standing ruling at startup.
_LAUNCHES: dict[tuple[str, str], str] = {
    ("gpt", "fast"): "copilot-sol-medium",
    ("gpt", "balanced"): "copilot-sol-medium",
    ("gpt", "high"): "copilot-sol-high",
    ("claude", "fast"): "copilot-opus-medium",
    ("claude", "balanced"): "copilot-opus-medium",
    ("claude", "high"): "copilot-opus-high",
    ("luna", "xhigh"): "copilot-luna-xhigh",
}
LAUNCH_CONFIGS = tuple(dict.fromkeys(_LAUNCHES.values()))


@dataclass
class Record:
    id: str
    pathway: str
    folder: str
    status: Status
    claimed_at: str
    issuer_id: str = ""
    issuer_name: str = ""
    as_of: str = ""
    files: tuple[str, ...] = ()
    started_at: str = ""
    ended_at: str = ""
    pid: int = 0
    reason: str = ""
    report: str = ""  # posix path relative to the root
    name_differs: bool = False
    prepared: bool = False  # the offline check passed; only then may the run be started
    submission: str = ""  # the start page's submission ID; empty for a folder drop
    modules: tuple[str, ...] = ()  # () = the pathway's modules
    preset_modules: tuple[str, ...] | None = (
        None  # frozen default selection from the approved preview
    )
    max_turns: int = DEFAULT_MAX_TURNS
    level: str = ""
    # Records written before the model and effort choice ran all-medium on GPT Sol.
    model: str = "gpt"
    effort: str = "fast"
    submitted_by: str = ""
    account_id: int | None = None  # authenticated submitter; absent for earlier/off-mode records
    digest: str = ""  # the approved digest of the submitted files; the move is checked against it
    prior: str = ""  # the earlier run the approval named (a run folder name or `none`); "": search
    cap: str = ""  # USD the approved summary showed (`cap_of`); "": written before per-pathway caps
    # Exact decision items from the issued summary; None means a record predates this metadata.
    approved_summary_limits: list[Item] | None = None
    newest_document_date: str = ""  # Optional approved override for sealed-upload recovery.
    config: str = ""  # Copilot config shown when approved. Older records predate the cutover.
    resumed_from: str = ""  # earlier stopped run ID whose accepted modules were staged here
    retained_modules: tuple[str, ...] = ()  # verified accepted modules carried over
    signal_authority_required: bool = False  # the originating approval used per-attempt seals


def approved_summary_limits(value: object) -> list[Item] | None:
    """Validate stored reader metadata without rebuilding or interpreting its limitations."""
    if value is None:
        return None
    fields = ("id", "scope", "outcome", "reason", "fix")
    if not isinstance(value, list) or any(
        not isinstance(item, dict)
        or not all(isinstance(item.get(key), str) for key in fields)
        or item["outcome"] not in ("will_refuse", "gap", "limited", "check")
        for item in value
    ):
        raise ValueError("approved summary limits could not be read")
    return cast(list[Item], value)


# The one cap of the standing ruling before per-pathway caps (ruling 2026-11-11-run-start-submit):
# what the summary a record without a cap was approved on showed.
LEGACY_CAP = Decimal(20)


def cap_of(record: Record) -> Decimal:
    """The USD cap the record's run launches with (ruling 2026-11-15-pathway-tiers-and-caps).

    A pinned cap must be within the ruled ceiling. Records predating per-pathway caps use
    the lower of their USD 20 approval and the pathway's offline default and ruled ceiling."""
    pathway = record.pathway
    if not isinstance(pathway, str) or pathway not in RULED_CAPS_USD:
        raise ValueError(f"run {record.id}: pathway {record.pathway!r} has no cap")
    if record.cap == "":
        default = PATHWAY_CAP_USD[cast(PathwayId, pathway)]
        return admitted_run_ceiling(min(LEGACY_CAP, default), pathway)
    try:
        value = Decimal(record.cap) if isinstance(record.cap, str) else Decimal("NaN")
    except InvalidOperation:
        value = Decimal("NaN")
    if value.is_finite() and value >= 1 and admitted_run_ceiling(value, pathway) == value:
        return value
    raise ValueError(
        f"run {record.id}: cap {record.cap!r} is not an amount above zero and at most the "
        f"{pathway} cap USD {RULED_CAPS_USD[pathway]}"
    )


TEAMS_WEBHOOK_VARIABLE = "CREDIT_OS_TEAMS_WEBHOOK"  # read by deploy_workflow.inbox.teams
PID_FILE_VARIABLE = "DEPLOY_WORKFLOW_PID_FILE"  # the launcher reads the same name


def pid_file(layout: Layout, run_id: str) -> Path:
    """Where a run's launcher writes its own process ID: beside the run's record file."""
    return layout.state / f"{run_id}.pid"


_SRC = Path(__file__).resolve().parents[2]
_WORKER_ENV_KEYS = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "LANG",
        "TMPDIR",
        "TEMP",
        "TMP",
        "TERM",
        "TZ",
        "USERNAME",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "COMSPEC",
        "PATHEXT",
        "WINDIR",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "PROGRAMFILES",
        "PROGRAMDATA",
        "PYTHONPATH",
        "PYTHONUTF8",
        "PYTHONSAFEPATH",
        "PYTHONNOUSERSITE",
        "PYTHONDONTWRITEBYTECODE",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "CURL_CA_BUNDLE",
        "NODE_EXTRA_CA_CERTS",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "CREDIT_OS_PARALLEL_MODULES",
        "CREDIT_OS_BASE_URL",
        "CREDIT_OS_SECTOR_RV_REFRESH_CMD",
        "CREDIT_OS_INSTALL_LEASE_PAIR",
        "CREDIT_OS_OCR_PDFTOPPM",
        "CREDIT_OS_OCR_TESSERACT",
        "CREDIT_OS_OCR_TESSDATA_DIR",
        "CREDIT_OS_SIGNAL_AI",  # kept for main's Windows child-env pass-through contract
        "DEPLOY_WORKFLOW_SEC_USER_AGENT",
        "TAVILY_API_KEY",
        "CREDIT_OS_SEARCH_API_KEY",
        "CREDIT_OS_SEARCH_PROVIDER",
        "CREDIT_OS_TAVILY_SEARCH_DEPTH",
        "CREDIT_OS_TEAMS_LINK",  # teams.LINK_VARIABLE
    }
)
_WORKER_ENV_PREFIXES = ("LC_", "COPILOT_", "OPENAI_", "ANTHROPIC_", "GEMINI_", "AZURE_")
_HOST_ENV_KEYS = ("CREDIT_OS_ACCOUNTS_DIR", "CREDIT_OS_HOST_PRIVATE_DIR")
_HOST_STORE_NAMES = ("accounts.db", "watchlists.db", "screens.db", "iq.db", "host_private.db")
_SHARED_CATALOG_NAME = "shared_catalog.db"


def _path_text(text: str) -> str:
    return unquote(text).replace("\\", "/").casefold()


def _worker_value_allowed(value: str, private_paths: tuple[str, ...]) -> bool:
    normalized = _path_text(value)
    if any(part in normalized for part in (*_HOST_STORE_NAMES, *private_paths)):
        return False
    return _SHARED_CATALOG_NAME not in normalized or (
        normalized.count(_SHARED_CATALOG_NAME) == 1
        and value.endswith(f"{_SHARED_CATALOG_NAME}?mode=ro")
    )


def child_environment(
    *host_only_dirs: Path, extra_keys: frozenset[str] = frozenset()
) -> dict[str, str]:
    """Pass only launcher settings without host-only paths, with source imports and UTF-8."""
    configured = (Path(value) for key in _HOST_ENV_KEYS if (value := os.environ.get(key)))
    private_paths = tuple(
        {
            _path_text(str(path))
            for folder in (*host_only_dirs, *configured)
            for path in (folder.absolute(), folder.resolve())
        }
    )
    allowed_keys = _WORKER_ENV_KEYS | extra_keys
    env = {
        key: value
        for key, value in os.environ.items()
        if (key in allowed_keys or key.startswith(_WORKER_ENV_PREFIXES))
        and _worker_value_allowed(value, private_paths)
    }
    if _worker_value_allowed(str(_SRC), private_paths):
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = os.pathsep.join([str(_SRC), existing] if existing else [str(_SRC)])
    env["PYTHONUTF8"] = "1"
    return env


def save(layout: Layout, record: Record) -> None:
    """Write state/<id>.json through a temporary file, then ``os.replace`` it into place."""
    if not record.id or Path(record.id).name != record.id or record.id.startswith("."):
        raise ValueError(f"run ID {record.id!r} is not a plain file name")
    target = layout.state / f"{record.id}.json"
    data = asdict(record)
    if not record.signal_authority_required:
        data.pop("signal_authority_required")
    if record.account_id is None:
        data.pop("account_id")
    elif (
        isinstance(record.account_id, bool)
        or not isinstance(record.account_id, int)
        or record.account_id < 1
    ):
        raise ValueError("account_id must be a positive integer")
    platform_io.write_atomic(target, json.dumps(data, indent=2), sync=True)


def _typed(record: Record) -> None:
    """``ValueError`` naming the first field whose value is not its declared type.

    A hand-edited record must not reach ``alive`` or the clock code as a wrong type, which would
    stop the poll loop; it lands in the unreadable path instead. ``approved_summary_limits`` is
    checked by its own validator."""
    kinds = {"int": int, "bool": bool, "str": str, "Status": str}
    for field in fields(Record):
        value, kind = getattr(record, field.name), str(field.type)
        if kind in ("int", "bool"):  # bool is an int: neither may stand in for the other
            good = type(value) is kinds[kind]
        elif kind in kinds:
            good = isinstance(value, str)
        elif kind == "tuple[str, ...]":
            good = isinstance(value, tuple) and all(isinstance(v, str) for v in value)
        elif kind == "tuple[str, ...] | None":
            good = value is None or (
                isinstance(value, tuple) and all(isinstance(v, str) for v in value)
            )
        else:
            continue
        if not good:
            raise ValueError(f"{field.name} is not a valid {kind}")


def _names(value: object) -> tuple[object, ...]:
    if not isinstance(value, list):
        raise TypeError("a name list is not a list")
    return tuple(value)


def _optional_names(value: object) -> tuple[object, ...] | None:
    if value is None:
        return None
    return _names(value)


def _load(path: Path) -> Record:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["files"] = _names(data.get("files", []))
        data["modules"] = _names(data.get("modules", []))
        data["preset_modules"] = _optional_names(data.get("preset_modules"))
        data["retained_modules"] = _names(data.get("retained_modules", []))
        data["approved_summary_limits"] = approved_summary_limits(
            data.get("approved_summary_limits")
        )
        record = Record(**data)
        _typed(record)
        if record.account_id is not None and (
            isinstance(record.account_id, bool)
            or not isinstance(record.account_id, int)
            or record.account_id < 1
        ):
            raise ValueError("account_id must be a positive integer")
        if record.status not in get_args(Status):
            raise ValueError(f"unknown status {record.status!r}")
        return record
    except (OSError, ValueError, TypeError, AttributeError) as error:
        raise ValueError(f"{path.name}: unreadable run record ({error})") from error


def _record_files(layout: Layout) -> list[Path]:
    return [
        p for p in layout.state.glob("*.json") if p.name != _REGISTRY and not p.name.startswith(".")
    ]


def load_all(layout: Layout) -> list[Record]:
    """Every run record, sorted by id. The issuer registry, temporary files and dot files (such as
    a Mac ``._x.json`` sidecar) are not records."""
    return sorted((_load(p) for p in _record_files(layout)), key=lambda r: r.id)


def name_key(text: str) -> str:
    """Compare names by this key: file systems may ignore case and Unicode form (NFC or NFD)."""
    return unicodedata.normalize("NFC", text).casefold()


def load_readable(layout: Layout) -> tuple[list[Record], list[str]]:
    """The readable run records sorted by id, and the sorted file names of those ``_load`` refuses.

    For callers that must keep working beside a bad file; ``load_all`` still raises on one. Each
    caller decides what a skipped file means (the scheduler holds a slot for it, admission hides
    its run, the run lookups refuse that run) and says so. Nothing is logged here, as this runs on
    every poll of the activity page.
    """
    records: list[Record] = []
    unreadable: list[str] = []
    for path in _record_files(layout):
        try:
            record = _load(path)
        except ValueError:
            unreadable.append(path.name)
            continue
        if isinstance(record.id, str):  # a hand-edited id of another type cannot be sorted
            records.append(record)
        else:
            unreadable.append(path.name)
    return sorted(records, key=lambda r: r.id), sorted(unreadable)


def alive(pid: int) -> bool:
    """Whether process ``pid`` is running. For adopted PIDs (a record read after a restart).

    On a PID a live ``Popen`` tracks, use ``Popen.poll()`` instead: on POSIX this reaps the
    process with ``waitpid``, which would take the exit status away from the ``Popen``.
    """
    if pid <= 0:
        return False
    # ponytail: a reused process ID reads as alive; add the creation time if that ever bites.
    if sys.platform == "win32":
        # os.kill(pid, 0) terminates a process on Windows; wait on a handle instead.
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        running = ctypes.get_last_error() == 5  # no handle: access denied means it exists
        if handle:
            try:
                running = bool(kernel32.WaitForSingleObject(handle, 0) == 0x102)  # still running
            finally:
                kernel32.CloseHandle(handle)
        return running
    try:
        try:
            reaped, _status = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            os.kill(pid, 0)  # not our child
        else:
            return reaped == 0  # 0: our child, still running; else it had exited and is reaped
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True
    return True


def launch_options(model: str, effort: str) -> tuple[str, bool]:
    """The launcher ``--config`` and whether ``--balanced`` follows it, for a model and effort."""
    try:
        return _LAUNCHES[model, effort], effort == "balanced"
    except (KeyError, TypeError):
        raise ValueError(f"no launch for model {model!r} at effort {effort!r}") from None


def available_choices(
    models: Mapping[str, frozenset[str]] | None,
) -> dict[str, list[str]]:
    """Map a verified seat catalogue to intake choices. None is reserved for synthetic runs."""
    choices: dict[str, list[str]] = {}
    for (model, effort), config in _LAUNCHES.items():
        selected = CONFIGS[config]
        required = {selected.effort, "high"} if effort == "balanced" else {selected.effort}
        if models is None or required <= models.get(selected.model, frozenset()):
            choices.setdefault(model, []).append(effort)
    return choices


def config_for(model: str, effort: str) -> str:
    """The configuration a run of this model and effort launches with."""
    return launch_options(model, effort)[0]


def resume_chains(records: Iterable[Record]) -> dict[str, str]:
    """Each run ID mapped to the ID its resume chain began from, found by following
    ``resumed_from`` back: runs with the same value are resumes of the same stopped work, however
    many steps apart. A chain still groups when its first record is absent; a loop in
    hand-edited records is named by its least ID."""
    parents = {record.id: record.resumed_from for record in records}
    chains: dict[str, str] = {}
    for run_id in parents:
        path = [run_id]
        while parent := parents.get(path[-1]):
            if parent in path:
                path.append(min(path[path.index(parent) :]))
                break
            path.append(parent)
        chains[run_id] = path[-1]
    return chains


def known_module(name: object, pathway: str = "") -> bool:
    """Whether ``name`` may stand in the launcher's ``--modules``: a method, or the forecast code.

    The launcher takes CP-MODEL there to mean "publish the forecast" (it makes no model call and
    has no method of its own; cpos_launch.py, owner 2026-11-11). Custom selections
    may also pass known phase names. The planner checks that their parents were chosen."""
    return isinstance(name, str) and (
        name in METHODS or name == FORECAST_CODE or (pathway == "custom" and name in PHASES)
    )


_AUDIT_IDS = LAYER_AUDIT_IDS | frozenset(audit_id(m) for m in audited(tuple(METHODS)))


def _check_resume_options(record: Record) -> None:
    """Validate resume provenance and retained module names on a record."""
    if not isinstance(record.resumed_from, str) or (
        record.resumed_from
        and (
            not _PRIOR.fullmatch(record.resumed_from)
            or record.resumed_from in (".", "..")
            or record.resumed_from == record.id
        )
    ):
        raise ValueError(f"run {record.id}: resumed_from {record.resumed_from!r} is not a run id")
    if not isinstance(record.retained_modules, tuple) or (
        bool(record.resumed_from) != bool(record.retained_modules)
    ):
        raise ValueError(
            f"run {record.id}: retained_modules must be a tuple set together with resumed_from"
        )
    seen: set[str] = set()
    for name in record.retained_modules:
        if not isinstance(name, str) or (name not in METHODS and name not in _AUDIT_IDS):
            raise ValueError(f"run {record.id}: {name!r} is not a retained module")
        if name in seen:
            raise ValueError(f"run {record.id}: duplicate retained module {name!r}")
        seen.add(name)


def _check_options(record: Record) -> None:
    """``ValueError`` unless the record's modules are method names or the forecast code, its
    turns a whole number in range and its model and effort known: a hand-edited record must not
    put an option of its own into the launcher's argv."""
    for field, allowed in (("model", MODELS), ("effort", EFFORTS)):
        value = getattr(record, field)
        if not isinstance(value, str) or value not in allowed:
            raise ValueError(
                f"run {record.id}: {field} {value!r} is not one of {', '.join(allowed)}"
            )
    config, _ = launch_options(record.model, record.effort)
    if record.config and record.config != config:
        raise ValueError("the recorded model configuration changed; review the run again")
    for name in record.modules:
        if not known_module(name, record.pathway):
            raise ValueError(f"run {record.id}: {name!r} is not a module")
    if not isinstance(record.prior, str) or (
        record.prior
        and not (_PRIOR.fullmatch(record.prior) or APPROVED_SET.fullmatch(record.prior))
    ):
        raise ValueError(f"run {record.id}: prior {record.prior!r} is not a run folder name")
    turns = record.max_turns
    if not isinstance(turns, int) or isinstance(turns, bool) or not _TURNS[0] <= turns <= _TURNS[1]:
        raise ValueError(f"run {record.id}: max_turns {turns!r} is not a whole number 1 to 64")
    _check_resume_options(record)


def command(
    layout: Layout,
    record: Record,
    context: Path,
    *,
    launcher: Sequence[str],
    ruling: Path | None,
) -> list[str]:
    """The launcher's argv for the record; its cap is ``cap_of(record)``."""
    _check_options(record)
    cap = cap_of(record)
    config, balanced = launch_options(record.model, record.effort)
    argv = [
        *launcher,
        "--context", str(context),
        "--sources", str(layout.drops / record.id),
        "--config", config,
        *(["--balanced"] if balanced else []),
        "--cap", str(cap),
        "--out", str(layout.runs / record.id),
        "--no-library",
    ]  # fmt: skip
    if record.preset_modules is not None:
        argv += ["--approved-preset-modules", *record.preset_modules]
    elif record.modules:
        argv += ["--modules", *record.modules]
    if record.prior:  # what the approval named: the launcher uses exactly that run
        flag = (
            "--approved-history"
            if record.prior == "none" or APPROVED_SET.fullmatch(record.prior)
            else "--prior"
        )
        argv += [flag, record.prior]
    if record.max_turns != DEFAULT_MAX_TURNS:
        argv += ["--max-turns", str(record.max_turns)]
    if (layout.root / "signal" / "signal.db").is_file():
        argv += ["--signal-root", str(layout.root)]
    if ruling is not None:
        argv += ["--live", "--ruling", str(ruling)]
    return argv


class _ResumePromptPins(TypedDict, total=False):
    resume_hybrid: ResumeHybridPin | None
    resume_trust: tuple[str, ...] | None


def start(
    layout: Layout,
    record: Record,
    argv: Sequence[str],
    *host_only_dirs: Path,
    legacy_signal_origins: dict[str, LegacySignalOrigin] | None = None,
    **pins: Unpack[_ResumePromptPins],
) -> subprocess.Popen[bytes]:
    """Start the checked command as a child; stdout and stderr append to logs/<id>.log."""
    env = child_environment(*host_only_dirs)
    env[PID_FILE_VARIABLE] = str(pid_file(layout, record.id))
    for variable, pin in (
        (RESUME_HYBRID_VARIABLE, pins.get("resume_hybrid")),
        (RESUME_TRUST_VARIABLE, pins.get("resume_trust")),
    ):
        if pin is None:
            continue
        if not record.resumed_from or not record.digest:
            raise ValueError("a resume prompt pin needs an approved resume record")
        env[variable] = json.dumps((str((layout.runs / record.id).resolve()), pin))
    if legacy_signal_origins:
        env[LEGACY_RESUME_ORIGINS_VARIABLE] = (
            TypeAdapter(dict[str, LegacySignalOrigin])
            .dump_json(legacy_signal_origins)
            .decode("utf-8")
        )
    child: subprocess.Popen[bytes] | None = None
    try:
        with (layout.logs / f"{record.id}.log").open("ab") as log_file:
            if sys.platform == "win32":  # a Ctrl-C to the service must not stop its runs
                child = subprocess.Popen(
                    argv,
                    stdout=log_file,
                    stderr=log_file,
                    env=env,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                )
            else:  # a new session keeps a terminal Ctrl-C (SIGINT to the service group) off it
                child = subprocess.Popen(
                    argv, stdout=log_file, stderr=log_file, env=env, start_new_session=True
                )
    except OSError:
        if child is None:
            raise
        # Documented fail-open: the launcher has started and holds its own copy of the handle, so
        # an error closing this one is logged; raising would leave a paid run nobody tracks.
        log.exception("run %s: closing the log handle failed after the launcher started", record.id)
    return child


def outcome(layout: Layout, record: Record, exit_code: int | None) -> tuple[Status, str]:
    """Decide a run's end from its event log and the launcher's exit code. A delivery, or exit 0
    (a live launch returns 0 only once it delivered; the log is advisory and may have lost that
    line), is finished: the scheduler then checks the library lists the run. Otherwise the stop
    the log ends on, else how the launcher ended."""
    try:
        events = read_events(layout.runs / record.id / EVENTS)
    except FileNotFoundError:
        events = []  # no log yet: nothing to report
    except (OSError, ValueError) as error:
        # Documented fail-open: an unreadable log counts as no events; the exit code decides.
        log.warning("run %s: event log unreadable (%s); treated as no events", record.id, error)
        events = []
    # a valid JSON line need not be an event
    state = progress(e for e in events if isinstance(e, dict))
    if state.delivered or exit_code == 0:
        return "finished", ""
    if state.stop == "budget":
        return "capped", "stopped at the cap"
    if state.stop is not None:
        return "failed", f"stopped: {state.stop}"
    if exit_code is None:
        return "interrupted", "the run's process ended without a result"
    return "failed", f"launcher exited {exit_code}; see logs/{record.id}.log"
