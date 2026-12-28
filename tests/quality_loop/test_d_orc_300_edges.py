"""D-ORC-300 edges: links under the sources folder. SYNTHETIC files; offline preparation."""

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch import LaunchRefused, Prepared, prepare, read_documents
from tests.test_cpos_launch import context_file, issuer_folder


def _prepare(tmp_path: Path, folder: Path) -> Prepared:
    return prepare(context_file(tmp_path), folder, tmp_path / "out", config="sol-medium", cap="15")


def _outside(tmp_path: Path) -> Path:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "other.txt").write_text("Not an issuer file.")
    return outside


def test_every_link_that_leaves_the_folder_is_named_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    outside = _outside(tmp_path)
    folder = issuer_folder(tmp_path)
    (folder / "leak.txt").symlink_to(outside / "other.txt")
    (folder / "filings/second.md").symlink_to(Path("../../outside/other.txt"))
    # A link left unread by its name or type still leaves the folder.
    (folder / "_skipped.bin").symlink_to(outside / "other.txt")
    # A link to a link that stays inside, whose end is outside.
    (folder / "chain.txt").symlink_to(folder / "leak.txt")

    with pytest.raises(LaunchRefused) as prepared:
        _prepare(tmp_path, folder)
    with pytest.raises(LaunchRefused) as read:
        read_documents(folder)

    for refused in (str(prepared.value), str(read.value)):
        for name in ("leak.txt", "filings/second.md", "_skipped.bin", "chain.txt"):
            assert name in refused
        assert "outside/other.txt" not in refused
    assert not (tmp_path / "out").exists()


def test_a_linked_folder_that_leaves_the_folder_is_refused(tmp_path: Path) -> None:
    folder = issuer_folder(tmp_path)
    (folder / "filings/elsewhere").symlink_to(_outside(tmp_path), target_is_directory=True)

    with pytest.raises(LaunchRefused, match="filings/elsewhere"):
        _prepare(tmp_path, folder)
    with pytest.raises(LaunchRefused, match="filings/elsewhere"):
        read_documents(folder)


def test_a_prepared_run_is_not_resumed_once_a_link_leaves_the_folder(tmp_path: Path) -> None:
    folder = issuer_folder(tmp_path)
    first = _prepare(tmp_path, folder)
    held = first.manifest.read_bytes()
    (folder / "leak.txt").symlink_to(_outside(tmp_path) / "other.txt")

    with pytest.raises(LaunchRefused, match="leak.txt"):
        _prepare(tmp_path, folder)
    assert first.manifest.read_bytes() == held


def test_links_that_stay_inside_the_folder_keep_working(tmp_path: Path) -> None:
    folder = issuer_folder(tmp_path)
    (folder / "copy.txt").symlink_to(Path("annual.txt"))
    (folder / "again").symlink_to(folder / "filings", target_is_directory=True)

    sources = _prepare(tmp_path, folder).plan.sources

    assert sources["copy.txt"].sha256 == sources["annual.txt"].sha256
    assert "filings/notes.md" in sources


def test_a_sources_folder_reached_through_a_link_keeps_working(tmp_path: Path) -> None:
    folder = issuer_folder(tmp_path)
    (folder / "copy.txt").symlink_to(folder.resolve() / "annual.txt")
    alias = tmp_path / "alias"
    alias.symlink_to(folder, target_is_directory=True)

    prepared = _prepare(tmp_path, alias)

    assert {"annual.txt", "copy.txt", "filings/notes.md"} <= set(prepared.plan.sources)
    assert read_documents(alias).documents
