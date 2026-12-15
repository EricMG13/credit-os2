"""Answer key for `tools/credit_snapshot_preview.py`: the command line that writes a finished
run's interactive Credit Snapshot as one standalone HTML file (slice C1, brief C).

SYNTHETIC: the run is the key's invented "Northbridge" case (`tests/credit_snapshot_case.py`);
`snapshot.js` and `snapshot.css` are invented stand-ins for the built bundle. Expected values are
written here by hand: exit 0 and a standalone page for a valid run, exit 2 with a one-line message
and no traceback for a missing run, a refused run or a missing asset.
"""

from __future__ import annotations

import errno
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Self

import credit_snapshot_case as cs
import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "credit_snapshot_preview.py"
PUBLIC = Path(__file__).resolve().parents[1] / "web" / "public"
DATA = re.compile(
    r'<script id="credit-snapshot-data" type="application/json">(.*?)</script>', re.DOTALL
)


def run_tool(*args: Path | str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> cs.Built:
    return cs.build_case(tmp_path_factory.mktemp("preview") / "case", cs.CASES["full"])


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    folder = tmp_path / "assets"
    folder.mkdir()
    (folder / "snapshot.js").write_text('window.ran=1;"use strict";\n', encoding="utf-8")
    (folder / "snapshot.css").write_text(
        '@font-face{font-family:"Geist";src:url("/fonts/Geist-Regular.woff2")}\nbody{}\n',
        encoding="utf-8",
    )
    return folder


def draw(built: cs.Built, assets: Path, out: Path) -> subprocess.CompletedProcess[str]:
    return run_tool(
        built.folder,
        out,
        "--standing-root",
        built.stores.standing.root,
        "--assets-dir",
        assets,
        "--public-dir",
        PUBLIC,
    )


def test_a_valid_run_becomes_one_standalone_page(built, assets, tmp_path):
    out = tmp_path / "deep" / "nested" / "snapshot.html"
    done = draw(built, assets, out)
    assert done.returncode == 0, done.stderr
    text = out.read_text(encoding="utf-8")
    assert text.startswith("<!doctype html>")
    assert 'url("/fonts/' not in text
    assert 'id="credit-snapshot-analyst"' in text
    hit = DATA.search(text)
    assert hit, "the data script is missing"
    payload = json.loads(hit.group(1))
    assert payload["schema"] == "credit-snapshot-html/1"
    assert built.case.issuer_name in json.dumps(payload)


def test_a_missing_run_folder_exits_2_with_one_line_and_no_traceback(built, assets, tmp_path):
    out = tmp_path / "out.html"
    done = run_tool(tmp_path / "no-such-run", out, "--assets-dir", assets, "--public-dir", PUBLIC)
    assert done.returncode == 2
    assert done.stderr.startswith("credit_snapshot_preview: ")
    assert "Traceback" not in done.stderr
    assert not out.exists()


def test_a_refused_run_folder_exits_2_and_writes_nothing(built, assets, tmp_path):
    empty = tmp_path / "unfinished"
    empty.mkdir()
    out = tmp_path / "out.html"
    done = run_tool(empty, out, "--assets-dir", assets, "--public-dir", PUBLIC)
    assert done.returncode == 2
    assert "Traceback" not in done.stderr
    assert done.stderr.startswith("credit_snapshot_preview: ")
    assert not out.exists()


def test_a_missing_asset_exits_2_and_writes_nothing(built, tmp_path):
    out = tmp_path / "out.html"
    done = run_tool(
        built.folder,
        out,
        "--standing-root",
        built.stores.standing.root,
        "--assets-dir",
        tmp_path / "no-assets",
        "--public-dir",
        PUBLIC,
    )
    assert done.returncode == 2
    assert "Traceback" not in done.stderr
    assert not out.exists()


def _clean_refusal(done: subprocess.CompletedProcess[str]) -> None:
    assert done.returncode == 2
    assert done.stderr.strip().splitlines()[-1].startswith("credit_snapshot_preview: ")
    assert "Traceback" not in done.stderr


def test_a_linked_output_is_refused_and_its_target_left_alone(built, assets, tmp_path):
    target = tmp_path / "precious.txt"
    target.write_text("keep", encoding="utf-8")
    out = tmp_path / "out.html"
    out.symlink_to(target)
    _clean_refusal(draw(built, assets, out))
    assert target.read_text(encoding="utf-8") == "keep"


def test_a_linked_run_folder_is_refused(built, assets, tmp_path):
    linked = tmp_path / "linked-run"
    linked.symlink_to(built.folder, target_is_directory=True)
    out = tmp_path / "out.html"
    _clean_refusal(run_tool(linked, out, "--assets-dir", assets, "--public-dir", PUBLIC))
    assert not out.exists()


def test_a_linked_bundle_script_exits_2_without_a_traceback_or_a_page(built, assets, tmp_path):
    real = tmp_path / "real.js"
    real.write_text("window.ran=1;\n", encoding="utf-8")
    (assets / "snapshot.js").unlink()
    (assets / "snapshot.js").symlink_to(real)
    out = tmp_path / "out.html"
    _clean_refusal(draw(built, assets, out))
    assert not out.exists()


def test_a_script_close_tag_in_the_bundle_exits_2_without_a_traceback_or_a_page(
    built, assets, tmp_path
):
    (assets / "snapshot.js").write_text("a='</script>';\n", encoding="utf-8")
    out = tmp_path / "out.html"
    _clean_refusal(draw(built, assets, out))
    assert not out.exists()


def test_a_dot_run_folder_finds_its_stores_from_the_resolved_path(built, assets, tmp_path):
    out = tmp_path / "out.html"
    done = subprocess.run(
        [sys.executable, str(TOOL), ".", str(out), "--assets-dir", str(assets)]
        + ["--public-dir", str(PUBLIC)],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
        cwd=built.folder,
    )
    assert "Traceback" not in done.stderr
    assert done.returncode == 0, done.stderr
    assert out.exists()


def test_a_flush_that_cannot_reach_the_disk_raises_and_leaves_no_temporary_file(
    tmp_path, monkeypatch
):
    spec = importlib.util.spec_from_file_location("credit_snapshot_preview_under_test", TOOL)
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)

    class FullDisk:
        def __init__(self, folder: Path) -> None:
            self.name = str(folder / "partial.tmp")
            Path(self.name).write_text("", encoding="utf-8")

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_: object) -> None:
            self.close()

        def write(self, _text: str) -> int:
            return 0

        def flush(self) -> None:
            raise OSError(errno.ENOSPC, "disk full")

        def close(self) -> None:
            raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(
        tool.tempfile, "NamedTemporaryFile", lambda *_, dir, **__: FullDisk(Path(dir))
    )
    with pytest.raises(OSError, match="disk full"):
        tool._write(tmp_path / "out.html", "<html></html>")
    assert list(tmp_path.iterdir()) == []
