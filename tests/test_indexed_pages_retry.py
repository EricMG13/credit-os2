"""Offline checks of byte ranges, index bounds and corrective reads."""

import hashlib
import json
from pathlib import Path

import pytest

from tools import host_codex_driver as driver
from tools import qa_cp5_retest as retest


@pytest.mark.parametrize("boundary", ["€", "—", "信", "🔍", "\r\n"])
def test_split_boundaries(boundary):
    raw = b"a" * 8191 + boundary.encode() + b"b" * 8192 + b"\n"
    pages = list(driver._pages(raw, Path("input.md")))
    assert b"".join(pages) == raw
    assert pages[0] == b"a" * 8191
    assert pages[1].decode().startswith(boundary)
    assert all(0 < len(page) <= 8192 for page in pages)


def test_indexed_retest_and_retry(tmp_path):
    frozen = tmp_path / "frozen"
    nested = frozen / "sources" / "nested"
    nested.mkdir(parents=True)
    handoff = frozen / "CP-1.md"
    raw = b"First\r\n" + b"x" * 8191 + "🔍\r\n".encode() + b"y" * 8192 + b"\nlast"
    handoff.write_bytes(raw)
    (nested / "取引.md").write_bytes(raw)
    (nested / "binary").write_bytes(b"\xff" * 9000)
    (frozen / "method.md").write_bytes(b"m" * 8192)
    request = retest.AuditRequest(2, "CP-5", raw.decode(), [handoff])
    with retest._make_bundle(frozen, request, tmp_path / "out") as bundle:
        digest = retest.bundle_digest(bundle)
        index = json.loads((bundle / "PAGE_INDEX.json").read_bytes())
        assert (bundle / "method.md").read_bytes() == b"m" * 8192
        assert (bundle / "sources/nested/binary").read_bytes() == b"\xff" * 9000
        assert (bundle / "REQUEST.md").stat().st_size <= 8192
        assert [f["logical_path"] for f in index["files"]] == [
            "CP-1.md",
            "REQUEST.md",
            "sources/nested/取引.md",
        ]
        prompt = driver.build_truncated_retry_prompt(bundle, "Original instructions")
        assert prompt.startswith("Original instructions")
        assert all(term in prompt for term in ("9728", "8192", "PAGE_INDEX.json", "one at a time"))
        for entry in index["files"]:
            assert entry["sha256"] == hashlib.sha256(raw).hexdigest()
            assert entry["total_bytes"] == len(raw)
            assert entry["page_count"] == len(entry["pages"])
            assert [(p["line_start"], p["line_end"]) for p in entry["pages"]] == [
                (1, 1),
                (2, 2),
                (2, 2),
                (3, 3),
                (3, 4),
            ]
            assert [p["continuation"] for p in entry["pages"]] == [False, False, True, False, True]
            assert all(p["path"] in prompt for p in entry["pages"])
            assert b"".join((bundle / p["path"]).read_bytes() for p in entry["pages"]) == raw
    with retest._make_bundle(frozen, request, tmp_path / "out") as retry:
        assert retest.bundle_digest(retry) == digest


@pytest.mark.parametrize("size", [10, 8150, 8192, 8193])
def test_request_at_limit(tmp_path, size):
    index = driver.PageIndex(tmp_path)
    index.write(tmp_path / "file.md", b"f" * 8193)
    index.finish("p" * size)
    entry = (tmp_path / "REQUEST.md").read_bytes()
    assert len(entry) <= 8192
    assert b"PAGE_INDEX.json" in entry
    if size >= 8192:
        pages = sorted(tmp_path.glob("REQUEST.p*.md"))
        assert len(pages) >= 2
        assert b"".join(page.read_bytes() for page in pages) == b"p" * size
    else:
        assert entry.startswith(b"p" * size)


def test_large_index_and_numbering(tmp_path):
    index = driver.PageIndex(tmp_path)
    data = b"a" * (8192 * 100)
    index.write(tmp_path / "long.md", data)
    index.finish("Read the file")
    assert all(p.stat().st_size <= 8192 for p in tmp_path.iterdir())
    pages = sorted(tmp_path.glob("long.p*.md"))
    assert pages[0].name == "long.p001.md"
    assert pages[-1].name == "long.p100.md"
    assert b"".join(p.read_bytes() for p in pages) == data
    prompt = driver.build_truncated_retry_prompt(tmp_path)
    assert all(p.name in prompt for p in pages)


@pytest.mark.parametrize("directory", [False, True])
def test_generated_page_cannot_shadow_frozen_input(tmp_path, directory):
    frozen = tmp_path / "frozen"
    sources = frozen / "sources"
    sources.mkdir(parents=True)
    (sources / "file.md").write_bytes(b"A" * 9000)
    shadow = sources / "file.p01.md"
    if directory:
        shadow.mkdir()
    else:
        shadow.write_bytes(b"B" * 9000)
    request = retest.AuditRequest(1, "CP-1", "Audit", [])
    with (
        pytest.raises(ValueError, match=r"bundle filename collision: .*file\.p01\.md"),
        retest._make_bundle(frozen, request, tmp_path / "out"),
    ):
        pass


@pytest.mark.parametrize("reverse", [False, True])
def test_page_index_rejects_logical_shadow_in_either_order(tmp_path, reverse):
    index = driver.PageIndex(tmp_path)
    inputs = [("file.md", b"A" * 9000), ("file.p01.md", b"B" * 9000)]
    if reverse:
        inputs.reverse()
    index.write(tmp_path / inputs[0][0], inputs[0][1])
    with pytest.raises(ValueError, match="collision"):
        index.write(tmp_path / inputs[1][0], inputs[1][1])


def test_collision_and_pdf(tmp_path):
    index = driver.PageIndex(tmp_path)
    pdf = b"%PDF" + b"x" * 9000
    index.write(tmp_path / "raw.pdf", pdf)
    assert (tmp_path / "raw.pdf").read_bytes() == pdf
    index.write(tmp_path / "file.p01.md", b"reserved")
    with pytest.raises(ValueError, match="collision"):
        index.write(tmp_path / "file.md", b"a" * 9000)
    assert (tmp_path / "file.p01.md").read_bytes() == b"reserved"


def test_identical_read_control(tmp_path):
    data = b"A" * 8190 + "€—信用🔍".encode() + b"B" * 8200 + b"\r\n"
    before = []
    after = []
    index = driver.PageIndex(tmp_path)
    for name in ("handoff.md", "source.md"):
        driver._watch_output(data, before)
        pages = index.write(tmp_path / name, data)
        chunks = [path.read_bytes() for path, _ in pages]
        assert b"".join(chunks) == data
        for chunk in chunks:
            driver._watch_output(chunk, after)
    assert len(before) == 2
    assert after == []
