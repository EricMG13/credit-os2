"""Answer key for `tools/credit_snapshot_preview.py`: the command line that writes a finished
run's interactive Credit Snapshot as one standalone HTML file (slice C1, brief C).

SYNTHETIC: the run is the key's invented "Northbridge" case (`tests/credit_snapshot_case.py`);
`snapshot.js` and `snapshot.css` are invented stand-ins for the built bundle. Expected values are
written here by hand: exit 0 and a standalone page for a valid run, exit 2 with a one-line message
and no traceback for a missing run, a refused run or a missing asset.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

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
