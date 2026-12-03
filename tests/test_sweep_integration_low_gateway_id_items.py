"""Low batch item 7: an input item that carries an id and none of the content the provider bills
is refused (the id may resolve stored content the gateway cannot size), and an `encrypted_content`
must be a non-empty string that is not only whitespace. Answer key: probe AUD-Q42R1-id-item-types
(scratchpad); the controls here are the ordinary round trips the probe AUD-Q42-server-context-matrix
admits."""

from __future__ import annotations

from typing import Any

import pytest

from tools.dev_meter_gateway import RequestRefused, _prepare_request

POLICY = {
    "input_usd_per_million": 1,
    "output_usd_per_million": 1,
    "max_input_tokens": 64000,
    "max_output_tokens": 4000,
}
USER = {"role": "user", "content": "hi"}


def admit(item: dict[str, Any]) -> None:
    _prepare_request({"model": "m", "input": [USER, item]}, POLICY)


REFUSED: dict[str, dict[str, Any]] = {
    "message id only": {"type": "message", "id": "msg_1"},
    "message no content": {"type": "message", "id": "msg_1", "role": "assistant"},
    "message empty list": {"type": "message", "id": "msg_1", "role": "assistant", "content": []},
    "message empty string": {"type": "message", "id": "msg_1", "role": "assistant", "content": ""},
    "message null content": {"type": "message", "id": "m", "role": "assistant", "content": None},
    "typeless with id, empty content": {"id": "msg_1", "role": "assistant", "content": []},
    "function_call_output id only": {"type": "function_call_output", "id": "fco_1"},
    "function_call_output no output": {"type": "function_call_output", "id": "f", "call_id": "c"},
    "function_call id only": {"type": "function_call", "id": "fc_1"},
    "function_call no arguments": {"type": "function_call", "id": "f", "call_id": "c", "name": "f"},
    "output_text id only": {"type": "output_text", "id": "x_1"},
    "input_text id only": {"type": "input_text", "id": "x_1"},
    "summary_text id only": {"type": "summary_text", "id": "x_1"},
    "reasoning_text id only": {"type": "reasoning_text", "id": "x_1"},
    "reasoning encrypted_content true": {
        "type": "reasoning",
        "id": "rs_1",
        "summary": [],
        "encrypted_content": True,
    },
    "reasoning encrypted_content blank": {
        "type": "reasoning",
        "id": "rs_1",
        "summary": [],
        "encrypted_content": " \t",
    },
    "reasoning encrypted_content empty": {
        "type": "reasoning",
        "id": "rs_1",
        "summary": [],
        "encrypted_content": "",
    },
    "content part item_reference": {
        "role": "user",
        "content": [{"type": "item_reference", "id": "m"}],
    },
    "content part reasoning by id": {"role": "user", "content": [{"type": "reasoning", "id": "r"}]},
    "content text part id only": {
        "role": "assistant",
        "content": [{"type": "output_text", "id": "x_1"}],
    },
}

CONTROLS: dict[str, dict[str, Any]] = {
    "plain typeless message": {"role": "user", "content": "hello"},
    "assistant message with id": {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "content": [{"type": "output_text", "text": "hello"}],
    },
    "message with id, string content": {"id": "m", "role": "assistant", "content": "hello"},
    "reasoning with encrypted_content": {
        "type": "reasoning",
        "id": "rs_1",
        "summary": [],
        "encrypted_content": "gAAAA",
    },
    "function call": {
        "type": "function_call",
        "id": "fc_1",
        "call_id": "c",
        "name": "f",
        "arguments": "{}",
    },
    "function call output": {
        "type": "function_call_output",
        "id": "fco_1",
        "call_id": "c",
        "output": "done",
    },
    "item without an id and without content": {"type": "message", "role": "assistant"},
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_an_id_item_without_billable_content_is_refused(name: str) -> None:
    with pytest.raises(RequestRefused):
        admit(REFUSED[name])


@pytest.mark.parametrize("name", sorted(CONTROLS))
def test_an_ordinary_item_is_still_admitted(name: str) -> None:
    admit(CONTROLS[name])
