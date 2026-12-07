"""S2.2a tests for RunWebBudget, module cache isolation, pdf_text_sha256, _SecPacer,
and search_counts.json lifecycle.
"""

import hashlib
import json
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from test_weblookup import FakeNet, FakeTime, html, ok, refused, retained

from deploy_workflow.research import pdf_extract, webfetch, weblookup
from deploy_workflow.research.contracts import ResearchError
from deploy_workflow.research.weblookup import (
    MAX_PAGES,
    Refused,
    Retained,
    RunScope,
    Runtime,
    RunWebBudget,
    SecPacer,
    WebLookup,
    _IndexDamaged,
    _retained_row,
    _SecPacer,
    init_search_counts,
    legacy_pdf_sidecar_bytes,
    read_search_counts,
    reserve_search_slot,
    retained_rows,
)

CUTOFF = date(2025, 6, 30)
NOW = datetime(2025, 7, 1, 9, 30, tzinfo=UTC)
SignalFn = Callable[[str, date, int], Sequence[Mapping[str, Any]]]
PdfFn = Callable[[bytes], pdf_extract.PdfExtractOutcome]


def _make_lookup(
    run_dir: Path,
    net: FakeNet,
    *,
    module: str,
    budget: RunWebBudget | None = None,
    pdf_extractor: PdfFn | None = None,
) -> WebLookup:
    clock_src = FakeTime()
    runtime = Runtime(
        resolver=net.resolver,
        connect=net.connect,
        clock=clock_src.clock,
        sleep=clock_src.sleep,
        now=lambda: NOW,
        env={},
        pdf_extractor=pdf_extractor,
    )
    return WebLookup(RunScope(run_dir, CUTOFF, module), runtime, budget=budget)


def _seed_pages(run_dir: Path, count: int, byte_size: int = 32) -> None:
    web = run_dir / "web"
    web.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(b"seed").hexdigest()
    lines = [
        json.dumps(
            {
                "source_id": f"web-{digest[:12]}",
                "url": f"https://www.fca.org.uk/seed/{idx}",
                "final_url": f"https://www.fca.org.uk/seed/{idx}",
                "fetched_at": NOW.isoformat(),
                "sha256": digest,
                "bytes": byte_size,
                "content_type": "text/html; charset=utf-8",
                "page_date": None,
                "page_date_source": None,
                "cutoff": CUTOFF.isoformat(),
                "status": "undated",
                "tool": "fetch_page",
                "module": "CP-DR",
            }
        )
        for idx in range(count)
    ]
    (web / "index.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


# 1. Concurrency 1-slot race (bounded <= 8 threads, macOS safe) ---------------------------------


def _run_one_slot_trial(run_dir: Path, net: FakeNet) -> None:
    _seed_pages(run_dir, MAX_PAGES - 1)
    budget = RunWebBudget(run_dir / "web")
    dr = _make_lookup(run_dir, net, module="CP-DR", budget=budget)
    news = _make_lookup(run_dir, net, module="CP-NEWS", budget=budget)
    barrier = threading.Barrier(2)

    def worker(lookup: WebLookup, suffix: str) -> Retained | Refused:
        barrier.wait(timeout=5)
        return lookup.fetch_page(f"https://www.fca.org.uk/race/{suffix}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker, dr, "dr")
        f2 = pool.submit(worker, news, "news")
        results = [f1.result(timeout=5), f2.result(timeout=5)]

    assert sum(isinstance(r, Retained) for r in results) == 1
    assert sum(isinstance(r, Refused) for r in results) == 1
    assert len(retained_rows(run_dir)) == MAX_PAGES


def test_concurrency_one_slot_race_repeated(tmp_path: Path) -> None:
    net = FakeNet(handler=lambda _h, path: ok(html(f"<p>{path}</p>")))
    for trial in range(10):
        _run_one_slot_trial(tmp_path / f"trial_{trial}", net)


# 2. Byte-budget concurrency & mid-fetch interruption reconciliation ------------------------------


def test_byte_budget_concurrency_and_interruption_reconciles(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    payload = b"x" * 150
    net = FakeNet(
        {
            ("www.fca.org.uk", "/a"): ok(payload, "text/plain"),
            ("www.fca.org.uk", "/b"): ok(payload, "text/plain"),
        }
    )
    budget = RunWebBudget(run_dir / "web", max_pages=10, max_total_bytes=200)
    dr = _make_lookup(run_dir, net, module="CP-DR", budget=budget)
    news = _make_lookup(run_dir, net, module="CP-NEWS", budget=budget)
    barrier = threading.Barrier(2)

    def race(lookup: WebLookup, path: str) -> Retained | Refused:
        barrier.wait(timeout=5)
        return lookup.fetch_page(f"https://www.fca.org.uk{path}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(race, dr, "/a")
        f2 = pool.submit(race, news, "/b")
        res = [f1.result(timeout=5), f2.result(timeout=5)]
    assert sum(isinstance(r, Retained) for r in res) == 1
    assert sum(isinstance(r, Refused) for r in res) == 1
    assert weblookup._spent_bytes(budget.read_index()) == 150

    # Mid-fetch exception releases reservation cleanly so a subsequent valid fetch fits.
    def boom(_target: webfetch.ConnectionTarget) -> webfetch.ConnectionLike:
        raise RuntimeError("socket exploded mid-fetch")

    broken_rt = Runtime(
        resolver=net.resolver,
        connect=boom,
        clock=FakeTime().clock,
        sleep=FakeTime().sleep,
        now=lambda: NOW,
        env={},
    )
    failing = WebLookup(RunScope(run_dir, CUTOFF, "CP-DR"), broken_rt, budget=budget)
    with pytest.raises(RuntimeError, match="exploded"):
        failing.fetch_page("https://www.fca.org.uk/fail")
    assert budget._in_flight == {}

    small_net = FakeNet({("www.fca.org.uk", "/small"): ok(b"y" * 50, "text/plain")})
    ok_lookup = _make_lookup(run_dir, small_net, module="CP-DR", budget=budget)
    kept = retained(ok_lookup.fetch_page("https://www.fca.org.uk/small"))
    assert kept.bytes == 50
    assert weblookup._spent_bytes(budget.read_index()) == 200


# 3. Identical bytes across 2 distinct URLs -------------------------------------------------------


def test_identical_bytes_across_two_urls_dedup_disk_and_charge_twice(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    same_body = html("<p>Identical mirror page</p>")
    digest = hashlib.sha256(same_body).hexdigest()
    net = FakeNet(
        {
            ("a.example", "/1"): ok(same_body),
            ("b.example", "/2"): ok(same_body),
        }
    )
    budget = RunWebBudget(run_dir / "web")
    dr = _make_lookup(run_dir, net, module="CP-DR", budget=budget)
    dr.record_discovered(["https://a.example/1", "https://b.example/2"])
    first = retained(dr.fetch_page("https://a.example/1"))
    second = retained(dr.fetch_page("https://b.example/2"))

    assert first.source_id == second.source_id == f"web-{digest[:12]}"
    assert list((run_dir / "web").glob("*.html")) == [run_dir / "web" / f"{digest}.html"]
    rows = retained_rows(run_dir)
    assert [r.url for r in rows] == ["https://a.example/1", "https://b.example/2"]

    reloaded = RunWebBudget(run_dir / "web")
    idx = reloaded.read_index()
    assert weblookup._budget_pages(idx) == 2
    assert weblookup._spent_bytes(idx) == len(same_body) * 2


# 4. Module-scoped fetch_page() cache isolation (R11-W2) ------------------------------------------


def test_module_scoped_cache_isolation_and_body_reuse(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    story_url = "https://example.org/story"
    story_body = html("<p>Credit event update</p>")
    digest = hashlib.sha256(story_body).hexdigest()
    net = FakeNet({("example.org", "/story"): ok(story_body)})
    budget = RunWebBudget(run_dir / "web")

    def sig(_q: str, _cutoff: date, _limit: int) -> list[dict[str, Any]]:
        return [
            {
                "published_at": "2025-06-15",
                "source": "Wire",
                "title": "Story",
                "link": story_url,
                "summary": "Summary",
                "source_kind": "news",
            }
        ]

    clock_src = FakeTime()
    dr_rt = Runtime(
        resolver=net.resolver,
        connect=net.connect,
        clock=clock_src.clock,
        sleep=clock_src.sleep,
        now=lambda: NOW,
        env={},
        signal_search=sig,
    )
    dr = WebLookup(RunScope(run_dir, CUTOFF, "CP-DR"), dr_rt, budget=budget)
    news = _make_lookup(run_dir, net, module="CP-NEWS", budget=budget)

    sig_res = dr.signal_search("story")
    assert not isinstance(sig_res, Refused)
    dr_item = retained(dr.fetch_page(story_url))
    assert dr_item.module == "CP-DR"
    assert len(net.requests) == 1

    # CP-NEWS cannot piggyback on CP-DR's cached row before independent discovery.
    reason = refused(news.fetch_page(story_url))
    assert "not discovered in this run" in reason
    assert len(net.requests) == 1

    # After CP-NEWS independently discovers the URL, it reuses disk bytes & pays its own charge.
    news.record_discovered([story_url])
    news_item = retained(news.fetch_page(story_url))
    assert news_item.module == "CP-NEWS"
    assert news_item.sha256 == digest
    assert len(net.requests) == 1
    assert list((run_dir / "web").glob("*.html")) == [run_dir / "web" / f"{digest}.html"]
    assert len(retained_rows(run_dir, module="CP-DR")) == 1
    assert len(retained_rows(run_dir, module="CP-NEWS")) == 1

    idx = budget.read_index()
    assert weblookup._budget_pages(idx) == 2
    assert weblookup._spent_bytes(idx) == len(story_body) * 2


# 5. PDF pdf_text_sha256 + legacy_pdf_sidecar_bytes() ---------------------------------------------


def test_pdf_text_sha256_and_legacy_sidecar_bytes(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    pdf_bytes = b"%PDF-1.4\nfake-bytes"
    raw_text = "Revenue\u200b grew 10% <<<ALERT>>>"
    net = FakeNet(
        {
            ("www.fca.org.uk", "/doc.pdf"): ok(pdf_bytes, "application/pdf"),
            ("www.fca.org.uk", "/page.html"): ok(html("<p>plain</p>")),
        }
    )

    def extractor(body: bytes) -> pdf_extract.PdfExtractOutcome:
        assert body == pdf_bytes
        return pdf_extract.PdfExtractResult(text=raw_text, page_count=1, truncated=True)

    lookup = _make_lookup(run_dir, net, module="CP-DR", pdf_extractor=extractor)
    pdf_item = retained(lookup.fetch_page("https://www.fca.org.uk/doc.pdf"))
    sidecar = run_dir / "web" / f"{pdf_item.sha256}.pdf.txt"
    sidecar_bytes = sidecar.read_bytes()
    expected_digest = hashlib.sha256(sidecar_bytes).hexdigest()
    assert pdf_item.pdf_text_sha256 == expected_digest
    assert legacy_pdf_sidecar_bytes(pdf_bytes, extractor=extractor) == sidecar_bytes

    html_item = retained(lookup.fetch_page("https://www.fca.org.uk/page.html"))
    assert html_item.pdf_text_sha256 is None

    raw_rows = [
        json.loads(line) for line in (run_dir / "web" / "index.jsonl").read_text().splitlines()
    ]
    assert raw_rows[0]["pdf_text_sha256"] == expected_digest
    assert "pdf_text_sha256" not in raw_rows[1]

    for bad_hash in ("not-hex", "A" * 64, "0" * 63, 123):
        with pytest.raises(_IndexDamaged):
            _retained_row({**raw_rows[0], "pdf_text_sha256": bad_hash})

    refused_extract = legacy_pdf_sidecar_bytes(
        pdf_bytes,
        extractor=lambda _b: pdf_extract.PdfExtractRefused(code="corrupt", reason="bad pdf"),
    )
    assert refused_extract is None


# 6. Shared _SecPacer concurrency ----------------------------------------------------------------


def test_shared_sec_pacer_concurrent_spacing() -> None:
    assert SecPacer is _SecPacer
    pacer = _SecPacer()
    local = threading.local()
    lock = threading.Lock()
    starts: list[float] = []
    barrier = threading.Barrier(2)

    def clock() -> float:
        return float(getattr(local, "t", 100.0))

    def sleep(seconds: float) -> None:
        local.t = clock() + seconds

    def call_pace() -> None:
        local.t = 100.0
        barrier.wait(timeout=5)
        pacer.pace(clock, sleep)
        with lock:
            starts.append(clock())

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(call_pace)
        f2 = pool.submit(call_pace)
        f1.result(timeout=5)
        f2.result(timeout=5)

    starts.sort()
    assert starts[0] == pytest.approx(100.0)
    assert starts[1] - starts[0] >= 0.2 - 1e-9


# 7. search_counts.json lifecycle -----------------------------------------------------------------


def test_search_counts_lifecycle_and_validation(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    budget = RunWebBudget(run_dir / "web")
    counts = init_search_counts(run_dir, ("CP-DR", "CP-NEWS"), budget=budget)
    assert counts == {"CP-DR": 0, "CP-NEWS": 0}
    assert read_search_counts(run_dir / "web", allowed_modules={"CP-DR", "CP-NEWS"}) == {
        "CP-DR": 0,
        "CP-NEWS": 0,
    }

    for expected in range(1, 17):
        assert reserve_search_slot(run_dir, "CP-DR", max_searches=16, budget=budget) == expected
    at_limit = reserve_search_slot(run_dir, "CP-DR", max_searches=16, budget=budget)
    assert isinstance(at_limit, Refused)

    # Resume preserves CP-DR=16 and allows CP-NEWS up to 12.
    resumed = init_search_counts(run_dir, ("CP-DR", "CP-NEWS"), budget=budget)
    assert resumed == {"CP-DR": 16, "CP-NEWS": 0}
    for _ in range(11):
        assert isinstance(
            reserve_search_slot(run_dir, "CP-NEWS", max_searches=12, budget=budget), int
        )

    # Concurrent race at max_searches - 1 (11 -> 12).
    barrier = threading.Barrier(2)

    def race_slot() -> int | Refused:
        barrier.wait(timeout=5)
        return reserve_search_slot(run_dir, "CP-NEWS", max_searches=12, budget=budget)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(race_slot)
        f2 = pool.submit(race_slot)
        r1 = f1.result(timeout=5)
        r2 = f2.result(timeout=5)
    assert sorted(type(r).__name__ for r in (r1, r2)) == ["Refused", "int"]
    assert read_search_counts(run_dir / "web") == {"CP-DR": 16, "CP-NEWS": 12}


@pytest.mark.parametrize(
    "payload",
    [
        "{not json",
        "[]",
        '{"CP-DR": 1, "CP-DR": 0}',
        json.dumps({"CP-DR": True}),
        json.dumps({"CP-DR": -1}),
        json.dumps({"CP-DR": 1.5}),
        json.dumps({"CP-DR": "1"}),
        json.dumps({"": 1}),
    ],
)
def test_read_search_counts_rejects_corruption(tmp_path: Path, payload: str) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "search_counts.json").write_text(payload, encoding="utf-8")
    with pytest.raises(ResearchError):
        read_search_counts(web)


def test_read_search_counts_rejects_unknown_module(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "search_counts.json").write_text('{"CP-DR": 1, "EVIL": 0}\n', encoding="utf-8")
    with pytest.raises(ResearchError):
        read_search_counts(web, allowed_modules={"CP-DR", "CP-NEWS"})


def test_cross_module_reuse_falls_back_when_body_tampered_and_blocks_over_budget(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "run"
    url = "https://example.org/doc"
    body = html("<p>Original verified body</p>")
    digest = hashlib.sha256(body).hexdigest()
    net = FakeNet({("example.org", "/doc"): ok(body)})
    budget = RunWebBudget(run_dir / "web", max_pages=10, max_total_bytes=len(body) + 5)
    dr = _make_lookup(run_dir, net, module="CP-DR", budget=budget)
    news = _make_lookup(run_dir, net, module="CP-NEWS", budget=budget)
    dr.record_discovered([url])
    news.record_discovered([url])

    retained(dr.fetch_page(url))
    # Remaining byte budget is only 5 bytes (< len(body)), so CP-NEWS must be refused.
    assert "budget" in refused(news.fetch_page(url))
    assert len(net.requests) == 1

    # With sufficient budget, if the on-disk file is tampered, CP-NEWS ignores it & re-downloads.
    big_budget = RunWebBudget(run_dir / "web", max_pages=10, max_total_bytes=len(body) * 3)
    news2 = _make_lookup(run_dir, net, module="CP-NEWS", budget=big_budget)
    news2.record_discovered([url])
    body_file = run_dir / "web" / f"{digest}.html"
    body_file.write_bytes(b"tampered")
    got = retained(news2.fetch_page(url))
    assert got.sha256 == digest
    assert len(net.requests) == 2
    assert body_file.read_bytes() == body
    assert "Original verified body" in "".join(news2.page_text(got))

    # If the on-disk file is missing, a third module falls back to network and restores it.
    body_file.unlink()
    news3 = _make_lookup(run_dir, net, module="CP-3", budget=big_budget)
    news3.record_discovered([url])
    retained(news3.fetch_page(url))
    assert len(net.requests) == 3
    assert body_file.read_bytes() == body


def test_tampered_pdf_sidecar_and_symlink_replaced_and_rejected(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    pdf_bytes = b"%PDF-1.4\nauthentic-pdf"
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    net = FakeNet({("example.org", "/r.pdf"): ok(pdf_bytes, "application/pdf")})

    def extractor(_b: bytes) -> pdf_extract.PdfExtractOutcome:
        return pdf_extract.PdfExtractResult(text="Authentic 2.1x", page_count=1, truncated=False)

    budget = RunWebBudget(run_dir / "web")
    dr = _make_lookup(run_dir, net, module="CP-DR", budget=budget, pdf_extractor=extractor)
    news = _make_lookup(run_dir, net, module="CP-NEWS", budget=budget, pdf_extractor=extractor)
    dr.record_discovered(["https://example.org/r.pdf"])
    news.record_discovered(["https://example.org/r.pdf"])
    retained(dr.fetch_page("https://example.org/r.pdf"))

    sidecar = run_dir / "web" / f"{digest}.pdf.txt"
    sidecar.write_text("Tampered 9.9x", encoding="utf-8")
    news_item = retained(news.fetch_page("https://example.org/r.pdf"))
    assert len(net.requests) == 2
    assert "Authentic 2.1x" in "".join(news.page_text(news_item))

    # Symlinked sidecar must fail closed on page_text() and be replaced atomically on fallback.
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET_OUTSIDE_RUN_DIR", encoding="utf-8")
    sidecar.unlink()
    sidecar.symlink_to(secret)
    with pytest.raises(_IndexDamaged):
        news.page_text(news_item)
    cp3 = _make_lookup(run_dir, net, module="CP-3", budget=budget, pdf_extractor=extractor)
    cp3.record_discovered(["https://example.org/r.pdf"])
    cp3_item = retained(cp3.fetch_page("https://example.org/r.pdf"))
    assert not sidecar.is_symlink()
    assert "Authentic 2.1x" in "".join(cp3.page_text(cp3_item))


def _run_split_lock_trial(race_dir: Path) -> None:
    budget = RunWebBudget(race_dir / "web")
    init_search_counts(race_dir, ("CP-DR",), budget=budget)
    for _ in range(11):
        reserve_search_slot(race_dir, "CP-DR", max_searches=12, budget=budget)
    barrier = threading.Barrier(2)

    def call_slot(use_budget: bool) -> int | Refused:
        barrier.wait(timeout=5)
        return reserve_search_slot(
            race_dir, "CP-DR", max_searches=12, budget=budget if use_budget else None
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(call_slot, True)
        f2 = pool.submit(call_slot, False)
        res = [f1.result(timeout=5), f2.result(timeout=5)]
    assert sorted(type(r).__name__ for r in res) == ["Refused", "int"]
    assert read_search_counts(race_dir / "web") == {"CP-DR": 12}


def test_search_counts_fail_closed_and_unified_lock(tmp_path: Path) -> None:
    # Missing search_counts.json or uninitialized module key must raise ResearchError.
    missing_run = tmp_path / "missing"
    with pytest.raises(ResearchError):
        reserve_search_slot(missing_run, "CP-DR", max_searches=16)

    init_search_counts(missing_run, ("CP-DR",))
    with pytest.raises(ResearchError):
        reserve_search_slot(missing_run, "CP-NEWS", max_searches=12)

    with pytest.raises(ResearchError):
        init_search_counts(tmp_path / "bare_str", "CP-DR")
    with pytest.raises(ResearchError):
        init_search_counts(tmp_path / "empty_mod", ("",))
    with pytest.raises(ResearchError):
        init_search_counts(tmp_path / "bad_allowed", ("EVIL",), allowed_modules={"CP-DR"})

    # Mixed budget=budget vs budget=None serialize on the single canonical per-web_dir lock.
    for trial in range(10):
        _run_split_lock_trial(tmp_path / f"split_{trial}")


def test_index_and_web_dir_symlinks_and_commit_hold_enforced(tmp_path: Path) -> None:
    net = FakeNet({("www.fca.org.uk", "/a"): ok(html("<p>a</p>"))})
    # Symlinked index.jsonl fails closed without modifying target.
    run_sym = tmp_path / "sym_idx"
    (run_sym / "web").mkdir(parents=True)
    victim = tmp_path / "victim.txt"
    victim.write_text("KEEP_INTACT", encoding="utf-8")
    (run_sym / "web" / "index.jsonl").symlink_to(victim)
    lk = _make_lookup(run_sym, net, module="CP-DR")
    assert "index" in refused(lk.fetch_page("https://www.fca.org.uk/a"))
    assert victim.read_text(encoding="utf-8") == "KEEP_INTACT"

    # Directory at index.jsonl fails closed cleanly (Refused, not IsADirectoryError).
    run_dir_idx = tmp_path / "dir_idx"
    (run_dir_idx / "web" / "index.jsonl").mkdir(parents=True)
    lk_dir = _make_lookup(run_dir_idx, net, module="CP-DR")
    assert "index" in refused(lk_dir.fetch_page("https://www.fca.org.uk/a"))

    # Symlinked web/ dir fails closed.
    real_dir = tmp_path / "real_web"
    real_dir.mkdir()
    run_web_sym = tmp_path / "sym_web"
    run_web_sym.mkdir()
    (run_web_sym / "web").symlink_to(real_dir)
    lk_web = _make_lookup(run_web_sym, net, module="CP-DR")
    assert "index" in refused(lk_web.fetch_page("https://www.fca.org.uk/a"))

    # commit_retained enforces len(body) <= reservation.hold_bytes and item.bytes == len(body).
    b = RunWebBudget(tmp_path / "hold" / "web", max_pages=10, max_total_bytes=10_000_000)
    res = b.reserve("CP-DR", "https://a.example/1")
    assert not isinstance(res, Refused)
    big = b"x" * (res.hold_bytes + 1)
    dig = hashlib.sha256(big).hexdigest()
    item = Retained(
        f"web-{dig[:12]}",
        "https://a.example/1",
        "https://a.example/1",
        NOW.isoformat(),
        dig,
        len(big),
        "text/plain",
        None,
        None,
        CUTOFF.isoformat(),
        "undated",
        "fetch_page",
        "CP-DR",
    )
    with pytest.raises(ResearchError):
        b.commit_retained(res, body_name=f"{dig}.txt", body=big, item=item)
    bad_item = Retained(
        f"web-{dig[:12]}",
        "https://a.example/1",
        "https://a.example/1",
        NOW.isoformat(),
        dig,
        1,
        "text/plain",
        None,
        None,
        CUTOFF.isoformat(),
        "undated",
        "fetch_page",
        "CP-DR",
    )
    with pytest.raises(ResearchError):
        b.commit_retained(res, body_name=f"{dig}.txt", body=b"xy", item=bad_item)
