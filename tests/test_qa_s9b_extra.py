"""AK-68 extras: temp bundles removed, bundle digest and stage-1 prompts stable across arms."""

import json
import tempfile

from test_qa_s9b_retest import ROUTES, calls, run, world  # noqa: F401


def _records(out):
    return [json.loads(x) for x in (out / "retest-record.jsonl").read_text().splitlines()]


def test_temp_bundles_are_removed(world, monkeypatch):  # noqa: F811
    tmp_path, frozen, _ = world
    root = tmp_path / "scratch"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    code, _ = run(tmp_path, frozen)
    assert code == 0
    assert list(root.iterdir()) == []


def test_failed_call_still_removes_bundle(world, monkeypatch):  # noqa: F811
    tmp_path, frozen, bin_dir = world
    root = tmp_path / "scratch"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    (bin_dir / "fail_on").write_text("1")
    code, _ = run(tmp_path, frozen)
    assert code != 0
    assert list(root.iterdir()) == []


def test_digests_stable_across_runs_and_route_arms(world):  # noqa: F811
    tmp_path, frozen, bin_dir = world
    code, out = run(tmp_path, frozen)
    assert code == 0
    first = _records(out)
    other = tmp_path / "second"
    other.mkdir()
    swapped = ["--stage1-model", "gpt-6.2-sol", "--stage1-effort", "medium"]
    argv = ["--frozen", str(frozen), "--out", str(other / "out"), *swapped]
    argv += ["--stage1-tier", "ultrafast", "--stage2-model", "gpt-6-luna"]
    argv += ["--stage2-effort", "high", "--stage2-tier", "fast", "--call-timeout", "60"]
    from test_qa_s9b_retest import load_tool

    assert load_tool().main(argv) == 0
    second = _records(other / "out")
    for a, b in zip(first[:3], second[:3], strict=True):
        assert a["bundle_sha256"] == b["bundle_sha256"]
        assert a["prompt_sha256"] == b["prompt_sha256"]
    assert first[0]["bundle_sha256"] != first[1]["bundle_sha256"]
    assert len(calls(bin_dir)) == 8
