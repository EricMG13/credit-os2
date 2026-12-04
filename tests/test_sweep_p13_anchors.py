"""P13-Q23: every refusal of anchors.check_anchors is pinned by name.

Oracle: CP_DR_RESEARCH_BRIEF_V1.md "Run-linked brief": a missing or stale anchor is refused by name.
"""

from datetime import date
from typing import Any

import pytest

from deploy_vii.contracts import Input, Module, Run
from deploy_vii.execution import Head
from deploy_workflow.research.anchors import SettledAnchor, check_anchors
from deploy_workflow.research.contracts import Anchor, CpDrNotAnchored

WHEN = date(2026, 3, 31)
RUN = Run(run_id="r1", issuer_id="iss", issuer_name="Issuer", as_of=WHEN, case_kind="synthetic")
OTHER = {"issuer_id": "iss2", "run_id": "r2", "as_of": date(2026, 6, 30), "method_version": "x"}


def settled(slot: str, inputs: tuple[Input, ...] = (), **over: Any) -> SettledAnchor:
    """A head and its module; `over` changes the module, `head=` changes the head (hash follows)."""
    head_over = over.pop("head", {})
    module = Module(
        run_id="r1", issuer_id="iss", as_of=WHEN, module_id=slot, status="accepted", inputs=inputs
    ).model_copy(update=over)
    fields = {"module_id": slot, "status": "accepted", "inputs": inputs}
    fields |= {"result_sha256": module.content_hash()} | head_over
    return SettledAnchor(Head(**fields), module)


def pair(cp0: dict[str, Any] | None = None, cp1: dict[str, Any] | None = None) -> tuple[Any, Any]:
    first = settled("CP-0", **(cp0 or {}))
    link = Input(input_id="CP-0", sha256=first.head.result_sha256)
    return first, settled("CP-1", (link,), **(cp1 or {}))


def at(slot: int, over: dict[str, Any]) -> tuple[Any, Any]:
    """The pair with `over` applied to one slot (0 = CP-0, 1 = CP-1) only."""
    return pair(*[over if slot == i else None for i in (0, 1)])


def refused(first: Any, second: Any, message: str) -> None:
    with pytest.raises(CpDrNotAnchored, match=message):
        check_anchors(first, second, RUN)


def test_a_settled_pair_of_this_run_is_the_anchor() -> None:
    first, second = pair()
    assert check_anchors(first, second, RUN) == Anchor(
        cp0_sha256=first.head.result_sha256, cp1_sha256=second.head.result_sha256
    )
    restricted = {"status": "restricted", "limitations": ("l",), "head": {"status": "restricted"}}
    first, second = at(0, restricted)
    assert check_anchors(first, second, RUN).cp0_sha256 == first.head.result_sha256


@pytest.mark.parametrize("slot", [0, 1])
def test_a_missing_head_is_refused_by_name(slot: int) -> None:
    pairs = list(pair())
    pairs[slot] = None
    refused(*pairs, f"CP-{slot} head is missing")


@pytest.mark.parametrize("slot", [0, 1])
def test_each_slot_must_hold_its_own_module(slot: int) -> None:
    other = "CP-1" if slot == 0 else "CP-0"
    refused(*at(slot, {"head": {"module_id": other}}), f"CP-{slot} slot holds module {other}")
    # The head names its slot and hashes its module, but the settled module is another one.
    refused(*at(slot, {"module_id": other}), "not the hash of its settled module")


@pytest.mark.parametrize("status", ["blocked", "stale"])
def test_an_unsettled_head_is_refused_with_its_status(status: str) -> None:
    refused(*at(0, {"head": {"status": status}}), f"CP-0 head is {status}")
    refused(*at(1, {"head": {"status": status}}), f"CP-1 head is {status}")


@pytest.mark.parametrize("slot", [0, 1])
def test_a_head_must_be_the_hash_inputs_and_status_of_its_module(slot: int) -> None:
    refused(*at(slot, {"head": {"result_sha256": "0" * 64}}), "not the hash of its settled module")
    extra = (Input(input_id="X", sha256="1" * 64),)
    refused(*at(slot, {"head": {"inputs": extra}}), "head inputs are not those of its settled")
    differs = {"status": "restricted", "limitations": ("l",)}  # module restricted, head accepted
    refused(*at(slot, differs), "accepted is not its settled module's")


@pytest.mark.parametrize("side", ["cp0", "cp1", "both"])
@pytest.mark.parametrize(
    ("attr", "label"),
    [
        ("issuer_id", "issuer"),
        ("run_id", "run"),
        ("as_of", "period"),
        ("method_version", "method version"),
    ],
)
def test_identity_must_match_the_run_on_both_heads(attr: str, label: str, side: str) -> None:
    over = {attr: OTHER[attr]}
    first, second = pair(over if side != "cp1" else None, over if side != "cp0" else None)
    said = {"both": "heads carry", "cp0": "CP-0 head carries", "cp1": "CP-1 head carries"}[side]
    refused(first, second, f"{label} mismatch: .*{said}")


def test_cp1_must_have_consumed_this_cp0() -> None:
    first, _ = pair()
    refused(first, settled("CP-1"), "CP-1 head records no CP-0 input")
    stale = Input(input_id="CP-0", sha256="2" * 64)
    refused(first, settled("CP-1", (stale,)), "CP-1 consumed a different CP-0")
