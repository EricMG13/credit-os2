"""Root-cause probe on main: a linked request folder is still refused, and nothing is written."""

import pytest
import test_cpos_launch_host as host

offline = host.offline


@pytest.mark.parametrize("relative", ["requests", "requests/CP-0"])
def test_a_linked_folder_is_refused_before_anything_is_written(tmp_path, capsys, relative):
    argv = host.host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    (outside := tmp_path / "outside").mkdir()
    (link := tmp_path / "out" / relative).parent.mkdir(parents=True)
    link.symlink_to(outside, target_is_directory=True)
    step = host.launch(argv, capsys)
    print("PROBE linked:", relative, step.code, step.err.strip())
    assert step.code == 2 and "is a linked request folder" in step.err
    assert not list(outside.iterdir())
