"""Quality loop F-ORC-010: issuer source intake and links. SYNTHETIC files; offline preparation."""

from pathlib import Path

from deploy_workflow.owners.cpos_launch import LaunchRefused, prepare
from tests.test_cpos_launch import context_file, issuer_folder


def test_a_symlink_out_of_the_sources_folder_is_not_silently_pinned(tmp_path: Path) -> None:
    outside = tmp_path / "outside" / "secret.txt"
    outside.parent.mkdir()
    outside.write_text("SECRET")
    folder = issuer_folder(tmp_path)
    (folder / "leak.txt").symlink_to(outside)

    try:
        prepared = prepare(
            context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15"
        )
    except LaunchRefused as refused:
        assert "leak.txt" in str(refused)
        return

    pinned = {name: (tmp_path / "out" / pin.path).resolve() for name, pin in
              prepared.plan.sources.items()}  # fmt: skip
    assert outside.resolve() not in pinned.values(), pinned
    assert "leak.txt" in prepared.ignored
