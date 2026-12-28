"""The scheduler takes an approved submission and starts exactly one run for it.

Child processes are the fake launcher (tests/fixtures/fake_launcher.py): no provider, no spend.
"""

from __future__ import annotations

import io
import json
import os
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
from inbox_fixtures import CONTEXT, layout, pump, settings

from deploy_vii.contracts import PATHWAY_MODULES
from deploy_workflow.inbox import runs
from deploy_workflow.inbox import scheduler as scheduler_module
from deploy_workflow.inbox.runs import Record, load_all
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.owners import cpos_launch
from deploy_workflow.run_start import submissions
from deploy_workflow.run_start.submissions import Answers, Refused, context_bytes

pytest_plugins = ["inbox_fixtures"]

PATHWAY = "credit_snapshot"


def answers_for(**change: Any) -> Answers:
    context = json.loads(json.dumps(CONTEXT))
    context["run"]["pathway"] = PATHWAY
    context["run"]["as_of"] = "2026-11-09"
    context["identity"]["issuer_id"] = "acme"
    context["identity"]["issuer_name"] = "Acme Corp"
    base: dict[str, Any] = {
        "context": context,
        "modules": [],
        "max_turns": 32,
        "level": "basic",
        "model": "gpt",
        "effort": "balanced",
        "submitted_by": "Ana L",
    }
    base.update(change)
    return cast(Answers, base)


def upload(root: Path, payload: bytes = b"Net sales were 100.") -> str:
    lay = layout(root)
    sid = submissions.new(lay)
    (submissions.files_folder(lay, sid) / "a.txt").write_bytes(payload)
    return sid


def approved(root: Path, sid: str, answers: Answers) -> str:
    """The digest the service issues for these answers: only ``summary`` can make one."""
    got = submissions.summary(layout(root), sid, answers)
    assert got["error"] == "", got["error"]
    return str(got["digest"])


def test_a_submission_becomes_one_running_run_with_its_context(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for(modules=["CP-0", "CP-1"], max_turns=16, submitted_by="Eric G")
    sid = upload(root)
    w = Scheduler(settings(root))
    record = w.submit(sid, answers, approved(root, sid, answers))
    assert record.status == "queued"
    assert record.prepared
    assert (record.pathway, record.folder, record.issuer_id) == (PATHWAY, "Acme Corp", "acme")
    assert (record.issuer_name, record.as_of) == ("Acme Corp", "2026-11-09")
    assert (record.submission, record.modules, record.max_turns) == (sid, ("CP-0", "CP-1"), 16)
    assert (record.level, record.submitted_by) == ("basic", "Eric G")
    pump(w, lambda: [r.status for r in load_all(layout(root))] == ["running"])
    drop = layout(root).drops / record.id
    assert (drop / "context.json").read_bytes() == context_bytes(answers)
    assert (drop / "a.txt").is_file()
    assert not (layout(root).uploads / sid / "files").exists()
    assert not (layout(root).uploads / sid / "sealed").exists()
    w.close()


SHORT_DEACTIVATED = "The short credit snapshot is deactivated. Use the lite credit assessment."


def short_answers() -> Answers:
    answers = answers_for()
    answers["context"]["run"]["pathway"] = "short_snapshot"
    return answers


def test_a_short_snapshot_summary_is_refused_with_the_deactivation_message(root):
    sid = upload(root)
    got = submissions.summary(layout(root), sid, short_answers())
    assert got["error"] == SHORT_DEACTIVATED
    assert "digest" not in got or got["digest"] == ""


def test_a_short_snapshot_submission_is_refused_and_nothing_starts(root, fake_env):
    fake_env({"sleep": 30})
    sid = upload(root)
    w = Scheduler(settings(root))
    with pytest.raises(Refused, match="short credit snapshot is deactivated"):
        w.submit(sid, short_answers(), "no-digest-can-exist-for-it")
    assert load_all(layout(root)) == []
    assert list(layout(root).drops.iterdir()) == []
    w.close()


def test_a_recorded_short_snapshot_submission_returns_its_record_and_a_new_one_is_refused(
    root, fake_env
):
    fake_env({"sleep": 30})
    sid = upload(root)
    w = Scheduler(settings(root))
    record = Record("20261109-000001-01", "short_snapshot", "Acme Corp", "queued", "t")
    w._put(replace(record, submission=sid))
    assert w.submit(sid, short_answers(), "any").id == record.id  # idempotent, as documented
    with pytest.raises(Refused, match="short credit snapshot is deactivated"):
        w.submit(upload(root), short_answers(), "any")
    w.close()


def test_a_lite_credit_assessment_summary_is_accepted(root):
    answers = answers_for()
    answers["context"]["run"]["pathway"] = "lite_credit_assessment"
    sid = upload(root)
    got = submissions.summary(layout(root), sid, answers)
    assert got["error"] == "", got["error"]
    # Owner, 2026-11-25: every layer 1 module (CP-1B, CP-1C, CP-1D added) and CP-DR.
    assert got["modules"] == [
        *("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2", "CP-2A"),
    ]


def test_submit_twice_and_from_two_threads_gives_one_run(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    d = approved(root, sid, answers)
    w = Scheduler(settings(root))
    found: list[Record] = []
    failures: list[BaseException] = []

    def call() -> None:
        try:
            found.append(w.submit(sid, answers, d))
        except BaseException as error:  # noqa: BLE001 - collected and asserted below
            failures.append(error)

    threads = [threading.Thread(target=call) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert not failures
    assert len(found) == 8
    assert len({r.id for r in found}) == 1
    assert len(load_all(layout(root))) == 1
    assert len(list(layout(root).drops.iterdir())) == 1
    pump(w, lambda: [r.status for r in load_all(layout(root))] == ["running"])
    assert w.submit(sid, answers, d).id == found[0].id  # after it has started, still the same
    assert len(load_all(layout(root))) == 1
    w.close()


def test_a_changed_file_or_answer_after_approval_is_refused_and_nothing_starts(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    d = approved(root, sid, answers)
    w = Scheduler(settings(root))
    (submissions.files_folder(layout(root), sid) / "a.txt").write_bytes(b"Net sales were 999.")
    with pytest.raises(Refused, match="changed after approval"):
        w.submit(sid, answers, d)
    (submissions.files_folder(layout(root), sid) / "a.txt").write_bytes(b"Net sales were 100.")
    with pytest.raises(Refused, match="changed after approval"):
        w.submit(sid, answers_for(max_turns=8), d)
    with pytest.raises(Refused, match="changed after approval"):
        w.submit(sid, answers_for(modules=["CP-0"]), d)
    w.step()
    w.step()
    assert load_all(layout(root)) == []
    assert list(layout(root).drops.iterdir()) == []
    files = submissions.files_folder(layout(root), sid)
    assert (files / "a.txt").is_file()
    assert not (files / "context.json").exists()
    w.submit(sid, answers, d)  # the unchanged submission is still accepted
    w.close()


def _submit_n(root: Path, w: Scheduler, count: int) -> list[Record]:
    out = []
    for n in range(count):
        answers = answers_for()
        sid = upload(root, f"Net sales were {n}.".encode())
        out.append(w.submit(sid, answers, approved(root, sid, answers)))
    return out


def test_the_fourth_submission_waits(root, fake_env):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root, max_running=3))
    records = _submit_n(root, w, 4)
    w.step()
    w.step()
    by_id = {r.id: r.status for r in load_all(layout(root))}
    assert sorted(by_id.values()) == ["queued", "running", "running", "running"]
    assert by_id[records[3].id] == "queued"  # the earliest id starts first
    w.close()


def test_the_daily_limit_holds(root, fake_env):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root, max_running=3, max_per_day=2))
    _submit_n(root, w, 3)
    w.step()
    w.step()
    assert sorted(r.status for r in load_all(layout(root))) == ["queued", "running", "running"]
    assert "daily limit of 2" in (root / "_engine/activity.js").read_text(encoding="utf-8")
    w.close()


def test_modules_and_turns_reach_the_launcher_command(root):
    lay = layout(root)
    record = Record("r1", PATHWAY, "Acme", "queued", "t", modules=("CP-0", "CP-1"), max_turns=16)
    argv = runs.command(
        lay,
        record,
        Path("c.json"),
        launcher=("L",),
        ruling=None,
    )
    at = argv.index("--modules")
    assert argv[at : at + 3] == ["--modules", "CP-0", "CP-1"]
    at = argv.index("--max-turns")
    assert argv[at : at + 2] == ["--max-turns", "16"]
    plain = runs.command(
        lay,
        Record("r2", PATHWAY, "Acme", "queued", "t"),
        Path("c.json"),
        launcher=("L",),
        ruling=None,
    )
    assert "--modules" not in plain
    assert "--max-turns" not in plain


def test_default_preview_pin_reaches_the_queued_record_and_launcher_command(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    w = Scheduler(settings(root))
    digest = approved(root, sid, answers)
    approval = submissions.issued_approval(layout(root), sid)
    assert approval.preset_modules
    assert "CP-MODEL" in approval.preset_modules
    assert "CP-8" not in approval.preset_modules
    expected = submissions.bound(
        submissions.digest(layout(root), sid, answers, preset_modules=approval.preset_modules),
        approval.prior,
    )
    assert digest == expected
    record = w.submit(sid, answers, digest)
    assert record.digest == expected
    assert record.modules == ()
    assert record.preset_modules == approval.preset_modules
    [persisted] = [item for item in load_all(layout(root)) if item.id == record.id]
    assert persisted.preset_modules == approval.preset_modules
    argv = runs.command(
        layout(root),
        record,
        layout(root).drops / record.id / "context.json",
        launcher=("L",),
        ruling=None,
    )
    at = argv.index("--approved-preset-modules")
    assert argv[at : at + len(record.preset_modules) + 1] == [
        "--approved-preset-modules",
        *record.preset_modules,
    ]
    assert "--modules" not in argv
    w.close()


def test_legacy_default_approval_is_held_for_review_before_launch(root):
    w = Scheduler(settings(root))
    record = Record("legacy", PATHWAY, "Acme", "queued", "t", submission="a" * 32, digest="old")
    assert w._launch_approval_problem(record) == (
        "This default module approval cannot be verified; review the summary again."
    )
    w.close()


def test_the_run_the_approval_named_is_kept_and_reaches_the_launcher(root, fake_env):
    """The real Review, Submit and offline launcher consume exactly the reviewed history."""
    from library_fixtures import make_run

    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    w = Scheduler(settings(root))
    first = w.submit(sid, answers, approved(root, sid, answers))
    assert first.prior == "none"
    other = upload(root, b"Net sales were 2.")
    make_run(
        layout(root).engine,
        "prior-1",
        as_of="2024-12-31",
        pathway=PATHWAY,
        issuer_id="acme",
        issuer_name="Acme Corp",
    )
    reviewed = submissions.summary(layout(root), other, answers)
    assert reviewed["prior_history"] == [
        {"id": "prior-1", "as_of": "2024-12-31", "pathway": PATHWAY}
    ]
    make_run(
        layout(root).engine,
        "later",
        as_of="2025-03-31",
        pathway="earnings_update",
        issuer_id="acme",
        issuer_name="Acme Corp",
    )
    second = w.submit(other, answers, reviewed["digest"])
    assert second.prior.startswith("history:")
    for record, flag in ((first, "--approved-history"), (second, "--approved-history")):
        argv = runs.command(
            layout(root),
            record,
            layout(root).drops / record.id / "context.json",
            launcher=("L",),
            ruling=None,
        )
        assert argv[argv.index(flag) : argv.index(flag) + 2] == [flag, record.prior]
        assert cpos_launch.main(argv[1:], allow_live=False) == 0
        plan = json.loads((layout(root).runs / record.id / "workflow.json").read_bytes())
        assert [p["folder"] for p in plan.get("prior_runs", [])] == (
            ["prior-1"] if record == second else []
        )
    w.close()


def test_a_digest_for_another_earlier_run_than_the_one_named_is_refused(root, fake_env):
    """The digest binds the named run: the one a client computes without it is not accepted."""
    from library_fixtures import make_run

    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    make_run(
        layout(root).engine,
        "prior-1",
        as_of="2024-12-31",
        pathway=PATHWAY,
        issuer_id="acme",
        issuer_name="Acme Corp",
    )
    issued = approved(root, sid, answers)
    approval = submissions.issued_approval(layout(root), sid)
    plain = submissions.digest(layout(root), sid, answers, preset_modules=approval.preset_modules)
    assert issued == submissions.bound(plain, approval.prior)
    assert issued != submissions.bound(plain, "none")
    assert issued != plain
    w = Scheduler(settings(root))
    with pytest.raises(Refused):
        w.submit(sid, answers, submissions.digest(layout(root), sid, answers))
    w.close()


def test_a_restart_starts_a_queued_submission_once_and_keeps_unsubmitted_uploads(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    other = upload(root, b"Net sales were 1 (never submitted).")
    first = Scheduler(settings(root))
    record = first.submit(sid, answers, approved(root, sid, answers))
    first.close()
    second = Scheduler(settings(root))
    pump(second, lambda: [r.status for r in load_all(layout(root))] == ["running"])
    second.step()
    second.step()
    [only] = load_all(layout(root))
    assert only.id == record.id
    assert (submissions.files_folder(layout(root), other) / "a.txt").is_file()
    assert second.submit(sid, answers, "stale-after-restart").id == record.id
    second.close()


@pytest.mark.parametrize("override", [None, "2026-11-10"])
def test_a_restart_between_record_and_rename_finishes_the_move(
    root, fake_env, monkeypatch, override
):
    fake_env({"sleep": 30})
    answers = answers_for()
    if override is not None:
        answers["newest_document_date"] = override
    sid = upload(root)
    d = approved(root, sid, answers)
    first = Scheduler(settings(root))
    drops = layout(root).drops
    real_rename = os.rename

    def cut_short(src: Any, dst: Any, *a: Any, **k: Any) -> None:
        if Path(dst).parent == drops:
            raise OSError("cut short")
        real_rename(src, dst, *a, **k)

    monkeypatch.setattr(scheduler_module.os, "rename", cut_short)
    with pytest.raises(OSError, match="cut short"):
        first.submit(sid, answers, d)
    monkeypatch.setattr(scheduler_module.os, "rename", real_rename)
    [saved] = load_all(layout(root))
    assert saved.status == "queued"
    if override is not None:
        assert saved.newest_document_date == override
        assert any(
            item["id"] == "form:newest-document-date"
            for item in saved.approved_summary_limits or []
        )
    assert not (drops / saved.id).exists()
    first.close()
    second = Scheduler(settings(root))
    assert (drops / saved.id / "context.json").read_bytes() == context_bytes(answers)
    assert (drops / saved.id / "a.txt").is_file()
    pump(second, lambda: [r.status for r in load_all(layout(root))] == ["running"])
    assert len(load_all(layout(root))) == 1
    second.close()


def test_submit_refuses_a_document_date_that_differs_from_the_approval(root):
    sid = upload(root)
    answers = answers_for(newest_document_date="2026-11-10")
    digest = approved(root, sid, answers)
    scheduler = Scheduler(settings(root))
    try:
        for changed in (answers_for(), answers_for(newest_document_date="2026-11-11")):
            with pytest.raises(Refused, match="documents or answers changed after approval"):
                scheduler.submit(sid, changed, digest)
        assert load_all(layout(root)) == []
        record = scheduler.submit(sid, answers, digest)
        [limit] = [
            item
            for item in record.approved_summary_limits or []
            if item["id"] == "form:newest-document-date"
        ]
        assert "2026-11-10" in limit["reason"]
        assert load_all(layout(root))[0].approved_summary_limits == record.approved_summary_limits
    finally:
        scheduler.close()


def test_a_record_saved_before_this_change_still_loads(root):
    lay = layout(root)
    Scheduler(settings(root)).close()
    old = {
        "id": "20261101-000000-01",
        "pathway": PATHWAY,
        "folder": "acme",
        "status": "finished",
        "claimed_at": "2026-11-01T00:00:00Z",
        "files": ["a.txt"],
        "prepared": True,
    }
    (lay.state / "20261101-000000-01.json").write_text(json.dumps(old), encoding="utf-8")
    [record] = load_all(lay)
    assert (record.submission, record.modules, record.max_turns) == ("", (), 32)
    assert (record.level, record.submitted_by) == ("", "")


# -- fix round 1: what reaches the launcher, what an approval covers --------------------------


def _write_issued(root: Path, sid: str, value: str) -> None:
    (layout(root).uploads / sid / "issued").write_text(value + "\n", encoding="ascii")


HOSTILE_MODULES = {
    "cap": ["CP-0", "--cap", "1000"],
    "sources": ["CP-0", "--sources", "/etc"],
    "out": ["CP-0", "--out", "/tmp/x"],
    "forecast_misspelt": ["CP-0", "cp-model"],  # only the exact forecast code is let through
    "forecast_suffix": ["CP-0", "CP-MODEL2"],
}


@pytest.mark.parametrize("which", sorted(HOSTILE_MODULES))
def test_a_module_that_is_not_a_method_is_refused_even_when_the_digest_was_issued(
    root, fake_env, which
):
    fake_env({"sleep": 30})
    answers = answers_for(modules=HOSTILE_MODULES[which])
    sid = upload(root)
    d = submissions.digest(layout(root), sid, answers)
    _write_issued(root, sid, d)  # as if a summary had issued it: the module check stands alone
    w = Scheduler(settings(root))
    with pytest.raises(Refused, match="unknown module"):
        w.submit(sid, answers, d)
    w.step()
    assert load_all(layout(root)) == []
    assert (submissions.files_folder(layout(root), sid) / "a.txt").is_file()  # not sealed
    w.close()


def test_a_list_holding_the_forecast_code_is_accepted_and_starts_a_run(root, fake_env):
    """J1-001: the page puts CP-MODEL (publish the forecast; no model call) into every explicit
    list it sends, and the launcher takes it there, so Submit must not refuse it as unknown."""
    fake_env({"sleep": 30})
    answers = answers_for(modules=["CP-0", "CP-1", "CP-MODEL"])
    sid = upload(root)
    w = Scheduler(settings(root))
    record = w.submit(sid, answers, approved(root, sid, answers))
    assert record.modules == ("CP-0", "CP-1", "CP-MODEL")
    pump(w, lambda: [r.status for r in load_all(layout(root))] == ["running"])
    w.close()


def test_the_launcher_command_carries_the_forecast_code_in_the_module_list():
    record = Record("r1", PATHWAY, "Acme", "queued", "t", modules=("CP-0", "CP-MODEL"))
    argv = runs.command(
        layout(Path("unused")), record, Path("c.json"), launcher=("L",), ruling=None
    )
    at = argv.index("--modules")
    assert argv[at : at + 3] == ["--modules", "CP-0", "CP-MODEL"]


def test_the_forecast_code_is_the_one_the_launcher_and_the_presets_use():
    """J1-001 came from Submit, the launcher and the page disagreeing about CP-MODEL: pin them."""
    assert runs.FORECAST_CODE == "CP-MODEL"
    assert runs.FORECAST_CODE in cpos_launch.NOT_ANALYTICAL
    assert runs.known_module("CP-MODEL")
    for pathway, codes in PATHWAY_MODULES.items():
        for code in codes:
            assert runs.known_module(code), f"{pathway}: {code}"


@pytest.mark.parametrize("name", ["--cap", "cp-model", "CP-NOPE"])
def test_a_record_holding_an_unknown_module_cannot_become_a_command(name):
    record = Record("r1", PATHWAY, "Acme", "queued", "t", modules=("CP-0", name))
    with pytest.raises(ValueError, match="is not a module"):
        runs.command(layout(Path("unused")), record, Path("c.json"), launcher=("L",), ruling=None)


def test_a_digest_the_service_never_issued_is_refused(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    own = submissions.digest(layout(root), sid, answers)  # a client can compute this itself
    w = Scheduler(settings(root))
    with pytest.raises(Refused, match="changed after approval"):
        w.submit(sid, answers, own)
    assert load_all(layout(root)) == []
    assert submissions.files_folder(layout(root), sid).name == "files"  # unsealed again
    w.submit(sid, answers, approved(root, sid, answers))  # a summary makes it acceptable
    w.close()


@pytest.mark.parametrize("turns", [0, -1, True, "7", 1.5, 10**12])
def test_max_turns_outside_one_to_sixty_four_is_refused(root, fake_env, turns):
    fake_env({"sleep": 30})
    sid = upload(root)
    w = Scheduler(settings(root))
    with pytest.raises(Refused):
        w.submit(sid, answers_for(max_turns=turns), "x")
    assert load_all(layout(root)) == []
    w.close()


def test_an_upload_landing_inside_the_submit_window_is_refused_and_never_reaches_the_run(
    root, fake_env, monkeypatch
):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    d = approved(root, sid, answers)
    w = Scheduler(settings(root))
    real_save = runs.save
    outcomes: list[BaseException | None] = []

    def save(lay: Any, record: Record) -> None:
        real_save(lay, record)
        if record.submission == sid and not outcomes:  # right after the record, before the rename
            body = b"Net sales were 5."
            try:
                submissions.add_file(layout(root), sid, "late.txt", io.BytesIO(body), len(body))
                outcomes.append(None)
            except Refused as refusal:
                outcomes.append(refusal)

    monkeypatch.setattr(scheduler_module.runs, "save", save)
    record = w.submit(sid, answers, d)
    monkeypatch.undo()
    assert len(outcomes) == 1 and isinstance(outcomes[0], Refused)
    drop = layout(root).drops / record.id
    assert sorted(p.name for p in drop.iterdir()) == ["a.txt", "context.json"]
    w.close()


def _cut_short_submit(root: Path, w: Scheduler, monkeypatch: pytest.MonkeyPatch) -> str:
    """Upload, approve and submit with the rename into drops cut short; the submission's ID."""
    answers = answers_for()
    sid = upload(root)
    d = approved(root, sid, answers)
    drops = layout(root).drops
    real_rename = os.rename

    def cut_short(src: Any, dst: Any, *a: Any, **k: Any) -> None:
        if Path(dst).parent == drops:
            raise OSError("cut short")
        real_rename(src, dst, *a, **k)

    monkeypatch.setattr(scheduler_module.os, "rename", cut_short)
    with pytest.raises(OSError, match="cut short"):
        w.submit(sid, answers, d)
    monkeypatch.setattr(scheduler_module.os, "rename", real_rename)
    return sid


def test_after_a_cut_short_rename_the_uploads_no_longer_accept_changes(root, fake_env, monkeypatch):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root))
    sid = _cut_short_submit(root, w, monkeypatch)
    body = b"Net sales were 7."
    with pytest.raises(Refused):
        submissions.add_file(layout(root), sid, "later.txt", io.BytesIO(body), len(body))
    w.close()


@pytest.mark.parametrize("restart", [False, True])
def test_a_move_finished_after_the_documents_changed_fails_the_run_and_moves_nothing(
    root, fake_env, monkeypatch, restart
):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root))
    sid = _cut_short_submit(root, w, monkeypatch)
    [saved] = load_all(layout(root))
    assert saved.digest  # the record keeps what was approved
    (layout(root).uploads / sid / "sealed" / "later.txt").write_bytes(b"Net sales were 8.")
    if restart:
        w.close()
        w = Scheduler(settings(root))
    w.step()
    w.step()
    [after] = load_all(layout(root))
    assert after.status == "failed"
    assert after.reason == "the submitted documents changed before the run could start"
    assert not (layout(root).drops / saved.id).exists()
    assert w._children == {}
    w.close()


def test_a_poisoned_record_fails_alone_and_the_next_run_still_starts(root, fake_env, caplog):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root))
    first, second = _submit_n(root, w, 2)
    w._put(replace(first, modules=("--cap", "1000")))  # a hand-edited record
    with caplog.at_level("ERROR"):
        w.step()
        w.step()
    by_id = {r.id: r for r in load_all(layout(root))}
    assert by_id[first.id].status == "failed"
    assert by_id[first.id].reason
    assert by_id[second.id].status == "running"
    assert w._children.keys() == {second.id}
    w.close()


@pytest.mark.parametrize("sid", ["", "x", "A" * 32, "0" * 31, "0" * 33, 5, None])
def test_a_malformed_submission_id_is_refused_before_any_record_is_looked_at(root, fake_env, sid):
    lay = layout(root)
    Scheduler(settings(root)).close()
    (lay.drops / "20261101-000000-01").mkdir()  # a folder with no record: recovery records it
    w = Scheduler(settings(root))
    with pytest.raises(Refused, match="unknown submission"):
        w.submit(sid, answers_for(), "anything")  # type: ignore[arg-type]
    w.close()


def test_a_transient_move_failure_is_retried_not_failed(root, fake_env, monkeypatch):
    fake_env({"sleep": 30})
    lay = layout(root)
    answers = answers_for()
    sid = upload(root)
    d = approved(root, sid, answers)
    w = Scheduler(settings(root))
    real_rename = os.rename
    failures = [2]  # submit's rename and the first poll's rename fail

    def flaky(src: Any, dst: Any, *a: Any, **k: Any) -> None:
        if Path(dst).parent == lay.drops and failures[0]:
            failures[0] -= 1
            raise OSError("transient")
        real_rename(src, dst, *a, **k)

    monkeypatch.setattr(scheduler_module.os, "rename", flaky)
    with pytest.raises(OSError):
        w.submit(sid, answers, d)
    w.step()
    [mid] = load_all(lay)
    assert mid.status == "queued", f"{mid.status}: {mid.reason}"
    w.step()
    monkeypatch.undo()
    [rec] = load_all(lay)
    assert rec.status in ("queued", "running"), f"{rec.status}: {rec.reason}"
    pump(w, lambda: [r.status for r in load_all(lay)] == ["running"])
    w.close()


def test_a_queued_submission_with_neither_folder_fails(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    w = Scheduler(settings(root))
    record = w.submit(sid, answers, approved(root, sid, answers))
    os.rename(layout(root).drops / record.id, layout(root).root / "gone")
    w.step()
    [after] = load_all(layout(root))
    assert after.status == "failed"
    w.close()


# ---- review round 2 ----


def test_fifty_submissions_in_a_day_do_not_block_a_new_one(root, fake_env, monkeypatch):
    fake_env({"sleep": 30})
    monkeypatch.setattr(submissions, "MAX_OPEN", 3)
    w = Scheduler(settings(root, max_running=3))
    _submit_n(root, w, 4)  # more than MAX_OPEN, all submitted
    lay = layout(root)
    assert submissions._open_folders(lay) == []
    assert submissions.new(lay)
    assert not [p for p in lay.uploads.iterdir() if (p / "sealed").exists()]
    w.close()


def test_a_failed_removal_of_the_moved_uploads_folder_is_logged_and_the_run_goes_on(
    root, fake_env, monkeypatch, caplog
):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root))
    answers = answers_for()
    sid = upload(root)
    real = submissions.shutil.rmtree

    def busy(path: Any, *a: Any, **k: Any) -> None:
        if Path(path).name == sid:  # only the uploads folder: the summary's cleanup still works
            raise OSError("busy")
        real(path, *a, **k)

    monkeypatch.setattr(submissions.shutil, "rmtree", busy)
    with caplog.at_level("WARNING", logger=submissions.__name__):
        record = w.submit(sid, answers, approved(root, sid, answers))
    assert "could not remove" in caplog.text
    assert (layout(root).drops / record.id / "a.txt").is_file()
    assert submissions._open_folders(layout(root)) == []
    w.close()


def test_a_cut_short_rename_finished_by_a_poll_also_removes_the_uploads_folder(
    root, fake_env, monkeypatch
):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root))
    sid = _cut_short_submit(root, w, monkeypatch)
    w.step()
    assert not (layout(root).uploads / sid).exists()
    w.close()


def test_a_planted_sealed_link_is_refused_by_submit_and_never_becomes_a_run(root, fake_env):
    fake_env({"sleep": 30})
    lay = layout(root)
    sid = upload(root)
    answers = answers_for()
    digest = approved(root, sid, answers)
    outside = root / "outside"
    outside.mkdir()
    (outside / "a.txt").write_bytes(b"Net sales were 100.")  # the same bytes: the digest matches
    (lay.uploads / sid / "sealed").symlink_to(outside, target_is_directory=True)
    w = Scheduler(settings(root))
    with pytest.raises(Refused):
        w.submit(sid, answers, digest)
    assert load_all(lay) == []
    assert not any(p.is_symlink() for p in lay.drops.iterdir())
    w.close()


def test_a_record_that_cannot_become_a_command_uses_no_daily_slot(root, fake_env):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root, max_running=3, max_per_day=2))
    first, second, third = _submit_n(root, w, 3)
    w._put(replace(first, modules=("--cap", "1000")))
    w.step()
    w.step()
    by_id = {r.id: r for r in load_all(layout(root))}
    assert by_id[first.id].status == "failed" and by_id[first.id].started_at == ""
    assert w._children.keys() == {second.id, third.id}  # the limit of 2 still held two runs
    w.close()


def test_the_recheck_of_a_cut_short_move_never_touches_context_json(root, fake_env, monkeypatch):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root))
    sid = _cut_short_submit(root, w, monkeypatch)
    [record] = w._with_status("queued")
    assert record.preset_modules
    assert record.submission == sid
    context = layout(root).uploads / sid / "sealed" / "context.json"
    assert context.is_file()
    assert not os.path.lexists(layout(root).drops / record.id)
    assert w._submission_approval_digest(record, context.parent) == record.digest
    before = context.read_bytes()
    seen = []

    def killed(folder, answers, **kwargs):
        assert folder == context.parent
        assert kwargs == {"preset_modules": record.preset_modules}
        seen.append(context.read_bytes())
        raise KeyboardInterrupt  # a kill inside the recheck

    with monkeypatch.context() as recheck:
        recheck.setattr(submissions, "folder_digest", killed)
        with pytest.raises(KeyboardInterrupt):
            w.step()
    assert seen == [before] and context.read_bytes() == before
    w.step()
    [record] = load_all(layout(root))
    assert record.status == "running"
    w.close()


def test_the_sweep_does_not_delete_the_files_of_a_queued_submission(root, fake_env, monkeypatch):
    fake_env({"sleep": 30})
    w = Scheduler(settings(root))
    sid = _cut_short_submit(root, w, monkeypatch)
    stale = (layout(root).uploads / sid).stat().st_mtime + submissions.STALE_SECONDS + 10
    real_rename = os.rename

    def refuse(src: Any, dst: Any, *a: Any, **k: Any) -> None:
        if Path(dst).parent == layout(root).drops:
            raise OSError("still cut short")
        real_rename(src, dst, *a, **k)

    monkeypatch.setattr(scheduler_module.os, "rename", refuse)
    w.clock = lambda: stale
    w.step()
    assert (layout(root).uploads / sid / "sealed" / "a.txt").is_file()
    assert [r.status for r in load_all(layout(root))] == ["queued"]
    monkeypatch.undo()
    w.step()
    w.step()
    assert [r.status for r in load_all(layout(root))] == ["running"]
    w.close()


def test_a_full_queue_refuses_a_submission_before_sealing_it(root, fake_env, monkeypatch):
    fake_env({"sleep": 30})
    monkeypatch.setattr(scheduler_module, "MAX_QUEUED", 2)
    w = Scheduler(settings(root, max_running=1))
    _submit_n(root, w, 2)
    answers = answers_for()
    sid = upload(root)
    digest = approved(root, sid, answers)
    with pytest.raises(Refused, match="too many runs are waiting; try again later"):
        w.submit(sid, answers, digest)
    assert (layout(root).uploads / sid / "files" / "a.txt").is_file()  # not sealed, not moved
    assert len(load_all(layout(root))) == 2
    w.step()  # one starts, one slot frees up in the queue
    w.step()
    assert w.submit(sid, answers, digest).status == "queued"
    w.close()


def test_an_id_filed_between_review_and_submit_is_refused_and_nothing_starts(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    sid = upload(root)
    d = approved(root, sid, answers)  # the page reviewed: "acme" was free for Acme Corp
    runs.save(
        layout(root),
        Record(
            "20261109-000009-01",
            PATHWAY,
            "Another Issuer plc",
            "finished",
            "t",
            issuer_id="acme",
            issuer_name="Another Issuer plc",
            as_of="2026-11-08",
        ),
    )
    w = Scheduler(settings(root))
    with pytest.raises(Refused, match='filed under the name "Another Issuer plc"'):
        w.submit(sid, answers, d)
    assert [r.id for r in load_all(layout(root))] == ["20261109-000009-01"]
    assert not list(layout(root).drops.iterdir())
    assert (layout(root).uploads / sid / "files").is_dir()  # unsealed: the files are still open
    w.close()


def test_the_same_issuer_resubmitting_under_its_own_id_is_accepted(root, fake_env):
    fake_env({"sleep": 30})
    answers = answers_for()
    layout(root).state.mkdir(parents=True, exist_ok=True)
    runs.save(
        layout(root),
        Record(
            "20261108-000001-01",
            PATHWAY,
            "Acme Corp",
            "finished",
            "t",
            issuer_id="acme",
            issuer_name="Acme Corp",
            as_of="2026-11-08",
        ),
    )
    sid = upload(root)
    w = Scheduler(settings(root))
    assert w.submit(sid, answers, approved(root, sid, answers)).status == "queued"
    w.close()


def test_scoped_custom_summary_queues_only_the_approved_phase_choices(root, fake_env):
    """Synthetic Acme Corp, 2026-11-09. Summary and queue only, with no child process."""
    answers = answers_for(modules=["CP-4", "CP-4D"], level="advanced", effort="fast")
    answers["context"]["run"]["pathway"] = "custom"
    sid = upload(root)
    lay = layout(root)
    summary = submissions.summary(lay, sid, answers)
    assert summary["error"] == ""
    assert summary["cap"] == "9"  # 0.29 + 0.42 + 0.37 + 7.17, rounded up
    assert summary["estimate"]["rows"][-1]["phases"] == [
        {"name": "Structural priority", "added": "Needed by Intercreditor control."},
        {"name": "Intercreditor control", "added": None},
    ]
    scheduler = Scheduler(settings(root))
    try:
        with pytest.raises(Refused, match="changed after approval"):
            scheduler.submit(sid, {**answers, "modules": ["CP-4", "CP-4B"]}, summary["digest"])
        record = scheduler.submit(sid, answers, summary["digest"])
        assert record.modules == ("CP-4", "CP-4D") and record.status == "queued"
        argv = runs.command(
            lay, record, lay.drops / record.id / "context.json", launcher=("launcher",), ruling=None
        )
        start = argv.index("--modules")
        assert argv[start + 1 : start + 3] == ["CP-4", "CP-4D"]
    finally:
        scheduler.close()
