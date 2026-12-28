"""Offline answer key for the gap between Custom preparation and paid execution."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from test_cpos_launch import COPILOT_RULING, context_file, issuer_folder

from deploy_workflow.model import adapter, handoff
from deploy_workflow.owners import cpos, cpos_launch
from tools import ocr_benchmark

APPROVED_CAP = Decimal(8)
CONFIG = "copilot-sol-medium"
MODULES = ("CP-1",)
CAP_REFUSAL = re.compile(r"(?<![a-z])(?:cap|budget|approv\w*|authority)(?![a-z])", re.IGNORECASE)


class ProviderBoundaryReached(Exception):
    """The unchanged-cap control reached the adapter factory without using a provider."""


@pytest.fixture
def blocked_provider(monkeypatch: pytest.MonkeyPatch) -> Iterator[Mock]:
    factory = Mock(side_effect=ProviderBoundaryReached)
    executor = Mock(side_effect=AssertionError("paid executor construction reached"))
    monkeypatch.setattr(cpos, "live_adapter_for", factory)
    monkeypatch.setattr(handoff.HandoffExecutor, "__init__", executor)
    yield factory
    executor.assert_not_called()


@pytest.fixture
def custom_launch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    ruling = tmp_path / "copilot.md"
    ruling.write_text(COPILOT_RULING, encoding="utf-8")
    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", tmp_path)
    monkeypatch.delenv("DEPLOY_WORKFLOW_PID_FILE", raising=False)
    monkeypatch.delenv("CREDIT_OS_PARALLEL_MODULES", raising=False)
    monkeypatch.delenv("COPILOT_GITHUB_TOKEN", raising=False)
    # The CLI preflight checks the runtime path for existence. The adapter factory is guarded.
    monkeypatch.setenv("COPILOT_USE_GH_LOGIN", "1")
    monkeypatch.setenv("COPILOT_CLI_PATH", sys.executable)
    return context_file(tmp_path, "custom"), issuer_folder(tmp_path), ruling


@pytest.fixture
def manifest_cap(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str | None:
    changed_cap: str | None = request.param
    prepare = cpos_launch.prepare

    def prepare_then_change(
        context: Path, sources: Path, out: Path | None, **kwargs: Any
    ) -> cpos_launch.Prepared:
        prepared = prepare(context, sources, out, **kwargs)
        assert prepared.plan.provider_cap_usd == APPROVED_CAP
        assert prepared.plan.run.pathway == "custom"
        manifest = json.loads(prepared.manifest.read_bytes())
        assert Decimal(manifest["provider_cap_usd"]) == APPROVED_CAP
        if changed_cap is not None:
            # Model a change after genuine preparation, leaving its in-memory approval intact.
            manifest["provider_cap_usd"] = changed_cap
            prepared.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        return prepared

    monkeypatch.setattr(cpos_launch, "prepare", prepare_then_change)
    return changed_cap


@pytest.mark.parametrize(
    "manifest_cap", [None, "9", "7.99"], indirect=True, ids=["approved", "higher", "lower"]
)
def test_main_binds_fresh_custom_execution_to_the_approved_cap(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    custom_launch: tuple[Path, Path, Path],
    blocked_provider: Mock,
    manifest_cap: str | None,
) -> None:
    context, sources, ruling = custom_launch
    argv = [
        *("--context", str(context)),
        *("--sources", str(sources)),
        *("--out", str(tmp_path / "out")),
        *("--config", CONFIG),
        *("--cap", "8"),
        *("--modules", *MODULES),
        *("--prior", "none"),
        "--live",
        *("--ruling", str(ruling)),
        "--no-library",
    ]
    if manifest_cap is None:
        with pytest.raises(ProviderBoundaryReached):
            cpos_launch.main(argv)
        blocked_provider.assert_called_once()
    else:
        assert cpos_launch.main(argv) == 1
        blocked_provider.assert_not_called()
        first_line = capsys.readouterr().err.partition("\n")[0]
        assert first_line.startswith("Stopped:")
        assert CAP_REFUSAL.search(first_line)


@pytest.mark.parametrize(
    "manifest_cap", [None, "9", "7.99"], indirect=True, ids=["approved", "higher", "lower"]
)
def test_ocr_benchmark_binds_fresh_custom_execution_to_the_approved_cap(
    tmp_path: Path,
    custom_launch: tuple[Path, Path, Path],
    blocked_provider: Mock,
    manifest_cap: str | None,
) -> None:
    context, sources, ruling = custom_launch
    opts = ocr_benchmark.LiveOptions(
        context, sources, CONFIG, ruling, tmp_path / "benchmark", cap=APPROVED_CAP, modules=MODULES
    )
    if manifest_cap is None:
        with pytest.raises(ProviderBoundaryReached):
            ocr_benchmark.run_live_benchmark(opts)
        blocked_provider.assert_called_once()
    else:
        with pytest.raises((ValueError, RuntimeError), match=CAP_REFUSAL):
            ocr_benchmark.run_live_benchmark(opts)
        blocked_provider.assert_not_called()


def test_direct_fresh_custom_cannot_use_its_manifest_as_approval(
    tmp_path: Path, custom_launch: tuple[Path, Path, Path], blocked_provider: Mock
) -> None:
    context, sources, ruling = custom_launch
    prepared = cpos_launch.prepare(
        context, sources, tmp_path / "out", config=CONFIG, cap="8", modules=MODULES, prior="none"
    )
    assert prepared.plan.provider_cap_usd == APPROVED_CAP

    with pytest.raises((ValueError, RuntimeError), match=CAP_REFUSAL):
        cpos.run_live_handoffs(
            prepared.manifest,
            prepared.directory,
            ruling=ruling,
            check=cpos_launch.checker(prepared.layout),
            config=CONFIG,
            environ={},
        )
    blocked_provider.assert_not_called()
