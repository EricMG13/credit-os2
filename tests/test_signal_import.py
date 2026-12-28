"""Offline RSS/Atom XML feed import tests (CLI, ingest, and HTTP)."""

from __future__ import annotations

import io
import os
import socket
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from signal_app import Live

from deploy_workflow.signal import cli, fetch, ingest, issuers, store

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
RSS_XML = (
    b'<rss version="2.0"><channel><title>W</title><image><url>https://a.example/l.png</url></image>'
    b"<item><title>Issuer Alpha raises guidance</title><link>https://a.example/1</link>"
    b"<pubDate>Sat, 28 Nov 2026 10:00:00 GMT</pubDate></item>"
    b"<item><title>Second item</title><link>https://a.example/2</link></item></channel></rss>"
)
ATOM_XML = (
    b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>8-K - Current report</title>'
    b'<category term="8-K"/><link rel="alternate" href="https://www.sec.gov/Archives/edgar/data/1/a.htm"/>'
    b"<updated>2026-11-28T11:00:00Z</updated><summary>Filed</summary></entry></feed>"
)
DTD_XML = b'<!DOCTYPE rss [<!ENTITY x "y">]><rss version="2.0"><channel/></rss>'


def _seed(
    root: Path, kind: str = "news", state: str = "approved", url: str = "https://a.example/r"
) -> int:
    with closing(store.open_db(root)) as db:
        if kind == "filing":
            issuers.add_issuer(db, issuers.Form("Acme Corp", cik="0001234567"), "owner")
            sid = int(db.execute("SELECT id FROM sources WHERE kind='filing'").fetchone()[0])
        elif kind == "market":
            with store._write_transaction(db):
                sid = store.insert_source(db, "Market", "market", "https://m.example/r", "owner")
        else:
            sid = store.propose_source(db, f"Wire-{state}", kind, url, "owner")
        if state != "proposed":
            store.set_source_state(db, sid, state)
        return sid


def _cli(root: Path, *args: str) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        return cli.main(["--root", str(root), *args]), out.getvalue()


def test_cli_import_rss_atom_dedup_and_refusals(tmp_path: Path, monkeypatch: Any) -> None:
    def no_net(*_: Any, **__: Any) -> Any:
        raise AssertionError("no net")

    monkeypatch.setattr(socket, "getaddrinfo", no_net)
    monkeypatch.setattr(socket.socket, "connect", no_net)
    root, rss, atom, dtd = tmp_path / "r", tmp_path / "f.xml", tmp_path / "a.atom", tmp_path / "d"
    sid = _seed(root)
    rss.write_bytes(RSS_XML), atom.write_bytes(ATOM_XML), dtd.write_bytes(DTD_XML)
    code, out = _cli(root, "import", "--source", str(sid), str(rss))
    assert code == 0 and "Wire-approved: imported 2 new (0 folded)" in out
    assert "0 new (0 folded)" in _cli(root, "import", "--source", str(sid), str(rss))[1]
    assert _cli(root, "import", "--source", str(_seed(root, kind="filing")), str(atom))[0] == 0
    with closing(store.open_db(root)) as db:
        got = [r["title"] for r in db.execute("SELECT title FROM stories ORDER BY id")]
    assert got == ["Issuer Alpha raises guidance", "Second item", "Acme Corp: 8-K, current report"]
    (sym := tmp_path / "sym.xml").symlink_to(rss)
    (big := tmp_path / "big.xml").write_bytes(b"x" * (fetch.MAX_BYTES + 1))
    psid = _seed(root, state="proposed", url="https://p.example/r")
    msid = _seed(root, kind="market")
    for bad_id, bad_path in ((sid, sym), (sid, big), (sid, dtd), (psid, rss), (msid, rss)):
        assert _cli(root, "import", "--source", str(bad_id), str(bad_path))[0] == 2
    monkeypatch.setattr(os, "fdopen", lambda *_: (_ for _ in ()).throw(OSError("io")))
    rc, msg = _cli(root, "import", "--source", str(sid), str(rss))
    assert rc == 2 and "cannot read feed file" in msg and "cannot be used" not in msg


def test_ingest_import(tmp_path: Path, monkeypatch: Any) -> None:
    with closing(store.open_db(tmp_path / "r")) as db:
        with store._write_transaction(db):
            sid = store.insert_source(db, "Unlinked", "filing", "https://www.sec.gov/f", "owner")
        store.set_source_state(db, sid, "approved")
        with pytest.raises(store.StoreError, match="linked to an issuer"):
            ingest.import_feed_bytes(db, sid, ATOM_XML, NOW)
        s1 = store.propose_source(db, "One", "news", "https://1.example/r", "owner")
        s2 = store.propose_source(db, "Two", "news", "https://2.example/r", "owner")
        store.set_source_state(db, s1, "approved"), store.set_source_state(db, s2, "approved")
        seen, orig_match = [], ingest.match_story

        def fail_second(conn: Any, story_id: int) -> list[int]:
            seen.append(story_id)
            if len(seen) == 2:
                raise RuntimeError("boom")
            return orig_match(conn, story_id)

        monkeypatch.setattr(ingest, "match_story", fail_second)
        with pytest.raises(RuntimeError, match="boom"):
            ingest.import_feed_bytes(db, s1, RSS_XML, NOW)
        for tbl in ("stories", "source_logos", "source_checks"):
            assert db.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0] == 0
        monkeypatch.undo()
        assert ingest.import_feed_bytes(db, s1, RSS_XML, NOW).new == 2
        assert ingest.import_feed_bytes(db, s2, RSS_XML, NOW).folded == 2
        orig_parse = ingest.parse

        def pause_mid_parse(raw: bytes) -> Any:
            with closing(store.open_db(tmp_path / "r")) as c:
                store.set_source_state(c, s2, "paused")
            return orig_parse(raw)

        monkeypatch.setattr(ingest, "parse", pause_mid_parse)
        with pytest.raises(store.StoreError, match="approved"):
            ingest.import_feed_bytes(db, s2, RSS_XML, NOW)
        assert not db.execute("SELECT 1 FROM stories WHERE source_id=?", (s2,)).fetchone()


def test_http_import(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(fetch, "fetch", lambda *_: (_ for _ in ()).throw(AssertionError("no net")))
    root = tmp_path / "root"
    sid, psid = _seed(root), _seed(root, state="proposed", url="https://p.example/r")
    with Live(root, signed_in=True) as app:
        _, rt = app.create_account_session("Reader R", "reader")
        _, at = app.create_account_session("Analyst A", "analyst")
        rc, ac = f"credit_os_session={rt}", f"credit_os_session={at}"
        imp, over = f"/api/sources/{sid}/import", {"Content-Length": str(fetch.MAX_BYTES + 1)}
        raw_req = (
            f"POST /signal{imp} HTTP/1.1\r\nHost: 127.0.0.1:{app.port}\r\n"
            f"Origin: http://127.0.0.1:{app.port}\r\nCookie: {ac}\r\n\r\n"
        ).encode()
        with socket.create_connection(("127.0.0.1", app.port), timeout=5) as sock:
            sock.sendall(raw_req)
            assert b" 411 " in sock.recv(4096).split(b"\r\n")[0]
        for path, raw, hdrs, ck, code in (
            (imp, b"x", {}, None, 401),
            (imp, b"", over, rc, 403),
            (imp, b"", over, ac, 413),
            (imp, DTD_XML, {}, ac, 400),
            (f"/api/sources/{psid}/import", RSS_XML, {}, ac, 400),
            ("/api/sources/999/import", RSS_XML, {}, ac, 404),
        ):
            assert app.call("POST", path, raw=raw, headers=hdrs, cookie=ck)[0] == code
        exp = {"source_id": str(sid), "new": 2, "folded": 0, "total": 2}
        assert app.call("POST", imp, raw=RSS_XML, cookie=ac)[::2] == (200, exp)
        assert app.call("POST", imp, raw=RSS_XML, cookie=ac)[2]["new"] == 0
        st, _, feed = app.call("GET", "/api/feed?view=latest&q=guidance", cookie=ac)
        assert st == 200 and len(feed["cards"]) == 1
        st, _, snap = app.call("GET", "/api/snapshot", cookie=ac)
        stories = snap["scenes"][0]["snapshot"]["feed"]["stories"]
        assert st == 200 and any("guidance" in s["headline"] for s in stories)
