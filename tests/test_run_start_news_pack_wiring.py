"""Tests for S2.1b News Pack submission guards, REST endpoints, and resume fingerprints."""

from __future__ import annotations

import io
import json
import shutil
import socket
import sqlite3
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import date
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import loopback_http
import pytest
from inbox_fixtures import CONTEXT, layout, pump, settings
from test_run_start_news_pack import AS_OF, ENT, P_FRAC, P_IN, PORTAL, VE, _eml, _env, _seed

from deploy_vii.contracts import Run
from deploy_vii.registry import dependencies
from deploy_workflow.http_base import Reply
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.runs import load_all
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.intel import news_pack as np
from deploy_workflow.owners import cpos_launch
from deploy_workflow.run_start import service, submissions
from deploy_workflow.signal import store

pytest_plugins = ["inbox_fixtures"]


def _answers_for(**change: Any) -> dict[str, Any]:
    ctx = json.loads(json.dumps(CONTEXT))
    ctx["run"]["pathway"] = "credit_snapshot"
    ctx["run"]["as_of"] = "2026-12-01"
    ctx["identity"]["issuer_id"] = ENT.issuer_id
    ctx["identity"]["issuer_name"] = ENT.canonical_name
    base: dict[str, Any] = {
        "context": ctx,
        "modules": [],
        "max_turns": 32,
        "level": "basic",
        "model": "gpt",
        "effort": "balanced",
        "submitted_by": "Ana L",
    }
    base.update(change)
    return base


class _Svc:
    def __init__(self, watcher: Scheduler, server: Any, root: Path) -> None:
        self.watcher, self.server, self.root = watcher, server, root
        self.host = f"127.0.0.1:{server.server_address[1]}"

    def call(
        self,
        method: str,
        path: str,
        body: bytes | dict[str, Any] | None = None,
        *,
        origin: str | None = "",
        headers: dict[str, str] | None = None,
    ) -> tuple[int, bytes]:
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        req = urllib.request.Request(f"http://{self.host}{path}", data=data, method=method)
        if path.endswith(("/summary", "/submit")):
            req.add_header("X-Shown-Cap", "30")
        if origin == "":
            origin = f"http://{self.host}"
        if origin is not None and method != "GET":
            req.add_header("Origin", origin)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with loopback_http.urlopen(req, timeout=20) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.read()

    def raw_head(self, method: str, path: str, length: int) -> bytes:
        host, port_s = self.host.split(":")
        head = (
            f"{method} {path} HTTP/1.1\r\nHost: {self.host}\r\n"
            f"Origin: http://{self.host}\r\nContent-Length: {length}\r\n\r\n"
        ).encode()
        with socket.create_connection((host, int(port_s)), timeout=10) as sock:
            sock.sendall(head)
            return sock.recv(4096)

    def new(self) -> str:
        st, body = self.call("POST", "/api/submissions")
        assert st == 200, body
        return str(json.loads(body)["id"])


@pytest.fixture
def svc(root: Path, fake_env: Callable[[dict[str, Any]], None]) -> Iterator[_Svc]:
    fake_env({"sleep": 30})
    watcher = Scheduler(settings(root))
    server = service.make_server(watcher, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield _Svc(watcher, server, root)
    finally:
        server.shutdown()
        server.server_close()
        watcher.close()


def _issuer_payload() -> dict[str, Any]:
    return {
        "issuer_id": ENT.issuer_id,
        "canonical_name": ENT.canonical_name,
        "aliases": list(ENT.aliases),
        "tickers": list(ENT.tickers),
    }


def _seed_two_stories(root: Path) -> tuple[dict[str, int], str]:
    v_row = f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}|NBH cut|Vendor 4.85x|{PORTAL}"
    n_row = f"n1|news|https://ft.com/rss|approved|1|1|{P_IN}|NBH RSS|Open summary|"
    return _seed(root, [v_row, n_row])


def _save_sel(
    svc: _Svc, sid: str, preset: str = "1Y", deselected: list[str] | None = None
) -> dict[str, Any]:
    st, raw = svc.call(
        "POST",
        f"/api/submissions/{sid}/news-pack/selection",
        {
            "issuer": _issuer_payload(),
            "as_of": "2026-12-01",
            "lookback_preset": preset,
            "deselected_item_ids": deselected or [],
        },
    )
    assert st == 200, raw
    return dict(json.loads(raw))


def test_reserved_upload_block_and_carry_exclusion(svc: _Svc, fake_env: Any) -> None:
    fake_env({"events": [["delivered", {}]]})
    sid = svc.new()
    lay = layout(svc.root)
    for bad_name in (
        "_news_pack.json",
        "_NEWS_PACK.JSON",
        "sub/_news_pack.json",
        "_news_pack.json/annual.txt",
        "news_pack_sealed.json",
        "news_pack_view.json",
    ):
        q = urllib.parse.quote(bad_name, safe="")
        st, _ = svc.call("POST", f"/api/submissions/{sid}/files?name={q}", b"{}")
        assert st == 400
        st_d, _ = svc.call("DELETE", f"/api/submissions/{sid}/files?name={q}")
        assert st_d == 400
        with pytest.raises(submissions.Refused):
            submissions.add_file(lay, sid, bad_name, io.BytesIO(b"{}"), 2)
    assert list(submissions.files_folder(lay, sid).iterdir()) == []

    q_doc = urllib.parse.quote("annual-report.txt", safe="")
    doc_url = f"/api/submissions/{sid}/files?name={q_doc}"
    assert svc.call("POST", doc_url, b"Revenue 100.")[0] == 200
    st, sel = svc.call(
        "POST",
        f"/api/submissions/{sid}/news-pack/selection",
        {
            "issuer": _issuer_payload(),
            "as_of": "2026-12-01",
            "lookback_preset": "1Y",
            "deselected_item_ids": [],
        },
    )
    assert st == 200, sel
    ans = _answers_for()
    st_sum, raw_sum = svc.call("POST", f"/api/submissions/{sid}/summary", ans)
    assert st_sum == 200, raw_sum
    digest = json.loads(raw_sum)["digest"]
    st_sub, raw_sub = svc.call(
        "POST", f"/api/submissions/{sid}/submit", {"answers": ans, "digest": digest}
    )
    assert st_sub == 200, raw_sub
    run_id = json.loads(raw_sub)["run"]
    assert (lay.drops / run_id / "_news_pack.json").is_file()
    assert submissions.listing(lay.drops / run_id) == {"annual-report.txt": 12}

    pump(svc.watcher, lambda: [r.status for r in load_all(lay)] == ["finished"])
    sid2 = svc.new()
    st_c, raw_c = svc.call("POST", f"/api/submissions/{sid2}/carry", {"run": run_id})
    assert st_c == 200, raw_c
    assert json.loads(raw_c) == {"carried": ["annual-report.txt"], "kept": []}
    assert not (submissions.files_folder(lay, sid2) / "_news_pack.json").exists()


def _assert_since_prior_run_preview(svc: _Svc, sid: str) -> None:
    st_pr, raw_pr = svc.call(
        "POST",
        f"/api/submissions/{sid}/news-pack/preview",
        {
            "issuer": {
                "issuer_id": ENT.issuer_id,
                "issuer_name": ENT.canonical_name,
                "borrower_name": "Northbridge Holdings Ltd",
                "ticker": ENT.tickers[0],
            },
            "as_of": "2026-12-01",
            "lookback_preset": "since_prior_run",
            "prior_as_of": "2026-11-01",
        },
    )
    assert st_pr == 200, raw_pr
    assert json.loads(raw_pr)["lookback_preset"] == "since_prior_run"


def _insert_late_story(root: Path) -> None:
    with closing(sqlite3.connect(root / "signal" / "signal.db")) as db, db:
        db.execute(
            "INSERT INTO stories(source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,display_only_url,fetch_eligible) VALUES(2,'Northbridge late',"
            "'https://ft.com/late','late','late',?,?, 'Late', NULL, 1)",
            (P_IN, P_IN),
        )


def test_digest_invalidation_archive_isolation_and_seal(svc: _Svc) -> None:
    _seed_two_stories(svc.root)
    lay = layout(svc.root)
    sid = svc.new()
    assert (
        svc.call("POST", f"/api/submissions/{sid}/files?name=annual.txt", b"Sales 200.")[0] == 200
    )

    st_p, raw_p = svc.call(
        "POST",
        f"/api/submissions/{sid}/news-pack/preview",
        {"issuer": _issuer_payload(), "as_of": "2026-12-01", "lookback_preset": "1Y"},
    )
    assert st_p == 200, raw_p
    p_state = json.loads(raw_p)
    assert p_state["signal_db_available"] is True and p_state["signal_db_warning"] is None
    assert len(p_state["items"]) == 2
    assert not (submissions.files_folder(lay, sid) / "_news_pack.json").exists()
    _assert_since_prior_run_preview(svc, sid)

    sub_url = f"/api/submissions/{sid}/submit"
    sum_url = f"/api/submissions/{sid}/summary"

    s1 = _save_sel(svc, sid)
    ans = _answers_for()
    d1 = json.loads(svc.call("POST", sum_url, ans)[1])["digest"]

    # 1. Unticking 1 story invalidates summary & changes folder_digest
    untick_id = s1["items"][0]["id"]
    s2 = _save_sel(svc, sid, deselected=[untick_id])
    assert s2["folder_digest"] != s1["folder_digest"]
    assert svc.call("POST", sub_url, {"answers": ans, "digest": d1})[0] == 400

    # 2. Lookback change changes folder_digest
    d2 = json.loads(svc.call("POST", sum_url, ans)[1])["digest"]
    s3 = _save_sel(svc, sid, preset="3M", deselected=[untick_id])
    assert s3["folder_digest"] != s2["folder_digest"]
    assert svc.call("POST", sub_url, {"answers": ans, "digest": d2})[0] == 400

    # 3. Run-local add & delete change folder_digest and invalidate summary
    d3 = json.loads(svc.call("POST", sum_url, ans)[1])["digest"]
    eml = _eml(body="Project Falcon bilateral amendment draft")
    st_rl, raw_rl = svc.call(
        "POST", f"/api/submissions/{sid}/news-pack/run-local?name=falcon.eml", eml
    )
    assert st_rl == 200, raw_rl
    s4 = json.loads(raw_rl)
    assert len(s4["run_local_attachments"]) == 1 and s4["folder_digest"] != s3["folder_digest"]
    assert svc.call("POST", sub_url, {"answers": ans, "digest": d3})[0] == 400
    s4_re = _save_sel(svc, sid, preset="1Y", deselected=[untick_id])
    assert len(s4_re["run_local_attachments"]) == 1

    # 4. Rolling as_of back invalidates summary
    d4 = json.loads(svc.call("POST", sum_url, ans)[1])["digest"]
    ans_earlier = _answers_for()
    ans_earlier["context"]["run"]["as_of"] = "2026-11-15"
    assert svc.call("POST", sub_url, {"answers": ans_earlier, "digest": d4})[0] == 400

    # 5. Intervening Signal insert does NOT mutate sealed _news_pack.json
    sealed_before = (submissions.files_folder(lay, sid) / "_news_pack.json").read_bytes()
    _insert_late_story(svc.root)
    sealed_after = (submissions.files_folder(lay, sid) / "_news_pack.json").read_bytes()
    assert sealed_before == sealed_after

    # 6. Delete run-local email updates pack, and seal() preserves _news_pack.json atomically
    rl_id = s4["run_local_attachments"][0]["id"]
    del_url = f"/api/submissions/{sid}/news-pack/run-local?id={urllib.parse.quote(rl_id)}"
    st_del, raw_del = svc.call("DELETE", del_url)
    assert st_del == 200 and json.loads(raw_del)["run_local_attachments"] == []
    d5 = json.loads(svc.call("POST", sum_url, ans)[1])["digest"]
    assert svc.call("POST", sub_url, {"answers": ans, "digest": d4})[0] == 400
    assert svc.call("POST", sub_url, {"answers": ans, "digest": d5})[0] == 200


def test_run_local_security_authz_and_missing_signal_db(svc: _Svc) -> None:
    sid = svc.new()
    st_p, raw_p = svc.call(
        "POST",
        f"/api/submissions/{sid}/news-pack/preview",
        {"issuer": _issuer_payload(), "as_of": "2026-12-01", "lookback_preset": "1Y"},
    )
    assert st_p == 200
    p = json.loads(raw_p)
    assert p["signal_db_available"] is False
    assert p["signal_db_warning"] == np.SIGNAL_DB_UNAVAILABLE_WARNING

    rl_base = f"/api/submissions/{sid}/news-pack/run-local"
    assert svc.call("POST", f"{rl_base}?name=a.msg", b"OLE2")[0] == 400
    assert svc.raw_head(
        "POST", f"{rl_base}?name=big.json", np.MAX_RUN_LOCAL_ENVELOPE_BYTES + 10
    ).startswith(b"HTTP/1.0 413")
    assert svc.call("POST", f"{rl_base}?name=mnpi.eml", _eml(body="Confidential MNPI"))[0] == 400

    big_eml = _eml(fa="a@spglobal.com", body="Northbridge note. " + ("X" * 70_000))
    st_ok, raw_ok = svc.call("POST", f"{rl_base}?name=sp_96k.json", _env(big_eml))
    assert st_ok == 200, raw_ok
    assert len(json.loads(raw_ok)["run_local_attachments"]) == 1
    assert not (svc.root / "signal" / "signal.db").exists()

    for method, action in (
        ("POST", "preview"),
        ("POST", "selection"),
        ("POST", "run-local"),
        ("DELETE", "run-local"),
    ):
        assert service.requires_preparer(method, f"/api/submissions/{sid}/news-pack/{action}")
    assert not service.requires_preparer("GET", f"/api/submissions/{sid}/news-pack/preview")
    assert (
        svc.call(
            "POST",
            f"/api/submissions/{sid}/news-pack/preview",
            {"issuer": _issuer_payload(), "as_of": "2026-12-01"},
            origin="http://evil.example",
        )[0]
        == 403
    )
    assert (
        svc.call(
            "POST",
            "/api/submissions/" + ("0" * 32) + "/news-pack/preview",
            {"issuer": _issuer_payload(), "as_of": "2026-12-01"},
        )[0]
        == 404
    )

    lay = layout(svc.root)
    files = submissions.files_folder(lay, sid)
    (files / "_news_pack.json").unlink()
    outside = svc.root / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    (files / "_news_pack.json").symlink_to(outside)
    with pytest.raises(submissions.Refused):
        submissions.folder_digest(files, submissions.validated(_answers_for()))


def test_module_task_inputs_isolates_non_cpnews_and_reacts_to_revocation() -> None:
    with tempfile.TemporaryDirectory(prefix="np", dir="/tmp") as short:
        tmp_path = Path(short)
        sig_root = tmp_path / "app"
        ids, _ = _seed_two_stories(sig_root)
        lay = ensure_layout(sig_root)
        pv = np.preview_news_pack(sig_root, ENT, AS_OF)
        loc = np.parse_run_local_email(_eml(body="Project Falcon private draft"), filename="f.eml")
        sealed = np.build_sealed_news_pack(pv, run_local_attachments=[loc])

        sources = {"annual.txt": b"Annual.", np.NEWS_PACK_SEALED_NAME: sealed}
        instructions = {"CP-0": b"I0", "CP-DR": b"IDR", "CP-NEWS": b"INEWS"}
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "annual.txt").write_bytes(b"Annual.")
        (src_dir / "_news_pack.json").write_bytes(sealed)
        ctx_path = tmp_path / "context.json"
        ctx_path.write_text(json.dumps(_answers_for()["context"]), encoding="utf-8")
        prepared = cpos_launch.prepare(
            ctx_path,
            src_dir,
            tmp_path / "run_out",
            config="sol-medium",
            cap="30",
            signal_root=sig_root,
        )
        producers = {**dependencies(prepared.ordered), "CP-NEWS": set()}
        accepted = {m: b"M" for m in prepared.ordered}

        for mod in ("CP-0", "CP-DR"):
            built = submissions._module_task_inputs_with_signal(
                prepared, mod, (sources, instructions), (accepted, producers), sig_root
            )
            assert built is not None and set(built[0]) == {"annual.txt"}

        b1 = submissions._module_task_inputs_with_signal(
            prepared, "CP-NEWS", (sources, instructions), (accepted, producers), sig_root
        )
        assert b1 is not None
        assert set(b1[0]) == {"annual.txt", np.NEWS_PACK_VIEW_NAME}
        fp1 = b1[2]
        assert PORTAL.encode() not in b1[0][np.NEWS_PACK_VIEW_NAME]

        with closing(sqlite3.connect(sig_root / "signal" / "signal.db")) as db, db:
            db.execute("UPDATE sources SET ai_permitted=0, ai_epoch=2 WHERE id=?", (ids["v1"],))
        b2 = submissions._module_task_inputs_with_signal(
            prepared, "CP-NEWS", (sources, instructions), (accepted, producers), sig_root
        )
        assert b2 is not None and b2[2] != fp1
        view2 = json.loads(b2[0][np.NEWS_PACK_VIEW_NAME].decode("utf-8"))
        assert view2["omitted_counts"] == {"vendor_ai_disabled": 1}
        assert {it["title"] for it in view2["items"]} == {"NBH RSS", "NBH Update"}
        assert lay.root == sig_root.resolve()


def _query() -> dict[str, Any]:
    return {
        "issuer": f" {ENT.canonical_name} ",
        "as_of": AS_OF.isoformat(),
        "aliases": list(ENT.aliases),
        "ticker": ENT.tickers[0],
        "cik": "123",
    }


@pytest.fixture
def handler_svc(root: Path) -> Iterator[_Svc]:
    watcher = Scheduler(settings(root))

    class InProcess(_Svc):
        def call(
            self,
            method: str,
            path: str,
            body: bytes | dict[str, Any] | None = None,
            *,
            origin: str | None = "",
            headers: dict[str, str] | None = None,
        ) -> tuple[int, bytes]:
            raw = json.dumps(body).encode() if isinstance(body, dict) else (body or b"")
            handler = object.__new__(service.Handler)
            handler.server = self.server
            handler.rfile = io.BytesIO(raw)
            handler.headers = Message()
            handler.headers["Content-Length"] = str(len(raw))
            handler.headers["X-Shown-Cap"] = "30"
            for name, value in (headers or {}).items():
                handler.headers[name] = value
            route = {"POST": handler._post, "DELETE": handler._delete}[method]
            with pytest.raises(Reply) as reply:
                route(urllib.parse.urlsplit(path))
            return reply.value.status, json.dumps(reply.value.body).encode()

    server = SimpleNamespace(scheduler=watcher, server_address=("unused", 0))
    try:
        yield InProcess(watcher, server, root)
    finally:
        watcher.close()


@pytest.mark.parametrize(
    ("issuer", "siblings", "expected_fields"),
    [
        ("northbridge-holdings", {}, ["canonical_name"]),
        ("northbridge_holdings", {}, ["canonical_name"]),
        ("nbh", {"issuer_name": "Northbridge Holdings"}, ["canonical_name"]),
        (
            "nbh",
            {
                "canonical_name": "Northbridge Holdings",
                "aliases": ["Northbridge"],
                "tickers": ["TLB"],
            },
            ["aliases", "canonical_name", "tickers"],
        ),
    ],
)
def test_preview_grounds_string_issuer(
    handler_svc: _Svc, issuer: str, siblings: dict[str, Any], expected_fields: list[str]
) -> None:
    svc = handler_svc
    title = "Northbridge Holdings launches EUR 450m TLB"
    _seed(svc.root, [f"n1|news|https://ft.com/rss|approved|1|1|{P_IN}|{title}|Open summary|"])
    sid = svc.new()
    status, raw = svc.call(
        "POST",
        f"/api/submissions/{sid}/news-pack/preview",
        {"issuer": issuer, "as_of": AS_OF.isoformat(), **siblings},
    )
    assert status == 200, raw
    (story,) = json.loads(raw)["items"]
    assert story["title"] == title
    assert story["matched_fields"] == expected_fields


def test_selection_preserves_sibling_issuer_id(handler_svc: _Svc) -> None:
    svc = handler_svc
    sid = svc.new()
    status, raw = svc.call(
        "POST",
        f"/api/submissions/{sid}/news-pack/selection",
        {"issuer": "Northbridge Holdings Ltd", "issuer_id": "nbh", "as_of": AS_OF.isoformat()},
    )
    assert status == 200, raw
    sealed = (submissions.files_folder(layout(svc.root), sid) / "_news_pack.json").read_bytes()
    pack = json.loads(sealed)
    assert pack["issuer_id"] == pack["issuer_entity"]["issuer_id"] == "nbh"
    run = Run(
        run_id="r1",
        issuer_id="nbh",
        issuer_name="Northbridge Holdings Ltd",
        as_of=AS_OF,
        case_kind="public",
    )
    cpos_launch._validate_news_pack_for_run(sealed, run)


def test_same_date_news_pack_keeps_its_utc_window_after_sealing(handler_svc: _Svc) -> None:
    svc = handler_svc
    _seed(
        svc.root,
        [
            f"today|news|https://ft.com/today|approved|1|1|{P_FRAC}|NBH same day|News|",
            "yday|news|https://ft.com/yday|approved|1|1|2026-11-30T23:59:59Z|NBH yesterday|News|",
        ],
    )
    day = AS_OF.isoformat()
    sid = svc.new()
    path = f"/api/submissions/{sid}/news-pack"
    request = {
        "issuer": _issuer_payload(),
        "as_of": day,
        "lookback_preset": "since_prior_run",
        "prior_as_of": day,
    }
    for action in ("preview", "selection", "run-local?name=a.eml"):
        body = _eml() if action.startswith("run-local") else request
        status, raw = svc.call("POST", f"{path}/{action}", body)
        assert status == 200, raw
        state = json.loads(raw)
        assert (state["window_from"], state["window_to"]) == (day, day)
        assert state["window_disclosure"] == (
            "The prior run has the same as-of date. Includes the full UTC day."
        )
        assert [item["title"] for item in state["items"]] == ["NBH same day"]


def test_preview_matches_both_slug_spellings(handler_svc: _Svc) -> None:
    svc = handler_svc
    titles = (
        "T-Mobile announces results",
        "T Mobile announces results",
        "Northbridge Holdings launches TLB",
    )
    _seed(
        svc.root,
        [
            f"n{i}|news|https://ft.com/{i}|approved|1|1|{P_IN}|{title}|Open summary|"
            for i, title in enumerate(titles)
        ],
    )
    url = f"/api/submissions/{svc.new()}/news-pack/preview"
    for issuer, expected in (
        ("t-mobile", {titles[0]: ["aliases"], titles[1]: ["canonical_name"]}),
        ("northbridge-holdings", {titles[2]: ["canonical_name"]}),
    ):
        status, raw = svc.call("POST", url, {"issuer": issuer, "as_of": AS_OF.isoformat()})
        assert status == 200, raw
        assert {
            item["title"]: item["matched_fields"] for item in json.loads(raw)["items"]
        } == expected


def test_attachment_rejects_replacement_store_selection(handler_svc: _Svc) -> None:
    svc = handler_svc
    row = f"n1|news|https://ft.com/rss|approved|1|1|{P_IN}"
    _, original_store = _seed(svc.root, [f"{row}|NBH original|Open summary|"])
    sid = svc.new()
    (original,) = _save_sel(svc, sid)["items"]
    assert original["selected"] is True

    replacement = svc.root / "replacement"
    _, replacement_store = _seed(replacement, [f"{row}|NBH replacement|Open summary|"])
    assert original_store != replacement_store
    shutil.rmtree(svc.root / "signal")
    (replacement / "signal").rename(svc.root / "signal")

    status, raw = svc.call("POST", f"/api/submissions/{sid}/news-pack/run-local?name=a.eml", _eml())
    assert status == 200, raw
    (item,) = json.loads(raw)["items"]
    assert item["title"] == "NBH replacement" and item["item_id"] == original["item_id"]
    assert item["selected"] is False


def test_attachment_state_respects_sealed_selection(handler_svc: _Svc) -> None:
    svc = handler_svc
    _seed_two_stories(svc.root)
    sid = svc.new()
    _save_sel(svc, sid)
    with closing(sqlite3.connect(svc.root / "signal" / "signal.db")) as db, db:
        db.execute("UPDATE sources SET ai_permitted=0, ai_epoch=2 WHERE id=1")
        db.execute(
            "INSERT INTO stories(source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,fetch_eligible) VALUES(2,'Northbridge late',"
            "'https://ft.com/late','late','late',?,?, 'Late',1)",
            (P_FRAC, P_FRAC),
        )
    status, raw = svc.call("POST", f"/api/submissions/{sid}/news-pack/run-local?name=a.eml", _eml())
    assert status == 200, raw
    state = json.loads(raw)
    assert len(state["run_local_attachments"]) == 1
    selected = {item["title"]: item["selected"] for item in state["items"]}
    assert selected == {"NBH RSS": True, "NBH cut": False, "Northbridge late": False}


def test_preview_marks_attached_email_after_as_of(handler_svc: _Svc) -> None:
    svc = handler_svc
    sid = svc.new()
    base = f"/api/submissions/{sid}/news-pack"
    _save_sel(svc, sid)
    eml = _eml().replace(b"Tue, 01 Dec 2026 10:00:00 +0000", b"Wed, 02 Dec 2026 10:00:00 +0000")
    status, raw = svc.call("POST", f"{base}/run-local?name=future.eml", eml)
    assert status == 200, raw
    (attachment,) = json.loads(raw)["run_local_attachments"]
    assert attachment["excluded_reason"] == "run_local_after_as_of"

    status, raw = svc.call("POST", f"{base}/preview", _query())
    assert status == 200, raw
    assert json.loads(raw)["run_local_attachments"] == [attachment]

    status, raw = svc.call("POST", f"{base}/preview", {**_query(), "as_of": "2026-12-02"})
    assert status == 200, raw
    (eligible,) = json.loads(raw)["run_local_attachments"]
    assert "excluded_reason" not in eligible


@pytest.mark.parametrize("date_header", [b"", b"Date: not-a-real-date\r\n"])
def test_preview_marks_undated_email(handler_svc: _Svc, date_header: bytes) -> None:
    sid = handler_svc.new()
    base = f"/api/submissions/{sid}/news-pack"
    _save_sel(handler_svc, sid)
    eml = _eml().replace(b"Date: Tue, 01 Dec 2026 10:00:00 +0000\r\n", date_header)
    status, raw = handler_svc.call("POST", f"{base}/run-local?name=undated.eml", eml)
    assert status == 200, raw

    status, raw = handler_svc.call("POST", f"{base}/preview", _query())
    assert status == 200, raw
    (attachment,) = json.loads(raw)["run_local_attachments"]
    assert attachment["excluded_reason"] == "run_local_undated"


def test_wire_contract_and_live_attachment_state(handler_svc: _Svc) -> None:
    svc = handler_svc
    ids, _ = _seed_two_stories(svc.root)
    sid = svc.new()
    base = f"/api/submissions/{sid}/news-pack"
    status, raw = svc.call("POST", f"{base}/preview", _query())
    assert status == 200, raw
    items = {item["title"]: item for item in json.loads(raw)["items"]}
    vendor = items["NBH cut"]
    assert vendor["shared_excerpt_permitted"] is True and vendor["selected"] is True
    item_id = vendor["item_id"]
    status, raw = svc.call(
        "POST", f"{base}/selection", {**_query(), "deselected_item_ids": [item_id]}
    )
    assert status == 200, raw
    selected = {item["item_id"]: item["selected"] for item in json.loads(raw)["items"]}
    assert selected == {item_id: False, items["NBH RSS"]["item_id"]: True}

    with closing(sqlite3.connect(svc.root / "signal" / "signal.db")) as db, db:
        db.execute(
            "UPDATE sources SET shared_excerpt_permitted=0, excerpt_epoch=2 WHERE id=?",
            (ids["v1"],),
        )
    status, raw = svc.call("POST", f"{base}/run-local?name=a.eml", _eml())
    assert status == 200, raw
    state = json.loads(raw)
    matches = {item["item_id"]: item for item in state["items"]}
    assert matches[item_id]["selected"] is False and matches[item_id]["summary"] == ""
    assert matches[item_id]["shared_excerpt_permitted"] is False
    (attachment,) = state["run_local_attachments"]
    assert attachment["sender_domain"] == "client.local"

    folder = submissions.files_folder(layout(svc.root), sid).parent
    (folder / ".news_pack_preview.json").unlink()
    status, raw = svc.call("DELETE", f"{base}/run-local?id={attachment['item_id']}")
    assert status == 200, raw
    state = json.loads(raw)
    assert state["signal_db_available"] is True and state["run_local_attachments"] == []
    assert {item["item_id"]: item["selected"] for item in state["items"]} == selected

    (svc.root / "signal" / "signal.db").unlink()
    status, raw = svc.call("POST", f"{base}/run-local?name=a.eml", _eml())
    assert status == 200, raw
    state = json.loads(raw)
    assert state["signal_db_available"] is False and state["items"] == []
    assert state["signal_db_warning"] == np.SIGNAL_DB_UNAVAILABLE_WARNING


def test_news_pack_owner_checked_before_signal_query(
    handler_svc: _Svc, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = handler_svc
    owner = submissions.RunActor(10, "Ana L")
    actor = owner
    monkeypatch.setattr(service.Handler, "run_actor", lambda _handler: actor)
    sid = svc.new()
    root = f"/api/submissions/{sid}"
    good = {**_query(), "issuer": _issuer_payload()}
    assert svc.call("POST", f"{root}/news-pack/selection", good)[0] == 200
    actor = submissions.RunActor(20, "Joe M")

    def unexpected_query(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Signal queried before checking draft access")

    monkeypatch.setattr(submissions, "preview_news_pack", unexpected_query)
    for method, path, body in (
        ("POST", "news-pack/preview", good),
        ("POST", "news-pack/selection", good),
        ("POST", "news-pack/run-local?name=a.eml", _eml()),
        ("DELETE", "news-pack/run-local?id=missing", None),
        ("POST", "files?name=annual.txt", b"Annual."),
        ("POST", "summary", _answers_for()),
        ("POST", "submit", {"answers": _answers_for(), "digest": "wrong"}),
    ):
        assert svc.call(method, f"{root}/{path}", body)[0] == 403
    actor = owner
    assert svc.call("POST", f"{root}/files?name=annual.txt", b"Annual.")[0] == 200


@pytest.mark.parametrize("action", ["preview", "selection"])
def test_news_pack_refuses_missing_or_sealed_draft_before_query(
    root: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    lay = ensure_layout(root)
    endpoint = {
        "preview": submissions.preview_submission_news_pack,
        "selection": submissions.save_submission_news_pack,
    }[action]
    body = {**_query(), "issuer": _issuer_payload()}

    def unexpected_query(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Signal queried before checking draft state")

    monkeypatch.setattr(submissions, "preview_news_pack", unexpected_query)
    with pytest.raises(submissions.Refused, match="unknown submission"):
        endpoint(lay, "0" * 32, body)
    sid = submissions.new(lay)
    submissions.seal(lay, sid)
    with pytest.raises(submissions.Refused, match="submitted"):
        endpoint(lay, sid, body)


def test_news_pack_storage_limits(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lay = ensure_layout(root)
    sid = submissions.new(lay)
    files = submissions.files_folder(lay, sid)
    pack = files / "_news_pack.json"
    cache = files.parent / ".news_pack_preview.json"
    query = {**_query(), "issuer": _issuer_payload()}
    with monkeypatch.context() as patch:
        patch.setattr(submissions, "MAX_STORE", 1)
        with pytest.raises(submissions.Refused, match="storage"):
            submissions.preview_submission_news_pack(lay, sid, query)
        assert not cache.exists()
        with pytest.raises(submissions.Refused, match="storage"):
            submissions.save_submission_news_pack(lay, sid, query)
        assert not pack.exists()
    with monkeypatch.context() as patch:
        patch.setattr(submissions, "MAX_TOTAL", 1)
        with pytest.raises(submissions.Refused, match="in total"):
            submissions.preview_submission_news_pack(lay, sid, query)
        assert not cache.exists()
    query["issuer"]["aliases"] = ["x" * (64 * 1024)]
    with pytest.raises(submissions.Refused, match="cache size limit"):
        submissions.preview_submission_news_pack(lay, sid, query)
    assert not cache.exists()


@pytest.mark.parametrize("mode", ["saved", "preview_first", "previous_day", "no_prior"])
def test_same_day_bounds_survive_run_local_email(mode: str, root: Path) -> None:
    as_of = date(2026, 12, 7)
    disclosure = "The prior run has the same as-of date. Includes the full UTC day."
    email = (
        b"From: credit@research.example\r\nSubject: Northbridge update\r\n"
        b"Date: Mon, 07 Dec 2026 09:30:00 +0000\r\n\r\nPublic earnings announcement.\r\n"
    )
    lay = ensure_layout(root / mode)
    _seed(
        lay.root,
        [
            (
                "n1|news|https://ft.com/prior|approved|1|1|2026-12-07T00:59:59+01:00|"
                "Northbridge prior UTC day|Public earnings.|"
            ),
            (
                "n2|news|https://ft.com/same|approved|1|1|2026-12-07T23:59:59.750000Z|"
                "Northbridge same UTC day|Public earnings.|"
            ),
        ],
    )
    sid = submissions.new(lay, submissions.RunActor(1, "Ana L"))
    prior = date(2026, 12, 6) if mode == "previous_day" else as_of
    query = {
        "issuer": _issuer_payload(),
        "lookback_preset": "since_prior_run",
        "as_of": as_of.isoformat(),
    }
    if mode != "no_prior":
        query["prior_as_of"] = prior.isoformat()
    actor = submissions.RunActor(1, "Ana L")
    initial = submissions.preview_submission_news_pack(lay, sid, query, actor)
    if mode != "preview_first":
        initial = submissions.save_submission_news_pack(lay, sid, query, actor)
    after = submissions.add_submission_news_pack_email(lay, sid, "update.eml", email, actor)
    pack = json.loads((submissions.files_folder(lay, sid) / "_news_pack.json").read_bytes())

    expected = (
        (
            "2025-12-07",
            as_of.isoformat(),
            "Trailing 1Y",
            "No eligible prior run — defaulted to Trailing 1Y",
            [("Northbridge same UTC day", True), ("Northbridge prior UTC day", True)],
        )
        if mode == "no_prior"
        else (
            as_of.isoformat(),
            as_of.isoformat(),
            f"Since {prior.isoformat()}",
            None if mode == "previous_day" else disclosure,
            [("Northbridge same UTC day", True)],
        )
    )
    for state in (initial, after):
        actual = (
            state["window_from"],
            state["window_to"],
            state["window_label"],
            state["window_disclosure"],
            [(item["title"], item["selected"]) for item in state["items"]],
        )
        assert actual == expected
    stored = (
        pack["window_from"],
        pack["window_to"],
        pack["window_label"],
        pack["window_disclosure"],
        [(item["title"], True) for item in pack["selected_items"]],
    )
    assert stored == expected


def test_absent_optional_disclosure_preserves_selection_on_attachment(root: Path) -> None:
    as_of = "2026-12-07"
    story_date = "2026-12-07T18:00:00Z"
    titles = (
        "Northbridge initially selected",
        "Northbridge unchecked",
        "Northbridge later archive addition",
    )
    _seed(
        root,
        [
            (
                f"n1|news|https://ft.com/selected|approved|1|1|{story_date}|"
                f"{titles[0]}|Public earnings.|"
            ),
            (
                f"n2|news|https://ft.com/unchecked|approved|1|1|{story_date}|"
                f"{titles[1]}|Public earnings.|"
            ),
        ],
    )
    lay = ensure_layout(root)
    sid = submissions.new(lay, submissions.RunActor(1, "Ana L"))
    actor = submissions.RunActor(1, "Ana L")
    query = {
        "issuer": _issuer_payload(),
        "lookback_preset": "since_prior_run",
        "as_of": as_of,
        "prior_as_of": "2026-12-06",
    }
    preview = submissions.preview_submission_news_pack(lay, sid, query, actor)
    unchecked_id = next(item["item_id"] for item in preview["items"] if item["title"] == titles[1])
    submissions.save_submission_news_pack(
        lay, sid, {**query, "deselected_item_ids": [unchecked_id]}, actor
    )
    pack_path = submissions.files_folder(lay, sid) / "_news_pack.json"
    pack = json.loads(pack_path.read_bytes())
    pack.pop("window_disclosure")
    pack_raw = json.dumps(pack, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
    pack_path.write_text(pack_raw, encoding="utf-8")
    original = np.load_sealed_news_pack(pack_raw.encode())
    assert "window_disclosure" not in original
    with closing(store.open_db(lay.root)) as db, db:
        link = "https://ft.com/later"
        db.execute(
            "INSERT INTO stories(source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,fetch_eligible) VALUES(1,?,?,?,?,?,?,?,1)",
            (titles[2], link, link, titles[2], story_date, as_of, "Public earnings."),
        )

    email = _eml(fa="credit@research.example", subj="Northbridge update")
    updated = submissions.add_submission_news_pack_email(lay, sid, "update.eml", email, actor)
    assert (
        updated["window_from"],
        updated["window_to"],
        updated["window_label"],
        updated["window_disclosure"],
    ) == (as_of, as_of, "Since 2026-12-06", None)
    assert {item["title"]: item["selected"] for item in updated["items"]} == {
        titles[0]: True,
        titles[1]: False,
        titles[2]: False,
    }
    stored = np.load_sealed_news_pack(pack_path.read_bytes())
    assert stored["selected_items"] == original["selected_items"]
    assert stored["deselected_item_ids"] == [unchecked_id]
    (attachment,) = updated["run_local_attachments"]
    removed = submissions.delete_submission_news_pack_email(lay, sid, attachment["id"], actor)
    assert removed["run_local_attachments"] == []
    assert pack_path.read_text(encoding="utf-8") == pack_raw


def test_failed_attachment_update_preserves_pack(root: Path) -> None:
    lay = ensure_layout(root)
    sid = submissions.new(lay)
    pack = submissions.files_folder(lay, sid) / "_news_pack.json"
    query = {**_query(), "issuer": _issuer_payload()}
    raw = _eml()
    item = np.parse_run_local_email(raw, filename="a.eml")
    submissions.save_submission_news_pack(lay, sid, {**query, "deselected_item_ids": [item.id]})
    before = pack.read_bytes()
    with pytest.raises(submissions.Refused, match="deselected"):
        submissions.add_submission_news_pack_email(lay, sid, "a.eml", raw)
    assert pack.read_bytes() == before


def test_carry_refuses_reserved_parent(root: Path) -> None:
    lay = ensure_layout(root)
    source = root / "prior"
    bad = source / "_news_pack.json"
    bad.mkdir(parents=True)
    (bad / "report.txt").write_text("Issuer report.", encoding="utf-8")
    sid = submissions.new(lay)
    with pytest.raises(submissions.Refused, match="News Pack"):
        submissions.carry(lay, sid, source)
    assert list(submissions.files_folder(lay, sid).iterdir()) == []
