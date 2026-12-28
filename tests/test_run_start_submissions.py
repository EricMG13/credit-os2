"""Submissions: uploads, limits, the offline summary and the digest an approval is bound to."""

from __future__ import annotations

import io
import json
import logging
import os
import shutil
import tempfile
import threading
import time
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest
from library_fixtures import make_run
from test_cpos_launch import context_file, issuer_folder

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch import prepare, read_documents
from deploy_workflow.run_start import submissions
from deploy_workflow.run_start.submissions import (
    STALE_SECONDS,
    Answers,
    Refused,
    add_file,
    digest,
    files_folder,
    new,
    reading,
    remove_file,
    summary,
    sweep,
)

AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # no geteuid on Windows


@pytest.fixture
def layout() -> Iterator[Layout]:
    # pytest's tmp_path is longer than the 80-character root limit on macOS.
    with tempfile.TemporaryDirectory(prefix="ib", dir="/tmp") as short:
        yield ensure_layout(Path(short))


def answers_for(tmp_path: Path, **change: object) -> Answers:
    context = json.loads(context_file(tmp_path).read_text())
    base: dict[str, object] = {
        "context": context,
        "modules": [],
        "max_turns": 32,
        "level": "basic",
        "model": "gpt",
        "effort": "balanced",
        "submitted_by": "Ana L",
    }
    base.update(change)
    return base  # type: ignore[return-value]


def upload_issuer(layout: Layout, tmp_path: Path) -> tuple[str, Path]:
    sid = new(layout)
    source = issuer_folder(tmp_path)
    for path in sorted(source.rglob("*")):
        if path.is_file():
            rel = path.relative_to(source).as_posix()
            data = path.read_bytes()
            add_file(layout, sid, rel, io.BytesIO(data), len(data))
    return sid, source


def put(layout: Layout, sid: str, name: str, data: bytes = b"abc") -> str:
    return add_file(layout, sid, name, io.BytesIO(data), len(data))


def test_an_uploaded_folder_is_read_as_the_launcher_reads_it(layout, tmp_path):
    sid, source = upload_issuer(layout, tmp_path)
    got = reading(layout, sid)
    expected = read_documents(source)
    assert got["error"] == ""
    assert got["documents"] == list(expected.documents) and got["documents"]
    assert got["ignored"] == list(expected.ignored)


def test_a_new_submission_is_32_hex_and_other_ids_are_refused(layout):
    sid = new(layout)
    assert len(sid) == 32 and int(sid, 16) >= 0
    assert files_folder(layout, sid) == layout.uploads / sid / "files"
    for bad in ("../" + sid, sid.upper(), sid[:-1], "0" * 32, ""):
        with pytest.raises(Refused):
            files_folder(layout, bad)


def test_a_cut_off_upload_leaves_nothing(layout):
    sid = new(layout)
    with pytest.raises(Refused):
        add_file(layout, sid, "a.pdf", io.BytesIO(b"abc"), 10)
    assert list(files_folder(layout, sid).iterdir()) == []
    assert [p.name for p in (layout.uploads / sid).iterdir()] == ["files"]


def test_only_length_bytes_are_read(layout):
    sid = new(layout)
    body = io.BytesIO(b"abcdef")
    put_name = add_file(layout, sid, "a.txt", body, 3)
    assert (files_folder(layout, sid) / put_name).read_bytes() == b"abc"
    assert body.tell() == 3


@pytest.mark.parametrize(
    "name",
    ["../x.pdf", "/etc/x.pdf", "a/../../x.pdf", "C:\\x.pdf", "", "context.json", ".", "a//b.pdf"],
)
def test_an_unsafe_name_is_refused(layout, name):
    sid = new(layout)
    with pytest.raises(Refused):
        put(layout, sid, name)
    assert not any(files_folder(layout, sid).rglob("*"))
    assert not (layout.uploads / sid / "x.pdf").exists()


def test_a_nested_context_json_is_an_ordinary_file(layout):
    sid = new(layout)
    assert put(layout, sid, "sub/context.json") == "sub/context.json"


def test_a_reserved_and_a_non_ascii_name_are_stored_safely(layout):
    sid = new(layout)
    assert put(layout, sid, "CON.pdf") == "_CON.pdf"
    assert put(layout, sid, "Geschäftsbericht 2024.pdf") == "Geschäftsbericht 2024.pdf"
    assert put(layout, sid, "x\\y/z.txt") == "x/y/z.txt"
    assert (files_folder(layout, sid) / "x/y/z.txt").is_file()


def test_two_names_that_become_one_keep_the_later_file(layout):
    sid = new(layout)
    assert put(layout, sid, "a:b.pdf", b"first") == "a b.pdf"
    assert put(layout, sid, "a b.pdf", b"second") == "a b.pdf"
    folder = files_folder(layout, sid)
    assert [p.name for p in folder.iterdir()] == ["a b.pdf"]
    assert (folder / "a b.pdf").read_bytes() == b"second"


def test_a_file_cannot_become_a_folder_or_the_reverse(layout):
    sid = new(layout)
    put(layout, sid, "a")
    with pytest.raises(Refused):
        put(layout, sid, "a/b.txt")
    put(layout, sid, "d/x.txt")
    with pytest.raises(Refused):
        put(layout, sid, "d")
    assert sorted(
        p.relative_to(files_folder(layout, sid)).as_posix()
        for p in files_folder(layout, sid).rglob("*")
    ) == ["a", "d", "d/x.txt"]


def test_the_file_count_size_and_total_limits_refuse(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_FILES", 2)
    monkeypatch.setattr(submissions, "MAX_FILE", 5)
    monkeypatch.setattr(submissions, "MAX_TOTAL", 8)
    sid = new(layout)
    put(layout, sid, "a.txt", b"12345")
    with pytest.raises(Refused):  # one file over the size limit
        put(layout, sid, "big.txt", b"123456")
    with pytest.raises(Refused):  # total would be 10 > 8
        put(layout, sid, "b.txt", b"12345")
    put(layout, sid, "b.txt", b"123")  # exactly 8
    with pytest.raises(Refused):  # a third file
        put(layout, sid, "c.txt", b"1")
    put(layout, sid, "a.txt", b"1")  # replacing frees the old size and is not a new file
    assert sorted(p.name for p in files_folder(layout, sid).iterdir()) == ["a.txt", "b.txt"]
    assert not [p for p in (layout.uploads / sid).iterdir() if p.name != "files"]


class Meeting(io.RawIOBase):
    """A body whose read waits for the other uploads, so the reservations overlap."""

    def __init__(self, data: bytes, barrier: threading.Barrier) -> None:
        self.data, self.barrier = data, barrier

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        self.barrier.wait()
        out, self.data = self.data, b""
        return out


def test_concurrent_uploads_hold_the_count_limit(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_FILES", 2)
    sid = new(layout)
    barrier = threading.Barrier(2, timeout=10)  # the two admitted uploads are in flight together
    real_stored = submissions._stored

    def slow(root, **kwargs):  # widens the check-then-reserve window: only the lock closes it
        found = real_stored(root, **kwargs)
        time.sleep(0.05)
        return found

    monkeypatch.setattr(submissions, "_stored", slow)
    outcomes: list[str] = []

    def work(i: int) -> None:
        try:
            add_file(layout, sid, f"f{i}.txt", Meeting(b"abc", barrier), 3)
            outcomes.append("ok")
        except Refused:
            outcomes.append("refused")
        except threading.BrokenBarrierError:  # a third admitted upload: a failure, not a refusal
            outcomes.append("broken barrier")

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(outcomes) == 8  # every worker reported, and none raised
    assert sorted(set(outcomes)) == ["ok", "refused"]
    assert outcomes.count("ok") == 2
    assert len(list(files_folder(layout, sid).iterdir())) == 2


def test_a_file_can_be_removed_and_a_bad_name_is_refused(layout):
    sid = new(layout)
    put(layout, sid, "d/x.txt")
    remove_file(layout, sid, "d/x.txt")
    assert list(files_folder(layout, sid).iterdir()) == []
    for bad in ("d/x.txt", "../files", ""):
        with pytest.raises(Refused):
            remove_file(layout, sid, bad)


def test_the_summary_is_the_launchers_forecast(layout, tmp_path):
    sid, source = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    s = summary(layout, sid, answers)
    ref = tmp_path / "ref"
    ref.mkdir()
    expected = prepare(context_file(tmp_path), source, ref / "out", config="sol-medium", cap="20")
    assert s["error"] == ""
    assert s["items"] == list(expected.expectations) and s["items"]
    assert s["modules"] == list(expected.ordered)
    assert s["omitted"] == list(expected.omitted)
    assert s["ignored"] == list(expected.ignored)
    assert s["prior"] is None  # no earlier run is listed: the approval names a first run
    approved_preset = tuple(expected.ordered) + (
        ("CP-MODEL",) if "CP-MODEL" in expected.selected_modules else ()
    )
    assert s["preset_modules"] == list(approved_preset)
    assert s["digest"] == submissions.bound(
        digest(layout, sid, answers, preset_modules=approved_preset), "none"
    )


def test_the_summary_records_the_latest_detected_document_date(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    put(layout, sid, "earlier.txt", b"FORM 10-Q\nQuarter ended March 31, 2025")
    put(layout, sid, "later.txt", b"FORM 10-Q\nQuarter ended June 30, 2025")
    answers = answers_for(tmp_path)
    result = summary(layout, sid, answers)
    assert result["error"] == ""
    [limit] = [item for item in result["items"] if item["id"] == "form:newest-document-date"]
    assert limit["outcome"] == "limited"
    assert "(2025-03-31) is before your newest document (2025-06-30)" in limit["reason"]
    assert limit in (submissions.issued_summary_limits(layout, sid) or [])

    answers["newest_document_date"] = "2025-03-31"
    overridden = summary(layout, sid, answers)
    assert overridden["error"] == ""
    assert all(item["id"] != "form:newest-document-date" for item in overridden["items"])
    assert overridden["digest"] != result["digest"]


def full_assessment_summary(layout, tmp_path, workbook: bytes | None) -> dict[str, object]:
    """The summary of a full credit assessment, with the portfolio workbook chosen when given."""
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    answers["context"]["run"]["pathway"] = "credit_snapshot"  # type: ignore[index]
    if workbook is not None:
        put(layout, sid, "SYNTHETIC-portfolio.xlsx", workbook)
        answers["context"]["attachments"]["portfolio_workbook"] = True  # type: ignore[index]
    return summary(layout, sid, answers)


def test_a_full_assessment_summary_without_the_workbook_adds_no_tick(layout, tmp_path):
    result = full_assessment_summary(layout, tmp_path, None)
    assert result["error"] == ""
    ours = [i for i in result["items"] if "portfolio" in i["id"]]  # type: ignore[union-attr]
    # One information row: no tick (the page ticks gap, limited, will-refuse and fixable checks).
    assert [(i["id"], i["outcome"], i["counted"]) for i in ours] == [
        ("CP-6:portfolio-workbook-none", "information", False)
    ]


def test_a_full_assessment_summary_lists_a_workbook_that_fails_its_checks(layout, tmp_path):
    from tools import synthetic_portfolio_workbooks as synth

    raw = synth.workbook_bytes(synth.broken("maturity-sum-over"))
    result = full_assessment_summary(layout, tmp_path, raw)
    assert result["error"] == ""
    assert "SYNTHETIC-portfolio.xlsx" in [d["source"] for d in result["documents"]]  # type: ignore[union-attr]
    ours = [i for i in result["items"] if "portfolio" in i["id"]]  # type: ignore[union-attr]
    assert [(i["id"], i["outcome"]) for i in ours] == [
        ("CP-6:portfolio-workbook-fails-checks", "limited")
    ]
    assert ours[0]["reason"].endswith(
        "SYNTHETIC-portfolio.xlsx: 1 finding; first: Maturity_Profile!B2:B6: pct_nav of the 5 "
        "rows sums to 102.0, outside 99.0 to 101.0 (2.0 more than 100)."
    )
    clean = synth.workbook_bytes(synth.clean())
    shutil.rmtree(tmp_path / "issuer")
    passed = full_assessment_summary(layout, tmp_path, clean)
    assert not [i for i in passed["items"] if "portfolio" in i["id"]]  # type: ignore[union-attr]


SEC_AGENT = "DEPLOY_WORKFLOW_SEC_USER_AGENT"


def lookup_of(layout, tmp_path, kind, monkeypatch, agent=None):
    """The summary's lookup statement for a case of ``kind``, and the launcher's own for the same
    prepared run (the one the page's Submit starts: no --web-lookup, no --web-host)."""
    if agent is None:
        monkeypatch.delenv(SEC_AGENT, raising=False)
    else:
        monkeypatch.setenv(SEC_AGENT, agent)
    sid, source = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    answers["context"]["run"]["case_kind"] = kind  # type: ignore[index]
    result = summary(layout, sid, answers)
    ref = tmp_path / "ref"
    ref.mkdir()
    context = tmp_path / "ref-context.json"
    context.write_bytes(submissions.context_bytes(answers))
    prepared = prepare(context, source, ref / "out", config="sol-medium", cap="20")
    return result, cpos_launch._lookup_lines(prepared, "default", (), os.environ)


def test_a_public_case_summary_states_that_lookup_is_on(layout, tmp_path, monkeypatch):
    result, launcher = lookup_of(layout, tmp_path, "public", monkeypatch)
    assert result["error"] == ""
    assert result["lookup"] == list(launcher)  # the launcher's own lines, not a second rule
    assert result["lookup"][0].startswith(
        "Lookup:   on: CP-DR and CP-NEWS may fetch allowlisted public pages"
    )


def test_a_private_case_summary_states_that_lookup_is_on(layout, tmp_path, monkeypatch):
    result, launcher = lookup_of(layout, tmp_path, "private", monkeypatch)
    assert result["error"] == ""
    assert result["lookup"] == list(launcher)
    assert result["lookup"][0] == (
        "Lookup:   on: CP-DR and CP-NEWS may fetch allowlisted public pages and SEC EDGAR "
        "(private case default)"
    )


def test_a_synthetic_case_summary_states_that_lookup_is_off(layout, tmp_path, monkeypatch):
    result, launcher = lookup_of(layout, tmp_path, "synthetic", monkeypatch)
    assert result["error"] == ""
    assert result["lookup"] == list(launcher)
    assert result["lookup"] == [
        "Lookup:   off: synthetic case for CP-DR and CP-NEWS (default); --web-lookup on forces it"
    ]


def test_the_summary_names_a_missing_sec_contact_but_never_its_value(layout, tmp_path, monkeypatch):
    marker = "marker-contact-string"
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    ok, _ = lookup_of(layout, tmp_path / "a", "public", monkeypatch, agent=marker)
    assert len(ok["lookup"]) == 1 and marker not in json.dumps(ok)  # usable: nothing to refuse
    bad, launcher = lookup_of(
        layout, tmp_path / "b", "public", monkeypatch, agent=marker + "\u00e9"
    )
    assert bad["lookup"][1].startswith("SEC:      sec.gov lookups will be refused")
    assert list(launcher) == bad["lookup"]
    assert marker not in json.dumps(bad)


def test_a_summary_with_no_research_module_states_no_lookup(layout, tmp_path, monkeypatch):
    monkeypatch.delenv(SEC_AGENT, raising=False)
    sid, _ = upload_issuer(layout, tmp_path)
    result = summary(layout, sid, answers_for(tmp_path, modules=["CP-0", "CP-1"]))
    assert result["error"] == "" and "CP-DR" not in result["modules"]
    assert result["lookup"] == []


def test_the_summary_says_whether_cp8_will_run_and_against_which_earlier_run(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    first = summary(layout, sid, answers_for(tmp_path))
    assert first["error"] == ""
    assert first["changes"] == "no eligible earlier run"
    assert first["prior"] is None
    assert "CP-8" not in first["modules"]
    # An earlier listed run of the same issuer and pathway, in the launcher's own runs folder.
    make_run(layout.engine, "prior-1", as_of="2024-12-31", pathway="covenant_refinancing")
    second = summary(layout, sid, answers_for(tmp_path))
    assert second["error"] == ""
    assert second["modules"][-1] == "CP-8"
    assert second["modules"][:-1] == first["modules"]
    assert second["changes"] == (
        "CP-8 compares with the covenant_refinancing run as of 2024-12-31 "
        "(prior-1; earlier format, earlier methods)"
    )
    # The approval names the earlier run (id, as-of, pathway) and binds it with the answers and
    # files; the earlier run is only read.
    assert second["prior"] == {
        "id": "prior-1",
        "as_of": "2024-12-31",
        "pathway": "covenant_refinancing",
    }
    approved_preset = tuple(m for m in second["modules"] if m != "CP-8") + ("CP-MODEL",)
    assert second["preset_modules"] == list(approved_preset)
    assert second["digest"] == submissions.bound(
        digest(layout, sid, answers_for(tmp_path), preset_modules=approved_preset),
        second["prior_choice"],
    )
    assert second["digest"] != first["digest"]
    assert second["prior_choice"].startswith("history:")
    assert submissions.issued_prior(layout, sid) == second["prior_choice"]
    assert submissions.issued(layout, sid) == second["digest"]
    assert sorted(p.name for p in (layout.engine / "runs").iterdir()) == ["prior-1"]


def test_the_summary_carries_the_model_and_effort_it_was_made_for(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    default = summary(layout, sid, answers_for(tmp_path))
    high = summary(layout, sid, answers_for(tmp_path, level="advanced", effort="high"))
    assert default["error"] == "" and high["error"] == "", (default.get("error"), high.get("error"))
    assert (default["model"], default["effort"]) == ("gpt", "balanced")
    assert (high["model"], high["effort"]) == ("gpt", "high")


def test_the_summary_checks_the_cap_as_the_standing_ruling_will_run_it(
    layout, tmp_path, monkeypatch
):
    sid, _ = upload_issuer(layout, tmp_path)
    seen = []

    def watching(*args, **kwargs):
        seen.append(kwargs["web_search"])
        return prepare(*args, **kwargs)

    monkeypatch.setattr(submissions, "prepare", watching)
    assert summary(layout, sid, answers_for(tmp_path))["error"] == ""
    assert seen == [False]  # Native Copilot search is unavailable pending qualification.


def test_a_claude_summary_checks_the_cap_with_web_search_off(layout, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "present")
    sid, _ = upload_issuer(layout, tmp_path)
    seen = []

    def watching(*args, **kwargs):
        seen.append((kwargs["config"], kwargs["web_search"]))
        return prepare(*args, **kwargs)

    monkeypatch.setattr(submissions, "prepare", watching)
    answers = answers_for(tmp_path, level="advanced", model="claude")
    assert summary(layout, sid, answers)["error"] == ""
    assert seen == [("copilot-opus-medium", False)]


def test_the_summary_is_for_the_module_list_the_digest_covers(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    s = summary(
        layout,
        sid,
        answers_for(tmp_path, modules=["CP-0", "CP-1"]),
    )
    assert s["error"] == ""
    assert "CP-5" not in s["modules"] and "CP-1" in s["modules"]


def test_a_refused_context_or_folder_comes_back_as_the_error_with_no_digest(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    bad = answers_for(tmp_path)
    bad["context"] = {"schema": "nonsense"}
    s = summary(layout, sid, bad)
    assert s["error"] and "digest" not in s
    empty = new(layout)
    s = summary(layout, empty, answers_for(tmp_path))
    assert s["error"] and "digest" not in s


def test_the_digest_changes_with_a_file_the_context_the_modules_or_the_turns_only(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    base = answers_for(tmp_path)
    first = digest(layout, sid, base)
    assert len(first) == 64
    assert (
        digest(layout, sid, answers_for(tmp_path, level="advanced", submitted_by="Xan T")) == first
    )
    assert digest(layout, sid, answers_for(tmp_path, max_turns=40)) != first
    assert digest(layout, sid, answers_for(tmp_path, modules=["CP-0"])) != first
    changed = answers_for(tmp_path)
    changed["context"]["identity"]["issuer_name"] = "Other"
    assert digest(layout, sid, changed) != first
    put(layout, sid, "annual.txt", b"Net sales were 101.")
    after_edit = digest(layout, sid, base)
    assert after_edit != first
    put(layout, sid, "extra.txt")
    assert digest(layout, sid, base) != after_edit
    remove_file(layout, sid, "extra.txt")
    assert digest(layout, sid, base) == after_edit
    put(layout, sid, "same-bytes-a.txt", b"same")
    before_rename = digest(layout, sid, base)
    remove_file(layout, sid, "same-bytes-a.txt")
    put(layout, sid, "same-bytes-b.txt", b"same")  # the same bytes under another name
    assert digest(layout, sid, base) != before_rename


def test_the_summary_leaves_no_run_folder_and_no_temporary_file(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    before = sorted(p.relative_to(layout.root).as_posix() for p in layout.root.rglob("*"))
    assert summary(layout, sid, answers_for(tmp_path))["error"] == ""
    bad = answers_for(tmp_path)
    bad["context"] = {}
    assert summary(layout, sid, bad)["error"]
    after = sorted(p.relative_to(layout.root).as_posix() for p in layout.root.rglob("*"))
    assert after == before


def test_stale_uploads_are_swept_and_fresh_ones_kept(layout):
    old, fresh = new(layout), new(layout)
    put(layout, old, "a.txt")
    now = (layout.uploads / old).stat().st_mtime + STALE_SECONDS + 10
    os.utime(layout.uploads / fresh, (now, now))
    stray = layout.uploads / "not-a-submission"
    stray.mkdir()
    sweep(layout, now)
    assert not (layout.uploads / old).exists()
    assert (layout.uploads / fresh).is_dir()
    assert stray.is_dir()


# ---- review round 1 ----


def test_a_file_landing_while_the_summary_is_made_gives_no_digest(layout, tmp_path, monkeypatch):
    sid, _ = upload_issuer(layout, tmp_path)
    real = submissions.prepare

    def racing(*args, **kwargs):
        out = real(*args, **kwargs)
        put(layout, sid, "late.txt", b"late")
        return out

    monkeypatch.setattr(submissions, "prepare", racing)
    got = summary(layout, sid, answers_for(tmp_path))
    assert "digest" not in got
    assert got["error"] == (
        "the documents changed while the summary was being made; open the summary again"
    )


@pytest.mark.parametrize(
    "change",
    [
        {"modules": ["NOPE"]},
        {"modules": [1]},
        {"modules": None},
        {"modules": ["CP-0"] * 41},
        {"modules": ["x" * 13]},
        {"context": [1]},
        {"max_turns": "32"},
        {"max_turns": True},
        {"max_turns": 0},
        {"max_turns": 65},
        {"level": "expert"},
        {"submitted_by": 5},
        {"submitted_by": "x" * 81},
        {"submitted_by": ""},
        {"submitted_by": "Eric"},
        {"submitted_by": "Eric Garcia"},
        {"submitted_by": "Eric g"},
        {"submitted_by": "Eric MGH"},
        {"submitted_by": "Eric M G"},
        {"submitted_by": "Eric  G"},
        {"submitted_by": " Eric G"},
        {"submitted_by": "Eric G "},
        {"submitted_by": "Er1c G"},
        {"submitted_by": "-Eric G"},
        {"submitted_by": "Eric G\n"},
        {"newest_document_date": None},
        {"newest_document_date": "20261118"},
        {"newest_document_date": "2026-02-29"},
    ],
)
def test_hostile_answers_are_refusals_not_exceptions(layout, tmp_path, change):
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path, **change)
    got = summary(layout, sid, answers)
    assert got["error"] and "digest" not in got
    if change != {"modules": ["NOPE"]}:  # a well-formed name the launcher refuses, not the shape
        with pytest.raises(Refused):
            digest(layout, sid, answers)
    assert list(layout.state.iterdir()) == []


def test_answers_need_exactly_the_seven_keys(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    extra = {**answers, "more": 1}
    missing = {k: v for k, v in answers.items() if k != "level"}
    no_model = {k: v for k, v in answers.items() if k != "model"}
    no_effort = {k: v for k, v in answers.items() if k != "effort"}
    for bad in (extra, missing, no_model, no_effort, "x", None):
        with pytest.raises(Refused):
            digest(layout, sid, bad)  # type: ignore[arg-type]


def test_a_lone_surrogate_in_the_context_is_a_refusal(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    answers["context"]["identity"]["issuer_name"] = "\ud800"
    with pytest.raises(Refused):
        submissions.context_bytes(answers)
    got = summary(layout, sid, answers)
    assert got["error"] and "digest" not in got
    with pytest.raises(Refused):
        digest(layout, sid, answers)


def test_there_is_a_ceiling_on_unfinished_submissions(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 3)
    for _ in range(3):
        new(layout)
    with pytest.raises(Refused, match="too many unfinished submissions"):
        new(layout)
    assert len(list(layout.uploads.iterdir())) == 3


def test_a_sealed_submission_is_not_an_open_one(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    submissions.seal(layout, sid)
    assert new(layout)


def test_the_store_total_is_held_across_submissions(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_STORE", 10)
    one, two = new(layout), new(layout)
    put(layout, one, "a.txt", b"123456")
    with pytest.raises(Refused, match="stor"):
        put(layout, two, "b.txt", b"12345")  # 11 > 10 over both
    put(layout, two, "b.txt", b"1234")
    put(layout, one, "a.txt", b"1")  # a replacement frees the old bytes
    assert not [p for p in (layout.uploads / two).iterdir() if p.name != "files"]


def test_a_refused_upload_leaves_no_reservation_entry(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_TOTAL", 3)
    sid = new(layout)
    with pytest.raises(Refused):
        put(layout, sid, "a.txt", b"abcd")
    assert sid not in submissions._PENDING


def test_summaries_run_one_at_a_time(layout, tmp_path, monkeypatch):
    sid, _ = upload_issuer(layout, tmp_path)
    real = submissions.prepare
    state = {"now": 0, "peak": 0}
    guard = threading.Lock()

    def counting(*args, **kwargs):
        with guard:
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
        try:
            return real(*args, **kwargs)
        finally:
            with guard:
                state["now"] -= 1

    monkeypatch.setattr(submissions, "prepare", counting)
    answers = answers_for(tmp_path)
    threads = [
        threading.Thread(
            target=summary,
            args=(layout, sid, answers),
        )
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert state["peak"] == 1


def _failing_rmtree(path, *args, **kwargs):
    raise PermissionError(13, "held open", str(path))


def test_a_failed_summary_cleanup_is_logged_and_the_result_stands(
    layout, tmp_path, monkeypatch, caplog
):
    sid, _ = upload_issuer(layout, tmp_path)
    monkeypatch.setattr(submissions.shutil, "rmtree", _failing_rmtree)
    with caplog.at_level(logging.WARNING, logger=submissions.log.name):
        got = summary(layout, sid, answers_for(tmp_path))
    assert got["error"] == "" and got["digest"]
    left = [p for p in layout.state.iterdir() if p.name.startswith("summary-")]
    assert len(left) == 1
    assert any(left[0].name in r.getMessage() for r in caplog.records)
    monkeypatch.undo()
    old = left[0].stat().st_mtime - STALE_SECONDS - 10
    os.utime(left[0], (old, old))
    sweep(layout, left[0].stat().st_mtime + STALE_SECONDS + 100)
    assert not left[0].exists()  # the sweep retries a leftover


def test_a_failed_sweep_removal_is_logged_and_the_sweep_goes_on(layout, monkeypatch, caplog):
    old, other = new(layout), new(layout)
    now = (layout.uploads / old).stat().st_mtime + STALE_SECONDS + 10
    monkeypatch.setattr(submissions.shutil, "rmtree", _failing_rmtree)
    with caplog.at_level(logging.WARNING, logger=submissions.log.name):
        sweep(layout, now)
    assert (layout.uploads / old).exists() and (layout.uploads / other).exists()
    assert any(old in r.getMessage() for r in caplog.records)
    assert any(other in r.getMessage() for r in caplog.records)


# seal


def test_seal_freezes_the_uploads_and_unseal_restores_them(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    before = digest(layout, sid, answers)
    sealed = submissions.seal(layout, sid)
    assert sealed == layout.uploads / sid / "sealed" and sealed.is_dir()
    assert not (layout.uploads / sid / "files").exists()
    assert files_folder(layout, sid) == sealed
    assert submissions.seal(layout, sid) == sealed  # again: the same folder
    assert digest(layout, sid, answers) == before
    assert reading(layout, sid)["documents"]
    got = summary(layout, sid, answers)
    assert got["error"] == ""
    pin = tuple(got["preset_modules"])
    assert got["digest"] == submissions.bound(
        digest(layout, sid, answers, preset_modules=pin), "none"
    )
    for call in (
        lambda: put(layout, sid, "new.txt"),
        lambda: remove_file(layout, sid, "annual.txt"),
    ):
        with pytest.raises(Refused, match="has been submitted"):
            call()
    submissions.unseal(layout, sid)
    assert files_folder(layout, sid) == layout.uploads / sid / "files"
    assert digest(layout, sid, answers) == before
    put(layout, sid, "new.txt")
    submissions.unseal(layout, sid)  # not sealed: nothing happens


def test_seal_is_refused_while_an_upload_is_in_flight(layout):
    sid = new(layout)
    started, release = threading.Event(), threading.Event()

    class Held(io.RawIOBase):
        def readable(self) -> bool:
            return True

        def read(self, size: int = -1) -> bytes:
            started.set()
            assert release.wait(10)
            return b"abc"

    thread = threading.Thread(target=lambda: add_file(layout, sid, "a.txt", Held(), 3))
    thread.start()
    assert started.wait(10)
    with pytest.raises(Refused, match="upload is still in progress"):
        submissions.seal(layout, sid)
    release.set()
    thread.join()
    assert (files_folder(layout, sid) / "a.txt").read_bytes() == b"abc"
    submissions.seal(layout, sid)


def test_an_upload_that_meets_the_seal_is_refused_and_leaves_nothing(layout, monkeypatch):
    sid = new(layout)
    real = submissions._parts

    def sealing(name):
        submissions.seal(layout, sid)  # the seal lands after the upload began
        return real(name)

    monkeypatch.setattr(submissions, "_parts", sealing)
    with pytest.raises(Refused, match="has been submitted"):
        put(layout, sid, "late.txt")
    assert list((layout.uploads / sid / "sealed").iterdir()) == []
    assert [p.name for p in (layout.uploads / sid).iterdir()] == ["sealed"]
    assert sid not in submissions._PENDING


# ride-alongs


def test_a_link_inside_the_files_folder_is_not_followed(layout, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "y.pdf").write_bytes(b"victim")
    (outside / "secret.txt").write_bytes(b"secret")
    sid = new(layout)
    files = files_folder(layout, sid)
    os.symlink(outside, files / "sub")
    with pytest.raises(Refused):
        put(layout, sid, "sub/x.pdf")
    with pytest.raises(Refused):
        remove_file(layout, sid, "sub/y.pdf")
    assert sorted(p.name for p in outside.iterdir()) == ["secret.txt", "y.pdf"]
    os.unlink(files / "sub")
    os.symlink(outside / "secret.txt", files / "leak.txt")
    with pytest.raises(Refused):
        digest(layout, sid, answers_for(tmp_path))
    got = reading(layout, sid)
    assert got["error"] and got["documents"] == []


def test_a_files_folder_that_is_a_link_is_an_unknown_submission(layout, tmp_path):
    sid = new(layout)
    real = layout.uploads / sid / "files"
    real.rmdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    os.symlink(elsewhere, real)
    with pytest.raises(Refused):
        files_folder(layout, sid)
    with pytest.raises(Refused):
        put(layout, sid, "a.txt")


def test_a_name_with_a_lone_surrogate_is_refused_and_leaves_nothing(layout):
    sid = new(layout)
    for name in ("\ud800.pdf", "\udc80.pdf", "d\ud800/x.pdf"):
        with pytest.raises(Refused):
            put(layout, sid, name)
        with pytest.raises(Refused):
            remove_file(layout, sid, name)
    assert list(files_folder(layout, sid).iterdir()) == []
    assert [p.name for p in (layout.uploads / sid).iterdir()] == ["files"]


def test_a_remove_cannot_run_inside_an_upload_into_the_same_folder(layout, monkeypatch):
    sid = new(layout)
    put(layout, sid, "d/one.pdf")
    real = os.replace
    held: list[threading.Thread] = []

    def remover() -> None:
        remove_file(layout, sid, "d/one.pdf")

    def slow_replace(src, dst):
        if str(dst).endswith("two.pdf"):
            thread = threading.Thread(target=remover)
            thread.start()
            thread.join(0.3)
            assert thread.is_alive()  # the lock holds the remove off until the upload is placed
            held.append(thread)
        return real(src, dst)

    monkeypatch.setattr(submissions.os, "replace", slow_replace)
    put(layout, sid, "d/two.pdf")
    held[0].join(10)
    assert sorted(p.name for p in (files_folder(layout, sid) / "d").iterdir()) == ["two.pdf"]


def test_two_removes_of_one_name_give_one_refusal(layout):
    sid = new(layout)
    put(layout, sid, "x.pdf")
    results: list[str] = []

    def work() -> None:
        try:
            remove_file(layout, sid, "x.pdf")
            results.append("ok")
        except Refused:
            results.append("refused")

    threads = [threading.Thread(target=work) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ok"] + ["refused"] * 5


def test_the_sweep_leaves_a_submission_with_an_upload_in_flight(layout):
    sid = new(layout)
    started, release = threading.Event(), threading.Event()

    class Held(io.RawIOBase):
        def readable(self) -> bool:
            return True

        def read(self, size: int = -1) -> bytes:
            started.set()
            assert release.wait(10)
            return b"abc"

    result: list[object] = []

    def up() -> None:
        try:
            result.append(add_file(layout, sid, "big.pdf", Held(), 3))
        except (Refused, OSError) as error:
            result.append(error)

    thread = threading.Thread(target=up)
    thread.start()
    assert started.wait(10)
    now = (layout.uploads / sid).stat().st_mtime + STALE_SECONDS + 10
    sweep(layout, now)
    assert (layout.uploads / sid).is_dir()
    release.set()
    thread.join()
    assert result == ["big.pdf"]


def test_a_summary_records_the_digest_it_returns_and_an_error_clears_it(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    assert submissions.issued(layout, sid) == ""
    first = summary(layout, sid, answers_for(tmp_path))
    assert first["error"] == ""
    assert submissions.issued(layout, sid) == first["digest"]
    second = summary(layout, sid, answers_for(tmp_path, max_turns=8))
    assert second["digest"] != first["digest"]
    assert submissions.issued(layout, sid) == second["digest"]  # replaced, not appended
    bad = answers_for(tmp_path)
    bad["context"] = {"schema": "nonsense"}
    assert summary(layout, sid, bad)["error"]
    assert submissions.issued(layout, sid) == ""
    assert not (layout.uploads / sid / "issued").exists()


def test_an_issued_digest_is_not_part_of_the_files_and_survives_the_seal(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    got = summary(layout, sid, answers_for(tmp_path))
    assert "issued" not in os.listdir(files_folder(layout, sid))
    submissions.seal(layout, sid)
    assert submissions.issued(layout, sid) == got["digest"]
    approval = submissions.issued_approval(layout, sid)
    assert got["digest"] == submissions.bound(
        digest(
            layout,
            sid,
            answers_for(tmp_path),
            preset_modules=approval.preset_modules,
        ),
        submissions.issued_prior(layout, sid),
    )


def test_issued_is_refused_for_an_unknown_submission(layout):
    with pytest.raises(Refused):
        submissions.issued(layout, "0" * 32)


# ---- review round 2 ----


def test_what_a_submitted_submission_leaves_behind_is_not_an_open_one(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    submissions.seal(layout, sid)
    os.rename(layout.uploads / sid / "sealed", layout.drops / "run")
    (layout.uploads / sid / "issued").write_text("0" * 64 + "\n")
    assert submissions._open_folders(layout) == []
    assert new(layout)


def test_release_removes_the_leftover_folder_but_never_live_uploads(layout):
    done, live = new(layout), new(layout)
    submissions.seal(layout, done)
    os.rename(layout.uploads / done / "sealed", layout.drops / "run")
    (layout.uploads / done / "issued").write_text("x\n")
    submissions.release(layout, live)  # still has files/: kept
    submissions.release(layout, done)
    submissions.release(layout, "../x")  # not an id: nothing happens
    assert (layout.uploads / live / "files").is_dir()
    assert not (layout.uploads / done).exists()


def test_a_failed_release_is_logged_and_does_not_raise(layout, monkeypatch, caplog):
    sid = new(layout)
    os.rmdir(layout.uploads / sid / "files")
    monkeypatch.setattr(submissions.shutil, "rmtree", _failing_rmtree)
    with caplog.at_level(logging.WARNING, logger=submissions.__name__):
        submissions.release(layout, sid)
    assert "could not remove" in caplog.text


def test_a_sealed_or_files_link_is_an_unknown_submission(layout, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.txt").write_bytes(b"Net sales were 100.")
    sid = new(layout)
    os.symlink(outside, layout.uploads / sid / "sealed")
    for call in (
        lambda: files_folder(layout, sid),
        lambda: submissions.seal(layout, sid),
        lambda: digest(layout, sid, answers_for(tmp_path)),
        lambda: reading(layout, sid),
        lambda: summary(layout, sid, answers_for(tmp_path)),
    ):
        with pytest.raises(Refused, match="unknown submission"):
            call()
    assert not submissions._is_sealed(layout.uploads / sid)
    assert (outside / "a.txt").is_file() and not (outside / "sealed").exists()


def test_a_digest_taken_while_a_seal_renames_the_folder_still_covers_the_files(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    expected = digest(layout, sid, answers)
    real = submissions.files_folder
    calls = []

    def stale(lay, x):
        root = real(lay, x)
        if not calls:  # the first look resolves files/, then the seal lands before the walk
            calls.append(1)
            submissions.seal(lay, x)
        return root

    submissions.files_folder = stale
    try:
        got = digest(layout, sid, answers)
    finally:
        submissions.files_folder = real
    assert got == expected


def test_a_file_that_vanishes_while_the_summary_reads_it_is_the_changed_error(
    layout, tmp_path, monkeypatch
):
    sid, _ = upload_issuer(layout, tmp_path)

    def vanishing(*args, **kwargs):
        remove_file(layout, sid, "annual.txt")
        raise FileNotFoundError(2, "gone")

    monkeypatch.setattr(submissions, "prepare", vanishing)
    got = summary(layout, sid, answers_for(tmp_path))
    assert got == {"error": submissions._CHANGED}
    assert submissions.issued(layout, sid) == ""


def test_a_summary_racing_the_removal_of_its_folder_is_refused_not_an_oserror(
    layout, tmp_path, monkeypatch
):
    """Ported from probe r2_issued_release_race.py (it imports the removed drops module)."""
    sid, _ = upload_issuer(layout, tmp_path)
    real_folder = submissions._folder
    real_summarise = submissions._summarise
    armed = []

    def summarise(*args, **kwargs):
        got = real_summarise(*args, **kwargs)
        armed.append(True)
        return got

    def folder(lay, name):
        got = real_folder(lay, name)
        if armed:  # the scheduler's move and release land between the check and the lock
            shutil.rmtree(got)
        return got

    monkeypatch.setattr(submissions, "_summarise", summarise)
    monkeypatch.setattr(submissions, "_folder", folder)
    with pytest.raises(Refused, match="unknown submission"):
        summary(layout, sid, answers_for(tmp_path))


@pytest.mark.skipif(AS_ROOT, reason="root reads any folder")
def test_an_oserror_while_the_summary_reads_is_logged_not_passed_off_as_a_change(
    layout, tmp_path, caplog
):
    """Ported from probe r2_summary_permission.py (it imports the removed drops module)."""
    sid, _ = upload_issuer(layout, tmp_path)
    victim = next(p for p in files_folder(layout, sid).rglob("*") if p.is_file())
    victim.chmod(0)
    try:
        with caplog.at_level(logging.WARNING, logger=submissions.__name__):
            got = summary(layout, sid, answers_for(tmp_path))
    finally:
        victim.chmod(0o600)
    assert got == {"error": submissions._CHANGED}
    assert "PermissionError" in caplog.text or "Permission denied" in caplog.text


def test_a_failed_temporary_unlink_releases_the_reservation_and_refuses(
    layout, monkeypatch, caplog
):
    sid = new(layout)
    real = Path.unlink

    def failing(self, missing_ok=False):
        if self.name.startswith(".part-") and self.exists():
            raise PermissionError(13, "held open", str(self))
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", failing)
    with caplog.at_level(logging.WARNING, logger=submissions.__name__), pytest.raises(Refused):
        add_file(layout, sid, "a.txt", io.BytesIO(b"ab"), 3)  # cut short: the temp file stays
    assert "temporary upload" in caplog.text
    assert sid not in submissions._PENDING
    monkeypatch.undo()
    submissions.seal(layout, sid)  # not blocked by a leaked reservation


def test_the_servers_path_is_not_in_a_reading_or_summary_error(layout, tmp_path):
    sid = new(layout)
    put(layout, sid, "a.bin", b"\x00\x01 not a document")
    root = str(files_folder(layout, sid))
    seen = [reading(layout, sid)["error"]]
    seen.append(summary(layout, sid, answers_for(tmp_path))["error"])
    assert all(seen), seen
    for text in seen:
        assert root not in text and str(layout.uploads) not in text
    assert any("the uploaded documents" in text for text in seen), seen


def test_the_digest_ignores_a_top_level_context_json_only(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    before = digest(layout, sid, answers)
    (files_folder(layout, sid) / "context.json").write_bytes(b"{}")
    assert digest(layout, sid, answers) == before
    (files_folder(layout, sid) / "sub").mkdir()
    (files_folder(layout, sid) / "sub" / "context.json").write_bytes(b"{}")
    assert digest(layout, sid, answers) != before


def test_the_sweep_keeps_a_submission_it_is_told_to_keep(layout):
    kept, gone = new(layout), new(layout)
    now = (layout.uploads / kept).stat().st_mtime + STALE_SECONDS + 10
    sweep(layout, now, keep={kept})
    assert (layout.uploads / kept).is_dir()
    assert not (layout.uploads / gone).exists()
    sweep(layout, now)
    assert not (layout.uploads / kept).exists()


def test_an_issuer_id_over_the_limit_is_refused_by_the_summary(layout, tmp_path):
    # The folder watcher refused such an ID when it checked a drop; the summary now does.
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    answers["context"]["identity"]["issuer_id"] = "a" * 41
    got = summary(layout, sid, answers)
    assert got["error"] == "issuer_id is 41 characters; use at most 40"
    assert "digest" not in got
    answers["context"]["identity"]["issuer_id"] = "a" * 40
    assert summary(layout, sid, answers)["error"] == ""


@pytest.mark.parametrize("model", ["gpt", "claude"])
@pytest.mark.parametrize("effort", ["fast", "balanced", "high"])
def test_advanced_accepts_every_model_and_effort(tmp_path, model, effort):
    answers = answers_for(tmp_path, level="advanced", model=model, effort=effort)
    assert submissions.validated(answers)["model"] == model
    assert submissions.validated(answers)["effort"] == effort


@pytest.mark.parametrize("level", ["basic", "standard"])
def test_the_default_model_and_effort_are_accepted_below_advanced(tmp_path, level):
    answers = answers_for(tmp_path, level=level, model="gpt", effort="balanced")
    assert submissions.validated(answers) == answers


@pytest.mark.parametrize("level", ["basic", "standard"])
@pytest.mark.parametrize(
    "change",
    [
        {"model": "claude"},
        {"effort": "fast"},
        {"effort": "high"},
        {"model": "claude", "effort": "high"},
    ],
)
def test_a_model_or_effort_other_than_the_default_needs_advanced(tmp_path, level, change):
    with pytest.raises(Refused, match="can be changed only at the Advanced level"):
        submissions.validated(answers_for(tmp_path, level=level, **change))


@pytest.mark.parametrize(
    "change",
    [
        {"model": "gemini"},
        {"model": ""},
        {"model": None},
        {"model": ["gpt"]},
        {"effort": "medium"},
        {"effort": "max"},
        {"effort": 3},
        {"effort": None},
    ],
)
def test_an_unknown_model_or_effort_is_refused_even_at_advanced(tmp_path, change):
    with pytest.raises(Refused, match=r"model is one of gpt, claude|effort is one of fast"):
        submissions.validated(answers_for(tmp_path, level="advanced", **change))


@pytest.mark.parametrize(("model", "effort"), [("luna", "xhigh"), ("claude", "fast")])
def test_advanced_prepares_offline_without_a_seat(layout, tmp_path, monkeypatch, model, effort):
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path, level="advanced", model=model, effort=effort)
    monkeypatch.delenv("COPILOT_GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("COPILOT_USE_GH_LOGIN", raising=False)
    got = summary(layout, sid, answers)
    assert got["error"] == "" and got["digest"]
    assert (got["model"], got["effort"]) == (model, effort)


@pytest.mark.parametrize(("model", "effort"), [("luna", "balanced"), ("gpt", "xhigh")])
def test_a_known_effort_for_the_wrong_model_is_refused(tmp_path, model, effort):
    with pytest.raises(Refused, match="does not offer that reasoning effort"):
        submissions.validated(answers_for(tmp_path, level="advanced", model=model, effort=effort))


def test_the_digest_covers_the_model_and_effort(layout, tmp_path):
    sid, _ = upload_issuer(layout, tmp_path)
    base = digest(layout, sid, answers_for(tmp_path, level="advanced"))
    assert base != digest(layout, sid, answers_for(tmp_path, level="advanced", effort="high"))
    assert base != digest(layout, sid, answers_for(tmp_path, level="advanced", model="claude"))


def _source(tmp_path: Path, **files: bytes) -> Path:
    """A finished run's source folder: the named files and a context.json."""
    src = tmp_path / "source"
    src.mkdir(exist_ok=True)
    (src / "context.json").write_text("{}")
    for name, data in files.items():
        target = src / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return src


def _held(layout: Layout, sid: str) -> dict[str, int]:
    return submissions.listing(files_folder(layout, sid))


def test_carry_copies_every_file_but_the_context(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"one", "sub/b.txt": b"two"})
    sid = new(layout)
    assert submissions.carry(layout, sid, src) == {"carried": ["a.txt", "sub/b.txt"], "kept": []}
    assert submissions.listing(files_folder(layout, sid)) == {"a.txt": 3, "sub/b.txt": 3}
    assert submissions.listing(src) == {"a.txt": 3, "sub/b.txt": 3}


def test_carry_keeps_a_name_already_stored(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"theirs", "c.txt": b"new"})
    sid = new(layout)
    put(layout, sid, "a.txt", b"mine")
    assert submissions.carry(layout, sid, src) == {"carried": ["c.txt"], "kept": ["a.txt"]}
    assert (files_folder(layout, sid) / "a.txt").read_bytes() == b"mine"
    assert (files_folder(layout, sid) / "c.txt").read_bytes() == b"new"


def test_a_carry_over_a_limit_copies_nothing(layout, tmp_path, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_FILES", 2)
    src = _source(tmp_path, **{"a.txt": b"1", "b.txt": b"2", "c.txt": b"3"})
    sid = new(layout)
    with pytest.raises(Refused, match="more than 2 files"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}
    monkeypatch.undo()
    monkeypatch.setattr(submissions, "MAX_TOTAL", 4)
    src = _source(tmp_path, **{"a.txt": b"123", "b.txt": b"456"})
    (src / "c.txt").unlink()
    with pytest.raises(Refused, match="in total"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


def test_a_carry_of_one_file_over_the_file_limit_copies_nothing(layout, tmp_path, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_FILE", 2)
    src = _source(tmp_path, **{"a.txt": b"1", "b.txt": b"123"})
    sid = new(layout)
    with pytest.raises(Refused, match="a file is at most"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


def test_a_carry_from_a_folder_holding_a_link_copies_nothing(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"one"})
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    (src / "z.txt").symlink_to(outside)
    sid = new(layout)
    with pytest.raises(Refused, match="is a link"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


def test_a_carry_into_a_sealed_submission_is_refused(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"one"})
    sid = new(layout)
    submissions.seal(layout, sid)
    with pytest.raises(Refused, match="^this submission has been submitted$"):
        submissions.carry(layout, sid, src)


def test_a_failed_copy_removes_what_the_carry_added(layout, tmp_path, monkeypatch):
    src = _source(tmp_path, **{"a.txt": b"one", "b.txt": b"two"})
    sid = new(layout)
    put(layout, sid, "keep.txt", b"mine")
    real = submissions.add_file

    def failing(lay, s, name, body, length):
        if name == "b.txt":
            raise Refused("boom")
        return real(lay, s, name, body, length)

    monkeypatch.setattr(submissions, "add_file", failing)
    with pytest.raises(Refused, match="boom"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {"keep.txt": 4}


def test_the_digest_of_carried_files_equals_the_digest_of_the_same_files_uploaded(layout, tmp_path):
    files = {"a.txt": b"one", "sub/b.txt": b"two"}
    src = _source(tmp_path, **files)
    sid_a, sid_b = new(layout), new(layout)
    submissions.carry(layout, sid_a, src)
    for name, data in files.items():
        put(layout, sid_b, name, data)
    answers = answers_for(tmp_path)
    assert digest(layout, sid_a, answers) == digest(layout, sid_b, answers)


def _case_insensitive(folder: Path) -> bool:
    probe = folder / "CaSeProbe"
    probe.write_text("x")
    try:
        return (folder / "caseprobe").exists()
    finally:
        probe.unlink()


def test_a_name_that_sanitises_to_a_stored_name_is_kept_not_replaced(layout, tmp_path):
    sid = new(layout)
    put(layout, sid, "a b.txt", b"mine")
    src = _source(tmp_path, **{"a  b.txt": b"theirs", "a:b.txt": b"also"})
    got = submissions.carry(layout, sid, src)
    assert got == {"carried": [], "kept": ["a b.txt"]}  # one name, however many sources map to it
    assert (files_folder(layout, sid) / "a b.txt").read_bytes() == b"mine"


def test_two_source_names_that_sanitise_to_one_copy_only_the_first(layout, tmp_path):
    src = _source(tmp_path, **{"a  b.txt": b"1", "a:b.txt": b"2"})
    sid = new(layout)
    got = submissions.carry(layout, sid, src)
    assert len(got["carried"]) == 1 and len(got["kept"]) == 1
    assert list(_held(layout, sid)) == ["a b.txt"]


def test_a_name_differing_in_case_or_form_is_kept_not_replaced(layout, tmp_path):
    if not _case_insensitive(tmp_path):
        pytest.skip("case-sensitive disk")
    sid = new(layout)
    put(layout, sid, "Report.txt", b"mine")
    put(layout, sid, unicodedata.normalize("NFC", "é.txt"), b"mine")
    src = _source(
        tmp_path, **{"report.txt": b"theirs", unicodedata.normalize("NFD", "é.txt"): b"theirs"}
    )
    submissions.carry(layout, sid, src)
    held = files_folder(layout, sid)
    assert sorted(p.read_bytes() for p in held.iterdir()) == [b"mine", b"mine"]


def test_a_failed_carry_does_not_delete_the_analysts_file(layout, tmp_path, monkeypatch):
    sid = new(layout)
    put(layout, sid, "a b.txt", b"mine")
    src = _source(tmp_path, **{"a  b.txt": b"theirs", "z.txt": b"later"})
    real = submissions.add_file

    def failing(lay, s, name, body, length):
        if name == "z.txt":
            raise Refused("boom")
        return real(lay, s, name, body, length)

    monkeypatch.setattr(submissions, "add_file", failing)
    with pytest.raises(Refused, match="boom"):
        submissions.carry(layout, sid, src)
    assert (files_folder(layout, sid) / "a b.txt").read_bytes() == b"mine"


def test_an_upload_landing_during_the_carry_is_not_replaced(layout, tmp_path, monkeypatch):
    src = _source(tmp_path, **{"a.txt": b"theirs"})
    sid = new(layout)
    real = submissions.add_file

    def racing(lay, s, name, body, length):
        if not isinstance(body, io.BytesIO):
            real(lay, s, "a.txt", io.BytesIO(b"mine"), 4)  # the analyst's upload lands first
        return real(lay, s, name, body, length)

    monkeypatch.setattr(submissions, "add_file", racing)
    assert submissions.carry(layout, sid, src) == {"carried": [], "kept": ["a.txt"]}
    assert (files_folder(layout, sid) / "a.txt").read_bytes() == b"mine"


def test_a_rollback_does_not_delete_an_upload_that_replaced_a_carried_file(
    layout, tmp_path, monkeypatch
):
    src = _source(tmp_path, **{"a.txt": b"theirs", "b.txt": b"later"})
    sid = new(layout)
    real = submissions.add_file

    def racing(lay, s, name, body, length):
        if name == "b.txt":
            real(lay, s, "a.txt", io.BytesIO(b"mine"), 4)  # the analyst re-uploads a.txt
            raise Refused("boom")
        return real(lay, s, name, body, length)

    monkeypatch.setattr(submissions, "add_file", racing)
    with pytest.raises(Refused, match="boom"):
        submissions.carry(layout, sid, src)
    assert (files_folder(layout, sid) / "a.txt").read_bytes() == b"mine"


def _after_listing(monkeypatch, change):
    real = submissions.listing

    def wrapped(source):
        got = real(source)
        if source.name == "source":
            change(source)
        return got

    monkeypatch.setattr(submissions, "listing", wrapped)


def _nothing_secret_copied(layout, sid):
    held = files_folder(layout, sid)
    assert b"SECRET" not in [p.read_bytes() for p in held.rglob("*") if p.is_file()]


def test_a_file_link_swapped_in_after_the_listing_is_not_followed(layout, tmp_path, monkeypatch):
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"SECRET")
    src = _source(tmp_path, **{"a.txt": b"public"})

    def swap(source):
        (source / "a.txt").unlink()
        (source / "a.txt").symlink_to(secret)

    _after_listing(monkeypatch, swap)
    sid = new(layout)
    with pytest.raises(Refused):
        submissions.carry(layout, sid, src)
    _nothing_secret_copied(layout, sid)


def test_a_folder_link_swapped_in_after_the_listing_is_not_followed(layout, tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "b.txt").write_bytes(b"SECRET")
    src = _source(tmp_path, **{"sub/b.txt": b"public"})

    def swap(source):
        (source / "sub" / "b.txt").unlink()
        (source / "sub").rmdir()
        (source / "sub").symlink_to(outside, target_is_directory=True)

    _after_listing(monkeypatch, swap)
    sid = new(layout)
    with pytest.raises(Refused):
        submissions.carry(layout, sid, src)
    _nothing_secret_copied(layout, sid)


def test_a_file_that_grew_after_the_listing_is_refused(layout, tmp_path, monkeypatch):
    src = _source(tmp_path, **{"a.txt": b"Net sales were 100"})

    def grow(source):
        with (source / "a.txt").open("ab") as out:
            out.write(b"0 million")

    _after_listing(monkeypatch, grow)
    sid = new(layout)
    with pytest.raises(Refused, match="changed"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


def test_a_hard_link_to_a_file_outside_is_refused(layout, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"SECRET")
    src = _source(tmp_path)
    os.link(secret, src / "a.txt")
    sid = new(layout)
    with pytest.raises(Refused):
        submissions.carry(layout, sid, src)
    _nothing_secret_copied(layout, sid)


def test_a_source_folder_that_is_itself_a_link_is_refused(layout, tmp_path):
    real = _source(tmp_path, **{"a.txt": b"SECRET"})
    linked = tmp_path / "linked"
    linked.symlink_to(real, target_is_directory=True)
    sid = new(layout)
    with pytest.raises(Refused):
        submissions.carry(layout, sid, linked)
    _nothing_secret_copied(layout, sid)


def test_open_regular_does_not_wait_on_a_fifo(tmp_path):
    fifo = tmp_path / "z.txt"
    os.mkfifo(fifo)
    outcome: list[str] = []

    def attempt() -> None:
        try:
            submissions.open_regular(fifo)
        except Refused:
            outcome.append("refused")

    worker = threading.Thread(target=attempt, daemon=True)
    worker.start()
    worker.join(5)
    held = worker.is_alive()
    if held:  # release the blocked open so the thread ends
        os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
        worker.join(5)
    assert not held and outcome == ["refused"]


@pytest.mark.skipif(AS_ROOT, reason="root reads any folder")
def test_a_carry_from_a_folder_with_an_unreadable_subfolder_is_refused(layout, tmp_path):
    src = tmp_path / "run"
    (src / "q3").mkdir(parents=True)
    (src / "a.txt").write_bytes(b"a")
    (src / "q3" / "b.txt").write_bytes(b"b")
    (src / "q3").chmod(0)
    sid = new(layout)
    try:
        with pytest.raises(Refused, match="q3") as refused:
            submissions.carry(layout, sid, src)
        with pytest.raises(Refused, match="q3"):
            submissions.listing(src)
    finally:
        (src / "q3").chmod(0o700)
    assert str(tmp_path) not in str(refused.value)
    assert not any(files_folder(layout, sid).iterdir())


def test_a_carry_leaves_out_hidden_names_and_does_not_count_them(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"one", ".DS_Store": b"\x00", "q/.hidden/b.txt": b"two"})
    assert submissions.listing(src) == {"a.txt": 3}
    sid = new(layout)
    assert submissions.carry(layout, sid, src) == {"carried": ["a.txt"], "kept": []}
    assert submissions.listing(files_folder(layout, sid)) == {"a.txt": 3}


def test_listing_refuses_on_any_walk_error_but_the_stored_walk_forgives_a_vanished_folder(
    tmp_path, monkeypatch
):
    src = _source(tmp_path, **{"a.txt": b"one"})
    real = os.walk

    def walk(top, followlinks=False, onerror=None):
        if onerror:
            onerror(FileNotFoundError(2, "gone", str(Path(top) / "q3")))
        return real(top, followlinks=followlinks, onerror=onerror)

    monkeypatch.setattr(submissions.os, "walk", walk)
    with pytest.raises(Refused, match="q3") as refused:
        submissions.listing(src)
    assert str(tmp_path) not in str(refused.value)
    assert submissions._stored(src, strict=True) == {"a.txt": 3, "context.json": 2}


def test_open_regular_opens_through_platform_io_and_a_carried_handle_never_replaces(
    layout, tmp_path, monkeypatch
):
    seen: list[int] = []
    real = submissions.regular_open

    def spy(path, options, *rest):
        seen.append(options)
        return real(path, options, *rest)

    monkeypatch.setattr(submissions, "regular_open", spy)
    src = _source(tmp_path, **{"a.txt": b"one"})
    with submissions.open_regular(src / "a.txt", 3) as handle:
        assert handle.read() == b"one"
    assert seen and seen[0] & os.O_NONBLOCK
    sid = new(layout)
    put(layout, sid, "a.txt", b"mine")
    with (
        submissions.open_regular(src / "a.txt", 3) as handle,
        pytest.raises(Refused, match="already stored"),
    ):
        submissions.add_file(layout, sid, "a.txt", handle, 3)
    assert (files_folder(layout, sid) / "a.txt").read_bytes() == b"mine"


def test_two_submissions_carrying_from_one_run_both_end_with_the_runs_files(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"one", "sub/b.txt": b"two"})
    first, second = new(layout), new(layout)
    for sid in (first, second):
        assert submissions.carry(layout, sid, src)["carried"] == ["a.txt", "sub/b.txt"]
    assert _held(layout, first) == _held(layout, second) == {"a.txt": 3, "sub/b.txt": 3}
    assert submissions.listing(src) == {
        "a.txt": 3,
        "sub/b.txt": 3,
    }  # the earlier run's own files stay


@pytest.mark.parametrize(
    "name",
    ["Eric G", "Eric MG", "Jo L", "Anne-Marie D", "D'Arcy OB", "D\u2019Arcy O", "Zo\u00eb \u00c9"],
)
def test_an_analyst_name_is_a_first_name_and_one_or_two_initials(tmp_path, name):
    assert submissions.validated(answers_for(tmp_path, submitted_by=name))["submitted_by"] == name


def test_a_refused_analyst_name_says_the_form_to_use(tmp_path):
    with pytest.raises(Refused, match="for example Eric G, or two initials, for example Eric MG"):
        submissions.validated(answers_for(tmp_path, submitted_by="Eric Garcia"))


def web_search_of(layout, tmp_path, kind, monkeypatch, **change):
    """The summary's ``web_search`` for a ``kind`` case under ``change``."""
    monkeypatch.delenv(SEC_AGENT, raising=False)
    sid, _ = upload_issuer(layout, tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "present")
    answers = answers_for(tmp_path, **change)
    answers["context"]["run"]["case_kind"] = kind  # type: ignore[index]
    result = summary(layout, sid, answers)
    assert result["error"] == ""
    return result["web_search"]


def test_a_private_gpt_run_with_the_research_module_has_no_hosted_search(
    layout, tmp_path, monkeypatch
):
    assert web_search_of(layout, tmp_path, "private", monkeypatch) is False


def test_a_public_gpt_run_with_the_research_module_has_no_hosted_search(
    layout, tmp_path, monkeypatch
):
    assert web_search_of(layout, tmp_path, "public", monkeypatch) is False


def test_a_synthetic_case_summary_states_no_web_search(layout, tmp_path, monkeypatch):
    assert web_search_of(layout, tmp_path, "synthetic", monkeypatch) is False


def test_a_claude_run_summary_states_no_web_search(layout, tmp_path, monkeypatch):
    assert (
        web_search_of(layout, tmp_path, "private", monkeypatch, level="advanced", model="claude")
        is False
    )


def test_a_run_without_the_research_module_states_no_web_search(layout, tmp_path, monkeypatch):
    assert (
        web_search_of(layout, tmp_path, "private", monkeypatch, modules=["CP-0", "CP-1"]) is False
    )


@pytest.mark.parametrize(
    ("case", "on"),
    [
        (("public", {}), True),
        (("public", {"level": "advanced", "model": "claude"}), True),  # on any model
        (("private", {}), True),
        (("synthetic", {}), False),
        (("public", {"modules": ["CP-0", "CP-1"]}), False),  # the research module left out
    ],
)
def test_the_summary_says_whether_the_research_module_will_use_its_lookup(
    layout, tmp_path, monkeypatch, case, on
):
    """``web_lookup`` is what the review's Yahoo statement shows on: true exactly when the run
    Submit starts gives the research module its lookup tools, as the launcher's own line says."""
    kind, change = case
    monkeypatch.delenv(SEC_AGENT, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "present")
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path, **change)
    answers["context"]["run"]["case_kind"] = kind  # type: ignore[index]
    result = summary(layout, sid, answers)
    assert result["error"] == ""
    assert result["web_lookup"] is on
    assert any(line.startswith("Lookup:   on") for line in result["lookup"]) is on


def test_the_summary_names_each_omitted_report_section_by_its_title(layout, tmp_path):
    from deploy_vii.report_view import _spec_of

    sid, _ = upload_issuer(layout, tmp_path)
    s = summary(layout, sid, answers_for(tmp_path, modules=["CP-0", "CP-1"]))
    assert s["error"] == "" and s["omitted"]  # a run with sections not produced
    assert len(s["omitted_titles"]) == len(s["omitted"])
    assert s["omitted_titles"] == [_spec_of(block_id).title for block_id in s["omitted"]]
    assert all(title != block_id for title, block_id in zip(s["omitted_titles"], s["omitted"]))


LONG_TDG = "TDG_FY2024_annual-report_SEC-PDF_0001260221-25-000008_a841225transdigmgroupbookm"


def test_a_long_name_keeps_its_extension_and_is_stored(layout):
    sid = new(layout)
    stored = put(layout, sid, LONG_TDG + ".pdf")
    assert stored.endswith(".pdf")
    assert len(stored) <= 80
    assert stored.startswith("TDG_FY2024_annual-report_SEC-PDF_0001260221-25-000008_a841225")
    assert (files_folder(layout, sid) / stored).is_file()


def test_a_long_named_file_is_read_not_ignored(layout):
    sid = new(layout)
    stored = put(layout, sid, LONG_TDG + ".txt", b"Revenue grew in fiscal 2024.\n")
    got = reading(layout, sid)
    assert got["error"] == ""
    assert got["ignored"] == []
    assert [d["source"] for d in got["documents"]] == [stored]
    assert stored.endswith(".txt")


def test_two_long_names_with_one_beginning_are_both_kept(layout):
    sid = new(layout)
    first = put(layout, sid, "A" * 78 + "x1.pdf", b"one")
    second = put(layout, sid, "A" * 78 + "x2.pdf", b"two")
    assert first != second
    folder = files_folder(layout, sid)
    assert (folder / first).read_bytes() == b"one"
    assert (folder / second).read_bytes() == b"two"


def test_a_name_of_eighty_characters_or_fewer_is_stored_as_it_is(layout):
    sid = new(layout)
    short = "TDG_2024-03-30_10-Q_0001260221-24-000046_tdg-20240330.htm"
    assert put(layout, sid, short) == short
    long_name = LONG_TDG + ".pdf"
    assert put(layout, sid, long_name, b"a") == put(layout, sid, long_name, b"b")


def test_two_names_that_agree_for_eighty_characters_are_both_kept(layout):
    sid = new(layout)
    first = put(layout, sid, "A" * 80 + "x1.pdf", b"one")
    second = put(layout, sid, "A" * 80 + "x2.pdf", b"two")
    assert first != second
    assert len(first) <= 80 and len(second) <= 80
    folder = files_folder(layout, sid)
    assert (folder / first).read_bytes() == b"one"
    assert (folder / second).read_bytes() == b"two"


# ---- T09 round 2 (J5-004): an Issuer ID filed under one issuer is refused for another ----

# The same literal cases are pinned in web/src/pages/connected/start/plain.test.ts (`issuerKey`):
# the page and the service must reduce a name the same way.
ISSUER_KEY_CASES = [
    ("Acme Corp", "acmecorp"),
    ("ACME  corp.", "acmecorp"),
    ("Åre Group A/S", "aregroupas"),
    ("Straße Holdings plc", "straßeholdingsplc"),
    ("Ørsted A/S", "ørstedas"),
    ("Ａｃｍｅ Ｃｏｒｐ", "acmecorp"),
    ("Nestlé S.A. 2", "nestlesa2"),
    ("İstanbul Ltd", "istanbulltd"),
    ("  ", ""),
    ("中国银行 Ltd", "中国银行ltd"),
    ("中国建设银行 Ltd", "中国建设银行ltd"),
    ("Газпром ПАО", "газпромпао"),
    ("Йога-Центр", "иогацентр"),
]


@pytest.mark.parametrize(("name", "key"), ISSUER_KEY_CASES)
def test_issuer_key_matches_the_pages_reduction(name, key):
    assert submissions.issuer_key(name) == key


def file_run(
    layout: Layout, run_id: str, issuer_id: str, issuer_name: str, as_of: str = "2026-01-01"
):
    runs.save(
        layout,
        runs.Record(
            run_id,
            "credit_snapshot",
            issuer_name,
            "finished",
            "t",
            issuer_id=issuer_id,
            issuer_name=issuer_name,
            as_of=as_of,
        ),
    )


def named(tmp_path: Path, issuer_id: str, issuer_name: str) -> Answers:
    answers = answers_for(tmp_path)
    answers["context"]["identity"].update(issuer_id=issuer_id, issuer_name=issuer_name)
    return answers


def test_a_hand_typed_id_filed_under_another_issuer_is_refused_by_summary_and_digest(
    layout, tmp_path
):
    file_run(layout, "20260101-000001-01", "acme", "Acme Corp")
    sid, _ = upload_issuer(layout, tmp_path)
    answers = named(tmp_path, "acme", "Eastmoor Synthetic Utilities plc")
    got = summary(layout, sid, answers)
    assert "digest" not in got
    assert got["error"] == (
        'Issuer ID "acme" is filed under the name "Acme Corp", not "Eastmoor Synthetic Utilities '
        'plc". If that is this issuer under another name, type that name; otherwise use another '
        "Issuer ID."
    )
    with pytest.raises(Refused, match="filed under the name"):
        digest(layout, sid, answers)


def test_two_different_non_latin_names_are_different_issuers(layout, tmp_path):
    file_run(layout, "20260101-000001-01", "issuer-1", "中国银行 Ltd")
    sid, _ = upload_issuer(layout, tmp_path)
    got = summary(layout, sid, named(tmp_path, "issuer-1", "中国建设银行 Ltd"))
    assert 'filed under the name "中国银行 Ltd"' in got["error"]
    assert not summary(layout, sid, named(tmp_path, "issuer-1", "中国银行  LTD"))["error"]


def test_a_carried_id_whose_name_was_then_changed_is_refused(layout, tmp_path):
    file_run(layout, "20260101-000001-01", "acme", "Acme Corp")
    sid, _ = upload_issuer(layout, tmp_path)
    got = summary(layout, sid, named(tmp_path, "acme", "Acme Holdings Ltd"))
    assert 'filed under the name "Acme Corp"' in got["error"]


def test_the_two_northbridge_long_names_do_not_share_an_id(layout, tmp_path):
    long_id = "northbridge-synthetic-group-internationa"
    file_run(
        layout,
        "20260101-000001-01",
        long_id,
        "Northbridge Synthetic Group International Holdings Limited",
    )
    sid, _ = upload_issuer(layout, tmp_path)
    got = summary(
        layout,
        sid,
        named(tmp_path, long_id, "Northbridge Synthetic Group International Finance plc"),
    )
    assert "filed under the name" in got["error"] and "digest" not in got
    # ... the suffixed ID the page offers is free.
    free = named(
        tmp_path,
        "northbridge-synthetic-group-int-518e588e",
        "Northbridge Synthetic Group International Finance plc",
    )
    assert summary(layout, sid, free)["error"] == ""


def test_a_short_name_that_collides_is_refused(layout, tmp_path):
    file_run(
        layout,
        "20260101-000001-01",
        "northbridge-synthetic-group-investments",
        "Northbridge Synthetic Group Investments Holdings Limited",
    )
    sid, _ = upload_issuer(layout, tmp_path)
    got = summary(
        layout,
        sid,
        named(
            tmp_path,
            "northbridge-synthetic-group-investments",
            "Northbridge Synthetic Group Investments",
        ),
    )
    assert "filed under the name" in got["error"]


def test_the_same_issuer_under_its_own_id_is_accepted_however_it_is_typed(layout, tmp_path):
    file_run(layout, "20260101-000001-01", "acme", "Acme Corp")
    file_run(layout, "20260101-000002-01", "nameless", "")
    sid, _ = upload_issuer(layout, tmp_path)
    assert summary(layout, sid, named(tmp_path, "acme", "ACME  corp."))["error"] == ""
    assert summary(layout, sid, named(tmp_path, "nameless", "Anything Plc"))["error"] == ""
    assert summary(layout, sid, named(tmp_path, "unused-id", "Anything Plc"))["error"] == ""


def test_an_id_already_merged_before_the_check_accepts_either_of_its_issuers(layout, tmp_path):
    file_run(layout, "20260101-000001-01", "acme", "Acme Corp", "2026-01-01")
    file_run(layout, "20260101-000002-01", "acme", "Acme Finance plc", "2026-02-01")
    sid, _ = upload_issuer(layout, tmp_path)
    assert summary(layout, sid, named(tmp_path, "acme", "Acme Corp"))["error"] == ""
    assert summary(layout, sid, named(tmp_path, "acme", "Acme Finance plc"))["error"] == ""
    assert "filed under the name" in summary(layout, sid, named(tmp_path, "acme", "Other"))["error"]


def _age(layout: Layout, sid: str, seconds: float) -> None:
    then = time.time() - seconds
    os.utime(layout.uploads / sid, (then, then))


def test_at_the_ceiling_an_abandoned_draft_makes_room_for_a_new_form(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 2)
    old, fresh = new(layout), new(layout)
    put(layout, old, "a.txt")
    _age(layout, old, submissions.IDLE_SECONDS + 60)
    added = new(layout)
    assert not (layout.uploads / old).exists()
    assert (layout.uploads / fresh).is_dir() and (layout.uploads / added).is_dir()


def test_a_recently_used_draft_is_never_made_room_from(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 2)
    one, two = new(layout), new(layout)
    put(layout, one, "a.txt")
    _age(layout, one, submissions.IDLE_SECONDS - 60)
    with pytest.raises(Refused, match="too many unfinished submissions"):
        new(layout)
    assert (layout.uploads / one / "files" / "a.txt").is_file() and (layout.uploads / two).is_dir()


def test_a_draft_with_an_approval_issued_is_never_made_room_from(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    (layout.uploads / sid / "issued").write_text("0" * 64 + "\n")
    _age(layout, sid, submissions.IDLE_SECONDS + 60)
    with pytest.raises(Refused, match="too many unfinished submissions"):
        new(layout)
    assert (layout.uploads / sid / "issued").is_file()


def test_a_draft_with_an_upload_in_flight_is_never_made_room_from(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    _age(layout, sid, submissions.IDLE_SECONDS + 60)
    monkeypatch.setitem(submissions._PENDING, sid, {"tmp": ("a.txt", 1)})
    with pytest.raises(Refused, match="too many unfinished submissions"):
        new(layout)


def test_reading_the_documents_keeps_a_draft_live(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    put(layout, sid, "a.txt")
    _age(layout, sid, submissions.IDLE_SECONDS + 60)
    reading(layout, sid)
    with pytest.raises(Refused, match="too many unfinished submissions"):
        new(layout)


def test_reading_cannot_lose_its_draft_between_lookup_and_refresh(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    put(layout, sid, "a.txt")
    _age(layout, sid, 3 * 3600)
    touching, resume, ceiling_attempted, ceiling_done = (threading.Event() for _ in range(4))
    lock = threading.Lock()
    ceiling_waited: list[bool] = []
    outcomes: dict[str, object] = {}
    original_touch = submissions._touch

    class ObservedLock:
        def __enter__(self):
            if threading.current_thread().name == "make-room":
                acquired = lock.acquire(blocking=False)
                ceiling_waited.append(not acquired)
                ceiling_attempted.set()
                if not acquired:
                    lock.acquire()
            else:
                lock.acquire()

        def __exit__(self, *args):
            lock.release()

    def paused_touch(folder):
        touching.set()
        assert resume.wait(5), "the test did not release the document reader"
        original_touch(folder)

    def read():
        try:
            outcomes["reading"] = reading(layout, sid)
        except (Refused, OSError) as error:
            outcomes["reading"] = error

    def make_room():
        try:
            outcomes["new"] = new(layout)
        except Refused as error:
            outcomes["new"] = str(error)
        finally:
            ceiling_done.set()

    monkeypatch.setattr(submissions, "_LOCK", ObservedLock())
    monkeypatch.setattr(submissions, "_touch", paused_touch)
    reader = threading.Thread(target=read, daemon=True)
    creator = threading.Thread(target=make_room, name="make-room", daemon=True)
    reader.start()
    try:
        assert touching.wait(5)
        creator.start()
        assert ceiling_attempted.wait(5)
        if not ceiling_waited[0]:
            assert ceiling_done.wait(5)
    finally:
        resume.set()
        reader.join(5)
        if creator.ident is not None:
            creator.join(5)
    assert not reader.is_alive() and not creator.is_alive()
    assert outcomes["reading"]["error"] == ""
    assert outcomes["reading"]["ignored"] == []
    assert [item["source"] for item in outcomes["reading"]["documents"]] == ["a.txt"]
    assert str(outcomes["new"]).startswith("too many unfinished submissions")
    assert (layout.uploads / sid / "files" / "a.txt").read_bytes() == b"abc"


def test_reading_reports_and_logs_a_failed_liveness_refresh(layout, monkeypatch, caplog):
    sid = new(layout)

    def failed_touch(folder):
        raise OSError("controlled touch failure")

    monkeypatch.setattr(submissions, "_touch", failed_touch)
    with caplog.at_level(logging.WARNING), pytest.raises(Refused, match="could not be kept active"):
        reading(layout, sid)
    assert "controlled touch failure" in caplog.text
    assert "could not refresh submission" in caplog.text


def test_the_idle_ceiling_stays_at_two_hours_and_removes_only_the_oldest(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 3)
    youngest, middle, oldest = new(layout), new(layout), new(layout)
    now = time.time()
    monkeypatch.setattr(submissions.time, "time", lambda: now)
    for sid, seconds in ((youngest, 7200), (middle, 9000), (oldest, 10800)):
        os.utime(layout.uploads / sid, (now - seconds, now - seconds))
    added = new(layout)
    assert submissions.IDLE_SECONDS == 7200
    assert not (layout.uploads / oldest).exists()
    assert all((layout.uploads / sid).is_dir() for sid in (youngest, middle, added))
    assert len(submissions._open_folders(layout)) == 3


def test_idle_eviction_starts_at_exactly_two_hours(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    now = time.time()
    monkeypatch.setattr(submissions.time, "time", lambda: now)
    os.utime(layout.uploads / sid, (now - 7199, now - 7199))
    with pytest.raises(Refused, match="too many unfinished submissions"):
        new(layout)
    os.utime(layout.uploads / sid, (now - 7200, now - 7200))
    added = new(layout)
    assert not (layout.uploads / sid).exists()
    assert (layout.uploads / added).is_dir()


def test_a_full_active_ceiling_explains_how_to_recover(layout, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_OPEN", 1)
    sid = new(layout)
    with pytest.raises(Refused) as refused:
        new(layout)
    assert str(refused.value) == (
        "too many unfinished submissions; continue an existing form, or try again after an unused "
        "draft has been idle for 2 hours (24 hours if it reached review)"
    )
    assert (layout.uploads / sid / "files").is_dir()


def test_two_long_folder_names_with_one_beginning_stay_two_folders(layout):
    """S08-1-2: folder parts are cut like the file name, with a hash of the original part."""
    sid = new(layout)
    stem = "Annual Report and Consolidated Financial Statements for the year ended 31 December "
    first = put(layout, sid, f"{stem}2023 - Final/results.txt", b"FY2023")
    second = put(layout, sid, f"{stem}2024 - Final/results.txt", b"FY2024")
    assert first != second
    assert all(len(part) <= 80 for part in first.split("/"))
    assert len(submissions.listing(files_folder(layout, sid))) == 2


def test_an_upload_that_folds_to_a_different_stored_name_is_refused(layout):
    """S08-1-3: the disk may compare names without case; a different name never replaces."""
    sid = new(layout)
    put(layout, sid, "Report.pdf", b"first")
    with pytest.raises(Refused) as refused:
        put(layout, sid, "REPORT.pdf", b"second")
    assert "Report.pdf" in str(refused.value) and "REPORT.pdf" in str(refused.value)
    assert (files_folder(layout, sid) / "Report.pdf").read_bytes() == b"first"
    assert put(layout, sid, "Report.pdf", b"third") == "Report.pdf"  # the same name replaces
    assert (files_folder(layout, sid) / "Report.pdf").read_bytes() == b"third"


def test_a_reupload_in_a_long_folder_replaces_the_copy_a_carry_brought_from_a_pre_fix_run(
    layout, tmp_path
):
    """S08-2-2: a folder cut at 80 characters by an earlier run is the folder of the re-upload."""
    stem = "Annual Report and Consolidated Financial Statements for the year ended 31 December "
    raw_folder = f"{stem}2023 - Final"
    legacy = raw_folder[:80].rstrip(". ")
    earlier = tmp_path / "earlier-run"
    (earlier / legacy).mkdir(parents=True)
    (earlier / legacy / "results.txt").write_bytes(b"STALE")
    sid = new(layout)
    submissions.carry(layout, sid, earlier)
    stored = put(layout, sid, f"{raw_folder}/results.txt", b"CORRECTED")
    root = files_folder(layout, sid)
    assert stored == f"{legacy}/results.txt"
    assert list(submissions.listing(root)) == [stored]
    assert (root / stored).read_bytes() == b"CORRECTED"


def test_a_carry_leaves_out_the_named_files_and_does_not_count_them(layout, tmp_path, monkeypatch):
    # S19-5-4: a left-out file is not copied and does not count toward the limits.
    src = _source(tmp_path, **{"a.txt": b"old a", "b.txt": b"old b"})
    sid = new(layout)
    put(layout, sid, "c.txt", b"new c")
    put(layout, sid, "d.txt", b"new d")
    monkeypatch.setattr(submissions, "MAX_FILES", 3)
    with pytest.raises(Refused, match="more than 3 files"):
        submissions.carry(layout, sid, src)
    assert submissions.carry(layout, sid, src, ["A.TXT"]) == {"carried": ["b.txt"], "kept": []}
    assert sorted(_held(layout, sid)) == ["b.txt", "c.txt", "d.txt"]


def test_a_carry_refuses_a_left_out_name_the_earlier_run_does_not_hold(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"old a"})
    sid = new(layout)
    with pytest.raises(Refused, match="not a file of the earlier run"):
        submissions.carry(layout, sid, src, ["nope.txt"])
    assert _held(layout, sid) == {}


def test_an_earlier_file_with_an_uploads_bytes_is_not_carried(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"same bytes", "b.txt": b"other one!"})
    sid = new(layout)
    put(layout, sid, "new.txt", b"same bytes")
    put(layout, sid, "c.txt", b"other 1234")  # equal size to b.txt, different bytes
    got = submissions.carry(layout, sid, src)
    assert got == {"carried": ["b.txt"], "kept": [], "same_content": {"a.txt": "new.txt"}}
    assert sorted(_held(layout, sid)) == ["b.txt", "c.txt", "new.txt"]


def test_a_carry_without_a_repeat_reports_no_same_content(layout, tmp_path):
    src = _source(tmp_path, **{"a.txt": b"one"})
    sid = new(layout)
    put(layout, sid, "n.txt", b"two")
    assert "same_content" not in submissions.carry(layout, sid, src)


def test_same_content_hashes_outside_the_lock_and_only_equal_sizes(layout, tmp_path, monkeypatch):
    src = _source(tmp_path, **{"a.txt": b"12345", "b.txt": b"1234567"})
    sid = new(layout)
    put(layout, sid, "u.txt", b"12345")
    seen: list[tuple[str, bool]] = []
    real = submissions._digest

    def watched(path, size):
        seen.append((path.name, submissions._LOCK.locked()))
        return real(path, size)

    monkeypatch.setattr(submissions, "_digest", watched)
    submissions.carry(layout, sid, src)
    # b.txt (7 bytes) has no equal-size upload, so it is never hashed.
    assert seen == [("a.txt", False), ("u.txt", False)]


def _set_search_env(
    monkeypatch: pytest.MonkeyPatch,
    provider: str | None = None,
    api_key: str | None = None,
) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("CREDIT_OS_TAVILY_SEARCH_DEPTH", raising=False)
    if provider is None:
        monkeypatch.delenv("CREDIT_OS_SEARCH_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("CREDIT_OS_SEARCH_PROVIDER", provider)
    if api_key is None:
        monkeypatch.delenv("CREDIT_OS_SEARCH_API_KEY", raising=False)
    else:
        monkeypatch.setenv("CREDIT_OS_SEARCH_API_KEY", api_key)


def _host_search_summary(
    layout: Layout,
    tmp_path: Path,
    *,
    case_kind: str = "public",
    modules: list[str] | None = None,
) -> dict[str, object]:
    sid, _ = upload_issuer(layout, tmp_path)
    change: dict[str, object] = {} if modules is None else {"modules": modules}
    answers = answers_for(tmp_path, **change)
    answers["context"]["run"]["case_kind"] = case_kind  # type: ignore[index]
    result = summary(layout, sid, answers)
    assert result["error"] == ""
    return result


def test_host_search_disclosure_for_configured_tavily_public_case(
    layout: Layout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "synthetic-tavily-val"
    _set_search_env(monkeypatch, api_key=secret)
    result = _host_search_summary(layout, tmp_path, case_kind="public")
    serialized = json.dumps(result)
    assert secret not in serialized
    text = result["copilot_search"]
    assert isinstance(text, str)
    assert "Tavily Search" in text
    assert "SEC EDGAR" in text
    assert "public HTTPS pages" in text
    assert "no uploaded document is sent" in text
    assert "CP-DR" not in text
    assert result["host_search"] == {
        "provider": "tavily",
        "provider_label": "Tavily Search",
        "provider_status": "configured",
        "case_kind": "public",
        "destinations": ["Tavily Search", "SEC EDGAR", "Public HTTPS pages"],
        "signal_archive": False,
    }


def test_host_search_disclosure_for_configured_tavily_private_case_with_signal(
    layout: Layout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "synthetic-tavily-val"
    _set_search_env(monkeypatch, provider="tavily", api_key=secret)
    signal_dir = layout.root / "signal"
    signal_dir.mkdir(parents=True, exist_ok=True)
    (signal_dir / "signal.db").write_bytes(b"")
    result = _host_search_summary(layout, tmp_path, case_kind="private")
    serialized = json.dumps(result)
    assert secret not in serialized
    text = result["copilot_search"]
    assert isinstance(text, str)
    assert "Tavily Search" in text
    assert "SEC EDGAR" in text
    assert "public HTTPS pages" in text
    assert "uploaded documents, file names, and private financial figures are blocked" in text
    assert "CP-DR" not in text
    assert result["host_search"] == {
        "provider": "tavily",
        "provider_label": "Tavily Search",
        "provider_status": "configured",
        "case_kind": "private",
        "destinations": ["Tavily Search", "SEC EDGAR", "Public HTTPS pages"],
        "signal_archive": True,
    }


@pytest.mark.parametrize("case_kind", ["public", "private"])
def test_host_search_disclosure_when_api_key_is_unconfigured(
    layout: Layout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case_kind: str
) -> None:
    _set_search_env(monkeypatch, provider="tavily", api_key=None)
    result = _host_search_summary(layout, tmp_path, case_kind=case_kind)
    text = result["copilot_search"]
    assert isinstance(text, str)
    assert text.startswith("Host web search API is not configured.")
    assert "SEC EDGAR" in text
    assert "public HTTPS pages" in text
    assert "CP-DR" not in text
    if case_kind == "private":
        assert "blocked before any request" in text
    else:
        assert "no uploaded document is sent" in text
    assert result["host_search"] == {
        "provider": None,
        "provider_label": None,
        "provider_status": "unconfigured",
        "case_kind": case_kind,
        "destinations": ["SEC EDGAR", "Public HTTPS pages"],
        "signal_archive": False,
    }


@pytest.mark.parametrize("api_key", [None, "synthetic-unsupported-val"])
@pytest.mark.parametrize("setting", ["provider", "depth"])
def test_host_search_disclosure_for_unsupported_setting_never_echoes_raw_value(
    layout: Layout,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    api_key: str | None,
) -> None:
    raw_value = "unsupported-raw-value-xyz"
    _set_search_env(
        monkeypatch, provider=raw_value if setting == "provider" else None, api_key=api_key
    )
    if setting == "depth":
        monkeypatch.setenv("CREDIT_OS_TAVILY_SEARCH_DEPTH", raw_value)
    result = _host_search_summary(layout, tmp_path, case_kind="private")
    serialized = json.dumps(result)
    assert raw_value not in serialized
    assert api_key is None or api_key not in serialized
    text = result["copilot_search"]
    assert isinstance(text, str)
    assert text.startswith(f"Host web search API {setting} is unsupported.")
    assert "CP-DR" not in text
    assert result["host_search"] == {
        "provider": None,
        "provider_label": None,
        "provider_status": "unsupported",
        "case_kind": "private",
        "destinations": ["SEC EDGAR", "Public HTTPS pages"],
        "signal_archive": False,
    }


def test_host_search_disclosure_omitted_for_synthetic_and_without_cpdr(
    layout: Layout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "syn").mkdir()
    (tmp_path / "nodr").mkdir()
    _set_search_env(monkeypatch, api_key="synthetic-tavily-val")
    syn = _host_search_summary(layout, tmp_path / "syn", case_kind="synthetic")
    assert "copilot_search" not in syn
    assert "host_search" not in syn
    no_dr = _host_search_summary(
        layout, tmp_path / "nodr", case_kind="public", modules=["CP-0", "CP-1"]
    )
    assert "copilot_search" not in no_dr
    assert "host_search" not in no_dr


@pytest.mark.parametrize("configured", [True, False])
def test_sector_rv_readiness_reads_each_book_before_submit(
    layout, tmp_path, monkeypatch, configured
):
    from test_sector_rv_refresh import _formula_rv_bytes, _refreshed_rv_bytes

    from deploy_workflow import sector_rv_refresh as srv

    if configured:
        monkeypatch.setenv(srv.REFRESH_CMD_ENV, '["never-run-during-review"]')
    else:
        monkeypatch.delenv(srv.REFRESH_CMD_ENV, raising=False)

    def forbid_refresh(*args, **kwargs):
        pytest.fail("inspecting or reviewing a draft must not refresh its workbook")

    monkeypatch.setattr(srv, "prepare_sources", forbid_refresh)
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path)
    for result in (reading(layout, sid), summary(layout, sid, answers)):
        assert result["error"] == ""
        assert result["sector_rv"] == {"refresh_configured": configured, "workbooks": []}

    put(layout, sid, "formula.xlsx", _formula_rv_bytes(scope_date="2025-03-30"))
    put(layout, sid, "replay.xlsx", _refreshed_rv_bytes(as_of_cell=None))
    expected = {
        "refresh_configured": configured,
        "workbooks": [
            {
                "source_name": "formula.xlsx",
                "classification": "formula_bearing",
                "observation_dates": ["2025-03-30", "2025-03-31"],
            },
            {
                "source_name": "replay.xlsx",
                "classification": "replay_fixture",
                "observation_dates": [],
            },
        ],
    }
    for result in (reading(layout, sid), summary(layout, sid, answers)):
        assert result["error"] == ""
        assert result["sector_rv"] == expected


def test_readiness_reports_a_workbook_removed_after_document_inspection(
    layout, tmp_path, monkeypatch
):
    from test_sector_rv_refresh import _formula_rv_bytes

    sid, _ = upload_issuer(layout, tmp_path)
    put(layout, sid, "SYNTHETIC.xlsx", _formula_rv_bytes())
    original = cpos_launch._portfolio_files

    def remove_before_read(pins, root, suffixes):
        (root / "SYNTHETIC.xlsx").unlink()
        return original(pins, root, suffixes)

    monkeypatch.setattr(cpos_launch, "_portfolio_files", remove_before_read)
    result = reading(layout, sid)
    assert "SYNTHETIC.xlsx" in result["error"]
    assert str(layout.root) not in result["error"]
    assert "sector_rv" not in result
