"""HARNESS-Q-018/019/020: compare refuses missing inputs; stress call rows validate; help text."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import tools.stress_test as st
from deploy_workflow.model.record import CallRecord
from tools import dev_observe, ocr_benchmark


def _compare(*extra: str) -> int:
    return ocr_benchmark.main(["compare", *extra])


def test_compare_refuses_a_run_that_does_not_exist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "cmp"
    rc = _compare("--runs", str(tmp_path / "nonexistent"), "--out", str(out))
    assert rc == 2
    assert "nonexistent" in capsys.readouterr().err
    assert not out.exists()


def test_compare_refuses_a_run_without_workflow_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = tmp_path / "run"
    (run / "live").mkdir(parents=True)
    (run / "live" / "calls.jsonl").write_text('{"module_id":"CP-0"}\n', encoding="utf-8")
    out = tmp_path / "cmp"
    assert _compare("--runs", str(run), "--out", str(out)) == 2
    assert "workflow.json" in capsys.readouterr().err
    assert not out.exists()


def test_compare_refuses_a_run_without_its_call_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = tmp_path / "run"
    run.mkdir()
    (run / "workflow.json").write_text("{}", encoding="utf-8")
    out = tmp_path / "cmp"
    assert _compare("--runs", str(run), "--out", str(out)) == 2
    assert "live/calls.jsonl" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("content", ["", "   \n\t\n", "null\n", "[]\n", "123\n", "{not-json\n"])
def test_compare_refuses_a_run_with_empty_call_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    run = tmp_path / "run"
    (run / "live").mkdir(parents=True)
    (run / "workflow.json").write_text("{}", encoding="utf-8")
    (run / "live" / "calls.jsonl").write_text(content, encoding="utf-8")
    out = tmp_path / "cmp"
    assert _compare("--runs", str(run), "--out", str(out)) == 2
    assert "calls.jsonl" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("content", [b"", b"[]\n", b"{not-json\n", b'{"a": "\xff"}\n'])
def test_compare_refuses_a_run_with_invalid_workflow_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes
) -> None:
    run = tmp_path / "run"
    (run / "live").mkdir(parents=True)
    (run / "workflow.json").write_bytes(content)
    (run / "live" / "calls.jsonl").write_text('{"module_id":"CP-0"}\n', encoding="utf-8")
    out = tmp_path / "cmp"
    assert _compare("--runs", str(run), "--out", str(out)) == 2
    assert "workflow.json" in capsys.readouterr().err
    assert not out.exists()


def test_compare_refuses_an_unreadable_call_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    run = tmp_path / "run"
    (run / "live").mkdir(parents=True)
    (run / "workflow.json").write_text("{}", encoding="utf-8")
    calls = run / "live" / "calls.jsonl"
    calls.write_text('{"module_id":"CP-0"}\n', encoding="utf-8")
    real_open = Path.open

    def failing_open(self: Path, *args: object, **kwargs: object) -> object:
        if self == calls:
            raise OSError("unreadable")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    out = tmp_path / "cmp"
    assert _compare("--runs", str(run), "--out", str(out)) == 2
    assert "calls.jsonl" in capsys.readouterr().err
    assert not out.exists()


def test_compare_refuses_a_module_golden_that_is_not_a_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = tmp_path / "run"
    (run / "live").mkdir(parents=True)
    (run / "workflow.json").write_text("{}", encoding="utf-8")
    (run / "live" / "calls.jsonl").write_text('{"module_id":"CP-0"}\n', encoding="utf-8")
    out = tmp_path / "cmp"
    rc = _compare(
        "--runs", str(run), "--out", str(out), "--module-golden", str(tmp_path / "typo.json")
    )
    assert rc == 2
    assert "--module-golden" in capsys.readouterr().err
    assert not out.exists()


def test_stress_call_row_validates_as_a_call_record() -> None:
    row = st.synthetic_call_row("run-1", "issuer-x")
    rec = CallRecord.model_validate_json(json.dumps(row))
    assert rec.module_id == "CP-1"
    assert rec.run_id == "run-1"


def test_dev_observe_assess_help_says_json_file_path(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["dev_observe", "assess", "--help"])
    with pytest.raises(SystemExit):
        dev_observe.main()
    assert "path to a JSON file holding the cohort fields" in " ".join(
        capsys.readouterr().out.split()
    )
