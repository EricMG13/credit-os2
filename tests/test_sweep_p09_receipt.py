"""Pin the delivery receipt bytes (owners/cpos.py verify_delivery re-derives them)."""

import hashlib
import json

import pytest
from test_cp8_comparison import ALL_DIMENSIONS, RUN, answer
from test_cpos_launch import answer as cpos_answer
from test_cpos_launch import good_task

from deploy_workflow.handoff_delivery import DeliveryRequest, HandoffInput, comparison_files
from deploy_workflow.markdown_delivery import markdown_files


def _cp8(tmp_path):
    return comparison_files(RUN, answer(ALL_DIMENSIONS), {})


def _markdown(tmp_path):
    prepared, _, context = good_task(tmp_path, "CP-2")
    raw = cpos_answer(context, list(prepared.plan.layout.routes))
    (tmp_path / "h.md").write_text(raw)
    handoff = HandoffInput(path="h.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-2")
    blocks = tuple(dict.fromkeys(r.block_id for r in routes))
    own = prepared.layout.model_copy(update={"blocks": blocks, "routes": routes, "front": ()})
    request = DeliveryRequest(run=prepared.plan.run, handoffs={"CP-2": handoff}, layout=own)
    return markdown_files(request, tmp_path)


KEYS = "kind scope analytical_runtime_executed"
GOLDEN = {
    "cp8": (
        _cp8,
        "b84d101737fbe67878816a1db26f3518e5589100c85c6e5ad7ba2939db9149e6",
        KEYS + " files",
    ),
    "markdown": (
        _markdown,
        # CP-NEWS joins the requested_modules roster in view.json and report-view.json.
        "0c4500c691254e35e9c9a7e3d43d753bd23e581b582cf898c32b833cd791dc96",
        KEYS + " cp_model_published excel_output files",
    ),
}


@pytest.mark.parametrize("kind", GOLDEN)
def test_receipt_bytes_are_pinned(kind, tmp_path):
    build, digest, keys = GOLDEN[kind]
    raw = build(tmp_path)["delivery.json"]
    assert hashlib.sha256(raw).hexdigest() == digest
    assert list(json.loads(raw)) == keys.split()


def test_with_receipt_appends_hashes_in_file_order():
    from deploy_workflow.handoff_delivery import with_receipt

    out = with_receipt({"b": b"1", "a": b"2"}, {"kind": "k"})
    assert list(out) == ["b", "a", "delivery.json"]
    receipt = json.loads(out["delivery.json"])
    assert list(receipt["files"]) == ["b", "a"]
    assert receipt["files"]["a"] == hashlib.sha256(b"2").hexdigest()
