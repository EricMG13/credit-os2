"""P13 RC: one identifier limit, one atomic writer, no private cross-module imports."""

import ast
import os
from pathlib import Path
from typing import get_args

import pytest

from deploy_vii.contracts import Identifier

RESEARCH = Path("src/deploy_workflow/research")


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text())


def test_identifier_max_single_definition() -> None:
    from deploy_workflow.research import peers, review

    upstream = next(
        x.max_length
        for m in get_args(Identifier)[1:]
        for x in m.metadata
        if hasattr(x, "max_length")
    )
    assert peers.IDENTIFIER_MAX == upstream == 160
    assert review.IDENTIFIER_MAX == 160
    hard = [
        f.name
        for f in RESEARCH.glob("*.py")
        for n in _tree(f).body
        if isinstance(n, ast.AnnAssign)
        and getattr(n.target, "id", "") in {"IDENTIFIER_MAX", "PEER_ID_MAX"}
        and any(isinstance(c, ast.Constant) and c.value == 160 for c in ast.walk(n.value or n))
    ]
    assert hard == ["peers.py"]


def test_one_atomic_bytes_writer(tmp_path: Path) -> None:
    from deploy_workflow.research import plan

    old = os.umask(0o022)
    try:
        plan._write_json_atomic(tmp_path / "d" / "p.json", {"b": "é", "a": [1]})
    finally:
        os.umask(old)
    out = tmp_path / "d" / "p.json"
    assert out.read_bytes() == '{\n  "a": [\n    1\n  ],\n  "b": "é"\n}\n'.encode()
    assert out.stat().st_mode & 0o777 == 0o644
    assert [p.name for p in out.parent.iterdir()] == ["p.json"]
    owners = sorted(
        f.name
        for f in RESEARCH.glob("*.py")
        for n in ast.walk(_tree(f))
        if isinstance(n, ast.FunctionDef)
        and {"fsync", "replace"} <= {a.attr for a in ast.walk(n) if isinstance(a, ast.Attribute)}
    )
    assert owners == ["contracts.py"]


def test_atomic_bytes_writer_opens_in_binary_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.research.contracts import write_bytes_atomic

    native_binary = getattr(os, "O_BINARY", 0)
    simulated_binary = 0 if native_binary else 1 << 30
    binary = native_binary | simulated_binary
    real_open = os.open
    open_flags: list[int] = []

    def record_open(path: Path, flags: int, mode: int) -> int:
        open_flags.append(flags)
        return real_open(path, flags & ~simulated_binary, mode)

    target = tmp_path / "body.bin"
    raw = b"line\n\x00\x1a\r\n"
    with monkeypatch.context() as patch:
        patch.setattr(os, "O_BINARY", binary, raising=False)
        patch.setattr(os, "open", record_open)
        write_bytes_atomic(target, raw)
    assert open_flags == [os.O_WRONLY | os.O_CREAT | os.O_EXCL | binary]
    assert target.read_bytes() == raw


def test_no_private_cross_module_imports() -> None:
    bad = [
        f"{f.name}:{a.name}"
        for f in RESEARCH.glob("*.py")
        for n in ast.walk(_tree(f))
        if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("deploy_workflow.research")
        for a in n.names
        if a.name.startswith("_")
    ]
    assert bad == []
