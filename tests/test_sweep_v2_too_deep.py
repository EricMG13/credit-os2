"""V2-O03: `too_deep` refuses over-nested model text without a per-character Python loop."""

import random
import sys
import tracemalloc

import pytest

from deploy_vii.live.schema import MAX_NESTING, too_deep


def _oracle(payload: str) -> bool:
    """The original per-character algorithm, kept verbatim as the differential oracle."""
    depth = 0
    in_string = escaped = False
    for char in payload:
        if in_string:
            in_string = not (char == '"' and not escaped)
            escaped = char == "\\" and not escaped
        elif char == '"':
            in_string = True
            escaped = False
        elif char in "[{":
            depth += 1
            if depth > MAX_NESTING:
                return True
        elif char in "]}":
            depth -= 1
    return False


_PINS = [
    ("", False),
    ("[" * 64 + "]" * 64, False),
    ("[" * 65 + "]" * 65, True),
    ('{"a":' * 64 + "1" + "}" * 64, False),
    ('{"a":' * 65 + "1" + "}" * 65, True),
    ('{"a":[' * 32 + "1" + "]}" * 32, False),
    ('{"a":[' * 33 + "1" + "]}" * 33, True),
    ('{"k": "' + "[" * 70 + '"}', False),
    ('{"k": "a\\"' + "[" * 70 + '"}', False),
    ('{"k": "a\\\\"}' + "[" * 65, True),
    ('{"k": "abc' + "[" * 70, False),
    ('{"k": "abc' + "[" * 70 + "\\", False),
    # closers first: depth starts at -4, so 66 openers reach 62 and never pass 64
    ("]]]]" + "[" * 66, False),
    ("]]]]" + "[" * 69, True),
    ('{"k": "\u00e9\n\U0001f600"}' + "[" * 64, False),
    ('{"k": "\u00e9\n\U0001f600"}' + "\n[" * 65, True),
    ('"\\\n' + "[" * 65 + '"', False),
    ('"\\' + "\n" + '"' + "[" * 65, True),
    ('"\ud800"' + "[" * 65, True),
    ('"' + "[" * 70 + "\ud800", False),
    ("é\n" + "[" * 64, False),
    ("[" + '"x",' * 25_000 + '"x"]', False),
]


@pytest.mark.parametrize(("payload", "expected"), _PINS)
def test_behaviour_pins(payload: str, expected: bool) -> None:
    assert too_deep(payload) is expected


def test_matches_the_original_algorithm_on_random_text() -> None:
    rng = random.Random(20261202)
    alphabet = '[]{}"\\ab\n'
    for _ in range(1000):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 200)))
        if rng.random() < 0.5:
            at = rng.randint(0, len(text))
            text = text[:at] + rng.choice("[{") * rng.randint(60, 70) + text[at:]
        assert too_deep(text) is _oracle(text), text


def test_work_does_not_grow_with_characters() -> None:
    payload = "[" + ",".join(['"abc"'] * 10_000) + "]"
    assert len(payload) > 50_000
    code = too_deep.__code__
    lines = [0]

    def local(frame, event, arg):  # type: ignore[no-untyped-def]
        if event == "line":
            lines[0] += 1
        return local

    def tracer(frame, event, arg):  # type: ignore[no-untyped-def]
        return local if frame.f_code is code else None

    sys.settrace(tracer)
    try:
        result = too_deep(payload)
    finally:
        sys.settrace(None)
    assert result is False
    assert lines[0] < 5_000, lines[0]


def test_long_string_keeps_memory_flat() -> None:
    payload = '"' + "a" * 200_000 + '"'
    tracemalloc.start()
    try:
        result = too_deep(payload)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert result is False
    assert peak < 1_000_000
