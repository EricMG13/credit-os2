"""Write the work-PC delta pack: what changed on main since the work PC last synced.

The work PC receives this repository as a ZIP download (no git), already adapted to
its environment. This pack tells it exactly which files, lines and package versions
changed between the commit it last adapted (base) and the commit being downloaded
(head), so it re-adapts only those places. Standard library only; needs git here.

    python tools/work_pc_delta.py generate --base 04e7221            # first pack
    python tools/work_pc_delta.py generate --base "2026-11-10 18:00"  # base by date
    python tools/work_pc_delta.py generate                            # next pack
    python tools/work_pc_delta.py prune --dry-run                     # packs past the window
    python tools/work_pc_delta.py check <folder>                      # on the work PC
    python tools/work_pc_delta.py plan --new <download> --adapted <copy>  # on the work PC

Each pack goes to docs/work-pc/syncs/<NNN>_<date>_<base>-<head>/ (CHANGES.md, changes.patch,
SYNC.json); packs chain, each starting where the previous one ended. By default, NNN is
one more than the highest number ever issued (manifest.json keeps it as last_pack).
`generate --number N` can select a higher number explicitly. manifest.json holds
the git blob hash of every file at the latest head, so `check` (no git needed) shows
whether a downloaded copy matches it, i.e. whether the packs cover everything. `plan`
sorts every file into copy, delete, merge or keep by comparing the download and the
adapted copy with the manifest of the version the adapted copy was made from.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any

PACK_DIR = "docs/work-pc"
STATUS = {"A": "added", "M": "modified", "D": "deleted", "R": "renamed", "T": "type changed"}
SKIPPED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
}
SCOPE = ("--", ".", f":(exclude){PACK_DIR}")
PACK_NAME = re.compile(r"^(\d{3,})_(\d{4}-\d{2}-\d{2})_")
ATTRIBUTE_PATTERN = re.compile(r'"((?:[^"\\]|\\.)*)"(?=\s|$)|(\S+)', re.ASCII)
KEEP_DAYS = 14
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
SPLIT_BYTES = 64 * 1024 * 1024  # split a patch at/above this into parts no larger than this
MAX_FILE_BYTES = 100 * 1024 * 1024  # GitHub's upload limit: refuse any generated file at/above


def run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    command = ["git", "-c", "core.quotePath=false", *args]
    return subprocess.run(command, check=False, cwd=root, capture_output=True, encoding="utf-8")


def git(root: Path, *args: str) -> str:
    done = run_git(root, *args)
    if done.returncode:
        raise SystemExit(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def resolve(root: Path, ref: str, head: str) -> str:
    """A commit-ish, or a date meaning the last first-parent commit of head by then."""
    found = run_git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if found.returncode == 0:
        return found.stdout.strip()
    sha = git(root, "rev-list", "-1", "--first-parent", f"--before={ref}", head).strip()
    if not sha:
        raise SystemExit(f"--base {ref!r} is neither a commit nor a date after the first commit")
    return sha


@dataclass(frozen=True)
class FileChange:
    status: str
    path: str
    old_path: str | None
    added: int | None  # None for binary files
    removed: int | None
    where: str


def new_side_ranges(diff: str) -> str:
    """Line ranges of each hunk in the head version: where to look in the file."""
    parts = []
    for line in diff.splitlines():
        match = HUNK.match(line)
        if match:
            start, count = int(match[1]), int(match[2] or "1")
            if count == 0:
                parts.append(f"removed after L{start}")
            elif count == 1:
                parts.append(f"L{start}")
            else:
                parts.append(f"L{start}-{start + count - 1}")
    return ", ".join(parts)


def line_counts(root: Path, base: str, head: str) -> dict[str, tuple[int | None, int | None]]:
    """Added and removed lines per head path; (None, None) for a binary file."""
    counts: dict[str, tuple[int | None, int | None]] = {}
    fields = iter(git(root, "diff", "-z", "-M", "--numstat", base, head, *SCOPE).split("\0"))
    for field in fields:
        if not field:
            continue
        plus, minus, path = field.split("\t", 2)
        if not path:  # a rename: old and new names follow as separate fields
            next(fields)
            path = next(fields)
        counts[path] = (None, None) if plus == "-" else (int(plus), int(minus))
    return counts


def file_changes(root: Path, base: str, head: str) -> list[FileChange]:
    counts = line_counts(root, base, head)
    changes = []
    tokens = iter(git(root, "diff", "-z", "-M", "--name-status", base, head, *SCOPE).split("\0"))
    for code in tokens:
        if not code:
            continue
        old = next(tokens) if code[0] in "RC" else None
        path = next(tokens)
        paths = [old, path] if old else [path]
        hunks = "" if code[0] == "D" else git(root, "diff", "-U0", "-M", base, head, "--", *paths)
        added, removed = counts.get(path, (None, None))
        changes.append(FileChange(code[0], path, old, added, removed, new_side_ranges(hunks)))
    return changes


def read_toml(root: Path, rev: str, path: str) -> dict[str, Any]:
    shown = run_git(root, "show", f"{rev}:{path}")
    return tomllib.loads(shown.stdout) if shown.returncode == 0 else {}


def locked_versions(lock: dict[str, Any]) -> dict[str, str]:
    versions: dict[str, set[str]] = {}
    for package in lock.get("package", []):
        versions.setdefault(package["name"], set()).add(str(package.get("version", "?")))
    return {name: ", ".join(sorted(found)) for name, found in versions.items()}


def requirement_settings(project: dict[str, Any]) -> dict[str, str]:
    """The pyproject entries that decide what must be installed on the work PC."""
    settings = {
        "requires-python": str(project.get("project", {}).get("requires-python", "")),
        "uv required-version": str(
            project.get("tool", {}).get("uv", {}).get("required-version", "")
        ),
        "dependencies": ", ".join(project.get("project", {}).get("dependencies", [])),
    }
    for group, specs in project.get("dependency-groups", {}).items():
        settings[f"dependency group {group}"] = ", ".join(str(spec) for spec in specs)
    return {key: value for key, value in settings.items() if value}


def compare(before: dict[str, str], after: dict[str, str]) -> list[str]:
    rows = []
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        rows.append(f"| {name} | {old or '(absent)'} | {new or '(removed)'} |")
    return rows


def dependency_section(root: Path, base: str, head: str) -> list[str]:
    lines = ["## Packages and versions", ""]
    for title, before, after in (
        (
            "pyproject.toml requirements",
            requirement_settings(read_toml(root, base, "pyproject.toml")),
            requirement_settings(read_toml(root, head, "pyproject.toml")),
        ),
        (
            "uv.lock installed versions (direct and transitive)",
            locked_versions(read_toml(root, base, "uv.lock")),
            locked_versions(read_toml(root, head, "uv.lock")),
        ),
    ):
        rows = compare(before, after)
        lines += [f"### {title}", ""]
        if rows:
            lines += ["| Item | Before | After |", "|---|---|---|", *rows]
        else:
            lines.append("No change.")
        lines.append("")
    return lines


def merged_changes(root: Path, base: str, head: str) -> list[str]:
    """Each main commit since base; a merge shows its PR title (the body's first line)."""
    log = git(
        root,
        "log",
        "--first-parent",
        "--reverse",
        "--date=short",
        "--format=%H%x1f%ad%x1f%s%x1f%b%x1e",
        f"{base}..{head}",
    )
    lines = ["## Changes merged to main (oldest first)", ""]
    for record in filter(None, (chunk.strip("\n") for chunk in log.split("\x1e"))):
        sha, date, subject, body = record.split("\x1f", 3)
        title = next((line for line in body.splitlines() if line.strip()), "")
        named = (
            f"{title} ({subject})"
            if subject.startswith("Merge pull request") and title
            else subject
        )
        lines.append(f"- `{sha[:9]}` {date} {named}")
    return [*lines, ""] if len(lines) > 2 else [*lines, "None.", ""]


def file_section(changes: list[FileChange]) -> list[str]:
    lines = [
        "## Files changed",
        "",
        "`Where` gives line ranges in the new version; open those lines first.",
        "",
    ]
    by_area: dict[str, list[FileChange]] = {}
    for change in changes:
        by_area.setdefault(
            change.path.split("/", 1)[0] if "/" in change.path else "(root)", []
        ).append(change)
    for area in sorted(by_area):
        lines += [f"### {area}", "", "| Status | File | +/- | Where |", "|---|---|---|---|"]
        for change in by_area[area]:
            name = (
                f"`{change.old_path}` → `{change.path}`" if change.old_path else f"`{change.path}`"
            )
            size = "binary" if change.added is None else f"+{change.added} −{change.removed}"
            status = STATUS.get(change.status, change.status)
            lines.append(f"| {status} | {name} | {size} | {change.where or '—'} |")
        lines.append("")
    return lines


def manifest(root: Path, head: str) -> dict[str, str]:
    """Git blob hash of every regular file at head, outside the pack folder."""
    files = {}
    for entry in git(root, "ls-tree", "-r", "-z", head).split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        mode, kind, sha = meta.split()
        if kind == "blob" and mode in ("100644", "100755") and not path.startswith(PACK_DIR + "/"):
            files[path] = sha
    return files


def blob_hash(data: bytes) -> str:
    """Git's object id for file content, computable without git."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def sha256_hex(data: bytes) -> str:
    """Plain SHA-256 digest, used by the pack metadata and the work PC to verify a part."""
    return hashlib.sha256(data, usedforsecurity=False).hexdigest()


def split_patch(data: bytes) -> list[bytes] | None:
    """Numbered parts when the patch is at/above the split threshold, else ``None``.

    The first part is ``changes.patch.1``. Concatenating the parts in index order
    reproduces ``data`` exactly (including CRLF and binary bytes).
    """
    if len(data) < SPLIT_BYTES:
        return None
    return [data[start : start + SPLIT_BYTES] for start in range(0, len(data), SPLIT_BYTES)]


def parse_pack_name(name: str) -> tuple[int, date] | None:
    """Return the number and calendar date encoded at the start of a pack name."""
    match = PACK_NAME.match(name)
    if not match:
        return None
    try:
        return int(match[1]), date.fromisoformat(match[2])
    except ValueError:
        return None


def packs(syncs: Path) -> tuple[list[tuple[int, date, Path]], list[Path]]:
    """Pack folders as (number, date, folder), and the entries not named like a pack."""
    named, other = [], []
    for entry in sorted(syncs.iterdir()) if syncs.is_dir() else []:
        parsed = parse_pack_name(entry.name)
        if parsed is not None and entry.is_dir() and not entry.is_symlink():
            named.append((*parsed, entry))
        else:
            other.append(entry)
    return named, other


def last_pack_number(root: Path) -> int:
    """The highest pack number ever issued: the manifest's record or a folder still here."""
    record = root / PACK_DIR / "manifest.json"
    recorded = json.loads(record.read_text(encoding="utf-8")) if record.is_file() else {}
    present = [number for number, _, _ in packs(root / PACK_DIR / "syncs")[0]]
    return max([int(recorded.get("last_pack", 0)), *present])


def expired(named: list[tuple[int, date, Path]], keep_days: int, today: date) -> list[Path]:
    """Select expired packs in input order, retaining the highest number."""
    newest = max((number for number, _, _ in named), default=0)
    return [
        folder
        for number, day, folder in named
        if number != newest and (today - day).days > keep_days
    ]


def _left_alone_reason(entry: Path) -> str:
    return "symlink" if entry.is_symlink() else "not NNN_YYYY-MM-DD_..."


def prune(root: Path, keep_days: int, today: date, dry_run: bool) -> list[str]:
    """Remove packs dated more than keep_days before today; never the newest pack."""
    if keep_days < 0:
        raise SystemExit("--keep-days must be 0 or more")
    named, other = packs(root / PACK_DIR / "syncs")
    to_remove = expired(named, keep_days, today)
    report = [f"{'would remove' if dry_run else 'removed'} {folder.name}" for folder in to_remove]
    report += [f"left alone ({_left_alone_reason(entry)}): {entry.name}" for entry in other]
    if not dry_run:
        for folder in to_remove:
            shutil.rmtree(folder)
    summary = f"prune: {len(to_remove)} {'to remove' if dry_run else 'removed'}"
    kept = f"{len(named) - len(to_remove)} kept, {len(other)} left alone"
    return [*report, f"{summary}, {kept}; window {keep_days} days before {today.isoformat()}"]


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.tmp-")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def commit_utc_date(committer_iso: str) -> str:
    """The UTC calendar date of a `%cI` timestamp, the date prune and --keep-days count in."""
    return datetime.fromisoformat(committer_iso).astimezone(UTC).date().isoformat()


def write_pack(root: Path, base: str, head: str, number: int | None = None) -> Path:
    previous = last_pack_number(root)
    if number is None:
        number = previous + 1
    elif number <= previous:
        raise SystemExit(
            f"--number {number} must exceed the highest existing pack number {previous}"
        )
    changes = file_changes(root, base, head)
    commit_date = git(root, "log", "-1", "--format=%cI", head).strip()
    syncs = root / PACK_DIR / "syncs"
    syncs.mkdir(parents=True, exist_ok=True)
    out = syncs / f"{number:03d}_{commit_utc_date(commit_date)}_{base[:7]}-{head[:7]}"
    sync = {
        "base": base,
        "head": head,
        "head_date": commit_date,
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "files_changed": len(changes),
    }
    header = [
        "# Changes for the work PC",
        "",
        (
            f"From `{base[:12]}` (the version the work PC last adapted) to `{head[:12]}` "
            f"({commit_date}). {len(changes)} file(s) changed. "
            "See docs/work-pc/README.md for how to use this."
        ),
        "",
    ]
    body = header + dependency_section(root, base, head) + merged_changes(root, base, head)
    stage = Path(tempfile.mkdtemp(dir=syncs, prefix=".pack-tmp-"))
    try:
        (stage / "CHANGES.md").write_text("\n".join(body + file_section(changes)), encoding="utf-8")
        # The patch is written as git printed it: text mode turns a CRLF line's CR into a bare LF.
        patch = subprocess.run(
            [
                "git",
                "-c",
                "core.quotePath=false",
                "diff",
                "-M",
                "--binary",
                "--full-index",
                base,
                head,
                *SCOPE,
            ],
            check=False,
            cwd=root,
            capture_output=True,
        )
        if patch.returncode:
            err = patch.stderr.decode("utf-8", "replace").strip()
            raise SystemExit(f"git diff failed: {err}")
        patch_bytes = patch.stdout
        parts = split_patch(patch_bytes)
        if parts is None:
            (stage / "changes.patch").write_bytes(patch_bytes)
            sync["patch"] = "changes.patch"
        else:
            width = len(str(len(parts)))
            entry = []
            for index, part in enumerate(parts, start=1):
                name = f"changes.patch.{index:0{width}d}"
                (stage / name).write_bytes(part)
                entry.append(
                    {
                        "file": name,
                        "offset": (index - 1) * SPLIT_BYTES,
                        "length": len(part),
                        "sha256": sha256_hex(part),
                    }
                )
            (stage / "changes.patch.json").write_text(
                json.dumps(
                    {
                        "format": "split",
                        "total_length": len(patch_bytes),
                        "sha256": sha256_hex(patch_bytes),
                        "parts": entry,
                    },
                    indent=1,
                )
                + "\n",
                encoding="utf-8",
            )
            sync["patch"] = "changes.patch.json"
        (stage / "SYNC.json").write_text(json.dumps(sync, indent=2) + "\n", encoding="utf-8")
        record = {
            "head": head,
            "head_date": commit_date,
            "last_pack": number,
            "files": manifest(root, head),
        }
        manifest_text = json.dumps(record, indent=1, sort_keys=True) + "\n"
        oversized = sorted(
            entry.name for entry in stage.iterdir() if entry.stat().st_size > MAX_FILE_BYTES
        )
        if oversized:
            raise SystemExit(
                "refusing to publish: a generated file exceeds the "
                f"{MAX_FILE_BYTES} byte upload limit: {', '.join(oversized)}"
            )
        manifest_size = len(manifest_text.encode("utf-8"))
        if manifest_size > MAX_FILE_BYTES:
            raise SystemExit(
                "refusing to publish: manifest.json is "
                f"{manifest_size} bytes, over the {MAX_FILE_BYTES} byte upload limit"
            )
        stage.rename(out)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    _write_text_atomic(root / PACK_DIR / "manifest.json", manifest_text)
    return out


def local_files(folder: Path) -> dict[str, Path]:
    """Files under folder by posix path, without the pack folder, caches and environments."""
    found = {}
    for directory, subdirectories, names in os.walk(folder):
        subdirectories[:] = [
            name
            for name in subdirectories
            if name not in SKIPPED_DIRS and not Path(directory, name).is_symlink()
        ]
        for name in names:
            path = Path(directory, name)
            if path.is_symlink():
                continue
            relative = path.relative_to(folder).as_posix()
            if not relative.startswith(PACK_DIR + "/"):
                found[relative] = path
    return found


class UnsupportedArchiveAttributes(Exception):
    """An extracted tree uses a CRLF rule outside the supported literal root paths."""


def archive_attribute_rules(path: Path) -> list[tuple[str, set[str]]]:
    """Split rules on LF and treat CR as whitespace within each line."""
    rules = []
    data = path.read_bytes().removeprefix(b"\xef\xbb\xbf")
    for raw in data.split(b"\n"):
        line = raw.decode("utf-8", errors="surrogateescape").lstrip(" \t\r")
        if line.startswith("#"):
            continue
        match = ATTRIBUTE_PATTERN.match(line)
        if match is not None:
            pattern = match[1] if match[1] is not None else match[2]
            attributes = set(re.findall(r"\S+", line[match.end() :], flags=re.ASCII))
            rules.append((pattern, attributes))
    return rules


def archive_rule_may_match(pattern: str, relative: PurePosixPath) -> bool:
    # Git supports escapes, POSIX character classes, and **/ matching zero directories.
    # fnmatch cannot rule out a match in those cases.
    if any(token in pattern for token in ("\\", "[:", "[^", "**/")):
        return True
    target = relative.as_posix() if "/" in pattern else relative.name
    return fnmatchcase(
        target.encode("utf-8", "surrogateescape"),
        pattern.removeprefix("/").encode("utf-8", "surrogateescape"),
    )


def archive_attribute_names(attributes: set[str]) -> set[str]:
    return {attribute.lstrip("-!").partition("=")[0] for attribute in attributes}


def archive_crlf_paths(files: dict[str, Path]) -> set[str]:
    """Accept literal root CRLF rules only when no applicable rule can alter them."""
    root = ".gitattributes"
    rules_by_file = {
        name: archive_attribute_rules(path) for name, path in files.items() if path.name == root
    }
    root_patterns = Counter(pattern for pattern, _ in rules_by_file.get(root, []))
    sensitive = {"text", "eol", "binary", "crlf"} | {
        pattern.removeprefix("[attr]") for pattern in root_patterns if pattern.startswith("[attr]")
    }
    crlf_paths = {}
    for name, rules in rules_by_file.items():
        for pattern, attributes in rules:
            if "eol=crlf" not in attributes:
                continue
            conflicting = archive_attribute_names(attributes - {"text", "eol=crlf"}) & sensitive
            if (
                name != root
                or any(char in pattern for char in "*?[!\\")
                or root_patterns[pattern] != 1
                or conflicting
            ):
                raise UnsupportedArchiveAttributes(
                    f"{files[name]}: unsupported eol=crlf pattern {pattern!r}"
                )
            crlf_paths[pattern.removeprefix("/")] = pattern

    for name, literal in crlf_paths.items():
        target = PurePosixPath(name)
        for directory in target.parents:
            source = (directory / root).as_posix()
            relative = target.relative_to(directory)
            for pattern, attributes in rules_by_file.get(source, []):
                if source == root and pattern == literal:
                    continue
                if archive_attribute_names(attributes) & sensitive and archive_rule_may_match(
                    pattern, relative
                ):
                    raise UnsupportedArchiveAttributes(
                        f"{files[source]}: rule {pattern!r} overlaps eol=crlf path {name!r}"
                    )
    return set(crlf_paths)


def comparison_hash(path: Path, expected: str | None, crlf: bool) -> str:
    """Prefer an exact base match, otherwise compare attributed files in LF form."""
    data = path.read_bytes()
    actual = blob_hash(data)
    if crlf and actual != expected and b"\r\n" in data:
        return blob_hash(data.replace(b"\r\n", b"\n"))
    return actual


def check(folder: Path, record_path: Path) -> list[str]:
    """Files in folder that differ from, are missing from, or are absent in the manifest."""
    expected: dict[str, str] = json.loads(record_path.read_text(encoding="utf-8"))["files"]
    found = local_files(folder)
    crlf_paths = archive_crlf_paths(found)
    report = [
        f"differs  {name}"
        for name in sorted(expected.keys() & found.keys())
        if comparison_hash(found[name], expected[name], name in crlf_paths) != expected[name]
    ]
    report += [f"missing  {name}" for name in sorted(expected.keys() - found.keys())]
    report += [f"extra    {name}" for name in sorted(found.keys() - expected.keys())]
    return report


def comparison_hashes(
    files: dict[str, Path], base: dict[str, str], crlf_paths: set[str]
) -> dict[str, str]:
    return {
        name: comparison_hash(path, base.get(name), name in crlf_paths)
        for name, path in files.items()
    }


def plan_action(base: str | None, new: str | None, adapted: str | None) -> str | None:
    """What to do with one path, from its hash in the base version, download and copy."""
    if new == base:
        return "keep" if adapted != base else None  # an adaptation, or untouched
    if adapted == base:
        return "copy" if new else "delete"  # changed upstream only: take the download
    return None if adapted == new else "merge"  # changed on both sides


def plan(new: Path, adapted: Path, base_record: Path) -> list[str]:
    """Each path the update touches or the work PC adapted, with its action, merges first."""
    base: dict[str, str] = json.loads(base_record.read_text(encoding="utf-8"))["files"]
    new_files, adapted_files = local_files(new), local_files(adapted)
    new_rules, adapted_rules = archive_crlf_paths(new_files), archive_crlf_paths(adapted_files)
    downloaded = comparison_hashes(new_files, base, new_rules)
    local = comparison_hashes(adapted_files, base, adapted_rules)
    rows: dict[str, list[str]] = {"merge": [], "copy": [], "delete": [], "keep": []}
    for name in sorted(base.keys() | downloaded.keys() | local.keys()):
        action = plan_action(base.get(name), downloaded.get(name), local.get(name))
        if action:
            rows[action].append(f"{action:<7}{name}")
    counts = ", ".join(f"{len(found)} {action}" for action, found in rows.items())
    return [line for found in rows.values() for line in found] + [f"plan: {counts}"]


def generate(root: Path, base_ref: str | None, head_ref: str, number: int | None = None) -> str:
    head = resolve(root, head_ref, head_ref)
    record = root / PACK_DIR / "manifest.json"
    if base_ref is None:
        if not record.is_file():
            raise SystemExit("--base is required until a first pack records manifest.json")
        base_ref = json.loads(record.read_text(encoding="utf-8"))["head"]
    base = resolve(root, base_ref, head)
    # Only pack commits since the last pack (e.g. the pack's own commit): nothing to list.
    if run_git(root, "diff", "--quiet", base, head, *SCOPE).returncode == 0:
        return f"nothing to do: no change outside {PACK_DIR} since {base[:12]}"
    out = write_pack(root, base, head, number=number)
    return f"wrote {out.relative_to(root).as_posix()}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("generate", help="write the next pack (needs git)")
    make.add_argument("--base", help="commit or date the work PC last adapted")
    make.add_argument("--head", default="origin/main", help="commit being downloaded")
    make.add_argument("--number", type=int, help="pack number above the highest existing number")
    verify = commands.add_parser("check", help="compare a folder with manifest.json")
    verify.add_argument("folder", type=Path, help="the downloaded or adapted copy")
    verify.add_argument(
        "--manifest", type=Path, help="default: <folder>/docs/work-pc/manifest.json"
    )
    sort = commands.add_parser("plan", help="copy/delete/merge/keep for each file")
    sort.add_argument("--new", type=Path, required=True, help="the unchanged download")
    sort.add_argument("--adapted", type=Path, required=True, help="the work PC's copy")
    sort.add_argument(
        "--base-manifest",
        type=Path,
        help="manifest of the version the copy was adapted from; "
        "default: <adapted>/docs/work-pc/manifest.json",
    )
    expire = commands.add_parser("prune", help="remove packs older than the retention window")
    expire.add_argument(
        "--keep-days",
        type=int,
        default=KEEP_DAYS,
        help=f"keep packs dated within this many days of today, UTC (default {KEEP_DAYS})",
    )
    expire.add_argument("--dry-run", action="store_true", help="list, remove nothing")
    root = Path(__file__).resolve().parents[1]
    args = parser.parse_args(argv)
    if args.command == "prune":
        print("\n".join(prune(root, args.keep_days, datetime.now(UTC).date(), args.dry_run)))
        return 0
    if args.command == "generate":
        print(generate(root, args.base, args.head, number=args.number))
        return 0
    try:
        if args.command == "plan":
            record = args.base_manifest or args.adapted / PACK_DIR / "manifest.json"
            if not record.is_file():
                parser.error(
                    f"{record} not found: pass --base-manifest (see docs/work-pc/README.md)"
                )
            print("\n".join(plan(args.new, args.adapted, record)))
            return 0
        record = args.manifest or args.folder / PACK_DIR / "manifest.json"
        if not record.is_file():
            parser.error(f"{record} not found: pass --manifest (see docs/work-pc/README.md)")
        report = check(args.folder, record)
    except UnsupportedArchiveAttributes as error:
        parser.error(str(error))
    print("\n".join(report) or "identical to the manifest: the packs cover every change")
    return 1 if report else 0


if __name__ == "__main__":
    sys.exit(main())
