"""D-ORC-302 (D256): a run holding an accepted forecast block (CP-2G's, or CP-1's own layer-1 one)
with no `scale` over a CP-1 in a unit other than millions publishes no forecast model, and says the
scale is missing. Synthetic: the fake provider proves wiring only."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import test_cpos_launch as launcher
from test_cpos_launch import (
    BASE,
    RULING,
    forecast_run,
    layer1_block,
    named_forecast_block,
    printed,
    provider,
)
from test_update_library import data_of

from deploy_workflow import credit_snapshot, update_library
from deploy_workflow.handoff_delivery import deliver, verify_delivery
from deploy_workflow.owners import cpos, cpos_forecast, cpos_launch

__all__ = ["provider"]  # the launcher's fake provider fixture, borrowed

MISSING = "state no `scale`"
FIGURES = {"forecast_exact.json", "calculation.json"}


def _cp1_in(monkeypatch, unit: str) -> None:
    """The fake CP-1 prints every base operand's row in `unit`."""
    written = launcher.forecast_answer

    def answer(context, routes, block, cp1_block=None):
        text = written(context, routes, block, cp1_block)
        if context["module_id"] != "CP-1":
            return text
        head = "| Base | FY2025 |\n| --- | --- |"
        assert head in text
        text = text.replace(head, "| Base | FY2025 | Unit |\n| --- | --- | --- |")
        for key, value in BASE.items():
            row = f"| {key} | {printed(key, value)} |"
            text = text.replace(row, f"{row} {unit} |")
        return text

    monkeypatch.setattr(launcher, "forecast_answer", answer)


def _accepted_as_before(patched) -> None:
    """Acceptance as it was before it asked a new block for `scale` over another unit."""
    patched.setattr(cpos_launch, "_unstated_scale", lambda *_: ())


def _files(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def _completion(out: Path) -> dict:
    (record,) = out.glob("completed-*.json")
    return json.loads(record.read_text())


def _delivery(out: Path) -> Path:
    (folder,) = (out / "deliveries").iterdir()
    return folder


def _again(tmp_path: Path, out: Path, pathway: str = "distressed_restructuring") -> list[str]:
    """`forecast_run`'s launch once more, over the files it already wrote."""
    return [
        *("--context", str(tmp_path / "context.json"), "--sources", str(tmp_path / "issuer")),
        *("--config", "sol-medium", "--cap", launcher.LAUNCH_CAP.get(pathway, "15")),
        *("--out", str(out), "--live", "--ruling", str(RULING), "--modules", "CP-2G"),
    ]


def _assert_withheld(out: Path, stderr: str) -> None:
    assert not FIGURES & {p.name for p in _delivery(out).iterdir()}
    receipt = json.loads((_delivery(out) / "delivery.json").read_text())
    assert "cp_forecast_published" not in receipt
    completed = _completion(out)
    assert completed["cp_forecast_published"] is False
    assert MISSING in completed["forecast_failure"]
    assert f"Model not published: {completed['forecast_failure']}" in stderr


def test_a_first_publication_withholds_the_model_and_names_the_scale(
    tmp_path, provider, capsys, monkeypatch
):
    _cp1_in(monkeypatch, "US$ thousands")
    _accepted_as_before(monkeypatch)
    code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
    assert code == 0, seen.err
    _assert_withheld(out, seen.err)
    assert data_of(tmp_path)["workspace"]["models"] == []


def test_a_resume_of_an_undelivered_run_withholds_the_model_and_keeps_its_responses(
    tmp_path, provider, capsys, monkeypatch
):
    _cp1_in(monkeypatch, "US$ thousands")
    with monkeypatch.context() as earlier:
        _accepted_as_before(earlier)

        def stopped(_):
            raise ValueError("stopped before delivery")

        earlier.setattr(cpos, "delivery_files", stopped)
        code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
        assert code != 0 and "stopped before delivery" in seen.err
    retained = _files(out / "requests")
    calls = len(provider.calls)
    assert cpos_launch.main(_again(tmp_path, out)) == 0
    _assert_withheld(out, capsys.readouterr().err)
    assert len(provider.calls) == calls
    assert _files(out / "requests") == retained


def _completed_before(tmp_path, provider, capsys, monkeypatch) -> Path:
    """A run completed before D256: its delivery publishes the unlabelled model."""
    _cp1_in(monkeypatch, "US$ thousands")
    with monkeypatch.context() as earlier:
        _accepted_as_before(earlier)
        earlier.setattr(cpos_forecast, "require_stated_scale", lambda *_: None, raising=False)
        code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block())
        assert code == 0, seen.err
        assert FIGURES <= {p.name for p in _delivery(out).iterdir()}
    return out


def test_the_library_publishes_no_model_of_a_completed_run(tmp_path, provider, capsys, monkeypatch):
    out = _completed_before(tmp_path, provider, capsys, monkeypatch)
    before = _files(out)
    update_library.update_library(tmp_path)
    data = data_of(tmp_path)
    assert data["workspace"]["models"] == []
    (run,) = (r for r in data["workspace"]["runs"].values() if r["folder"] == out.name)
    assert MISSING in run["forecastWithheld"]
    assert run["evidence"]["downloads"] == []
    (listed,) = (r for r in data["catalogue"]["real"] if r["id"] == out.name)
    assert [a["kind"] for a in listed["artifacts"]] == ["report"]
    assert not [f for f in listed["files"] if Path(f["name"]).name in FIGURES]
    snapshot = credit_snapshot.load_run(out, [])
    assert not FIGURES & set(snapshot.model_files)
    # The historical folder is read, never rewritten, and its delivery still re-derives.
    assert _files(out) == before
    manifest = next(out.glob("delivery-*.json"))
    assert verify_delivery(manifest, _delivery(out)) == _delivery(out) / "delivery.json"


def test_running_a_completed_folder_again_says_the_model_is_withheld(
    tmp_path, provider, capsys, monkeypatch
):
    out = _completed_before(tmp_path, provider, capsys, monkeypatch)
    before = _files(out)
    calls = len(provider.calls)
    assert cpos_launch.main(_again(tmp_path, out)) == 0
    seen = capsys.readouterr()
    assert "Forecast model withheld" in seen.err and MISSING in seen.err
    assert len(provider.calls) == calls
    assert _files(out) == before
    assert data_of(tmp_path)["workspace"]["models"] == []


def test_a_new_publication_from_an_earlier_manifest_is_refused(
    tmp_path, provider, capsys, monkeypatch
):
    out = _completed_before(tmp_path, provider, capsys, monkeypatch)
    manifest = next(out.glob("delivery-*.json"))
    with pytest.raises(ValueError, match=MISSING):
        deliver(manifest, out / "again")
    assert not (out / "again").exists()


UNAFFECTED = {
    "no scale over millions": ("US$m", {}),
    "thousands with scale": ("US$ thousands", {"scale": 1000, "currency": "USD"}),
}


@pytest.mark.parametrize("case", UNAFFECTED.values(), ids=UNAFFECTED)
def test_other_blocks_are_published_as_before(tmp_path, provider, capsys, monkeypatch, case):
    unit, changes = case
    _cp1_in(monkeypatch, unit)
    code, out, seen = forecast_run(tmp_path, provider, capsys, named_forecast_block(**changes))
    assert code == 0, seen.err
    assert FIGURES <= {p.name for p in _delivery(out).iterdir()}
    assert _completion(out)["forecast_failure"] is None
    data = data_of(tmp_path)
    (model,) = data["workspace"]["models"]
    assert model["cashflow"] is not None
    (run,) = (r for r in data["workspace"]["runs"].values() if r["folder"] == out.name)
    assert "forecastWithheld" not in run
    assert FIGURES <= set(credit_snapshot.load_run(out, []).model_files)


def test_an_all_null_block_keeps_its_own_reason(tmp_path, provider, capsys, monkeypatch):
    _cp1_in(monkeypatch, "US$ thousands")
    drivers = {
        name: {
            "values": [None, None, None],
            "category": "Analyst Interpretation",
            "rationale": "x",
            "limitation": "No basis.",
        }
        for name in launcher.PATHS
    }
    block = named_forecast_block(base_drivers=drivers, downside_shock=None)
    code, out, seen = forecast_run(tmp_path, provider, capsys, block)
    assert code == 0, seen.err
    assert "gives no forecast drivers" in _completion(out)["forecast_failure"]


LAYER1, LAYER1_PATHWAY = ("CP-1", "CP-MODEL"), "covenant_refinancing"


def _layer1_run(tmp_path, provider, capsys, **changes):
    """A run whose forecast is CP-1's own layer-1 block: no CP-2G."""
    code, out, seen = forecast_run(
        *(tmp_path, provider, capsys, None),
        modules=LAYER1,
        cp1_block=layer1_block(**changes),
        pathway=LAYER1_PATHWAY,
    )
    assert code == 0, seen.err
    assert not (_delivery(out) / "CP-2G.md").exists()
    return out


def _layer1_completed(tmp_path, provider, capsys, monkeypatch, unit: str, **changes) -> Path:
    """A completed layer-1 run whose delivery holds its model, as runs made before D256 do."""
    _cp1_in(monkeypatch, unit)
    with monkeypatch.context() as earlier:
        # Absent here; a tree that also withholds every new unscaled layer-1 block has it.
        earlier.setattr(cpos_forecast, "require_layer1_scale", lambda *_: None, raising=False)
        earlier.setattr(cpos_forecast, "require_stated_scale", lambda *_: None, raising=False)
        out = _layer1_run(tmp_path, provider, capsys, **changes)
    assert FIGURES <= {p.name for p in _delivery(out).iterdir()}
    assert _completion(out)["cp_forecast_published"] is True
    return out


def test_the_library_publishes_no_layer1_model_of_a_completed_run(
    tmp_path, provider, capsys, monkeypatch
):
    out = _layer1_completed(tmp_path, provider, capsys, monkeypatch, "US$ thousands")
    before = _files(out)
    update_library.update_library(tmp_path)
    data = data_of(tmp_path)
    assert data["workspace"]["models"] == []
    (run,) = (r for r in data["workspace"]["runs"].values() if r["folder"] == out.name)
    assert MISSING in run["forecastWithheld"]
    assert run["evidence"]["downloads"] == []
    (listed,) = (r for r in data["catalogue"]["real"] if r["id"] == out.name)
    assert [a["kind"] for a in listed["artifacts"]] == ["report"]
    assert not [f for f in listed["files"] if Path(f["name"]).name in FIGURES]
    assert not FIGURES & set(credit_snapshot.load_run(out, []).model_files)
    assert _files(out) == before
    manifest = next(out.glob("delivery-*.json"))
    assert verify_delivery(manifest, _delivery(out)) == _delivery(out) / "delivery.json"


def test_a_new_publication_from_an_earlier_layer1_manifest_is_refused(
    tmp_path, provider, capsys, monkeypatch
):
    out = _layer1_completed(tmp_path, provider, capsys, monkeypatch, "US$ thousands")
    manifest = next(out.glob("delivery-*.json"))
    with pytest.raises(ValueError, match=MISSING):
        deliver(manifest, out / "again")
    assert not (out / "again").exists()
    assert not (out / "again" / "forecast_exact.json").exists()


def test_deliver_leaves_no_forecast_layer1_manifest_untouched(
    tmp_path, provider, capsys, monkeypatch
):
    out = _layer1_completed(tmp_path, provider, capsys, monkeypatch, "US$ thousands")
    manifest = next(out.glob("delivery-*.json"))
    payload = json.loads(manifest.read_text())
    payload["forecast"] = False
    no_forecast = out / "delivery-no-forecast.json"
    no_forecast.write_text(json.dumps(payload))
    receipt = deliver(no_forecast, out / "again-no-forecast")
    assert receipt.is_file()
    assert not (out / "again-no-forecast" / "forecast_exact.json").exists()


def test_running_a_completed_layer1_folder_again_says_the_model_is_withheld(
    tmp_path, provider, capsys, monkeypatch
):
    out = _layer1_completed(tmp_path, provider, capsys, monkeypatch, "US$ thousands")
    before = _files(out)
    calls = len(provider.calls)
    argv = _again(tmp_path, out, LAYER1_PATHWAY)
    argv[argv.index("--modules") + 1 :] = LAYER1
    assert cpos_launch.main(argv) == 0
    seen = capsys.readouterr()
    assert "Forecast model withheld" in seen.err and MISSING in seen.err
    assert len(provider.calls) == calls
    assert _files(out) == before


@pytest.mark.parametrize("case", UNAFFECTED.values(), ids=UNAFFECTED)
def test_other_completed_layer1_blocks_stay_published(
    tmp_path, provider, capsys, monkeypatch, case
):
    unit, changes = case
    out = _layer1_completed(tmp_path, provider, capsys, monkeypatch, unit, **changes)
    assert _completion(out)["forecast_failure"] is None
    update_library.update_library(tmp_path)
    data = data_of(tmp_path)
    (model,) = data["workspace"]["models"]
    assert model["cashflow"] is not None
    (run,) = (r for r in data["workspace"]["runs"].values() if r["folder"] == out.name)
    assert "forecastWithheld" not in run
    assert FIGURES <= set(credit_snapshot.load_run(out, []).model_files)
    again = deliver(next(out.glob("delivery-*.json")), out / "again")
    assert FIGURES <= {p.name for p in again.parent.iterdir()}


def test_cp2g_with_scale_publishes_even_when_cp1_layer1_lacks_scale(
    tmp_path, provider, capsys, monkeypatch
):
    """#358 + #427: CP-2G's stated-scale block wins over an unscaled CP-1 layer-1 block."""
    _cp1_in(monkeypatch, "US$ thousands")
    code, out, seen = forecast_run(
        tmp_path,
        provider,
        capsys,
        named_forecast_block(scale=1000, currency="USD"),
        modules=("CP-2G", "CP-MODEL"),
        cp1_block=launcher.layer1_block(),
    )
    assert code == 0, seen.err
    assert FIGURES <= {p.name for p in _delivery(out).iterdir()}
    assert _completion(out)["cp_forecast_published"] is True
    update_library.update_library(tmp_path)
    data = data_of(tmp_path)
    (model,) = data["workspace"]["models"]
    assert model["cashflow"] is not None
    (run,) = (r for r in data["workspace"]["runs"].values() if r["folder"] == out.name)
    assert "forecastWithheld" not in run


def test_unscaled_cp2g_over_thousands_is_withheld_even_when_cp1_states_scale(
    tmp_path, provider, capsys, monkeypatch
):
    """#358 + #427: CP-2G without scale over thousands is withheld even if CP-1 states scale."""
    _cp1_in(monkeypatch, "US$ thousands")
    _accepted_as_before(monkeypatch)
    code, out, seen = forecast_run(
        tmp_path,
        provider,
        capsys,
        named_forecast_block(),
        modules=("CP-2G", "CP-MODEL"),
        cp1_block=launcher.layer1_block(scale=1000, currency="USD"),
    )
    assert code == 0, seen.err
    _assert_withheld(out, seen.err)
    update_library.update_library(tmp_path)
    data = data_of(tmp_path)
    assert data["workspace"]["models"] == []
    (run,) = (r for r in data["workspace"]["runs"].values() if r["folder"] == out.name)
    assert run["forecastWithheld"] == _completion(out)["forecast_failure"]


def test_library_keeps_both_withheld_paths_across_runs(tmp_path, provider, capsys, monkeypatch):
    """#358 + #427: delivered-model withholding and completion-time withholding coexist in one
    library build without shadowing or overwriting each other."""
    ws1 = tmp_path / "ws1"
    ws1.mkdir()
    out_cp2g = _completed_before(ws1, provider, capsys, monkeypatch)

    ws2 = tmp_path / "ws2"
    ws2.mkdir()
    monkeypatch.setattr(launcher, "AS_OF", "2025-12-31")
    code, out_l1, seen = forecast_run(
        ws2,
        provider,
        capsys,
        None,
        modules=("CP-1", "CP-MODEL"),
        cp1_block=launcher.layer1_block(),
        pathway="covenant_refinancing",
    )
    assert code == 0, seen.err
    assert not FIGURES & {p.name for p in _delivery(out_l1).iterdir()}
    l1_copy = ws1 / "runs" / "layer1-unscaled"
    shutil.copytree(out_l1, l1_copy)

    assert update_library.update_library(ws1).excluded == []
    data = data_of(ws1)
    assert data["workspace"]["models"] == []
    by_folder = {r["folder"]: r for r in data["workspace"]["runs"].values()}
    assert MISSING in by_folder[out_cp2g.name]["forecastWithheld"]
    l1_completion = _completion(l1_copy)
    assert l1_completion["cp_forecast_published"] is False
    assert by_folder[l1_copy.name]["forecastWithheld"] == l1_completion["forecast_failure"]


def test_library_and_deliver_compose_358_427_428(tmp_path, provider, capsys, monkeypatch):
    """#358 + #427 + #428: new unscaled Layer-1 (#358), older unscaled CP-2G (#427), and older
    unscaled Layer-1 (#428) runs all withhold figures and preserve distinct `forecastWithheld`
    reasons in one library build, while `deliver()` refuses both older manifests."""
    ws = tmp_path / "ws"
    ws.mkdir()
    with monkeypatch.context() as c427:
        out_427 = _completed_before(ws, provider, capsys, c427)

    ws_428 = tmp_path / "ws_428"
    ws_428.mkdir()
    with monkeypatch.context() as c428:
        c428.setattr(launcher, "AS_OF", "2025-06-30")
        out_428_src = _layer1_completed(ws_428, provider, capsys, c428, "US$ thousands")
    out_428 = ws / "runs" / "older-layer1"
    shutil.copytree(out_428_src, out_428)

    ws_358 = tmp_path / "ws_358"
    ws_358.mkdir()
    with monkeypatch.context() as c358_mp:
        c358_mp.setattr(launcher, "AS_OF", "2025-12-31")
        _cp1_in(c358_mp, "US$ thousands")
        out_358_src = _layer1_run(ws_358, provider, capsys)
    out_358 = ws / "runs" / "new-layer1"
    shutil.copytree(out_358_src, out_358)

    assert update_library.update_library(ws).excluded == []
    data = data_of(ws)
    assert data["workspace"]["models"] == []
    by_folder = {r["folder"]: r for r in data["workspace"]["runs"].values()}
    assert MISSING in by_folder[out_427.name]["forecastWithheld"]
    assert MISSING in by_folder[out_428.name]["forecastWithheld"]
    c358 = _completion(out_358)
    assert c358["cp_forecast_published"] is False
    assert by_folder[out_358.name]["forecastWithheld"] == c358["forecast_failure"]

    for old_dir in (out_427, out_428):
        manifest = next(old_dir.glob("delivery-*.json"))
        with pytest.raises(ValueError, match=MISSING):
            deliver(manifest, old_dir / "republish")
        assert not (old_dir / "republish").exists()
