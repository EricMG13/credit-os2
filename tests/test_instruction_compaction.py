"""Unit tests for tools/instruction_compaction.py and tools/instruction_compaction_probe.py."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.model.handoff_transport import (
    MAX_INDEXED_HEADINGS,
    heading_index,
    heading_manifest,
)
from deploy_workflow.owners.cpos_launch_prompts import METHOD_MARK
from deploy_workflow.owners.cpos_reader import notes_rule
from tools.instruction_compaction import (
    SMALL_FILE_BYTES,
    _line,
    compact,
    read_method,
    split_instructions,
    table,
)
from tools.instruction_compaction_probe import (
    Probe,
    _cli_result,
    answer,
    claude_cli,
    main,
    make_probes,
    parse_modules,
    probe_module,
    register_check,
    summary,
)


def _method_block(name: str, body: str) -> str:
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return f"=== {name} sha256 {digest} ===\n{body}"


def _instructions(*sections: tuple[str, str], notes: str = "") -> str:
    blocks = "".join(_method_block(name, body) for name, body in sections)
    return f"Head rules.\n\n{METHOD_MARK}{blocks}{notes}"


def test_split_instructions_strips_reading_notes() -> None:
    notes = f"\n{notes_rule('CP-4')}\n\n### Notes on agreement.jsonl\n\np.1 | cap | 5.0x\n"
    text = _instructions(("a.md", "body a\n\n"), ("b.md", "body b\n"), notes=notes)

    head, files = split_instructions(text)

    assert head.endswith(METHOD_MARK)
    assert [f.name for f in files] == ["a.md", "b.md"]
    assert files[1].body == "body b\n"
    assert "First-pass reading notes" not in files[1].body

    large_b = "body b\n" + ("x" * SMALL_FILE_BYTES) + "\n"
    noted = _instructions(("a.md", "body a\n\n"), ("b.md", large_b), notes=notes)
    compacted, store = compact(noted, "refs")
    assert store["M1"] == large_b.encode("utf-8")
    assert "First-pass reading notes" not in store["M1"].decode("utf-8")
    assert "### Notes on agreement.jsonl" in compacted


def test_compact_empty_index_returns_text_unchanged() -> None:
    small_text = _instructions(("a.md", "short a\n"), ("b.md", "short b\n"))
    assert compact(small_text, "refs") == (small_text, {})
    assert compact(small_text, "all") == (small_text, {})

    refs_only = _instructions(("a.md", "x" * SMALL_FILE_BYTES + "\n"), ("b.md", "short b\n"))
    assert compact(refs_only, "refs") == (refs_only, {})


def test_compact_sets_headings_truncated_past_64() -> None:
    many_headings = "\n".join(f"### Heading {i}\n" + ("text " * 20) for i in range(70)) + "\n"
    few_headings = "## One\n\n## Two\n\n" + ("text " * 1000) + "\n"
    text = _instructions(("many.md", many_headings), ("few.md", few_headings))

    compacted, store = compact(text, "all")
    assert set(store) == {"M0", "M1"}
    listing = json.loads(compacted.split("Method index (read with read_method):\n", 1)[1])
    by_section = {item["section"]: item for item in listing}

    assert by_section["M0"]["heading_count"] == 70
    assert by_section["M0"]["headings_truncated"] is True
    assert len(by_section["M0"]["headings"]) == MAX_INDEXED_HEADINGS
    assert by_section["M1"]["heading_count"] == 2
    assert by_section["M1"]["headings_truncated"] is False
    raw = few_headings.encode("utf-8")
    assert heading_index(raw) == heading_manifest(raw)[0]


def test_read_method_does_not_leak_producer_error() -> None:
    store = {"M1": b"producer: literal method body"}
    missing = read_method(store, "M9", 0)
    assert missing.startswith("ERROR:")
    assert "producer" not in missing.lower()
    assert "section" in missing.lower()

    past_end = read_method(store, "M1", 999)
    assert past_end.startswith("ERROR:")
    assert "handoff" not in past_end.lower()

    chunk = read_method(store, "M1", 0)
    assert chunk.startswith("section: M1\n")
    assert chunk.endswith("\n\nproducer: literal method body")


def test_line_guards_zero_full_tokens() -> None:
    line = _line("TOTAL", {"full": 0, "refs": 0, "all": 0})
    assert line.startswith("TOTAL          0")
    assert "n/a" in line
    assert "TOTAL          0" in table({})


def test_claude_cli_cleans_temp_file_and_checks_is_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    seen_systems: list[str] = []

    def fake_ok(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        flag_idx = command.index("--system-prompt-file") + 1
        seen_systems.append(Path(command[flag_idx]).read_text(encoding="utf-8"))
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps({"is_error": False, "result": "ok"}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_ok)
    assert claude_cli("claude-sonnet-5-5", retries=1)("hi", "sys-prompt", "low") == "ok"
    assert seen_systems == ["sys-prompt"]
    assert list(tmp_path.iterdir()) == []

    def fake_is_error(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps({"is_error": True, "result": "rate limit exceeded"}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_is_error)
    with pytest.raises(RuntimeError, match="rate limit exceeded"):
        claude_cli("claude-sonnet-5-5", retries=1)("hi", "sys", "low")
    assert list(tmp_path.iterdir()) == []

    def fake_bad_json(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, stdout="{bad", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_bad_json)
    with pytest.raises(RuntimeError, match="invalid JSON"):
        claude_cli("claude-sonnet-5-5", retries=1)("hi", "sys", "low")
    assert list(tmp_path.iterdir()) == []


def test_answer_handles_dict_and_non_list_read_replies() -> None:
    store = {"M1": b"exact method text"}
    probes = [{"id": "q1", "question": "What is the rule?", "answer_key": "exact"}]

    dict_replies = iter(
        [
            json.dumps({"read": {"section": "M1", "cursor": 0}}),
            json.dumps({"answers": {"q1": "exact"}}),
        ]
    )
    reply, _, reads, read_bytes = answer(
        "sys", store, probes, lambda *_args: next(dict_replies), "low"
    )
    assert reply == {"answers": {"q1": "exact"}}
    assert reads == 1
    assert read_bytes > 0

    bad_replies = iter(
        [
            json.dumps({"read": None}),
            json.dumps({"read": 42}),
            json.dumps({"read": "M1"}),
            json.dumps({"answers": {"q1": "exact"}}),
        ]
    )
    reply2, _, reads2, read_bytes2 = answer(
        "sys", store, probes, lambda *_args: next(bad_replies), "low"
    )
    assert reply2 == {"answers": {"q1": "exact"}}
    assert reads2 == 0
    assert read_bytes2 == 0


def test_summary_counts_register_errors_per_id() -> None:
    results = [
        {
            "module": "CP-0",
            "runs": [
                {
                    "variant": "full",
                    "valid": True,
                    "marks": {"q1": "correct"},
                    "registers": {"missed": ["P1", "P2"], "extra": ["E1"]},
                    "read_bytes": 0,
                },
                {
                    "variant": "full",
                    "valid": True,
                    "marks": {"q1": "correct"},
                    "registers": {"missed": ["P1"], "extra": ["E1", "E2"]},
                    "read_bytes": 0,
                },
                {
                    "variant": "refs",
                    "valid": True,
                    "marks": {"q1": "correct"},
                    "registers": {"missed": ["P1"], "extra": ["E2"]},
                    "read_bytes": 1024,
                },
                {
                    "variant": "refs",
                    "valid": True,
                    "marks": {"q1": "correct"},
                    "registers": {"missed": ["P1", "P2"], "extra": ["E1", "E2"]},
                    "read_bytes": 1024,
                },
                {
                    "variant": "all",
                    "valid": True,
                    "marks": {"q1": "correct"},
                    "registers": {"missed": ["P1", "P3"], "extra": []},
                    "read_bytes": 2048,
                },
                {
                    "variant": "all",
                    "valid": True,
                    "marks": {"q1": "correct"},
                    "registers": {"missed": [], "extra": ["E3"]},
                    "read_bytes": 2048,
                },
            ],
        }
    ]
    report = summary(results).splitlines()
    assert "register errors 0 runs" in report[1]
    assert "register errors 2 runs" in report[2]


def test_cli_validation_rejects_traversal_and_leading_dash_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for bad in ("../secret", "sub/mod", "..", ".", "-flag", ""):
        with pytest.raises(ValueError):
            parse_modules(bad)

    with pytest.raises(ValueError):
        probe_module("../secret", Probe(tmp_path, tmp_path, 1, lambda *_a: "", "low"))

    with pytest.raises(ValueError):
        claude_cli("-model")
    caller = claude_cli("claude-sonnet-5-5")
    with pytest.raises(ValueError):
        caller("hi", "sys", "-effort")

    for bad_args in (
        ["--modules", "CP-4,../evil"],
        ["--model", "--injected"],
        ["--model=--injected"],
        ["--effort", "-high"],
        ["--effort=-high"],
    ):
        monkeypatch.setattr(
            sys,
            "argv",
            ["instruction_compaction_probe.py", str(tmp_path), str(tmp_path / "out"), *bad_args],
        )
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 2


def test_make_probes_and_probe_module_hardening(tmp_path: Path) -> None:
    passage = "## Rule 1\n\nThreshold is 42x. " + ("detail " * 80)
    body = passage + "\n\n## Padding\n\n" + ("word " * 800)
    text = _instructions(("m0.md", body))

    def spoofed_writer(_prompt: str, _system: str, _effort: str) -> str:
        return json.dumps(
            {
                "question": "What is the threshold?",
                "answer_key": "42x",
                "source": "spoofed",
                "where": "spoofed",
                "passage": "spoofed",
                "id": "q99",
            }
        )

    probes = make_probes("CP-TEST", text, spoofed_writer, "low")
    assert len(probes) == 1
    assert probes[0]["id"] == "q1"
    assert probes[0]["source"] == "m0.md"
    assert probes[0]["where"] == "primary"
    assert probes[0]["passage"] == passage + "\n\n"

    assert register_check(["T1", "T2"], "T1 and T3") == {"missed": ["T2"], "extra": ["T3"]}

    folder = tmp_path / "instructions"
    out = tmp_path / "out"
    folder.mkdir()
    out.mkdir()
    (folder / "CP-TEST.md").write_text(_instructions(("m0.md", "small body\n")), encoding="utf-8")
    saved = out / "CP-TEST.probes.json"
    original_saved = '[{"id":"q1","question":"Q?","answer_key":"K"}]\n'
    saved.write_text(original_saved, encoding="utf-8")

    prompts_seen: list[str] = []

    def empty_answers_call(prompt: str, _system: str, _effort: str) -> str:
        prompts_seen.append(prompt)
        return "not json"

    result = probe_module("CP-TEST", Probe(folder, out, 1, empty_answers_call, "low"))
    assert saved.read_text(encoding="utf-8") == original_saved
    assert not any("Grade each answer" in p for p in prompts_seen)
    assert all(not run["valid"] and run["marks"] == {} for run in result["runs"])


def test_cli_result_prefers_bounded_error_result() -> None:
    payload = {"is_error": True, "result": "quota exhausted", "modelUsage": {"pad": "x" * 2000}}
    done = subprocess.CompletedProcess(["claude"], 0, stdout=json.dumps(payload), stderr="")
    text, err = _cli_result(done)
    assert text is None
    assert "quota exhausted" in err

    long_payload = {"is_error": True, "result": "e" * 3000}
    done_long = subprocess.CompletedProcess(
        ["claude"], 0, stdout=json.dumps(long_payload), stderr=""
    )
    _, long_err = _cli_result(done_long)
    assert len(long_err) == 1500

    empty_payload = {"is_error": True, "result": None}
    done_empty = subprocess.CompletedProcess(
        ["claude"], 0, stdout=json.dumps(empty_payload), stderr="stderr tail"
    )
    _, empty_err = _cli_result(done_empty)
    assert "stderr tail" in empty_err


def test_make_probes_rejects_non_scalar_answer_keys() -> None:
    passage = "## Rule 1\n\nThreshold is 42x. " + ("detail " * 80)
    body = passage + "\n\n## Padding\n\n" + ("word " * 800)
    text = _instructions(("m0.md", body))
    bad_keys: tuple[object, ...] = ([], {}, None, "   ")
    replies = iter(json.dumps({"question": "What?", "answer_key": k}) for k in bad_keys)

    def bad_writer(_prompt: str, _system: str, _effort: str) -> str:
        return next(replies)

    for _ in bad_keys:
        assert make_probes("CP-TEST", text, bad_writer, "low") == []

    def scalar_writer(_prompt: str, _system: str, _effort: str) -> str:
        return json.dumps({"question": "What?", "answer_key": 42})

    scalar_probes = make_probes("CP-TEST", text, scalar_writer, "low")
    assert len(scalar_probes) == 1
    assert scalar_probes[0]["answer_key"] == "42"


def test_probe_module_skips_grade_when_probes_empty(tmp_path: Path) -> None:
    folder = tmp_path / "instructions"
    out = tmp_path / "out"
    folder.mkdir()
    out.mkdir()
    text = _instructions(("m0.md", "small body\n"))
    (folder / "CP-EMPTY.md").write_text(text, encoding="utf-8")
    (out / "CP-EMPTY.probes.json").write_text("[]\n", encoding="utf-8")
    prompts_seen: list[str] = []

    def non_empty_answers_call(prompt: str, _system: str, _effort: str) -> str:
        prompts_seen.append(prompt)
        return json.dumps({"answers": {"q1": "something"}, "registers": []})

    result = probe_module("CP-EMPTY", Probe(folder, out, 1, non_empty_answers_call, "low"))
    assert not any("Grade each answer" in p for p in prompts_seen)
    assert all(run["valid"] and run["marks"] == {} for run in result["runs"])
