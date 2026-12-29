"""Re-test CP-5's hybrid audit on a frozen folder through Codex (D653, D-S9-20..23).

Stage 1 audits each handoff in its own Codex call; stage 2 merges every stage-1 answer.
Nothing here runs the launcher or the dev ledger (D-C8); only files of the frozen folder
leave the machine (D668), through bundles that are removed by exact path after each call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / "src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from deploy_workflow.owners.cpos_launch_prompts import CP5_AUDIT_TEXT, CP5_HYBRID_BLOCK
from tools.host_codex_driver import (
    PAGE_BYTES,
    CallOptions,
    CodexRoute,
    PageIndex,
    Telemetry,
    TruncatedRead,
    call_codex,
    make_bundle_directory,
)

HANDOFF = re.compile(r"(CP-[A-Z0-9]+)\.md")
EFFORTS = ("medium", "high")
TIERS = ("default", "fast", "ultrafast")
RECORD = "retest-record.jsonl"


class Refused(ValueError):
    """The frozen folder or the output folder is not acceptable; no call was made."""


class AuditRequest(NamedTuple):
    stage: int
    module: str
    prompt: str
    handoffs: Sequence[Path]
    template: str | None = None


def _regular(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def check_frozen(frozen: Path) -> dict[str, Path]:
    """Return module -> handoff path, refusing anything outside the D-S9-21 layout."""
    if frozen.is_symlink() or not frozen.is_dir():
        raise Refused(f"frozen folder is not a plain directory: {frozen}")
    for entry in frozen.iterdir():
        allowed = (entry.name == "method.md" and _regular(entry)) or (
            entry.name in ("handoffs", "sources") and entry.is_dir() and not entry.is_symlink()
        )
        if not allowed:
            raise Refused(f"entry not allowed in the frozen folder: {entry.name}")
    handoffs = frozen / "handoffs"
    if not handoffs.is_dir():
        raise Refused("the frozen folder holds no handoffs")
    modules: dict[str, Path] = {}
    for entry in sorted(handoffs.iterdir()):
        match = HANDOFF.fullmatch(entry.name)
        if match is None or not _regular(entry):
            raise Refused(f"not a CP module handoff file: handoffs/{entry.name}")
        modules[match.group(1)] = entry
    if not modules:
        raise Refused("the frozen folder holds no handoffs")
    if (frozen / "sources").is_dir() and not all(
        not entry.is_symlink() and (entry.is_file() or entry.is_dir())
        for entry in (frozen / "sources").rglob("*")
    ):
        raise Refused("sources/ may hold regular files and directories only")
    return modules


def bundle_digest(bundle: Path) -> str:
    """Hash the bundle's relative file names and bytes, in sorted order."""
    digest = hashlib.sha256()
    for path in sorted(bundle.rglob("*")):
        if path.is_dir():
            if not any(path.iterdir()):
                digest.update(path.relative_to(bundle).as_posix().encode() + b"/\0")
            continue
        digest.update(path.relative_to(bundle).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def _check_frozen_digest(frozen: Path, expected: str) -> None:
    try:
        check_frozen(frozen)
        actual = bundle_digest(frozen)
    except (Refused, OSError) as error:
        raise ValueError(f"frozen folder changed during the run: {error}") from error
    if actual != expected:
        raise ValueError("frozen folder changed during the run: digest mismatch")


def _method(frozen: Path) -> str:
    path = frozen / "method.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _request(lead: str, method: str, body: str) -> str:
    parts = [lead, f"Method:\n{method}" if method else "", body]
    return "\n\n".join(part for part in parts if part)


def _inside_folder(path: Path, folder: Path) -> bool:
    # Compare filesystem identity so different casing on a Mac does not bypass the check.
    if not folder.exists():
        return path.resolve().is_relative_to(folder.resolve())
    return any(parent.exists() and parent.samefile(folder) for parent in path.parents)


def _output_path(out: Path, frozen: Path) -> Path:
    if out.is_symlink() or out.exists():
        raise Refused(f"--out already exists: {out}")
    resolved = out.resolve()
    if resolved.exists() or _inside_folder(resolved, frozen):
        raise Refused(f"--out must be new and outside the frozen folder: {out}")
    return resolved


def _copy_input(index: PageIndex, source: Path, local: Path) -> None:
    if source.stat().st_size > PAGE_BYTES:
        index.write(local, source.read_bytes())
        return
    if local.exists():
        raise ValueError(f"bundle filename collision: {local}")
    shutil.copyfile(source, local)


@contextmanager
def _make_bundle(frozen: Path, request: AuditRequest, out: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="qa-cp5-") as temp:
        bundle = Path(temp).resolve()
        if _inside_folder(bundle, out) or _inside_folder(bundle, frozen):
            raise Refused("temp bundle would sit inside the output or frozen folder")
        sources = frozen / "sources"
        source_paths = sorted(sources.rglob("*")) if sources.is_dir() else []
        reserved = {bundle / path.name for path in request.handoffs}
        reserved.update(bundle / path.relative_to(frozen) for path in source_paths)
        reserved.update({bundle / "method.md", bundle / "sources", bundle / "REQUEST.md"})
        index = PageIndex(bundle, reserved=reserved)
        for path in request.handoffs:
            _copy_input(index, path, bundle / path.name)
        method = frozen / "method.md"
        if method.is_file():
            _copy_input(index, method, bundle / "method.md")
        if sources.is_dir():
            make_bundle_directory(bundle / "sources")
            for path in source_paths:
                local = bundle / path.relative_to(frozen)
                if path.is_dir():
                    make_bundle_directory(local)
                else:
                    _copy_input(index, path, local)
        index.finish(request.prompt)
        yield bundle


def run_call(
    row: dict[str, object], route: CodexRoute, bundle: Path, out: Path, *, retry: bool
) -> bytes:
    """Append a record for this Codex call even if it raises."""
    name = f"stage{row['stage']}-{row['module']}"
    if retry:
        name += ".retry"
    telemetry = Telemetry()
    error: str | None = None
    started = time.monotonic()
    try:
        return call_codex(
            route,
            bundle,
            out / "events" / f"{name}.events.jsonl",
            telemetry,
            CallOptions(allow_truncated=retry),
        )
    except BaseException as caught:
        error = f"{type(caught).__name__}: {caught}"
        raise
    finally:
        seen = telemetry.observed
        row.update(
            observed={key: seen.get(key) for key in ("model", "effort", "tier")},
            tokens_in=telemetry.tokens_in,
            tokens_out=telemetry.tokens_out,
            compacted=telemetry.compacted,
            truncated_outputs=len(telemetry.truncated_outputs),
            retry=retry,
            truncated_unresolved=error is None and bool(telemetry.truncated_outputs),
            blocked_read=telemetry.blocked_read,
            outside_path_suspects=telemetry.outside_path_suspects,
            unaudited_commands=telemetry.unaudited_commands,
            unaudited_count=len(telemetry.unaudited_commands),
            events_file=telemetry.events_file,
            wall_seconds=round(time.monotonic() - started, 3),
            exit=telemetry.exit_code if telemetry.exit_code is not None else -1,
            error=error,
        )
        with (out / RECORD).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")


def _one_call(request: AuditRequest, args: argparse.Namespace, frozen_sha256: str) -> bytes:
    prefix = f"stage{request.stage}"
    model, effort, tier = (getattr(args, f"{prefix}_{key}") for key in ("model", "effort", "tier"))
    route = CodexRoute(model, effort, tier, args.call_timeout)
    row: dict[str, object] = {
        "stage": request.stage,
        "module": request.module,
        "requested": {"model": model, "effort": effort, "tier": tier},
        "frozen_sha256": frozen_sha256,
        "prompt_sha256": hashlib.sha256(request.prompt.encode()).hexdigest(),
        "template_sha256": hashlib.sha256(
            (request.template or request.prompt).encode()
        ).hexdigest(),
    }

    def attempt(*, retry: bool) -> bytes:
        _check_frozen_digest(args.frozen, frozen_sha256)
        with _make_bundle(args.frozen, request, args.out) as bundle:
            digest = bundle_digest(bundle)
            if row.setdefault("bundle_sha256", digest) != digest:
                raise ValueError("bundle contents changed before the truncated-read retry")
            return run_call(row.copy(), route, bundle, args.out, retry=retry)

    try:
        answer = attempt(retry=False)
    except TruncatedRead:
        answer = attempt(retry=True)
    target = args.out / prefix / f"{request.module}.md"
    with target.open("xb") as stream:
        stream.write(answer)
    return answer


def retest(args: argparse.Namespace) -> int:
    modules = check_frozen(args.frozen)
    args.out = _output_path(args.out, args.frozen)
    frozen_sha256 = bundle_digest(args.frozen)
    args.out.mkdir(parents=True)
    for sub in ("stage1", "stage2", "events"):
        (args.out / sub).mkdir()
    method = _method(args.frozen)
    answers: dict[str, str] = {}
    for module, path in modules.items():
        prompt = _request(CP5_AUDIT_TEXT, method, f"Handoff to audit: {path.name}")
        answer = _one_call(AuditRequest(1, module, prompt, [path]), args, frozen_sha256)
        answers[module] = answer.decode("utf-8")
    handoffs = list(modules.values())
    template = _request(
        CP5_HYBRID_BLOCK, method, f"Handoff files: {', '.join(p.name for p in handoffs)}"
    )
    sections = [
        template,
        *(f"Stage-1 answer for {name}:\n{text}" for name, text in answers.items()),
    ]
    request = AuditRequest(2, "CP-5", "\n\n".join(sections), handoffs, template)
    _one_call(request, args, frozen_sha256)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    for stage in ("stage1", "stage2"):
        parser.add_argument(f"--{stage}-model", required=True)
        parser.add_argument(f"--{stage}-effort", choices=EFFORTS, required=True)
        parser.add_argument(f"--{stage}-tier", choices=TIERS, required=True)
    parser.add_argument("--call-timeout", type=float, default=2700)
    return parser


def main(argv: Sequence[str]) -> int:
    args = _parser().parse_args(list(argv))
    try:
        return retest(args)
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    except (ValueError, TypeError, OSError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
