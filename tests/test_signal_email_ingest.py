"""Tests for vendor_email lifecycle, ingest, non-folding isolation, API, CLI, and EX-1."""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import os
import stat
import sys
import urllib.parse
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from email.message import EmailMessage, Message
from pathlib import Path
from typing import Any

import pytest
from account_fixtures import account as value_account
from signal_app import PAGE, Live, short_folder, start_serving
from test_intel_email_parsers import BBG_LISTING_ROWS, bloomberg_listing_envelope

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.intel import email_parsers as ep
from deploy_workflow.intel import sanitize
from deploy_workflow.signal import (
    ai_tags,
    cli,
    email_ingest,
    feedview,
    filings,
    ingest,
    issuers,
    logos,
    store,
    topics,
)
from deploy_workflow.signal.feeds import Entry
from react_frontend import make_server, signal_host

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _acct(name: str, email: str, profile_type: str, *, disabled: bool = False) -> Account:
    return value_account(
        1,
        name,
        email,
        profile_type,
        tenant_id="t",
        object_id="o",
        created_at=NOW,
        disabled=disabled,
    )


URL = "https://www.spglobal.com/ratings/doc?docId=42"
BBG_ARTICLE_URL = "https://www.bloomberg.com/news/articles/northbridge"
VENDOR_PROSE_ONE = "The syndicate now expects EUR 500m of senior notes at 325 bps."
VENDOR_PROSE_TWO = "The desk forecasts downside recovery of 47 percent."


def _eml(dom: str, subj: str, body: str, mid: str = "<m1@v>") -> bytes:
    mh = f"Message-ID: {mid}\r\n" if mid else ""
    hdr = f"From: D <d@{dom}>\r\nSubject: {subj}\r\nDate: Tue, 01 Dec 2026 11:00:00 +0000\r\n"
    return f"{hdr}{mh}Content-Type: text/plain; charset=utf-8\r\n\r\n{body}".encode()


def _env(dom: str, subj: str, body: str, mid: str = "<m1@v>", folder: str = "Inbox") -> bytes:
    b64 = base64.b64encode(_eml(dom, subj, body, mid)).decode("ascii")
    ts = "2026-12-01T11:05:00Z"
    doc = {"schema": "import_envelope/1", "exporter_version": "1.0", "mailbox_folder": folder}
    return json.dumps({**doc, "exported_at_utc": ts, "raw_eml_b64": b64}).encode("utf-8")


def _cli(root: Path, *args: str) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        return cli.main(["--root", str(root), *args]), buf.getvalue()


@pytest.mark.parametrize(
    ("body", "subtype"),
    [
        pytest.param(
            f"Northbridge completed the refinancing. {BBG_ARTICLE_URL}",
            "plain",
            id="inline-control",
        ),
        pytest.param(
            f"Northbridge completed the refinancing.\n\n{BBG_ARTICLE_URL}",
            "plain",
            id="plain-url-on-own-line",
        ),
        pytest.param(
            "<p>Northbridge completed the refinancing.</p>"
            f'<p><a href="{BBG_ARTICLE_URL}">{BBG_ARTICLE_URL}</a></p>',
            "html",
            id="html-url-as-link-label",
        ),
    ],
)
def test_bloomberg_subject_card_keeps_its_sole_article_link(
    tmp_path: Path, body: str, subtype: str
) -> None:
    domain = "bloomberg.net"
    msg = EmailMessage()
    msg["From"] = f"Desk <desk@{domain}>"
    msg["Subject"] = "Northbridge refinances its term loan"
    msg["Date"] = "Tue, 01 Dec 2026 11:00:00 +0000"
    msg.set_content(body, subtype=subtype)
    raw = json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "1.0",
            "mailbox_folder": "Bloomberg",
            "exported_at_utc": "2026-12-01T11:05:00Z",
            "raw_eml_b64": base64.b64encode(msg.as_bytes()).decode("ascii"),
        }
    ).encode()
    with closing(store.open_db(tmp_path)) as db:
        source_id = store.create_vendor_email_source(db, "Bloomberg", domain, "Ida")
        imported_at = datetime(2026, 12, 1, 11, 6, tzinfo=UTC)
        email_ingest.import_email_bytes(db, source_id, raw, imported_at)
        cards = feedview.feed(db, "Ida", "latest").cards

    assert [(card.title, card.summary) for card in cards] == [
        ("Northbridge refinances its term loan", "")
    ]
    assert cards[0].display_only_url == BBG_ARTICLE_URL


def test_markets_taxonomy_creation_paused_and_rss_logo_exclusions(tmp_path: Path) -> None:
    assert ai_tags.MARKETS == ep.MARKETS
    with closing(store.open_db(tmp_path)) as db:
        for dom in ep.VENDOR_FAMILY_BY_DOMAIN:
            sid = store.create_vendor_email_source(db, f"V-{dom}", dom.upper(), "Ida")
            r = db.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
            exp_row = (store.VENDOR_EMAIL, f"vendor-email://{dom}", "approved")
            assert (r["kind"], r["url"], r["state"]) == exp_row
            assert (r["shared_excerpt_permitted"], r["ai_permitted"]) == (0, 0)
            assert (r["excerpt_epoch"], r["ai_epoch"]) == (1, 1)
        with pytest.raises(store.Conflict):
            store.create_vendor_email_source(db, "Dup", "spglobal.com", "Ida")
        for bad in ("unknown.example", "syndtrak.com"):
            with pytest.raises(store.StoreError):
                store.create_vendor_email_source(db, "Bad", bad, "Ida")
        sp_id = int(db.execute("SELECT id FROM sources LIMIT 1").fetchone()[0])

        def _no_net(*_: object, **__: object) -> Any:
            raise AssertionError("no net")

        with pytest.raises(store.StoreError, match="vendor_email"):
            ingest.import_feed_bytes(db, sp_id, b"<rss/>", NOW)
        assert not ingest._plans(db, NOW, _no_net, filings.Pace())
        assert not logos.run_due(db, NOW, _no_net)
        with pytest.raises(store.StoreError, match="vendor_email"):
            logos.refresh(db, sp_id, NOW, _no_net)
        store.set_source_state(db, sp_id, "paused")
        with pytest.raises(store.StoreError, match="approved"):
            email_ingest.import_email_bytes(db, sp_id, _env("spglobal.com", "P", "B"), NOW)


def test_email_ingest_policy_quarantine_isolation_dates_and_toctou(
    tmp_path: Path, monkeypatch: Any
) -> None:
    with closing(store.open_db(tmp_path)) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        md_id = store.create_vendor_email_source(db, "Moodys", "moodys.com", "Ida")
        ms_id = store.create_vendor_email_source(db, "MS", "morganstanley.com", "Ida")
        news_id = store.propose_source(db, "Wire", "news", "https://wire.example/rss", "Ida")
        store.set_source_state(db, news_id, "approved")
        topics.add_topic(db, "Zeb", ["zebraco-covenant-waiver"], [], "Ida")
        topics.add_topic(db, "Northbridge", ["Northbridge"], [], "Ida")
        issuers.add_issuer(db, issuers.Form("Northbridge Holdings"), "Ida")

        def imp(raw: bytes, *, target: int = sid, tr: str = "http") -> int:
            return email_ingest.import_email_bytes(db, target, raw, NOW, transport=tr).new

        body_a = f"zebraco-covenant-waiver\n{URL}"
        raw_a = _env("spglobal.com", "Northbridge Holdings Credit Review Today", body_a)
        assert imp(raw_a, tr="api") == 1
        st = db.execute("SELECT * FROM stories WHERE source_id=?", (sid,)).fetchone()
        assert (st["link"], st["summary"], st["display_only_url"]) == ("", "", URL)
        assert st["fetch_eligible"] == 0 and str(st["link_key"]).startswith(
            "vendor-email://spglobal.com/"
        )
        assert (
            imp(_env("morganstanley.com", "Loan Primary", "Lender Call: 2026-12-15"), target=ms_id)
            == 1
        )
        cals = db.execute(
            "SELECT event_date, label FROM story_calendar_dates WHERE story_id=?",
            (db.execute("SELECT id FROM stories WHERE source_id=?", (ms_id,)).fetchone()[0],),
        ).fetchall()
        assert cals == []
        assert not feedview.feed(db, "Ida", "latest", query="zebraco-covenant-waiver").cards
        nb = feedview.feed(db, "Ida", "latest", query="Northbridge").cards
        assert [c.id for c in nb] == [st["id"]]
        assert db.execute(
            "SELECT market FROM story_markets WHERE story_id=?", (st["id"],)
        ).fetchall()
        assert imp(raw_a) == 0
        # Cross-vendor shared Message-ID and >=5-word title must NOT fold across sources
        md_env = _env("moodys.com", "Northbridge Holdings Credit Review Today", "Other")
        assert imp(md_env, target=md_id) == 1
        news_e = Entry(
            "Northbridge Holdings Credit Review Today", "https://wire.example/1", NOW, "Wire"
        )
        assert store.add_story(db, news_id, news_e, NOW) == "new"
        assert db.execute("SELECT COUNT(*) FROM story_duplicates").fetchone()[0] == 0
        assert (
            imp(_env("spglobal.com", "A1", "1", "")) == 1
            and imp(_env("spglobal.com", "A1", "2", "")) == 1
        )


@pytest.mark.parametrize("permitted", [False, True])
def test_bloomberg_commentary_import_uses_subject_and_obeys_excerpt_policy(
    tmp_path: Path, permitted: bool
) -> None:
    domain, subject = "bloomberg.net", "EU LEVFIN DAILY"
    body = (
        "The session was quiet.\r\n\r\n"
        "BONDS IN MARKET\r\n"
        "The primary calendar looks lighter heading into the holidays.\r\n\r\n"
        "Trading was orderly throughout the session."
    )
    excerpt = (
        "The session was quiet. BONDS IN MARKET "
        "The primary calendar looks lighter heading into the holidays. "
        "Trading was orderly throughout the session."
    )
    body_phrase = "calendar looks lighter"
    with closing(store.open_db(tmp_path)) as db:
        source_id = store.create_vendor_email_source(db, "Bloomberg", domain, "Ida")
        if permitted:
            store.set_source_policy(db, source_id, shared_excerpt_permitted=True)
        subject_topic = topics.add_topic(db, "Levfin", [subject], [], "Ida")
        body_topic = topics.add_topic(db, "Calendar", [body_phrase], [], "Ida")
        email_ingest.import_email_bytes(db, source_id, _env(domain, subject, body), NOW)

        rows = db.execute("SELECT title, summary FROM stories WHERE source_id=?", (source_id,))
        expected = [(subject, excerpt[:300] if permitted else "")]
        assert [(row["title"], row["summary"]) for row in rows] == expected
        cards = feedview.feed(db, "Ida", "latest").cards
        assert [(card.title, card.summary) for card in cards] == expected
        assert [card.title for card in feedview.feed(db, "Ida", "latest", query=subject).cards] == [
            subject
        ]
        body_hits = feedview.feed(db, "Ida", "latest", query=body_phrase).cards
        assert [card.title for card in body_hits] == ([subject] if permitted else [])
        links = db.execute("SELECT topic_id FROM topic_stories ORDER BY topic_id")
        assert [row["topic_id"] for row in links] == (
            [subject_topic, body_topic] if permitted else [subject_topic]
        )


@pytest.mark.parametrize(
    ("domain", "name", "subject", "sections"),
    [
        ("morganstanley.com", "Morgan Stanley", "Morning Rundown", ("", "")),
        ("fitchratings.com", "Fitch Ratings", "Northbridge credit commentary", ("", "")),
        ("rbccm.com", "RBC", "RBC Morning Wrap", ("EUR Corps\n", "Hybrids\n")),
        (
            "ubs.com",
            "UBS",
            "EMEA Leveraged Credit | The Morning Bullet",
            ("Headlines\n", "Secondary\n"),
        ),
        ("rbccm.com", "RBC", "RBC Morning Wrap", ("EUR Corps: ", "Hybrids\n")),
        ("ubs.com", "UBS", "Morning Bullet", ("Headlines: ", "Secondary expects: ")),
    ],
)
def test_default_off_vendor_ingest_keeps_body_prose_out_of_titles(
    tmp_path: Path, domain: str, name: str, subject: str, sections: tuple[str, str]
) -> None:
    body = f"{sections[0]}{VENDOR_PROSE_ONE}\n\n{sections[1]}{VENDOR_PROSE_TWO}"
    with closing(store.open_db(tmp_path)) as db:
        sid = store.create_vendor_email_source(db, name, domain, "Desk Admin")
        flags = db.execute(
            "SELECT shared_excerpt_permitted, ai_permitted FROM sources WHERE id=?", (sid,)
        ).fetchone()
        assert tuple(flags) == (0, 0)
        email_ingest.import_email_bytes(db, sid, _env(domain, subject, body), NOW)
        rows = db.execute(
            "SELECT title, summary FROM stories UNION ALL SELECT title, summary FROM stories_fts"
        ).fetchall()
        stored = "\n".join(str(cell) for row in rows for cell in row)
        assert "325 bps" not in stored and "47 percent" not in stored, stored
        assert list(feedview.feed(db, "Desk Analyst", "latest", query="recovery").cards) == []
        cards = feedview.feed(db, "Desk Analyst", "latest").cards
        assert [(card.title, card.summary) for card in cards] == [(subject, "")]


def test_vendor_opt_in_keeps_subject_card_out_of_body_search_and_topics(tmp_path: Path) -> None:
    domain, subject = "morganstanley.com", "Morning Rundown"
    with closing(store.open_db(tmp_path)) as db:
        sid = store.create_vendor_email_source(db, "Morgan Stanley", domain, "Desk Admin")
        store.set_source_policy(db, sid, shared_excerpt_permitted=True)
        topics.add_topic(db, "Recovery", ["47 percent"], [], "Desk Admin")
        body = f"{VENDOR_PROSE_ONE}\n\n{VENDOR_PROSE_TWO}"
        email_ingest.import_email_bytes(db, sid, _env(domain, subject, body), NOW)
        cards = feedview.feed(db, "Desk Analyst", "latest").cards
        assert [(card.title, card.summary) for card in cards] == [(subject, "")]
        assert not feedview.feed(db, "Desk Analyst", "latest", query="recovery").cards
        assert db.execute("SELECT topic_id FROM topic_stories").fetchall() == []


def test_email_policy_toctou_and_quarantine(tmp_path: Path, monkeypatch: Any) -> None:
    with closing(store.open_db(tmp_path)) as db:
        sid = store.create_vendor_email_source(db, "Bloomberg", "bloomberg.net", "Ida")
        topics.add_topic(db, "Zeb", ["zebraco-covenant-waiver"], [], "Ida")

        def imp(raw: bytes, *, target: int = sid, tr: str = "http") -> int:
            return email_ingest.import_email_bytes(db, target, raw, NOW, transport=tr).new

        assert imp(_env("bloomberg.net", "Zebco", "zebraco-covenant-waiver")) == 1
        st = db.execute("SELECT id FROM stories WHERE source_id=?", (sid,)).fetchone()
        store.set_source_policy(db, sid, shared_excerpt_permitted=True, ai_permitted=True)
        assert db.execute("SELECT summary FROM stories WHERE id=?", (st["id"],)).fetchone()[0] == ""
        assert imp(_env("bloomberg.net", "NB2", "Has zebraco-covenant-waiver", "<m2@v>")) == 1
        assert feedview.feed(db, "Ida", "latest", query="zebraco-covenant-waiver").cards
        store.set_source_policy(db, sid, shared_excerpt_permitted=False)
        assert not feedview.feed(db, "Ida", "latest", query="zebraco-covenant-waiver").cards

        store.set_source_policy(db, sid, shared_excerpt_permitted=True)
        orig = ep.parse_vendor_envelope

        def flip(raw: bytes, **kw: Any) -> Any:
            with closing(store.open_db(tmp_path)) as c2:
                store.set_source_policy(c2, sid, shared_excerpt_permitted=False)
            return orig(raw, **kw)

        monkeypatch.setattr(ep, "parse_vendor_envelope", flip)
        assert imp(_env("bloomberg.net", "TOCTOU", "Secret", "<t@v>")) == 1
        assert db.execute("SELECT summary FROM stories WHERE title='TOCTOU'").fetchone()[0] == ""
        monkeypatch.undo()

        before = db.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
        bad = [
            (_env("moodys.com", "W", "B"), "QUARANTINE_DOMAIN_MISMATCH"),
            (_env("bloomberg.net", "MNPI", "B"), "QUARANTINE_PRIVATE_MARKER"),
            (_env("bloomberg.net", "S", "B", folder="SyndTrak"), "QUARANTINE_SYNDTRAK"),
            (_eml("bloomberg.net", "Bare", "B"), "REJECT_UNATTESTED"),
            (sanitize.OLE2_MAGIC + b"ole2", "REJECT_BINARY_MSG"),
            (b"{bad", "REJECT_MALFORMED_ENVELOPE"),
        ]
        for raw_bad, exp_code in bad:
            with pytest.raises(sanitize.QuarantineError) as exc:
                imp(raw_bad, tr="cli")
            assert exc.value.reason_code == exp_code
        assert db.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == before
        aud = {r[0] for r in db.execute("SELECT reason_code FROM email_ingest_audit").fetchall()}
        assert {code for _, code in bad} <= aud


def test_http_api_signal_host_guards_and_cli_oversize_audit(tmp_path: Path) -> None:
    root = tmp_path / "r"
    with closing(store.open_db(root)) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
    host, sized_calls = signal_host.SignalHost(root, environ={}), 0

    class _FakeHandler(http_base.Handler):
        def __init__(self, acct: Account | None) -> None:
            self.command, self.headers = "POST", Message()
            self.headers["Content-Length"] = "100"
            self.account = acct

        def sized_body(self, limit: int) -> bytes:
            nonlocal sized_calls
            sized_calls += 1
            return b""

    url = urllib.parse.urlsplit(f"/signal/api/sources/{sid}/import-email")
    for acct, exp_st in (
        (None, 401),
        (_acct("D", "d@e.org", "admin", disabled=True), 401),
        (_acct("R", "r@e.org", "reader"), 403),
        (_acct("A", "a@e.org", "analyst"), 403),
    ):
        with pytest.raises(http_base.Reply) as exc:
            host.answer(_FakeHandler(acct), url)
        assert exc.value.status == exp_st and sized_calls == 0

    with short_folder() as td_raw:
        td = Path(td_raw)
        (td / "web").mkdir()
        (td / "app").mkdir()
        (td / "web" / "index.html").write_text(PAGE, encoding="utf-8")
        for kw in ({"read_only": True}, {"synthetic": True, "launcher": ("true",)}):
            with make_server(td / "app", web=td / "web", environ={}, **kw) as srv:
                start_serving(srv, daemon=True)
                port = srv.server_address[1]
                hdrs = {"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}"}
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                try:
                    conn.request("POST", f"/signal/api/sources/{sid}/import-email", b"{}", hdrs)
                    assert conn.getresponse().status == 404
                    assert srv.signal is None
                finally:
                    conn.close()
                    srv.shutdown()

    with Live(root, signed_in=True) as app:
        ac = f"credit_os_session={app.create_account_session('A', 'analyst')[1]}"
        oc = f"credit_os_session={app.create_account_session('O', 'admin')[1]}"
        ve, mb = "/api/sources/vendor-email", {"name": "M", "domain": "moodys.com"}
        assert app.call("POST", ve, body=mb, cookie=ac)[0] == 403
        st, _, created = app.call("POST", ve, body=mb, cookie=oc)
        mid, pol_p = int(created["id"]), f"/api/sources/{created['id']}/policy"
        assert st == 200
        assert app.call("POST", pol_p, body={"shared_excerpt_permitted": 1}, cookie=oc)[0] == 400
        assert app.call("POST", pol_p, body={"shared_excerpt_permitted": True}, cookie=oc)[0] == 200
        imp = f"/api/sources/{mid}/import-email"
        assert app.call("POST", imp, raw=b"{}", cookie=ac)[0] == 403
        large = _env("moodys.com", "Moody's affirms Acme B1", "x" * 96_000)
        assert len(large) > 65_536
        exp = {"source_id": str(mid), "new": 1, "folded": 0, "total": 1}
        assert app.call("POST", imp, raw=large, cookie=oc)[::2] == (200, exp)
        over = {"Content-Length": str(email_ingest.EMAIL_MAX_BYTES + 1)}
        assert app.call("POST", imp, raw=b"", headers=over, cookie=oc)[0] == 413


def test_cli_vendor_email_and_oversize_audit(tmp_path: Path) -> None:
    cr, ef, big = tmp_path / "cli_r", tmp_path / "m.json", tmp_path / "big.json"
    ef.write_bytes(_env("rbccm.com", "RBC Wrap", "Loan commentary"))
    big.write_bytes(b"x" * (email_ingest.EMAIL_MAX_BYTES + 1))
    rc, out = _cli(
        cr, "sources", "add-vendor-email", "--domain", "rbccm.com", "--name", "RBC", "--by", "I"
    )
    rid = int(out.split()[0])
    assert rc == 0 and _cli(cr, "sources", "set-policy", str(rid), "--shared-excerpt", "1")[0] == 0
    assert _cli(cr, "import-email", "--source", str(rid), str(ef))[0] == 0
    assert _cli(cr, "import-email", "--source", str(rid), str(big))[0] == 2
    with closing(store.open_db(cr)) as db:
        assert db.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 1
        codes = [r[0] for r in db.execute("SELECT reason_code FROM email_ingest_audit").fetchall()]
        assert codes == ["IMPORTED", "REJECT_OVERSIZE_ENVELOPE"]


class _EmailRequest(http_base.Handler):
    def __init__(self, raw: bytes, length: int) -> None:
        self.command, self.headers = "POST", Message()
        self.headers["Content-Length"] = str(length)
        self.rfile = io.BytesIO(raw)
        self.account = _acct("Admin", "a@e.org", "admin")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_http_email_refuses_nonprivate_store_before_reading(tmp_path: Path) -> None:
    root = tmp_path / "r"
    with closing(store.open_db(root)) as db:
        sid = store.create_vendor_email_source(db, "RBC", "rbccm.com", "Ida")
        store.set_source_policy(db, sid, shared_excerpt_permitted=True)
    root.chmod(0o755)
    raw = _env("rbccm.com", "Northbridge", "The desk estimates recovery of 47 percent.")
    request = _EmailRequest(raw, len(raw))
    url = urllib.parse.urlsplit(f"/signal/api/sources/{sid}/import-email")
    with closing(signal_host.SignalHost(root, environ={})) as host:
        with pytest.raises(http_base.Reply) as refused:
            host.answer(request, url)
        assert 400 <= refused.value.status < 500 and request.rfile.tell() == 0
        with closing(store.open_db(root)) as db:
            assert db.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 0

        root.chmod(0o700)
        assert host.answer(request, url).status == 200
        with closing(store.open_db(root)) as db:
            rows = db.execute("SELECT title, summary FROM stories").fetchall()
            assert [tuple(row) for row in rows] == [("Northbridge", "")]


@pytest.mark.parametrize("bound", [True, False])
def test_http_oversize_email_is_audited_before_any_body_read(tmp_path: Path, bound: bool) -> None:
    with closing(store.open_db(tmp_path)) as db:
        sid = store.create_vendor_email_source(db, "RBC", "rbccm.com", "Ida")
    request = _EmailRequest(b"unread", email_ingest.EMAIL_MAX_BYTES + 1)
    url = urllib.parse.urlsplit(f"/signal/api/sources/{sid if bound else sid + 1}/import-email")
    with (
        closing(signal_host.SignalHost(tmp_path, environ={})) as host,
        pytest.raises(http_base.Reply) as refused,
    ):
        host.answer(request, url)
    assert refused.value.status == 413
    assert request.rfile.tell() == 0
    with closing(store.open_db(tmp_path)) as db:
        rows = db.execute(
            "SELECT source_id, transport, reason_code, count FROM email_ingest_audit"
        ).fetchall()
        assert [tuple(row) for row in rows] == [
            (sid if bound else None, "http", "REJECT_OVERSIZE_ENVELOPE", 1)
        ]
        check = store.last_check(db, sid)
        actual_check = (check["ok"], check["reason"]) if check is not None else None
        assert actual_check == ((0, "REJECT_OVERSIZE_ENVELOPE") if bound else None)
        assert db.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 0


@pytest.mark.parametrize("subject", ["Northbridge credit alert", "Northbridge pipeline outlook"])
@pytest.mark.parametrize("excerpt", [False, True])
def test_unstructured_bloomberg_import_has_one_subject_headline(
    tmp_path: Path, subject: str, excerpt: bool
) -> None:
    first = "The syndicate now expects EUR 500m of senior notes at 325 bps."
    second = "The desk forecasts downside recovery of 47 percent."
    with closing(store.open_db(tmp_path)) as db:
        sid = store.create_vendor_email_source(db, "Bloomberg", "bloomberg.net", "Ida")
        if excerpt:
            store.set_source_policy(db, sid, shared_excerpt_permitted=True)
        raw = _env("bloomberg.net", subject, f"{first}\r\n\r\n{second}")
        email_ingest.import_email_bytes(db, sid, raw, NOW)
        cards = feedview.feed(db, "Ida", "latest").cards
        assert [(card.title, card.summary) for card in cards] == [
            (subject, f"{first} {second}" if excerpt else "")
        ]


def test_unstructured_vendor_update_uses_its_subject_as_headline(tmp_path: Path) -> None:
    subject = "Northbridge Holdings credit update"
    body = "The syndicate now expects EUR 500m of senior notes at 325 bps."
    with closing(store.open_db(tmp_path)) as db:
        source = store.create_vendor_email_source(db, "BNP Paribas", "bnpparibas.com", "Ida")
        first = _env("bnpparibas.com", subject, body, "<first-bnp@v>")
        assert email_ingest.import_email_bytes(db, source, first, NOW).new == 1
        old = db.execute(
            "SELECT title, summary FROM stories WHERE source_id=?", (source,)
        ).fetchone()
        assert tuple(old) == (subject, "")

        store.set_source_policy(db, source, shared_excerpt_permitted=True)
        second = _env("bnpparibas.com", subject, body, "<second-bnp@v>")
        assert email_ingest.import_email_bytes(db, source, second, NOW).new == 1
        rows = db.execute(
            "SELECT title, summary FROM stories WHERE source_id=?", (source,)
        ).fetchall()
        assert [tuple(row) for row in rows] == [(subject, ""), (subject, "")]


def test_bloomberg_import_commits_strict_row_and_subject_in_order(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = store.create_vendor_email_source(db, "Bloomberg", "bloomberg.net", "Ida")
        result = email_ingest.import_email_bytes(db, source, bloomberg_listing_envelope(), NOW)
        assert (result.total, result.new, result.folded) == (2, 2, 0)
        assert [r[0] for r in db.execute("SELECT title FROM stories ORDER BY id")] == [
            BBG_LISTING_ROWS[0],
            "EU LEVFIN PIPELINE",
        ]
        dates = db.execute(
            "SELECT title, event_date, label FROM story_calendar_dates "
            "JOIN stories ON stories.id = story_calendar_dates.story_id"
        )
        assert [tuple(r) for r in dates] == [
            (BBG_LISTING_ROWS[0], "2026-12-10", "Commitment Deadline")
        ]
        audit = db.execute("SELECT reason_code, count FROM email_ingest_audit")
        assert [tuple(r) for r in audit] == [("IMPORTED", 2)]


@pytest.mark.parametrize("predates_strict_row", [False, True], ids=["subject", "strict"])
def test_bloomberg_replay_preserves_the_existing_numeric_key(
    tmp_path: Path, predates_strict_row: bool
) -> None:
    subject, mid = "EU LEVFIN PIPELINE", "<legacy-listing@v>"
    strict_row, fallback_row = BBG_LISTING_ROWS[:2]
    old_title = strict_row if predates_strict_row else subject
    body = f"LOANS IN MARKET:\n{fallback_row}"
    if predates_strict_row:
        body += f"\n{strict_row}\nNorthbridge EUR 500m TLB"
    raw = _env("bloomberg.net", subject, body, mid)
    digest = hashlib.sha256(b"<legacy-listing@v>").hexdigest()[:16]
    key_prefix = f"vendor-email://bloomberg.net/urn:credit-os:email:{digest}:"
    old_key = key_prefix + "0"

    with closing(store.open_db(tmp_path)) as db:
        source = store.create_vendor_email_source(db, "Bloomberg", "bloomberg.net", "Ida")
        entry = Entry(old_title, "", NOW, "", "primary_issuance", old_key, fetch_eligible=False)
        assert store.add_story(db, source, entry, NOW) == "new"
        old_id = db.execute("SELECT id FROM stories WHERE link_key=?", (old_key,)).fetchone()[0]
        assert email_ingest.import_email_bytes(db, source, raw, NOW).new == (
            2 if predates_strict_row else 0
        )
        assert email_ingest.import_email_bytes(db, source, raw, NOW).new == 0
        rows = db.execute("SELECT id, title, link_key FROM stories ORDER BY id").fetchall()
        assert tuple(rows[0]) == (old_id, old_title, old_key)
        if predates_strict_row:
            assert [(r["title"], r["link_key"]) for r in rows[1:]] == [
                ("Northbridge EUR 500m TLB", key_prefix + "1"),
                (subject, key_prefix + "subject"),
            ]
        else:
            assert len(rows) == 1


def test_sp_blank_subject_title_survives_ingest_feed_and_replay(tmp_path: Path) -> None:
    raw = _env("spglobal.com", "https://www.spglobal.com/", "Distinctive body commentary.")
    with closing(store.open_db(tmp_path)) as db:
        source = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        store.set_source_policy(db, source, shared_excerpt_permitted=True)
        assert email_ingest.import_email_bytes(db, source, raw, NOW).new == 1
        assert email_ingest.import_email_bytes(db, source, raw, NOW).new == 0
        stored = db.execute("SELECT title, summary FROM stories")
        assert [tuple(r) for r in stored] == [("sp_global update", "")]
        cards = feedview.feed(db, "Ida", "latest").cards
        assert [(card.title, card.summary) for card in cards] == [("sp_global update", "")]
        assert not feedview.feed(db, "Ida", "latest", query="distinctive").cards


def test_vendor_excerpt_commands_preserve_existing_public_feed_summaries(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = store.propose_source(db, "Wire", "news", "https://wire.example/rss", "Ida")
        store.set_source_state(db, source, "approved")
        entry = Entry("Northbridge results", "https://wire.example/story", NOW, "Public summary.")
        assert store.add_story(db, source, entry, NOW) == "new"

    with Live(tmp_path, signed_in=True) as app:
        cookie = f"credit_os_session={app.create_account_session('Owner', 'admin')[1]}"
        route = f"/api/sources/{source}/policy"
        status, _, _ = app.call(
            "POST", route, body={"shared_excerpt_permitted": False}, cookie=cookie
        )
        assert status == 400
        assert app.call("POST", route, body={"ai_permitted": False}, cookie=cookie)[0] == 200

    rc, message = _cli(tmp_path, "sources", "set-policy", str(source), "--shared-excerpt", "0")
    assert rc != 0 and "vendor email" in message
    with closing(store.open_db(tmp_path)) as db:
        row = db.execute("SELECT summary FROM stories WHERE source_id=?", (source,)).fetchone()
        assert row["summary"] == "Public summary."


@pytest.mark.parametrize(
    ("subject", "body"),
    [
        (
            "Northbridge Holdings credit update",
            "The book was open at 01 Dec 2026 14:30 GMT. EUR 500m was indicated.",
        ),
        (
            "Credit 360",
            "01 Dec 2026 14:30 GMT\nThe book reached EUR 500m at 325 bps.",
        ),
        (
            "Credit 360",
            "The book remains open.\nAt 01 Dec 2026 14:30 GMT the size was EUR 500m.",
        ),
    ],
)
def test_vendor_dates_without_a_dated_card_heading_keep_the_subject(
    tmp_path: Path, subject: str, body: str
) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = store.create_vendor_email_source(db, "BNP Paribas", "bnpparibas.com", "Ida")
        result = email_ingest.import_email_bytes(
            db, source, _env("bnpparibas.com", subject, body), NOW
        )
        assert result.new == 1
        row = db.execute(
            "SELECT title, summary FROM stories WHERE source_id=?", (source,)
        ).fetchone()
        assert tuple(row) == (subject, "")


def test_vendor_cli_creates_private_storage_and_refuses_public_root(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX storage modes")
    args = ("sources", "add-vendor-email", "--domain", "rbccm.com", "--name", "RBC")
    public_root = tmp_path / "public"
    public_root.mkdir(mode=0o755)
    code, message = _cli(public_root, *args)
    assert code == 2 and "private" in message
    assert list(public_root.iterdir()) == []

    private_root = tmp_path / "private"
    old_umask = os.umask(0)
    try:
        assert _cli(private_root, *args)[0] == 0
    finally:
        os.umask(old_umask)
    assert [
        stat.S_IMODE(path.stat().st_mode)
        for path in (private_root, private_root / "signal", private_root / "signal/signal.db")
    ] == [0o700, 0o700, 0o600]
    with closing(store.open_db(private_root)) as db:
        for suffix in ("-wal", "-shm"):
            sidecar = private_root / f"signal/signal.db{suffix}"
            assert stat.S_IMODE(sidecar.stat().st_mode) == 0o600
        assert db.execute("SELECT url FROM sources").fetchone()[0] == "vendor-email://rbccm.com"


def test_vendor_cli_refuses_a_private_root_with_linked_signal_storage(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX storage link fixture")
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    elsewhere = tmp_path / "unrelated"
    elsewhere.mkdir(mode=0o755)
    (root / "signal").symlink_to(elsewhere, target_is_directory=True)

    code, _ = _cli(root, "sources", "add-vendor-email", "--domain", "rbccm.com", "--name", "RBC")
    assert code == 2
    assert list(elsewhere.iterdir()) == []
