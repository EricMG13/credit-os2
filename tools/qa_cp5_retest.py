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
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / "src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from deploy_workflow.owners.cpos_launch_prompts import CP5_AUDIT_TEXT, CP5_HYBRID_BLOCK
from tools.host_codex_driver import CodexRoute, Telemetry, call_codex

HANDOFF = re.compile(r"(CP-[A-Z0-9]+)\.md")
EFFORTS = ("medium", "high")
TIERS = ("default", "fast", "ultrafast")
RECORD = "retest-record.jsonl"


class Refused(ValueError):
    """The frozen folder or the output folder is not acceptable; no call was made."""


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
    modules: dict[str, Path] = {}
    for entry in sorted((frozen / "handoffs").iterdir()):
        match = HANDOFF.fullmatch(entry.name)
        if match is None or not _regular(entry):
            raise Refused(f"not a CP module handoff file: handoffs/{entry.name}")
        modules[match.group(1)] = entry
    if not modules:
        raise Refused("the frozen folder holds no handoffs")
    if (frozen / "sources").is_dir() and not all(
        _regular(entry) for entry in (frozen / "sources").iterdir()
    ):
        raise Refused("sources/ may hold regular files only")
    return modules


def bundle_digest(bundle: Path) -> str:
    """Hash the bundle's relative file names and bytes, in sorted order."""
    digest = hashlib.sha256()
    for path in sorted(p for p in bundle.rglob("*") if p.is_file()):
        digest.update(path.relative_to(bundle).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def _method(frozen: Path) -> str:
    path = frozen / "method.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _request(lead: str, method: str, body: str) -> str:
    parts = [lead, f"Method:\n{method}" if method else "", body]
    return "\n\n".join(part for part in parts if part)


def _make_bundle(frozen: Path, handoffs: Sequence[Path], request: str, out: Path) -> Path:
    bundle = Path(tempfile.mkdtemp(prefix="qa-cp5-")).resolve()
    if out.resolve() in (bundle, *bundle.parents) or frozen.resolve() in (bundle, *bundle.parents):
        shutil.rmtree(bundle)
        raise Refused("temp bundle would sit inside the output or frozen folder")
    (bundle / "REQUEST.md").write_text(request, encoding="utf-8")
    for path in handoffs:
        shutil.copyfile(path, bundle / path.name)
    if (frozen / "method.md").is_file():
        shutil.copyfile(frozen / "method.md", bundle / "method.md")
    if (frozen / "sources").is_dir():
        shutil.copytree(frozen / "sources", bundle / "sources")
    return bundle


def _row(
    stage: int, module: str, route: dict[str, str], request: str, bundle: Path
) -> dict[str, object]:
    return {
        "stage": stage,
        "module": module,
        "requested": route,
        "prompt_sha256": hashlib.sha256(request.encode()).hexdigest(),
        "bundle_sha256": bundle_digest(bundle),
    }


def run_call(
    row: dict[str, object], route: CodexRoute, bundle: Path, out: Path, name: str
) -> bytes | None:
    """One Codex call; append its record line; return the answer, or None on failure."""
    telemetry = Telemetry()
    answer: bytes | None = None
    error: str | None = None
    started = time.monotonic()
    try:
        answer = call_codex(route, bundle, out / "events" / f"{name}.events.jsonl", telemetry)
    except (ValueError, OSError, subprocess.TimeoutExpired) as caught:
        error = f"{type(caught).__name__}: {caught}"
    seen = telemetry.observed
    row.update(
        observed={key: seen.get(key) for key in ("model", "effort", "tier")},
        tokens_in=telemetry.tokens_in,
        tokens_out=telemetry.tokens_out,
        compacted=telemetry.compacted,
        truncated_outputs=len(telemetry.truncated_outputs),
        wall_seconds=round(time.monotonic() - started, 3),
        exit=telemetry.exit_code if telemetry.exit_code is not None else -1,
        error=error,
    )
    with (out / RECORD).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row) + "\n")
    return answer


def _one_call(
    stage: int, module: str, request: str, args: argparse.Namespace, handoffs: Sequence[Path]
) -> bytes | None:
    prefix = f"stage{stage}"
    model, effort, tier = (getattr(args, f"{prefix}_{key}") for key in ("model", "effort", "tier"))
    route = {"model": model, "effort": effort, "tier": tier}
    bundle = _make_bundle(args.frozen, handoffs, request, args.out)
    try:
        row = _row(stage, module, route, request, bundle)
        codex = CodexRoute(model, effort, tier, args.call_timeout)
        answer = run_call(row, codex, bundle, args.out, f"{prefix}-{module}")
    finally:
        shutil.rmtree(bundle)
    if answer is not None:
        target = args.out / prefix / f"{module}.md"
        with target.open("xb") as stream:
            stream.write(answer)
    return answer


def retest(args: argparse.Namespace) -> int:
    modules = check_frozen(args.frozen)
    if args.out.exists():
        raise Refused(f"--out already exists: {args.out}")
    for sub in ("stage1", "stage2", "events"):
        (args.out / sub).mkdir(parents=True)
    method = _method(args.frozen)
    answers: dict[str, str] = {}
    for module, path in modules.items():
        body = f"Handoff to audit: {path.name}"
        answer = _one_call(1, module, _request(CP5_AUDIT_TEXT, method, body), args, [path])
        if answer is None:
            return 1
        answers[module] = answer.decode("utf-8")
    sections = [f"Handoff files: {', '.join(p.name for p in modules.values())}"]
    sections += [f"Stage-1 answer for {name}:\n{text}" for name, text in answers.items()]
    request = _request(CP5_HYBRID_BLOCK, method, "\n\n".join(sections))
    return 0 if _one_call(2, "CP-5", request, args, list(modules.values())) is not None else 1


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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
