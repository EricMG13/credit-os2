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

NOW, MODEL = datetime(2026, 12, 20, 12, tzinfo=UTC), holds.DEFAULT_MODEL


def _setup(root: Path) -> tuple[ChatStore, spend.Spend, Path, str, str]:
    root.mkdir(mode=0o700, exist_ok=True)
    root.chmod(0o700)
    store.Store(root)
    cs, sp, fd = ChatStore(root), spend.Spend(call=lambda _m: Decimal(1)), root / "files"
    fd.mkdir(exist_ok=True)
    fd.chmod(0o700)
    with cs.write() as db:
        for oid in (1, 2):
            sp.set_budget(db, oid, Decimal("100.00"), MODEL, actor_id=oid, now=NOW)
        s1 = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW).id
        s2 = chat.new_session(db, 2, MODEL, context_bytes=0, label="private", now=NOW).id
    return cs, sp, fd, s1, s2


def _put(cs: ChatStore, fd: Path, sid: str, name: str, data: bytes, **kw: Any) -> files.StoredFile:
    mark = kw.pop("mark", "private")
    with cs.read() as db:
        rev = chat.session(db, sid).rev
    return files.attach(
        cs, fd, sid, rev=rev, name=name, data=data, mark=mark, accept_private=True, now=NOW, **kw
    )


def _docx(text: str) -> bytes:
    buf, ns = io.BytesIO(), 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        body = f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>"
        zf.writestr("word/document.xml", f"<w:document {ns}>{body}</w:document>")
    return buf.getvalue()


def _priv(cs: ChatStore) -> str:
    with cs.write() as db:
        return chat.new_session(db, 1, MODEL, context_bytes=0, label="private", now=NOW).id


def test_matching_normalization_exclusions_and_row_7_1c(tmp_path: Path) -> None:
    cs, sp, fd, s1_pub, s2_other = _setup(tmp_path)
    s1_priv = _priv(cs)
    with cs.write() as db:
        s1_other = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW).id
    old = _put(cs, fd, s1_priv, "old.txt", b"Replaced 88.88", replaces=None)
    memo = b"Leverage 4.2x, EBITDA $1,250.50m, spread 150bps, debt $42.75m, margin 5%"
    _put(cs, fd, s1_priv, "memo.txt", memo, replaces=old.id)
    _put(cs, fd, s1_priv, "deck.docx", _docx("Capex 310.25 and 1"), replaces=None)
    _put(cs, fd, s1_other, "pub.txt", b"Public 77.77", mark="public", replaces=None)
    _put(cs, fd, s2_other, "other.txt", b"Other 99.99", replaces=None)
    wr, scan = private_warning.WarningResult, private_warning.scan
    with cs.read() as db:
        assert scan(db, fd, 1, "4.20x, 1250.5 EBITDA, 42.75 debt, 310.25 capex") == wr(4, False)
        assert scan(db, fd, 1, "Margin 5% and 150bps") == wr(2, False)
        assert scan(db, fd, 1, "Section 1 and step 2 and 5") == wr(0, False)
        assert scan(db, fd, 1, "Check 77.77 and 88.88 and 99.99") == wr(0, False)
        iss = "$1,250m term loan and USD 420m EBITDA"
        assert scan(db, fd, 1, iss) == wr(0, False)
    with cs.write() as db:
        sess = chat.session(db, s1_pub)
        sent = sp.send(
            db, sess, rev=sess.rev, text=iss, pins=(), private_pick=False,
            accept_private=False, seat_tokens=None, now=NOW,
        )
        assert isinstance(sent, spend.Sent) and sent.analyst.body == iss


def test_file_cap_zip_bomb_unreadable_and_zero_leak_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    wr, scan = private_warning.WarningResult, private_warning.scan
    cs, _sp, fd, _s1, _s2 = _setup(tmp_path / "cap")
    priv = _priv(cs)
    for i in range(52):
        _put(cs, fd, priv, f"f{i:02d}.txt", b"Old 55.55" if i < 2 else b"New 11.11", replaces=None)
    with cs.read() as db:
        assert (scan(db, fd, 1, "55.55"), scan(db, fd, 1, "11.11")) == (wr(0, True), wr(1, True))
    cs2, _sp2, fd2, _sa, _sb = _setup(tmp_path / "bomb")
    p2 = _priv(cs2)
    _put(cs2, fd2, p2, "secret-bad.docx", b"not-a-zip-42.75", replaces=None)
    _put(cs2, fd2, p2, "secret-bomb.docx", _docx("42.75 " * 400_000), replaces=None)
    if os.name != "nt":
        sym = _put(cs2, fd2, p2, "secret-link.txt", b"99.99", replaces=None)
        rp = fd2 / files.FILES / p2 / sym.sha256
        rp.unlink()
        rp.symlink_to(fd2)
    caplog.set_level(logging.WARNING, logger=private_warning.__name__)
    with cs2.read() as db:
        assert scan(db, fd2, 1, "Check 42.75 and 99.99") == wr(0, True)
    for bad in ("secret-bad.docx", "secret-bomb.docx", "secret-link.txt", "42.75", "99.99", p2):
        assert bad not in caplog.text
    assert "BadZipFile" in caplog.text and "ValueError" in caplog.text
    monkeypatch.setattr(private_warning, "MAX_TOTAL_BYTES", 32)
    cs3, _sp3, fd3, _sc, _sd = _setup(tmp_path / "tot")
    _put(cs3, fd3, _priv(cs3), "a.txt", b"12.34 " * 10, replaces=None)
    with cs3.read() as db:
        assert scan(db, fd3, 1, "12.34") == wr(0, True)


def test_spend_hold_amount_and_atomic_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sp, _fd, s1_pub, _s2 = _setup(tmp_path)
    kw: dict[str, Any] = {
        "text": "Hi", "pins": (), "private_pick": False, "accept_private": False,
        "seat_tokens": None, "now": NOW,
    }
    with cs.write() as db:
        assert sp.hold_amount(db, MODEL) == Decimal("16.00")
        sp.set_settings(db, 4, 3, actor_id=1, now=NOW)
        assert sp.hold_amount(db, MODEL) == Decimal("12.00")
        sess = chat.session(db, s1_pub)
        for bad in ("private_figure_warning", b"flag", (123,)):
            bad_f: Any = bad
            with pytest.raises(TypeError):
                sp.send(db, sess, rev=sess.rev, flags=bad_f, **kw)
        with pytest.raises(ValueError):
            sp.send(db, sess, rev=sess.rev, flags=("",), **kw)
        sent = sp.send(db, sess, rev=sess.rev, flags=("private_figure_warning",), **kw)
        assert isinstance(sent, spend.Sent) and sent.answer.flags == ()
        assert sent.analyst.flags == ("private_figure_warning",)
        row = db.execute("SELECT flags FROM messages WHERE id = ?", (sent.analyst.id,)).fetchone()
        assert json.loads(row[0]) == ["private_figure_warning"]
        n_before = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]

        def _boom(*_a: object, **_kw: object) -> object:
            raise RuntimeError("boom")

        monkeypatch.setattr(spend, "_insert_hold", _boom)
        s_now = chat.session(db, s1_pub)
        with pytest.raises(RuntimeError, match="boom"):
            sp.send(db, s_now, rev=s_now.rev, flags=("private_figure_warning",), **kw)
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == n_before
