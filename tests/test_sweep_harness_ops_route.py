"""Boundary tests for tools/dev_route.py (HARNESS-Q-025): evidence-root escape, canary
overlap, baseline size, the 1.2x time limit and the replay size check."""

import hashlib
import json

import pytest
from pydantic import ValidationError

from tests.test_dev_route import CHALLENGER, batch, decision, evidence_bundle, pilot
from tools.dev_route import Trial, verify_manifest


def _escaped_manifest(tmp_path, *, symlink):
    record = pilot()
    trial_path, manifest_path, root = evidence_bundle(tmp_path, record)
    outside = tmp_path / "outside.json"
    content = b'{"outside": "the evidence root"}'
    outside.write_bytes(content)
    data = json.loads(manifest_path.read_text())
    reference = next(iter(data["files"]))
    if symlink:
        (root / "link.json").symlink_to(outside)
        path = "link.json"
    else:
        path = "../outside.json"
    data["files"][reference] = {"path": path, "sha256": hashlib.sha256(content).hexdigest()}
    manifest_path.write_text(json.dumps(data))
    return trial_path, manifest_path, root, record


@pytest.mark.parametrize("symlink", [False, True])
def test_matching_digest_cannot_pull_evidence_from_outside_the_root(tmp_path, symlink):
    trial_path, manifest_path, root, record = _escaped_manifest(tmp_path, symlink=symlink)
    trial = Trial.model_validate_json(json.dumps(record))
    with pytest.raises(ValueError, match="escapes root"):
        verify_manifest(trial_path.read_bytes(), trial, manifest_path, root)


@pytest.mark.parametrize("group", ["baseline", "incumbent_replay", "challenger_replay"])
def test_canary_task_cannot_repeat_baseline_or_replay_work(group):
    record = pilot()
    record["canary"][0]["task"] = record[group][0]["task"]
    with pytest.raises(ValidationError, match="canary work must be distinct"):
        decision(record)


def test_nine_baseline_tasks_hold_as_incomplete():
    record = pilot()
    record["baseline"] = record["baseline"][:9]
    assert decision(record) == "hold-incomplete-baseline"


def test_canary_median_exactly_one_point_two_times_baseline_is_within_limit():
    record = pilot()
    record["canary"] = batch("canary", 5, CHALLENGER)
    for item in record["canary"]:
        item["accepted_seconds"] = 72  # baseline median 60 * 1.2
    assert decision(record) == "eligible-to-promote"
    for item in record["canary"]:
        item["accepted_seconds"] = 73
    assert decision(record) == "restore-incumbent"


@pytest.mark.parametrize("sizes", [(5, 6), (6, 5)])
def test_replay_groups_of_five_and_six_hold_replay(sizes):
    record = pilot()
    record["incumbent_replay"] = record["incumbent_replay"][: sizes[0]]
    record["challenger_replay"] = record["challenger_replay"][: sizes[1]]
    assert decision(record) == "hold-replay"
