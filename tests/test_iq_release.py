"""Unit tests for the IQ Signal release funnel, run sources, and resume checks."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.handoff_contract import AdmittedSignalSet
from deploy_workflow.iq import chat, install, labels, schema_1b, session_locks, signal_carry
from deploy_workflow.iq.chat import Cite
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.release import (
    WITHHELD,
    ReleaseDeps,
    ReleaseOutcome,
    RunWithheld,
    SessionLocks,
    WithheldOutcome,
    can_resume,
    check_first_send,
    release_result,
    run_sources,
)
from deploy_workflow.iq.signal_carry import (
    CAUSE,
    Carried,
    Holder,
    NoLongerPermitted,
    Release,
    ToolResult,
    Withhold,
)
from deploy_workflow.iq.spend import TOO_LONG, Hold
from deploy_workflow.iq.store import Store
from deploy_workflow.owners import cpos_history
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal import store as sig_store

NOW = datetime(2026, 12, 20, 9, tzinfo=UTC)
LATER = datetime(2026, 12, 20, 10, tzinfo=UTC)
LUNA, OPUS = "copilot-luna-xhigh", "copilot-opus-high"
URL, OTHER_URL = "https://news.example.test/example-p", "https://news.example.test/example-q"
STORE_ID = "0123456789abcdef"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _admit_in(sig_dir: Path, url: str = URL) -> Carried:
    with closing(sig_store.open_db(sig_dir)) as db:
        sid_int = sig_store.propose_source(db, "Example P", "news", url, "owner")
        sig_store.set_source_state(db, sid_int, "approved")
        row = sig_store.set_source_policy(db, sid_int, ai_permitted=True)
        admitted = ai_ledger.AdmittedSource(
            sid_int, "news", url, False, row["ai_epoch"], row["excerpt_epoch"]
        )
        return signal_carry.from_admitted(admitted, ai_ledger.store_id(db))


def _revoke_in(sig_dir: Path, source: Carried) -> None:
    with closing(sig_store.open_db(sig_dir)) as db:
        sig_store.set_source_policy(db, source.source_id, ai_permitted=False)


def _setup_iq(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[ChatStore, Path, ReleaseDeps]:
    iq_dir, sig_dir = tmp_path / "iq", tmp_path / "sig"
    iq_dir.mkdir()
    sig_dir.mkdir()
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(iq_dir))
    iq_dir.chmod(0o700)
    Store(iq_dir)
    cs = ChatStore(iq_dir)
    install.ensure(iq_dir, schema_1b.FAMILY)
    return cs, sig_dir, ReleaseDeps(cs, sig_dir, lambda: LATER)


def _started(
    db: sqlite3.Connection,
    *,
    model: str = LUNA,
    context: int = 10,
    private: bool = False,
    session: chat.Session | None = None,
) -> tuple[str, int, Hold]:
    if session is None:
        session = chat.new_session(db, 1, model, context_bytes=context, now=NOW)
    _, answer = chat.add_turn(db, session, text="Q", pins=(), raise_private=private, now=NOW)
    hold_id = db.execute(
        "INSERT INTO holds"
        " (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)"
        " VALUES (1, ?, '2026-12', ?, 8, 2, 1050000, '16', 'held') RETURNING id",
        (answer.id, model),
    ).fetchone()[0]
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, answer.id))
    gen = chat.acquire_generation(db, answer.id)
    assert gen is not None and chat.begin_send(db, answer.id, gen, 8, now=NOW)
    db.execute("UPDATE sessions SET context_bytes = ? WHERE id = ?", (context, session.id))
    hold_args: tuple[Any, ...] = (
        hold_id, 1, answer.id, "2026-12", model, 8, 2, 1_050_000, Decimal(16),
        None, None, "held", False,
    )
    return session.id, answer.id, Hold(*hold_args)


def _rows(db: sqlite3.Connection) -> list[list[tuple[Any, ...]]]:
    tables = ("messages", "sessions", "events", "authorisations", "signal_carry", "signal_closed")
    return [[tuple(row) for row in db.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables]


def _host(text: str, *sources: Carried) -> ToolResult:
    return ToolResult("public", text, sources, "host")


def _sandbox(text: str, *sources: Carried) -> ToolResult:
    return ToolResult("private", text, sources, "sandbox")


def _forbid_signal_open(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_open(_root: Path) -> sqlite3.Connection:
        pytest.fail("closed session must not read Signal")

    monkeypatch.setattr(signal_carry, "open_signal_ro", fail_open)


def _run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    return run_dir


def _item(
    source_id: int = 1, *, used_excerpt: bool = False, ai_epoch: int = 1, excerpt_epoch: int = 1
) -> dict[str, Any]:
    keys = ("source_id", "source_kind", "source_url", "used_excerpt", "ai_epoch", "excerpt_epoch")
    return dict(zip(keys, (source_id, "news", URL, used_excerpt, ai_epoch, excerpt_epoch)))


def _write_manifest(run_dir: Path, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    digest = _sha(raw)
    (run_dir / f"delivery-{digest}.json").write_bytes(raw)
    return digest


def _sealed(items: list[dict[str, Any]], *, store_id: str | None = STORE_ID) -> dict[str, Any]:
    return {
        "signal_authority_schema": "signal_authority/1",
        "signal_authority": {
            "schema": "signal_authority/1",
            "signal_store_id": store_id if items else None,
            "items": items,
        },
    }


def test_session_locks_is_reexported() -> None:
    assert SessionLocks is session_locks.SessionLocks


def test_first_send_check_is_the_last_statement_before_the_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, _ = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    with cs.write() as db:
        s = chat.new_session(db, 1, LUNA, context_bytes=0, now=NOW)
        _, answer = chat.add_turn(db, s, text="Q", pins=(), raise_private=False, now=NOW)
        signal_carry.carry(db, Holder("session", s.id), (source,), now=NOW)
    order: list[str] = []
    real_copy, real_before_send = signal_carry.copy, signal_carry.before_send

    def spy_copy(db: sqlite3.Connection, src: Holder, dst: Holder, *, now: datetime) -> int:
        order.append("copy")
        return real_copy(db, src, dst, now=now)

    def spy_before_send(root: Path, sources: tuple[Carried, ...]) -> None:
        order.append("before_send")
        real_before_send(root, sources)

    monkeypatch.setattr(signal_carry, "copy", spy_copy)
    monkeypatch.setattr(signal_carry, "before_send", spy_before_send)
    with cs.write() as db:
        check_first_send(db, sig_dir, s.id, answer.id, now=NOW)
        assert order == ["copy", "before_send"]
        assert signal_carry.carried(db, (Holder("message", answer.id),)) == (source,)
        chat.set_state(db, answer.id, "stopped", now=NOW)
    _revoke_in(sig_dir, source)
    with cs.write() as db:
        _, a2 = chat.add_turn(
            db, chat.session(db, s.id), text="Q2", pins=(), raise_private=False, now=LATER
        )
        with pytest.raises(NoLongerPermitted) as refused:
            with chat._savepoint(db):
                check_first_send(db, sig_dir, s.id, a2.id, now=LATER)
        assert refused.value.confirmed is True
        assert signal_carry.carried(db, (Holder("message", a2.id),)) == ()
        signal_carry.close(db, s.id, a2.id, now=LATER)
    _forbid_signal_open(monkeypatch)
    with cs.write() as db:
        with pytest.raises(NoLongerPermitted) as closed_refused:
            check_first_send(db, sig_dir, s.id, a2.id, now=LATER)
        assert closed_refused.value.confirmed is True


def test_record_is_committed_before_release_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    with cs.write() as db:
        sid, mid, hold = _started(db)
    seen: list[tuple[Any, ...]] = []
    after: list[str] = []
    real_br, real_write = signal_carry.before_release, cs.write

    def tracked_write() -> Any:
        after.append("write")
        return real_write()

    def spy_br(root: Path, sources: tuple[Carried, ...]) -> Release | Withhold:
        with cs.read() as ro:
            seen.append((
                signal_carry.carried(ro, (Holder("session", sid),)),
                signal_carry.carried(ro, (Holder("message", mid),)),
                chat.session(ro, sid).context_bytes,
                chat.transcript(ro, sid)[-1].host_requests,
            ))
        res = real_br(root, sources)
        monkeypatch.setattr(cs, "write", tracked_write)
        return res

    monkeypatch.setattr(signal_carry, "before_release", spy_br)
    with caplog.at_level(logging.INFO):
        out = release_result(deps, sid, mid, _host("Example R", source), hold)
    assert out == ReleaseOutcome("Example R", 2) and after == [] and caplog.records == []
    assert seen == [((source,), (source,), 10 + len(b"Example R"), 2)]


def test_release_checks_last_before_the_handoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    _revoke_in(sig_dir, source)
    with cs.write() as db:
        sid, mid, hold = _started(db)
    assert release_result(deps, sid, mid, _host("R", source), hold) == WithheldOutcome(CAUSE, True)
    with cs.read() as db:
        assert signal_carry.closed(db, sid) is True and can_resume(db, sid) is False


def test_a_permitted_release_then_a_revocation_withholds_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    with cs.write() as db:
        sid, mid, hold = _started(db)
    assert release_result(deps, sid, mid, _host("1", source), hold) == ReleaseOutcome("1", 2)
    _revoke_in(sig_dir, source)
    assert release_result(deps, sid, mid, _host("2"), hold) == WithheldOutcome(CAUSE, True)
    _forbid_signal_open(monkeypatch)
    assert release_result(deps, sid, mid, _host("3"), hold) == WithheldOutcome(CAUSE, True)


def test_the_caps_last_step_result_passes_the_same_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    with cs.write() as db:
        s1, m1, h1 = _started(db)
        s2, m2, h2 = _started(db)
        for sid_i, mid_i in ((s1, m1), (s2, m2)):
            signal_carry.carry(db, Holder("session", sid_i), (source,), now=NOW)
            db.execute("UPDATE messages SET host_requests = 7 WHERE id = ?", (mid_i,))
    last_step = _host("Last step: answer now.")
    assert release_result(deps, s1, m1, last_step, h1) == ReleaseOutcome(last_step.text, 8)
    assert release_result(deps, s1, m1, last_step, h1) == labels.Held("cap")
    _revoke_in(sig_dir, source)
    assert release_result(deps, s2, m2, last_step, h2) == WithheldOutcome(CAUSE, True)
    with cs.read() as db:
        assert signal_carry.closed(db, s2) is True


def test_a_later_message_inherits_the_sessions_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source_a, source_b = _admit_in(sig_dir, URL), _admit_in(sig_dir, OTHER_URL)
    with cs.write() as db:
        s1, m1, h1 = _started(db)
    assert release_result(deps, s1, m1, _host("One", source_a), h1) == ReleaseOutcome("One", 2)
    with cs.write() as db:
        chat.set_state(db, m1, "complete", now=LATER)
        _, m2, h2 = _started(db, session=chat.session(db, s1))
        check_first_send(db, sig_dir, s1, m2, now=LATER)
        assert signal_carry.carried(db, (Holder("message", m2),)) == (source_a,)
    assert release_result(deps, s1, m2, _host("Two", source_b), h2) == ReleaseOutcome("Two", 2)
    with cs.read() as db:
        assert signal_carry.carried(db, (Holder("message", m2),)) == (source_a, source_b)
    _revoke_in(sig_dir, source_a)
    assert release_result(deps, s1, m2, _host("Three"), h2) == WithheldOutcome(CAUSE, True)


def test_a_run_with_signal_authority_is_withheld(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    digest = _write_manifest(run_dir, _sealed([_item()]))
    with pytest.raises(RunWithheld) as exc:
        run_sources(run_dir, digest)
    assert exc.value.code == WITHHELD == "signal_run_withheld" and str(exc.value) == WITHHELD


def test_a_run_read_names_its_published_delivery(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    empty_sha = _write_manifest(run_dir, _sealed([]))
    _write_manifest(run_dir, _sealed([_item()]))
    assert run_sources(run_dir, empty_sha) == ()
    (run_dir / f"delivery-{empty_sha}.json").write_text('{"tampered": true}', encoding="utf-8")
    with pytest.raises(RunWithheld):
        run_sources(run_dir, empty_sha)


def test_an_unsealed_delivery_is_withheld(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    digest = _write_manifest(run_dir, {"files": {}})
    assert cpos_history.run_signal_authority(run_dir, digest) == AdmittedSignalSet()
    with pytest.raises(RunWithheld) as exc:
        run_sources(run_dir, digest)
    assert exc.value.code == WITHHELD


def test_a_sealed_empty_authority_is_admitted(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    assert run_sources(run_dir, _write_manifest(run_dir, _sealed([]))) == ()


def test_after_the_witness_a_run_read_carries_its_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)
    item = _item(7, used_excerpt=True, ai_epoch=2, excerpt_epoch=3)
    digest = _write_manifest(run_dir, _sealed([item]))
    monkeypatch.setattr(signal_carry, "SG3_WITNESSED", True)
    assert run_sources(run_dir, digest) == (Carried(7, "news", URL, True, 2, 3, STORE_ID),)
    with pytest.raises(RunWithheld):
        run_sources(run_dir, _write_manifest(run_dir, _sealed([item], store_id="bad")))


def test_a_refused_chat_stays_closed_when_the_source_is_permitted_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    with cs.write() as db:
        sid, mid, hold = _started(db)
        assert can_resume(db, sid) is True
    assert release_result(deps, sid, mid, _host("Ok", source), hold) == ReleaseOutcome("Ok", 2)
    with cs.read() as db:
        assert can_resume(db, sid) is False
    _revoke_in(sig_dir, source)
    assert release_result(deps, sid, mid, _host("No"), hold) == WithheldOutcome(CAUSE, True)
    with closing(sig_store.open_db(sig_dir)) as signal_db:
        live = sig_store.set_source_policy(signal_db, source.source_id, ai_permitted=True)
        assert live["ai_epoch"] == source.ai_epoch + 1
    monkeypatch.setattr(signal_carry, "SG3_WITNESSED", True)
    _forbid_signal_open(monkeypatch)
    assert release_result(deps, sid, mid, _host("Retry"), hold) == WithheldOutcome(CAUSE, True)
    with cs.read() as db:
        assert can_resume(db, sid) is False


def test_a_read_failure_closes_the_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    with cs.write() as db:
        s1, m1, h1 = _started(db)
        s2, m2, h2 = _started(db)
    (sig_dir / "signal" / "signal.db").write_bytes(b"corrupt")
    assert release_result(deps, s1, m1, _host("Fail", source), h1) == WithheldOutcome(CAUSE, False)
    with cs.read() as db:
        assert signal_carry.closed(db, s1) is True and can_resume(db, s1) is False
    secret = f"{sig_dir}/secret-token"

    def boom(_root: Path, _sources: tuple[Carried, ...]) -> Release:
        raise RuntimeError(secret)

    monkeypatch.setattr(signal_carry, "before_release", boom)
    with caplog.at_level(logging.ERROR):
        assert release_result(deps, s2, m2, _host("Boom", source), h2) == WithheldOutcome(
            CAUSE, False
        )
    assert any(r.levelno == logging.ERROR and "RuntimeError" in r.message for r in caplog.records)
    assert secret not in caplog.text
    with cs.read() as db:
        assert signal_carry.closed(db, s2) is True and can_resume(db, s2) is False


def test_replaced_file_does_not_carry_sources_or_sandbox_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    kept, new_source = _admit_in(sig_dir, URL), _admit_in(sig_dir, OTHER_URL)
    with cs.write() as db:
        sid, mid, hold = _started(db)
        signal_carry.carry(db, Holder("session", sid), (kept,), now=NOW)
        file_id = db.execute(
            "INSERT INTO files (session_id, name, sha256, size, mark, state)"
            " VALUES (?, 'f', 'h', 1, 'public', 'replaced') RETURNING id",
            (sid,),
        ).fetchone()[0]
    cited = _sandbox("Secret", new_source)
    object.__setattr__(cited, "cites", (Cite("P", None, None, file_id),))
    assert release_result(deps, sid, mid, cited, hold) == ReleaseOutcome(labels.FILE_REPLACED, 2)
    with cs.read() as db:
        assert chat.session(db, sid).label == "public"
        assert signal_carry.carried(db, (Holder("session", sid),)) == (kept,)
        assert signal_carry.carried(db, (Holder("message", mid),)) == (kept,)
        assert chat.transcript(db, sid)[-1].cites == ()
        assert [e for e in chat.events_after(db, sid, 0).events if e.kind == "notice"] == []
    _revoke_in(sig_dir, kept)
    assert release_result(deps, sid, mid, cited, hold) == WithheldOutcome(CAUSE, True)


def test_private_tool_result_on_public_session_is_held_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sig_dir, deps = _setup_iq(tmp_path, monkeypatch)
    source = _admit_in(sig_dir)
    with cs.write() as db:
        s1, m1, h1 = _started(db)
        s2, m2, h2 = _started(db, model=OPUS, context=1_045_900)
        before = _rows(db)
    monkeypatch.setattr(
        signal_carry, "before_release", lambda *_a: pytest.fail("must not call before_release")
    )
    pub_long = ToolResult("public", "12345", (source,), "sandbox")
    assert release_result(deps, s1, m1, _sandbox("Secret", source), h1) == labels.Held(
        labels.LABEL_CAUSE
    )
    assert release_result(deps, s2, m2, pub_long, h2) == labels.Held(TOO_LONG)
    with cs.read() as db:
        assert _rows(db) == before


def test_sandbox_origin_emits_single_not_checked_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, _, deps = _setup_iq(tmp_path, monkeypatch)
    with cs.write() as db:
        sid, mid, hold = _started(db, private=True)
    assert release_result(deps, sid, mid, _sandbox("Draft"), hold) == ReleaseOutcome("Draft", 2)
    with cs.read() as db:
        notices = [e for e in chat.events_after(db, sid, 0).events if e.kind == "notice"]
        assert [(n.message_id, n.kind, n.body) for n in notices] == [
            (None, "notice", "This chat is now private."),
            (mid, "notice", "sandbox:not_checked"),
        ]
        at_sql = "SELECT at FROM events WHERE session_id = ? AND body = 'sandbox:not_checked'"
        assert db.execute(at_sql, (sid,)).fetchone()[0] == utc_text(LATER)


def test_legacy_signal_origins_are_withheld(tmp_path: Path) -> None:
    run_dir, fp = _run(tmp_path), "a" * 64
    attempt_dir = run_dir / "requests" / "CP-0" / fp
    attempt_dir.mkdir(parents=True)
    req_bytes, resp_bytes = b'{"prompt": "p"}', b"# Handoff"
    rev_bytes = json.dumps({"issues": [], "response_sha256": _sha(resp_bytes)}).encode("utf-8")
    (attempt_dir / "1.request.json").write_bytes(req_bytes)
    (attempt_dir / "1.response.md").write_bytes(resp_bytes)
    (attempt_dir / "1.review.json").write_bytes(rev_bytes)
    payload = _sealed([])
    resp_rel = f"requests/CP-0/{fp}/1.response.md"
    payload["handoffs"] = {"CP-0": {"path": resp_rel, "sha256": _sha(resp_bytes)}}
    legacy_keys = ("run_id", "fingerprint", "request_sha256", "response_sha256", "review_sha256")
    legacy_vals = ("run-old", fp, _sha(req_bytes), _sha(resp_bytes), _sha(rev_bytes))
    payload["legacy_signal_origins"] = {"CP-0": dict(zip(legacy_keys, legacy_vals))}
    digest = _write_manifest(run_dir, payload)
    assert cpos_history.run_signal_authority(run_dir, digest).items == ()
    with pytest.raises(RunWithheld) as exc:
        run_sources(run_dir, digest)
    assert exc.value.code == WITHHELD


def test_invalid_manifest_sha256_and_symlink_folder_rejected_before_path_construction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir, link_dir = _run(tmp_path), tmp_path / "link"
    link_dir.symlink_to(run_dir)

    def fail_read(*_a: object, **_kw: object) -> Any:
        pytest.fail("must not read")

    monkeypatch.setattr(cpos_history, "run_signal_authority", fail_read)
    monkeypatch.setattr(cpos_history, "read_pinned", fail_read)
    for bad in ("", "a" * 63, "A" * 64, "a" * 64 + "\n", "../" + "a" * 61, None, 123):
        bad_arg: Any = bad
        with pytest.raises(RunWithheld):
            run_sources(run_dir, bad_arg)
    with pytest.raises(RunWithheld):
        run_sources(link_dir, "a" * 64)
    with pytest.raises(RunWithheld):
        run_sources(tmp_path / "missing", "a" * 64)
