"""Causal tests for S1.3a-2b1: unconditional provenance, T_accept/T_publish 6-tree purge,
transitive downstream, open-feed/filing, and parallel width=2."""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable
from concurrent.futures import Future, wait
from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from test_cpos_signal_authority_runtime import _V, CUTOFF, _Ad, _ok, _rt, _seed, _upd

from deploy_vii.registry import dependencies
from deploy_vii.registry import plan as plan_modules
from deploy_workflow import handoff_contract, run_events
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.model import adapter, handoff, turn
from deploy_workflow.model.run_lock import RunDirBusy
from deploy_workflow.owners import cpos

hc, hm, tr = handoff_contract, handoff, turn


@pytest.mark.parametrize(("revoked", "tag"), [("CP-DR", "vd"), ("CP-NEWS", "v1")])
def test_partial_layer_audit_inherits_both_producers_and_purges_consumers(
    tmp_path: Path, revoked: str, tag: str
) -> None:
    from test_cpos_news_pack_isolation import AS_OF, ENT, _make_sealed
    from test_qa_s9_hybrid import LAYER_ANSWER

    from deploy_workflow.handoff_contract import LAYER_AUDIT_MARKER
    from deploy_workflow.owners.cpos_launch_prompts import H2_RULE

    root, out = tmp_path / "signal-root", tmp_path / "out"
    ids, _, sealed, _ = _make_sealed(root)
    manifest = _manifest(tmp_path / "in", ("CP-DR", "CP-NEWS", "CP-5"))
    plan = json.loads(manifest.read_text())
    plan["run"].update(issuer_id=ENT.issuer_id, issuer_name=ENT.canonical_name, as_of=str(AS_OF))
    plan.update(cp5_hybrid=True, cp5_hybrid_mode="layer")
    audit = f"{LAYER_AUDIT_MARKER}\n{H2_RULE}".encode()
    (manifest.parent / "audit.md").write_bytes(audit)
    name = cpos.NEWS_PACK_SEALED_NAME
    (manifest.parent / name).write_bytes(sealed)
    plan["instructions"]["CP-5QL1"] = {"path": "audit.md", "sha256": cpos._sha(audit)}
    plan["sources"][name] = {"path": name, "sha256": cpos._sha(sealed)}
    manifest.write_text(json.dumps(plan))
    accepted: dict[str, set[int]] = {}
    survivors = {"CP-0", "CP-1", "CP-DR", "CP-NEWS"} - {revoked}
    before: dict[str, str] = {}

    def answer(req, idx, _rid):
        context = json.loads(req.messages[1].text)
        module = context["module_id"]
        if module == "CP-DR" and idx == 0:
            # The sealed News Pack deselected this story. CP-DR admits it through Signal search.
            return _ok(tr.ToolCall("s1", "signal_search", {"query": "drop"}))
        if module == "CP-5QL1":
            assert set(context["handoffs"]) == {"CP-0", "CP-1", "CP-DR", "CP-NEWS"}
            assert set(context["sources"]) == {"s.txt"}
            assert {tool.name for tool in req.tools} == {tool.name for tool in hm.TOOLS}
            body = LAYER_ANSWER
        else:
            body = _md()
        return _ok(tr.ToolCall("w", "write_handoff", {"markdown": body.decode()}))

    def revoke_after_acceptance(task, _raw):
        (seal,) = (out / "requests" / task.module_id).glob("*/1.signal_authority.json")
        admitted = hc.AdmittedSignalSet.from_bytes(seal.read_bytes())
        accepted[task.module_id] = {item.source_id for item in admitted.items}
        if task.module_id == "CP-5QL1":
            assert cpos.request_notices(task) == ()
        if task.module_id == "CP-5":
            before.update(_snapshot(out / "requests"))
            _upd(
                root / "signal" / "signal.db",
                "UPDATE sources SET ai_permitted=0 WHERE id=?",
                ids[tag],
            )

    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(
            manifest,
            out,
            execute=_executor(root, out, answer, cutoff=AS_OF),
            check=lambda *_: (),
            on_handoff=revoke_after_acceptance,
            signal_root=root,
        )
    assert accepted["CP-DR"] == {ids["vd"]}
    assert ids["v1"] in accepted["CP-NEWS"] and ids["vd"] not in accepted["CP-NEWS"]
    assert accepted["CP-5QL1"] == accepted["CP-5"] == accepted["CP-DR"] | accepted["CP-NEWS"]
    assert {k.split("/")[0] for k in before if k.endswith("/1.response.md")} == {
        *survivors,
        revoked,
        "CP-5QL1",
        "CP-5",
    }
    after = _snapshot(out / "requests")
    assert {k.split("/")[0] for k in after if k.endswith("/1.response.md")} == survivors
    assert {k: v for k, v in after.items() if k.split("/")[0] in survivors} == {
        k: v for k, v in before.items() if k.split("/")[0] in survivors
    }


def test_affected_digests_accepts_only_recorded_sha256_metadata(tmp_path: Path) -> None:
    digest = hashlib.sha256(b"ordinary CP-DR invocation metadata").hexdigest()
    directory_digest = hashlib.sha256(b"ordinary invocation directory metadata").hexdigest()
    records = (
        {"module_id": "CP-DR", "invocation_digest": digest},
        {"module_id": "CP-DR", "invocation_digest": "pending"},
    )
    (tmp_path / "calls.jsonl").write_text(
        "\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8"
    )
    modules = tmp_path / "modules"
    for name in (directory_digest, "pending"):
        invocation_dir = modules / name
        invocation_dir.mkdir(parents=True)
        (invocation_dir / "invocation.json").write_text(
            json.dumps({"messages": [{}, {"content": '{"module_id":"CP-DR"}'}]}),
            encoding="utf-8",
        )

    assert cpos._affected_digests(tmp_path, {"CP-DR"}) == {digest, directory_digest}


def _md(body: str = "B.") -> bytes:
    return (
        "## Request\nNorthbridge (NBH).\n\n## Sources\n| N | D |\n|---|---|\n| A | 2025-05-10 |\n\n"
        f"## Findings\n{body}\n\n## Calculations\nN.\n\n## Gaps\nN.\n\n## Next module\nGo.\n"
    ).encode()


def _manifest(
    base: Path, modules: tuple[str, ...], retained: dict[str, cpos.RetainedHandoff] | None = None
) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    (base / "i.md").write_bytes(b"Do.\n<!-- METHOD_MARK -->\nTDR.6")
    (base / "s.txt").write_bytes(b"Src.")
    ih = hashlib.sha256((base / "i.md").read_bytes()).hexdigest()
    sh = hashlib.sha256(b"Src.").hexdigest()
    ordered = tuple(m for m in plan_modules(modules) if m != "CP-MODEL")
    route = {
        "module_id": ordered[0],
        "heading": "Findings",
        "kind": "prose",
        "block_id": "key-findings",
    }
    plan_obj = {
        "execution": "synthetic",
        "run": {
            "run_id": "r1",
            "issuer_id": "NBH",
            "issuer_name": "Northbridge",
            "as_of": CUTOFF.isoformat(),
            "case_kind": "public",
            "pathway": "credit_snapshot",
            "requested_modules": list(ordered),
        },
        "instructions": {m: {"path": "i.md", "sha256": ih} for m in ordered},
        "sources": {"s.txt": {"path": "s.txt", "sha256": sh}},
        "layout": {"blocks": ["key-findings"], "routes": [route], "scope": "Test scope."},
        "retained_handoffs": {k: v.model_dump() for k, v in (retained or {}).items()},
        "provider_cap_usd": "0",
        "max_attempts": 1,
    }
    mpath = base / "workflow.json"
    mpath.write_text(json.dumps(plan_obj), encoding="utf-8")
    return mpath


def _executor(root: Path, out: Path, fn: Any, *, cutoff: date = CUTOFF) -> hm.HandoffExecutor:
    _, rt = _rt(root)
    return hm.HandoffExecutor(
        out / "live",
        adapter=_Ad(fn),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        events=out,
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=cutoff,
        lookup_runtime=rt,
        signal_authority_verifier=cpos.make_signal_authority_verifier(root),
    )


def _dr_handler(query: str | None = "Desk", body_fn: Any = None) -> Any:
    def fn(req: tr.TurnRequest, idx: int, _rid: str) -> adapter.AdapterReply:
        mod = json.loads(req.messages[1].text)["module_id"]
        if query is not None and mod == "CP-DR" and idx == 0:
            return _ok(tr.ToolCall("s1", "signal_search", {"query": query}))
        body = body_fn(mod) if body_fn else f"Out {mod}"
        return _ok(tr.ToolCall("w1", "write_handoff", {"markdown": _md(body).decode()}))

    return fn


def _run_live(
    tmp: Path, name: str, sig_root: Path, modules: tuple[str, ...], handler: Any, **kw: Any
) -> Path:
    out = tmp / name
    mf = _manifest(tmp / f"in_{name}", modules, kw.pop("retained", None))
    ex = _executor(sig_root, out, handler)
    return cpos.run_handoffs(mf, out, execute=ex, check=lambda _t, _r: (), events=out, **kw)


def _snapshot(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _revocation_executor(
    tmp_path: Path, handler: Any, modules: tuple[str, ...] = ("CP-1",)
) -> tuple[hm.HandoffExecutor, Any]:
    db, ids, store_id = _seed(tmp_path / "sig")
    item = hc.AdmittedSignalItem(ids["n_ok"], "news", "https://ft.com/rss", False, 1, 1)
    executor = hm.HandoffExecutor(
        tmp_path / "run" / "live",
        adapter=_Ad(handler),
        cap_usd=Decimal(25),
        check=lambda _t, _r: (),
        admitted_signal=dict.fromkeys(modules, hc.AdmittedSignalSet(store_id, (item,))),
        signal_authority_verifier=cpos.make_signal_authority_verifier(tmp_path / "sig"),
    )
    return executor, partial(_upd, db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["n_ok"])


def _run_revocation_case(tmp_path: Path, out: Path, executor: hm.HandoffExecutor) -> None:
    cpos.run_handoffs(
        _manifest(tmp_path / "in", ("CP-0", "CP-1", "CP-1A")),
        out,
        execute=executor,
        check=executor.check,
        signal_authority_verifier=executor.signal_authority_verifier,
        width=2,
    )


@pytest.mark.parametrize("sink", ["stub", "call_record", "compaction_record", "build"])
def test_revocation_halts_peer_before_writing_failure_evidence(
    tmp_path: Path, monkeypatch: Any, sink: str
) -> None:
    peer_ready, writing, peer_checked = (threading.Event() for _ in range(3))
    out = tmp_path / "run"

    def reply(req: tr.TurnRequest, index: int, _rid: str) -> adapter.AdapterReply:
        module = json.loads(req.messages[1].text)["module_id"]
        if module == "CP-1":
            if index == 0:
                return _ok(tr.ToolCall("read", "list_sources", {}), raw=b"{}")
            assert peer_ready.wait(5)
            (out / "inputs" / cpos.NEWS_PACK_VIEW_NAME).write_text("unpublished model view")
            revoke()
        response = _ok(tr.ToolCall("write", "write_handoff", {"markdown": _md().decode()}))
        return replace(response, compactions=(tr.Compaction("start"),))

    executor, revoke = _revocation_executor(tmp_path, reply)
    original_run = executor._run_module

    def check_peer(task: hc.HandoffTask) -> bytes:
        if task.module_id == "CP-1A":
            peer_ready.set()
            assert writing.wait(5)
            with pytest.raises(cpos.ModuleHalted) as halted:
                task.proceed()
            peer_checked.set()
            raise halted.value
        return original_run(task)

    owner, name, is_revoked = {
        "stub": (hm, "_put", lambda a, _k: b"revoked_after_dispatch" in a[1]),
        "call_record": (executor.log, "append", lambda a, _k: a[0].error_class == revoked),
        "compaction_record": (hm, "_compaction_record", lambda _a, k: k["redact_attempt_id"]),
        "build": (hm.CallRecord, "build", lambda _a, k: k["error_class"] == revoked),
    }[sink]
    revoked = "signal_authority_revoked"
    original = getattr(owner, name)

    def fail_revoked(*args: Any, **kw: Any) -> Any:
        if is_revoked(args, kw):
            writing.set()
            assert peer_checked.wait(5)
            raise OSError("private storage diagnostic")
        return original(*args, **kw)

    monkeypatch.setattr(owner, name, fail_revoked)
    monkeypatch.setattr(executor, "_run_module", check_peer)
    with pytest.raises(hc.SignalAuthorityRevoked) as raised:
        _run_revocation_case(tmp_path, out, executor)
    assert any(note.endswith("OSError") for note in raised.value.__notes__)
    assert all("private storage" not in note for note in raised.value.__notes__)
    assert list(out.glob("requests/CP-0/*/1.response.md"))
    assert not list(out.glob("requests/CP-1/*/1.request.json"))
    assert not list(out.glob("live/modules/*/1.request.json"))
    assert not list(out.glob("live/raw/*.json"))
    assert not (out / "inputs" / cpos.NEWS_PACK_VIEW_NAME).exists()
    assert not list(out.glob("delivery-*.json"))
    assert not list(out.glob("pending-deliveries/*"))
    assert not list(out.glob("deliveries/*"))


def _prepare_interrupted_join(
    tmp_path: Path, monkeypatch: Any, shutdown: str
) -> tuple[hm.HandoffExecutor, KeyboardInterrupt, threading.Event, list[threading.Thread]]:
    stalled = shutdown == "stalled_write"
    twice = stalled or shutdown == "second_interrupt"
    in_flight, returning, before_write, resume = (threading.Event() for _ in range(4))
    peers: list[threading.Thread] = []
    interrupt, second = KeyboardInterrupt("first interrupt"), KeyboardInterrupt("second interrupt")

    def reply(req: tr.TurnRequest, _index: int, _rid: str) -> adapter.AdapterReply:
        module = json.loads(req.messages[1].text)["module_id"]
        if module == "CP-1":
            in_flight.set()
            assert returning.wait(5)
            revoke()
        write = tr.ToolCall("write", "write_handoff", {"markdown": _md().decode()})
        return _ok(write, raw=b"{}" if module == "CP-1A" else None)

    executor, revoke = _revocation_executor(tmp_path, reply, ("CP-1", "CP-1A"))
    original_run = executor._run_module
    take_off, join = cpos._ModuleLoop._take_off, cpos._Threads.join
    append, write_raw = executor.log.append, executor.log.write_raw

    def run_peer(task: hc.HandoffTask) -> bytes:
        if task.module_id == "CP-1A" and not twice:
            assert returning.wait(5)
            raise SystemExit("peer worker interrupted")
        return original_run(task)

    def peer_write(*args: Any, **kwargs: Any) -> Path | None:
        if not stalled:
            append(*args, **kwargs)
            if args[0].module_id != "CP-1A":
                return None
        peers.append(threading.current_thread())
        before_write.set()
        assert resume.wait(10)
        return write_raw(*args, **kwargs) if stalled else None

    def interrupt_launch(loop: Any, board: Any, pool: Any, width: int) -> None:
        take_off(loop, board, pool, width)
        if {"CP-1", "CP-1A"} <= loop.flights.keys():
            assert in_flight.wait(5)
            assert not twice or before_write.wait(5)
            raise interrupt

    def releasing_join(pool: Any) -> None:
        returning.set()
        if twice:
            revoker = next(t for t in pool._threads if t.name == "cpos-module-CP-1")
            revoker.join(5)
            assert not revoker.is_alive() and peers[0].is_alive()
            raise second
        join(pool)

    monkeypatch.setattr(executor, "_run_module", run_peer)
    monkeypatch.setattr(executor.log, "write_raw" if stalled else "append", peer_write)
    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", interrupt_launch)
    monkeypatch.setattr(cpos._Threads, "join", releasing_join)
    return executor, second if twice else interrupt, resume, peers


@pytest.mark.parametrize(
    "shutdown", ["interrupt", "second_interrupt", "purge_failure", "stalled_write"]
)
def test_interrupt_purges_revocation_reported_during_join(
    tmp_path: Path, monkeypatch: Any, shutdown: str
) -> None:
    out = tmp_path / "run"
    executor, expected, resume, peers = _prepare_interrupted_join(tmp_path, monkeypatch, shutdown)
    purge, purge_calls = cpos._purge_unpublished_on_revocation, []

    def purge_locked(loop: Any, *args: Any) -> None:
        with pytest.raises(RunDirBusy), cpos._single_writer(out):
            pytest.fail("purge ran without holding the run's single-writer lock")
        purge_calls.append(loop.directory)
        purge(loop, *args)
        if shutdown == "purge_failure":
            raise OSError("private purge diagnostic")

    monkeypatch.setattr(cpos, "_purge_unpublished_on_revocation", purge_locked)
    try:
        with pytest.raises(KeyboardInterrupt) as raised:
            _run_revocation_case(tmp_path, out, executor)
        if shutdown == "stalled_write":
            assert purge_calls == [out]
            _assert_incomplete_purge(out, raised.value)
    finally:
        resume.set()
        for peer in peers:
            peer.join(5)
            assert not peer.is_alive()
    assert raised.value is expected
    assert purge_calls == ([out, out] if shutdown == "stalled_write" else [out])
    assert not list(out.glob("requests/CP-1/*/1.request.json"))
    assert not list(out.glob("requests/CP-1A/*/1.request.json"))
    assert not list(out.glob("requests/CP-1A/*/1.response.md"))
    assert not list(out.glob("live/raw/*.json"))
    assert len(list(out.glob("live/modules/*/0.response.json"))) == 2  # CP-0 and revoked stub
    (clean_invocation,) = out.glob("live/modules/*/invocation.json")
    assert cpos._invocation_module_id(clean_invocation) == "CP-0"
    if shutdown == "purge_failure":
        [note] = raised.value.__notes__
        assert "OSError" in note and "private purge" not in note


def _assert_incomplete_purge(out: Path, interrupt: KeyboardInterrupt) -> None:
    assert interrupt.__notes__ == [
        "module join incomplete: interrupted during shutdown",
        "revocation purge incomplete: artifact writes did not drain",
    ]
    assert not list(out.glob("requests/CP-1/*/1.request.json"))
    assert list(out.glob("requests/CP-1A/*/1.request.json"))
    assert len(list(out.glob("live/modules/*/invocation.json"))) == 2


def test_revocation_detected_after_second_interrupt_purges_unpublished_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "run"
    dispatched, return_response = threading.Event(), threading.Event()
    futures: list[Future[tuple[bytes, str]]] = []
    first, second = KeyboardInterrupt("first interrupt"), KeyboardInterrupt("second interrupt")

    def reply(req: tr.TurnRequest, _index: int, _request_id: str) -> adapter.AdapterReply:
        if json.loads(req.messages[1].text)["module_id"] == "CP-1":
            dispatched.set()
            assert return_response.wait(5), "the test did not release the pending provider call"
            revoke()
        return _ok(tr.ToolCall("write", "write_handoff", {"markdown": _md().decode()}))

    executor, revoke = _revocation_executor(tmp_path, reply)
    take_off = cpos._ModuleLoop._take_off

    def interrupt_launch(
        loop: cpos._ModuleLoop, board: cpos._Board, pool: cpos._Threads, width: int
    ) -> None:
        take_off(loop, board, pool, width)
        if "CP-1" in loop.flights:
            futures.append(loop.flights["CP-1"][1])
            assert dispatched.wait(5), "CP-1 did not reach the provider"
            assert list(out.glob("requests/CP-1/*/1.request.json"))
            raise first

    def interrupt_join(_pool: cpos._Threads) -> None:
        raise second

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", interrupt_launch)
    monkeypatch.setattr(cpos._Threads, "join", interrupt_join)
    try:
        with pytest.raises(KeyboardInterrupt) as raised:
            _run_revocation_case(tmp_path, out, executor)
        assert raised.value is second
        (revoker,) = futures
        assert not revoker.done()
    finally:
        return_response.set()

    assert isinstance(revoker.exception(timeout=5), hc.SignalAuthorityRevoked)
    assert list(out.glob("requests/CP-0/*/1.response.md"))
    assert not list(out.glob("requests/CP-1/*/1.request.json"))


def _revoke_worker(
    db: Path, source_id: int, release: threading.Event, future: Future[tuple[bytes, str]]
) -> None:
    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", source_id)
    release.set()
    assert isinstance(future.exception(timeout=5), hc.SignalAuthorityRevoked)


def _assert_two_revocation_cleanups(
    requests: Path, cp0: dict[str, str], purge_calls: list[Path], revoke_second: Callable[[], None]
) -> None:
    assert not list((requests / "CP-1").glob("*/1.request.json"))
    assert list((requests / "CP-1A").glob("*/1.request.json"))
    assert _snapshot(requests / "CP-0") == cp0
    first_purge_count = len(purge_calls)
    assert first_purge_count
    revoke_second()
    assert not list((requests / "CP-1A").glob("*/1.request.json"))
    assert _snapshot(requests / "CP-0") == cp0
    assert len(purge_calls) > first_purge_count


def test_second_revocation_after_interrupted_join_purges_its_own_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, root = tmp_path / "run", tmp_path / "sig"
    requests = out / "requests"
    db, ids, store_id = _seed(root)
    items = {
        "CP-1": hc.AdmittedSignalItem(ids["n_ok"], "news", "https://ft.com/rss", False, 1, 1),
        "CP-1A": hc.AdmittedSignalItem(ids["v_ok"], "vendor_email", _V, True, 1, 1),
    }
    entered = {module: threading.Event() for module in items}
    release = {module: threading.Event() for module in items}
    futures: dict[str, Future[tuple[bytes, str]]] = {}
    cp0: dict[str, str] = {}
    purge_calls: list[Path] = []
    first, second = KeyboardInterrupt("first interrupt"), KeyboardInterrupt("second interrupt")

    def reply(req: tr.TurnRequest, _index: int, _rid: str) -> adapter.AdapterReply:
        module = json.loads(req.messages[1].text)["module_id"]
        if module in items:
            entered[module].set()
            assert release[module].wait(10), f"test did not release {module}'s provider call"
        return _ok(tr.ToolCall("write", "write_handoff", {"markdown": _md().decode()}))

    executor = hm.HandoffExecutor(
        out / "live",
        adapter=_Ad(reply),
        cap_usd=Decimal(25),
        check=lambda _t, _r: (),
        admitted_signal={
            module: hc.AdmittedSignalSet(store_id, (item,)) for module, item in items.items()
        },
        signal_authority_verifier=cpos.make_signal_authority_verifier(root),
    )
    take_off, purge = cpos._ModuleLoop._take_off, cpos._purge_unpublished_on_revocation

    def request_files(module: str) -> list[Path]:
        return list((requests / module).glob("*/1.request.json"))

    def interrupt_launch(
        loop: cpos._ModuleLoop, board: cpos._Board, pool: cpos._Threads, width: int
    ) -> None:
        take_off(loop, board, pool, width)
        if items.keys() <= loop.flights.keys():
            for module in items:
                futures[module] = loop.flights[module][1]
                assert entered[module].wait(5), f"{module} did not reach the provider"
                assert request_files(module)
            cp0.update(_snapshot(requests / "CP-0"))
            assert any(name.endswith("/1.response.md") for name in cp0)
            raise first

    def interrupt_join(_pool: cpos._Threads) -> None:
        _revoke_worker(db, ids["n_ok"], release["CP-1"], futures["CP-1"])
        assert not futures["CP-1A"].done()
        raise second

    def purge_locked(loop: cpos._ModuleLoop, *args: Any, **kwargs: Any) -> None:
        with pytest.raises(RunDirBusy), cpos._single_writer(out):
            pytest.fail("purge ran without holding the run's single-writer lock")
        purge_calls.append(loop.directory)
        purge(loop, *args, **kwargs)

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", interrupt_launch)
    monkeypatch.setattr(cpos._Threads, "join", interrupt_join)
    monkeypatch.setattr(cpos, "_purge_unpublished_on_revocation", purge_locked)
    try:
        with pytest.raises(KeyboardInterrupt) as raised:
            _run_revocation_case(tmp_path, out, executor)
        assert raised.value is second
        _assert_two_revocation_cleanups(
            requests,
            cp0,
            purge_calls,
            partial(_revoke_worker, db, ids["v_ok"], release["CP-1A"], futures["CP-1A"]),
        )
    finally:
        for event in release.values():
            event.set()
        wait(futures.values(), timeout=5)


def test_unconditional_provenance_and_delivery_manifest(tmp_path: Path, monkeypatch: Any) -> None:
    sig_root = tmp_path / "sig"
    _db, ids, sid = _seed(sig_root)
    wrote, orig_put = [], cpos._put
    monkeypatch.setattr(cpos, "_put", lambda p, d: (wrote.append(p.name), orig_put(p, d))[1])
    receipt_path = _run_live(tmp_path, "run", sig_root, ("CP-0", "CP-DR"), _dr_handler())
    assert wrote.index("1.signal_authority.json") < wrote.index("1.response.md")
    for mod in ("CP-0", "CP-DR"):
        (fp,) = (tmp_path / "run" / "requests" / mod).iterdir()
        rev = json.loads((fp / "1.review.json").read_text())
        auth_b = (fp / "1.signal_authority.json").read_bytes()
        assert rev["signal_authority_sha256"] == hashlib.sha256(auth_b).hexdigest()
        assert len(json.loads(auth_b)["items"]) == (0 if mod == "CP-0" else 1)
    receipt = json.loads(receipt_path.read_text())
    assert receipt["signal_authority_schema"] == "signal_authority/1"
    assert receipt["signal_authority"]["signal_store_id"] == sid
    assert [i["source_id"] for i in receipt["signal_authority"]["items"]] == [ids["v_ok"]]


def test_t_accept_and_t_publish_6_tree_purge(tmp_path: Path, monkeypatch: Any) -> None:
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    out_a = tmp_path / "run_a"
    ex_a = _executor(sig_root, out_a, _dr_handler())
    orig_run = ex_a._run

    def revoke_accept(t: hc.HandoffTask) -> bytes:
        res = orig_run(t)
        if t.module_id == "CP-DR":
            _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
        return res

    monkeypatch.setattr(ex_a, "_run", revoke_accept)
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(
            _manifest(tmp_path / "in_a", ("CP-0", "CP-DR")),
            out_a,
            execute=ex_a,
            check=lambda _t, _r: (),
            events=out_a,
        )
    assert not any(out_a.glob("requests/CP-DR/*/1.response.md"))
    assert not any((out_a / "live" / "raw").glob("*"))
    assert list(out_a.glob("requests/CP-0/*/1.response.md"))

    _upd(db, "UPDATE sources SET ai_permitted=1, ai_epoch=1 WHERE id=?", ids["v_ok"])
    secret = "UNIQUE_WITHDRAWN_PASSAGE"
    _run_live(
        tmp_path,
        "run1",
        sig_root,
        ("CP-0", "CP-DR"),
        _dr_handler("Desk", lambda m: f"{secret} CP-DR" if m == "CP-DR" else f"Clean {m}"),
    )
    out1 = tmp_path / "run1"
    run1_snap = _snapshot(out1)

    in2, (fp_dr,) = tmp_path / "in_run2", (out1 / "requests" / "CP-DR").iterdir()
    in2.mkdir()
    for src, dst in (
        ("1.response.md", "r.md"),
        ("1.request.json", "req.json"),
        ("1.review.json", "rev.json"),
        ("1.signal_authority.json", "sa.json"),
    ):
        (in2 / dst).write_bytes((fp_dr / src).read_bytes())
    up_dr = {
        m: hashlib.sha256(_md(f"Clean {m}")).hexdigest()
        for m in dependencies(("CP-0", "CP-DR"))["CP-DR"]
    }
    pin_dr = cpos.RetainedHandoff(
        path="r.md",
        sha256=hashlib.sha256((in2 / "r.md").read_bytes()).hexdigest(),
        source_hashes={"s.txt": hashlib.sha256(b"Src.").hexdigest()},
        upstream=up_dr,
        origin_request=HandoffInput(
            path="req.json", sha256=hashlib.sha256((in2 / "req.json").read_bytes()).hexdigest()
        ),
        review=HandoffInput(
            path="rev.json", sha256=hashlib.sha256((in2 / "rev.json").read_bytes()).hexdigest()
        ),
        signal_authority=HandoffInput(
            path="sa.json", sha256=hashlib.sha256((in2 / "sa.json").read_bytes()).hexdigest()
        ),
    )
    barrier, orig_verify = threading.Barrier(2), cpos.verify_delivery

    def pause_before_publish(m_path: Path, st_dir: Path) -> Path:
        res = orig_verify(m_path, st_dir)
        if "pending-deliveries" in st_dir.parts:
            t = threading.Thread(
                target=lambda: (
                    barrier.wait(5),
                    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"]),
                ),
                daemon=True,
            )
            t.start()
            barrier.wait(5)
            t.join(5)
        return res

    monkeypatch.setattr(cpos, "verify_delivery", pause_before_publish)
    with pytest.raises(hc.SignalAuthorityRevoked):
        _run_live(
            tmp_path,
            "run2",
            sig_root,
            ("CP-0", "CP-DR", "CP-2"),
            _dr_handler(None, lambda m: f"Down {secret}" if m == "CP-2" else f"Clean {m}"),
            retained={"CP-DR": pin_dr},
        )
    out2 = tmp_path / "run2"
    assert not any(out2.glob("deliveries/*")) and not any(out2.glob("pending-deliveries/*"))
    for p in (
        *out2.glob("requests/CP-DR/**/*"),
        *out2.glob("requests/CP-2/**/*"),
        *(out2 / "live").rglob("*"),
        *(out2 / "inputs").glob("*"),
    ):
        if p.is_file() and p.name != "calls.jsonl":
            assert secret not in p.read_text(errors="ignore")
    assert (
        list(out2.glob("requests/CP-0/*/1.response.md"))
        and (out2 / "live" / "calls.jsonl").is_file()
    )
    assert _snapshot(out1) == run1_snap


def test_downstream_open_feed_filing_and_parallel_width_two(
    tmp_path: Path, monkeypatch: Any
) -> None:
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    _run_live(tmp_path, "of", sig_root, ("CP-DR",), _dr_handler("8-K"))
    ex_of2 = _executor(sig_root, tmp_path / "of2", _dr_handler("News"))
    orig_exec = ex_of2._execute_turn_tools
    monkeypatch.setattr(
        ex_of2,
        "_execute_turn_tools",
        lambda mt, *a: (
            orig_exec(mt, *a),
            _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["n_ok"])
            if mt.task.module_id == "CP-DR"
            else None,
        )[0],
    )
    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(
            _manifest(tmp_path / "in_of2", ("CP-DR",)),
            tmp_path / "of2",
            execute=ex_of2,
            check=lambda _t, _r: (),
        )

    _upd(db, "UPDATE sources SET ai_permitted=1, ai_epoch=1 WHERE id=?", ids["v_ok"])
    cp2_calls: list[str] = []
    with pytest.raises(hc.SignalAuthorityRevoked):
        _run_live(
            tmp_path,
            "ds",
            sig_root,
            ("CP-0", "CP-DR", "CP-2"),
            lambda req, idx, r: (
                cp2_calls.append("CP-2")
                if json.loads(req.messages[1].text)["module_id"] == "CP-2"
                else None,
                _dr_handler()(req, idx, r),
            )[1],
            on_handoff=lambda t, _r: (
                _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
                if t.module_id == "CP-DR"
                else None
            ),
        )
    assert (
        cp2_calls == []
        and list((tmp_path / "ds").glob("requests/CP-0/*/1.response.md"))
        and not list((tmp_path / "ds").glob("requests/CP-DR/*/1.response.md"))
    )

    out_par = tmp_path / "par"
    with pytest.raises(hc.SignalAuthorityRevoked) as exc_par:
        cpos.run_handoffs(
            _manifest(tmp_path / "in_par", ("CP-0", "CP-1")),
            out_par,
            execute=lambda t: (
                (_ for _ in ()).throw(hc.SignalAuthorityRevoked("signal_ai_revoked"))
                if t.module_id == "CP-1"
                else _md("Clean")
            ),
            check=lambda _t, _r: (),
            width=2,
        )
    assert run_events.stop_reason(exc_par.value) == "signal_authority_revoked"
    assert list(out_par.glob("requests/CP-0/*/1.response.md")) and not list(
        out_par.glob("requests/CP-1/*/1.response.md")
    )


@pytest.mark.parametrize("variant", ["c1", "c2"])
@pytest.mark.parametrize("revoker", ["CP-DR", "CP-1D"])
def test_ak14c_a_news_module_in_flight_is_purged_whichever_module_revokes_first(
    tmp_path: Path, monkeypatch: Any, revoker: str, variant: str
) -> None:
    """CP-NEWS is in flight with the admitted set of its sealed news pack when CP-DR or CP-1D
    reports a revocation of the store. c1: it proceeds, and its own failure is the revocation,
    not a halt (it verifies its own set first). c2: it does not proceed and ends halted. Either
    way it is purged."""
    from test_cpos_news_pack_isolation import _make_sealed, _prepare_with_pack

    sig_root = tmp_path / "sig"
    _, _, sealed, _ = _make_sealed(sig_root)
    prepared = _prepare_with_pack(tmp_path, sig_root, sealed)
    assert {"CP-DR", "CP-1D", "CP-NEWS"} <= set(prepared.ordered)
    plan_obj = json.loads(prepared.manifest.read_text(encoding="utf-8"))
    route = {
        "module_id": "CP-0",
        "heading": "Findings",
        "kind": "prose",
        "block_id": "key-findings",
    }
    plan_obj.update(execution="synthetic", provider_cap_usd="0", max_attempts=1)
    plan_obj["publish_forecast"] = False
    plan_obj["layout"] = {"blocks": ["key-findings"], "routes": [route], "scope": "Test scope."}
    manifest = prepared.directory / "synth.workflow.json"
    manifest.write_text(json.dumps(plan_obj), encoding="utf-8")

    out, db = tmp_path / "out", sig_root / "signal" / "signal.db"
    reported, report = threading.Event(), cpos._ModuleLoop._report

    def watched(board: Any, module_id: str, error: Exception) -> None:
        report(board, module_id, error)
        reported.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_report", staticmethod(watched))
    news: dict[str, Any] = {}
    in_flight = threading.Event()

    def execute(task: hc.HandoffTask) -> bytes:
        if task.module_id == revoker:
            assert in_flight.wait(10)  # CP-NEWS was dispatched before the store changed
            _upd(db, "UPDATE sources SET ai_permitted=0")  # every admitted source is revoked
            raise hc.SignalAuthorityRevoked("signal_ai_revoked")
        if task.module_id == "CP-NEWS":
            live = out / "live" / "modules" / "CP-NEWS"
            live.mkdir(parents=True)
            (live / "invocation.json").write_text("{}", encoding="utf-8")
            in_flight.set()
            news["sent"] = bool(list(out.glob("requests/CP-NEWS/*/1.request.json")))
            news["view"] = (out / "inputs" / cpos.NEWS_PACK_VIEW_NAME).is_file()
            assert task.admitted_signal.items and reported.wait(10)
            try:
                if variant == "c1":
                    task.proceed()  # its own set is verified first: its failure is the revocation
                raise cpos.ModuleHalted(  # c2: as the executor's last look does, no proceed
                    "cpos_halted: CP-NEWS: a Signal authority revocation was reported"
                )
            except Exception as error:
                news["ended"] = type(error)
                raise
        return _md()

    with pytest.raises(hc.SignalAuthorityRevoked):
        cpos.run_handoffs(
            manifest,
            out,
            execute=execute,
            check=lambda _t, _r: (),
            events=out,
            width=None,
            signal_root=sig_root,
        )
    assert news["sent"] and news["view"]
    assert news["ended"] is (hc.SignalAuthorityRevoked if variant == "c1" else cpos.ModuleHalted)
    left = [p for p in (out / "requests" / "CP-NEWS").rglob("*") if p.is_file()]
    assert not [p for p in left if cpos._is_purged_request_file(p.name)]
    assert not [p for p in (out / "live" / "modules").rglob("*") if p.is_file()]
    assert not (out / "inputs" / cpos.NEWS_PACK_VIEW_NAME).exists()


@pytest.mark.parametrize("variant", ["c1", "c2"])
def test_a_filing_admitted_mid_run_is_purged_when_another_module_revokes(
    tmp_path: Path, monkeypatch: Any, variant: str
) -> None:
    """CP-DR admits a feed item in its first call, through ``ModuleTools``, and writes its
    request and live files; CP-1A, running beside it, reports the store's revocation before CP-DR's
    second call. c1: CP-DR proceeds, and verifies the set it admitted first, so its failure is the
    revocation. c2: it ends halted without proceeding. Either way it is purged (the admitted set
    is known to the launch when it is admitted, not only at dispatch or acceptance); CP-0, clean,
    survives."""
    sig_root = tmp_path / "sig"
    db, ids, _ = _seed(sig_root)
    out = tmp_path / "out"
    ex = _executor(sig_root, out, _dr_handler("News"))
    admitted, reported, report = threading.Event(), threading.Event(), cpos._ModuleLoop._report

    def watched(board: Any, module_id: str, error: Exception) -> None:
        report(board, module_id, error)
        reported.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_report", staticmethod(watched))
    turn_of = ex._turn

    def turn(task: hc.HandoffTask, folder: Path, digest: str, index: int, request: Any) -> Any:
        if task.module_id == "CP-1A":
            assert admitted.wait(10)  # CP-DR admitted its filing before the store changes
            _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["n_ok"])
            raise hc.SignalAuthorityRevoked("signal_ai_revoked")
        if task.module_id == "CP-DR" and index == 1:
            assert task.admitted_signal == hc.AdmittedSignalSet()  # nothing sent at dispatch
            admitted.set()
            assert reported.wait(10)
            if variant == "c2":
                raise cpos.ModuleHalted("cpos_halted: CP-DR: a Signal authority revocation")
        return turn_of(task, folder, digest, index, request)

    monkeypatch.setattr(ex, "_turn", turn)
    with pytest.raises(hc.SignalAuthorityRevoked) as raised:
        cpos.run_handoffs(
            _manifest(tmp_path / "in", ("CP-0", "CP-1", "CP-1A", "CP-DR")),
            out,
            execute=ex,
            check=lambda _t, _r: (),
            events=out,
            width=None,
        )
    notes = getattr(raised.value, "__notes__", [])
    assert any(n.startswith("CP-DR also stopped") for n in notes) == (variant == "c1")
    assert list(out.glob("requests/CP-0/*/1.response.md"))
    assert list(out.glob("requests/CP-1/*/1.response.md"))
    assert not [p for p in (out / "requests" / "CP-DR").rglob("*") if p.is_file()]
    live = {
        cpos._invocation_module_id(p) for p in (out / "live" / "modules").glob("*/invocation.json")
    }
    assert live == {"CP-0", "CP-1"}
