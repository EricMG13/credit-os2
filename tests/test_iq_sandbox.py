"""Acceptance tests for the gated IQ sandbox contract."""

import ast
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest
from iq_1b_fixtures import iq_db

from deploy_workflow.iq import drafts, gates, sandbox
from deploy_workflow.iq.outbound import Turn

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
CODE = "print(1)"
WARNING = "Figures below were computed by code in this chat and are not checked."
IQ = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "iq"
MODULES = (
    "schema_1b",
    "safelog",
    "outbound",
    "signal_carry",
    "gates",
    "web_search",
    "drafts",
    "sandbox",
    "images",
)


class RecordingRunner:
    def __init__(self, files: Mapping[str, bytes] | None = None) -> None:
        self.files = {} if files is None else files
        self.calls: list[tuple[str, dict[str, bytes], sandbox.Limits]] = []

    def run(
        self, code: str, files: Mapping[str, bytes], limits: sandbox.Limits
    ) -> sandbox.RunOutput:
        self.calls.append((code, dict(files), limits))
        return sandbox.RunOutput("Result", self.files)


def _place(db: sqlite3.Connection, folder: Path, session: int) -> drafts.Place:
    db.execute(
        "INSERT INTO sessions (id, owner_id, label, model, rev, state) VALUES (?, ?, ?, ?, 1, ?)",
        (session, 1, "private", "example-model", "open"),
    )
    db.commit()
    return drafts.Place(db, lambda session_id: folder / str(session_id), Turn(session, None, "x"))


def _input(place: drafts.Place, content: bytes) -> drafts.Draft:
    return drafts.write(place, drafts.NewDraft("a.md", content, "model"), now=NOW)


def test_sandbox_is_off_by_default(tmp_path: Path) -> None:
    with iq_db() as db:
        place = _place(db, tmp_path, 1)
        runner = RecordingRunner({"out.txt": b"result"})
        contract = sandbox.Contract(sandbox.Limits(1, 64))
        with pytest.raises(gates.Off) as caught:
            sandbox.handle(runner, place, sandbox.Request(CODE, ()), contract=contract, now=NOW)
        assert caught.value.part == "sandbox"
        assert runner.calls == []
        assert db.execute("SELECT id FROM drafts").fetchall() == []
        assert list(tmp_path.iterdir()) == []


def test_sandbox_outputs_are_drafts_marked_not_checked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    with iq_db() as db:
        place = _place(db, tmp_path, 1)
        source = _input(place, b"one")
        runner = RecordingRunner({"out.txt": b"result", "out.csv": b"a,b\n1,2"})
        limits = sandbox.Limits(1, 64)
        got = sandbox.handle(
            runner,
            place,
            sandbox.Request(CODE, (source.id,)),
            contract=sandbox.Contract(limits),
            now=NOW,
        )
        assert runner.calls == [("print(1)", {"a.md": b"one"}, limits)]
        assert runner.calls[0][2].network is False
        assert got.result.origin == "sandbox"
        assert got.result.label == "private"
        assert got.result.sources == ()
        assert sandbox.NOT_CHECKED == WARNING
        assert got.result.text.startswith(WARNING)
        assert [(row.name, row.origin, row.label) for row in got.drafts] == [
            ("out.txt", "sandbox", "private"),
            ("out.csv", "sandbox", "private"),
        ]
        assert [drafts.read(place, row.id)[1] for row in got.drafts] == [b"result", b"a,b\n1,2"]
        empty = sandbox.handle(
            RecordingRunner(),
            place,
            sandbox.Request(CODE, ()),
            contract=sandbox.Contract(limits),
            now=NOW,
        )
        assert empty.drafts == ()
        assert empty.result.label == "private"
        assert empty.result.origin == "sandbox"
        assert empty.result.text.startswith(WARNING)
    for seconds, output_bytes, network in (
        (1, 1, True),
        (0, 1, False),
        (61, 1, False),
        (True, 1, False),
        (1, 0, False),
        (1, 2_097_153, False),
        (1, True, False),
    ):
        with pytest.raises(ValueError):
            sandbox.Limits(seconds, output_bytes, network)


def test_sandbox_request_shape(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert sandbox.request_of({"code": "print(1)", "inputs": []}) == sandbox.Request("print(1)", ())
    for code in ("é" * 32_768, "a" * 65_536):
        assert sandbox.request_of({"code": code, "inputs": []}) == sandbox.Request(code, ())
    for arguments in (
        {"code": CODE},
        {"code": CODE, "inputs": [], "extra": None},
        {"code": CODE, "inputs": [True]},
        {"code": CODE, "inputs": ["1"]},
        {"code": CODE, "inputs": [2**63]},
        {"code": CODE, "inputs": (1,)},
        *({"code": code, "inputs": []} for code in ("", "a" * 65_537, "é" * 32_769, "\ud800")),
    ):
        with pytest.raises(sandbox.SandboxRefused) as caught:
            sandbox.request_of(arguments)
        assert caught.value.code == "bad_ask"
        assert caught.value.__context__ is None

    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    with iq_db() as db:
        source = _input(_place(db, tmp_path, 1), b"one")
        place = _place(db, tmp_path, 2)
        runner = RecordingRunner()
        with pytest.raises(drafts.Missing):
            sandbox.handle(
                runner,
                place,
                sandbox.Request(CODE, (source.id,)),
                contract=sandbox.Contract(sandbox.Limits(1, 64)),
                now=NOW,
            )
        assert runner.calls == []


def test_sandbox_refuses_inputs_that_share_a_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    with iq_db() as db:
        place = _place(db, tmp_path, 1)
        first, second = _input(place, b"one"), _input(place, b"two")
        runner = RecordingRunner({"out.txt": b"result"})
        limits = sandbox.Limits(1, 64)
        contract = sandbox.Contract(limits)
        for ids in ((first.id, second.id), (second.id, first.id), (first.id, first.id)):
            request = sandbox.Request(CODE, ids)
            with pytest.raises(sandbox.SandboxRefused) as caught:
                sandbox.handle(runner, place, request, contract=contract, now=NOW)
            assert caught.value.code == "bad_ask"
            assert runner.calls == []
            stored_ids = [row[0] for row in db.execute("SELECT id FROM drafts ORDER BY id")]
            assert stored_ids == [first.id, second.id]
        for row in (first, second):
            request = sandbox.Request(CODE, (row.id,))
            sandbox.handle(runner, place, request, contract=contract, now=NOW)
        assert runner.calls == [
            ("print(1)", {"a.md": b"one"}, limits),
            ("print(1)", {"a.md": b"two"}, limits),
        ]


def test_sandbox_reads_a_repeated_input_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    real_read = drafts.read
    reads: list[int] = []

    def read(place: drafts.Place, draft_id: int) -> tuple[drafts.Draft, bytes]:
        reads.append(draft_id)
        return real_read(place, draft_id)

    monkeypatch.setattr(drafts, "read", read)
    with iq_db() as db:
        place = _place(db, tmp_path, 1)
        source = _input(place, b"one")
        request = sandbox.request_of({"code": CODE, "inputs": [source.id] * 50})
        runner = RecordingRunner()
        contract = sandbox.Contract(sandbox.Limits(1, 64))
        with pytest.raises(sandbox.SandboxRefused) as caught:
            sandbox.handle(runner, place, request, contract=contract, now=NOW)
        assert caught.value.code == "bad_ask"
        assert runner.calls == []
        assert reads == [source.id]


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _runs_process(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = {name.name.split(".")[0] for name in node.names}
            if isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
            if names & {"subprocess", "multiprocessing"}:
                return True
        elif isinstance(node, ast.Call) and _name(node.func) in {"system", "exec", "eval"}:
            return True
    return False


def _constructs_sandbox(source: str) -> bool:
    return (
        "deploy_workflow.iq.sandbox" in source or "from deploy_workflow.iq import sandbox" in source
    ) and any(
        isinstance(node, ast.Call) and _name(node.func) in {"Contract", "Limits"}
        for node in ast.walk(ast.parse(source))
    )


def test_source_checks_flag_process_use_and_sandbox_construction() -> None:
    process_sources = (
        "import os\nos.popen('x')",
        "import os\nos.posix_spawn('x', [], {})",
        "import os\nos.execv('x', [])",
        "import os\ngetattr(os, 'sys' + 'tem')('x')",
        "__import__('subprocess').run(['x'])",
        "import importlib\nimportlib.import_module('subprocess').run(['x'])",
        "import pty\npty.spawn('x')",
        "import asyncio\nasyncio.create_subprocess_exec('x')",
        "from asyncio import create_subprocess_shell as launch",
        "from os import fork as run\nrun()",
        "import os as system_os\nsystem_os.spawnv(0, 'x', [])",
        "import multiprocessing as mp",
        "from importlib import import_module as load\nload('asyncio.subprocess')",
        "exec('x')",
        "eval('x')",
    )
    contract_sources = (
        "from deploy_workflow.iq.sandbox import Limits as L\nL(1, 1)",
        "from deploy_workflow.iq import gates, sandbox\n"
        "contract = sandbox.Contract(sandbox.Limits(1, 1))",
        "import deploy_workflow.iq.sandbox as sb\nmake = sb.Contract\nmake(limits)",
    )
    assert [source for source in process_sources if not _runs_process(source)] == []
    assert [source for source in contract_sources if not _constructs_sandbox(source)] == []
    assert not _runs_process("import os as fs\nfs.link(source, target)")
    assert not _constructs_sandbox("from other import Limits as L\nL(1, 1)")


def test_iq_runs_no_process() -> None:
    for module in MODULES:
        path = IQ / f"{module}.py"
        nodes = ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        for node in nodes:
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = {name.name.split(".")[0] for name in node.names}
                if isinstance(node, ast.ImportFrom) and node.module:
                    names.add(node.module.split(".")[0])
                assert not names & {"subprocess", "multiprocessing"}, path
            elif isinstance(node, ast.Call):
                forbidden = {"system", "exec", "eval", "Contract", "Limits"}
                assert _name(node.func) not in forbidden, path
            elif isinstance(node, ast.ClassDef):
                assert "Runner" not in {_name(base) for base in node.bases}, path
                if module != "sandbox" or node.name != "Runner":
                    methods = {
                        item.name
                        for item in node.body
                        if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
                    }
                    assert "run" not in methods, path

    for path in IQ.parents[1].rglob("*.py"):
        if path.parent != IQ:
            source = path.read_text(encoding="utf-8")
            assert "deploy_workflow.iq.sandbox" not in source, path
            assert "from deploy_workflow.iq import sandbox" not in source, path
