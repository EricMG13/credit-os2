"""Frozen archive round-trip and refusal examples (AE-70A-01)."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tools import sealed_archive
from tools.sealed_archive import SealedArchiveError

RUN = "_engine/runs/r1"
PORTFOLIO = "_engine/reference_portfolios/runs/rp1"
SELECTED = f"requests/CP-1/{'a' * 64}/1"
NEWS = f"requests/CP-NEWS/{'b' * 64}/2"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json(value: object) -> bytes:
    return json.dumps(value).encode()


def _put(root: Path, path: str, raw: bytes) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)


@dataclass
class Case:
    root: Path
    editions: Path
    archive_dir: Path
    delivery_digest: str
    run_files: dict[str, bytes]
    portfolio_files: dict[str, bytes]
    edition_files: dict[str, bytes]

    def archive(self) -> dict[str, Any]:
        return sealed_archive.archive_sealed_files(
            root=self.root,
            destination=self.archive_dir,
            runs={"r1": self.delivery_digest},
            reference_portfolio_runs=("rp1",),
            editions_dir=self.editions,
        )


@pytest.fixture
def case(tmp_path: Path) -> Case:
    base = tmp_path.resolve()
    root, editions = base / "source", base / "private/editions"
    response, authority = b"# CP-1\nAccepted response\n", b'{"admitted": []}'
    handoff = {"path": f"{SELECTED}.response.md", "sha256": _sha(response)}
    seal = _json({"handoffs": {"CP-1": handoff}})
    digest = _sha(seal)
    signal_pin = {"signal_authority_sha256": _sha(authority)}
    files = {
        f"delivery-{digest}.json": seal,
        f"{SELECTED}.response.md": response,
        f"{SELECTED}.request.json": b'{"attempt": 1}',
        f"{SELECTED}.review.json": _json({"response_sha256": _sha(response), **signal_pin}),
        f"{SELECTED}.signal_authority.json": authority,
        f"{NEWS}.review.json": _json(signal_pin),
        f"{NEWS}.signal_authority.json": authority,
        f"{NEWS}.request.json": b'{"attempt": 2}',
    }
    for prefix in ("", "deliveries/release-1/", "deliveries/release-2/"):
        receipt_files = {"view.json": b"{}", "report.html": f"<p>{prefix}</p>".encode()}
        hashes = {name: _sha(raw) for name, raw in receipt_files.items()}
        files[prefix + "delivery.json"] = _json({"files": hashes})
        files.update({prefix + name: raw for name, raw in receipt_files.items()})
    runs = {f"{RUN}/{path}": raw for path, raw in files.items()}
    portfolios = {f"{PORTFOLIO}/nested/evidence.csv": b"x,y\n1,2\n"}
    html = b"<p>Verified edition</p>"
    edition_files = {f"{_sha(html)}.html": html, "legacy.html": b"<p>Legacy edition</p>"}
    for path, raw in (runs | portfolios).items():
        _put(root, path, raw)
    for path, raw in edition_files.items():
        _put(editions, path, raw)
    _put(root, f"{RUN}/unlisted.txt", b"Outside the root receipt")
    return Case(root, editions, base / "archive", digest, runs, portfolios, edition_files)


def _parity(entries: list[dict[str, Any]], files: dict[str, bytes], key: str) -> None:
    expected = [{key: path, "sha256": _sha(raw), "bytes": len(raw)} for path, raw in files.items()]
    assert sorted(entries, key=lambda e: e[key]) == sorted(expected, key=lambda e: e[key])


def test_archive_verify_restore(case: Case) -> None:
    manifest = case.archive()
    assert manifest["schema_version"] == 1
    (run,) = manifest["runs"]
    assert (run["run_folder"], run["delivery_digest"]) == ("r1", case.delivery_digest)
    _parity(run["files"], case.run_files, "path")
    (portfolio,) = manifest["reference_portfolios"]
    assert portfolio["run_id"] == "rp1"
    _parity(portfolio["files"], case.portfolio_files, "path")
    archived_editions = {f"editions/{name}": raw for name, raw in case.edition_files.items()}
    _parity(manifest["editions"], archived_editions, "file")
    assert sealed_archive.verify_sealed_archive(case.archive_dir) == manifest
    target = case.root.parent / "restored"
    editions = case.root.parent / "restored-private/editions"
    restored = sealed_archive.restore_sealed_archive(
        archive_dir=case.archive_dir, root=target, editions_dir=editions
    )
    assert restored == manifest
    restored_files = {
        p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()
    }
    assert restored_files == case.run_files | case.portfolio_files
    assert {p.name: p.read_bytes() for p in editions.iterdir()} == case.edition_files


@pytest.mark.parametrize(
    ("relative", "replacement"),
    [
        (f"{SELECTED}.signal_authority.json", None),
        (f"{SELECTED}.review.json", None),
        (f"{SELECTED}.request.json", None),
        (f"{SELECTED}.request.json", b"invalid JSON"),
        (f"{NEWS}.signal_authority.json", None),
        (f"{NEWS}.review.json", None),
        ("view.json", None),
        ("deliveries/release-2/.extra", b"extra"),
        ("view.json", "link"),
        ("deliveries", "link"),
    ],
)
def test_invalid_delivery_refuses_atomic_archive(
    case: Case, relative: str, replacement: bytes | str | None
) -> None:
    path = case.root / RUN / relative
    if replacement is None:
        path.unlink()
    elif isinstance(replacement, bytes):
        path.write_bytes(replacement)
    else:
        moved = path.rename(case.root.parent / "moved")
        path.symlink_to(moved, target_is_directory=moved.is_dir())
    with pytest.raises(SealedArchiveError):
        case.archive()
    assert not case.archive_dir.exists()


@pytest.mark.parametrize("change", ["traversal", "duplicate", "omitted"])
def test_changed_manifest_inventory_refuses(case: Case, change: str) -> None:
    manifest = case.archive()
    files = manifest["runs"][0]["files"]
    if change == "traversal":
        files[0]["path"] = f"{RUN}/../view.json"
    elif change == "duplicate":
        files.append(files[0])
    else:
        files.pop(0)
    (case.archive_dir / sealed_archive.MANIFEST_NAME).write_bytes(_json(manifest))
    with pytest.raises(SealedArchiveError):
        sealed_archive.verify_sealed_archive(case.archive_dir)


def test_one_byte_tamper_refuses_before_restore_writes(case: Case) -> None:
    case.archive()
    name, raw = next(iter(case.edition_files.items()))
    (case.archive_dir / "editions" / name).write_bytes(b"X" + raw[1:])
    target = case.root.parent / "restored"
    with pytest.raises(SealedArchiveError, match="pinned digest"):
        sealed_archive.restore_sealed_archive(archive_dir=case.archive_dir, root=target)
    assert not target.exists()
