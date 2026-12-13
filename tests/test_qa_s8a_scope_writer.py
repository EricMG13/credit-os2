"""S8a answer key, part 2: the scope line names the writer of each handoff (AK-38; D-A8 e, D-A14).

Coordinator interface rulings under test (reversible), S8-R4:

1. `DeliveryRequest.module_writer: dict[str, str]`, default empty and left out of the JSON when
   empty. Delivery appends to the scope one sentence at its end,
   `Handoffs written by: <writer> (<modules>); <writer> (<modules>).`, modules in delivery order,
   grouped by writer text in first-appearance order. The scope is recorded in the `scope` of
   `delivery.json` (the report view has no scope field).
2. A host run: `cpos_launch --host-writer TEXT` only with `--config host` (exit 2 otherwise, no run
   folder). The host writer reads `<TEXT> (declared by the host session)`, or `not declared by the
   host session` when none is given.
3. A live module's writer is its run config's model and effort; a replayed module's writer is the
   origin's recorded model and effort with ` (replayed)`, or `writer not recorded (replayed)`.
   The base records no model in a retained handoff's origin (`RetainedHandoff.origin_request` holds
   the module, sources and upstream hashes only), so the second form is the one a run reaches today.
   The smallest pure function this implies is `deploy_workflow.handoff_writers.writer_text`, tested
   below; T1 builds exactly that. On the base the new names fail with an import or field error,
   which is the cause for a row about a new field or function.

Expected sentences are written here by hand. Fixtures are synthetic.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
from test_cpos_launch import (
    RULING,
    answer,
    covenant_answer,
    good_task,
    prepare_routes,
    provider,  # noqa: F401  (fixture)
)
from test_cpos_launch import launch as live_argv
from test_cpos_launch_host import deliver, host_argv, launch, offline  # noqa: F401  (fixture)

from deploy_vii.registry import modules
from deploy_workflow.handoff_delivery import DeliveryRequest, HandoffInput
from deploy_workflow.markdown_delivery import markdown_files
from deploy_workflow.owners.cpos_launch import main

SEVEN = ("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-1C", "CP-1D", "CP-2")
SOL_61 = "gpt-6.1-sol · medium"
SOL_62 = "gpt-6.2-sol · medium"
DECLARED = "declared by the host session"
MODULE_ID = re.compile(r"CP-[0-9A-Z]+")


def written_by(scope: str) -> list[tuple[str, list[str]]]:
    """The `Handoffs written by:` sentence at the end of `scope`, as (writer, modules) groups.
    The module separator is not fixed by the ruling, so the ids are read, not split."""
    found = re.search(r"Handoffs written by: (.*)\.$", scope.rstrip())
    assert found, scope
    groups = []
    for group in found[1].split("; "):
        writer, _, listed = group.rpartition(" (")
        groups.append((writer, MODULE_ID.findall(listed.removesuffix(")"))))
    return groups


def _twenty(tmp_path: Path) -> tuple[DeliveryRequest, list[str]]:
    """A 20-handoff delivery request (the registry's first twenty delivered modules) whose layout
    routes only CP-1, and the module ids in delivery order."""
    ids = [m.module_id for m in modules() if m.module_id not in {"CP-MODEL", "CP-OS", "CP-MEMO"}]
    ids = ids[:20]
    prepared, _, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-1")
    layout = prepared.layout.model_copy(
        update={"blocks": tuple(dict.fromkeys(r.block_id for r in routes)), "routes": routes}
        | {"front": ()}
    )
    handoffs = {}
    for module in ids:
        text = answer({**context, "module_id": module}, list(prepared.plan.layout.routes))
        (tmp_path / f"{module}.md").write_text(text)
        handoffs[module] = HandoffInput(
            path=f"{module}.md", sha256=hashlib.sha256(text.encode()).hexdigest()
        )
    request = DeliveryRequest(run=prepared.plan.run, handoffs=handoffs, layout=layout)
    return request, ids


def _with_writers(request: DeliveryRequest, writer: dict[str, str]) -> DeliveryRequest:
    return DeliveryRequest(**{**dict(request), "module_writer": writer})


def _base_scope(request: DeliveryRequest) -> str:
    assert request.layout is not None
    return request.layout.scope


def _scope(request: DeliveryRequest, base: Path) -> str:
    return json.loads(markdown_files(request, base)["delivery.json"])["scope"]


# ---------------------------------------------------------------- AK-38, delivery


def test_ak38_the_scope_names_both_writers_and_every_module_once(tmp_path: Path) -> None:
    request, ids = _twenty(tmp_path)
    live_at = {0, 1, 5, 8, 9, 14, 19}  # seven live, thirteen replayed, interleaved
    writer = {m: SOL_62 if i in live_at else f"{SOL_61} (replayed)" for i, m in enumerate(ids)}
    scope = _scope(_with_writers(request, writer), tmp_path)
    assert scope.startswith(_base_scope(request))
    groups = written_by(scope)
    assert groups == [
        (SOL_62, [ids[i] for i in sorted(live_at)]),
        (f"{SOL_61} (replayed)", [m for i, m in enumerate(ids) if i not in live_at]),
    ]
    assert sorted(m for _, listed in groups for m in listed) == sorted(ids)


def test_ak38_an_empty_module_writer_leaves_the_scope_and_the_json_as_they_were(
    tmp_path: Path,
) -> None:
    request, _ = _twenty(tmp_path)
    assert _scope(request, tmp_path) == _base_scope(request)
    assert "module_writer" not in request.model_dump_json()
    explicit = _with_writers(request, {})
    assert explicit.model_dump_json() == request.model_dump_json()
    assert _scope(explicit, tmp_path) == _base_scope(request)


def test_ak38_module_writer_survives_the_manifest_round_trip(tmp_path: Path) -> None:
    request, ids = _twenty(tmp_path)
    request = _with_writers(request, dict.fromkeys(ids, SOL_62))
    again = DeliveryRequest.model_validate_json(request.model_dump_json())
    assert again.module_writer == dict.fromkeys(ids, SOL_62)
    assert _scope(again, tmp_path) == _scope(request, tmp_path)


# ---------------------------------------------------------------- AK-38, host run (D-A14)


def _delivered_scope(tmp_path: Path) -> str:
    receipt = next((tmp_path / "out").glob("deliveries/*/delivery.json"))
    return json.loads(receipt.read_text())["scope"]


def test_ak38_a_host_run_shows_the_declared_writer_as_declared(tmp_path: Path, capsys) -> None:
    ran, _ = deliver(
        tmp_path,
        capsys,
        *("--modules", "layer1-cp2", "--no-library"),
        *("--host-writer", "Codex gpt-6.2-sol · medium"),
    )
    assert ran.last.code == 0, ran.last.err
    assert written_by(_delivered_scope(tmp_path)) == [
        (f"Codex gpt-6.2-sol · medium ({DECLARED})", list(SEVEN))
    ]


def test_ak38_a_host_run_without_a_declaration_says_so(tmp_path: Path, capsys) -> None:
    ran, _ = deliver(tmp_path, capsys, "--modules", "layer1-cp2", "--no-library")
    assert ran.last.code == 0, ran.last.err
    assert written_by(_delivered_scope(tmp_path)) == [(f"not {DECLARED}", list(SEVEN))]


def test_ak38_host_writer_is_refused_without_config_host(tmp_path: Path, capsys) -> None:
    argv = host_argv(tmp_path, "--modules", "CP-2", "--no-library")
    argv[argv.index("--config") + 1] = "copilot-sol-medium"
    result = launch([*argv, "--host-writer", "Codex gpt-6.2-sol"], capsys)
    assert result.code == 2
    assert "--host-writer requires --config host" in result.err
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------- AK-38, live run


def test_ak38_a_live_run_names_its_configs_model_and_effort(tmp_path: Path, provider) -> None:  # noqa: F811
    """The offline fake provider answers for `sol-medium`, which `configs.py` defines as
    `gpt-6.1-sol` at `medium`; every delivered module is written by it."""
    argv = live_argv(tmp_path, "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    receipt = next((tmp_path / "out/deliveries").glob("*/delivery.json"))
    record = json.loads(receipt.read_text())
    delivered = [n.removesuffix(".md") for n in record["files"] if MODULE_ID.fullmatch(n[:-3])]
    groups = written_by(record["scope"])
    assert [writer for writer, _ in groups] == [SOL_61]
    assert sorted(groups[0][1]) == sorted(delivered)
    assert len(groups[0][1]) == len(set(groups[0][1]))


# ---------------------------------------------------------------- AK-38, the writer text itself


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ("sol-medium", SOL_61),
        ("sol-high", "gpt-6.1-sol · high"),
        ("copilot-opus-high", "claude-opus-5.5 · high"),
    ],
)
def test_ak38_writer_text_of_a_live_module_is_its_configs_model_and_effort(
    config: str, expected: str
) -> None:
    from deploy_workflow.handoff_writers import writer_text

    assert writer_text(config, replayed=False) == expected


@pytest.mark.parametrize(
    ("host_writer", "expected"),
    [
        ("Codex gpt-6.2-sol · medium", f"Codex gpt-6.2-sol · medium ({DECLARED})"),
        (None, f"not {DECLARED}"),
    ],
)
def test_ak38_writer_text_of_a_host_module_is_what_the_host_declared(
    host_writer: str | None, expected: str
) -> None:
    from deploy_workflow.handoff_writers import writer_text

    assert writer_text("host", replayed=False, host_writer=host_writer) == expected


@pytest.mark.parametrize("config", ["sol-medium", "host"])
def test_ak38_writer_text_of_a_replayed_module_is_the_origins_record_or_not_recorded(
    config: str,
) -> None:
    from deploy_workflow.handoff_writers import writer_text

    assert writer_text(config, replayed=True, origin=SOL_61) == f"{SOL_61} (replayed)"
    assert writer_text(config, replayed=True, origin=None) == "writer not recorded (replayed)"


def test_ak38_writer_text_never_guesses_an_unknown_config() -> None:
    from deploy_workflow.handoff_writers import writer_text

    with pytest.raises(ValueError, match="no-such-config"):
        writer_text("no-such-config", replayed=False)
