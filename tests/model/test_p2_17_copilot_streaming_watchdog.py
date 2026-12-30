"""Opt-in Copilot streaming against the SDK event types, with no live runtime."""

import asyncio
import json
from decimal import Decimal

import pytest

from deploy_workflow.model import copilot_adapter
from deploy_workflow.model.adapter import _REFLECTED_RAW
from deploy_workflow.model.reply_classes import IDLE_TIMEOUT, OVERALL_TIMEOUT
from deploy_workflow.model.transport import IDLE_S, OVERALL_S
from deploy_workflow.model.turn import Message, Usage
from tests.model._compaction import START_CP8
from tests.model.test_copilot_adapter import (
    SPEC,
    SYSTEM,
    TOKEN,
    USER,
    Await,
    Emit,
    FakeSession,
    Idle,
    Invoke,
    Rig,
    Step,
    _compaction_done,
    call,
    request,
    rig,
    said,
    text_script,
    tool_turn_history,
    usage,
    wire,
)

__all__ = ["rig"]

MESSAGE_DELTA = "assistant.message_delta"
REASONING_DELTA = "assistant.reasoning_delta"


def delta(kind: str, text: str, *, stream_id: str = "m", agent: str | None = None) -> Emit:
    id_field = "messageId" if kind == MESSAGE_DELTA else "reasoningId"
    return Emit(wire(kind, {id_field: stream_id, "deltaContent": text}, agent))


def schedule(
    monkeypatch: pytest.MonkeyPatch, *batches: tuple[float, tuple[Emit | Idle, ...]]
) -> None:
    async def play(session: FakeSession) -> None:
        for delay, events in batches:
            await asyncio.sleep(delay)
            for event in events:
                payload = event.event if isinstance(event, Emit) else wire("session.idle", {})
                session.deliver(payload)

    monkeypatch.setattr(FakeSession, "_play", play)


def test_streaming_is_off_by_default(rig: Rig) -> None:
    adapter = rig.make(text_script())
    assert adapter._idle_s == adapter._overall_s == OVERALL_S
    assert call(adapter, request()).kind == "ok"
    assert rig.session.options["streaming"] is False


def test_streaming_rejects_an_integer(rig: Rig) -> None:
    with pytest.raises((TypeError, ValueError), match="streaming"):
        rig.make([], streaming=1)


def test_opt_in_idle_defaults_to_the_smaller_bound(rig: Rig) -> None:
    assert rig.make([], streaming=True)._idle_s == IDLE_S
    assert rig.make([], streaming=True, overall_s=0.2)._idle_s == 0.2
    assert rig.make([], streaming=True, idle_s=OVERALL_S)._idle_s == OVERALL_S


@pytest.mark.parametrize("kind", [MESSAGE_DELTA, REASONING_DELTA])
def test_deltas_keep_the_call_alive_and_only_final_messages_are_recorded(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    schedule(
        monkeypatch,
        (0.05, (delta(kind, "discarded"), delta(kind, TOKEN, agent="sub-agent"))),
        *([(0.05, (delta(kind, "chunks"),))] * 5),
        (
            0.05,
            (
                said("First"),
                said(" duplicate"),
                Emit(wire("assistant.message", {"messageId": "m2", "content": " second"})),
                Emit(wire("assistant.message", {"messageId": "", "content": "."})),
                Emit(wire("assistant.message", {"messageId": "", "content": "!"})),
                usage(copilotUsage={"totalNanoAiu": 5000}),
                Idle(),
            ),
        ),
    )
    reply = call(rig.make([], streaming=True, idle_s=0.25, overall_s=0.7), request())
    assert rig.session.options["streaming"] is True
    assert reply.kind == "ok" and reply.turn is not None and reply.turn.text == "First second.!"
    assert reply.raw is not None
    records = json.loads(reply.raw)
    assert [record["type"] for record in records] == [
        *(["assistant.message"] * 4),
        "assistant.usage",
        "session.idle",
    ]


@pytest.mark.parametrize("expected", [IDLE_TIMEOUT, OVERALL_TIMEOUT])
def test_streaming_timeouts_preserve_usage(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, expected: str
) -> None:
    initial = (0.0, (usage(copilotUsage={"totalNanoAiu": 5000}), delta(MESSAGE_DELTA, "part")))
    if expected == OVERALL_TIMEOUT:
        progress = (0.05, (delta(REASONING_DELTA, "still working"),))
        schedule(monkeypatch, initial, *([progress] * 14))
    else:
        schedule(monkeypatch, initial)
    reply = call(rig.make([], streaming=True, idle_s=0.25, overall_s=0.6), request())
    assert reply.kind == "sent_usage" and reply.error_class == expected
    assert reply.usage == Usage(input_tokens=10, output_tokens=5)
    assert reply.billed_usd == Decimal("0.00000005")
    assert reply.raw is not None
    assert [record["type"] for record in json.loads(reply.raw)] == ["assistant.usage"]
    assert rig.session.aborted == 1


def test_empty_deltas_do_not_keep_the_call_alive(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = (0.05, (delta(MESSAGE_DELTA, ""), delta(REASONING_DELTA, "")))
    schedule(monkeypatch, *([empty] * 14))

    reply = call(rig.make([], streaming=True, idle_s=0.25, overall_s=0.6), request())

    assert reply.error_class == IDLE_TIMEOUT
    assert rig.session.aborted == 1


@pytest.mark.parametrize(("nano", "usd"), [(5000, "0.00000005"), (0, "0")])
def test_timeout_preserves_cost_without_token_counts(rig: Rig, nano: int, usd: str) -> None:
    data = {"model": SPEC.model, "finishReason": "stop", "copilotUsage": {"totalNanoAiu": nano}}
    script: list[Step] = [Emit(wire("assistant.usage", data))]

    reply = call(rig.make(script, streaming=True, idle_s=0.25, overall_s=0.6), request())

    assert reply.kind == "sent_usage" and reply.error_class == IDLE_TIMEOUT
    assert reply.usage == Usage()
    assert reply.billed_usd == Decimal(usd)


@pytest.mark.parametrize("kind", [MESSAGE_DELTA, REASONING_DELTA])
@pytest.mark.parametrize("expected", ["KeyReflected", IDLE_TIMEOUT, OVERALL_TIMEOUT])
def test_split_secret_is_withheld_at_every_terminal_boundary(
    rig: Rig, kind: str, expected: str
) -> None:
    initial: list[Step] = [
        delta(kind, TOKEN[:10]),
        delta(REASONING_DELTA if kind == MESSAGE_DELTA else MESSAGE_DELTA, "other stream"),
        delta(kind, TOKEN[10:]),
        said("Otherwise safe final text"),
        usage(copilotUsage={"totalNanoAiu": 5000}),
    ]
    script = [*initial, Idle()] if expected == "KeyReflected" else initial
    idle = 0.6 if expected == OVERALL_TIMEOUT else 0.25
    reply = call(rig.make(script, streaming=True, idle_s=idle, overall_s=0.55), request())
    assert reply.error_class == expected and reply.turn is None and reply.raw == _REFLECTED_RAW
    assert reply.usage == Usage(input_tokens=10, output_tokens=5)
    assert reply.billed_usd == Decimal("0.00000005")


@pytest.mark.parametrize(
    "kinds", [(MESSAGE_DELTA, MESSAGE_DELTA), (REASONING_DELTA, MESSAGE_DELTA)]
)
def test_split_secret_is_withheld_across_delta_ids(rig: Rig, kinds: tuple[str, str]) -> None:
    first, second = kinds
    script = [delta(first, TOKEN[:10], stream_id="a")]
    if first == second:
        script.append(delta(REASONING_DELTA, "unrelated reasoning"))
    script.append(delta(second, TOKEN[10:], stream_id="b"))

    reply = call(rig.make([*script, *text_script()], streaming=True), request())

    assert reply.error_class == "KeyReflected" and reply.turn is None
    assert reply.raw == _REFLECTED_RAW


def test_withheld_tool_turn_preserves_completed_compaction_and_turn_charges(rig: Rig) -> None:
    script: list[Step] = [
        delta(MESSAGE_DELTA, TOKEN),
        Emit(wire("session.compaction_start", START_CP8)),
        usage(apiCallId="summary", copilotUsage={"totalNanoAiu": 5_000_000}),
        _compaction_done(5_000_000),
        said(""),
        usage(
            apiCallId="generation",
            finishReason="tool_calls",
            numToolCalls=1,
            copilotUsage={"totalNanoAiu": 20_000_000},
        ),
        Invoke("c1", "read_pages", {"p": 1}),
    ]

    reply = call(rig.make(script, streaming=True, idle_s=0.25, overall_s=0.6), request())

    assert reply.kind == "sent_usage" and reply.error_class == "KeyReflected"
    assert reply.turn is None and reply.raw == _REFLECTED_RAW
    assert reply.billed_usd == Decimal("0.0002")
    assert [c.usd for c in reply.compactions if c.kind == "complete"] == [Decimal("0.00005")]


def test_timeout_preserves_usage_before_a_previously_booked_compaction_completes(rig: Rig) -> None:
    script: list[Step] = [
        Emit(wire("session.compaction_start", START_CP8)),
        usage(apiCallId="summary", copilotUsage={"totalNanoAiu": 5_000_000}),
        said(""),
        usage(
            apiCallId="tool-turn",
            finishReason="tool_calls",
            numToolCalls=1,
            copilotUsage={"totalNanoAiu": 3_000_000},
        ),
        Invoke("c1", "read_pages", {"p": 1}),
        Await(),
        usage(apiCallId="generation", copilotUsage={"totalNanoAiu": 20_000_000}),
        _compaction_done(5_000_000),
    ]
    adapter = rig.make(script, streaming=True, idle_s=0.25, overall_s=0.6)
    first = call(adapter, request())
    assert first.kind == "ok" and first.billed_usd == Decimal("0.00008")

    history = (*tool_turn_history(), Message("tool", "PAGE", tool_call_id="c1"))
    resumed = call(adapter, request(*history), 1)

    assert resumed.kind == "sent_usage" and resumed.error_class == IDLE_TIMEOUT
    assert resumed.billed_usd == Decimal("0.0002")
    assert [c.usd for c in resumed.compactions if c.kind == "complete"] == [Decimal(0)]


def test_exceeding_the_delta_scan_limit_withholds_the_reply(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(copilot_adapter, "_MAX_DELTA_CHARS", 8)
    script: list[Step] = [delta(MESSAGE_DELTA, "over the limit"), *text_script()]
    reply = call(rig.make(script, streaming=True), request())
    assert reply.error_class == "KeyReflected" and reply.turn is None
    assert reply.raw == _REFLECTED_RAW
    assert reply.message is not None and "scan limit" in reply.message
    assert reply.billed_usd == Decimal("0.00000123456")


@pytest.mark.parametrize(("max_ids", "max_chars"), [(2, 10), (10, 4)])
def test_final_message_replay_history_is_bounded(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, max_ids: int, max_chars: int
) -> None:
    monkeypatch.setattr(copilot_adapter, "_MAX_MESSAGE_IDS", max_ids)
    monkeypatch.setattr(copilot_adapter, "_MAX_MESSAGE_ID_CHARS", max_chars)
    state = copilot_adapter._State(rig.client)

    for message_id in ("aa", "bb", "cc", "x" * (max_chars + 1)):
        assert not state.repeated_message(message_id)

    assert tuple(state.message_ids) == ("bb", "cc")
    assert state.message_id_chars == 4
    assert state.repeated_message("bb")


def test_replays_stay_deduplicated_and_delta_scans_reset_between_calls(rig: Rig) -> None:
    first_script: list[Step] = [delta(REASONING_DELTA, TOKEN[:10]), *text_script("First")]
    adapter = rig.make(first_script, streaming=True, idle_s=0.25, overall_s=0.6)
    rig.client.followups = [
        [
            delta(REASONING_DELTA, TOKEN[10:]),
            said("First"),
            Emit(wire("assistant.message", {"messageId": "m2", "content": "Second"})),
            usage(copilotUsage={"totalNanoAiu": 5000}),
            Idle(),
        ]
    ]
    first = call(adapter, request())
    assert first.kind == "ok" and first.turn is not None and first.turn.text == "First"
    history = (SYSTEM, USER, Message("assistant", "First"), Message("user", "Nudge"))
    second = call(adapter, request(*history), 1)
    assert second.kind == "ok" and second.turn is not None and second.turn.text == "Second"
    assert len(rig.client.sessions) == 1
