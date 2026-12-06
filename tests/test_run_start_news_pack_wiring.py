"""Tests for S2.1b News Pack submission guards, REST endpoints, and resume fingerprints."""

from __future__ import annotations

import io
import json
import socket
import sqlite3
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from inbox_fixtures import CONTEXT, layout, pump, settings
from test_run_start_news_pack import AS_OF, ENT, P_IN, PORTAL, VE, _eml, _env, _seed

from deploy_vii.registry import dependencies
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.runs import load_all
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.intel import news_pack as np
from deploy_workflow.owners import cpos_launch
from deploy_workflow.run_start import service, submissions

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
            with urllib.request.urlopen(req, timeout=20) as resp:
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
        submissions.folder_digest(files, _answers_for())  # type: ignore[arg-type]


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
