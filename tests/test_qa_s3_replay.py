"""Frozen S3 answer key for replay provenance and compaction delivery (D782, D783)."""

import hashlib
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import test_cpos_launch as launch_fixtures
from pydantic import ValidationError

from deploy_vii.contracts import Run
from deploy_workflow.handoff_delivery import HandoffInput, MarkdownLayout, MarkdownRoute
from deploy_workflow.owners.cpos import (
    HandoffPlan,
    RetainedHandoff,
    run_handoffs,
    run_live_handoffs,
)
from deploy_workflow.owners.cpos_launch import MAX_OUTPUT_TOKENS, checker, main

provider = launch_fixtures.provider
COMPACTED = launch_fixtures.COMPACTED
COMPACTING = launch_fixtures.COMPACTING
EXTRA_SOURCE = "TDG market quotes 2024-09-30.md"
CHANGED_SOURCE = "annual.txt"


def _pin(root: Path, path: Path) -> HandoffInput:
    return HandoffInput(
        path=path.relative_to(root).as_posix(), sha256=hashlib.sha256(path.read_bytes()).hexdigest()
    )


def _write_pin(root: Path, relative: str, content: str) -> HandoffInput:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return _pin(root, path)


def _with_origin(pin: RetainedHandoff, origin: HandoffInput) -> dict:
    return {**pin.model_dump(mode="json"), "origin_request": origin.model_dump(mode="json")}


def _manifest(root: Path, plan: HandoffPlan, retained: dict) -> Path:
    path = root / "replay.json"
    value = {**plan.model_dump(mode="json"), "retained_handoffs": retained}
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _assert_replay_refused(
    manifest: Path, out: Path, layout: MarkdownLayout, match: str | None = None
) -> None:
    def unexpected_call(task):
        pytest.fail(f"{task.module_id} reached execution before replay preflight refused the run")

    with pytest.raises(ValueError, match=match):
        run_handoffs(manifest, out, execute=unexpected_call, check=checker(layout))
    assert not (out / "identity.json").exists()
    assert not (out / "inputs").exists()


@pytest.mark.parametrize("with_origin", [False, True], ids=["legacy-pin", "origin-pinned"])
def test_ak11_refuses_a_retained_cp3_answer_listed_as_a_source(tmp_path, with_origin):
    filing = _write_pin(tmp_path, "filing.txt", "A synthetic filing.")
    answer = _write_pin(tmp_path, "retained/CP-3.md", "# Retained CP-3 answer")
    source_copy = _write_pin(tmp_path, "inputs/market.md", "# Retained CP-3 answer")
    sources = {"filing.txt": filing, "market.md": source_copy}
    upstream = dict.fromkeys(("CP-0", "CP-1", "CP-1A", "CP-2"), filing.sha256)
    pin = RetainedHandoff(
        **answer.model_dump(),
        source_hashes={name: source.sha256 for name, source in sources.items()},
        upstream=upstream,
    )
    layout = MarkdownLayout(
        blocks=("relative-value",),
        routes=(
            MarkdownRoute(
                module_id="CP-3", heading="Relative value", kind="prose", block_id="relative-value"
            ),
        ),
        scope="Synthetic replay fixture.",
    )
    plan = HandoffPlan(
        run=Run(
            run_id="s3-replay",
            issuer_id="fixture",
            issuer_name="Synthetic Issuer",
            as_of=date(2024, 9, 30),
            case_kind="synthetic",
            pathway="deep_credit_assessment",
            requested_modules=("CP-3",),
        ),
        sources=sources,
        instructions={
            module: _write_pin(tmp_path, f"instructions/{module}.md", f"# {module}")
            for module in (*upstream, "CP-3")
        },
        layout=layout,
        execution="retained-response-replay",
    )
    retained = pin.model_dump(mode="json")
    if with_origin:
        origin = _write_pin(
            tmp_path,
            "origin/requests/CP-3/attempt/1.request.json",
            json.dumps(
                {
                    "module_id": "CP-3",
                    "sources": {"filing.txt": filing.sha256},
                    "handoffs": upstream,
                }
            ),
        )
        retained = _with_origin(pin, origin)
    manifest = _manifest(tmp_path, plan, {"CP-3": retained})
    _assert_replay_refused(
        manifest, tmp_path / "out", layout, r"^cpos_retained_self_source: CP-3\b"
    )


@pytest.fixture
def six_source_run(tmp_path, provider):
    argv = launch_fixtures.compacting_run(tmp_path, provider)
    for number in range(1, 4):
        (tmp_path / "issuer" / f"supplement-{number}.txt").write_text(
            f"Synthetic filing supplement {number}.", encoding="utf-8"
        )
    assert main(argv) == 0
    root = tmp_path / "out"
    plan = HandoffPlan.model_validate_json((root / "workflow.json").read_bytes())
    pins = {}
    origins = {}
    for record in sorted((root / "requests").glob("*/*/1.request.json")):
        asked = json.loads(record.read_bytes())
        module = asked["module_id"]
        assert len(asked["sources"]) == 6
        assert asked["sources"] == {name: pin.sha256 for name, pin in plan.sources.items()}
        pins[module] = RetainedHandoff(
            **_pin(root, record.with_name("1.response.md")).model_dump(),
            source_hashes=asked["sources"],
            upstream=asked["handoffs"],
            review=_pin(root, record.with_name("1.review.json")),
            signal_authority=_pin(root, record.with_name("1.signal_authority.json")),
        )
        origins[module] = _pin(root, record)
    assert set(pins) == {"CP-0", "CP-1", "CP-4"}
    return root, plan, pins, origins


def _offline_replay(plan: HandoffPlan) -> HandoffPlan:
    return plan.model_copy(
        update={"execution": "retained-response-replay", "provider_cap_usd": Decimal(0)}
    )


@pytest.mark.parametrize(
    "name", [EXTRA_SOURCE, CHANGED_SOURCE], ids=["added-source", "changed-hash"]
)
def test_ak12_compares_current_sources_to_origin_request(tmp_path, six_source_run, name):
    root, plan, pins, origins = six_source_run
    current = {**plan.sources, name: _write_pin(root, f"current/{name}", "Different source bytes.")}
    plan = _offline_replay(plan).model_copy(update={"sources": current})
    # The caller declares exactly the current hashes. Only the origin file reveals the difference.
    pin = pins["CP-0"].model_copy(
        update={"source_hashes": {source: spec.sha256 for source, spec in current.items()}}
    )
    manifest = _manifest(root, plan, {"CP-0": _with_origin(pin, origins["CP-0"])})
    assert plan.layout is not None
    _assert_replay_refused(
        manifest,
        tmp_path / "again",
        plan.layout,
        rf"^cpos_retained_sources: CP-0\b.*{re.escape(name)}",
    )


def test_ak13_delivers_replay_of_identical_six_sources_without_provider_call(
    tmp_path, provider, six_source_run
):
    root, plan, pins, origins = six_source_run
    sent = list(provider.calls)
    provider.answer = lambda context: pytest.fail(f"replay sent {context['module_id']}")
    # The actual six match. Stale caller-typed hashes cannot veto that match.
    pins["CP-0"] = pins["CP-0"].model_copy(update={"source_hashes": {}})
    retained = {module: _with_origin(pin, origins[module]) for module, pin in pins.items()}
    manifest = _manifest(root, plan, retained)
    assert plan.layout is not None
    delivery = run_live_handoffs(
        manifest,
        tmp_path / "again",
        ruling=launch_fixtures.RULING,
        check=checker(plan.layout),
        max_turns=4,
        max_output_tokens=MAX_OUTPUT_TOKENS,
    )
    assert delivery.is_file()
    assert provider.calls == sent


def _legacy_pins(pins: dict[str, RetainedHandoff]) -> dict:
    return {module: pin.model_dump(mode="json") for module, pin in pins.items()}


def test_contract_c1_refuses_new_replay_without_a_pinned_origin(tmp_path, six_source_run):
    root, plan, pins, _ = six_source_run
    manifest = _manifest(root, _offline_replay(plan), _legacy_pins(pins))
    assert plan.layout is not None
    _assert_replay_refused(
        manifest, tmp_path / "again", plan.layout, r"^cpos_retained_origin: CP-0\b"
    )


def test_contract_c2_manifest_cannot_declare_origin_sources(six_source_run):
    root, plan, pins, _ = six_source_run
    retained = _legacy_pins(pins)
    retained["CP-0"]["origin_sources"] = pins["CP-0"].source_hashes
    manifest = _manifest(root, plan, retained)
    with pytest.raises(ValidationError, match=r"retained_handoffs\.CP-0\.origin_sources"):
        HandoffPlan.model_validate_json(manifest.read_bytes())


def test_contract_c3_refuses_origin_request_for_another_module(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    manifest = _manifest(
        root, _offline_replay(plan), {"CP-0": _with_origin(pins["CP-0"], origins["CP-1"])}
    )
    assert plan.layout is not None
    _assert_replay_refused(
        manifest, tmp_path / "again", plan.layout, r"^cpos_retained_origin: CP-0\b"
    )


def test_contract_c4_legacy_manifest_with_source_hashes_still_validates(six_source_run):
    root, plan, pins, _ = six_source_run
    manifest = _manifest(root, plan, _legacy_pins(pins))
    old = HandoffPlan.model_validate_json(manifest.read_bytes())
    assert old.retained_handoffs["CP-0"].source_hashes == pins["CP-0"].source_hashes


def test_contract_d782_refuses_origin_request_with_changed_bytes(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    retained = {module: _with_origin(pin, origins[module]) for module, pin in pins.items()}
    manifest = _manifest(root, _offline_replay(plan), retained)
    # The JSON still parses to the same inputs, but its bytes no longer match the pin.
    request = root / origins["CP-0"].path
    request.write_bytes(request.read_bytes() + b"\n")
    HandoffPlan.model_validate_json(manifest.read_bytes())
    assert plan.layout is not None
    _assert_replay_refused(manifest, tmp_path / "again", plan.layout)


def _delivery_manifest(out: Path) -> Path:
    (manifest,) = out.glob("delivery-*.json")
    return manifest


@pytest.mark.parametrize(
    ("events", "expected"),
    [((COMPACTING, COMPACTED), {"CP-4": 259070}), ((COMPACTING,), None), ((), None)],
    ids=["completed", "started-only", "no-compaction"],
)
def test_ak15_delivery_only_records_completed_compaction(tmp_path, provider, events, expected):
    assert main(launch_fixtures.compacting_run(tmp_path, provider, *events)) == 0
    accepted = launch_fixtures.accepted_events(tmp_path)
    delivery = json.loads(_delivery_manifest(tmp_path / "out").read_bytes())
    if expected is None:
        assert "written_after_compaction" not in accepted["CP-4"]
        assert "module_compaction" not in delivery
    else:
        assert accepted["CP-4"]["written_after_compaction"] is True
        assert delivery["module_compaction"] == expected


def test_ak15_delivery_records_null_tokens_for_unreadable_compaction_note(tmp_path, provider):
    argv = launch_fixtures.compacting_run(tmp_path, provider, COMPACTED)
    assert main(argv) == 0
    out = tmp_path / "out"
    (note,) = (out / "requests/CP-4").glob("*/*.compaction.json")
    note.write_text("{not json", encoding="utf-8")
    # Resume from accepted responses without the previous delivery manifest and completion.
    (completed,) = out.glob("completed-*.json")
    completed.unlink()
    _delivery_manifest(out).unlink()
    sent = list(provider.calls)
    assert main(argv) == 0
    assert provider.calls == sent
    assert launch_fixtures.accepted_events(tmp_path)["CP-4"]["written_after_compaction"] is True
    delivery = json.loads(_delivery_manifest(out).read_bytes())
    assert delivery["module_compaction"] == {"CP-4": None}
