"""Offline discovery and pricing checks for pinned handoff inputs."""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_handoff_loop import GOOD, Adapter, check, task, turn
from tests.test_sweep_engine_preparation import make_pdf


def _inputs() -> dict[str, bytes]:
    book = Workbook()
    book.active["A1"] = "Revenue"
    book.create_sheet("Debt")["B2"] = 100
    stream = BytesIO()
    book.save(stream)
    html = b"<html><body><p>" + b"Income " * 2000 + b"</p></body></html>"
    return {
        "report.pdf": make_pdf(3),
        "notes.txt": b"x" * 12000 + b"closing",
        "filing.html.jsonl": cpos_launch._html_page_rows("filing.html", html),
        "figures.xlsx": stream.getvalue(),
    }


def _last_page(module: handoff.ModuleTools, context: dict) -> tuple[int, str]:
    turns = 1
    if "source_pages" in context:
        count = context["source_pages"]["notes.txt"]
    else:
        turns += 1
        line = next(
            row for row in module.list_sources().splitlines() if row.startswith("notes.txt:")
        )
        count = int(line.split(" | ")[1].split()[0])
    return turns, module.read_pages("notes.txt", count, count)


def test_discovery_uses_cached_pinned_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = _inputs()
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in sources.items()}
    counts = {"report.pdf": 3, "notes.txt": 2, "filing.html.jsonl": 6, "figures.xlsx": 2}
    current = replace(task(), module_id="CP-0", sources=sources, handoffs={})
    adapter = Adapter(turn(handoff.ToolCall("w", "write_handoff", {"markdown": GOOD.decode()})))
    loop = handoff.HandoffExecutor(tmp_path, adapter=adapter, cap_usd=Decimal(10), check=check)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    parsed = []
    reader = handoff._read_pages

    def record(name: str, raw: bytes, **options) -> list[str]:
        parsed.append(name)
        return reader(name, raw, **options)

    monkeypatch.setattr(handoff, "_read_pages", record)
    captured = []
    init = loop._init_module_tools

    def capture(t: HandoffTask, folder: Path) -> handoff.ModuleTools:
        assert {key[0] for key in handoff._PAGE_TEXT} == set(hashes.values())
        module = init(t, folder)
        captured.append(module)
        return module

    monkeypatch.setattr(loop, "_init_module_tools", capture)
    assert loop(current) == GOOD
    assert parsed == list(sources)
    module = captured[0]
    request = adapter.requests[0]
    context = json.loads(request.messages[1].text)
    assert list(context["sources"].items()) == list(hashes.items())
    assert context["source_pages"] == counts
    assert {name: len(info["pages"]) for name, info in module.sources.items()} == counts
    assert "list_sources" in {tool.name for tool in request.tools}
    assert module.list_sources() == "\n".join(
        f"{name}: sha256 {digest} | {counts[name]} pages" for name, digest in hashes.items()
    )
    legacy = handoff._seed_history(request.messages[0].text, current.run, "CP-0", hashes)
    old = json.loads(legacy[1].text)
    assert "source_pages" not in old
    assert old == {key: value for key, value in context.items() if key != "source_pages"}
    turns, last = _last_page(module, context)
    assert _last_page(module, old) == (2, last)
    assert turns == 1 and "closing" in last
    encoded = next(tmp_path.glob("modules/*/invocation.json")).read_bytes()
    baseline = handoff._request_bytes(replace(request, messages=tuple(legacy)))
    field = json.dumps({"source_pages": counts}, separators=(",", ":"))
    assert len(encoded) - len(baseline) == len(json.dumps(field).encode()) - 3
    hold = handoff.first_handoff_reservation(
        current.run,
        current.instructions,
        hashes,
        source_pages=counts,
        config=adapter.config_id,
        max_output=request.max_output_tokens,
        effort=request.effort,
    )
    assert hold == handoff.handoff_reservation_usd(
        adapter.config_id, len(encoded), request.max_output_tokens
    )


def test_launch_sizes_staged_and_disk_bytes_before_output_exists(tmp_path: Path) -> None:
    directory = tmp_path / "out"
    raw = b"notes"
    (tmp_path / "notes.txt").write_bytes(raw)
    rows = b'{"page":1,"text":"one"}\n{"page":2,"text":"two"}\n'
    staged = {"source-text/doc.html.jsonl": rows}
    pins = {
        "notes.txt": HandoffInput(path="../notes.txt", sha256=hashlib.sha256(raw).hexdigest()),
        "doc.html.jsonl": HandoffInput(
            path="source-text/doc.html.jsonl", sha256=hashlib.sha256(rows).hexdigest()
        ),
    }
    assert cpos_launch._cp0_page_counts(directory, pins, staged) == {
        "notes.txt": 1,
        "doc.html.jsonl": 2,
    }
    (tmp_path / "notes.txt").write_bytes(b"changed")
    with pytest.raises(ValueError, match="cpos_input_changed"):
        cpos_launch._cp0_page_counts(directory, pins, staged)
    assert cpos_launch._first_call_hold(
        cpos_launch.HOST,
        task().run,
        {},
        pins,
        directory=directory,
        staged={},
        high=frozenset(),
        web_search=False,
    ) == Decimal(0)


def test_portal_rejected_before_persistence_or_provider(tmp_path: Path) -> None:
    adapter = Adapter()
    loop = handoff.HandoffExecutor(tmp_path, adapter=adapter, cap_usd=Decimal(10), check=check)
    news = replace(
        task(), module_id="CP-NEWS", sources={"extract_www.bloomberg.com_news.txt": b"x"}
    )
    with pytest.raises(ValueError, match="portal"):
        loop(news)
    assert not list(tmp_path.glob("modules/*/invocation.json"))
    assert not adapter.requests


def test_redaction_covers_both_filename_keys(tmp_path: Path) -> None:
    token = "sk-" + "A" * 48
    adapter = Adapter(turn(handoff.ToolCall("w", "write_handoff", {"markdown": GOOD.decode()})))
    loop = handoff.HandoffExecutor(tmp_path, adapter=adapter, cap_usd=Decimal(10), check=check)
    loop(replace(task(), sources={f"filing_{token}.txt": b"notes"}))
    encoded = next(tmp_path.glob("modules/*/invocation.json")).read_bytes()
    assert token.encode() not in encoded
    assert token.encode() not in handoff._request_bytes(adapter.requests[0])
    context = json.loads(adapter.requests[0].messages[1].text)
    assert context["sources"].keys() == context["source_pages"].keys()


def test_compact_limit_counts_page_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = Adapter()
    adapter.config_id = "copilot-sol-medium"
    loop = handoff.HandoffExecutor(tmp_path, adapter=adapter, cap_usd=Decimal(10), check=check)
    current = replace(task(), module_id="CP-3", handoffs={})
    hashes = {"S1.txt": hashlib.sha256(current.sources["S1.txt"]).hexdigest()}
    system = handoff._module_system(
        current.instructions, searching=False, looking=False, compact=True
    )
    legacy = handoff._seed_history(system, current.run, "CP-3", hashes)
    tools = loop._module_tools(current, False, False)
    effort = loop._effort(current)
    encoded = loop._seed_request(current, legacy, tools, effort)
    limit = handoff.prompt_tokens_estimate(len(encoded), adapter.config_id)
    monkeypatch.setattr(handoff, "COMPACT_INPUT_LIMIT", limit)
    assert loop._seed_request(current, legacy, tools, effort) == encoded
    with pytest.raises(ValueError, match="compact prompt exceeds"):
        loop(current)
    assert not adapter.requests
    assert not list(tmp_path.glob("modules/*/invocation.json"))


def test_parse_once_after_cache_eviction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sources = {"a.txt": b"aaaaaa", "b.txt": b"bbbbbb"}
    current = replace(task(), module_id="CP-0", sources=sources, handoffs={})
    adapter = Adapter(turn(handoff.ToolCall("w", "write_handoff", {"markdown": GOOD.decode()})))
    loop = handoff.HandoffExecutor(tmp_path, adapter=adapter, cap_usd=Decimal(10), check=check)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    monkeypatch.setattr(handoff, "_PAGE_TEXT_CHARS", 10)
    parsed = []
    reader = handoff._read_pages

    def record(name: str, raw: bytes, **options) -> list[str]:
        parsed.append(name)
        return reader(name, raw, **options)

    monkeypatch.setattr(handoff, "_read_pages", record)
    assert loop(current) == GOOD
    assert len(handoff._PAGE_TEXT) == 1
    assert parsed == list(sources)


def test_pricing_refuses_swapped_symlink(tmp_path: Path) -> None:
    issuer = tmp_path / "issuer"
    issuer.mkdir()
    note = issuer / "note.txt"
    note.write_bytes(b"notes")
    directory = tmp_path / "out"
    pins, staged, _, _ = cpos_launch._issuer_files(issuer, tmp_path / "context", directory)
    outside = tmp_path / "outside.txt"
    outside.write_bytes(note.read_bytes())
    note.unlink()
    note.symlink_to(outside)
    config = next(k for k in cpos_launch.CONFIGS if k != cpos_launch.HOST)
    with pytest.raises(ValueError, match="symlink"):
        cpos_launch._first_call_hold(
            config,
            task().run,
            {"CP-0": b"read notes"},
            pins,
            directory=directory,
            staged=staged,
            high=frozenset(),
            web_search=False,
        )


@pytest.mark.parametrize("count", [True, False, -1, 1.5])
def test_seed_refuses_invalid_page_counts(count: float) -> None:
    with pytest.raises(ValueError, match="non-negative integers"):
        handoff._seed_history(
            "system",
            task().run,
            "CP-0",
            {"note.txt": "a" * 64},
            source_pages={"note.txt": count},
        )


def test_pricing_refuses_absolute_path(tmp_path: Path) -> None:
    note = tmp_path / "note.txt"
    raw = b"notes"
    note.write_bytes(raw)
    pins = {"note.txt": HandoffInput(path=str(note), sha256=hashlib.sha256(raw).hexdigest())}
    with pytest.raises(ValueError, match="absolute"):
        cpos_launch._cp0_page_counts(
            tmp_path, pins, {}, page_counts={"note.txt": (pins["note.txt"].sha256, 1)}
        )


def test_non_host_first_hold_matches_seed(tmp_path: Path) -> None:
    current = task()
    config = next(k for k in cpos_launch.CONFIGS if k != cpos_launch.HOST)
    raw = b"x" * 12000 + b"closing"
    digest = hashlib.sha256(raw).hexdigest()
    pins = {"notes.txt": HandoffInput(path="notes.txt", sha256=digest)}
    assert cpos_launch._first_call_hold(
        config,
        current.run,
        {"CP-0": current.instructions},
        pins,
        directory=tmp_path,
        staged={"notes.txt": raw},
        high=frozenset(),
        web_search=False,
    ) == handoff.first_handoff_reservation(
        current.run,
        current.instructions,
        {"notes.txt": digest},
        source_pages={"notes.txt": 2},
        config=config,
        max_output=cpos_launch.output_limit(config),
        effort=cpos_launch.CONFIGS[config].effort,
    )


def test_launch_parse_once_above_cache_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_cpos_launch import context_file

    folder = tmp_path / "issuer"
    folder.mkdir()
    for letter in ("a", "b"):
        (folder / f"{letter}.txt").write_text(letter * 25_000_001)
    context = context_file(tmp_path)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    parsed = []
    reader = handoff._read_pages

    def record(name: str, raw: bytes, **options) -> list[str]:
        parsed.append(name)
        return reader(name, raw, **options)

    def check_price(run, instructions, hashes, **options):
        source_pages = options["source_pages"]
        max_output = options["max_output"]
        assert source_pages == {
            "a.txt": 2084,
            "b.txt": 2084,
            cpos_launch.CONTEXT_SOURCE_ID: 1,
        }
        system = handoff._module_system(instructions, searching=False, looking=False, compact=False)
        history = handoff._seed_history(system, run, "CP-0", hashes, source_pages=source_pages)
        seed = handoff.redacted_request(
            handoff.Redactor(),
            handoff.TurnRequest(tuple(history), handoff.TOOLS, max_output, options["effort"]),
        )
        expected = handoff.handoff_reservation_usd(
            options["config"], len(handoff._request_bytes(seed)), max_output
        )
        prices.append(expected)
        return handoff.first_handoff_reservation(run, instructions, hashes, **options)

    prices = []
    monkeypatch.setattr(handoff, "_read_pages", record)
    monkeypatch.setattr(cpos_launch, "first_handoff_reservation", check_price)
    prepared = cpos_launch.prepare(context, folder, tmp_path / "out", config="sol-medium", cap="15")
    assert prices == [prepared.hold]
    assert [name for name in parsed if name.endswith(".txt")] == ["a.txt", "b.txt"]


def test_refreshed_workbook_rejects_stale_page_count(tmp_path: Path) -> None:
    from deploy_workflow.sector_rv_refresh import RefreshReceipt, SectorRvCheck

    folder = tmp_path / "issuer"
    folder.mkdir()
    name = "figures.xlsx"
    Workbook().save(folder / name)
    counts = {}
    pins, _, _, covers = cpos_launch._issuer_files(
        folder, tmp_path / "context.json", tmp_path / "out", page_counts=counts
    )
    original = pins[name].sha256
    assert counts == {name: (original, 1)}
    snapshot = _inputs()[name]
    digest = hashlib.sha256(snapshot).hexdigest()
    refresh = SectorRvCheck(
        workbooks=(RefreshReceipt("refreshed", name, original, digest),),
        snapshots={name: snapshot},
    )
    staged = cpos_launch._apply_sector_rv(pins, covers, refresh)
    assert cpos_launch._cp0_page_counts(tmp_path, pins, staged, page_counts=counts) == {name: 2}


@pytest.mark.parametrize("count", [True, 0, -1, 1.5])
def test_invalid_retained_count_requires_verified_bytes(tmp_path: Path, count: int) -> None:
    name = "note.txt"
    digest = hashlib.sha256(b"original").hexdigest()
    pins = {name: HandoffInput(path=name, sha256=digest)}
    with pytest.raises(ValueError, match="cpos_input_changed"):
        cpos_launch._cp0_page_counts(
            tmp_path, pins, {name: b"changed"}, page_counts={name: (digest, count)}
        )


def test_cover_only_skips_page_counts(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("notes")
    counts = {}
    cpos_launch._issuer_files(
        tmp_path, tmp_path / "context.json", tmp_path / "out", cover_only=True, page_counts=counts
    )
    assert counts == {}
