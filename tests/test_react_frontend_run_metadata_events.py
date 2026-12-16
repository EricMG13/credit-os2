"""A long, well-formed events log is read; the byte limit stays the bound."""

import hashlib
import json
from pathlib import Path

import pytest

from deploy_workflow.inbox import runs
from deploy_workflow.library_index import Refused
from react_frontend import run_metadata


def _write(directory: Path, lines: list[str]) -> None:
    (directory / "events.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _line(number: int) -> str:
    return json.dumps({"event": "module_started", "module": f"CP-{number}"})


def test_a_log_of_fifteen_hundred_lines_is_read_whole(tmp_path: Path) -> None:
    _write(tmp_path, [_line(number) for number in range(1500)])
    events = run_metadata._events(run_metadata._Reads(tmp_path))
    assert events is not None
    assert len(events) == 1500
    assert events[1499] == {"event": "module_started", "module": "CP-1499"}


def test_a_torn_final_line_is_still_left_for_the_next_poll(tmp_path: Path) -> None:
    (tmp_path / "events.jsonl").write_text(
        "\n".join(_line(number) for number in range(1200)) + '\n{"event": "mod',
        encoding="utf-8",
    )
    events = run_metadata._events(run_metadata._Reads(tmp_path))
    assert events is not None and len(events) == 1200


def test_a_log_over_the_file_byte_limit_is_still_refused(tmp_path: Path) -> None:
    (tmp_path / "events.jsonl").write_bytes(b"{}\n" * (4 * 1024 * 1024 // 3 + 1))
    with pytest.raises((Refused, OSError, ValueError)):
        run_metadata._events(run_metadata._Reads(tmp_path))


HYBRID_CASES = [
    (audit, damage, log)
    for audit in ("CP-5Q0", "CP-5QL1", "CP-5QL2")
    for damage in ("", "missing", "changed")
    for log in ("live", "absent", "partial")
]


def hybrid_run(
    directory: Path, audit: str, damage: str, log: str, *, retained: bool = False
) -> tuple[runs.Record, list[dict[str, str | None]]]:
    """Write accepted attempts with the AK-8 producer identities fixed by the fixture."""
    record = runs.Record(
        id=directory.name,
        folder=directory.name,
        issuer_id="fixture",
        issuer_name="Fixture Issuer",
        pathway="custom",
        as_of="2026-09-30",
        status="finished",
        claimed_at="2026-12-16T09:00:00Z",
    )
    run = {
        "run_id": "fixture-2026-09-30-custom-copilot-sol-medium",
        "issuer_id": record.issuer_id,
        "issuer_name": record.issuer_name,
        "as_of": record.as_of,
        "pathway": record.pathway,
    }
    graph: dict[str, tuple[str, ...]] = {"CP-0": ()}
    if audit == "CP-5Q0":
        graph.update({"CP-5Q0": ("CP-0",), "CP-5": ("CP-0", "CP-5Q0")})
    else:
        layer_one = ("CP-0", "CP-1", "CP-1A")
        graph["CP-1"] = () if retained else ("CP-0",)
        graph["CP-1A"] = ("CP-0",)
        graph["CP-5QL1"] = layer_one
        graph["CP-2"] = layer_one
        graph["CP-5QL2"] = ("CP-2",)
        graph["CP-5"] = (*layer_one, "CP-2", "CP-5QL1", "CP-5QL2")
    instructions = "Recorded synthetic instructions."
    pins = {code: {"sha256": hashlib.sha256(instructions.encode()).hexdigest()} for code in graph}
    retained_pins: dict[str, dict[str, object]] = {}
    workflow = {"run": run, "instructions": pins, "sources": {}, "retained_handoffs": retained_pins}
    hashes: dict[str, str] = {}
    handoffs = {}
    expected: list[dict[str, str | None]] = []
    for code, producers in graph.items():
        raw = f"# {code}\n\n## Findings\n\n### Bottom line\nThe checks passed.\n".encode()
        digest = hashes[code] = hashlib.sha256(raw).hexdigest()
        upstream = {producer: hashes[producer] for producer in producers}
        reused = retained and code == "CP-1"
        if reused:
            retained_pins[code] = {
                "sha256": digest,
                "upstream": upstream,
                "source_hashes": {},
            }
        inputs = {
            "run": run,
            "module_id": code,
            "instructions": instructions,
            "sources": {},
            "handoffs": upstream,
            "retained_response_sha256": digest if reused else None,
        }
        fingerprint = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
        folder = directory / "requests" / code / fingerprint
        folder.mkdir(parents=True)
        (folder / "1.request.json").write_text(json.dumps({**inputs, "attempt": 1}))
        (folder / "1.review.json").write_text(json.dumps({"response_sha256": digest, "issues": []}))
        response = folder / "1.response.md"
        if code != audit or damage != "missing":
            response.write_bytes(b"changed audit bytes" if code == audit and damage else raw)
        if not code.startswith("CP-5Q"):
            handoffs[code] = {"path": response.relative_to(directory).as_posix(), "sha256": digest}
            verified = code != "CP-5" or not damage
            provenance = "retained-response" if reused else "new-response"
            expected.append(
                {
                    "module": code,
                    "assessment": "readable" if verified else None,
                    "provenance": provenance if verified else None,
                    "response_sha256": digest if verified else None,
                }
            )
    (directory / "workflow.json").write_text(json.dumps(workflow))
    (directory / "identity.json").write_text(json.dumps({"run": run}))
    if log != "live":
        delivery = json.dumps({"run": run, "handoffs": handoffs}).encode()
        digest = hashlib.sha256(delivery).hexdigest()
        (directory / f"delivery-{digest}.json").write_bytes(delivery)
        completion = {
            "kind": "cpos-markdown-delivery/1",
            "delivery_manifest_sha256": digest,
            "modules": {code: pin["path"] for code, pin in handoffs.items()},
        }
        raw = json.dumps(completion).encode()
        (directory / f"completed-{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    if log != "absent":
        events = []
        for code in graph:
            kind = "module_accepted" if log == "live" or code in handoffs else "module_started"
            events.append(json.dumps({"event": kind, "module": code}))
        _write(directory, events)
    return record, expected


@pytest.mark.parametrize(("audit", "damage", "log"), HYBRID_CASES)
def test_ak8_metadata_verifies_hybrid_provenance(tmp_path, audit, damage, log):
    record, expected = hybrid_run(tmp_path, audit, damage, log)
    assert run_metadata.module_outputs(tmp_path.resolve(), record) == expected
