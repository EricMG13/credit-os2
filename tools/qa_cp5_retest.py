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
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple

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


_REASONS = ("truncated_unresolved", "compacted", "unverifiable_route", "error")
Record = Mapping[str, Any]


def _resolve_record_source(source: Path | str) -> tuple[Path, Path | None]:
    output_dir: Path | None
    if isinstance(source, str) and not source.strip():
        raise Refused("empty record path")
    path = Path(source)
    if path.is_symlink():
        raise Refused(f"symlink in record path: {path}")
    if path.is_dir():
        record_path, output_dir = path / RECORD, path
    else:
        record_path = path
        output_dir = path.parent if path.name == RECORD else None
    if record_path.is_symlink() or not _regular(record_path):
        raise Refused(f"expected a regular record file: {record_path}")
    return record_path, output_dir


def _read_records(path: Path) -> Iterator[Record]:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def _discover_stage1_modules(output_dir: Path | None) -> tuple[str, ...]:
    if output_dir is None:
        return ()
    stage1 = output_dir / "stage1"
    if stage1.is_symlink() or (stage1.exists() and not stage1.is_dir()):
        raise Refused(f"expected a plain stage1 directory: {stage1}")
    if not stage1.exists():
        return ()
    modules = []
    for entry in stage1.iterdir():
        match = HANDOFF.fullmatch(entry.name)
        if match is None:
            continue
        if not _regular(entry):
            raise Refused(f"expected a regular stage1 artifact: {entry}")
        modules.append(_valid_identifier(match.group(1), "module"))
    return tuple(sorted(modules))


def _is_record(row: object) -> bool:
    return isinstance(row, Mapping)


def _valid_identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or "/" in value:
        raise ValueError(f"{label} must be a non-empty string without '/'")
    return value


def _validate_flags(row: Record) -> None:
    for key in ("compacted", "truncated_unresolved", "retry"):
        if key in row and type(row[key]) is not bool:
            raise ValueError(f"{key} must be a boolean")
    count = row.get("truncated_outputs")
    if count is not None and (type(count) is not int or count < 0):
        raise ValueError("truncated_outputs must be a non-negative integer")


def _attempt_key(row: Record) -> tuple[int, str, str]:
    if not _is_record(row):
        raise ValueError("record must be an object")
    stage, arm = row.get("stage"), row.get("arm")
    if type(stage) is not int or stage not in (1, 2):
        raise ValueError("stage must be 1 or 2")
    module = _valid_identifier(row.get("module"), "module")
    if stage == 2 and module != "CP-5":
        raise ValueError("stage 2 requires module CP-5")
    arm_name = "default" if arm is None else _valid_identifier(arm, "arm")
    _validate_flags(row)
    return stage, module, arm_name


def _group_attempts(
    records: Iterable[Record],
) -> dict[str, dict[tuple[int, str], list[Record]]]:
    arms: dict[str, dict[tuple[int, str], list[Record]]] = {}
    digests: set[str | None] = set()
    for row in records:
        stage, module, arm = _attempt_key(row)
        digest = row.get("frozen_sha256")
        digests.add(None if digest is None else _valid_identifier(digest, "frozen_sha256"))
        if len(digests) > 1:
            raise ValueError("mixed frozen_sha256 identities in scoring input")
        attempts = arms.setdefault(arm, {}).setdefault((stage, module), [])
        if attempts and (attempts[-1].get("retry") is True or row.get("retry") is not True):
            raise ValueError("attempts from more than one run for one module")
        attempts.append(row)
    return arms or {"default": {}}


def _verified_route(requested: object, observed: object) -> bool:
    if not isinstance(requested, Mapping) or not isinstance(observed, Mapping):
        return False
    for key in ("model", "effort", "tier"):
        value = requested.get(key)
        actual = observed.get(key)
        if (
            not isinstance(value, str)
            or not value.strip()
            or not isinstance(actual, str)
            or not actual.strip()
            or actual != value
        ):
            return False
    return True


def _exclusions(attempts: list[Record]) -> list[str]:
    if not attempts:
        return ["error"]
    row = attempts[-1]
    truncated = row.get("truncated_unresolved") is True or (
        row.get("error") is None and int(row.get("truncated_outputs") or 0) > 0
    )
    code = row.get("exit")
    checks = {
        "truncated_unresolved": truncated,
        "compacted": row.get("compacted") is not False,
        "unverifiable_route": not _verified_route(row.get("requested"), row.get("observed")),
        "error": row.get("error") is not None or isinstance(code, bool) or code != 0,
    }
    return [reason for reason in _REASONS if checks[reason]]


def _module_result(attempts: list[Record]) -> dict[str, Any]:
    reasons = _exclusions(attempts)
    retry = bool(attempts) and attempts[-1].get("retry") is True
    return {
        "attempts": len(attempts),
        "eligible": not reasons,
        "exclusion_reasons": reasons,
        "terminal_retry": retry,
        "retry_clean": retry and not reasons,
        "retry_truncated": retry and "truncated_unresolved" in reasons,
    }


def _stage1_summary(modules: dict[str, dict[str, Any]]) -> dict[str, Any]:
    eligible = sorted(name for name, result in modules.items() if result["eligible"])
    excluded = {
        name: modules[name]["exclusion_reasons"]
        for name in sorted(modules)
        if not modules[name]["eligible"]
    }
    missing = sorted(name for name, result in modules.items() if not result["attempts"])
    return {
        "total_modules": len(modules),
        "observed_count": len(modules) - len(missing),
        "missing_modules": missing,
        "eligible_count": len(eligible),
        "eligible_modules": eligible,
        "excluded_count": len(excluded),
        "excluded_modules": excluded,
        "exclusion_breakdown": {
            reason: sum(reason in reasons for reasons in excluded.values()) for reason in _REASONS
        },
        "retry_clean_count": sum(result["retry_clean"] for result in modules.values()),
        "retry_truncated_count": sum(result["retry_truncated"] for result in modules.values()),
    }


def _stage2_result(
    attempts: list[Record], stage1: dict[str, Any], independent_attribution: bool
) -> dict[str, Any]:
    result = _module_result(attempts)
    upstream = list(stage1["excluded_modules"])
    status = "eligible"
    if not result["eligible"]:
        status = "excluded"
    elif (
        stage1["observed_count"] == 0
        or stage1["missing_modules"]
        or any("error" in reasons for reasons in stage1["excluded_modules"].values())
        or (upstream and not independent_attribution)
    ):
        status = "ungraded"
    return {
        "module": "CP-5",
        "present": bool(attempts),
        "attempts": result["attempts"],
        "terminal_retry": result["terminal_retry"],
        "direct_eligible": result["eligible"],
        "exclusion_reasons": result["exclusion_reasons"],
        "excluded_upstream_modules": upstream,
        "mixed_eligibility": bool(upstream),
        "independent_attribution": independent_attribution,
        "aggregate_status": status,
        "eligible_for_aggregate": status == "eligible",
    }


def _stage2_summary(
    arms: dict[str, dict[str, Any]], upstream: list[str], independent_attribution: bool
) -> dict[str, Any]:
    aggregates = {name: arm["stage2"] for name, arm in arms.items()}
    statuses = {name: result["aggregate_status"] for name, result in aggregates.items()}
    outcomes = list(statuses.values())
    status = outcomes[0] if len(set(outcomes)) == 1 else "ungraded"
    return {
        "aggregate_status": status,
        "eligible_for_aggregate": status == "eligible",
        "per_arm_status": statuses,
        "total_aggregates": len(arms),
        "eligible_count": outcomes.count("eligible"),
        "excluded_count": outcomes.count("excluded"),
        "ungraded_count": outcomes.count("ungraded"),
        "present": all(result["present"] for result in aggregates.values()),
        "direct_eligible": all(result["direct_eligible"] for result in aggregates.values()),
        "exclusion_reasons": [
            reason
            for reason in _REASONS
            if any(reason in result["exclusion_reasons"] for result in aggregates.values())
        ],
        "excluded_upstream_modules": upstream,
        "mixed_eligibility": bool(upstream),
        "independent_attribution": independent_attribution,
    }


def _report(stage1: dict[str, Any], stage2: dict[str, Any], **details: Any) -> dict[str, Any]:
    counts = {
        key: value
        for key, value in stage1.items()
        if key not in ("eligible_modules", "excluded_modules", "modules")
    }
    return {
        **counts,
        **details,
        "stage1": stage1,
        "stage2": stage2,
        "admissible_sample": (
            stage1["total_modules"] > 0
            and stage1["excluded_count"] == 0
            and stage2["eligible_for_aggregate"]
        ),
    }


def _expected_modules(modules: Sequence[str] | None) -> tuple[str, ...]:
    if modules is None:
        return ()
    match modules:
        case str() | bytes():
            raise ValueError("expected a sequence of module IDs")
    return tuple(_valid_identifier(module, "module") for module in modules)


def score_eligibility(
    source: Path | str | Sequence[Mapping[str, Any]],
    *,
    expected_stage1_modules: Sequence[str] | None = None,
    independent_attribution: bool = False,
) -> dict[str, Any]:
    """Score terminal attempts per arm, disclosing excluded inputs to CP-5."""
    explicit = _expected_modules(expected_stage1_modules)
    if isinstance(source, (str, Path)):
        record_path, output_dir = _resolve_record_source(source)
        discovered = _discover_stage1_modules(output_dir)
        stream: Iterable[Record] = _read_records(record_path)
    else:
        discovered = ()
        stream = source
    expected = tuple(dict.fromkeys((*explicit, *discovered)))
    grouped = _group_attempts(stream)
    arms: dict[str, dict[str, Any]] = {}
    combined: dict[str, dict[str, Any]] = {}
    for name, attempts in grouped.items():
        for module in expected:
            attempts.setdefault((1, module), [])
        modules = {
            module: _module_result(rows) for (stage, module), rows in attempts.items() if stage == 1
        }
        summary = _stage1_summary(modules)
        aggregate = _stage2_result(
            attempts.get((2, "CP-5"), []),
            summary,
            independent_attribution,
        )
        arms[name] = _report({**summary, "modules": modules}, aggregate)
        prefix = f"{name}/" if len(grouped) > 1 else ""
        combined.update({prefix + module: result for module, result in modules.items()})

    stage1 = _stage1_summary(combined)
    stage2 = _stage2_summary(arms, list(stage1["excluded_modules"]), independent_attribution)
    report = _report(stage1, stage2, arms=arms)
    report["admissible_sample"] = all(arm["admissible_sample"] for arm in arms.values())
    return report


class _RetestParser(argparse.ArgumentParser):
    def parse_args(self, args: Iterable[str] | None = None, namespace: Any = None) -> Any:
        parsed = super().parse_args(args, namespace)
        execution = (
            parsed.frozen,
            parsed.out,
            parsed.stage1_model,
            parsed.stage1_effort,
            parsed.stage1_tier,
            parsed.stage2_model,
            parsed.stage2_effort,
            parsed.stage2_tier,
        )
        if parsed.score_eligibility is not None:
            if parsed.call_timeout is not None or any(value is not None for value in execution):
                self.error("--score-eligibility cannot be combined with retest flags")
        elif (
            parsed.independent_attribution
            or parsed.expected_stage1_modules is not None
            or any(value is None for value in execution)
        ):
            self.error("retest requires --frozen, --out and both stage routes")
        elif parsed.call_timeout is None:
            parsed.call_timeout = 2700
        return parsed


def _parser() -> argparse.ArgumentParser:
    parser = _RetestParser(description=__doc__)
    parser.add_argument("--score-eligibility", type=str, metavar="PATH")
    parser.add_argument("--independent-attribution", action="store_true")
    parser.add_argument("--expected-stage1-modules", action="extend", nargs="+", metavar="MODULE")
    parser.add_argument("--frozen", type=Path)
    parser.add_argument("--out", type=Path)
    for stage in ("stage1", "stage2"):
        parser.add_argument(f"--{stage}-model")
        parser.add_argument(f"--{stage}-effort", choices=EFFORTS)
        parser.add_argument(f"--{stage}-tier", choices=TIERS)
    parser.add_argument("--call-timeout", type=float)
    return parser


def main(argv: Sequence[str]) -> int:
    args = _parser().parse_args(list(argv))
    try:
        if args.score_eligibility is not None:
            report = score_eligibility(
                args.score_eligibility,
                expected_stage1_modules=args.expected_stage1_modules,
                independent_attribution=args.independent_attribution,
            )
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0
        return retest(args)
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    except (ValueError, TypeError, OSError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
