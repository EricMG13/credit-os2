"""checked_bytes takes exactly path, digest and label (no unused root keyword)."""

import hashlib
import inspect

import pytest

from deploy_workflow import update_library
from deploy_workflow.library_index import Refused


def test_signature_is_three_positional_parameters() -> None:
    names = list(inspect.signature(update_library.checked_bytes).parameters)
    assert names == ["path", "digest", "label"]


def test_returns_bytes_when_hash_matches(tmp_path) -> None:
    f = tmp_path / "a.md"
    f.write_bytes(b"abc")
    digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert update_library.checked_bytes(f, digest, "a") == b"abc"


def test_refuses_when_hash_differs(tmp_path) -> None:
    f = tmp_path / "a.md"
    f.write_bytes(b"abc")
    with pytest.raises(Refused, match="a changed during the build"):
        update_library.checked_bytes(f, hashlib.sha256(b"x").hexdigest(), "a")
