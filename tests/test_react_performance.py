"""Bound publication payloads, source reads and compressed static/API responses."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import threading
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Self
from urllib.parse import quote, urlsplit

import pytest

from deploy_workflow import http_base
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from react_frontend import (
    _connected_reply,
    _gzip_quality,
    _library_index,
    _scope_query,
    admission,
    make_server,
    sources,
)
from tests import test_react_frontend as frontend

NAME = "issuer.txt"
RAW = b"issuer source body"
SHA = hashlib.sha256(RAW).hexdigest()
FOLDER = "current"


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("run=", 400),
        ("run=one&run=two", 400),
        ("run=%GG", 400),
        ("run=%E0%A4%A", 400),
        ("run=..%2Fsecret", 404),
    ],
)
def test_snapshot_scope_query_rejects_invalid_and_traversal_values(query: str, status: int) -> None:
    with pytest.raises(http_base.Reply) as error:
        _scope_query(query)
    assert error.value.status == status


@pytest.fixture
def publication(tmp_path: Path) -> tuple[Layout, dict[str, Any]]:
    layout = Layout(tmp_path)
    run = layout.runs / FOLDER
    (run / "inputs").mkdir(parents=True)
    (run / "inputs" / SHA).write_bytes(RAW)
    (run / "workflow.json").write_text(json.dumps({"sources": {NAME: {"sha256": SHA}}}))
    record = {
        "folder": FOLDER,
        "issuer": "Issuer",
        "issuerKey": "issuer",
        "pathway": "credit_snapshot",
        "asOf": "2026-11-16",
        "period": "2026-Q3",
        "modules": {"CP-1": {"outputs": ["current/CP-1.md"], "default": "current/CP-1.md"}},
        "evidence": {
            "sources": [{"name": NAME, "sha256": SHA}],
            "unused": [],
            "unrecorded": [],
        },
    }
    snapshot = {
        "catalogue": {"real": [{"id": FOLDER, "name": "Issuer", "date": "2026-11-16"}]},
        "workspace": {
            "runs": {"current-key": record},
            "outputs": {
                "current/CP-1.md": {"run": "current-key", "module": "CP-1", "sha256": "a" * 64}
            },
            "handoffs": {"a" * 64: [{"heading": "Current", "level": 2, "line": 1, "blocks": []}]},
            "models": [],
        },
        "chips": {},
        "activity": {"source": "large irrelevant activity field"},
    }
    return layout, snapshot


@pytest.mark.parametrize(
    ("schema", "prior_pathway", "include_prior"),
    [
        (None, "credit_snapshot", True),
        ("cpos-changes/4", "lite_credit_assessment", True),
        ("cpos-changes/3", "lite_credit_assessment", False),
        ("cpos-changes/4", "custom", False),
    ],
)
def test_scope_keeps_history_metadata_and_only_valid_comparison_content(
    schema: str | None, prior_pathway: str, include_prior: bool
) -> None:
    earlier = {
        "folder": "earlier",
        "issuerKey": "issuer",
        "pathway": prior_pathway,
        "asOf": "2025-11-16",
        "period": "FY2025",
        "modules": {"CP-1": {"outputs": ["earlier/CP-1.md"]}},
    }
    current = {
        "folder": FOLDER,
        "issuerKey": "issuer",
        "pathway": "credit_snapshot",
        "asOf": "2026-11-16",
        "period": "FY2026",
        "modules": {"CP-1": {"outputs": ["current/CP-1.md"]}},
        "changes": {
            "pack": {
                **({"schema": schema} if schema else {}),
                "prior": {"run": "earlier", "as_of": "2025-11-16", "pathway": prior_pathway},
                "current": {"as_of": "2026-11-16", "pathway": "credit_snapshot"},
            }
        },
    }
    same_issuer_history = {
        "folder": "history",
        "issuerKey": "issuer",
        "pathway": "other",
        "period": "Q1",
        "modules": {
            "CP-1": {"outputs": ["history/CP-1.md", "other/CP-1.md"]},
            "CP-2": {"outputs": ["history/CP-2.md"]},
            "CP-3": {"outputs": []},
        },
        "record": {"steps": [{"module": "CP-2"}, {"module": "CP-1"}, {"module": "CP-3"}]},
        "methodChanges": ["CP-2: example method change"],
        "evidence": {
            "record": {
                "calls": [
                    {"started": "2026-11-26T12:06:41.374958Z", "attempt": 2},
                    {"started": "2025-11-26T12:06:41", "attempt": 90},
                    {"started": "invalid", "attempt": 80},
                    {"started": "2026-11-26T13:06:41.374957+01:00", "attempt": 1},
                ]
            }
        },
    }
    unrelated = {
        "folder": "other",
        "issuerKey": "another",
        "pathway": "credit_snapshot",
        "modules": {"CP-1": {"outputs": ["other/CP-1.md"]}},
    }
    outputs = {
        f"{folder}/CP-1.md": {"run": f"{folder}-key", "module": "CP-1", "sha256": folder[0] * 64}
        for folder in ("earlier", "current", "history", "other")
    }
    outputs["history/CP-2.md"] = {"run": "history-key", "module": "CP-2", "sha256": "2" * 64}
    snapshot = {
        "catalogue": {
            "real": [
                {"id": folder, "name": folder}
                for folder in ("earlier", "current", "history", "other")
            ]
        },
        "workspace": {
            "runs": {
                "earlier-key": earlier,
                "current-key": current,
                "history-key": same_issuer_history,
                "other-key": unrelated,
            },
            "outputs": outputs,
            "handoffs": {
                folder[0] * 64: [{"heading": folder, "level": 2, "line": 1, "blocks": []}]
                for folder in ("earlier", "current", "other")
            }
            | {
                "h" * 64: [
                    {"heading": "Request", "level": 2, "blocks": []},
                    {"heading": "Inputs", "level": 3, "blocks": [{"type": "text", "text": "x"}]},
                    {"heading": "Findings", "level": 2, "blocks": []},
                    {"heading": "Bottom line", "level": 3, "blocks": []},
                ],
                "2" * 64: [{"heading": "Unstructured handoff", "level": 1, "blocks": []}],
            },
            "models": [],
        },
        "chips": {
            f"{folder}/CP-1.md:1": [{"file": folder}] for folder in ("earlier", "current", "other")
        },
    }
    scoped = sources.scoped(snapshot, FOLDER)
    assert scoped is not None
    assert set(scoped["workspace"]["runs"]) == {"earlier-key", "current-key", "history-key"}
    assert scoped["workspace"]["runs"]["history-key"] == {
        "folder": "history",
        "issuerKey": "issuer",
        "pathway": "other",
        "period": "Q1",
        "history": {
            "modules": ["CP-2", "CP-1"],
            "earlierFormat": False,
            "earlierMethods": True,
            "firstModelCall": {"started": "2026-11-26T12:06:41.374957+00:00", "attempt": 1},
        },
    }
    expected = {"earlier", "current"} if include_prior else {"current"}
    assert set(scoped["workspace"]["outputs"]) == {f"{folder}/CP-1.md" for folder in expected}
    assert set(scoped["workspace"]["handoffs"]) == {folder[0] * 64 for folder in expected}
    assert set(scoped["chips"]) == {f"{folder}/CP-1.md:1" for folder in expected}
    assert {row["id"] for row in scoped["catalogue"]["real"]} == {"earlier", "current", "history"}
    assert "activity" not in scoped or scoped["activity"] == {}
    assert sources.scoped(snapshot, "absent") is None
    duplicate = {
        **snapshot,
        "workspace": {
            **snapshot["workspace"],
            "runs": {**snapshot["workspace"]["runs"], "duplicate": current},
        },
    }
    assert sources.scoped(duplicate, FOLDER) is None
    snapshot["workspace"]["handoffs"]["h" * 64][-1]["heading"] = "Reader summary"
    older = sources.scoped(snapshot, FOLDER)
    assert older is not None
    assert older["workspace"]["runs"]["history-key"]["history"]["earlierFormat"] is True


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("gzip", 1.0),
        ("br, gzip;q=0.4", 0.4),
        ("gzip;q=0", 0),
        ("gzip;q=0, *;q=1", 0),
        ("*;q=.5", 0),
        ("gzip;q=2", 0),
        ("gzip;q=0.2, gzip;q=1", 0),
    ],
)
def test_gzip_quality_negotiation(value: str, expected: float) -> None:
    assert _gzip_quality(value) == expected


def test_compact_library_index_omits_report_content_and_activity(
    publication: tuple[Layout, dict[str, Any]],
) -> None:
    layout, snapshot = publication
    snapshot["workspace"]["handoffs"] = {"secret": ["X" * 100_000]}
    snapshot["chips"] = {"output:1": ["Y" * 100_000]}
    snapshot["activity"] = {"private-data": "Z" * 100_000}
    snapshot["catalogue"]["real"][0]["files"] = [
        {"name": f"run-file-{n}", "href": f"../runs/current/run-file-{n}"} for n in range(200)
    ]
    library = layout.engine / "library"
    library.mkdir(parents=True)
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
    reply = _library_index(layout)
    encoded = json.dumps(reply.body)
    assert "secret" not in encoded and "private-data" not in encoded
    assert "run-file" not in encoded
    assert reply.body["catalogue"]["real"] == [
        {"id": FOLDER, "name": "Issuer", "date": "2026-11-16"}
    ]
    assert len(encoded) < 2000
    # L-S5c / C-S4-4 / W6A-1: the index's top level keys.
    keys = "catalogue completeness portfolios preview rv signalState watchlists workspace"
    assert set(reply.body) == set(keys.split())
    assert set(reply.body["workspace"]) == {"runs"}
    # The index carries each run's identity, its verified-publication facts, its calendar
    # payload (C-D3-2) and its Secured lev reading (O-18), and nothing else.
    assert set(reply.body["workspace"]["runs"]["current-key"]) == {
        "folder",
        "issuerKey",
        "pathway",
        "publicationVerified",
        "lead",
        "assessmentScope",
        "publishedAt",
        "calendar",
        "securedLeverage",
    }


def _publish(layout: Layout, snapshot: dict[str, Any]) -> None:
    """Replace the library folder as the publisher does: built beside it, then swapped in."""
    library = layout.engine / "library"
    staging = layout.engine / ".library-new"
    staging.mkdir(parents=True)
    (staging / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
    if library.exists():
        shutil.rmtree(library)
    staging.rename(library)


def test_a_publication_is_parsed_once_for_the_same_bytes_and_a_new_one_is_read(
    publication: tuple[Layout, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, snapshot = publication
    parses: list[int] = []
    decode = admission._decoded

    def counted(raw: bytes) -> dict[str, Any]:
        parses.append(len(raw))
        return decode(raw)

    monkeypatch.setattr(admission, "_decoded", counted)
    monkeypatch.setattr(admission, "_kept", None)
    _publish(layout, snapshot)
    for _ in range(3):
        assert _library_index(layout).body["catalogue"]["real"][0]["name"] == "Issuer"
    assert len(parses) == 1
    snapshot["catalogue"]["real"][0]["name"] = "Renamed"
    _publish(layout, snapshot)
    assert _library_index(layout).body["catalogue"]["real"][0]["name"] == "Renamed"
    assert _library_index(layout).body["catalogue"]["real"][0]["name"] == "Renamed"
    assert len(parses) == 2
    shutil.rmtree(layout.engine / "library")
    assert _library_index(layout).body is None and admission.published(layout) is None


def test_a_file_rewritten_in_place_under_the_same_times_is_read_again(
    publication: tuple[Layout, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, snapshot = publication
    monkeypatch.setattr(admission, "_kept", None)
    _publish(layout, snapshot)
    path = layout.engine / "library" / "data.js"
    times = path.stat()
    for name in ("Issuer", "Second", "Third!"):  # the same size and the same file times
        snapshot["catalogue"]["real"][0]["name"] = name
        path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
        os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
        assert _library_index(layout).body["catalogue"]["real"][0]["name"] == name
    path.write_text("window.CREDIT_OS_DATA={invalid};")
    with pytest.raises(ValueError):
        admission.published(layout)
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
    size = path.stat().st_size
    assert admission.published(layout, limit=size) is not None
    with pytest.raises(ValueError, match="size limit"):
        admission.published(layout, limit=size - 1)


def test_no_reply_changes_the_publication_the_requests_share(
    publication: tuple[Layout, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, snapshot = publication
    monkeypatch.setattr(admission, "_kept", None)
    _publish(layout, snapshot)
    kept = admission.published(layout)
    assert kept is admission.published(layout) and kept == snapshot
    link = f"/connected/sources/{FOLDER}/{SHA}/{quote(NAME, safe='')}"
    replies = {}
    for path in (
        "/connected/library",
        "/connected/reports",
        f"/connected/report/{FOLDER}",
        "/connected/snapshot",
        f"/connected/snapshot?run={FOLDER}",
        link,
        f"{link}?page=1",
        f"/connected/artifacts/{FOLDER}",
        f"/connected/portfolio/{FOLDER}",
    ):
        try:
            reply = _connected_reply(layout, urlsplit(path), {}, {})
        except http_base.Reply as refused:
            reply = refused
        assert reply is not None and reply.status == 200, path
        replies[path] = reply.body
    # The scoped report carries the verified source link; the shared object never gains it.
    scoped = json.loads(replies[f"/connected/snapshot?run={FOLDER}"])
    assert scoped["workspace"]["runs"]["current-key"]["evidence"]["sources"][0]["href"] == link
    assert replies[link] == RAW
    assert admission.published(layout) is kept and kept == snapshot
    assert json.loads(json.dumps(kept)) == json.loads(json.dumps(snapshot))


def _verify_static_compression(server: Any, chunk: bytes) -> None:
    status, packed, headers = frontend.request(
        server, "/connected-assets/app-a1b2c3d4.js", headers={"Accept-Encoding": "gzip"}
    )
    assert status == 200 and headers["Content-Encoding"] == "gzip"
    assert gzip.decompress(packed) == chunk
    assert headers["Vary"] == "Accept-Encoding"
    assert headers["Cache-Control"] == "public, max-age=31536000, immutable"
    status, identity, headers = frontend.request(
        server,
        "/connected-assets/app-a1b2c3d4.js",
        headers={"Accept-Encoding": "gzip;q=0"},
    )
    assert status == 200 and identity == chunk and "Content-Encoding" not in headers
    assert headers["Vary"] == "Accept-Encoding"
    # Stable names (not content-hashed): cached for a day, never immutable. Only a font under
    # /fonts/ is: a page or a licence text there, data.js and the notices get no lifetime.
    for plain in ("/fonts/", "/fonts/licence.txt", "/data.js", "/THIRD-PARTY-NOTICES.md"):
        status, body, headers = frontend.request(server, plain)
        assert status == 200 and body == b"stable", plain
        assert "max-age" not in headers.get("Cache-Control", ""), plain
    for stable in ("/fonts/text-regular.woff2", "/symbol.svg"):
        status, body, headers = frontend.request(server, stable)
        assert status == 200 and body == b"stable", stable
        assert headers["Cache-Control"] == "public, max-age=86400", stable
    status, body, headers = frontend.request(server, "/connected-assets/plain.js")
    assert status == 200 and body == b"stable" and "Cache-Control" not in headers
    status, _, headers = frontend.request(server, "/fonts/absent.woff2")
    assert status == 404 and "max-age" not in headers.get("Cache-Control", "")
    status, html, _ = frontend.request(server, "/")
    assert status == 200 and b"connected</body>" in html


def _write_synthetic_publication(library_dir: Path, snapshot: dict[str, Any]) -> None:
    library_dir.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        (library_dir / f"library.db{suffix}").unlink(missing_ok=True)
    (library_dir / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")


def test_http_source_download_only_checks_requested_file_and_rechecks_hash(
    publication: tuple[Layout, dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layout, snapshot = publication
    _write_synthetic_publication(layout.engine / "library", snapshot)
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(
        layout,
        runs.Record(
            id=FOLDER, pathway="credit_snapshot", folder=FOLDER, status="finished", claimed_at=""
        ),
    )
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text(
        "<html><head><meta content=\"connect-src 'none'\"></head></html>"
    )
    (web / "connected.html").write_text(
        "<html><head><meta content=\"connect-src 'none'\"></head><body>connected</body></html>"
    )
    (web / "connected-assets").mkdir()
    chunk = b"const report = 'content';\n" * 100
    (web / "connected-assets" / "app-a1b2c3d4.js").write_bytes(chunk)
    (web / "connected-assets" / "plain.js").write_bytes(b"stable")
    (web / "fonts").mkdir()
    (web / "fonts" / "text-regular.woff2").write_bytes(b"stable")
    (web / "symbol.svg").write_bytes(b"stable")
    for plain in ("fonts/index.html", "fonts/licence.txt", "data.js", "THIRD-PARTY-NOTICES.md"):
        (web / plain).write_bytes(b"stable")
    read_calls: list[tuple[str, bool]] = []
    load = sources._source

    def record_read(root: Path, folder: str, name: str, digest: str, *, pages: bool = True):
        read_calls.append((name, pages))
        return load(root, folder, name, digest, pages=pages)

    def no_enrichment(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("source route must not enrich the report")

    monkeypatch.setattr(sources, "_source", record_read)
    monkeypatch.setattr(sources, "enrich", no_enrichment)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test")
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as directory:
        root = Path(directory)
        shutil.copytree(layout.engine, root / "_engine")
        with make_server(root, web=web) as server:
            _write_synthetic_publication(server.scheduler.layout.engine / "library", snapshot)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                link = f"/connected/sources/{FOLDER}/{SHA}/{quote(NAME, safe='')}"
                status, body, _ = frontend.request(server, link)
                assert status == 200 and body == RAW, (status, body, read_calls)
                assert read_calls == [(NAME, False)]
                (root / "_engine" / "runs" / FOLDER / "inputs" / SHA).write_bytes(b"tampered")
                status, _, _ = frontend.request(server, link)
                assert status == 404
                assert read_calls == [(NAME, False), (NAME, False)]

                _verify_static_compression(server, chunk)
            finally:
                server.shutdown()
                thread.join()


def _counting_reader_opener(
    real_open_reader: Any, read_sizes: list[int], seek_offsets: list[int] | None = None
) -> Any:
    class _CountingReader:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def __enter__(self) -> Self:
            self._inner.__enter__()
            return self

        def __exit__(self, *args: object) -> Any:
            return self._inner.__exit__(*args)

        def read(self, size: int = -1) -> bytes:
            data = self._inner.read(size)
            read_sizes.append(len(data))
            return data

        def seek(self, offset: int, whence: int = 0) -> int:
            if seek_offsets is not None:
                seek_offsets.append(offset)
            return self._inner.seek(offset, whence)

    def spy_reader(path: Path) -> Any:
        reader = real_open_reader(path)
        return None if reader is None else _CountingReader(reader)

    return spy_reader


def _large_chip_snapshot(run_count: int = 50, chips_per_run: int = 100) -> dict[str, Any]:
    runs_map: dict[str, Any] = {}
    outputs_map: dict[str, Any] = {}
    handoffs_map: dict[str, Any] = {}
    chips_map: dict[str, Any] = {}
    catalogue_real: list[dict[str, Any]] = []
    for run_idx in range(run_count):
        folder = f"run-{run_idx:02d}"
        run_key = f"{folder}-key"
        out_id = f"{folder}/CP-1.md"
        sha = f"{run_idx:064x}"
        runs_map[run_key] = {
            "folder": folder,
            "issuerKey": f"issuer-{run_idx}",
            "pathway": "credit_snapshot",
            "modules": {"CP-1": {"outputs": [out_id], "default": out_id}},
        }
        outputs_map[out_id] = {"run": run_key, "module": "CP-1", "sha256": sha}
        handoffs_map[sha] = [{"heading": "Bottom line", "level": 2, "line": 1, "blocks": []}]
        catalogue_real.append({"id": folder, "name": f"Issuer {run_idx}", "date": "2026-11-16"})
        for chip_idx in range(chips_per_run):
            chips_map[f"{out_id}:{chip_idx}"] = [{"file": f"f-{chip_idx}.txt"}]
    return {
        "catalogue": {"real": catalogue_real},
        "workspace": {
            "runs": runs_map,
            "outputs": outputs_map,
            "handoffs": handoffs_map,
            "models": [],
        },
        "chips": chips_map,
        "activity": {},
    }


def test_published_cache_hit_streams_without_full_allocation_and_handles_toctou(
    publication: tuple[Layout, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, snapshot = publication
    snapshot["activity"] = {"padding": "A" * (9 * 1024 * 1024)}
    monkeypatch.setattr(admission, "_kept", None)
    _publish(layout, snapshot)
    data_path = layout.engine / "library" / "data.js"
    assert data_path.stat().st_size >= 8 * 1024 * 1024

    first = admission.published(layout)
    assert first is not None

    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        hit = admission.published(layout)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert hit is first
    assert peak < 2 * 1024 * 1024

    # Limit overflow aborts immediately during streaming without reading past limit + 1 bytes.
    read_sizes: list[int] = []
    with monkeypatch.context() as scoped_mp:
        scoped_mp.setattr(
            admission,
            "_open_regular_reader",
            _counting_reader_opener(admission._open_regular_reader, read_sizes),
        )
        with pytest.raises(ValueError, match="size limit"):
            admission.published(layout, limit=128)
    assert sum(read_sizes) == 129

    # Anti-TOCTOU on warm cache miss: if bytes change between digest stream and seek(0) read,
    # the decoded snapshot and _kept digest match the exact decoded bytes.
    mid_snapshot = json.loads(json.dumps(snapshot))
    mid_snapshot["catalogue"]["real"][0]["name"] = "ChangedBeforeRead"
    mid_snapshot["activity"] = {"padding": "M" * 32}
    data_path.write_bytes(f"window.CREDIT_OS_DATA={json.dumps(mid_snapshot)};".encode())
    updated_snapshot = json.loads(json.dumps(snapshot))
    updated_snapshot["catalogue"]["real"][0]["name"] = "RewrittenMidRead"
    updated_snapshot["activity"] = {"padding": "B" * 32}
    updated_bytes = f"window.CREDIT_OS_DATA={json.dumps(updated_snapshot)};".encode()
    real_stream_digest = admission._stream_digest

    def rewrite_after_digest(handle: Any, limit: int | None) -> str:
        old_digest = real_stream_digest(handle, limit)
        data_path.write_bytes(updated_bytes)
        return old_digest

    monkeypatch.setattr(admission, "_stream_digest", rewrite_after_digest)
    reread = admission.published(layout)
    assert reread is not None
    assert reread["catalogue"]["real"][0]["name"] == "RewrittenMidRead"
    assert admission._kept is not None
    assert admission._kept[0] == hashlib.sha256(updated_bytes).hexdigest()
    assert admission._kept[1] is reread

    # Symlink publication is refused (returns None).
    target = layout.root / "outside.js"
    target.write_bytes(updated_bytes)
    data_path.unlink()
    data_path.symlink_to(target)
    assert admission.published(layout) is None


def _spy_chip_scoping(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    counts = [0, 0]
    real_build = sources._build_chip_index
    real_linear = sources._linear_scoped_chips

    def spy_build(chips: Any) -> Any:
        counts[0] += 1
        return real_build(chips)

    def spy_linear(chips: Any, outputs: Any) -> dict[str, Any]:
        counts[1] += 1
        return real_linear(chips, outputs)

    monkeypatch.setattr(sources, "_build_chip_index", spy_build)
    monkeypatch.setattr(sources, "_linear_scoped_chips", spy_linear)
    return counts


def test_scoped_reuses_read_only_chip_index_for_active_publication_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    snapshot = _large_chip_snapshot()
    monkeypatch.setattr(admission, "_kept", None)
    monkeypatch.setattr(admission, "_kept_chip_index", None)
    _publish(layout, snapshot)

    published = admission.published(layout)
    assert published is not None
    admitted = admission.admitted(published, layout)
    assert admitted["chips"] is published["chips"]
    counts = _spy_chip_scoping(monkeypatch)

    for folder in ("run-00", "run-01", "run-02"):
        scoped = sources.scoped(admitted, folder)
        assert scoped is not None
        assert scoped["chips"] == {
            f"{folder}/CP-1.md:{idx}": [{"file": f"f-{idx}.txt"}] for idx in range(100)
        }
    scoped_raw = sources.scoped(published, "run-03")
    assert scoped_raw is not None and len(scoped_raw["chips"]) == 100
    assert counts == [1, 0]

    # Cached index is read-only and shared published chips were not mutated.
    assert admission._kept_chip_index is not None
    readonly_index: Any = admission._kept_chip_index[1]
    with pytest.raises(TypeError):
        readonly_index["run-00/CP-1.md"] = {}
    with pytest.raises(TypeError):
        readonly_index["run-00/CP-1.md"]["x"] = []
    assert len(published["chips"]) == 5000

    # Arbitrary/mutated ad-hoc dict falls back to linear scan without using or poisoning the cache.
    adhoc = {
        **admitted,
        "chips": {**admitted["chips"], "run-00/CP-1.md:extra": [{"file": "extra.txt"}]},
    }
    adhoc_scoped = sources.scoped(adhoc, "run-00")
    assert adhoc_scoped is not None and "run-00/CP-1.md:extra" in adhoc_scoped["chips"]
    assert counts == [1, 1]

    # Republishing invalidates the previous publication's identity and rebuilds for the new one.
    snapshot["chips"]["run-00/CP-1.md:0"] = [{"file": "republished.txt"}]
    _publish(layout, snapshot)
    new_published = admission.published(layout)
    assert new_published is not None and new_published is not published
    stale_scoped = sources.scoped(published, "run-00")
    assert stale_scoped is not None
    assert stale_scoped["chips"]["run-00/CP-1.md:0"] == [{"file": "f-0.txt"}]
    fresh_scoped = sources.scoped(new_published, "run-00")
    assert fresh_scoped is not None
    assert fresh_scoped["chips"]["run-00/CP-1.md:0"] == [{"file": "republished.txt"}]
    assert counts == [2, 2]


def test_chip_index_concurrent_republish_never_clobbers_active_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    snap1 = _large_chip_snapshot(run_count=4, chips_per_run=5)
    monkeypatch.setattr(admission, "_kept", None)
    monkeypatch.setattr(admission, "_kept_chip_index", None)
    _publish(layout, snap1)
    p1 = admission.published(layout)
    assert p1 is not None

    entered_p1 = threading.Event()
    release_p1 = threading.Event()
    real_build = sources._build_chip_index
    build_calls: list[bool] = []

    def paused_build(chips: Any) -> Any:
        is_p1 = chips is p1["chips"]
        build_calls.append(is_p1)
        if is_p1:
            entered_p1.set()
            assert release_p1.wait(timeout=5.0)
        return real_build(chips)

    monkeypatch.setattr(sources, "_build_chip_index", paused_build)

    results: list[dict[str, Any] | None] = []
    thread_a = threading.Thread(target=lambda: results.append(sources.scoped(p1, "run-00")))
    thread_a.start()
    assert entered_p1.wait(timeout=5.0)

    # Thread B republishes p2 and caches p2's chip index while Thread A is paused in p1 build.
    snap2 = _large_chip_snapshot(run_count=4, chips_per_run=5)
    snap2["chips"]["run-00/CP-1.md:0"] = [{"file": "p2.txt"}]
    _publish(layout, snap2)
    p2 = admission.published(layout)
    assert p2 is not None and p2 is not p1
    scoped_p2 = sources.scoped(p2, "run-00")
    assert scoped_p2 is not None
    assert scoped_p2["chips"]["run-00/CP-1.md:0"] == [{"file": "p2.txt"}]

    release_p1.set()
    thread_a.join(timeout=5.0)
    assert not thread_a.is_alive()
    assert len(results) == 1 and results[0] is not None
    assert results[0]["chips"]["run-00/CP-1.md:0"] == [{"file": "f-0.txt"}]

    assert admission._kept_chip_index is not None
    assert admission._kept_chip_index[0] is p2["chips"]
    assert admission._kept_chip_index[0] is not p1["chips"]

    again_p2 = sources.scoped(p2, "run-01")
    assert again_p2 is not None and len(again_p2["chips"]) == 5
    assert build_calls == [True, False]


def test_chip_index_evicts_stale_publication_and_ignores_inflight_admitted_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    snap1 = _large_chip_snapshot(run_count=4, chips_per_run=5)
    monkeypatch.setattr(admission, "_kept", None)
    monkeypatch.setattr(admission, "_kept_chip_index", None)
    _publish(layout, snap1)
    p1 = admission.published(layout)
    assert p1 is not None

    assert sources.scoped(p1, "run-00") is not None
    assert admission._kept_chip_index is not None
    assert admission._kept_chip_index[0] is p1["chips"]

    snap2 = _large_chip_snapshot(run_count=4, chips_per_run=5)
    snap2["chips"]["run-00/CP-1.md:0"] = [{"file": "p2.txt"}]
    _publish(layout, snap2)
    p2 = admission.published(layout)
    assert p2 is not None and p2 is not p1
    assert admission._kept_chip_index is None

    assert sources.scoped(p2, "run-00") is not None
    assert admission._kept_chip_index is not None
    assert admission._kept_chip_index[0] is p2["chips"]

    # An in-flight running record makes admission.admitted() return a filtered chips dict;
    # sources.scoped must bypass caching for it while keeping _kept_chip_index pinned to p2 only.
    runs.save(
        layout,
        runs.Record(
            id="run-01", pathway="credit_snapshot", folder="run-01", status="running", claimed_at=""
        ),
    )
    admitted_inflight = admission.admitted(p2, layout)
    assert admitted_inflight["chips"] is not p2["chips"]
    counts = _spy_chip_scoping(monkeypatch)
    scoped_inflight = sources.scoped(admitted_inflight, "run-00")
    assert scoped_inflight is not None
    assert scoped_inflight["chips"]["run-00/CP-1.md:0"] == [{"file": "p2.txt"}]
    assert counts == [0, 1]
    assert admission._kept_chip_index is not None
    assert admission._kept_chip_index[0] is p2["chips"]
    assert admission._kept_chip_index[0] is not admitted_inflight["chips"]
    assert admission._kept_chip_index[0] is not p1["chips"]


def test_published_cold_miss_reads_and_hashes_once_without_streaming_or_seek(
    publication: tuple[Layout, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, snapshot = publication
    monkeypatch.setattr(admission, "_kept", None)
    monkeypatch.setattr(admission, "_kept_chip_index", None)
    _publish(layout, snapshot)
    size = (layout.engine / "library" / "data.js").stat().st_size

    stream_calls = 0
    sha_calls = 0
    read_sizes: list[int] = []
    seek_offsets: list[int] = []
    real_stream = admission._stream_digest
    real_sha256 = hashlib.sha256

    def spy_stream(handle: Any, limit: int | None) -> str:
        nonlocal stream_calls
        stream_calls += 1
        return real_stream(handle, limit)

    def spy_sha256(data: bytes = b"") -> Any:
        nonlocal sha_calls
        sha_calls += 1
        return real_sha256(data)

    monkeypatch.setattr(admission, "_stream_digest", spy_stream)
    monkeypatch.setattr(admission.hashlib, "sha256", spy_sha256)
    monkeypatch.setattr(
        admission,
        "_open_regular_reader",
        _counting_reader_opener(admission._open_regular_reader, read_sizes, seek_offsets),
    )

    first = admission.published(layout)
    assert first is not None
    assert (stream_calls, sha_calls, seek_offsets) == (0, 1, [])
    assert read_sizes == [size]

    # Cold miss still enforces negative and over-limit bounds without calling _stream_digest/seek.
    monkeypatch.setattr(admission, "_kept", None)
    read_sizes.clear()
    with pytest.raises(ValueError, match="size limit"):
        admission.published(layout, limit=-1)
    assert (stream_calls, seek_offsets, read_sizes) == (0, [], [])

    with pytest.raises(ValueError, match="size limit"):
        admission.published(layout, limit=size - 1)
    assert (stream_calls, seek_offsets, read_sizes) == (0, [], [size])

    # Warm hit after re-populating _kept uses _stream_digest once without seeking or re-decoding.
    second = admission.published(layout)
    assert second is not None and second is not first
    assert admission.published(layout) is second
    assert (stream_calls, seek_offsets) == (1, [])
