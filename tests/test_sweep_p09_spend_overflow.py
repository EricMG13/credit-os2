"""A charge too large to add is an unknown charge; it never stops the library publication."""

import json

import pytest

from deploy_workflow import library_index


@pytest.mark.parametrize(
    ("charges", "spend", "unknown"),
    [
        (["1E+20000000", "0.25"], "0.25", 1),
        (["0.10", "0.205"], "0.305", 0),
        (["9E+999999", "9E+999999"], None, 1),
    ],
)
def test_huge_charge_is_counted_unknown_and_run_is_listed(
    tmp_path, monkeypatch, charges, spend, unknown
) -> None:
    from library_fixtures import make_run, method

    monkeypatch.setattr(library_index, "current_method", lambda: method())
    run = make_run(tmp_path, "run-a")
    (run / "live").mkdir(exist_ok=True)
    lines = [json.dumps({"settled_usd": c}) for c in charges]
    (run / "live" / "calls.jsonl").write_text("\n".join(lines) + "\n")
    library = library_index.build_library(tmp_path, tmp_path / "pages", method())
    assert [r["id"] for r in library.runs] == ["run-a"]
    assert library.excluded == []
    execution = library_index.execution_record(run)
    assert execution["calls"] == 2
    assert execution["unknown_charges"] == unknown
    if spend is None:
        assert len(execution["spend_usd"]) > 0
    else:
        assert execution["spend_usd"] == spend
