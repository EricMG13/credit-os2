"""Acceptance tests for the signed-in scripted IQ chat proof server (Task 38)."""

from __future__ import annotations

import ast
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts import sessions, store
from deploy_workflow.iq import holds
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq.runtime import ClientRequest
from deploy_workflow.model.copilot_adapter import ClientOptions
from deploy_workflow.rv_book import RvValue
from proof import iq_scripted_runtime as scripted
from react_frontend import market

ROOT = Path(__file__).resolve().parents[1]
IQ = "/connected/iq"


def _make_web(tmp_path: Path) -> Path:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True, exist_ok=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    return web


def _request(
    port: int, method: str, path: str, token: str, body: Any = None
) -> tuple[int, dict[str, Any], str]:
    raw_in = None if body is None else json.dumps(body).encode("utf-8")
    host = f"127.0.0.1:{port}"
    with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as conn:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host)
        conn.putheader("Origin", f"http://{host}")
        payload = raw_in or b""
        if raw_in is not None or method not in ("GET", "HEAD"):
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(len(payload)))
        conn.putheader("Cookie", f"credit_os_session={token}")
        conn.endheaders(payload if payload else None)
        reply = conn.getresponse()
        text = reply.read().decode("utf-8")
        return reply.status, (json.loads(text) if text else {}), text


def _read_first_line(proc: subprocess.Popen[str]) -> str:
    lines: list[str] = []

    def pull() -> None:
        if proc.stdout is not None:
            lines.append(proc.stdout.readline())

    reader = threading.Thread(target=pull, daemon=True)
    reader.start()
    reader.join(timeout=20)
    if reader.is_alive() or not lines or not lines[0]:
        stderr = proc.stderr.read() if proc.stderr is not None else ""
        raise AssertionError(f"Proof server did not announce on stdout. stderr={stderr!r}")
    return lines[0].strip()


def _wait_message_state(port: int, sid: str, token: str, state: str) -> dict[str, Any]:
    for _ in range(250):
        status, payload, raw = _request(port, "GET", f"{IQ}/sessions/{sid}", token)
        assert status == 200, raw
        msgs = payload["messages"]
        if len(msgs) >= 2 and msgs[1]["state"] == state:
            return dict(msgs[1])
        time.sleep(0.02)
    raise AssertionError(f"Answer did not reach state {state!r} in time")


@contextmanager
def _run_proof_server(
    tmp_path: Path, journey: str
) -> Iterator[tuple[subprocess.Popen[str], dict[str, Any], int, Path]]:
    web = _make_web(tmp_path)
    accounts = tmp_path / f"accounts-{journey}"
    with tempfile.TemporaryDirectory(prefix="iqr-") as root_tmp:
        root = Path(root_tmp) / "r"
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(ROOT), str(ROOT / "src"))),
            "PYTHONUNBUFFERED": "1",
        }
        cmd = [
            sys.executable,
            "-m",
            "proof.iq_chat_serve",
            "--root",
            str(root),
            "--accounts-dir",
            str(accounts),
            "--port",
            "0",
            "--web",
            str(web),
            "--journey",
            journey,
        ]
        pipe = subprocess.PIPE
        proc = subprocess.Popen(
            cmd, cwd=ROOT, env=env, stdin=pipe, stdout=pipe, stderr=pipe, text=True
        )
        try:
            announcement = json.loads(_read_first_line(proc))
            port = int(announcement["endpoint"].rstrip("/").rsplit(":", 1)[1])
            yield proc, announcement, port, root
        finally:
            if proc.stdin is not None and not proc.stdin.closed:
                proc.stdin.close()
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def _argv(root: Path, accounts: Path, journey: str = "1a-1") -> list[str]:
    base = ["--root", str(root), "--accounts-dir", str(accounts), "--port", "0"]
    return [*base, "--journey", journey]


def test_it_refuses_a_non_empty_root(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from proof import iq_chat_serve

    root = tmp_path / "non-empty-root"
    root.mkdir()
    stray = root / "stray.txt"
    stray.write_text("keep", encoding="utf-8")
    accounts = tmp_path / "accounts"

    with pytest.raises(SystemExit) as exc:
        iq_chat_serve.main(_argv(root, accounts), stdin=io.StringIO(""))

    assert exc.value.code != 0
    assert "empty" in capsys.readouterr().err.lower()
    assert stray.read_text(encoding="utf-8") == "keep"
    assert not accounts.exists()


def test_it_refuses_overlapping_folders_without_creating_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from proof import iq_chat_serve

    root = tmp_path / "root"
    accounts = root / "accounts"
    with pytest.raises(SystemExit) as exc:
        iq_chat_serve.main(_argv(root, accounts), stdin=io.StringIO(""))

    assert exc.value.code != 0
    assert "separate" in capsys.readouterr().err.lower()
    assert not root.exists() and not accounts.exists()


def test_it_binds_loopback_and_passes_an_empty_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from proof import iq_chat_serve

    recorded: dict[str, Any] = {}
    root, accounts = tmp_path / "root", tmp_path / "accounts"

    class _FakeServer:
        server_address = ("127.0.0.1", 43210)

        def serve_forever(self) -> None:
            return None

        def shutdown(self) -> None:
            return None

    @contextmanager
    def _record_make_server(*args: Any, **kwargs: Any) -> Iterator[_FakeServer]:
        assert "COPILOT_GITHUB_TOKEN" not in os.environ
        assert "OPENAI_API_KEY" not in os.environ
        assert holds.worst_case_call("copilot-luna-xhigh") == Decimal("1.00")
        assert iq_runtime.check_live("copilot-luna-xhigh", {}, accounts) == ClientOptions(
            "scripted", "scripted", str(accounts), {}
        )
        recorded["args"], recorded["kwargs"] = args, kwargs
        recorded["errors"] = iq_runtime.REPORTED_ERRORS
        yield _FakeServer()

    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "should-be-cleared")
    monkeypatch.setenv("OPENAI_API_KEY", "should-be-cleared")
    monkeypatch.setattr(iq_chat_serve, "make_server", _record_make_server)
    original_call = holds.worst_case_call
    original_check_live = iq_runtime.check_live
    original_errors = iq_runtime.REPORTED_ERRORS

    iq_chat_serve.main(_argv(root, accounts), stdin=io.StringIO(""))

    assert holds.worst_case_call is original_call
    assert iq_runtime.check_live is original_check_live
    assert iq_runtime.REPORTED_ERRORS is original_errors
    assert "COPILOT_GITHUB_TOKEN" not in os.environ and "OPENAI_API_KEY" not in os.environ
    kwargs = recorded["kwargs"]
    assert kwargs["environ"] == {} and kwargs["sign_in"] is True and kwargs["port"] == 0
    assert kwargs["accounts_dir"] == accounts.resolve()

    factory = kwargs["iq_client_factory"]
    client = factory(ClientRequest(1, "copilot-luna-xhigh", accounts / "iq-sdk" / "1", {}))
    assert isinstance(client, scripted.ScriptedClient)

    announcement = json.loads(capsys.readouterr().out.strip())
    assert announcement["endpoint"] == "http://127.0.0.1:43210/"
    assert announcement["testPrice"] == "1.00" and announcement["journey"] == "1a-1"
    tokens = announcement["tokens"]
    assert set(tokens) == {"admin", "admin2", "a"}
    with closing(store.open_db(accounts, create=False)) as db:
        for role, expected in (("admin", "admin"), ("admin2", "admin"), ("a", "analyst")):
            assert sessions.TOKEN.fullmatch(tokens[role])
            acct = sessions.session_account(db, tokens[role], now=datetime.now(UTC))
            assert acct is not None and acct.profile_type == expected
    cfg = iq_chat_serve._ServeConfig(root, accounts, None, 0, "2-7", tokens)
    iq_chat_serve._serve(cfg, io.StringIO(""))
    assert recorded["errors"] == frozenset({"scripted_error"})
    assert iq_runtime.REPORTED_ERRORS is original_errors


def test_each_journey_has_its_own_spending_state(tmp_path: Path) -> None:
    with _run_proof_server(tmp_path / "j2", "1a-2") as (_, ann2, port2, _):
        assert ann2["journey"] == "1a-2" and ann2["testPrice"] == "1.00"
        token2 = ann2["tokens"]["admin"]
        st2, budget2, raw2 = _request(port2, "GET", f"{IQ}/budget", token2)
        assert st2 == 200, raw2
        assert budget2 == {
            "percent": 90,
            "state": "Stopped",
            "cause": "monthly budget",
            "since": None,
            "remedy": "raise",
        }
        st_s, created, raw_s = _request(port2, "POST", f"{IQ}/sessions", token2, {})
        assert st_s == 201, raw_s
        msg_ep = f"{IQ}/sessions/{created['id']}/messages"
        st_m, refused, raw_m = _request(
            port2, "POST", msg_ep, token2, {"rev": 1, "text": "What is a covenant?"}
        )
        assert st_m == 402 and refused["error"] == "stopped", raw_m
        assert refused["cause"] == "monthly budget"

    with _run_proof_server(tmp_path / "j1", "1a-1") as (_, ann1, port1, _):
        assert ann1["journey"] == "1a-1" and ann1["testPrice"] == "1.00"
        st1, budget1, raw1 = _request(port1, "GET", f"{IQ}/budget", ann1["tokens"]["admin"])
        assert st1 == 200, raw1
        assert budget1 == {
            "percent": 0,
            "state": "OK",
            "cause": None,
            "since": None,
            "remedy": None,
        }


def test_a_barrier_is_released_from_standard_input(tmp_path: Path) -> None:
    with _run_proof_server(tmp_path / "slow", "1a-10") as (proc, ann, port, _):
        token = ann["tokens"]["admin"]
        st_s, created, raw_s = _request(port, "POST", f"{IQ}/sessions", token, {})
        assert st_s == 201, raw_s
        sid = created["id"]
        st_m, _, raw_m = _request(
            port, "POST", f"{IQ}/sessions/{sid}/messages", token, {"rev": 1, "text": "slow"}
        )
        assert st_m == 202, raw_m

        streaming = _wait_message_state(port, sid, token, "streaming")
        assert streaming["state"] == "streaming"

        assert proc.stdin is not None
        proc.stdin.write("release slow\n")
        proc.stdin.flush()

        finished = _wait_message_state(port, sid, token, "complete")
        assert finished["body"] == "Partial answer."


def test_slice_1a_extended_journeys_seed_expected_state(tmp_path: Path) -> None:
    with _run_proof_server(tmp_path / "j16", "1a-16") as (_, ann16, port16, _):
        st, stops, raw = _request(port16, "GET", f"{IQ}/admin/stops", ann16["tokens"]["admin2"])
        assert st == 200 and len(stops["unknown"]) == 1, raw
        assert stops["unknown"][0]["seenPercent"] == "6.25"

    with _run_proof_server(tmp_path / "jce", "continue-empty") as (_, ann_ce, port_ce, _):
        tok = ann_ce["tokens"]["admin"]
        st, listed, raw = _request(port_ce, "GET", f"{IQ}/sessions", tok)
        assert st == 200 and len(listed["sessions"]) == 1, raw
        sid = listed["sessions"][0]["id"]
        assert listed["sessions"][0]["state"] == "archived"
        c_st, c_body, c_raw = _request(
            port_ce, "POST", f"{IQ}/sessions/{sid}/continue", tok, {"rev": 1}
        )
        assert c_st == 201 and "id" in c_body, c_raw

    with _run_proof_server(tmp_path / "jat", "attach") as (_, ann_at, port_at, _):
        tok, tok2 = ann_at["tokens"]["admin"], ann_at["tokens"]["admin2"]
        st, listed, raw = _request(port_at, "GET", f"{IQ}/sessions", tok)
        assert st == 200 and len(listed["sessions"]) == 1, raw
        sid = listed["sessions"][0]["id"]
        assert listed["sessions"][0]["label"] == "public"
        r_st, r_body, r_raw = _request(port_at, "GET", f"{IQ}/sessions/{sid}", tok2)
        assert r_st == 403 and r_body["error"] == "read_not_logged", r_raw


def test_summarize_scripts_start_turn_before_tool_call() -> None:
    from proof import iq_chat_serve

    selector = iq_chat_serve._script_selector()
    for prompt in ("Summarize Example P", "Summarize Example Q"):
        steps = selector(prompt).steps
        turn_idx = next(i for i, s in enumerate(steps) if isinstance(s, scripted.TurnStart))
        call_idx = next(i for i, s in enumerate(steps) if isinstance(s, scripted.Call))
        assert turn_idx < call_idx


def test_2_7_script_selector_covers_issuer_figure_and_failure() -> None:
    from proof import iq_chat_serve

    selector = iq_chat_serve._script_selector()
    ts_steps = selector("/tear-sheet id:xp").steps
    deltas = "".join(s.text for s in ts_steps if isinstance(s, scripted.Delta))
    assert "$1,250m term loan" in deltas
    fail_steps = selector("/liquidity id:xp").steps
    assert any(isinstance(s, scripted.Fail) for s in fail_steps)
    sib_steps = selector("/liquidity id:xq").steps
    assert any(isinstance(s, scripted.Delta) for s in sib_steps)


def _assert_persisted_market_rows(root: Path) -> None:
    with closing(market.Desk(root)) as desk:
        book = desk.snapshot().book
    assert book is not None
    rows = book.tab("Loans").rows
    # Frozen IQ 2-7 market oracle, transcribed from the original worksheet.
    assert [row.values for row in rows] == [
        {
            "Company": RvValue("Example P"),
            "Borrower Name": RvValue("Example P"),
            "Industry": RvValue("Software"),
            "Sector": RvValue("Technology"),
            "Bloomberg": RvValue("SYNBBG0001"),
            "FIGI": RvValue("SYNFIGI00001"),
            "Ranking": RvValue("1L Sr. Secd"),
            "Rating": RvValue("B2 / B"),
            "Maturity": RvValue(date(2030, 6, 15)),
            "Bid": RvValue(Decimal("99.25")),
            "Currency": RvValue("USD"),
        },
        {
            "Company": RvValue("Example Q"),
            "Borrower Name": RvValue("Example Q"),
            "Industry": RvValue("Telecoms"),
            "Sector": RvValue("Communications"),
            "Bloomberg": RvValue("SYNBBG0002"),
            "FIGI": RvValue("SYNFIGI00002"),
            "Ranking": RvValue("1L Sr. Secd"),
            "Rating": RvValue("B1 / B+"),
            "Maturity": RvValue(date(2031, 6, 15)),
            "Bid": RvValue(Decimal("98.50")),
            "Currency": RvValue("USD"),
        },
    ]
    assert [str(row.values["Bid"].value) for row in rows] == ["99.25", "98.50"]
    assert not any(root.rglob("*.xlsx"))


def test_2_7_journey_seeds_topics_drift_and_private_warning(tmp_path: Path) -> None:
    with _run_proof_server(tmp_path / "j27", "2-7") as (_, ann, port, root):
        assert ann["journey"] == "2-7" and ann["endpoint"].startswith("http://127.0.0.1:")
        _assert_persisted_market_rows(root)
        tok = ann["tokens"]["admin"]
        st_a, alias_tp, raw_a = _request(port, "GET", f"{IQ}/topics?q=ExP%20Holdings", tok)
        assert st_a == 200, raw_a
        assert [x["key"] for x in alias_tp["issuers"]] == ["id:xp"]
        assert "ExP Holdings" in alias_tp["issuers"][0]["aliases"]

        st_t, topics, raw_t = _request(port, "GET", f"{IQ}/topics", tok)
        assert st_t == 200, raw_t
        nr = next(x for x in topics["issuers"] if x["name"] == "Example Z")
        assert (nr["hasRun"], nr["badge"], nr["key"]) == (False, "No run", "name:Example Z")
        assert len(topics["watchlists"]) == 1 and topics["watchlists"][0]["name"] == "Core Credit"
        assert topics["sectors"]["status"] == "ready" and len(topics["sectors"]["items"]) >= 1
        ind = topics["industries"]
        assert ind["status"] == "ready" and len(ind["items"]) >= 1
        assert [(t["key"], t["name"]) for t in topics["sectors"]["items"]] == [
            ("sector:Communications", "Communications"),
            ("sector:Technology", "Technology"),
        ]
        assert [(t["key"], t["name"]) for t in ind["items"]] == [
            ("industry:Software", "Software"),
            ("industry:Telecoms", "Telecoms"),
        ]
        assert topics["markets"] == {
            "available": False,
            "reason": "market_topics_disabled",
            "items": [],
        }

        st_l, listed, raw_l = _request(port, "GET", f"{IQ}/sessions", tok)
        assert st_l == 200, raw_l
        chain_sid = next(s["id"] for s in listed["sessions"] if s["state"] == "open")
        st_c, ch_body, raw_c = _request(port, "GET", f"{IQ}/sessions/{chain_sid}/chains", tok)
        assert st_c == 200 and len(ch_body["chains"]) == 1, raw_c
        ch = ch_body["chains"][0]
        assert ch["thesisDrift"]["stale"] is True
        assert ch["thesisDrift"]["label"] == "written against version 1"
        cont_ep = f"{IQ}/sessions/{chain_sid}/chains/{ch['id']}/continue"
        st_vf, vf_body, raw_vf = _request(port, "POST", cont_ep, tok, {"rev": ch["rev"]})
        assert st_vf == 409 and vf_body["error"] == "view_first_required", raw_vf
        assert set(vf_body["missingPoints"]) == {
            "direction",
            "call",
            "order_of_names",
            "what_would_change",
        }

        st_s, created, raw_s = _request(port, "POST", f"{IQ}/sessions", tok, {})
        assert st_s == 201, raw_s
        msg_ep = f"{IQ}/sessions/{created['id']}/messages"
        st_w, warn, raw_w = _request(port, "POST", msg_ep, tok, {"rev": 1, "text": "Check 42.75"})
        assert st_w == 409 and warn["error"] == "private_figure_warning", raw_w
        assert warn["matchedCount"] == 1 and "42.75" not in raw_w and "secret" not in raw_w


def test_continue_journey_seeds_state(tmp_path: Path) -> None:
    from deploy_workflow.iq import chat
    from deploy_workflow.iq.chat_store import ChatStore
    from proof import iq_chat_serve

    catalogue = iq_chat_serve._catalogue_for("continue", 500)
    luna = next(row for row in catalogue if row["id"] == "gpt-6-luna")
    assert luna["capabilities"]["limits"]["max_prompt_tokens"] < 1_050_000

    with _run_proof_server(tmp_path / "jcont", "continue") as (_, ann, port, _):
        tok = ann["tokens"]["admin"]
        st_b, budget, raw_b = _request(port, "GET", f"{IQ}/budget", tok)
        assert st_b == 200 and budget["state"] == "OK" and budget["percent"] == 0, raw_b
        st_s, created, raw_s = _request(port, "POST", f"{IQ}/sessions", tok, {})
        assert st_s == 201, raw_s
        sid = created["id"]
        msg_ep = f"{IQ}/sessions/{sid}/messages"
        st_m, _, raw_m = _request(port, "POST", msg_ep, tok, {"rev": 1, "text": "First"})
        assert st_m == 202, raw_m
        finished = _wait_message_state(port, sid, tok, "complete")
        assert finished["body"] == "First answer."
        with ChatStore(tmp_path / "jcont" / "accounts-continue").read() as db:
            assert chat.session(db, sid).sdk_session_id
        st_p, sess_body, raw_p = _request(port, "GET", f"{IQ}/sessions/{sid}", tok)
        assert st_p == 200, raw_p
        big_req = {"rev": sess_body["rev"], "text": "x" * 600}
        st_big, big_body, big_raw = _request(port, "POST", msg_ep, tok, big_req)
        assert st_big == 413 and big_body["error"] == "will_not_fit", big_raw


def test_it_is_imported_by_nothing_in_the_app() -> None:
    offenders: list[str] = []
    for folder in ("src", "react_frontend"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                direct = isinstance(node, ast.Import) and any(
                    a.name == "iq_chat_serve" or a.name.startswith("proof.iq_chat_serve")
                    for a in node.names
                )
                relative = isinstance(node, ast.ImportFrom) and (
                    (node.module or "") in ("proof.iq_chat_serve", "iq_chat_serve")
                    or (
                        node.module == "proof"
                        and any(a.name == "iq_chat_serve" for a in node.names)
                    )
                )
                if direct or relative:
                    offenders.append(path.relative_to(ROOT).as_posix())
            if "iq_chat_serve" in source:
                offenders.append(path.relative_to(ROOT).as_posix())
    assert offenders == []
