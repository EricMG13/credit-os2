"""The Work-PC asset layout, using retained repository files and a synthetic Snapshot build."""

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

import react_frontend
from deploy_workflow import (
    cp2_scorecard,
    credit_snapshot_html,
    method_scripts,
    method_scripts_completeness,
    method_specs,
    update_library,
)
from deploy_workflow.credit_os import store
from deploy_workflow.credit_snapshot import SnapshotRun
from deploy_workflow.inbox import startup
from deploy_workflow.iq import method_skills
from deploy_workflow.model import adapter
from deploy_workflow.platform_io import (
    RUNTIME_ASSET_DIR,
    RUNTIME_ASSET_MANIFEST,
    iter_runtime_files,
    logical_asset_key,
    project_root,
    runtime_asset_dir,
    runtime_asset_path,
)
from react_frontend import deliverables

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "docs/reuse/selected-methods"
MANIFEST = f"{ARCHIVE}/manifest.json"
METHOD_DIRS = (ARCHIVE, "src/deploy_vii/methods", "prompts")
METHOD = "cp-2d-liquidity-cash-flow-bridge"
RULING = "docs/rulings/2026-11-11-run-start-submit.md"
CATALOGUE = "docs/visualisations/catalogue.csv"
FORM_TEMPLATE = "cases/context/research-minimal.json"


def test_bundle_precedence_and_checkout_fallback(tmp_path: Path) -> None:
    assert project_root() == ROOT
    root = tmp_path.resolve()
    checkout = root / MANIFEST
    checkout.parent.mkdir(parents=True)
    checkout.write_text("checkout", encoding="utf-8")

    assert runtime_asset_path(MANIFEST, root=root) == checkout
    assert runtime_asset_dir(ARCHIVE, root=root) == checkout.parent

    bundled = root / "_runtime_assets" / MANIFEST
    bundled.parent.mkdir(parents=True)
    bundled.write_text("bundle", encoding="utf-8")

    assert runtime_asset_path(Path(MANIFEST), root=root) == bundled
    assert runtime_asset_dir(ARCHIVE, root=root) == bundled.parent
    assert runtime_asset_path(r"docs\reuse\selected-methods\manifest.json", root=root) == bundled
    assert logical_asset_key(bundled, root=root) == MANIFEST
    assert logical_asset_key(checkout, root=root) == MANIFEST
    assert list(iter_runtime_files(root=root)) == [(MANIFEST, bundled)]


def test_directory_lookup_falls_back_when_bundled_path_is_a_file(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    checkout = root / "web/public"
    checkout.mkdir(parents=True)
    bundled = root / "_runtime_assets/web/public"
    bundled.parent.mkdir(parents=True)
    bundled.touch()

    assert runtime_asset_dir("web/public", root=root) == checkout
    assert runtime_asset_path("web/public", root=root) == bundled


def test_runtime_manifest_excludes_generated_files(tmp_path: Path) -> None:
    for rel in (MANIFEST, f"{ARCHIVE}/.DS_Store", f"{ARCHIVE}/__pycache__/nested/file.pyc"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    assert list(iter_runtime_files(root=tmp_path)) == [(MANIFEST, tmp_path.resolve() / MANIFEST)]


def test_checkout_has_no_runtime_asset_override() -> None:
    assert not (ROOT / RUNTIME_ASSET_DIR).exists(follow_symlinks=False)


@pytest.mark.parametrize(
    "rel",
    ["", ".", "../secret", "/etc/passwd", "a/../b", r"a\..\b", "C:secret", r"C:\secret", "\0"],
)
def test_invalid_relative_asset_is_refused(rel: str, tmp_path: Path) -> None:
    for resolve in (runtime_asset_path, runtime_asset_dir):
        with pytest.raises(ValueError):
            resolve(rel, root=tmp_path)


@pytest.mark.parametrize("prefix", ["_runtime_assets", ""])
def test_asset_link_cannot_leave_its_root(tmp_path: Path, prefix: str) -> None:
    root = tmp_path / "project"
    candidate = root / prefix / "docs"
    candidate.parent.mkdir(parents=True)
    outside = (root if prefix else tmp_path) / "outside"
    outside.mkdir()
    (outside / "asset.md").touch()
    try:
        candidate.symlink_to(outside, target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        pytest.skip("creating symlinks requires Windows developer mode or privilege")

    with pytest.raises(ValueError, match="escapes"):
        runtime_asset_path("docs/asset.md", root=root)
    with pytest.raises(ValueError, match="escapes"):
        runtime_asset_dir("docs", root=root)
    with pytest.raises(ValueError, match="escapes"):
        logical_asset_key(candidate / "asset.md", root=root)


@pytest.fixture
def bundled_root(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    assets = root / "_runtime_assets"
    for rel in (*METHOD_DIRS, "web/public"):
        shutil.copytree(ROOT / rel, assets / rel, ignore=shutil.ignore_patterns("__pycache__"))
    for rel in (RULING, CATALOGUE, cp2_scorecard.LEVEL_TEXT_SOURCE[0], FORM_TEMPLATE):
        path = assets / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, path)
    snapshot = assets / "web/dist/snapshot-assets"
    snapshot.mkdir(parents=True)
    (snapshot / "snapshot.js").write_text('document.title = "Bundled snapshot";', encoding="utf-8")
    (snapshot / "snapshot.css").write_text("body { margin: 0; }", encoding="utf-8")
    assert list(root.iterdir()) == [assets]
    return root


def test_manifest_covers_the_asset_trees() -> None:
    assert {
        *METHOD_DIRS,
        "cases/context",
        "docs/methodology/portfolio-recommendation.md",
        "docs/rulings",
        "docs/visualisations/catalogue.csv",
        "web/dist/snapshot-assets",
        "web/public",
    }.issubset(RUNTIME_ASSET_MANIFEST)


def test_registered_calculator_loads_from_bundle(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(method_scripts, "ROOT", bundled_root)
    name = method_scripts.LIQUIDITY_BRIDGE
    bundled = bundled_root / "_runtime_assets"
    loaded = method_scripts.load(name)
    assert loaded.script.__file__ == str(bundled / name)
    assert loaded.tables.__file__ == str(bundled / f"{ARCHIVE}/scripts/cp_tables.py")
    assert loaded.sha256 == hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def test_cp2e_completeness_contract_reads_verified_bytes() -> None:
    contract = method_scripts_completeness.contract("CP-2E")
    assert isinstance(contract, dict)
    assert "T2F.1" in contract["registers"]

    path = method_scripts_completeness.skill("CP-2E")
    assert path is not None
    raw = method_scripts._verified(method_scripts.ROOT, path, method_scripts.registered())
    assert isinstance(raw, bytes)


def test_iq_method_digest_matches_checkout_from_bundle_only(bundled_root: Path) -> None:
    expected = method_skills.method_digest(METHOD, root=ROOT)
    assert method_skills.method_digest(METHOD, root=bundled_root) == expected


def test_iq_method_digest_refuses_missing_manifest(tmp_path: Path) -> None:
    with pytest.raises(method_skills.MethodRefused) as refused:
        method_skills.method_digest(METHOD, root=tmp_path)
    assert refused.value.path == MANIFEST
    assert refused.value.reason == "missing"


@pytest.mark.parametrize("relative", [MANIFEST, method_scripts.LIQUIDITY_BRIDGE])
def test_iq_method_digest_refuses_bundle_symlinks(bundled_root: Path, relative: str) -> None:
    path = bundled_root / RUNTIME_ASSET_DIR / relative
    original = path.rename(path.with_suffix(".original"))
    try:
        path.symlink_to(original)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        pytest.skip("creating symlinks requires Windows developer mode or privilege")

    with pytest.raises(method_skills.MethodRefused, match="symlink"):
        method_skills.method_digest(METHOD, root=bundled_root)


def test_iq_method_digest_does_not_mix_bundle_and_checkout(bundled_root: Path) -> None:
    shutil.copytree(ROOT / ARCHIVE, bundled_root / ARCHIVE)
    name = method_scripts.LIQUIDITY_BRIDGE
    (bundled_root / RUNTIME_ASSET_DIR / name).unlink()

    with pytest.raises(method_skills.MethodRefused) as refused:
        method_skills.method_digest(METHOD, root=bundled_root)
    assert refused.value.path == name
    assert refused.value.reason == "missing"


def test_visual_catalogue_reads_from_bundle(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "REPO", bundled_root)

    assert store.visual_catalogue()[0]["id"] == "CP-0-V01"


def test_scorecard_rubric_reads_from_bundle(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rel = cp2_scorecard.LEVEL_TEXT_SOURCE[0]
    expected = cp2_scorecard.rubric_table((ROOT / rel).read_text(encoding="utf-8"))
    monkeypatch.setattr(cp2_scorecard, "ROOT", bundled_root)
    cp2_scorecard.level_text.cache_clear()
    try:
        assert cp2_scorecard.level_text() == expected
    finally:
        cp2_scorecard.level_text.cache_clear()


@pytest.mark.parametrize("synthetic", [False, True])
def test_start_form_template_reads_from_bundle(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch, synthetic: bool
) -> None:
    monkeypatch.setattr(react_frontend, "PROJECT", bundled_root)

    template = react_frontend._form_template(synthetic=synthetic)

    assert template["identity"]["issuer_name"] == template["identity"]["issuer_id"] == ""
    assert "reporting_currency" not in template["run"]
    assert template["run"]["pathway"] == "credit_snapshot"
    assert template["run"]["case_kind"] == ("synthetic" if synthetic else "public")
    assert template["run"]["as_of"] == ("2025-04-30" if synthetic else "2026-10-31")


def test_publisher_digest_matches_the_checkout_encoding(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [ROOT / "src/deploy_workflow/credit_os/catalog.json", Path(method_specs.__file__)]
    for folder in METHOD_DIRS:
        paths.extend(path for path in (ROOT / folder).rglob("*.md") if path.is_file())
    files = [
        (path.relative_to(ROOT).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest())
        for path in sorted(set(paths))
    ]
    text, headings = update_library._method_inputs()
    methods = [(name, text(name), headings(name)) for name in sorted(method_specs.METHODS)]
    encoded = json.dumps([files, methods], separators=(",", ":")).encode("ascii")
    expected = hashlib.sha256(encoded).hexdigest()

    monkeypatch.setattr(update_library, "ROOT", bundled_root)
    monkeypatch.setattr(method_specs, "ROOT", bundled_root)

    assert update_library._method_digest(update_library._method_inputs()) == expected


def test_standing_ruling_works_from_bundle(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ruling = bundled_root / "_runtime_assets" / RULING
    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", bundled_root / "_runtime_assets/docs/rulings")
    monkeypatch.setattr(startup, "STANDING_RULING", ruling)

    result = adapter.check_ruling("copilot-sol-medium", ruling)
    assert result.path == ruling
    assert result.date == date(2026, 11, 11)
    assert result.sha256 == hashlib.sha256((ROOT / RULING).read_bytes()).hexdigest()
    startup.check_launchable(ruling)
    with pytest.raises(adapter.LivePauseInForce, match="not under docs/rulings"):
        adapter.check_ruling("copilot-sol-medium", ROOT / RULING)


def test_snapshot_render_inlines_bundled_assets(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(credit_snapshot_html, "default_project_root", lambda: bundled_root)

    page = credit_snapshot_html.render_html({"meta": {"issuer": "Northbridge"}})

    assert "<title>Northbridge · Credit Snapshot</title>" in page
    assert '<script>document.title = "Bundled snapshot";</script>' in page
    assert "body { margin: 0; }" in page
    assert page.count("data:font/woff2;base64,") == 6
    assert 'href="data:image/svg+xml;base64,' in page


def test_snapshot_cache_key_tracks_bundled_fonts(
    bundled_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(credit_snapshot_html, "default_project_root", lambda: bundled_root)
    run = SnapshotRun("Northbridge", "2026-12-22", "credit_snapshot", "run", {}, None, ())
    before = deliverables._cache_key(run, None)
    asset = bundled_root / "_runtime_assets/web/public/fonts/Geist-Regular.woff2"
    with asset.open("ab") as font:
        font.write(b"extra bytes")

    assert before is not None
    assert deliverables._cache_key(run, None) != before
