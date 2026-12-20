"""Tests for IQ Slice 2 private-figure warning and Spend hooks (Rows 7-1c, 7-5c)."""

from __future__ import annotations

import io
import json
import logging
import os
import zipfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.iq import chat, files, holds, private_warning, spend, store
from deploy_workflow.iq.chat_store import ChatStore
from tests.test_iq_tools import _docx_bytes

NOW, MODEL = datetime(2026, 12, 20, 12, tzinfo=UTC), holds.DEFAULT_MODEL
_PF = ("private_figure_warning",)
_SND: dict[str, Any] = {"pins": (), "private_pick": False, "accept_private": False}


class _Env:
    def __init__(self, root: Path) -> None:
        root.mkdir(mode=0o700, exist_ok=True)
        root.chmod(0o700)
        store.Store(root)
        self.cs, self.fd = ChatStore(root), root / "files"
        self.sp = spend.Spend(call=lambda _m: Decimal(1))
        self.fd.mkdir(mode=0o700, exist_ok=True)
        with self.cs.write() as db:
            for oid in (1, 2):
                self.sp.set_budget(db, oid, Decimal("100.00"), MODEL, actor_id=oid, now=NOW)
            self.s1 = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW).id
            self.s2 = chat.new_session(db, 2, MODEL, context_bytes=0, label="private", now=NOW).id
            self.p1 = chat.new_session(db, 1, MODEL, context_bytes=0, label="private", now=NOW).id

    def put(self, sid: str, name: str, data: bytes, **kw: Any) -> files.StoredFile:
        with self.cs.read() as db:
            rev = chat.session(db, sid).rev
        kw = {"mark": "private", "replaces": None, **kw}
        return files.attach(
            self.cs, self.fd, sid, rev=rev, name=name, data=data, accept_private=True, now=NOW, **kw
        )

    def snd(self, db: Any, sid: str, text: str, **kw: Any) -> spend.Sent | spend.Refused:
        s = chat.session(db, sid)
        return self.sp.send(db, s, rev=s.rev, text=text, seat_tokens=None, now=NOW, **(_SND | kw))


def _shared_pptx(slides: int, note_bytes: int, sdir: str = "ppt/slides", rel: str = "") -> bytes:
    t = rel or '<Relationship Type=".../notesSlide" Target="../notesSlides/notesSlide1.xml"/>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ppt/notesSlides/notesSlide1.xml", "99.99 " + "x" * note_bytes)
        for i in range(1, slides + 1):
            zf.writestr(f"{sdir}/slide{i}.xml", "<p:sld/>")
            zf.writestr(f"{sdir}/_rels/slide{i}.xml.rels", f"<Relationships>{t}</Relationships>")
    return buf.getvalue()


def test_matching_normalization_exclusions_and_row_7_1c(tmp_path: Path) -> None:
    e = _Env(tmp_path)
    old = e.put(e.p1, "old.txt", b"Replaced 88.88")
    memo = b"Leverage 4.2x, EBITDA $1,250.50m, spread 150bps, debt $42.75m, margin 5%"
    e.put(e.p1, "memo.txt", memo, replaces=old.id)
    e.put(e.p1, "deck.docx", _docx_bytes("Capex 310.25 and 1"))
    e.put(e.s1, "pub.txt", b"Public 77.77", mark="public")
    e.put(e.s2, "other.txt", b"Other 99.99")
    wr, scan, figs = private_warning.WarningResult, private_warning.scan, private_warning._figures
    iss = "$1,250m term loan and USD 420m EBITDA"
    assert figs("$1,250.50mn") == frozenset({"1250.5"}) and figs("$1m") == frozenset({"1"})
    assert figs("42.75k") == frozenset({"42.75"}) and figs("100bp") == frozenset({"100"})
    assert figs("12,34") == frozenset() and figs("$1,250foo") == frozenset()
    with e.cs.read() as db:
        assert scan(db, e.fd, 1, "4.20x, 1250.5 EBITDA, 42.75 debt, 310.25 capex") == wr(4, False)
        assert scan(db, e.fd, 1, "Margin 5% and 150bps") == wr(2, False)
        assert scan(db, e.fd, 1, "Section 1 and step 2 and 5") == wr(0, False)
        assert scan(db, e.fd, 1, "Check 77.77 and 88.88 and 99.99") == wr(0, False)
        assert scan(db, e.fd, 1, iss) == wr(0, False)
        with pytest.raises(ValueError):
            scan(db, e.fd, 2**63, "12.34")
    with e.cs.write() as db:
        sent = e.snd(db, e.s1, iss)
        assert isinstance(sent, spend.Sent) and sent.analyst.body == iss


def test_file_cap_zip_bomb_unreadable_and_zero_leak_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    wr, scan = private_warning.WarningResult, private_warning.scan
    e1, e2 = _Env(tmp_path / "cap"), _Env(tmp_path / "bomb")
    for i in range(52):
        e1.put(e1.p1, f"f{i:02d}.txt", b"Old 55.55" if i < 2 else b"New 11.11")
    with e1.cs.read() as db:
        assert scan(db, e1.fd, 1, "55.55") == wr(0, True)
        assert scan(db, e1.fd, 1, "11.11") == wr(1, True)
    e2.put(e2.p1, "secret-bad.docx", b"not-a-zip-42.75")
    e2.put(e2.p1, "secret-bomb.docx", _docx_bytes("42.75 " * 400_000))
    if os.name != "nt":
        sym = e2.put(e2.p1, "secret-link.txt", b"99.99")
        (rp := e2.fd / files.FILES / e2.p1 / sym.sha256).unlink()
        rp.symlink_to(e2.fd)
    caplog.set_level(logging.WARNING, logger=private_warning.__name__)
    with e2.cs.read() as db:
        assert scan(db, e2.fd, 1, "Check 42.75 and 99.99") == wr(0, True)
    for bad in ("secret-bad.docx", "secret-bomb.docx", "secret-link.txt", "42.75", "99.99", e2.p1):
        assert bad not in caplog.text
    assert "BadZipFile" in caplog.text and "ValueError" in caplog.text
    e1.put(e1.s2, "scan.pdf", b"%PDF-1.4 42.75")
    with e1.cs.read() as db:
        assert scan(db, e1.fd, 2, "42.75") == wr(0, True)
    adv = '<Relationship Foo="a>b" Type=".../notesSlid&#x65;" Target="../notesSlides/{}"/>'
    e1.put(e1.s2, "big.pptx", _shared_pptx(12, 500))
    e1.put(e1.s2, "adv.pptx", _shared_pptx(12, 500, "ppt/s", adv.format("notesSlide&#x31;.xml")))
    monkeypatch.setattr(private_warning, "MAX_EXTRACTED_BYTES", 4096)
    pt = private_warning.pptx_text
    monkeypatch.setattr(pt, "pptx_text", lambda _r: (_ for _ in ()).throw(AssertionError("called")))
    with e1.cs.read() as db:
        assert scan(db, e1.fd, 2, "99.99") == wr(0, True)
    monkeypatch.setattr(private_warning, "MAX_TOTAL_BYTES", 32)
    e1.put(e1.p1, "tot.txt", b"12.34 " * 10)
    with e1.cs.read() as db:
        assert scan(db, e1.fd, 1, "12.34") == wr(0, True)
    monkeypatch.setattr(private_warning, "MAX_TOTAL_BYTES", 4096)
    z, m9 = bytearray(_shared_pptx(1, 500)), bytearray(_shared_pptx(1, 500))
    z[z.rfind(b"PK\x03\x04") + 62] ^= 0xFF
    m9[m9.rfind(b"PK\x03\x04") + 8] = m9[m9.rfind(b"PK\x01\x02") + 10] = 9
    for nm, b, ex in (("bad.pptx", z, "(error)"), ("m9.pptx", m9, "NotImplementedError")):
        p = e1.put(e1.p1, nm, bytes(b), replaces=None if nm == "bad.pptx" else p.id)
        with e1.cs.read() as db:
            assert scan(db, e1.fd, 1, "12.34") == wr(0, True) and ex in caplog.text


def test_spend_hold_and_atomic_flags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    e = _Env(tmp_path)
    with e.cs.write() as db:
        assert e.sp.hold_amount(db, MODEL) == Decimal("16.00")
        e.sp.set_settings(db, 4, 3, actor_id=1, now=NOW)
        assert e.sp.hold_amount(db, MODEL) == Decimal("12.00")
        for bad in ("private_figure_warning", b"flag", (123,)):
            with pytest.raises(TypeError):
                e.snd(db, e.s1, "Hi", flags=bad)
        for bad_f in ("", "file replaced", "$16.00", "\x1b[31m", "\u202e"):
            with pytest.raises(ValueError):
                e.snd(db, e.s1, "Hi", flags=(bad_f,))
        sent = e.snd(db, e.s1, "Hi", flags=_PF)
        assert isinstance(sent, spend.Sent) and sent.hold.usd == e.sp.hold_amount(db, MODEL)
        assert (sent.answer.flags, sent.analyst.flags) == ((), _PF)
        row = db.execute("SELECT flags FROM messages WHERE id = ?", (sent.analyst.id,)).fetchone()
        assert json.loads(row[0]) == list(_PF)
        s_err = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW).id
        n_before = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        monkeypatch.setattr(
            spend, "_insert_hold", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom"))
        )
        with pytest.raises(RuntimeError, match="boom"):
            e.snd(db, s_err, "Hi", flags=_PF)
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == n_before
