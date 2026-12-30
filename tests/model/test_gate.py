"""R2 live-pause gate: a tripwire on a user-lifted ruling file. No network, no real env."""

import hashlib
import os
import re
import shutil
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import NoReturn, cast

import pytest

from deploy_workflow.model import adapter as adapter_module
from deploy_workflow.model.adapter import (
    LiveAdapter,
    LivePauseInForce,
    RecordedAdapter,
    check_live_gate,
    check_ruling,
    live_adapter,
)
from deploy_workflow.model.redact import Redactor
from deploy_workflow.model.transport import Request, Response
from deploy_workflow.model.turn import (
    CONFIG_MODELS,
    CONFIG_PROVIDERS,
    Message,
    ModelSpec,
    Provider,
    TurnRequest,
)

REPO = Path(__file__).resolve().parents[2]
GOOD = (
    "# Ruling\nlifts: live-provider-pause\nby: user\ndate: 2026-11-01\n"
    "configs: sol-medium deepseek-max\n"
)


def spec_for(config_id: str) -> ModelSpec:
    model = CONFIG_MODELS[config_id]
    provider = cast(Provider, CONFIG_PROVIDERS[config_id])
    return ModelSpec(config_id, provider, model, config_id.rsplit("-", 1)[1])


def sol_high() -> ModelSpec:
    return ModelSpec("sol-high", "openai", "gpt-6.1-sol", "high")


def ruling(tmp_path: Path, text: str = GOOD) -> tuple[Path, Path]:
    root = tmp_path / "rulings"
    root.mkdir(exist_ok=True)
    path = root / "lift.md"
    path.write_text(text, encoding="utf-8")
    return root, path


def test_gate_passes_for_listed_config(tmp_path: Path) -> None:
    root, path = ruling(tmp_path)
    result = check_live_gate(spec_for("sol-medium"), path, rulings_root=root)
    assert result.path == path.resolve()
    assert len(result.sha256) == 64
    assert str(result.date) == "2026-11-01"


@pytest.mark.parametrize(
    "text",
    [
        GOOD.replace("by: user\n", ""),
        GOOD.replace("by: user", "by: codex"),
        GOOD.replace("2026-11-01", "2026-13-40"),
        GOOD.replace("2026-11-01", "20261101"),
        GOOD.replace("date: 2026-11-01\n", ""),
        GOOD.replace("lifts: live-provider-pause\n", ""),
        GOOD.replace("configs: sol-medium deepseek-max", "configs: sol-medium-2"),
        GOOD.replace("by: user\n", "by: user\nby: codex\n"),
        "",
    ],
)
def test_gate_refuses_bad_ruling(tmp_path: Path, text: str) -> None:
    root, path = ruling(tmp_path, text)
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), path, rulings_root=root)


def test_gate_refuses_unlisted_config(tmp_path: Path) -> None:
    root, path = ruling(tmp_path)
    with pytest.raises(LivePauseInForce):
        check_live_gate(sol_high(), path, rulings_root=root)


def test_gate_accepts_comma_separated_configs(tmp_path: Path) -> None:
    root, path = ruling(tmp_path, GOOD.replace("sol-medium deepseek-max", "sol-high,sol-medium"))
    check_live_gate(spec_for("sol-medium"), path, rulings_root=root)


def test_gate_refuses_file_outside_root(tmp_path: Path) -> None:
    root, _ = ruling(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text(GOOD, encoding="utf-8")
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), outside, rulings_root=root)


def test_gate_refuses_dotdot_out_of_root(tmp_path: Path) -> None:
    root, _ = ruling(tmp_path)
    (tmp_path / "outside.md").write_text(GOOD, encoding="utf-8")
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), root / ".." / "outside.md", rulings_root=root)


def test_gate_refuses_symlink_out_of_root(tmp_path: Path) -> None:
    root, _ = ruling(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text(GOOD, encoding="utf-8")
    link = root / "link.md"
    link.symlink_to(outside)
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), link, rulings_root=root)


def test_gate_refuses_missing_file(tmp_path: Path) -> None:
    root, _ = ruling(tmp_path)
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), root / "nope.md", rulings_root=root)


def test_gate_refuses_a_directory(tmp_path: Path) -> None:
    root, _ = ruling(tmp_path)
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), root, rulings_root=root)


# The answer key, read by hand from each ruling's header: every real ruling that lifts the pause,
# and exactly the configs (model configs and grants) it lifts. A new, widened, narrowed or missing
# lifting ruling fails the tests below until someone updates this on purpose.
_SOL_MEDIUM = frozenset({"sol-medium"})
_SOL_MEDIUM_SEARCH = frozenset({"sol-medium", "web-search"})
_COPILOT_SOL_MEDIUM = frozenset({"copilot-sol-medium"})
_OPUS_MEDIUM = frozenset({"opus-medium"})
_OPUS_HIGH = frozenset({"opus-high"})
_RUN_START = frozenset(
    {
        "copilot-sol-medium",
        "copilot-sol-high",
        "copilot-opus-medium",
        "copilot-opus-high",
        "copilot-luna-xhigh",
    }
)
_IQ_MODELS = frozenset(
    {
        "copilot-luna-xhigh",
        "copilot-sol-medium",
        "copilot-sol-high",
        "copilot-opus-medium",
        "copilot-opus-high",
    }
)
SCOPED = {"2026-12-18-iq-live-provider-pause.md": "iq"}
LIFTING = {
    "2026-11-04-live-module-tests.md": _SOL_MEDIUM,
    "2026-11-05-cp2-reader-test.md": _SOL_MEDIUM,
    "2026-11-05-launcher-live-retry.md": _SOL_MEDIUM,
    "2026-11-05-launcher-live-test.md": _SOL_MEDIUM,
    "2026-11-05-live-loop-tests.md": _SOL_MEDIUM,
    "2026-11-05-remaining-modules.md": _SOL_MEDIUM,
    "2026-11-06-reader-cp8-comparison.md": _SOL_MEDIUM,
    "2026-11-09-copilot-small-test.md": _COPILOT_SOL_MEDIUM,
    "2026-11-09-inbox-automation.md": _SOL_MEDIUM,
    "2026-11-09-tdg-all-modules.md": _SOL_MEDIUM,
    "2026-11-09-tdg-sol-high-test.md": frozenset({"sol-high"}),
    "2026-11-10-all-modules-live-test.md": _SOL_MEDIUM,
    "2026-11-10-cpdr-web-search-test.md": _SOL_MEDIUM_SEARCH,
    "2026-11-10-short-live-test.md": _SOL_MEDIUM,
    "2026-11-11-cpdr-web-search-live-test.md": _SOL_MEDIUM_SEARCH,
    "2026-11-11-reader-format-live-test.md": _SOL_MEDIUM,
    "2026-11-11-run-start-submit.md": _RUN_START,
    "2026-11-12-credit-snapshot-claude-rerun.md": _OPUS_MEDIUM,
    "2026-11-12-module-changes-proof-runs-claude.md": _OPUS_MEDIUM,
    "2026-11-12-module-changes-proof-runs.md": _SOL_MEDIUM_SEARCH,
    "2026-11-12-tdg-mixed-effort-to-cp2.md": _SOL_MEDIUM,
    "2026-11-13-tdg-full-copilot-sol-high.md": _COPILOT_SOL_MEDIUM,
    "2026-11-13-tdg-full-copilot-sol-rerun.md": _COPILOT_SOL_MEDIUM,
    "2026-11-15-module-validation-live-test.md": _COPILOT_SOL_MEDIUM,
    "2026-11-16-tdg-subset-copilot-sol.md": _COPILOT_SOL_MEDIUM,
    "2026-11-25-instruction-length-trial-cp4.md": _OPUS_HIGH,
    "2026-11-25-instruction-length-trial-pilot.md": _OPUS_HIGH,
    "2026-11-25-signal-ai-pass.md": frozenset({"copilot-luna-xhigh"}),
    "2026-11-25-tdg-all-modules-copilot-sol.md": _COPILOT_SOL_MEDIUM | {"test-assume-distress"},
    "2026-12-18-iq-live-provider-pause.md": _IQ_MODELS,
    "2026-12-25-signal-ai-pass.md": frozenset({"copilot-luna-xhigh"}),
}
RULINGS = REPO / "docs" / "rulings"


def _probe_ruling(path: Path, root: Path, configs: list[str], scope: str | None) -> frozenset[str]:
    passed = set[str]()
    for config_id in configs:
        try:
            if config_id in CONFIG_MODELS:
                result = check_live_gate(spec_for(config_id), path, rulings_root=root, scope=scope)
            else:
                result = check_ruling(config_id, path, rulings_root=root, scope=scope)
        except LivePauseInForce:  # a refusal: the config stays out of this file's set
            continue
        assert result.path == path.resolve()
        assert str(result.date) == path.name[:10], f"{path.name}: dated {result.date}"
        passed.add(config_id)
    return frozenset(passed)


def assert_rulings_match_pins(root: Path) -> None:
    """Ask the gate about every file under ``root``: each model config, each pinned grant and each
    token on the file's own ``configs:`` lines across ``None``, pinned and declared scopes. What it
    lets through must match ``LIFTING`` and ``SCOPED``."""
    files = sorted(p for p in root.rglob("*") if p.is_file())
    assert files, "the rulings folder must exist and hold files"
    pinned = set[str]().union(*LIFTING.values())
    lifted: dict[str, frozenset[str]] = {}
    discovered_scoped: dict[str, str] = {}
    for path in files:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        lines = re.findall(r"^[ \t]*configs:[ \t]*(.*?)[ \t]*$", text, re.MULTILINE)
        tokens = [t for line in lines for t in re.split(r"[\s,]+", line) if t]
        declared_scopes = [
            s.rstrip("\r")
            for s in re.findall(r"^[ \t]*scope:[ \t]*(.*?)[ \t]*$", text, re.MULTILINE)
        ]
        configs = sorted({*CONFIG_MODELS, *pinned, *tokens})
        unscoped = _probe_ruling(path, root, configs, None)
        if unscoped:
            assert rel not in SCOPED, f"{path.name}: scoped ruling passed with scope=None"
            passed = unscoped
        else:
            candidate_scopes = sorted({*SCOPED.values(), *(s for s in declared_scopes if s)})
            hits = [
                (scope, got)
                for scope in candidate_scopes
                if (got := _probe_ruling(path, root, configs, scope))
            ]
            if hits:
                assert len(hits) == 1, f"{path.name}: passed under multiple scopes"
                found_scope, passed = hits[0]
                discovered_scoped[rel] = found_scope
            else:
                passed = frozenset()
        if passed:
            assert len(tokens) == len(set(tokens)), f"{path.name}: a config is listed twice"
            lifted[rel] = passed
    assert lifted == LIFTING
    assert discovered_scoped == SCOPED


def test_only_the_pinned_rulings_lift_the_pause() -> None:
    assert adapter_module.LIVE_RULINGS_ROOT == RULINGS  # the folder live calls are gated on
    assert_rulings_match_pins(RULINGS)


def _lifting_ruling(path: Path, configs: str, *, scope: str | None = None) -> None:
    path.parent.mkdir(exist_ok=True)
    scope_line = "" if scope is None else f"scope: {scope}\n"
    path.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: {path.name[:10]}\n"
        f"configs: {configs}\n{scope_line}",
        encoding="utf-8",
    )


def _widen(path: Path, extra: str) -> None:
    text = path.read_text(encoding="utf-8")
    widened = text.replace("configs: sol-medium\n", f"configs: sol-medium {extra}\n")
    assert widened != text
    path.write_text(widened, encoding="utf-8")


def _edit_scope(path: Path, repl: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated = re.sub(r"^[ \t]*scope:.*\n", repl, text, flags=re.MULTILINE)
    assert updated != text
    path.write_text(updated, encoding="utf-8")


_PINNED = "2026-11-04-live-module-tests.md"
_UNPINNED = "2026-11-13-negative-cash-not-calculable.md"
_SCOPED_RULING = "2026-12-18-iq-live-provider-pause.md"


@pytest.mark.parametrize(
    "change",
    [
        lambda root: _lifting_ruling(root / "2026-12-31-new.md", "sol-medium"),
        lambda root: _lifting_ruling(root / "2026-12-31-iq.md", "copilot-luna-xhigh", scope="iq"),
        lambda root: _lifting_ruling(root / "2026-12-31-other.md", "sol-medium", scope="other"),
        lambda root: _lifting_ruling(root / "sub" / "2026-12-31-new.txt", "a-new-grant"),
        lambda root: _lifting_ruling(root / _UNPINNED, "deepseek-max"),
        lambda root: _widen(root / _PINNED, "opus-high"),
        lambda root: _widen(root / _PINNED, "a-new-grant"),
        lambda root: _lifting_ruling(root / _PINNED, "opus-medium"),
        lambda root: (root / _PINNED).unlink(),
        lambda root: _edit_scope(root / _SCOPED_RULING, ""),
        lambda root: _edit_scope(root / _SCOPED_RULING, "scope: run\n"),
    ],
    ids=[
        "new-ruling",
        "new-scoped-iq-ruling",
        "new-scoped-other-ruling",
        "new-nested-ruling-unknown-grant",
        "unpinned-ruling-starts-lifting",
        "widened",
        "widened-unknown-grant",
        "changed",
        "pinned-missing",
        "scoped-dropped",
        "scoped-changed",
    ],
)
def test_the_pin_check_fails_when_the_rulings_move(
    tmp_path: Path, change: Callable[[Path], object]
) -> None:
    root = tmp_path / "rulings"
    shutil.copytree(RULINGS, root)
    assert_rulings_match_pins(root)  # the unchanged copy passes, so the change is what fails
    change(root)
    with pytest.raises(AssertionError):
        assert_rulings_match_pins(root)


# ------------------------------------------------------------------ F11 trap


class TrapMapping(Mapping[str, str]):
    """Any read raises; touches are also recorded."""

    def __init__(self) -> None:
        self.touched: list[str] = []

    def _trip(self, what: str) -> NoReturn:
        self.touched.append(what)
        raise AssertionError(f"environment touched: {what}")

    def __getitem__(self, key: str) -> str:
        self._trip("__getitem__")

    def __iter__(self) -> Iterator[str]:
        self._trip("__iter__")

    def __len__(self) -> int:
        self.touched.append("__len__")
        raise AssertionError("environment touched: __len__")

    def __contains__(self, key: object) -> bool:
        self._trip("__contains__")

    def get(self, key: str, default: object = None) -> NoReturn:
        self._trip("get")


class Spy:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, environ: Mapping[str, str]) -> Redactor:
        self.calls += 1
        return Redactor()


def test_bad_ruling_touches_no_environment_and_builds_no_redactor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, path = ruling(tmp_path, GOOD.replace("by: user", "by: codex"))
    trap, os_trap, spy = TrapMapping(), TrapMapping(), Spy()
    monkeypatch.setattr(Redactor, "from_environ", spy)
    monkeypatch.setattr(adapter_module, "LIVE_RULINGS_ROOT", root)
    with monkeypatch.context() as scoped:  # pytest itself reads os.environ outside the test body
        scoped.setattr(os, "environ", os_trap)
        for env in (trap, None):
            with pytest.raises(LivePauseInForce):
                live_adapter(spec_for("sol-medium"), path, environ=env)
    assert trap.touched == [] and os_trap.touched == [] and spy.calls == 0


def fake_ok(request: Request) -> Response:
    body = (
        b'{"id":"r1","model":"gpt-6.1-sol","status":"completed","output":[{"type":"message",'
        b'"content":[{"type":"output_text","text":"hi"}]}],'
        b'"usage":{"input_tokens":5,"output_tokens":3}}'
    )
    return Response(200, body, {})


def turn_request() -> TurnRequest:
    return TurnRequest((Message("user", "hi"),), (), 100, "medium")


def test_good_ruling_construction_touches_nothing_and_complete_reads_the_three_key_variables_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, path = ruling(tmp_path)
    monkeypatch.setattr(adapter_module, "LIVE_RULINGS_ROOT", root)
    reads: list[str] = []

    class Counting(Mapping[str, str]):
        def __getitem__(self, key: str) -> str:
            reads.append(key)
            return f"sk-test-fake-{key.lower()}-0123456789"

        def __iter__(self) -> Iterator[str]:
            raise AssertionError("iterated")

        def __len__(self) -> int:
            raise AssertionError("sized")

        def __contains__(self, key: object) -> bool:
            raise AssertionError("contains")

    os_trap = TrapMapping()
    with monkeypatch.context() as scoped:
        scoped.setattr(os, "environ", os_trap)
        adapter = live_adapter(spec_for("sol-medium"), path, transport=fake_ok, environ=Counting())
        gate_sha = adapter.gate.sha256
        reads_before_complete = list(reads)
        reply = adapter.complete(
            turn_request(), invocation_digest="d" * 64, call_index=0, reservation_id="r"
        )
        reads_after_first = list(reads)
        adapter.complete(
            turn_request(), invocation_digest="d" * 64, call_index=1, reservation_id="r"
        )
        reads_after_second = list(reads)
    assert isinstance(adapter, LiveAdapter) and adapter.ruling == path
    assert gate_sha and reads_before_complete == []
    assert reply.kind == "ok"
    assert set(reads_after_first) == {
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "COPILOT_GITHUB_TOKEN",
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "CREDIT_OS_SEARCH_API_KEY",
        "TAVILY_API_KEY",
    }
    assert reads_after_second == reads_after_first  # a second complete reads no variable
    assert os_trap.touched == []


def test_classes_are_distinct_and_exported() -> None:
    assert not issubclass(LiveAdapter, RecordedAdapter)
    assert not issubclass(RecordedAdapter, LiveAdapter)


# ------------------------------------------------------------------ fix round 1


def test_gate_sha_is_of_the_file_bytes(tmp_path: Path) -> None:
    root, path = ruling(tmp_path)
    result = check_live_gate(spec_for("sol-medium"), path, rulings_root=root)
    assert result.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "old,new",
    [
        ("by: user", "by: username"),
        ("lifts: live-provider-pause", "lifts: live-provider-pause-x"),
        ("2026-11-01", "2026-1-1"),
    ],
)
def test_gate_is_exact_about_values(tmp_path: Path, old: str, new: str) -> None:
    root, path = ruling(tmp_path, GOOD.replace(old, new))
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), path, rulings_root=root)


def test_gate_refuses_a_swap_to_a_symlink_after_resolve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, path = ruling(tmp_path, GOOD.replace("by: user", "by: codex"))
    outside = tmp_path / "outside.md"
    outside.write_text(GOOD, encoding="utf-8")
    real_open = os.open
    swapped: list[bool] = []

    def racing_open(target: str | Path, flags: int, mode: int = 0o777) -> int:
        if Path(target) == path.resolve() and not swapped:
            path.unlink()
            path.symlink_to(outside)
            swapped.append(True)
        return real_open(target, flags, mode)

    monkeypatch.setattr(os, "open", racing_open)
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), path, rulings_root=root)


def test_iq_ruling_refuses_non_iq_and_unscoped_callers() -> None:
    iq_ruling = RULINGS / "2026-12-18-iq-live-provider-pause.md"
    for config_id in sorted(_IQ_MODELS):
        with pytest.raises(LivePauseInForce):
            check_ruling(config_id, iq_ruling)
        with pytest.raises(LivePauseInForce):
            check_ruling(config_id, iq_ruling, scope="run")
        with pytest.raises(LivePauseInForce):
            check_live_gate(spec_for(config_id), iq_ruling)
        with pytest.raises(LivePauseInForce):
            check_live_gate(spec_for(config_id), iq_ruling, scope="run")
        assert check_ruling(config_id, iq_ruling, scope="iq").path == iq_ruling.resolve()
        gate = check_live_gate(spec_for(config_id), iq_ruling, scope="iq")
        assert gate.path == iq_ruling.resolve()


@pytest.mark.parametrize(
    "extra",
    [
        "scope:\n",
        "scope:   \n",
        "scope: iq\nscope: iq\n",
        "scope: iq\nscope: run\n",
        "scope: run\n",
    ],
)
def test_gate_refuses_invalid_or_mismatched_scope_headers(tmp_path: Path, extra: str) -> None:
    root, path = ruling(tmp_path, GOOD + extra)
    with pytest.raises(LivePauseInForce):
        check_live_gate(spec_for("sol-medium"), path, rulings_root=root, scope="iq")


def test_unscoped_ruling_passes_for_any_scope_and_ignores_prose_scope(tmp_path: Path) -> None:
    root, path = ruling(tmp_path, GOOD + "\nScope: prose description only.\n")
    for caller_scope in (None, "iq", "run"):
        result = check_live_gate(
            spec_for("sol-medium"), path, rulings_root=root, scope=caller_scope
        )
        assert result.path == path.resolve()
