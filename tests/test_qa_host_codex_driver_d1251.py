"""D1251 regression adapted from the saved S4a Manifest/--out probe."""

from test_cpos_launch_host import snapshot
from test_qa_host_codex_driver import case as driver_case
from test_qa_host_codex_driver_blocks import launcher as driver_launcher
from test_qa_host_codex_driver_blocks import readiness, waiting_step

case = driver_case
launcher = driver_launcher


def test_manifest_outside_explicit_out_is_refused(case, launcher, capsys):
    case.run.mkdir()
    other = case.folder / "other-run"
    other.mkdir()
    prefix = readiness(other, ("CP-0",))
    before = snapshot(other)

    # The directory mismatch must be reported before any request block is needed.
    code = launcher(waiting_step(prefix))

    assert code == 2
    error = capsys.readouterr().err
    assert "Manifest folder differs from --out" in error
    assert str(other) in error
    assert str(case.run) in error
    assert not case.calls
    assert snapshot(other) == before
