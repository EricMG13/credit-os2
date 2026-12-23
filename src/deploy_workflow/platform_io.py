"""Runtime asset paths and the legacy alias of ``deploy_vii.platform_io``.

Both import paths share one module object for attribute lookups. A direct import keeps its
original binding when a module attribute is patched. The runtime asset helpers live in
this layer so the engine has no dependency on ``deploy_workflow``.
"""

import sys
from collections.abc import Iterator
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import Final

from deploy_vii import platform_io as _moved
from deploy_vii.platform_io import *  # the public names, for type checkers

RUNTIME_ASSET_DIR: Final = "_runtime_assets"
RUNTIME_ASSET_MANIFEST: Final[tuple[str, ...]] = (
    "cases/context",
    "docs/methodology/portfolio-recommendation.md",
    "docs/reuse/selected-methods",
    "docs/rulings",
    "docs/visualisations/catalogue.csv",
    "prompts",
    "src/deploy_vii/methods",
    "web/dist/snapshot-assets",
    "web/public",
)


class RuntimeAssetEscape(ValueError):
    """An asset path resolves outside its permitted root."""


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _relative_asset(rel: str | PurePath) -> PurePosixPath:
    raw = str(rel)
    clean = PurePosixPath(raw.replace("\\", "/"))
    if (
        not clean.parts
        or clean.is_absolute()
        or PureWindowsPath(clean.as_posix()).drive
        or "\0" in raw
        or ".." in clean.parts
    ):
        raise ValueError(f"invalid relative runtime asset path: {raw!r}")
    return clean


def _resolved_within(path: Path, base: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(base):
        raise RuntimeAssetEscape(f"runtime asset link escapes {base}: {path}")
    return resolved


def _asset_path(rel: str | Path, root: Path | None, *, directory: bool) -> Path:
    clean = _relative_asset(rel).as_posix()
    base = (project_root() if root is None else Path(root)).resolve()
    bundled = base / RUNTIME_ASSET_DIR / clean
    assets = _resolved_within(base / RUNTIME_ASSET_DIR, base)
    _resolved_within(bundled, assets)
    present = bundled.is_dir() if directory else bundled.exists()
    if present:
        return bundled
    checkout = base / clean
    _resolved_within(checkout, base)
    return checkout


def runtime_asset_path(rel: str | Path, *, root: Path | None = None) -> Path:
    """Prefer the bundled asset and otherwise return its checkout path, even if absent."""
    return _asset_path(rel, root, directory=False)


def runtime_asset_dir(rel: str | Path, *, root: Path | None = None) -> Path:
    """Prefer a bundled directory and otherwise return its checkout path."""
    return _asset_path(rel, root, directory=True)


def logical_asset_key(path: Path, *, root: Path | None = None) -> str:
    """Return the POSIX key shared by checkout and bundled paths without renaming links."""
    origin = (project_root() if root is None else Path(root)).absolute()
    base = origin.resolve()
    path = path.absolute()
    parent = origin if path.is_relative_to(origin) else base
    relative = _relative_asset(path.relative_to(parent))
    if relative.parts[0] == RUNTIME_ASSET_DIR:
        assets = _resolved_within(base / RUNTIME_ASSET_DIR, base)
        _resolved_within(path, assets)
        relative = _relative_asset(relative.relative_to(RUNTIME_ASSET_DIR))
    else:
        _resolved_within(path, base)
    return relative.as_posix()


def iter_runtime_files(*, root: Path | None = None) -> Iterator[tuple[str, Path]]:
    """Yield each present manifest file as (logical POSIX key, source path)."""
    base = project_root() if root is None else root
    for entry in RUNTIME_ASSET_MANIFEST:
        path = runtime_asset_path(entry, root=base)
        if path.is_file():
            yield entry, path
        elif path.is_dir():
            for child in sorted(path.rglob("*"), key=Path.as_posix):
                if child.name == ".DS_Store" or "__pycache__" in child.relative_to(path).parts:
                    continue
                if child.is_file():
                    yield logical_asset_key(child, root=base), child


# Keep the original module object for callers that patch the engine primitives through this name.
_asset_exports = {
    "RUNTIME_ASSET_DIR": RUNTIME_ASSET_DIR,
    "RUNTIME_ASSET_MANIFEST": RUNTIME_ASSET_MANIFEST,
    "RuntimeAssetEscape": RuntimeAssetEscape,
    "project_root": project_root,
    "runtime_asset_path": runtime_asset_path,
    "runtime_asset_dir": runtime_asset_dir,
    "logical_asset_key": logical_asset_key,
    "iter_runtime_files": iter_runtime_files,
}
vars(_moved).update(_asset_exports)
_moved.__all__ = [*_moved.__all__, *_asset_exports]
sys.modules[__name__] = _moved
