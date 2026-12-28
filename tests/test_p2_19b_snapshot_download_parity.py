"""HTTP regressions for published Snapshot reads and their byte receipt."""

import hashlib
import os
import stat
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import test_ae4_snapshot_entitlements_csp_answer_key as ae4
from test_ae4_snapshot_entitlements_csp_answer_key import host, world

from deploy_workflow import credit_snapshot_html, reference_portfolios
from deploy_workflow.accounts import entitlements
from deploy_workflow.run_start.reference_portfolio import standing_root
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE

__all__ = ["host", "world"]


def test_published_snapshot_checks_live_entitlements_in_both_modes(world: ae4._World) -> None:
    edition = world.publish_override(world.client("owner"))
    reader, outsider = world.client("reader"), world.client("outsider")
    download = f"{world.page}?download=1"

    assert reader.send("GET", world.page)[0] == 200
    status, document, _ = reader.send("GET", download)
    assert status == 200
    assert ae4.THESIS in document and ae4.AUTHOR in document
    assert hashlib.sha256(document.encode()).hexdigest() == edition["html_sha256"]

    with closing(entitlements.open_host_private(world.host)) as db, db:
        entitlements.revoke_entitlement(db, ae4.ISSUER, world.people["reader"][0].id)

    for client in (reader, outsider):
        for address in (world.page, download):
            denied = client.send("GET", address)
            ae4._assert_refused(denied, 403, "forbidden")
            assert ae4.THESIS not in denied[1] and world.private.run_folder not in denied[1]


def test_download_keeps_published_bytes_after_portfolio_and_asset_refreshes(
    world: ae4._World, tmp_path: Path
) -> None:
    portfolio = ae4.cs.clo_portfolio()
    standing = reference_portfolios.Store(standing_root(world.server.scheduler.layout))
    standing.save(portfolio)
    owner = world.client("owner")
    edition = world.publish_override(owner)
    standing.save(replace(portfolio, as_of=date(2026, 3, 21)))
    script = tmp_path / "web" / "snapshot-assets" / "snapshot.js"
    script.write_text("void 1;\n", encoding="utf-8")

    status, document, headers = owner.send("GET", f"{world.page}?download=1")
    assert status == 200
    assert ae4.THESIS in document
    assert hashlib.sha256(document.encode()).hexdigest() == edition["html_sha256"]
    archived = world.host / "editions" / f"{edition['html_sha256']}.html"
    assert archived.read_bytes() == document.encode()
    if os.name == "posix":
        assert stat.S_IMODE(archived.stat().st_mode) == 0o600
    assert headers["content-disposition"].startswith("attachment;")
    assert headers["content-security-policy"] == (
        f"{credit_snapshot_html.STANDALONE_CSP}; frame-ancestors 'none'"
    )
    assert headers["cache-control"] == "no-store"
    assert headers["x-frame-options"] == "DENY"


def test_download_refuses_a_tampered_archive(world: ae4._World) -> None:
    owner = world.client("owner")
    edition = world.publish_override(owner)
    archived = world.host / "editions" / f"{edition['html_sha256']}.html"
    archived.write_bytes(archived.read_bytes() + b"\n<!-- changed -->")

    denied = owner.send("GET", f"{world.page}?download=1")
    ae4._assert_refused(denied, 409, "stale_run")
    assert ae4.THESIS not in denied[1]


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks require extra privileges")
@pytest.mark.parametrize("entry", ["directory", "file"])
def test_download_refuses_archive_symlinks(world: ae4._World, entry: str) -> None:
    owner = world.client("owner")
    edition = world.publish_override(owner)
    folder = world.host / "editions"
    path = folder if entry == "directory" else folder / f"{edition['html_sha256']}.html"
    moved = path.rename(path.with_name(f"{path.name}.moved"))
    path.symlink_to(moved, target_is_directory=entry == "directory")

    denied = owner.send("GET", f"{world.page}?download=1")
    ae4._assert_refused(denied, 409, "stale_run")
    assert ae4.THESIS not in denied[1]


def test_legacy_download_requires_the_rendered_bytes_to_match(
    world: ae4._World, tmp_path: Path
) -> None:
    owner = world.client("owner")
    edition = world.publish_override(owner)
    (world.host / "editions" / f"{edition['html_sha256']}.html").unlink()
    status, document, _ = owner.send("GET", f"{world.page}?download=1")
    assert status == 200
    assert hashlib.sha256(document.encode()).hexdigest() == edition["html_sha256"]

    script = tmp_path / "web" / "snapshot-assets" / "snapshot.js"
    script.write_text("void 1;\n", encoding="utf-8")
    denied = owner.send("GET", f"{world.page}?download=1")
    ae4._assert_refused(denied, 409, "stale_run")
    assert ae4.THESIS not in denied[1]


def test_download_refuses_two_issuers_sharing_a_run_folder(world: ae4._World) -> None:
    owner = world.client("owner")
    world.publish_override(owner)
    published = world.revisions()[-1]
    other = replace(published, id="other-edition", issuer_id=world.other.issuer_id, version=3)
    with closing(entitlements.open_host_private(world.host)) as db, db:
        ae4._insert(db, "deliv_revisions", other.to_dict())

    denied = owner.send("GET", f"{world.page}?download=1")
    ae4._assert_refused(denied, 403, "forbidden")
    assert ae4.THESIS not in denied[1] and world.private.run_folder not in denied[1]


@pytest.mark.parametrize("entry", ["database", "directory"])
def test_download_refuses_a_missing_publication_store(world: ae4._World, entry: str) -> None:
    owner = world.client("owner")
    world.publish_override(owner)
    path = world.host if entry == "directory" else world.host / HOST_PRIVATE_FILE
    path.rename(path.with_name(f"{path.name}.unavailable"))

    denied = owner.send("GET", f"{world.page}?download=1")
    ae4._assert_refused(denied, 503, "snapshot_store_unavailable")
    assert ae4.THESIS not in denied[1] and world.private.run_folder not in denied[1]


def test_download_allows_a_fresh_publication_store_directory(world: ae4._World) -> None:
    world.host.rename(world.host.with_name("seeded-host"))
    world.host.mkdir(mode=0o700)

    status, document, _ = world.client("owner").send("GET", f"{world.page}?download=1")
    assert status == 200
    assert ae4.THESIS not in document
    assert "credit-snapshot-data" in document


def test_publish_rolls_back_when_the_archive_cannot_be_written(world: ae4._World) -> None:
    owner = world.client("owner")
    owner.load(world.private.id)
    (world.host / "editions").write_text("not a directory", encoding="utf-8")

    denied = owner.send("POST", f"{world.path}/publish", {"base_version": world.private.version})
    ae4._assert_refused(denied, 503, "snapshot_store_unavailable")
    assert world.revisions() == [world.private]


def test_an_unpublished_successor_does_not_change_the_download(world: ae4._World) -> None:
    owner = world.client("owner")
    edition = world.publish_override(owner)
    published = world.revisions()[-1]
    successor = replace(
        published,
        id="successor",
        state="draft",
        base_version=2,
        version=3,
        supersedes_id=published.id,
        analyst_state_json='{"thesis":"Unpublished successor"}',
        html_sha256="",
    )
    with closing(entitlements.open_host_private(world.host)) as db, db:
        ae4._insert(db, "deliv_revisions", successor.to_dict())

    status, document, _ = owner.send("GET", f"{world.page}?download=1")
    assert status == 200
    assert "Unpublished successor" not in document
    assert hashlib.sha256(document.encode()).hexdigest() == edition["html_sha256"]
