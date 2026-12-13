"""F-SVC-037: one run's activity. A run the checker stopped says why, in the reader's words
(T-SVC-037-E80, D-SVC-301, ruling R15 / OQ-15). A fake provider proves wiring only."""

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest
import test_cpos_launch as launching

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.owners.cpos import _handoff
from deploy_workflow.owners.cpos_launch import _SOURCE_GATE, checker
from deploy_workflow.run_events import EVENTS, append_event, read_events, stop_fields
from react_frontend.run_activity import listing, reply

provider = launching.provider  # the launcher tests' fake provider

_CODE = "no_agreement_chosen"
_RETRY = "To try again, choose Use this run's inputs on the run's page."
_GENERIC = f"The run stopped because a module's answer did not pass the checks. {_RETRY}"
_NO_AGREEMENT = (
    "The run stopped at the checks: no agreement was chosen under Legal documents, and the legal "
    "and covenant review did not stop there, as it must without one. Add the executed agreement "
    "to the documents and choose it under Legal documents, or leave out the legal and covenant "
    f"review. {_RETRY}"
)


def _filed(layout: Layout, run_dir: Path | None = None) -> runs.Record:
    """A run record as the scheduler ends it: its status and reason read from the run's log."""
    record = runs.Record("run-a", "covenant_refinancing", "run-a", "running", "")
    if run_dir is not None:
        shutil.copytree(run_dir, layout.runs / "run-a")
    record.status, record.reason = runs.outcome(layout, record, 1)
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(layout, record)
    return record


def _shown(layout: Layout) -> tuple[str, str]:
    """The reason the run page and the activity list send."""
    [ended] = listing(layout).body["ended"]
    return reply(layout, "run-a").body["reason"], ended["reason"]


@pytest.mark.parametrize("provider", [1, 2], indirect=True, ids=["one-at-a-time", "two-at-once"])
def test_a_checker_stop_states_its_reason(tmp_path, provider, capsys):
    code = launching.run_declaring_legal(
        tmp_path, provider, "covenant_refinancing", "none", launching.filled_cp4
    )
    assert code == 1
    out = tmp_path / "out"
    layout = Layout(tmp_path / "service")
    record = _filed(layout, out)
    assert (record.status, record.reason) == ("failed", "stopped: checker")

    assert _shown(layout) == (_NO_AGREEMENT, _NO_AGREEMENT)

    events = read_events(out / EVENTS)
    stopped = [e for e in events if e["event"] == "stopped"]
    assert [(e["reason"], e["checker_reason"]) for e in stopped] == [("checker", _CODE)]
    rejected = [e for e in events if e["event"] == "draft_rejected" and e["module"] == "CP-4"]
    assert [e["checker_reason"] for e in rejected] == [_CODE] * 3
    # the model is still given the check's own text, and the log never holds it
    reviews = [json.loads(p.read_text()) for p in out.glob("live/modules/*/*.review.json")]
    assert [r for r in reviews if _SOURCE_GATE in r["issues"]]
    assert "No executed governing document" not in (out / EVENTS).read_text()

    sent = json.dumps([reply(layout, "run-a").body, listing(layout).body], default=str)
    for checker_words in ("No executed governing document", "module_status", _CODE):
        assert checker_words not in sent
    assert not re.search(r"CP-|[0-9a-f]{16}|\.json|/", _NO_AGREEMENT)


@pytest.mark.parametrize("provider", [1], indirect=True)
def test_a_stop_whose_last_draft_failed_another_check_claims_no_cause(tmp_path, provider, capsys):
    written = []

    def then_headless(sent, routes):
        written.append(sent)
        return launching.filled_cp4(sent, routes) if len(written) < 3 else "# no headings"

    code = launching.run_declaring_legal(
        tmp_path, provider, "covenant_refinancing", "none", then_headless
    )
    assert (code, len(written)) == (1, 3)
    layout = Layout(tmp_path / "service")
    _filed(layout, tmp_path / "out")
    assert _shown(layout) == (_GENERIC, _GENERIC)


@pytest.mark.parametrize(
    ("legal", "recorded"), [("none", {"checker_reason": _CODE}), ("draft", {})]
)
def test_a_refused_response_cp_os_holds_records_the_same_reason(tmp_path, legal, recorded):
    """The other place a checker stop is raised: CP-OS's own check, a resume's included."""
    prepared, task, context = launching.good_task(tmp_path, "CP-4")
    task = launching.legal_declared(task, legal)
    filled = launching.filled_cp4(context, list(prepared.plan.layout.routes))
    raw = filled.replace(launching.AS_OF, "no date").encode()  # refused whatever is declared
    check = checker(prepared.layout)
    for held, prefix in ((None, "cpos_module_failed"), (raw, "cpos_retained_rejected")):
        with pytest.raises(ValueError, match=f"{prefix}: CP-4") as refused:
            _handoff(
                task,
                tmp_path / prefix,
                lambda _: raw,
                check,
                1,
                retained=held,
                retained_origin=None
                if held is None
                else {
                    name: hashlib.sha256(source_bytes).hexdigest()
                    for name, source_bytes in task.sources.items()
                },
            )
        assert stop_fields(refused.value) == {"reason": "checker", **recorded}


@pytest.mark.parametrize(
    "fields",
    [
        {"reason": "checker"},  # no listed reason, and every journal written before this change
        {"reason": "checker", "checker_reason": "a_code_this_version_does_not_know"},
        {"reason": "checker", "checker_reason": [_CODE]},
    ],
)
def test_a_checker_stop_without_a_listed_reason_keeps_the_generic_sentence(tmp_path, fields):
    layout = Layout(tmp_path)
    append_event(layout.runs / "run-a", "stopped", **fields)
    _filed(layout)
    assert _shown(layout) == (_GENERIC, _GENERIC)


def test_a_reason_of_an_earlier_launch_is_not_claimed_for_a_later_stop(tmp_path):
    layout = Layout(tmp_path)
    directory = layout.runs / "run-a"
    append_event(directory, "stopped", reason="checker", checker_reason=_CODE)
    append_event(directory, "module_started", module="CP-4")
    append_event(directory, "stopped", reason="checker")
    _filed(layout)
    assert _shown(layout) == (_GENERIC, _GENERIC)


def test_an_unreadable_log_keeps_the_generic_sentence_and_is_logged(tmp_path, caplog):
    layout = Layout(tmp_path)
    directory = layout.runs / "run-a"
    append_event(directory, "stopped", reason="checker", checker_reason=_CODE)
    _filed(layout)
    (directory / EVENTS).write_text("not json\n{}\n", encoding="utf-8")
    assert _shown(layout) == (_GENERIC, _GENERIC)
    assert "stop reason" in caplog.text


def test_an_absent_log_keeps_the_generic_sentence(tmp_path):
    layout = Layout(tmp_path)
    directory = layout.runs / "run-a"
    append_event(directory, "stopped", reason="checker")
    _filed(layout)
    (directory / EVENTS).unlink()
    assert _shown(layout) == (_GENERIC, _GENERIC)
