"""The Evidence page of a run, as data (`run_evidence`).

Part of the library's store (`credit_os.store`, which re-exports every name here).
"""

import json
import math
import os
import re
import stat
from collections import Counter
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, NamedTuple
from urllib.parse import quote

from deploy_vii.registry import is_audit_id
from deploy_workflow import public_origin
from deploy_workflow.credit_os.source import (
    HANDOFF_NAME,
    UnreadableFile,
    describe,
    regular_chunks,
    sha256,
    strict_loads,
)
from deploy_workflow.intel.sanitize import unwrap_and_validate_portal_url
from deploy_workflow.library_index import REPORT_KIND, completion_records
from deploy_workflow.method_scripts import is_gap_cell

NEWS_PACK_MAX_BYTES = 10 * 1024 * 1024
NEWS_PACK_SCHEMA = "news_pack/1"
NEWS_PACK_FILES = frozenset({"_news_pack.json", "news_pack_sealed.json", "news_pack_view.json"})
_NEWS_PACK_ITEM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$", re.ASCII)
_NEWS_PACK_READ_CHUNK = 65536

SHA_TEXT = re.compile(r"[0-9a-f]{64}")
EXTENSION_WORDS = re.compile(r"((?:\.[A-Za-z]+)+)$")
CALL_FIELDS = (
    ("module", "module_id"),
    ("attempt", "attempt"),
    ("started", "started_at"),
    ("http_status", "http_status"),
    ("error_class", "error_class"),
    ("settled_usd", "settled_usd"),
)


def stored_text(value: Any) -> str | None:
    """A stored string as it is; anything else is missing, never a made-up value."""
    return value if isinstance(value, str) else None


def run_json(path: Path, issues: list[str], what: str) -> Any:
    """A run file's JSON, or None with an issue naming why not (a documented fail-open: the
    Evidence page then lacks that part; the failure is in Workspace issues)."""
    try:
        return strict_loads(b"".join(regular_chunks(path, follow=False)).decode("utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError, MemoryError) as error:
        # RecursionError/MemoryError: a deeply nested file; the set store.MANIFEST_ERRORS names.
        issues.append(f"{what} could not be read ({describe(error)})")
        return None


def file_type(name: str) -> str | None:
    """The file's trailing alphabetic extension words as written (`pdf`, `htm.jsonl`)."""
    found = EXTENSION_WORDS.search(name)
    return found[1][1:] if found else None


def sources_section_text(sections: list[dict[str, Any]]) -> str:
    """Every cell and paragraph under the handoff's `## Sources` heading (its subsections too)."""
    parts: list[str] = []
    inside = False
    for section in sections:
        if section["level"] <= 2:
            inside = section["level"] == 2 and section["heading"].strip() == "Sources"
        if not inside:
            continue
        for block in section["blocks"]:
            if block["type"] == "text":
                parts.append(block["text"])
            elif block["type"] == "table":
                parts.extend(block["headers"])
                parts.extend(cell for row in block["rows"] for cell in row["cells"])
    return "\n".join(parts)


def names_file(sources_text: str, name: str) -> bool:
    """Whether the Sources text names the file exactly: the whole name, with only the start or end
    of the text, white space, `|` or `,` on either side. `report.pdf` is not named by
    `annual-report.pdf`."""
    return re.search(rf"(?<![^\s|,]){re.escape(name)}(?![^\s|,])", sources_text) is not None


def has_sources_section(sections: list[dict[str, Any]]) -> bool:
    """Whether the handoff has a `## Sources` heading at all (even an empty one)."""
    return any(s["level"] == 2 and s["heading"].strip() == "Sources" for s in sections)


def document_dates(sections: list[dict[str, Any]]) -> dict[str, str]:
    """The Document date a handoff's table records for a file: in a table with `Source` and
    `Document date` columns, the date cell of the row whose Source cell is exactly the file name
    (backticks around it ignored), copied as written. A blank cell, or one reading a gap word
    ("not stated", "n/a", a dash; any case, a closing full stop and surrounding space ignored),
    records nothing unless it also gives a four-digit year. A later module can supply a date;
    the file name and file time never supply one."""
    found: dict[str, str] = {}
    for section in sections:
        for block in section["blocks"]:
            if block["type"] != "table":
                continue
            heads = [h.strip() for h in block["headers"]]
            if "Source" not in heads or "Document date" not in heads:
                continue
            name_at, date_at = heads.index("Source"), heads.index("Document date")
            for row in block["rows"]:
                date = row["cells"][date_at].strip()
                if not is_gap_cell(date, extra=("unknown", "undated")) or re.search(
                    r"(?<!\d)\d{4}(?!\d)", date
                ):
                    found.setdefault(row["cells"][name_at].strip().strip("`").strip(), date)
    return found


def leaves_run(folder: Path, run_dir: Path) -> bool:
    """A subfolder that is a symbolic link or Windows junction, or resolves outside the run: it can
    lead a read out of the run (the store's own test, `store.linked` plus confinement). The file
    reader refuses a link only in a path's last component, so each folder is checked here."""
    return (
        folder.is_symlink()
        or folder.is_junction()
        or not folder.resolve().is_relative_to(run_dir.resolve())
    )


def run_calls(run_dir: Path, folder: str, issues: list[str]) -> list[dict[str, Any]]:
    """live/calls.jsonl as recorded: one row per call with the fields as stored. A file that is not
    UTF-8 text lists no call and is named in the issues (documented fail-open: no byte is replaced
    with a guess), nor does a `live/` folder that leads out of the run."""
    if leaves_run(run_dir / "live", run_dir):
        issues.append(f"{folder}: live/calls.jsonl could not be read (a link out of the run)")
        return []
    try:
        raw = b"".join(regular_chunks(run_dir / "live" / "calls.jsonl", follow=False))
    except FileNotFoundError:
        return []
    except OSError as error:
        issues.append(f"{folder}: live/calls.jsonl could not be read ({describe(error)})")
        return []
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        bad = raw[: error.start].count(b"\n") + 1
        issues.append(
            f"{folder}: live/calls.jsonl is not UTF-8 text (line {bad}); no call is listed"
        )
        return []
    calls: list[dict[str, Any]] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            call = strict_loads(line)
        except (ValueError, RecursionError, MemoryError):  # damaged or too deeply nested
            call = None
        if not isinstance(call, dict):
            issues.append(f"{folder}: live/calls.jsonl line {number} is not a call record")
            continue
        calls.append({key: call.get(field) for key, field in CALL_FIELDS})
    return calls


def run_hashes(run_dir: Path, workflow: dict[str, Any], issues: list[str]) -> list[dict[str, Any]]:
    """The hashes a run records: its supplied files and instructions (workflow.json), then its
    delivery manifest and completion record, hashed from the files themselves."""
    rows: list[dict[str, Any]] = []
    for part in ("sources", "instructions"):
        entries = workflow.get(part)
        for name, entry in (entries if isinstance(entries, dict) else {}).items():
            if part == "instructions" and is_audit_id(name):
                continue
            entry = entry if isinstance(entry, dict) else {}
            label = name if part == "sources" else str(entry.get("path") or name)
            rows.append({"name": label, "sha256": stored_text(entry.get("sha256"))})
    for pattern in ("delivery-*.json", "completed-*.json"):
        for path in sorted(run_dir.glob(pattern)):
            try:
                rows.append({"name": path.name, "sha256": sha256(path)})
            except OSError as error:
                issues.append(
                    f"{run_dir.name}: {path.name} could not be hashed ({describe(error)})"
                )
                rows.append({"name": path.name, "sha256": None})
    return rows


def instruction_rows(
    workflow: dict[str, Any], folder: str, issues: list[str]
) -> list[dict[str, Any]]:
    """The instructions each module was sent, as the run's workflow.json records them. A usable
    row links to the copy update_library writes under the library folder (so it opens when the
    library is served too)."""
    entries = workflow.get("instructions")
    rows: list[dict[str, Any]] = []
    for module, entry in (entries if isinstance(entries, dict) else {}).items():
        if is_audit_id(module):
            continue
        entry = entry if isinstance(entry, dict) else {}
        path, digest = entry.get("path"), stored_text(entry.get("sha256"))
        parts = PurePosixPath(path).parts if isinstance(path, str) else ()
        safe = (
            isinstance(path, str)
            and bool(parts)
            and not (path.startswith("/") or ".." in parts or "\\" in path or ":" in path)
        )
        usable = safe and digest is not None and SHA_TEXT.fullmatch(digest) is not None
        named = isinstance(module, str) and HANDOFF_NAME.fullmatch(module) is not None
        if not named:
            issues.append(f"{folder}: instructions key {module!r} is not a module code; no link")
        elif not usable:
            issues.append(f"{folder}: instructions for {module} have no usable path or hash")
        usable = usable and named
        rows.append(
            {
                "module": module,
                "href": f"downloads/{quote(folder)}/instructions/{quote(module)}.md"
                if usable
                else None,
                "sha256": digest,
            }
        )
    return rows


def run_downloads(
    run: dict[str, Any], key: str, models: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The Model and calculation files of the models this run's Forecast lists (matching the
    store's run-model association rule), each as a label and a download link."""
    rows: list[dict[str, Any]] = []
    for model in sorted(models, key=lambda m: m["id"]):
        holds = model["issuerKey"] == run["issuerKey"] and (
            (model["runId"] is not None and model["runId"] == run["folder"])
            or model["runFolder"] == run["folder"]
            or any(source["run"] == key for source in model["sources"])
        )
        if not holds:
            continue
        rows.append({"label": f"Model {model['id']}", "href": model["download"]})
        rows.extend(
            {"label": f"{model['id']}: {f['name']}", "href": f["href"]}
            for f in model["files"]
            if f["name"] in ("calculation.json", "forecast_exact.json")
        )
    return rows


# A write's script-check record sits beside its `<attempt>.review.json` (the writer's own suffix is
# deploy_workflow.method_scripts.RECORD_SUFFIX).
CHECK_STATUS_ORDER = (
    "agreed",
    "present",
    "disagreed",
    "contradicted",
    "missing",
    "noted",
    "not checked",
)
CHECK_TEXT_FIELDS = ("figure", "register", "row", "status", "reason", "script", "stated", "unit")


def check_outcome(entry: Any) -> dict[str, Any] | None:
    """One outcome as the record stores it (text exact, numbers as written, a missing field None);
    an entry that is not an object with a text status is not an outcome."""
    if not isinstance(entry, dict) or not isinstance(entry.get("status"), str):
        return None
    row: dict[str, Any] = {name: stored_text(entry.get(name)) for name in CHECK_TEXT_FIELDS}
    for name in ("recomputed", "tolerance"):
        value = entry.get(name)
        row[name] = (
            value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        )
    row["recomputedLabel"] = stored_text(entry.get("recomputed_label"))
    return row


def check_record(path: Path, folder: str, issues: list[str]) -> dict[str, Any] | None:
    """A write's script-check record as data, or None (with an issue when the file is damaged: a
    documented fail-open, the Evidence page then lacks that module's section)."""
    name = f"{folder}: {path.relative_to(path.parents[3]).as_posix()}"
    found = run_json(path, issues, name)
    if found is None:
        return None
    outcomes = (
        [check_outcome(entry) for entry in found.get("checks", [])]
        if isinstance(found, dict) and isinstance(found.get("checks"), list)
        else None
    )
    if outcomes is None or None in outcomes:
        issues.append(f"{name} is not a script-check record; nothing is shown from it")
        return None
    scripts = found.get("scripts")
    scripts = scripts if isinstance(scripts, dict) else {}
    seen = Counter(o["status"] for o in outcomes if o)
    order = [*CHECK_STATUS_ORDER, *sorted(set(seen) - set(CHECK_STATUS_ORDER))]
    return {
        "response": stored_text(found.get("response_sha256")),
        "counts": [{"status": status, "n": seen[status]} for status in order if seen[status]],
        "scripts": [
            {"name": script, "sha256": stored_text(digest)} for script, digest in scripts.items()
        ],
        "outcomes": outcomes,
    }


CHECK_FILE = re.compile(r"(\d+)\.method-checks(?:-[0-9a-f]{64})?\.json")


def check_files(folder: Path) -> dict[tuple[int, str], list[Path]]:
    """Every record file of the module's request folders, by (attempt, request folder name). The
    writer keeps a differing recheck as `<n>.method-checks-<sha>.json` beside
    `<n>.method-checks.json` (cpos._retain_review), and the files do not say which was acted on, so
    no file time or name decides anything here."""
    found: dict[tuple[int, str], list[Path]] = {}
    if folder.is_symlink() or folder.is_junction() or folder.parent.is_symlink():
        return found  # a linked module or requests folder can lead out of the run
    for path in sorted(folder.glob("*/*.json")):
        named = CHECK_FILE.fullmatch(path.name)
        if named and not path.parent.is_symlink() and not path.is_symlink():
            found.setdefault((int(named[1]), path.parent.name), []).append(path)
    return found


def attempt_records(paths: list[Path], run_folder: str, issues: list[str]) -> list[dict[str, Any]]:
    """The distinct records of one attempt: files with identical bytes count as one."""
    distinct: dict[bytes, Path] = {}
    for path in paths:
        try:
            # Bounded and never blocks on a FIFO (source.regular_chunks); a link is refused.
            distinct.setdefault(b"".join(regular_chunks(path, follow=False)), path)
        except OSError:
            distinct.setdefault(b"", path)  # unreadable: check_record names it in the issues
    return [r for path in distinct.values() if (r := check_record(path, run_folder, issues))]


RESPONSE_PATH = re.compile(r"requests/([A-Z0-9-]+)/([0-9a-f]{64})/([1-9][0-9]*)\.response\.md")


def _parse_response_path(path: object, module: str) -> tuple[int, str] | None:
    if not isinstance(path, str):
        return None
    posix_path = PureWindowsPath(path).as_posix()
    if posix_path.startswith("/") or ".." in PureWindowsPath(path).parts:
        return None
    found = RESPONSE_PATH.fullmatch(posix_path)
    if not found or found[1] != module:
        return None
    return int(found[3]), found[2]


def _is_host_workflow(run_dir: Path, run_folder: str, issues: list[str]) -> bool:
    workflow = run_json(run_dir / "workflow.json", issues, f"{run_folder}: workflow.json")
    return isinstance(workflow, dict) and workflow.get("execution") == "host-session"


def completed_responses(
    run_dir: Path, run_folder: str, issues: list[str]
) -> dict[str, tuple[int, str]] | None:
    """For a host-session run: each module's accepted write as ``(attempt, request folder name)``
    from its ``REPORT_KIND`` completion record, read with either path separator. Returns None for
    any other run. When ``workflow.json`` or a ``REPORT_KIND`` record declares ``host-session``,
    missing, unreadable, ambiguous or malformed completion records fail closed with ``{}`` and an
    issue; when ``workflow.json`` is absent or non-host and the completion record cannot be read,
    returns None with an issue (and ``run_script_checks`` refuses to fall back)."""
    host_workflow = _is_host_workflow(run_dir, run_folder, issues)
    try:
        records = completion_records(run_dir)
    except (ValueError, OSError, RecursionError, MemoryError) as error:
        issues.append(f"{run_folder}: completion record could not be read ({describe(error)})")
        return {} if host_workflow else None
    reports = [record for _, record in records if record.get("kind") == REPORT_KIND]
    host_report = any(r.get("execution") == "host-session" for r in reports)
    if len(reports) != 1:
        if host_workflow or host_report:
            issues.append(
                f"{run_folder}: host-session completion record is missing or ambiguous; "
                "script checks are withheld"
            )
            return {}
        return None
    report = reports[0]
    if not host_workflow and report.get("execution") != "host-session":
        return None
    modules = report.get("modules")
    if report.get("execution") != "host-session" or not isinstance(modules, dict):
        issues.append(
            f"{run_folder}: host-session completion record is malformed; script checks are withheld"
        )
        return {}
    named: dict[str, tuple[int, str]] = {}
    for module, path in modules.items():
        parsed = _parse_response_path(path, module) if isinstance(module, str) else None
        if parsed is not None:
            named[module] = parsed
        else:
            issues.append(f"{run_folder}: the completion record's path for {module} does not parse")
    return named


def run_script_checks(
    run_dir: Path, run: dict[str, Any], outputs: dict[str, Any], issues: list[str]
) -> list[dict[str, Any]]:
    """Each module's script-check record of its accepted write, in the run's module order: the
    last attempt's record among those whose response is the delivered handoff. A module whose
    records match none (a rejected attempt's record is never shown for the accepted one) shows
    nothing and is named in the issues, as does one whose delivered attempt was rechecked with a
    differing record (the files do not say which was acted on); a module with no record, and a
    run with none, give nothing. A host-session run reads only the records beside the response its
    completion record names for the module (a record in any other request folder is not read)."""
    found: list[dict[str, Any]] = []
    issues_before = len(issues)
    completed = completed_responses(run_dir, run["folder"], issues)
    if completed is None and len(issues) > issues_before:
        return found
    for module, entry in run["modules"].items():
        delivered = {outputs[name]["sha256"] for name in entry["outputs"] if name in outputs}
        accepted: list[tuple[int, dict[str, Any]]] = []
        seen = rechecked = False
        if leaves_run(run_dir / "requests" / module, run_dir):
            issues.append(
                f"{run['folder']}: requests/{module} is a link out of the run; "
                "its script-check records are not read"
            )
            continue
        files = check_files(run_dir / "requests" / module)
        if completed is not None:
            files = {key: paths for key, paths in files.items() if key == completed.get(module)}
        for (attempt, _), paths in sorted(files.items()):
            records = attempt_records(paths, run["folder"], issues)
            seen = seen or bool(records)
            mine = [r for r in records if r["response"] in delivered]
            if len(mine) == 1:
                accepted.append((attempt, mine[0]))
            elif mine:
                rechecked = True
        if rechecked:
            issues.append(
                f"{run['folder']}: {module}'s delivered write was rechecked and the files do not "
                "say which record was acted on; none is shown"
            )
        elif seen and not accepted:
            issues.append(
                f"{run['folder']}: {module} has script-check records but none is of the delivered"
                " handoff; none is shown"
            )
        if accepted and not rechecked:
            attempt, record = accepted[-1]
            found.append({"module": module, "attempt": attempt} | record)
    return found


def fetched_origins(
    engine: Path, folder: str, supplied: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Where each file the start page fetched for the run came from, by the name the run pins it
    under (``public_origin.pinned_name``). Only a file whose bytes in the run's drop folder are
    still those fetched has an origin (``public_origin.read_run``). A file pinned under its own
    name must also be pinned with the fetched hash; a converted HTML filing is pinned with its
    text's hash, so its drop bytes are what is checked. A file Credit OS wrote from publishers'
    answers (``public_origin.Written``) is Markdown, pinned under its stored name, and is drawn
    with ``kind`` ``written`` and its answers."""
    found: dict[str, dict[str, Any]] = {}
    for origin in public_origin.read_run(engine, folder):
        if isinstance(origin, public_origin.Written):
            name = origin.name
        else:
            name = public_origin.pinned_name(origin)
        pin = supplied.get(name)
        if not isinstance(pin, dict):
            continue
        if name == origin.name and pin.get("sha256") != origin.sha256:
            continue
        found[name] = (
            {
                "kind": public_origin.KIND_WRITTEN,
                "sha256": origin.sha256,
                "provider": origin.provider,
                "asOf": origin.as_of,
                "title": origin.title,
                "fetchedAt": origin.fetched_at,
                "answers": [
                    {"url": a.url, "sha256": a.sha256, "fetchedAt": a.fetched_at}
                    for a in origin.answers
                ],
            }
            if isinstance(origin, public_origin.Written)
            else origin.shown()
        )
    return found


def _nonempty_text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"non-finite number {token} is not accepted")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        _reject_non_finite(token)
    return value


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _read_fd_bounded(file_fd: int) -> bytes:
    info = os.fstat(file_fd)
    if not stat.S_ISREG(info.st_mode):
        raise UnreadableFile("not a regular file")
    if info.st_size > NEWS_PACK_MAX_BYTES:
        raise UnreadableFile("over the size limit")
    chunks: list[bytes] = []
    total = 0
    while chunk := os.read(file_fd, _NEWS_PACK_READ_CHUNK):
        total += len(chunk)
        if total > NEWS_PACK_MAX_BYTES:
            raise UnreadableFile("over the size limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _read_news_pack_posix(run_dir: Path) -> bytes | None:
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        run_fd = os.open(run_dir, dir_flags)
    except FileNotFoundError:
        return None
    try:
        try:
            inputs_fd = os.open("inputs", dir_flags, dir_fd=run_fd)
        except FileNotFoundError:
            return None
        try:
            file_flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
            try:
                file_fd = os.open("news_pack_sealed.json", file_flags, dir_fd=inputs_fd)
            except FileNotFoundError:
                return None
            try:
                return _read_fd_bounded(file_fd)
            finally:
                os.close(file_fd)
        finally:
            os.close(inputs_fd)
    finally:
        os.close(run_fd)


def _read_news_pack_bytes(run_dir: Path) -> bytes | None:
    if hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"):
        return _read_news_pack_posix(run_dir)
    pack_path = run_dir / "inputs" / "news_pack_sealed.json"
    try:
        return b"".join(regular_chunks(pack_path, follow=False, limit=NEWS_PACK_MAX_BYTES))
    except FileNotFoundError:
        return None


def _news_pack_link(item: dict[str, Any], item_id: str) -> tuple[str, dict[str, Any]] | None:
    """Resolve one sealed vendor_email item to its validated Delivery-only portal link."""
    source_kind = _nonempty_text(item.get("source_kind"))
    if item.get("item_kind") != "signal_vendor_email" or (
        source_kind is None or source_kind.lower() != "vendor_email"
    ):
        return None
    raw_url = _nonempty_text(item.get("display_only_url"))
    if raw_url is None:
        return None
    sanitized_url = unwrap_and_validate_portal_url(raw_url)
    if sanitized_url is None:
        return None
    citation_id = f"news_pack:{item_id}"
    return citation_id, {
        "citationId": citation_id,
        "displayOnlyUrl": sanitized_url,
        "badge": "Vendor login",
        "fetchEligible": False,
        "sourceName": stored_text(item.get("source_name")),
        "title": stored_text(item.get("title")),
        "publishedAt": stored_text(item.get("published_at")),
    }


def _news_pack_links(selected: list[Any], deselected: set[str]) -> dict[str, dict[str, Any]]:
    links: dict[str, dict[str, Any]] = {}
    seen_ids: set[str] = set()
    for item in selected:
        if not isinstance(item, dict):
            raise TypeError("selected_items entry must be an object")
        item_id = item.get("id")
        if (
            not isinstance(item_id, str)
            or not _NEWS_PACK_ITEM_ID.fullmatch(item_id)
            or ".." in item_id
        ):
            raise ValueError("invalid selected_items id")
        if item_id in seen_ids:
            raise ValueError(f"duplicate selected_items id: {item_id}")
        if item_id in deselected:
            raise ValueError(f"deselected item id present in selected_items: {item_id}")
        seen_ids.add(item_id)
        resolved = _news_pack_link(item, item_id)
        if resolved is not None:
            citation_id, entry = resolved
            links[citation_id] = entry
    return links


def _parse_news_pack_payload(raw: bytes, folder: str, issues: list[str]) -> dict[str, Any] | None:
    try:
        payload = json.loads(
            raw.decode("utf-8"),
            parse_constant=_reject_non_finite,
            parse_float=_finite_float,
            object_pairs_hook=_no_duplicate_keys,
        )
    except (ValueError, UnicodeDecodeError, RecursionError, MemoryError) as error:
        issues.append(
            f"{folder}: inputs/news_pack_sealed.json could not be read ({describe(error)})"
        )
        return None
    if not isinstance(payload, dict) or payload.get("schema") != NEWS_PACK_SCHEMA:
        issues.append(f"{folder}: inputs/news_pack_sealed.json has an invalid or missing schema")
        return None
    return payload


def news_pack_evidence(run_dir: Path, issues: list[str]) -> dict[str, Any] | None:
    """Delivery-only metadata and validated vendor portal links from inputs/news_pack_sealed.json.

    Fails closed (returns None with a diagnostic appended to ``issues``) on symlinks, non-regular
    files, oversize files, duplicate JSON keys, invalid/duplicate/deselected IDs, or corrupt
    payloads. Returns None cleanly when absent."""
    folder = run_dir.name
    if run_dir.is_symlink() or run_dir.is_junction() or leaves_run(run_dir / "inputs", run_dir):
        issues.append(
            f"{folder}: inputs/news_pack_sealed.json could not be read (a link out of the run)"
        )
        return None
    try:
        raw = _read_news_pack_bytes(run_dir)
    except OSError as error:
        issues.append(
            f"{folder}: inputs/news_pack_sealed.json could not be read ({describe(error)})"
        )
        return None
    if raw is None or (payload := _parse_news_pack_payload(raw, folder, issues)) is None:
        return None
    window_label = _nonempty_text(payload.get("window_label"))
    selected = payload.get("selected_items")
    deselected_raw = payload.get("deselected_item_ids", [])
    deselected_ok = isinstance(deselected_raw, list) and all(
        isinstance(x, str) for x in deselected_raw
    )
    if window_label is None or not isinstance(selected, list) or not deselected_ok:
        issues.append(
            f"{folder}: inputs/news_pack_sealed.json is missing required News Pack fields"
        )
        return None
    deselected = {x.strip() for x in deselected_raw if x.strip()}
    try:
        links = _news_pack_links(selected, deselected)
    except (TypeError, ValueError) as error:
        issues.append(f"{folder}: inputs/news_pack_sealed.json is invalid ({describe(error)})")
        return None
    return {
        "windowLabel": window_label,
        "windowFrom": _nonempty_text(payload.get("window_from")),
        "windowTo": _nonempty_text(payload.get("window_to")),
        "asOf": _nonempty_text(payload.get("as_of")),
        "lookbackPreset": _nonempty_text(payload.get("lookback_preset")),
        "links": links,
    }


class EvidenceReads(NamedTuple):
    """What the store holds when Evidence is built: the workspace root, the outputs, the parsed
    handoffs by hash and the models."""

    root: Path
    outputs: dict[str, Any]
    sections: dict[str, list[dict[str, Any]]]
    models: list[dict[str, Any]]


def run_evidence(
    key: str, run: dict[str, Any], held: EvidenceReads, issues: list[str]
) -> dict[str, Any]:
    """The run's Evidence page, as data: supplied files and who read them, the delivered
    handoffs, the downloads and the run record. Every value is as stored; one the run does not
    record is None."""
    folder = run["folder"]
    run_dir = held.root / "runs" / folder
    workflow = run_json(run_dir / "workflow.json", issues, f"{folder}: workflow.json")
    workflow = workflow if isinstance(workflow, dict) else {}
    handoffs = []
    read_by: dict[str, list[str]] = {}
    no_sources: list[str] = []
    dates: dict[str, str] = {}
    supplied = workflow.get("sources")
    supplied = supplied if isinstance(supplied, dict) else {}
    # The earlier run's handoffs, pinned for CP-8 alone (owner, 2026-11-11), are not issuer files.
    names = [
        name
        for name in supplied
        if name != "context"
        and not name.startswith("prior/")
        and Path(name).name not in NEWS_PACK_FILES
    ]
    for module, entry in run["modules"].items():
        output = held.outputs.get(entry["default"] or "")
        if output is None:
            continue
        handoffs.append(
            {
                "module": module,
                "name": f"{module}.md",
                "href": f"downloads/{quote(folder)}/{quote(module)}.md",
            }
        )
        parsed = held.sections[output["sha256"]]
        for name, date in document_dates(parsed).items():
            dates.setdefault(name, date)
        if not has_sources_section(parsed):
            no_sources.append(module)
        text = sources_section_text(parsed)
        for name in names:
            if names_file(text, name):
                read_by.setdefault(name, []).append(module)
    origins = fetched_origins(held.root, folder, supplied)
    rows = [
        {
            "name": name,
            "sha256": stored_text(supplied[name].get("sha256"))
            if isinstance(supplied[name], dict)
            else None,
            "type": file_type(name),
            "documentDate": dates.get(name),
            "readBy": read_by.get(name, []),
            "origin": origins.get(name),
        }
        for name in names
    ]
    cap = workflow.get("provider_cap_usd")
    # No delivered handoff has a Sources section: the run recorded nothing about use, so an
    # unnamed file is "use not recorded", not "not used" (missing is not zero).
    nothing_recorded = len(no_sources) == len(handoffs)
    unnamed = [row for row in rows if not row["readBy"]]
    return {
        "sources": [row for row in rows if row["readBy"]],
        "unused": [] if nothing_recorded else unnamed,
        "unrecorded": unnamed if nothing_recorded else [],
        "noSourcesModules": no_sources,
        "handoffs": handoffs,
        "zip": f"downloads/{quote(folder)}/handoffs.zip" if handoffs else None,
        "downloads": run_downloads(run, key, held.models),
        "scriptChecks": run_script_checks(run_dir, run, held.outputs, issues),
        "newsPack": news_pack_evidence(run_dir, issues),
        "record": {
            "hashes": run_hashes(run_dir, workflow, issues),
            "instructions": instruction_rows(workflow, folder, issues),
            "calls": run_calls(run_dir, folder, issues),
            "cap": cap if isinstance(cap, (str, int, float)) else None,
        },
    }
