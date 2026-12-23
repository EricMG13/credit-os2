"""Sealed answer key for AE-3: the clean Work PC bundle, asset parity and the Windows file lock.

All data is synthetic. The tests without a marker hold today: runtime asset paths and the bounded
Signal replacement. The strict xfails fix these surfaces of the parts not built yet:

- `config/deployment_profile.json`: an object section for each of `WebSearchProvider`,
  `ModelConfigOverlay` and `SectorRvRefresher` (case and separators are free).
- `tools/synthetic_work_pc_refresher.py`: a command `WorkPcCommandRefresher` can run.
- D437: `RefreshRequest.rows` and `.bdp_cells`, `RefresherReply.bdp_cells_refreshed`, and the check
  outside the request (`docs/superpowers/specs/2026-12-07-last-items.md`, section 3.3).
- `tools/build_work_pc_bundle.py --output X.zip`: writes `X.zip` and `X.zip.sha256`
  (`<sha256>  <name>`, as `tools/package_react_windows.py` does), with entries at the ZIP's root.
- `tools/work_pc_doctor.py --json`: prints `{"checks": [{"name", "status", "detail"}]}`, `status`
  being `pass` or `fail`, and exits non-zero when a check fails. The drive check reads
  `ctypes.windll` as `storage_core` does.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import re
import runpy
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zipfile import ZipFile

import pytest
import yaml
from openpyxl.utils import get_column_letter
from rv_book_workbook import LOANS_HEADERS, Formula, _patch, loan_row, v3_book
from test_cpos_launch import ISSUER, issuer_folder
from test_sector_rv_refresh import _context_file
from test_signal_host_projection import _add_story, _kinds, _seed_store, _WindowsPermissionError

from deploy_workflow import method_scripts
from deploy_workflow import sector_rv_refresh as srv
from deploy_workflow.owners.cpos_launch import prepare
from deploy_workflow.platform_io import (
    RUNTIME_ASSET_DIR,
    RuntimeAssetEscape,
    iter_runtime_files,
    logical_asset_key,
    runtime_asset_dir,
    runtime_asset_path,
)
from deploy_workflow.signal import store
from react_frontend import signal_host
from react_frontend.coverage_engine import signal_projection
from react_frontend.signal_host import SignalHost, reconcile_coverage_projection

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "config" / "deployment_profile.json"
REFRESHER = ROOT / "tools" / "synthetic_work_pc_refresher.py"
BUILDER = ROOT / "tools" / "build_work_pc_bundle.py"
DOCTOR = ROOT / "tools" / "work_pc_doctor.py"
WORKFLOW = ROOT / ".github" / "workflows" / "windows-compat.yml"
CALCULATOR = method_scripts.LIQUIDITY_BRIDGE
SYMBOL = "web/public/symbol.svg"
FONT = "web/public/fonts/Geist-Regular.woff2"
LOCK_BUDGET_S = 1.5
LOAN_ROWS = range(6, 46)  # the `Loans` header is on row 5; row 6 is the issuer's own loan
MID_YTM = get_column_letter(LOANS_HEADERS.index("Mid YTM") + 1)
WINDOWS_PROOFS = {
    "consumes the bundle": r"download-artifact|build_work_pc_bundle",
    "checks its SHA-256": r"sha-?256",
    "unpacks it": r"expand-archive|extractall|unzip|tar -x",
    "boots it": r"work_pc_doctor|-m react_frontend",
    "runs pdf_windows.py": r"pdf_windows",
    "checks Windows ACLs": r"icacls|[^a-z]acl",
    "runs the lock harness": r"signal_host",
}


# --- C3: runtime asset paths (landed) -------------------------------------------------------------


@pytest.mark.parametrize("rel", [method_scripts.MANIFEST, SYMBOL])
def test_bundled_asset_wins_and_keeps_the_checkout_key(tmp_path: Path, rel: str) -> None:
    root = tmp_path.resolve()
    checkout, bundled = root / rel, root / RUNTIME_ASSET_DIR / rel
    for path in (checkout, bundled):
        assert runtime_asset_path(rel, root=root) == checkout  # until the bundled copy exists
        path.parent.mkdir(parents=True)
        path.write_text(str(path), encoding="utf-8")

    assert runtime_asset_path(rel, root=root) == bundled
    assert runtime_asset_dir(Path(rel).parent, root=root) == bundled.parent
    assert {logical_asset_key(path, root=root) for path in (checkout, bundled)} == {rel}


@pytest.mark.parametrize("rel", ["../secret.txt", "docs/../../secret.txt", r"web\..\..\secret.txt"])
def test_parent_traversal_is_refused(tmp_path: Path, rel: str) -> None:
    """The landed refusal of `..` is `ValueError`, the base class of `RuntimeAssetEscape`."""
    root = tmp_path / "bundle"
    (root / RUNTIME_ASSET_DIR).mkdir(parents=True)
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    for resolve in (runtime_asset_path, runtime_asset_dir):
        with pytest.raises(ValueError, match="invalid relative runtime asset path"):
            resolve(rel, root=root)
    with pytest.raises(ValueError, match="invalid relative runtime asset path"):
        logical_asset_key(root / RUNTIME_ASSET_DIR / "../../secret.txt", root=root)


@pytest.mark.parametrize("prefix", [RUNTIME_ASSET_DIR, ""], ids=["bundle", "checkout"])
def test_escaping_symlink_raises_runtime_asset_escape(tmp_path: Path, prefix: str) -> None:
    outside, link = tmp_path / "outside", tmp_path / "root" / prefix / "docs"
    outside.mkdir()
    (outside / "asset.md").write_text("outside", encoding="utf-8")
    link.parent.mkdir(parents=True)
    link.symlink_to(outside, target_is_directory=True)

    with pytest.raises(RuntimeAssetEscape):
        runtime_asset_path("docs/asset.md", root=tmp_path / "root")
    with pytest.raises(RuntimeAssetEscape):
        runtime_asset_dir("docs", root=tmp_path / "root")
    with pytest.raises(RuntimeAssetEscape):
        logical_asset_key(link / "asset.md", root=tmp_path / "root")


def test_altered_bundled_calculator_is_refused_not_replaced(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    shared = [f"{method_scripts.SHARED}{name}.py" for name in method_scripts.SHARED_MODULES]
    for rel in (method_scripts.MANIFEST, CALCULATOR, *shared):
        for base in (root, root / RUNTIME_ASSET_DIR):
            (base / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, base / rel)

    bundled = root / RUNTIME_ASSET_DIR / CALCULATOR
    loaded = method_scripts.load(CALCULATOR, root)
    assert loaded.script.__file__ == str(bundled)
    assert loaded.sha256 == hashlib.sha256((ROOT / CALCULATOR).read_bytes()).hexdigest()

    bundled.write_bytes(bundled.read_bytes() + b"\n")  # the checkout copy beside it stays valid
    with pytest.raises(method_scripts.ScriptRefused, match="not the registered ones"):
        method_scripts.load(CALCULATOR, root)


# --- P0-Q5: the bounded Signal replacement (landed) -----------------------------------------------


class _ReaderLock:
    """A Windows reader holding `target` open until `until`, on a clock only `sleep` moves."""

    def __init__(self, target: Path) -> None:
        self.target, self.now, self.until = target, 0.0, 0.0
        self.readable: list[Any] = []  # what a reader saw at each refused replacement
        self._replace = os.replace

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def replace(self, source: str | Path, target: str | Path) -> None:
        if Path(target) == self.target and self.now < self.until:
            self.readable.append(json.loads(self.target.read_text(encoding="utf-8")))
            raise _WindowsPermissionError(32)
        self._replace(source, target)


@pytest.fixture
def lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _ReaderLock:
    held = _ReaderLock(tmp_path / "coverage.json")
    monkeypatch.setattr(signal_projection, "monotonic", lambda: held.now)
    monkeypatch.setattr(signal_projection, "sleep", held.sleep)
    monkeypatch.setattr(os, "replace", held.replace)
    return held


@pytest.fixture
def hosted(tmp_path: Path, lock: _ReaderLock) -> Iterator[tuple[SignalHost, int]]:
    """A host over one public and one vendor story, and the vendor source's id."""
    vendor, _ = _seed_store(tmp_path)
    host = SignalHost(
        tmp_path, environ={}, projection_path=lock.target, publish_vendor_to_coverage=True
    )
    yield host, vendor
    host.close()


def test_fifty_locked_replacements_lose_no_valid_row(lock: _ReaderLock) -> None:
    for turn in range(50):
        candidate = {"stories": [{"id": str(row)} for row in range(turn + 1)]}
        started = lock.now
        lock.until = started + 0.05 * (turn % 9)  # held for 0 to 400 ms
        lock.readable.clear()
        signal_host._write_projection_atomic(lock.target, candidate)

        assert bool(lock.readable) is (turn % 9 > 0)
        assert all(len(seen["stories"]) == turn for seen in lock.readable)
        assert json.loads(lock.target.read_text(encoding="utf-8")) == candidate
        assert lock.now - started < LOCK_BUDGET_S
    assert list(lock.target.parent.iterdir()) == [lock.target]


def test_exhausted_retries_keep_the_published_rows(
    tmp_path: Path,
    lock: _ReaderLock,
    hosted: tuple[SignalHost, int],
    caplog: pytest.LogCaptureFixture,
) -> None:
    host, vendor = hosted
    before = host.publish_coverage_projection()
    assert before is not None
    published = lock.target.read_bytes()
    _add_story(tmp_path, vendor, "later")

    lock.until, started = math.inf, lock.now
    with pytest.raises(PermissionError):
        host.publish_coverage_projection()
    assert lock.now - started == pytest.approx(LOCK_BUDGET_S)
    assert 1 < len(lock.readable) <= 100
    assert all(seen == before for seen in lock.readable)

    host._refresh_coverage_projection()  # the hosted loop logs the failure and carries on
    assert "Coverage Signal projection refresh failed unexpectedly" in caplog.text
    assert lock.target.read_bytes() == published
    assert list(tmp_path.glob(".coverage.json.*.tmp")) == []

    lock.until = 0.0
    after = host.publish_coverage_projection()
    assert after is not None
    assert {row["id"] for row in before["stories"]} < {row["id"] for row in after["stories"]}


def test_revoked_epoch_is_withheld_while_the_file_is_locked(
    tmp_path: Path, lock: _ReaderLock, hosted: tuple[SignalHost, int]
) -> None:
    host, vendor = hosted
    before = host.publish_coverage_projection()
    assert before is not None
    assert store.VENDOR_EMAIL in _kinds(before)
    with closing(store.open_db(tmp_path)) as db:
        store.set_source_state(db, vendor, "paused")
        assert int(store.get_meta(db, "policy_epoch") or 0) > before["policyEpoch"]

    lock.until = math.inf
    held = reconcile_coverage_projection(host, before, timeout_ms=2000)
    assert lock.readable, "the republish must have met the lock"
    assert (held.signal_state, _kinds(held.projection)) == ("stale", ["news"])

    lock.until = 0.0
    healed = reconcile_coverage_projection(host, before, timeout_ms=2000)
    assert (healed.signal_state, _kinds(healed.projection)) == ("ok", ["news"])
    unhosted = reconcile_coverage_projection(None, before)
    assert (unhosted.signal_state, _kinds(unhosted.projection)) == ("stale", ["news"])


# --- P2-15a: deployment profile and the D437 `Loans` refresh --------------------------------------


def _loans_book(path: Path, saved: Mapping[int, float]) -> bytes:
    """A `Loans` book whose `Mid YTM` cells are Bloomberg formulas with these saved values."""
    own = loan_row(LOAN_ROWS[0], Company=ISSUER, **{"Borrower Name": ISSUER})
    v3_book(path, [own, *(loan_row(row) for row in LOAN_ROWS[1:])])
    formulas = {
        f"{MID_YTM}{row}": Formula(f'BDP("SYN{row} Loan","YLD_YTM_MID")', value)
        for row, value in saved.items()
    }
    _patch(path, {1: formulas})
    return path.read_bytes()


def _launch_loans(tmp_path: Path, refresher: Any) -> tuple[list[str], srv.RefreshReceipt]:
    """Prepare a run over the book: the pinned names that came from it, and its receipt."""
    folder, out = issuer_folder(tmp_path), tmp_path / "out"
    book = _loans_book(tmp_path / "built.xlsx", dict.fromkeys(LOAN_ROWS, 7.0))
    (folder / "desk_rv.xlsx").write_bytes(book)
    prepared = prepare(
        _context_file(tmp_path),
        folder,
        out,
        config="sol-medium",
        cap="30",
        refresh_rv=True,
        rv_refresher=refresher,
    )
    [receipt] = srv.load_receipt(out / srv.RECEIPT_FILENAME)
    return [name for name in prepared.plan.sources if name.startswith("desk_rv")], receipt


class _RowRefresher:
    """Refreshes the requested `Loans` rows; with `stray`, one more row that was not requested."""

    def __init__(self, folder: Path, *, stray: bool) -> None:
        self.folder, self.stray = folder, stray
        self.requests: list[Any] = []

    def refresh(self, request: Any, output_path: Path) -> Any:
        self.requests.append(request)
        changed = set(request.rows["Loans"])
        if self.stray:
            changed.add(max(set(LOAN_ROWS) - changed))
        saved = {row: 9.25 if row in changed else 7.0 for row in LOAN_ROWS}
        output_path.write_bytes(_loans_book(self.folder / "refreshed.xlsx", saved))
        reply: Any = srv.RefresherReply
        return reply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=datetime.now(UTC).isoformat(),
            adapter_name="ae3-row-refresher",
            bdp_cells_refreshed=request.bdp_cells,
        )


def test_the_loans_fixture_is_read_as_a_formula_bearing_book(tmp_path: Path) -> None:
    """Holds today, so the D437 xfails below cannot be failing on a broken fixture."""
    raw = _loans_book(tmp_path / "desk_rv.xlsx", dict.fromkeys(LOAN_ROWS, 7.0))
    found = srv.inspect_sources({"desk_rv.xlsx": raw}, case_kind="private", refresh_configured=True)
    [book] = found.workbooks
    assert book.rv_sheets == ("Loans",)
    assert book.formula_cells == tuple(f"Loans!{MID_YTM}{row}" for row in LOAN_ROWS)


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-15a")
def test_deployment_profile_has_each_section_and_no_secret() -> None:
    assert PROFILE.is_file()
    text = PROFILE.read_text(encoding="utf-8")
    sections = {re.sub(r"[^a-z]", "", k.casefold()): v for k, v in json.loads(text).items()}
    for name in ("WebSearchProvider", "ModelConfigOverlay", "SectorRvRefresher"):
        assert isinstance(sections.get(name.casefold()), dict), name
    credential = r'"[^"]*(?:api_?key|token|secret|password)[^"]*"\s*:\s*"([^"]*)"'
    for value in re.findall(credential, text, re.IGNORECASE):
        assert re.fullmatch(r"[A-Z][A-Z0-9_]*", value), "name the environment variable only"


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-15a")
def test_synthetic_refresher_command_refreshes_a_loans_book(tmp_path: Path) -> None:
    assert REFRESHER.is_file()
    assert [*REFRESHER.parent.rglob("*.xlsx"), *PROFILE.parent.rglob("*.xlsx")] == []
    command = srv.WorkPcCommandRefresher([sys.executable, str(REFRESHER)])
    pinned, receipt = _launch_loans(tmp_path, command)
    assert receipt.status == "refreshed", receipt.reason
    assert pinned
    assert receipt.snapshot_sha256 not in (None, receipt.original_sha256)


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-15a")
@pytest.mark.parametrize("stray", [False, True], ids=["requested-rows", "one-row-too-many"])
def test_d437_loans_refresh_is_row_selective(tmp_path: Path, stray: bool) -> None:
    refresher = _RowRefresher(tmp_path, stray=stray)
    pinned, receipt = _launch_loans(tmp_path, refresher)
    assert len(refresher.requests) == 1, receipt.reason
    [request] = refresher.requests
    rows = set(request.rows["Loans"])
    assert LOAN_ROWS[0] in rows
    assert rows < set(LOAN_ROWS), "the issuer's and at most 30 peer loans, never the whole book"
    assert request.bdp_cells == len(rows)
    if stray:
        assert (receipt.status, pinned) == ("failed", [])
        assert "outside the request" in receipt.reason
    else:
        assert receipt.status == "refreshed", receipt.reason
        assert pinned


# --- P2-15b: the clean bundle and the doctor ------------------------------------------------------


@pytest.fixture(scope="module")
def unpacked(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The built bundle, checked against its digest and extracted to an empty folder."""
    assert BUILDER.is_file()
    folder = tmp_path_factory.mktemp("work-pc").resolve()
    archive = folder / "credit-os-work-pc.zip"
    command = [sys.executable, str(BUILDER), "--output", str(archive)]
    done = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, timeout=600, check=False
    )
    assert done.returncode == 0, done.stderr
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    companion = archive.with_suffix(".zip.sha256").read_text(encoding="ascii")
    assert companion.split() == [digest, archive.name]
    with ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        bundle.extractall(folder / "unpacked")
    return folder / "unpacked"


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-15b")
def test_bundle_has_no_proof_material_and_no_docs_folder(unpacked: Path) -> None:
    entries = [path.relative_to(unpacked) for path in unpacked.rglob("*")]
    assert [e for e in entries if "proof" in e.parts] == []
    assert [e for e in entries if e.name.casefold() == "run-react-proof.cmd"] == []
    assert not (unpacked / "docs").exists()


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-15b")
def test_bundle_assets_are_the_checkout_bytes_under_the_same_keys(unpacked: Path) -> None:
    source, shipped = (dict(iter_runtime_files(root=root)) for root in (ROOT, unpacked))
    built = {key for key in shipped if key.startswith("web/dist/")}  # absent from a clean checkout
    assert {f"web/dist/snapshot-assets/snapshot.{kind}" for kind in ("js", "css")} <= built
    expected = {key for key in source if not key.startswith("web/dist/")}
    assert shipped.keys() - built == expected
    assert [k for k in expected if shipped[k].read_bytes() != source[k].read_bytes()] == []
    for key in (method_scripts.MANIFEST, CALCULATOR, SYMBOL, FONT):
        assert shipped[key] == unpacked / RUNTIME_ASSET_DIR / key


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-15b")
def test_unpacked_bundle_boots_from_its_own_files(unpacked: Path) -> None:
    probe = (
        "import react_frontend, deploy_workflow.iq.runtime\n"
        "from deploy_workflow import method_scripts as m, platform_io as p\n"
        "print(react_frontend.__file__, p.project_root(), sep='\\n')\n"
        "print(m.load(m.LIQUIDITY_BRIDGE).script.__file__)\n"
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(unpacked / "src"), str(unpacked)))}
    command = [sys.executable, "-c", probe]
    done = subprocess.run(
        command, cwd=unpacked, env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr
    assert [Path(line) for line in done.stdout.splitlines()] == [
        unpacked / "react_frontend" / "__init__.py",
        unpacked,
        unpacked / RUNTIME_ASSET_DIR / CALCULATOR,
    ]


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-15b")
@pytest.mark.parametrize("healthy", [True, False], ids=["fixed-drive", "remote-drive"])
def test_doctor_reports_each_check_as_pass_or_fail(
    healthy: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert DOCTOR.is_file()
    kernel = SimpleNamespace(GetDriveTypeW=lambda _root: 3 if healthy else 4)  # DRIVE_REMOTE is 4
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=kernel), raising=False)
    command = json.dumps([sys.executable, str(REFRESHER)]) if healthy else '["unterminated'
    monkeypatch.setenv(srv.REFRESH_CMD_ENV, command)
    monkeypatch.setattr(sys, "argv", [str(DOCTOR), "--json"])
    monkeypatch.syspath_prepend(str(DOCTOR.parent))
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(DOCTOR), run_name="__main__")

    checks = json.loads(capsys.readouterr().out)["checks"]
    assert {check["status"] for check in checks} <= {"pass", "fail"}
    failed = [check for check in checks if check["status"] == "fail"]
    assert all(check["detail"] for check in failed)
    assert bool(stopped.value.code) is bool(failed)
    found = {
        word: {check["status"] for check in checks if word in check["name"].casefold()}
        for word in ("drive", "refresh", "fts5", "pdf", "ocr", "iq")
    }
    assert all(found.values()), found
    assert found["drive"] == found["refresh"] == {"pass" if healthy else "fail"}
    with closing(sqlite3.connect(":memory:")) as db:
        [fts5] = db.execute("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()
    assert found["fts5"] == {"pass" if fts5 else "fail"}


# --- P2-18: the Windows workflow ------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="AE-3 awaits P2-18")
def test_windows_workflow_proves_the_unpacked_bundle() -> None:
    assert WORKFLOW.is_file()
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    nodes = [node for job in jobs.values() for node in (job, *job.get("steps", ()))]
    actions = [node["uses"] for node in nodes if not node.get("uses", "./").startswith("./")]
    assert actions
    assert [ref for ref in actions if not re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", ref)] == []

    windows = [job for job in jobs.values() if "windows-latest" in str(job.get("runs-on"))]
    assert windows
    assert "build_work_pc_bundle.py" in json.dumps(jobs)
    steps = json.dumps(windows).replace("\\n", " ").casefold()  # parsed, so comments do not count
    assert [name for name, rx in WINDOWS_PROOFS.items() if not re.search(rx, steps)] == []
    assert re.search(r'"continue-on-error": (?!false)', steps) is None
