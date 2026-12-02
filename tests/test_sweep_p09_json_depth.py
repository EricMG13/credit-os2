"""Too-deep JSON in run files is named unreadable, never a RecursionError."""

import hashlib
from types import SimpleNamespace

import pytest

from deploy_workflow import library_index
from deploy_workflow import model_handoff_delivery as mhd
from deploy_workflow.credit_os_chips import read_pages

DEEP = b"[" * 100_000 + b"]" * 100_000


def test_read_pages_names_deep_json_unreadable() -> None:
    pages, reason = read_pages(b'{"page": 1, "text": ' + DEEP + b"}\n")
    assert pages == {}
    assert reason is not None
    assert reason.startswith("source text unreadable: RecursionError")


def test_pack_of_names_deep_pack_not_valid_json(tmp_path, monkeypatch) -> None:
    from library_fixtures import make_run, method, with_changes

    from deploy_workflow import update_library

    monkeypatch.setattr(library_index, "current_method", lambda: method())
    make_run(tmp_path, "run-a")
    with_changes(make_run(tmp_path, "run-b"), pack=DEEP)
    library = update_library.update_library(tmp_path)
    assert [r["id"] for r in library.runs] == ["run-a", "run-b"]
    record = {r["id"]: r for r in library.runs}["run-b"]
    pack, problem = update_library.pack_of(tmp_path, record, library.deliveries["run-b"])
    assert pack is None
    assert problem == f"{record['changes']['pack']['path']} is not valid JSON"


def test_call_records_keeps_a_deep_line_as_an_empty_record_and_counts_it(
    tmp_path, monkeypatch
) -> None:
    from library_fixtures import make_run, method

    monkeypatch.setattr(library_index, "current_method", lambda: method())
    run = make_run(tmp_path, "run-a")
    (run / "live").mkdir(exist_ok=True)
    (run / "live" / "calls.jsonl").write_bytes(DEEP + b"\n")
    assert library_index.call_records(run) == [{}]
    execution = library_index.execution_record(run)
    # execution_record writes spend "0" (not None) once any call exists, and counts the
    # call with no settled charge as an unknown charge.
    assert (execution["calls"], execution["spend_usd"], execution["unknown_charges"]) == (
        1,
        "0",
        1,
    )
    library = library_index.build_library(tmp_path, tmp_path / "pages", method())
    assert [r["id"] for r in library.runs] == ["run-a"]
    assert library.excluded == []


def test_build_model_names_a_too_deep_forecast_exact_unreadable() -> None:
    headings = ("Request", "Sources", "Findings", "Calculations", "Gaps", "Next module")

    def handoff(title: str) -> bytes:
        body = [f"## {h}\n\nbody" for h in headings]
        return "\n".join([f"# {title}", *body, ""]).encode()

    raw = {
        "annual": handoff("Acme Corp CP-1"),
        "current_synthesis": handoff("Acme Corp CP-2"),
        "forecast_exact": DEEP,
        "forecast": b"x",
    }
    specs = {k: SimpleNamespace(sha256=hashlib.sha256(v).hexdigest()) for k, v in raw.items()}
    run = SimpleNamespace(issuer_name="Acme Corp", issuer_id="acme")
    layout = SimpleNamespace(anchors={}, rows={})
    with pytest.raises(ValueError) as caught:
        mhd.build_model(run, specs, raw, layout)  # type: ignore[arg-type]
    assert str(caught.value).startswith("model_input_unreadable: forecast_exact")
