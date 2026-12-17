"""Offline regression for cap approval after a manifest's pathway changes."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest
import test_custom_cap_binding_answer_key as key

from deploy_workflow.owners import cpos, cpos_launch

blocked_provider = key.blocked_provider
custom_launch = key.custom_launch


def test_approved_cap_is_enforced_after_manifest_pathway_changes(
    tmp_path: Path, custom_launch: tuple[Path, Path, Path], blocked_provider: Mock
) -> None:
    context, sources, ruling = custom_launch
    prepared = cpos_launch.prepare(
        context,
        sources,
        tmp_path / "out",
        config=key.CONFIG,
        cap="8",
        modules=key.MODULES,
        prior="none",
    )
    assert prepared.plan.provider_cap_usd == key.APPROVED_CAP
    manifest = json.loads(prepared.manifest.read_bytes())
    assert manifest["run"]["pathway"] == "custom"
    assert Decimal(manifest["provider_cap_usd"]) == key.APPROVED_CAP
    manifest["run"]["pathway"] = "deep_credit_assessment"
    manifest["provider_cap_usd"] = "50"
    prepared.manifest.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(cpos.ApprovedCapRefused, match=key.CAP_REFUSAL):
        cpos.run_live_handoffs(
            prepared.manifest,
            prepared.directory,
            ruling=ruling,
            check=cpos_launch.checker(prepared.layout),
            config=key.CONFIG,
            environ={},
            approved_cap_usd=prepared.plan.provider_cap_usd,
        )
    blocked_provider.assert_not_called()
