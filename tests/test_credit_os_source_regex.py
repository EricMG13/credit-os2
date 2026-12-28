"""The pipe-escape and separator-like patterns stay linear and keep their old meaning."""

import itertools
import random
import re
import time

from deploy_workflow import handoff_delivery
from deploy_workflow.credit_os import source

# The patterns as first written (quadratic on long backslash / dash runs), kept here only.
OLD_PIPE_ESCAPE = re.compile(r"(\\+)\||\|")
OLD_SEPARATOR_LIKE = re.compile(r"\|[\s:|-]*-[\s:|-]*")
ALPHABET = "\\|-: x"


def _strings():
    rng = random.Random(20261206)
    for length in range(6):
        for combo in itertools.product(ALPHABET, repeat=length):
            if length <= 4 or rng.random() < 0.15:
                yield "".join(combo)
    for _ in range(3000):
        yield "".join(rng.choice(ALPHABET) for _ in range(rng.randint(6, 40)))


def test_pipe_escape_matches_the_old_pattern_spans_and_groups():
    for text in _strings():
        old = [(m.start(), m.end(), m[1] or "") for m in OLD_PIPE_ESCAPE.finditer(text)]
        new = [(m.start(), m.end(), m[1] or "") for m in source._PIPE_ESCAPE.finditer(text)]
        assert new == old, text


def test_separator_like_fullmatch_matches_the_old_pattern():
    for text in _strings():
        old = OLD_SEPARATOR_LIKE.fullmatch(text) is not None
        assert (source.SEPARATOR_LIKE.fullmatch(text) is not None) == old, text
        assert (handoff_delivery._SEPARATOR_LIKE.fullmatch(text) is not None) == old, text


def _seconds(text: str) -> float:
    start = time.perf_counter()
    source.parse_source(text)
    return time.perf_counter() - start


def _best(make, size: int) -> float:
    return min(_seconds(make(size)) for _ in range(3))


def _slashes(n: int) -> str:
    return "## A\n\n| h | k |\n| --- | --- |\n| a | " + "\\" * n + "x |\n"


def _dashes(n: int) -> str:
    return "## A\n\n| h |\n|" + "-" * n + "x\n"


def test_long_backslash_run_parses_in_linear_time():
    ratio = _best(_slashes, 40000) / max(_best(_slashes, 4000), 1e-4)
    assert ratio < 30
    assert _best(_slashes, 40000) < 1.0


def test_long_dash_run_parses_in_linear_time():
    ratio = _best(_dashes, 40000) / max(_best(_dashes, 4000), 1e-4)
    assert ratio < 30
    assert _best(_dashes, 40000) < 1.0
