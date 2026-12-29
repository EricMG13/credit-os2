"""Offline scoring controls for CP-5 retest records."""

import json
from pathlib import Path
from typing import Any

import pytest

from tools import qa_cp5_retest as retest


def record(module: str = "CP-01", **fields: Any) -> dict[str, Any]:
    route = {"model": "luna", "effort": "high", "tier": "default"}
    return {
        "stage": 2 if module == "CP-5" else 1,
        "module": module,
        "requested": route,
        "observed": route.copy(),
        "exit": 0,
        "error": None,
        "retry": False,
        "compacted": False,
        "truncated_unresolved": False,
        **fields,
    }


def test_clean_controls() -> None:
    for retry in (False, True):
        rows = [record("CP-02"), record("CP-5")]
        if retry:
            rows.append(record(error="TruncatedRead", truncated_outputs=1))
        rows.append(record(retry=retry))
        result = retest.score_eligibility(rows)
        assert result["admissible_sample"]
        assert result["stage1"]["eligible_modules"] == ["CP-01", "CP-02"]
        assert result["retry_clean_count"] == int(retry)
        assert result["arms"]["default"]["stage1"]["modules"]["CP-01"]["attempts"] == 1 + retry
        assert result["stage2"]["aggregate_status"] == "eligible"


@pytest.mark.parametrize("attributed", [False, True])
def test_truncated_retry_d09(attributed: bool) -> None:
    rows = [
        record(error="TruncatedRead"),
        record(retry=True, truncated_unresolved=True),
        record("CP-02"),
        record("CP-5"),
    ]
    result = retest.score_eligibility(rows, independent_attribution=attributed)
    assert result["retry_truncated_count"] == 1
    assert result["stage1"]["excluded_modules"] == {"CP-01": ["truncated_unresolved"]}
    assert not result["admissible_sample"]
    aggregate = result["stage2"]
    assert aggregate["mixed_eligibility"]
    assert aggregate["excluded_upstream_modules"] == ["CP-01"]
    assert aggregate["eligible_for_aggregate"] is attributed
    assert aggregate["aggregate_status"] == ("eligible" if attributed else "ungraded")


def test_independent_reasons() -> None:
    unknown = dict.fromkeys(("model", "effort", "tier"))
    mismatch = {**record()["requested"], "effort": "medium"}
    rows = [
        record(compacted=True),
        record("CP-02", observed=unknown),
        record("CP-03", observed=mismatch),
        record("CP-04", compacted=True, observed=None, exit=False, truncated_unresolved=True),
        record("CP-5"),
    ]
    result = retest.score_eligibility(rows)
    assert result["excluded_count"] == 4
    assert result["exclusion_breakdown"] == {
        "truncated_unresolved": 1,
        "compacted": 2,
        "unverifiable_route": 3,
        "error": 1,
    }
    assert result["stage1"]["excluded_modules"] == {
        "CP-01": ["compacted"],
        "CP-02": ["unverifiable_route"],
        "CP-03": ["unverifiable_route"],
        "CP-04": ["truncated_unresolved", "compacted", "unverifiable_route", "error"],
    }
    assert result["stage2"]["aggregate_status"] == "ungraded"


def test_error_and_missing_records() -> None:
    rows = [record(error="RuntimeError", exit=1), record("CP-5")]
    result = retest.score_eligibility(rows, expected_stage1_modules=["CP-02", "CP-01"])
    assert result["exclusion_breakdown"]["error"] == 2
    assert result["stage2"]["excluded_upstream_modules"] == ["CP-01", "CP-02"]
    assert result["arms"]["default"]["stage1"]["modules"]["CP-02"]["attempts"] == 0
    empty = retest.score_eligibility([])
    assert empty["stage2"]["exclusion_reasons"] == ["error"]
    assert not empty["stage2"]["present"]
    assert not empty["admissible_sample"]


def test_legacy_truncation() -> None:
    row = record(truncated_outputs=1)
    del row["truncated_unresolved"]
    assert retest.score_eligibility([row])["stage1"]["excluded_modules"] == {
        "CP-01": ["truncated_unresolved"]
    }
    assert retest.score_eligibility([{**row, "error": "failure"}])["stage1"][
        "excluded_modules"
    ] == {"CP-01": ["error"]}


def test_rollup_requires_each_arm_to_have_stage1() -> None:
    rows = [record(arm="z"), record("CP-5", arm="z"), record("CP-5", arm="a")]
    result = retest.score_eligibility(rows)
    assert list(result["arms"]) == ["z", "a"]
    assert result["stage1"]["eligible_modules"] == ["z/CP-01"]
    assert result["stage2"]["per_arm_status"] == {"z": "eligible", "a": "ungraded"}
    assert result["stage2"]["aggregate_status"] == "ungraded"
    assert not result["admissible_sample"]
    result = retest.score_eligibility(rows, expected_stage1_modules=["CP-01"])
    assert result["stage2"]["excluded_upstream_modules"] == ["a/CP-01"]
    assert result["stage2"]["per_arm_status"] == {"z": "eligible", "a": "ungraded"}
    assert result["stage2"]["aggregate_status"] == "ungraded"


def test_ak46() -> None:
    rows = []
    for arm, count in (("luna-high", 18), ("luna-medium", 18), ("sol-medium", 10)):
        model, effort = arm.split("-")
        route = {"model": model, "effort": effort, "tier": "default"}
        for index in range(1, 19):
            row = record(f"CP-{index:02d}", arm=arm, requested=route, observed=dict.fromkeys(route))
            if index <= count:
                rows.append(dict(row, error="TruncatedRead"))
                row.update(retry=True, truncated_unresolved=True)
            rows.append(row)
        aggregate = record("CP-5", arm=arm, requested=route, observed=route)
        if model == "sol":
            rows.append(dict(aggregate, error="TruncatedRead"))
            aggregate.update(retry=True, truncated_unresolved=True)
        rows.append(aggregate)

    # B0 includes every terminal output. Count each inadmissible output once,
    # including the eight route-only exclusions and all three aggregates.
    terminal = {(row["arm"], row["stage"], row["module"]): row for row in rows}
    assert len(terminal) == 57
    assert sum(row["truncated_unresolved"] for row in terminal.values() if row["stage"] == 1) == 46
    result = retest.score_eligibility(rows)
    assert result["total_modules"] == result["excluded_count"] == 54
    assert result["retry_truncated_count"] == 46
    assert result["exclusion_breakdown"]["truncated_unresolved"] == 46
    assert result["exclusion_breakdown"]["unverifiable_route"] == 54
    assert len(result["stage2"]["excluded_upstream_modules"]) == 54
    assert result["stage2"]["aggregate_status"] == "ungraded"
    for name in ("luna-high", "luna-medium"):
        arm_report = result["arms"][name]
        assert arm_report["total_modules"] == 18
        assert arm_report["eligible_count"] == 0
        assert arm_report["stage2"]["mixed_eligibility"]
        assert arm_report["stage2"]["aggregate_status"] == "ungraded"
    assert result["stage2"]["per_arm_status"]["sol-medium"] == "excluded"
    assert (
        retest.score_eligibility(rows, independent_attribution=True)["stage2"]["per_arm_status"][
            "sol-medium"
        ]
        == "excluded"
    )
    assert result["eligible_count"] + result["stage2"]["eligible_count"] == 0


def test_read_only_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [record(compacted=True), record("CP-5")]
    path = tmp_path / retest.RECORD
    data = "".join(json.dumps(row) + "\n" for row in rows)
    path.write_text(data)
    monkeypatch.setattr(retest, "call_codex", pytest.fail)
    for source in (tmp_path, path):
        args = ["--score-eligibility", str(source), "--independent-attribution"]
        assert retest.main(args) == 0
        expected = retest.score_eligibility(rows, independent_attribution=True)
        assert capsys.readouterr().out == json.dumps(expected, indent=2, sort_keys=True) + "\n"
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_text() == data
    path.write_text("{")
    assert retest.main(["--score-eligibility", str(path)]) == 1


def test_refused_paths(tmp_path: Path) -> None:
    target = tmp_path / "data"
    target.touch()
    link = tmp_path / "link"
    link.symlink_to(tmp_path)
    for path in (tmp_path / "missing", tmp_path, link):
        assert retest.main(["--score-eligibility", str(path)]) == 2
    (tmp_path / retest.RECORD).symlink_to(target)
    for path in (tmp_path, tmp_path / retest.RECORD):
        with pytest.raises(retest.Refused):
            retest.score_eligibility(path)
        assert retest.main(["--score-eligibility", str(path)]) == 2


@pytest.mark.parametrize("flag", ["--frozen", "--out", "--stage1-model", "--stage2-tier"])
def test_exclusive_modes(flag: str) -> None:
    for args in ([], ["--independent-attribution"], ["--score-eligibility", "p", flag, "default"]):
        with pytest.raises(SystemExit) as exc:
            retest._parser().parse_args(args)
        assert exc.value.code == 2


@pytest.mark.parametrize("row", [None, {}, record(stage=True), record(stage=3), record(module="")])
def test_invalid_rows(row: Any) -> None:
    with pytest.raises(ValueError):
        retest.score_eligibility([row])


def test_symlinked_parent(tmp_path: Path) -> None:
    parent = tmp_path / "real"
    parent.mkdir()
    link = tmp_path / "link"
    link.symlink_to(parent, target_is_directory=True)
    rows = [record(), record("CP-5")]
    path = link / retest.RECORD
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert retest.score_eligibility(path) == retest.score_eligibility(rows)
    assert retest.main(["--score-eligibility", str(path)]) == 0
    leaf = link / "leaf"
    leaf.symlink_to(path)
    for source in (link, leaf):
        with pytest.raises(retest.Refused):
            retest.score_eligibility(source)
        assert retest.main(["--score-eligibility", str(source)]) == 2


@pytest.mark.parametrize("source", ["", "   "])
def test_blank_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / retest.RECORD).write_text(json.dumps(record()) + "\n")
    assert retest.main(["--score-eligibility", source]) == 2
    with pytest.raises(retest.Refused, match="empty record path"):
        retest.score_eligibility(source)


@pytest.mark.parametrize("modules", ["CP-01", b"CP-01", [""], ["  "], [None], ["CP-01", 1]])
def test_invalid_expected_modules(modules: Any) -> None:
    with pytest.raises(ValueError):
        retest.score_eligibility([record()], expected_stage1_modules=modules)


def test_incomplete_harness_output_dir_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_call(
        route: retest.CodexRoute,
        bundle: Path,
        events: Path,
        telemetry: retest.Telemetry,
        options: retest.CallOptions,
    ) -> bytes:
        telemetry.observed.update(model=route.model, effort=route.effort, tier=route.tier)
        telemetry.exit_code = 0
        return b"FAKE ANSWER\n"

    monkeypatch.setattr(retest, "call_codex", fake_call)
    frozen, out = tmp_path / "frozen", tmp_path / "out"
    handoffs = frozen / "handoffs"
    handoffs.mkdir(parents=True)
    modules = ["CP-1", "CP-2", "CP-2A"]
    for module in modules:
        (handoffs / f"{module}.md").write_text(f"# {module}")
    args = retest._parser().parse_args(
        [
            "--frozen",
            str(frozen),
            "--out",
            str(out),
            "--stage1-model",
            "gpt-6-luna",
            "--stage1-effort",
            "high",
            "--stage1-tier",
            "fast",
            "--stage2-model",
            "gpt-6.2-sol",
            "--stage2-effort",
            "medium",
            "--stage2-tier",
            "ultrafast",
        ]
    )
    assert retest.retest(args) == 0
    assert sorted(p.stem for p in (out / "stage1").glob("*.md")) == modules
    assert (out / "stage2/CP-5.md").is_file()
    path = out / retest.RECORD
    lines = path.read_text().splitlines(keepends=True)
    assert [json.loads(line)["module"] for line in lines] == [*modules, "CP-5"]
    for missing in (["CP-2"], modules):
        path.write_text(
            "".join(line for line in lines if json.loads(line)["module"] not in missing)
        )
        for source in (out, path):
            assert retest.main(["--score-eligibility", str(source)]) == 0
            result = json.loads(capsys.readouterr().out)
            assert result["total_modules"] == 3
            assert result["excluded_count"] == len(missing)
            assert result["exclusion_breakdown"]["error"] == len(missing)
            assert result["stage2"]["excluded_upstream_modules"] == missing
            assert result["stage2"]["aggregate_status"] == "ungraded"
            assert result["stage2"]["eligible_for_aggregate"] is False
            assert result["admissible_sample"] is False


@pytest.mark.parametrize("independent_attribution", [False, True])
def test_stage2_without_stage1_is_ungraded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], independent_attribution: bool
) -> None:
    rows = [record("CP-5")]
    (tmp_path / retest.RECORD).write_text(json.dumps(rows[0]) + "\n")
    args = ["--score-eligibility", str(tmp_path)]
    if independent_attribution:
        args.append("--independent-attribution")
    assert retest.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == retest.score_eligibility(rows, independent_attribution=independent_attribution)
    assert result["total_modules"] == 0
    assert result["stage2"]["present"] is True
    assert result["stage2"]["direct_eligible"] is True
    assert result["stage2"]["aggregate_status"] == "ungraded"
    assert result["stage2"]["eligible_for_aggregate"] is False
    assert result["admissible_sample"] is False


def test_cli_expected_stage1_modules_and_exclusivity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / retest.RECORD
    path.write_text("".join(json.dumps(row) + "\n" for row in [record(), record("CP-5")]))
    args = ["--score-eligibility", str(tmp_path)]
    flag = "--expected-stage1-modules"
    for extra in ([flag, "CP-01", "CP-02"], [flag, "CP-01", flag, "CP-02"]):
        assert retest.main([*args, *extra]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["total_modules"] == 2
        assert result["exclusion_breakdown"]["error"] == 1
        assert result["stage2"]["excluded_upstream_modules"] == ["CP-02"]
        assert result["stage2"]["aggregate_status"] == "ungraded"
        assert result["admissible_sample"] is False
    assert retest.main([*args, flag, "a/CP-01"]) == 1
    with pytest.raises(SystemExit) as exc:
        retest._parser().parse_args([flag, "CP-01"])
    assert exc.value.code == 2


def test_symlinked_stage1_answer(tmp_path: Path) -> None:
    path = tmp_path / retest.RECORD
    path.write_text(json.dumps(record()) + "\n")
    stage1 = tmp_path / "stage1"
    stage1.mkdir()
    (stage1 / "CP-01.md").symlink_to(path)
    with pytest.raises(retest.Refused):
        retest.score_eligibility(tmp_path)
    assert retest.main(["--score-eligibility", str(tmp_path)]) == 2


def legacy_record(count: object) -> dict[str, Any]:
    row = record(truncated_outputs=count)
    del row["truncated_unresolved"]
    return row


@pytest.mark.parametrize(
    "bad_row",
    [
        record(compacted="true"),
        record(compacted=1),
        record(compacted=None),
        record(truncated_unresolved=1),
        record(truncated_unresolved="true"),
        record(truncated_unresolved=None),
        record(retry="true"),
        record(retry=1),
        record(retry=None),
        legacy_record(True),
        legacy_record(-1),
        legacy_record("1"),
        legacy_record(0.0),
        legacy_record([]),
        legacy_record(""),
    ],
)
def test_malformed_exclusion_flags_rejected(bad_row: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        retest.score_eligibility([bad_row, record("CP-5")])


def test_malformed_flags_cli(tmp_path: Path) -> None:
    rows = [record(compacted="true", truncated_unresolved=1), record("CP-5")]
    with pytest.raises(ValueError):
        retest.score_eligibility(rows)
    (tmp_path / retest.RECORD).write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert retest.main(["--score-eligibility", str(tmp_path)]) == 1


@pytest.mark.parametrize("count", [None, 0])
def test_legacy_clean_truncation(count: int | None) -> None:
    assert retest.score_eligibility([legacy_record(count), record("CP-5")])["admissible_sample"]


def test_slash_and_blank_identifiers_rejected() -> None:
    collision = [
        record(arm="a", module="b/CP-01", compacted=True),
        record(arm="a/b", module="CP-01"),
    ]
    with pytest.raises(ValueError):
        retest.score_eligibility(collision)
    for row in (record(module="  "), record(arm="  "), record(arm="a/b"), record(module="b/CP-01")):
        with pytest.raises(ValueError):
            retest.score_eligibility([row])
    with pytest.raises(ValueError):
        retest.score_eligibility([record()], expected_stage1_modules=["a/CP-01"])


@pytest.mark.parametrize("other", ["b" * 64, None])
def test_cross_run_retry_rejected(other: str | None) -> None:
    digest = "a" * 64
    rows = [
        record(retry=True, truncated_unresolved=True, frozen_sha256=digest),
        record("CP-5", frozen_sha256=digest),
    ]
    assert not retest.score_eligibility(rows)["admissible_sample"]
    rows.append(record(retry=True, frozen_sha256=other))
    with pytest.raises(ValueError, match="frozen_sha256"):
        retest.score_eligibility(rows)


@pytest.mark.parametrize("observed", [[], [record("CP-2")]])
def test_missing_stage1_blocks_independent_attribution(observed: list[dict[str, Any]]) -> None:
    result = retest.score_eligibility(
        [*observed, record("CP-5")],
        expected_stage1_modules=["CP-1"],
        independent_attribution=True,
    )
    assert result["stage2"]["aggregate_status"] == "ungraded"
    assert not result["stage2"]["eligible_for_aggregate"]
    assert result["stage1"]["observed_count"] == len(observed)
    assert result["stage1"]["missing_modules"] == ["CP-1"]


@pytest.mark.parametrize("module", ["CP-5 ", "CP-1"])
def test_invalid_stage2_module_rejected(module: str) -> None:
    rows = [record(), record("CP-5"), record(module, stage=2, compacted=True)]
    with pytest.raises(ValueError, match="CP-5"):
        retest.score_eligibility(rows)


@pytest.mark.parametrize("key", ["model", "effort", "tier"])
def test_blank_route_rejected(key: str) -> None:
    route = {**record()["requested"], key: "   "}
    result = retest.score_eligibility([record(requested=route, observed=route), record("CP-5")])
    assert result["stage1"]["excluded_modules"] == {"CP-01": ["unverifiable_route"]}
    assert not result["admissible_sample"]


def test_score_rejects_execution_timeout() -> None:
    with pytest.raises(SystemExit) as exc:
        retest._parser().parse_args(["--score-eligibility", "x", "--call-timeout", "1"])
    assert exc.value.code == 2


@pytest.mark.parametrize("digest", ["a" * 64, None])
@pytest.mark.parametrize(("first", "second"), [(True, True), (False, False), (True, False)])
def test_duplicate_runs_rejected(digest: str | None, first: bool, second: bool) -> None:
    rows = [
        record(retry=first, truncated_unresolved=True, frozen_sha256=digest),
        record("CP-5", frozen_sha256=digest),
        record(retry=second, frozen_sha256=digest),
    ]
    with pytest.raises(ValueError, match="attempts from more than one run for one module"):
        retest.score_eligibility(rows)


def test_lone_retries_in_separate_arms() -> None:
    rows = [
        record(module, arm=arm, retry=True, frozen_sha256="a" * 64)
        for arm in ("a", "b")
        for module in ("CP-01", "CP-5")
    ]
    assert retest.score_eligibility(rows)["admissible_sample"]


def test_positive_truncation_count_overrides_false_flag() -> None:
    rows = [record(truncated_unresolved=False, truncated_outputs=2), record("CP-5")]
    result = retest.score_eligibility(rows)
    assert result["stage1"]["excluded_modules"] == {"CP-01": ["truncated_unresolved"]}


def test_upstream_error_blocks_independent_attribution() -> None:
    rows = [record(error="RuntimeError", exit=1), record("CP-02"), record("CP-5")]
    result = retest.score_eligibility(rows, independent_attribution=True)
    assert result["stage2"]["aggregate_status"] == "ungraded"


def test_missing_compacted_is_excluded() -> None:
    row = record()
    del row["compacted"]
    result = retest.score_eligibility([row, record("CP-5")])
    assert result["stage1"]["excluded_modules"] == {"CP-01": ["compacted"]}
