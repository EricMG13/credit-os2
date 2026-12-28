import glob
import hashlib
import json
import os
from collections import Counter
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from deploy_workflow import http_base
from deploy_workflow.inbox import activity, runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import _REBUILD_FAILED
from deploy_workflow.model.budget import Budget
from deploy_workflow.run_events import EVENTS, append_event
from react_frontend import admission
from react_frontend import run_activity as ra
from react_frontend.run_activity import _FEED_LIMIT, _cap, _usage, listing, reply


def test_usage_separates_settled_charges_and_unknown_or_open_holds(tmp_path):
    budget = Budget(Decimal(20), tmp_path / "live")
    budget.reserve("settled", Decimal(2), config_id="sol-medium")
    budget.settle("settled", Decimal("1.25"))
    budget.reserve("unknown", Decimal(3), config_id="sol-medium")
    budget.settle("unknown", None)
    assert _usage(tmp_path) == {
        "spent": "4.25",
        "settled_spent": "1.25",
        "held": "3",
    }


def test_usage_counts_a_crash_left_reservation_as_held(tmp_path):
    budget = Budget(Decimal(20), tmp_path / "live")
    budget.reserve("open", Decimal(4), config_id="sol-medium")

    assert _usage(tmp_path) == {"spent": "4", "settled_spent": "0", "held": "4"}


def test_usage_is_unavailable_when_journal_cannot_be_read(tmp_path):
    (tmp_path / "live").mkdir()
    (tmp_path / "live" / "owner-run-audit").mkdir()
    (tmp_path / "live" / "owner-run-audit" / "reservations").write_text("bad")

    assert _usage(tmp_path) == {"spent": None, "settled_spent": None, "held": None}


def test_usage_does_not_report_zero_when_live_path_is_not_a_directory(tmp_path):
    (tmp_path / "live").write_text("unreadable", encoding="utf-8")

    assert _usage(tmp_path) == {"spent": None, "settled_spent": None, "held": None}


def test_activity_uses_recorded_selected_or_legacy_pathway_cap(tmp_path):
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    cases = (
        ("legacy-full", "credit_snapshot", "", "20"),
        # Lite's cap is USD 20 since 2026-11-25, so a legacy record's USD 20 is no longer lowered.
        ("legacy-lite", "lite_credit_assessment", "", "20"),
        ("selected-full", "credit_snapshot", "23", "23"),
    )
    for run_id, pathway, cap, expected in cases:
        record = runs.Record(
            id=run_id,
            pathway=pathway,
            folder=run_id,
            status="finished",
            claimed_at="2026-11-16T12:00:00Z",
            cap=cap,
        )
        runs.save(layout, record)
        (layout.runs / run_id).mkdir(parents=True)
        response = reply(layout, run_id)
        assert response.body["cap"] == expected


def test_activity_cap_missing_and_pinned_legacy_workflow_cap():
    assert _cap({}, None) is None
    assert _cap({"provider_cap_usd": "50.00"}, "25") == "50.00"


_RETRY = "To try again, choose Use this run's inputs on the run's page."
_ASK = "If it ends the same way again, ask whoever runs the service to check the run's"
_SERVICE_LOG_THEN_RETRY = (
    "Ask whoever runs the service to check the service's log, then choose Use this run's inputs on "
    "the run's page."
)
_NO_REASON = (
    f"The run ended before it finished, and the service recorded no reason. {_RETRY} {_ASK} log."
)
_PROVIDER = (
    "The run stopped because of a problem with a model provider call, not because it reached "
    f"the spending cap. {_RETRY}"
)
_CHECKER = f"The run stopped because a module's answer did not pass the checks. {_RETRY}"
_INTERRUPTED = f"The run was interrupted before it finished. {_RETRY}"
_RULING = (
    "The run stopped because the approval that lets the service make paid model calls was not in "
    "place for this setup. Starting it again will stop the same way until whoever runs the "
    "service puts it in place."
)
_UNCLASSIFIED = f"The run stopped for a reason the service did not classify. {_RETRY} {_ASK} log."
_NOT_LISTED = (
    "The run finished, but the library would not list it, so it has no report. "
    f"{_RETRY} {_ASK} record."
)
_DELIVERIES = (
    "The run finished, but the service did not find exactly one delivery for it, so it has no "
    f"report. {_RETRY} {_ASK} record."
)
_NOT_FILED = (
    "The run finished, but the service could not file its report. Ask whoever runs the service "
    "to check the service's log before starting it again."
)
_NOT_STARTED = f"The run could not be started, so it did not run. {_SERVICE_LOG_THEN_RETRY}"
_NOT_SAVED = (
    "The service stopped this run because it could not save the run's record. "
    f"{_SERVICE_LOG_THEN_RETRY}"
)
_NO_CONTEXT = f"The run's submission record was missing, so it was not started. {_RETRY}"
_NOT_REBUILT = (
    "The library could not be rebuilt, so runs that have ended wait to be filed. The service "
    "tries again on each check; if this stays, ask whoever runs the service to check the "
    "service's log."
)
_DIGEST = "6db777d690651e26d1fa6a9706bd571fa0f4fba908d022d6cfa87407d92b5585"
_REFUSED = (
    f"the delivery does not record CP-1's handoff (deliveries/{_DIGEST}/view.json is missing)"
)
# (what the scheduler stored, what the reader is shown). The shown text is written out here so the
# test does not depend on the production table.
_READER_REASONS = [
    ("stopped: provider", _PROVIDER),
    ("stopped: checker", _CHECKER),
    ("stopped: interrupted", _INTERRUPTED),
    ("stopped: ruling", _RULING),
    ("stopped: other", _UNCLASSIFIED),
    ("stopped: a kind this page does not know", _UNCLASSIFIED),
    (f"not listed: {_REFUSED}", _NOT_LISTED),
    ("not listed: CP-2D: its answer is not in a CP-OS request folder", _NOT_LISTED),
    ("expected one deliveries/*/delivery.json, found 2", _DELIVERIES),
    ("could not be filed: the issuer registry is corrupt", _NOT_FILED),
    ("could not be started: [Errno 13] Permission denied: 'launch.cmd'", _NOT_STARTED),
    (
        "stopped by the scheduler: its record could not be saved ([Errno 28] No space left)",
        _NOT_SAVED,
    ),
    (
        "no context.json in _engine/drops/20261117-080332-01; submit it again from the run page",
        _NO_CONTEXT,
    ),
]


def _save_ended(layout: Layout, status: runs.Status, reason: str) -> None:
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(
        layout,
        runs.Record(
            id="ended",
            pathway="credit_snapshot",
            folder="ended",
            status=status,
            claimed_at="2026-11-17T08:00:00Z",
            ended_at="2026-11-17T08:03:00Z",
            reason=reason,
        ),
    )
    (layout.runs / "ended").mkdir(parents=True, exist_ok=True)


@pytest.mark.parametrize(("stored", "shown"), _READER_REASONS)
def test_an_ended_runs_reason_reaches_the_page_in_the_readers_words(tmp_path, stored, shown):
    layout = Layout(tmp_path)
    _save_ended(layout, "failed", stored)

    assert listing(layout).body["ended"][0]["reason"] == shown
    assert reply(layout, "ended").body["reason"] == shown


@pytest.mark.parametrize(
    ("stored", "kind"),
    [
        ("stopped: checker", "checker"),
        ("stopped: provider", "provider"),
        ("stopped: interrupted", "interrupted"),
        ("stopped: ruling", "ruling"),
        ("stopped: other", ""),
        ("stopped: a kind this page does not know", ""),
        ("launcher exited 2; see logs/ended.log", ""),
        (f"not listed: {_REFUSED}", ""),
        ("expected one deliveries/*/delivery.json, found 2", ""),
        ("", ""),
    ],
)
def test_the_run_page_is_told_what_kind_of_stop_ended_a_run(tmp_path, stored, kind):
    """The page words a module's stop by the kind of stop (a checker stop is the module the checks
    refused); a failure the scheduler found after a clean exit, or one with no kind, names none."""
    layout = Layout(tmp_path)
    _save_ended(layout, "failed", stored)

    assert reply(layout, "ended").body["stopped_by"] == kind


@pytest.mark.parametrize("module", ["CP-1", "CP-5QL1", "CP-INVALID", "Report", None, 42])
def test_ak9_activity_projects_the_authoritative_stop_before_truncating_feed(tmp_path, module):
    layout = Layout(tmp_path)
    _save_ended(layout, "failed", "stopped: checker")
    directory = layout.runs / "ended"
    fields = {} if module is None else {"module": module}
    append_event(directory, "stopped", reason="checker", **fields)
    draft = {"at": "2026-11-17T08:03:00Z", "event": "draft_rejected", "module": "CP-1"}
    with (directory / EVENTS).open("a") as stream:
        stream.write((json.dumps(draft) + "\n") * _FEED_LIMIT)
    body = reply(layout, "ended").body
    assert body["stopped_module"] == ("CP-1" if module == "CP-1" else None)
    assert len(body["events"]) == _FEED_LIMIT
    assert all(event["kind"] == "draft_rejected" for event in body["events"])


def test_activity_omits_the_causal_module_for_a_legacy_stop(tmp_path):
    layout = Layout(tmp_path)
    _save_ended(layout, "failed", "stopped: checker")
    (layout.runs / "ended" / EVENTS).write_text('{"event":"stopped","reason":"checker"}\n')
    assert "stopped_module" not in reply(layout, "ended").body


@pytest.mark.parametrize("audit_accepted", [False, True])
def test_legacy_checker_stop_preserves_ambiguity_from_a_hidden_audit(tmp_path, audit_accepted):
    layout = Layout(tmp_path)
    _save_ended(layout, "failed", "stopped: checker")
    directory = layout.runs / "ended"
    audit = "CP-5QL1"
    events = [
        {"event": "launch_started"},
        {"event": "module_started", "module": "CP-0"},
        {"event": "module_accepted", "module": "CP-0"},
        {"event": "module_started", "module": "CP-1"},
        {"event": "module_accepted", "module": "CP-1"},
        {"event": "module_started", "module": audit},
        {"event": "module_started", "module": "CP-2"},
    ]
    if audit_accepted:
        events.append({"event": "module_accepted", "module": audit})
    # A pre-attribution launcher omitted the field. The current event writer would add it.
    events.append({"event": "stopped", "reason": "checker"})
    raw = "".join(
        json.dumps({"at": f"2026-11-17T08:02:{second:02d}Z", **event}) + "\n"
        for second, event in enumerate(events)
    )
    (directory / EVENTS).write_text(raw, encoding="utf-8")

    body = reply(layout, "ended").body
    assert ["CP-2", "stopped"] in body["modules"]
    assert all(code != audit for code, _ in body["modules"])
    assert all(event.get("module") != audit for event in body["events"])
    if audit_accepted:
        assert "stopped_module" not in body
    else:
        assert body["stopped_module"] is None


@pytest.mark.parametrize("code", [2, 3221225786, -9, -1073741510])
def test_a_launcher_exit_reaches_the_page_in_the_readers_words(tmp_path, code):
    """The stored text is what ``runs.outcome`` writes, so a signal-killed launcher (a negative
    exit code) is the case the scheduler really stores."""
    layout = Layout(tmp_path)
    record = runs.Record(
        id="ended",
        pathway="credit_snapshot",
        folder="ended",
        status="running",
        claimed_at="2026-11-17T08:00:00Z",
    )
    status, stored = runs.outcome(layout, record, code)
    assert (status, stored) == ("failed", f"launcher exited {code}; see logs/ended.log")
    _save_ended(layout, status, stored)

    assert listing(layout).body["ended"][0]["reason"] == _NO_REASON
    assert reply(layout, "ended").body["reason"] == _NO_REASON


@pytest.mark.parametrize(
    "stored",
    ["the run's process ended without a result", "Provider error"],
)
def test_a_reason_that_is_already_plain_or_unknown_is_sent_as_stored(tmp_path, stored):
    layout = Layout(tmp_path)
    _save_ended(layout, "capped", stored)

    assert listing(layout).body["ended"][0]["reason"] == stored
    assert reply(layout, "ended").body["reason"] == stored


def test_the_listing_sends_the_held_note_without_the_service_root(tmp_path):
    layout = Layout(tmp_path)
    root = layout.root.resolve()
    activity.write(layout, {"updated": "", "held": f"waiting on {root}/inbox/a.pdf", "runs": []})

    assert listing(layout).body["held"] == f"waiting on {Path('inbox') / 'a.pdf'}"


def _hold_a_queued_run(layout: Layout, held: str) -> None:
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(
        layout,
        runs.Record(
            id="queued",
            pathway="credit_snapshot",
            folder="queued",
            status="queued",
            claimed_at="2026-11-17T08:00:00Z",
        ),
    )
    (layout.runs / "queued").mkdir(parents=True, exist_ok=True)
    activity.write(layout, {"updated": "", "held": held, "runs": []})


@pytest.mark.parametrize(
    ("error", "after", "shown"),
    [
        ("update_library.py not found", "", _NOT_REBUILT),
        (
            "[Errno 13] Permission denied: '{root}/library/index.html'",
            "",
            _NOT_REBUILT,
        ),
        (
            "locked",
            "; daily limit of 1 runs reached; waiting until tomorrow",
            f"{_NOT_REBUILT} Daily limit of 1 runs reached; waiting until tomorrow",
        ),
    ],
)
def test_the_librarys_rebuild_note_reaches_the_page_without_the_error(
    tmp_path, error, after, shown
):
    """The held note is what the scheduler writes: ``_REBUILD_FAILED`` with the error, joined to
    any other note with a semicolon. The error text is logged by the scheduler, not sent."""
    layout = Layout(tmp_path)
    held = _REBUILD_FAILED.format(error.format(root=layout.root.resolve())) + after
    _hold_a_queued_run(layout, held)

    assert listing(layout).body["held"] == shown
    assert reply(layout, "queued").body["held_reason"] == shown


def test_turn_limit_stop_is_distinct_from_checker_rejection(tmp_path):
    from deploy_workflow.run_events import ModuleNotAccepted, stop_fields

    turn_error = ModuleNotAccepted(
        "cpos_live_not_accepted: CP-1 not accepted within bounds",
        (),
        turn_limit_exhausted=True,
    )
    assert stop_fields(turn_error) == {"reason": "turn_limit"}

    checker_error = ModuleNotAccepted(
        "cpos_live_not_accepted: CP-1 not accepted within bounds",
        ("CP-1: bad table",),
    )
    assert stop_fields(checker_error) == {"reason": "checker"}

    layout = Layout(tmp_path)
    _save_ended(layout, "failed", "stopped: turn_limit")
    body = reply(layout, "ended").body
    assert body["stopped_by"] == "turn_limit"
    assert "turn limit" in body["reason"].casefold()
    assert "did not pass the checks" not in body["reason"]


def test_context_limit_stop_is_distinct_from_other(tmp_path):
    from deploy_workflow.run_events import stop_fields

    err = ValueError(
        "CP-3 compact prompt exceeds estimated input/combined limits "
        "(120,000/152,000; limits 100,000/160,000; serialized-byte estimate)"
    )
    assert stop_fields(err) == {"reason": "context_limit"}

    layout = Layout(tmp_path)
    _save_ended(layout, "failed", "stopped: context_limit")
    body = reply(layout, "ended").body
    assert body["stopped_by"] == "context_limit"
    assert "context limit" in body["reason"].casefold()
    assert "did not classify" not in body["reason"]
    assert listing(layout).body["ended"][0]["reason"] == body["reason"]


def test_structured_stop_prefix_takes_precedence_over_compact_prompt_substring():
    from deploy_workflow.run_events import stop_fields

    checker_err = RuntimeError(
        "cpos_module_failed: CP-3 checker failed because compact prompt exceeds expected detail"
    )
    assert stop_fields(checker_err) == {"reason": "checker"}

    interrupted_err = RuntimeError("cpos_interrupted: compact prompt exceeds check interrupted")
    assert stop_fields(interrupted_err) == {"reason": "interrupted"}

    provider_err = RuntimeError("cpos_live_stopped: compact prompt exceeds notice")
    assert stop_fields(provider_err) == {"reason": "provider"}

    budget_err = RuntimeError("cpos_live_stopped: overrun=True compact prompt exceeds notice")
    assert stop_fields(budget_err) == {"reason": "budget"}

    context_err = ValueError("CP-3 compact prompt exceeds estimated input/combined limits")
    assert stop_fields(context_err) == {"reason": "context_limit"}


def _seed_news_pack_run(
    tmp_path: Path,
    *,
    run_id: str = "case-np",
    tamper_source: bool = False,
    symlink_review: bool = False,
    write_view: bool = True,
) -> Layout:
    import hashlib
    import json

    from deploy_workflow.run_events import append_event

    def sha(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True, exist_ok=True)
    record = runs.Record(
        id=run_id,
        folder=run_id,
        pathway="credit_snapshot",
        status="finished",
        claimed_at="2026-12-08T00:00:00Z",
        started_at="2026-12-08T00:01:00Z",
        ended_at="2026-12-08T00:11:44Z",
        issuer_id="alsn",
        issuer_name="Allison Transmission",
        as_of="2026-11-13",
        resumed_from="prior-stopped",
        retained_modules=("CP-0",),
    )
    runs.save(layout, record)
    directory = layout.runs / run_id
    directory.mkdir(parents=True, exist_ok=True)

    cp0_raw = b"# CP-0\n\n## Findings\n\n### Bottom line\nSources read.\n"
    cp1_raw = b"# CP-1\n\n## Findings\n\n### Bottom line\nFoundation complete.\n"
    cp_news_raw = b"# CP-NEWS\n\n## Findings\n\n### Bottom line\nNot assessable: coverage gap.\n"
    instr = "Recorded instructions."
    run_meta = {
        "run_id": f"alsn-2026-11-13-credit_snapshot-{runs.config_for(record.model, record.effort)}",
        "issuer_id": "alsn",
        "issuer_name": "Allison Transmission",
        "as_of": "2026-11-13",
        "pathway": "credit_snapshot",
        "requested_modules": ["CP-0", "CP-1", "CP-NEWS"],
    }
    filing_sha = "a" * 64
    sealed_sha = "b" * 64
    view_bytes = b'{"schema":"news_pack_model_view/1","items":[]}'
    view_sha = sha(view_bytes)
    if write_view:
        inputs_dir = directory / "inputs"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        (inputs_dir / "news_pack_view.json").write_bytes(view_bytes)
    workflow = {
        "run": run_meta,
        "instructions": {
            code: {"path": f"instructions/{code}.md", "sha256": sha(instr.encode())}
            for code in ("CP-0", "CP-1", "CP-NEWS")
        },
        "sources": {
            "filing.txt": {"path": "inputs/filing.txt", "sha256": filing_sha},
            "news_pack_sealed.json": {"path": "inputs/news_pack_sealed.json", "sha256": sealed_sha},
        },
        "retained_handoffs": {
            "CP-0": {
                "path": "inputs/retained/CP-0.md",
                "sha256": sha(cp0_raw),
                "source_hashes": {"filing.txt": filing_sha},
                "upstream": {},
            }
        },
        "execution": "live-provider",
    }
    (directory / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
    (directory / "identity.json").write_text(json.dumps({"run": run_meta}), encoding="utf-8")

    def write_attempt(
        module_id: str,
        sources: dict[str, str],
        handoffs: dict[str, str],
        raw: bytes,
        *,
        retained_sha: str | None = None,
    ) -> None:
        inputs = {
            "run": run_meta,
            "module_id": module_id,
            "instructions": instr,
            "sources": sources,
            "handoffs": handoffs,
            "retained_response_sha256": retained_sha,
        }
        fp = sha(json.dumps(inputs, sort_keys=True).encode())
        mod_dir = directory / "requests" / module_id / fp
        mod_dir.mkdir(parents=True)
        (mod_dir / "1.request.json").write_text(
            json.dumps({**inputs, "attempt": 1, "feedback": []}), encoding="utf-8"
        )
        (mod_dir / "1.response.md").write_bytes(raw)
        review_raw = json.dumps({"response_sha256": sha(raw), "issues": []})
        review_path = mod_dir / "1.review.json"
        if symlink_review and module_id == "CP-0":
            outside = tmp_path / "outside-review.json"
            outside.write_text(review_raw, encoding="utf-8")
            review_path.symlink_to(outside)
        else:
            review_path.write_text(review_raw, encoding="utf-8")
        append_event(directory, "module_started", module=module_id)
        append_event(directory, "module_accepted", module=module_id)

    write_attempt(
        "CP-0",
        {"filing.txt": "f" * 64 if tamper_source else filing_sha},
        {},
        cp0_raw,
        retained_sha=sha(cp0_raw),
    )
    write_attempt("CP-1", {"filing.txt": filing_sha}, {"CP-0": sha(cp0_raw)}, cp1_raw)
    write_attempt(
        "CP-NEWS",
        {"filing.txt": filing_sha, "news_pack_view.json": view_sha},
        {"CP-0": sha(cp0_raw), "CP-1": sha(cp1_raw)},
        cp_news_raw,
    )
    return layout


def test_module_outputs_resolves_for_news_pack_and_retained_handoffs_runs(tmp_path: Path) -> None:
    layout = _seed_news_pack_run(tmp_path)
    body = reply(layout, "case-np").body
    assert body["module_outputs"] is not None
    by_mod = {row["module"]: row for row in body["module_outputs"]}
    assert by_mod["CP-0"]["assessment"] == "readable"
    assert by_mod["CP-0"]["provenance"] == "retained-response"
    assert by_mod["CP-1"]["assessment"] == "readable"
    assert by_mod["CP-1"]["provenance"] == "new-response"
    assert by_mod["CP-NEWS"]["assessment"] == "not-assessable"
    assert by_mod["CP-NEWS"]["provenance"] == "new-response"


def test_module_outputs_still_refuses_tampered_source_or_symlink_with_news_pack(
    tmp_path: Path,
) -> None:
    tampered = _seed_news_pack_run(tmp_path / "tamper", tamper_source=True)
    by_mod_tamper = {
        row["module"]: row for row in reply(tampered, "case-np").body["module_outputs"]
    }
    assert by_mod_tamper["CP-0"]["assessment"] is None

    linked = _seed_news_pack_run(tmp_path / "link", symlink_review=True)
    by_mod_link = {row["module"]: row for row in reply(linked, "case-np").body["module_outputs"]}
    assert by_mod_link["CP-0"]["assessment"] is None


def test_listing_marks_all_eligible_stopped_runs_resumable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.run_start import submissions

    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    for rid, minute, parent, status in (
        ("stop-oldest", 10, "", "failed"),
        ("stop-middle", 20, "", "capped"),
        ("stop-newest", 30, "", "interrupted"),
        ("stop-active", 40, "", "failed"),
        ("live-child", 45, "stop-active", "running"),
        ("stop-done-parent", 50, "", "failed"),
        ("done-child", 55, "stop-done-parent", "finished"),
    ):
        runs.save(
            layout,
            runs.Record(
                id=rid,
                pathway="credit_snapshot",
                folder=rid,
                status=status,
                claimed_at=f"2026-12-08T00:{minute:02d}:00Z",
                started_at=f"2026-12-08T00:{minute:02d}:05Z",
                ended_at="" if status == "running" else f"2026-12-08T00:{minute:02d}:30Z",
                resumed_from=parent,
            ),
        )
        (layout.runs / rid).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(submissions, "can_resume_fast", lambda *_a, **_k: True)
    ended = {item["id"]: item for item in listing(layout).body["ended"]}
    assert ended["stop-oldest"].get("resumable") is True
    assert ended["stop-middle"].get("resumable") is True
    assert ended["stop-newest"].get("resumable") is True
    assert ended["stop-active"].get("active_resume") == "live-child"
    assert "resumable" not in ended["stop-done-parent"]


def test_response_assessment_and_reply_emit_delivered_with_gaps_with_not_assessable_precedence(
    tmp_path: Path,
) -> None:
    from deploy_workflow.run_events import append_event
    from react_frontend.library_cards import response_assessment

    chart_gap_md = (
        b"## Findings\n"
        b"### Bottom line\nSolid liquidity.\n\n"
        b"### Chart data: EBITDA bridge\n"
        b"| Step | Amount | Reporting unit | Basis and limitation |\n"
        b"| --- | --- | --- | --- |\n"
        b"| Reported EBITDA | Not supplied: bridge missing in filing | US$m | Filing |\n"
    )
    restricted_md = (
        b"---\ncommittee_status: Restricted\n---\n\n"
        b"## Findings\n### Bottom line\nRestricted view.\n"
    )
    draft_md = (
        b"---\ncommittee_status: draft only\n---\n\n## Findings\n### Bottom line\nDraft view.\n"
    )
    blocked_and_gap_md = (
        b"---\ncommittee_status: Restricted\n---\n\n"
        b"## Findings\n### Bottom line\nNot assessable: inputs missing.\n"
    )
    assert response_assessment(chart_gap_md) == "delivered-with-gaps"
    assert response_assessment(restricted_md) == "delivered-with-gaps"
    assert response_assessment(draft_md) == "delivered-with-gaps"
    assert response_assessment(blocked_and_gap_md) == "not-assessable"

    # End-to-end /connected/runs/<id> module_outputs via run_activity.reply
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    record = runs.Record(
        id="case-gaps",
        pathway="custom",
        folder="case-gaps",
        status="finished",
        claimed_at="2026-12-08T00:00:00Z",
        started_at="2026-12-08T00:00:05Z",
        ended_at="2026-12-08T00:01:00Z",
        issuer_id="gaps",
        issuer_name="Gap Co",
        as_of="2026-12-08",
        modules=("CP-0", "CP-1", "CP-1A"),
    )
    runs.save(layout, record)
    directory = layout.runs / "case-gaps"
    for folder in ("inputs", "requests"):
        (directory / folder).mkdir(parents=True)
    instr = "Follow instructions."
    filing_sha = "a" * 64
    run_meta = {
        "run_id": f"gaps-2026-12-08-custom-{runs.config_for(record.model, record.effort)}",
        "issuer_id": "gaps",
        "issuer_name": "Gap Co",
        "as_of": "2026-12-08",
        "pathway": "custom",
        "requested_modules": ["CP-0", "CP-1", "CP-1A"],
    }
    workflow = {
        "run": run_meta,
        "instructions": {
            m: {
                "path": f"instructions/{m}.txt",
                "sha256": hashlib.sha256(instr.encode()).hexdigest(),
            }
            for m in ("CP-0", "CP-1", "CP-1A")
        },
        "sources": {"filing.txt": {"path": "inputs/filing.txt", "sha256": filing_sha}},
        "execution": "live-provider",
    }
    (directory / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
    (directory / "identity.json").write_text(json.dumps({"run": run_meta}), encoding="utf-8")

    from deploy_workflow.owners.cpos import dependencies

    def sha(blob: bytes) -> str:
        return hashlib.sha256(blob).hexdigest()

    deps = dependencies(("CP-0", "CP-1", "CP-1A"))
    handoffs: dict[str, str] = {}
    for code, raw in (
        ("CP-0", chart_gap_md),
        ("CP-1", restricted_md),
        ("CP-1A", blocked_and_gap_md),
    ):
        upstream = {dep: handoffs[dep] for dep in sorted(deps[code])}
        inputs = {
            "run": run_meta,
            "module_id": code,
            "instructions": instr,
            "sources": {"filing.txt": filing_sha},
            "handoffs": upstream,
            "retained_response_sha256": None,
        }
        fp = sha(json.dumps(inputs, sort_keys=True).encode())
        mod_dir = directory / "requests" / code / fp
        mod_dir.mkdir(parents=True)
        (mod_dir / "1.request.json").write_text(
            json.dumps({**inputs, "attempt": 1, "feedback": []}), encoding="utf-8"
        )
        (mod_dir / "1.response.md").write_bytes(raw)
        (mod_dir / "1.review.json").write_text(
            json.dumps({"response_sha256": sha(raw), "issues": []}), encoding="utf-8"
        )
        append_event(directory, "module_started", module=code)
        append_event(directory, "module_accepted", module=code)
        handoffs[code] = sha(raw)

    by_mod = {row["module"]: row for row in reply(layout, "case-gaps").body["module_outputs"]}
    assert by_mod["CP-0"]["assessment"] == "delivered-with-gaps"
    assert by_mod["CP-1"]["assessment"] == "delivered-with-gaps"
    assert by_mod["CP-1A"]["assessment"] == "not-assessable"


def test_cpnews_missing_or_tampered_view_fails_closed(tmp_path: Path) -> None:
    missing_view = _seed_news_pack_run(tmp_path / "missing-view")
    # Remove news_pack_view.json from CP-NEWS request while news_pack_sealed.json stays in workflow
    np_dir = next((missing_view.runs / "case-np" / "requests" / "CP-NEWS").iterdir())
    req = json.loads((np_dir / "1.request.json").read_text(encoding="utf-8"))
    del req["sources"]["news_pack_view.json"]
    inputs = {k: v for k, v in req.items() if k not in {"attempt", "feedback"}}
    new_fp = hashlib.sha256(
        json.dumps(inputs, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    ).hexdigest()
    new_dir = np_dir.parent / new_fp
    np_dir.rename(new_dir)
    (new_dir / "1.request.json").write_text(json.dumps(req), encoding="utf-8")
    by_mod = {row["module"]: row for row in reply(missing_view, "case-np").body["module_outputs"]}
    assert by_mod["CP-NEWS"]["assessment"] is None

    # On-disk inputs/news_pack_view.json hash mismatch also refuses CP-NEWS
    disk_mismatch = _seed_news_pack_run(tmp_path / "disk-mismatch")
    inputs_dir = disk_mismatch.runs / "case-np" / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    (inputs_dir / "news_pack_view.json").write_bytes(b"tampered")
    by_mod_disk = {
        row["module"]: row for row in reply(disk_mismatch, "case-np").body["module_outputs"]
    }
    assert by_mod_disk["CP-NEWS"]["assessment"] is None


def test_cpnews_absent_disk_view_without_workflow_pin_refuses_forged_request_hash(
    tmp_path: Path,
) -> None:
    """M-1 causal test: absent inputs/news_pack_view.json with forged request hash fails closed."""
    from deploy_workflow.run_events import append_event

    def sha(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    layout = _seed_news_pack_run(tmp_path, run_id="case-forged", write_view=False)
    directory = layout.runs / "case-forged"
    workflow = json.loads((directory / "workflow.json").read_text(encoding="utf-8"))
    run_meta = workflow["run"]
    filing_sha = workflow["sources"]["filing.txt"]["sha256"]
    cp0_dir = next((directory / "requests" / "CP-0").iterdir())
    cp1_dir = next((directory / "requests" / "CP-1").iterdir())
    cp0_sha = sha((cp0_dir / "1.response.md").read_bytes())
    cp1_sha = sha((cp1_dir / "1.response.md").read_bytes())
    instr = json.loads((cp0_dir / "1.request.json").read_text(encoding="utf-8"))["instructions"]

    forged_raw = b"# CP-NEWS\n\n## Findings\n\n### Bottom line\nForged news view claim.\n"
    forged_inputs = {
        "run": run_meta,
        "module_id": "CP-NEWS",
        "instructions": instr,
        "sources": {"filing.txt": filing_sha, "news_pack_view.json": "f" * 64},
        "handoffs": {"CP-0": cp0_sha, "CP-1": cp1_sha},
        "retained_response_sha256": None,
    }
    for old in (directory / "requests" / "CP-NEWS").iterdir():
        for child in old.iterdir():
            child.unlink()
        old.rmdir()
    fp = sha(json.dumps(forged_inputs, sort_keys=True).encode())
    mod_dir = directory / "requests" / "CP-NEWS" / fp
    mod_dir.mkdir(parents=True)
    (mod_dir / "1.request.json").write_text(
        json.dumps({**forged_inputs, "attempt": 1, "feedback": []}), encoding="utf-8"
    )
    (mod_dir / "1.response.md").write_bytes(forged_raw)
    (mod_dir / "1.review.json").write_text(
        json.dumps({"response_sha256": sha(forged_raw), "issues": []}), encoding="utf-8"
    )
    append_event(directory, "module_started", module="CP-NEWS")
    append_event(directory, "module_accepted", module="CP-NEWS")

    assert not (directory / "inputs" / "news_pack_view.json").exists()
    by_mod = {row["module"]: row for row in reply(layout, "case-forged").body["module_outputs"]}
    assert by_mod["CP-NEWS"] == {
        "module": "CP-NEWS",
        "assessment": None,
        "provenance": None,
        "response_sha256": None,
    }

    # Symlinked inputs/news_pack_view.json also fails closed even when matching request hash.
    outside = tmp_path / "outside-view.json"
    outside.write_bytes(b'{"schema":"news_pack_model_view/1","items":[]}')
    outside_sha = sha(outside.read_bytes())
    symlink_layout = _seed_news_pack_run(tmp_path / "symlink-view", write_view=False)
    sym_dir = symlink_layout.runs / "case-np"
    (sym_dir / "inputs").mkdir(parents=True, exist_ok=True)
    (sym_dir / "inputs" / "news_pack_view.json").symlink_to(outside)
    sym_wf = json.loads((sym_dir / "workflow.json").read_text(encoding="utf-8"))
    sym_wf["sources"]["news_pack_view.json"] = {
        "path": "inputs/news_pack_view.json",
        "sha256": outside_sha,
    }
    (sym_dir / "workflow.json").write_text(json.dumps(sym_wf), encoding="utf-8")
    by_mod_sym = {
        row["module"]: row for row in reply(symlink_layout, "case-np").body["module_outputs"]
    }
    assert by_mod_sym["CP-NEWS"] == {
        "module": "CP-NEWS",
        "assessment": None,
        "provenance": None,
        "response_sha256": None,
    }


def test_cpnews_absent_disk_view_resolves_when_pinned_in_workflow_or_retained(
    tmp_path: Path,
) -> None:
    """Valid runs with workflow sources pin or retained CP-NEWS source_hashes still pass."""

    def sha(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    # 1. Retained CP-NEWS pinned via workflow["retained_handoffs"]["CP-NEWS"]["source_hashes"]
    ret_layout = _seed_news_pack_run(tmp_path / "retained", write_view=False)
    ret_dir = ret_layout.runs / "case-np"
    wf = json.loads((ret_dir / "workflow.json").read_text(encoding="utf-8"))
    np_dir = next((ret_dir / "requests" / "CP-NEWS").iterdir())
    req = json.loads((np_dir / "1.request.json").read_text(encoding="utf-8"))
    cp_news_raw = (np_dir / "1.response.md").read_bytes()
    cp_news_sha = sha(cp_news_raw)
    req["retained_response_sha256"] = cp_news_sha
    req_inputs = {k: v for k, v in req.items() if k not in {"attempt", "feedback"}}
    new_fp = sha(json.dumps(req_inputs, sort_keys=True).encode())
    new_dir = np_dir.parent / new_fp
    np_dir.rename(new_dir)
    (new_dir / "1.request.json").write_text(json.dumps(req), encoding="utf-8")
    wf["retained_handoffs"]["CP-NEWS"] = {
        "path": "inputs/retained/CP-NEWS.md",
        "sha256": cp_news_sha,
        "source_hashes": dict(req["sources"]),
        "upstream": dict(req["handoffs"]),
    }
    (ret_dir / "workflow.json").write_text(json.dumps(wf), encoding="utf-8")
    by_mod_ret = {row["module"]: row for row in reply(ret_layout, "case-np").body["module_outputs"]}
    assert by_mod_ret["CP-NEWS"] == {
        "module": "CP-NEWS",
        "assessment": "not-assessable",
        "provenance": "retained-response",
        "response_sha256": cp_news_sha,
    }

    # 2. Pinned via workflow["sources"]["news_pack_view.json"]
    pin_layout = _seed_news_pack_run(tmp_path / "pinned", write_view=False)
    pin_dir = pin_layout.runs / "case-np"
    pin_wf = json.loads((pin_dir / "workflow.json").read_text(encoding="utf-8"))
    pin_np_dir = next((pin_dir / "requests" / "CP-NEWS").iterdir())
    pin_req = json.loads((pin_np_dir / "1.request.json").read_text(encoding="utf-8"))
    pin_wf["sources"]["news_pack_view.json"] = {
        "path": "inputs/news_pack_view.json",
        "sha256": pin_req["sources"]["news_pack_view.json"],
    }
    (pin_dir / "workflow.json").write_text(json.dumps(pin_wf), encoding="utf-8")
    by_mod_pin = {row["module"]: row for row in reply(pin_layout, "case-np").body["module_outputs"]}
    assert by_mod_pin["CP-NEWS"]["assessment"] == "not-assessable"
    assert by_mod_pin["CP-NEWS"]["provenance"] == "new-response"


def test_news_pack_and_retained_run_emits_no_spurious_unknown_warnings(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L-4 causal test: news-pack/retained runs skip run_metadata and emit zero WARNINGs."""
    import logging

    import react_frontend.run_activity as ra

    layout = _seed_news_pack_run(tmp_path / "np-retained")
    called = False

    def fail_if_called(*_args: object, **_kwargs: object) -> None:
        nonlocal called
        called = True
        raise AssertionError("run_metadata.module_outputs must not be called for news-pack runs")

    monkeypatch.setattr(ra, "module_outputs", fail_if_called)
    with caplog.at_level(logging.WARNING):
        body = reply(layout, "case-np").body
    assert not called
    assert body["module_outputs"] is not None
    by_mod = {row["module"]: row for row in body["module_outputs"]}
    assert by_mod["CP-0"]["assessment"] == "readable"
    assert by_mod["CP-1"]["assessment"] == "readable"
    assert by_mod["CP-NEWS"]["assessment"] == "not-assessable"
    warnings = [
        rec.getMessage()
        for rec in caplog.records
        if rec.levelno >= logging.WARNING and rec.name.startswith("react_frontend")
    ]
    assert warnings == []

    # Standard (non-news-pack, non-retained) run still delegates to run_metadata.module_outputs.
    std_layout = _seed_news_pack_run(tmp_path / "standard")
    std_dir = std_layout.runs / "case-np"
    std_wf = json.loads((std_dir / "workflow.json").read_text(encoding="utf-8"))
    del std_wf["sources"]["news_pack_sealed.json"]
    std_wf["retained_handoffs"] = {}
    (std_dir / "workflow.json").write_text(json.dumps(std_wf), encoding="utf-8")
    monkeypatch.undo()
    standard_calls = 0
    real_module_outputs = ra.module_outputs

    def spy_module_outputs(
        directory: Path, record: runs.Record
    ) -> list[dict[str, str | None]] | None:
        nonlocal standard_calls
        standard_calls += 1
        return real_module_outputs(directory, record)

    monkeypatch.setattr(ra, "module_outputs", spy_module_outputs)
    reply(std_layout, "case-np")
    assert standard_calls == 1


def test_standard_module_outputs_delegates_and_matches_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typing import Any

    from deploy_workflow.run_events import append_event
    from react_frontend import run_activity as ra
    from react_frontend import run_metadata

    def sha(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    record = runs.Record(
        id="std-case",
        folder="std-case",
        pathway="credit_snapshot",
        status="finished",
        claimed_at="2026-12-08T00:00:00Z",
        issuer_id="iss",
        issuer_name="Issuer",
        as_of="2026-12-08",
    )
    runs.save(layout, record)
    directory = layout.runs / "std-case"
    directory.mkdir(parents=True)
    instr = "Recorded instructions."
    raw = b"# CP-0\n\n## Findings\n\n### Bottom line\nClean source set.\n"
    run_meta: dict[str, Any] = {
        "run_id": f"iss-2026-12-08-credit_snapshot-{runs.config_for(record.model, record.effort)}",
        "issuer_id": "iss",
        "issuer_name": "Issuer",
        "as_of": "2026-12-08",
        "pathway": "credit_snapshot",
        "requested_modules": ["CP-0"],
    }
    workflow: dict[str, Any] = {
        "run": run_meta,
        "instructions": {"CP-0": {"path": "instructions/CP-0.md", "sha256": sha(instr.encode())}},
        "sources": {"filing.txt": {"path": "inputs/filing.txt", "sha256": "a" * 64}},
        "retained_handoffs": {},
    }
    (directory / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
    (directory / "identity.json").write_text(json.dumps({"run": run_meta}), encoding="utf-8")
    inputs: dict[str, Any] = {
        "run": run_meta,
        "module_id": "CP-0",
        "instructions": instr,
        "sources": {"filing.txt": "a" * 64},
        "handoffs": {},
        "retained_response_sha256": None,
    }
    fp = sha(json.dumps(inputs, sort_keys=True).encode())
    mod_dir = directory / "requests" / "CP-0" / fp
    mod_dir.mkdir(parents=True)
    (mod_dir / "1.request.json").write_text(
        json.dumps({**inputs, "attempt": 1, "feedback": []}), encoding="utf-8"
    )
    (mod_dir / "1.response.md").write_bytes(raw)
    (mod_dir / "1.review.json").write_text(
        json.dumps({"response_sha256": sha(raw), "issues": []}), encoding="utf-8"
    )
    append_event(directory, "module_started", module="CP-0")
    append_event(directory, "module_accepted", module="CP-0")

    policy = Mock(wraps=run_metadata._module_outputs_with_policy)
    monkeypatch.setattr(run_metadata, "_module_outputs_with_policy", policy)
    activity_outputs = ra._module_outputs(directory, record)
    resolve_standard = run_metadata._resolve_module_outputs
    standard_calls = sum(c.args[2] is resolve_standard for c in policy.call_args_list)
    assert standard_calls == 1
    assert activity_outputs == [
        {
            "module": "CP-0",
            "assessment": "readable",
            "provenance": "new-response",
            "response_sha256": sha(raw),
        }
    ]
    assert activity_outputs == run_metadata.module_outputs(directory, record)


def test_module_outputs_invokes_spy_when_both_activity_and_metadata_patched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.run_events import EVENTS
    from react_frontend import run_activity as ra
    from react_frontend import run_metadata

    record = runs.Record(
        id="spy-case",
        folder="spy-case",
        pathway="credit_snapshot",
        status="finished",
        claimed_at="2026-12-08T00:00:00Z",
        issuer_id="iss",
        issuer_name="Issuer",
        as_of="2026-12-08",
    )
    directory = tmp_path / "spy-case"
    directory.mkdir()
    run_meta = {
        "run_id": f"iss-2026-12-08-credit_snapshot-{runs.config_for(record.model, record.effort)}",
        "issuer_id": "iss",
        "issuer_name": "Issuer",
        "as_of": "2026-12-08",
        "pathway": "credit_snapshot",
    }
    (directory / "workflow.json").write_text(
        json.dumps({"run": run_meta, "instructions": {}}), encoding="utf-8"
    )
    (directory / "identity.json").write_text(json.dumps({"run": run_meta}), encoding="utf-8")
    (directory / EVENTS).write_text("", encoding="utf-8")

    calls = 0
    real_module_outputs = ra.module_outputs

    def spy(dir_path: Path, rec: runs.Record) -> list[dict[str, str | None]] | None:
        nonlocal calls
        calls += 1
        return real_module_outputs(dir_path, rec)

    monkeypatch.setattr(ra, "module_outputs", spy)
    monkeypatch.setattr(run_metadata, "module_outputs", spy)
    assert ra._module_outputs(directory, record) == []
    assert calls == 1


def _count_opens(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    counts: Counter[str] = Counter()
    read_text = Path.read_text
    open_record = admission.regular_open

    def counted(self: Path, *a: object, **k: object) -> str:
        if self.parent.name == "state" and self.suffix == ".json":
            counts[self.name] += 1
        return read_text(self, *a, **k)

    def counted_descriptor(path: Path, options: int) -> int:
        if path.parent.name == "state":
            counts[path.name] += 1
        return open_record(path, options)

    monkeypatch.setattr(Path, "read_text", counted)
    monkeypatch.setattr(admission, "regular_open", counted_descriptor)
    return counts


def _take(opens: dict[str, int]) -> dict[str, int]:
    snap = dict(opens)
    opens.clear()
    return snap


def _rec(rid: str, *, status: runs.Status = "failed", issuer: str = "Co") -> runs.Record:
    return runs.Record(
        rid, "credit_snapshot", rid, status, "2026-12-08T00:00:00Z", issuer_name=issuer
    )


def _ws(root: Path, *records: runs.Record) -> Layout:
    ra.clear_record_cache()
    lay = Layout(root.resolve())
    lay.state.mkdir(parents=True, exist_ok=True)
    for rec in records:
        runs.save(lay, rec)
        (lay.runs / rec.id).mkdir(parents=True, exist_ok=True)
    return lay


def _ended(lay: Layout) -> dict[str, str]:
    return {r["id"]: r["issuer_name"] for r in listing(lay).body["ended"]}


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_warm_listing_and_reply_open_zero_state_files(tmp_path, monkeypatch):
    recs = [_rec(f"run-{i:02d}", status="running" if i == 0 else "failed") for i in range(150)]
    layout = _ws(tmp_path, *recs)
    opens = _count_opens(monkeypatch)
    cold = listing(layout).body
    assert sum(_take(opens).values()) == 150
    warm = [listing(layout).body for _ in range(6)]
    assert sum(opens.values()) == 0 and all({**b, "updated": cold["updated"]} == cold for b in warm)
    assert reply(layout, "run-01").body["id"] == "run-01" and sum(opens.values()) == 0
    ra.clear_record_cache()
    assert listing(layout).body["ended_total"] == 149 and sum(opens.values()) == 150


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_record_cache_tracks_edits_additions_deletions_and_corrupt_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _ws(tmp_path, _rec("a", issuer="Ia"), _rec("b", issuer="Ib"))
    opens = _count_opens(monkeypatch)
    assert _ended(layout) == {"a": "Ia", "b": "Ib"} and _take(opens) == {"a.json": 1, "b.json": 1}
    pa = layout.state / "a.json"
    st = pa.stat()
    pa.write_bytes(pa.read_bytes().replace(b"Ia", b"Ea"))
    os.utime(pa, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    assert _ended(layout)["a"] == "Ea" and _take(opens) == {"a.json": 1}
    runs.save(layout, _rec("a", issuer="Sa"))
    runs.save(layout, _rec("c", issuer="Ac"))
    (layout.runs / "c").mkdir()
    (layout.state / "b.json").unlink()
    assert _ended(layout) == {"a": "Sa", "c": "Ac"} and _take(opens) == {"a.json": 1, "c.json": 1}
    assert "b.json" not in next(iter(ra._RECORD_CACHE.values())).records
    (layout.state / "c.json").write_text("{bad", encoding="utf-8")
    assert listing(layout).body["unreadable"] == 1
    assert "c.json" not in next(iter(ra._RECORD_CACHE.values())).records
    bad_id = {**json.loads((layout.state / "a.json").read_text(encoding="utf-8")), "id": 99}
    (layout.state / "c.json").write_text(json.dumps(bad_id), encoding="utf-8")
    assert listing(layout).body["unreadable"] == 1
    runs.save(layout, _rec("c", issuer="Fc"))
    opens.clear()
    assert listing(layout).body["unreadable"] == 0 and _take(opens) == {"c.json": 1}
    assert listing(layout).body["unreadable"] == 0 and opens == {}


def test_windows_activity_reads_equal_length_edits_with_restored_mtime(tmp_path, monkeypatch):
    layout = _ws(tmp_path, _rec("a"))
    path = layout.state / "a.json"
    original = path.stat()
    # Model a Windows token whose creation time stays fixed through an in-place edit.
    monkeypatch.setattr(ra, "_stat_token", lambda st: (st.st_ino, st.st_size, st.st_mtime_ns))
    assert ra._load_readable_cached(layout)[0][0].status == "failed"
    path.write_bytes(path.read_bytes().replace(b'"failed"', b'"queued"'))
    os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
    with monkeypatch.context() as mp:
        mp.setattr(ra.os, "name", "nt")
        actual, expected = ra._load_readable_cached(layout), runs.load_readable(layout)
    assert actual == expected and actual[0][0].status == "queued"


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_symlinks_and_nonregular_entries_are_never_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _ws(tmp_path / "ws", _rec("reg"))
    outside = tmp_path / "outside.json"
    outside.write_text((layout.state / "reg.json").read_text(encoding="utf-8"), encoding="utf-8")
    (layout.state / "linked.json").symlink_to(outside)
    (layout.state / "dir_entry.json").mkdir()
    opens = _count_opens(monkeypatch)
    assert [listing(layout).body["unreadable"] for _ in (1, 2)] == [1, 1]
    assert _take(opens) == {"reg.json": 1, "linked.json": 2, "dir_entry.json": 2}
    assert "linked.json" not in next(iter(ra._RECORD_CACHE.values())).records
    (layout.state / "reg.json").unlink()
    (layout.state / "reg.json").symlink_to(outside)
    assert listing(layout).body["unreadable"] == 1
    assert _take(opens) == {"reg.json": 1, "linked.json": 1, "dir_entry.json": 1}
    assert not ra._RECORD_CACHE
    target = tmp_path / "target_state"
    layout.state.rename(target)
    layout.state.symlink_to(target, target_is_directory=True)
    assert [listing(layout).body["unreadable"] for _ in (1, 2)] == [1, 1] and opens["reg.json"] == 2


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
@pytest.mark.parametrize("refusal", [None, PermissionError("busy")])
def test_transient_open_error_is_never_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal: PermissionError | None
) -> None:
    ws = _ws(tmp_path / "err", _rec("t"))
    real_read_text = Path.read_text

    def fail_t(self: Path, *a: object, **k: object) -> str:
        if self.name == "t.json":
            raise PermissionError("busy")
        return real_read_text(self, *a, **k)

    def refuse_open(_path: Path) -> None:
        if refusal is not None:
            raise refusal

    with monkeypatch.context() as mp:
        mp.setattr(Path, "read_text", fail_t)
        mp.setattr(ra, "_open_record_file", refuse_open)
        assert listing(ws).body["unreadable"] == 1
        with pytest.raises(http_base.Reply) as refused:
            reply(ws, "t")
        assert refused.value.status == 500
    opens = _count_opens(monkeypatch)
    assert listing(ws).body["unreadable"] == 0 and _take(opens) == {"t.json": 1}
    assert listing(ws).body["unreadable"] == 0 and opens == {}


@pytest.mark.skipif(os.name == "nt", reason="renames a directory with an open file")
def test_record_open_checks_the_descriptor_after_directory_swap(tmp_path, monkeypatch):
    layout = _ws(tmp_path / "a", _rec("run", issuer="Alpha"))
    other = _ws(tmp_path / "b", _rec("run", issuer="Beta"))
    held, target = tmp_path / "held", layout.state / "run.json"
    open_fd, open_path = os.open, Path.open
    swapped = False

    @contextmanager
    def swap(path):
        nonlocal swapped
        if path != target or swapped:
            yield
            return
        swapped = True
        layout.state.rename(held)
        other.state.rename(layout.state)
        try:
            yield
        finally:
            layout.state.rename(other.state)
            held.rename(layout.state)

    def descriptor(path, *args, **kwargs):
        with swap(path):
            return open_fd(path, *args, **kwargs)

    def pathname(path, *args, **kwargs):
        with swap(path):
            return open_path(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", descriptor)
    monkeypatch.setattr(Path, "open", pathname)
    assert _ended(layout) == {"run": "Alpha"} and swapped
    assert not ra._RECORD_CACHE
    assert _ended(layout) == {"run": "Alpha"}


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_directory_identity_is_checked_again_before_cache_commit(tmp_path, monkeypatch):
    layout = _ws(tmp_path / "a", _rec("run", issuer="Alpha"))
    other = _ws(tmp_path / "b", _rec("run", issuer="Beta"))
    load = ra._load_record_miss

    def replace_state(*args):
        result = load(*args)
        layout.state.rename(tmp_path / "held")
        other.state.rename(layout.state)
        return result

    with monkeypatch.context() as mp:
        mp.setattr(ra, "_load_record_miss", replace_state)
        assert _ended(layout) == {"run": "Beta"}
    assert not ra._RECORD_CACHE


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_descriptor_modified_during_read_is_not_cached(tmp_path, monkeypatch):
    layout = _ws(tmp_path, _rec("a", issuer="First"))
    path = layout.state / "a.json"
    fstat, checks = os.fstat, iter((False, False, True))

    def change_before_post_read_check(fd):
        if next(checks, False):
            path.write_bytes(path.read_bytes().replace(b"First", b"Updated"))
        return fstat(fd)

    monkeypatch.setattr(os, "fstat", change_before_post_read_check)
    assert _ended(layout) == {"a": "Updated"} and not ra._RECORD_CACHE


def test_duplicate_ids_keep_loader_order_after_a_cache_miss(tmp_path):
    layout = _ws(tmp_path, _rec("shared", issuer="First"))
    a, b = (layout.state / name for name in ("a.json", "b.json"))
    a.write_bytes((layout.state / "shared.json").read_bytes())
    (layout.state / "shared.json").rename(b)
    b.write_bytes(b.read_bytes().replace(b"First", b"Second"))
    assert ra._load_readable_cached(layout) == runs.load_readable(layout)
    first = next(iter(runs._record_files(layout)))
    data = first.read_bytes().replace(b"First", b"Edited first").replace(b"Second", b"Edited first")
    first.write_bytes(data)
    assert ra._load_readable_cached(layout) == runs.load_readable(layout)
    assert reply(layout, "shared").body["issuer_name"] == "Edited first"


def test_file_removed_after_enumeration_is_unreadable(tmp_path, monkeypatch):
    layout = _ws(tmp_path, _rec("a"))
    scandir = os.scandir

    @contextmanager
    def remove_after_enumeration(path):
        with scandir(path) as entries:
            snapshot = list(entries)
            if Path(path) == layout.state:
                (layout.state / "a.json").unlink()
            yield iter(snapshot)

    monkeypatch.setattr(os, "scandir", remove_after_enumeration)
    monkeypatch.setattr(glob._StringGlobber, "scandir", staticmethod(remove_after_enumeration))
    expected = runs.load_readable(layout)
    runs.save(layout, _rec("a"))
    assert ra._load_readable_cached(layout) == expected == ([], ["a.json"])
    layout.state.rmdir()
    assert ra._load_readable_cached(layout) == ([], [])


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_stale_scan_does_not_prune_records_committed_during_enumeration(tmp_path, monkeypatch):
    layout = _ws(tmp_path, _rec("a"))
    assert _ended(layout) == {"a": "Co"}
    scan = ra._scan_state_entries

    def scan_then_add(state):
        snapshot = scan(state)
        mp.setattr(ra, "_scan_state_entries", scan)
        runs.save(layout, _rec("b"))
        assert len(ra._load_readable_cached(layout)[0]) == 2
        return snapshot

    with monkeypatch.context() as mp:
        mp.setattr(ra, "_scan_state_entries", scan_then_add)
        assert _ended(layout) == {"a": "Co"}
    opens = _count_opens(monkeypatch)
    assert ra._load_readable_cached(layout)[0][1].id == "b" and not opens


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_stale_load_does_not_overwrite_recreated_cache_entry(tmp_path, monkeypatch):
    layout = _ws(tmp_path / "a", _rec("a", issuer="Original"))
    other = _ws(tmp_path / "b", _rec("b"))
    monkeypatch.setattr(ra, "_MAX_STATE_DIRS", 1)
    assert _ended(layout) == {"a": "Original"}
    runs.save(layout, _rec("a", issuer="Edited"))
    load = ra._load_record_miss

    def load_then_evict(*args):
        result = load(*args)
        mp.setattr(ra, "_load_record_miss", load)
        assert _ended(other) == {"b": "Co"}
        runs.save(layout, _rec("a", issuer="Newest"))
        assert _ended(layout) == {"a": "Newest"}
        return result

    with monkeypatch.context() as mp:
        mp.setattr(ra, "_load_record_miss", load_then_evict)
        assert _ended(layout) == {"a": "Edited"}
    opens = _count_opens(monkeypatch)
    assert _ended(layout) == {"a": "Newest"} and not opens


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_cold_scan_cannot_resurrect_removed_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _ws(tmp_path / "a", _rec("a", issuer="Original"))
    workspace_ids = [f"r-{i}" for i in range(4)]
    others = [_ws(tmp_path / run_id, _rec(run_id)) for run_id in workspace_ids]
    monkeypatch.setattr(ra, "_MAX_STATE_DIRS", len(others))
    load = ra._load_record_miss

    def load_then_remove(path: Path, info: os.stat_result | None):
        result = load(path, info)
        mp.setattr(ra, "_load_record_miss", load)
        runs.save(layout, _rec("a", issuer="Newest"))
        assert _ended(layout) == {"a": "Newest"}
        assert {key[0] for key in ra._RECORD_CACHE} == {str(layout.state)}
        path.unlink()
        assert _ended(layout) == {} and not ra._RECORD_CACHE
        for other, run_id in zip(others, workspace_ids, strict=True):
            assert _ended(other) == {run_id: "Co"}
        return result

    with monkeypatch.context() as mp:
        mp.setattr(ra, "_load_record_miss", load_then_remove)
        assert _ended(layout) == {"a": "Original"}

    assert {key[0] for key in ra._RECORD_CACHE} == {str(other.state) for other in others}
    opens = _count_opens(monkeypatch)
    assert _ended(others[0]) == {"r-0": "Co"} and not opens


def test_symlink_above_workspace_root_disables_caching(tmp_path, monkeypatch):
    layout = _ws(tmp_path / "real" / "workspace", _rec("a"))
    alias = tmp_path / "alias"
    alias.symlink_to(layout.root.parent, target_is_directory=True)
    linked = Layout(alias / "workspace")
    expected = runs.load_readable(linked)
    opens = _count_opens(monkeypatch)
    assert ra._load_readable_cached(linked) == ra._load_readable_cached(linked) == expected
    assert opens == {"a.json": 2} and not ra._RECORD_CACHE


def test_deep_summary_limits_stay_readable_without_caching(tmp_path, monkeypatch):
    layout = _ws(tmp_path, _rec("a"))
    path = layout.state / "a.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    lim = {"id": "l1", "scope": "CP-1", "outcome": "gap", "reason": "orig", "fix": "fix"}
    data["approved_summary_limits"] = [{**lim, "extra": "nested"}]
    nested = "[" * 520 + "0" + "]" * 520
    path.write_text(json.dumps(data).replace('"nested"', nested), encoding="utf-8")
    expected, unreadable = runs.load_readable(layout)
    opens = _count_opens(monkeypatch)
    assert _ended(layout) == {"a": "Co"} and not unreadable
    assert reply(layout, "a").body["approved_summary_limits"] == expected[0].approved_summary_limits
    assert opens == {"a.json": 2} and not ra._RECORD_CACHE


@pytest.mark.skipif(os.name == "nt", reason="stat-validated activity cache is POSIX-only")
def test_mutation_isolation_monkeypatch_and_bounded_lru(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    la = _ws(tmp_path / "a", _rec("shared", issuer="Alpha"))
    lb = _ws(tmp_path / "b", _rec("shared", issuer="Beta"))
    lim = {"id": "l1", "scope": "CP-1", "outcome": "gap", "reason": "orig", "fix": "fix"}
    raw = json.loads((la.state / "shared.json").read_text(encoding="utf-8"))
    raw["approved_summary_limits"] = [{**lim, "inherited_from": ["base"]}]
    (la.state / "shared.json").write_text(json.dumps(raw), encoding="utf-8")
    assert reply(la, "shared").body["issuer_name"] == "Alpha"
    assert reply(lb, "shared").body["issuer_name"] == "Beta"
    first = reply(la, "shared").body
    first["approved_summary_limits"][0]["reason"] = "poison"
    first["approved_summary_limits"][0]["inherited_from"].append("poison")
    first["approved_summary_limits"].append({"id": "extra"})
    expected = [{**lim, "inherited_from": ["base"]}]
    assert reply(la, "shared").body["approved_summary_limits"] == expected
    with monkeypatch.context() as mp:
        mp.setattr(runs, "_load", lambda _p: _rec("patched", issuer="Patched"))
        assert _ended(la) == {"patched": "Patched"}
    with monkeypatch.context() as mp:
        mp.setattr(runs, "load_readable", lambda _l: ([], []))
        assert _ended(la) == {}

    opens = _count_opens(monkeypatch)
    wss = [_ws(tmp_path / f"lru-{i}", _rec(f"r-{i}")) for i in range(ra._MAX_STATE_DIRS + 1)]
    for ws in [*wss[:-1], wss[0], wss[-1]]:
        listing(ws)
    opens.clear()
    listing(wss[0])
    listing(wss[1])
    assert opens.get("r-0.json", 0) == 0 and opens.get("r-1.json", 0) == 1

    monkeypatch.setattr(ra, "_MAX_RECORDS_PER_DIR", 1)
    layout = _ws(tmp_path / "records", _rec("a"), _rec("b"))
    last = runs._record_files(layout)[-1].name
    assert len(_ended(layout)) == 2
    assert list(next(iter(ra._RECORD_CACHE.values())).records) == [last]
    opens.clear()
    assert len(_ended(layout)) == 2
    assert opens == {"b.json" if last == "a.json" else "a.json": 1}
