"""Briefing selections use the same issuer and instrument keys as Coverage."""

from collections.abc import Iterator
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest
from signal_app import short_folder
from test_live_builder import _publish
from test_signal_briefings_authz_and_claim import NOW, _acct

from deploy_workflow import rv_book
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.signal.briefings import ScopePrincipal
from react_frontend import _hosted_signal, market
from react_frontend.coverage_engine.authz import CoverageAuthorizer
from react_frontend.coverage_engine.live_builder import LiveDeps, make_coverage_service
from react_frontend.coverage_engine.service import CoverageService
from react_frontend.coverage_engine.signal_projection import SignalProjectionPublisher
from react_frontend.coverage_engine.snapshot_store import SnapshotKey, SnapshotRing
from react_frontend.signal_host import SignalHost


@pytest.mark.parametrize(
    ("kind", "item", "expected"),
    [
        ("instruments", "BBG000B9XRY4", ("Apple",)),
        ("issuers", "APPLE", ("Apple",)),
        ("issuers", "MICROSOFT", ()),
        ("instruments", "BBG000UNLISTED", ()),
    ],
)
def test_briefing_watchlist_resolves_coverage_issuer(
    tmp_path: Path, kind: str, item: str, expected: tuple[str, ...]
) -> None:
    accounts = tmp_path / "accounts"
    accounts.mkdir(mode=0o700)
    actor = _acct(1, "analyst", "Marie Taylor")
    watchlists = WatchlistStore(accounts)
    watchlist = watchlists.create(
        actor, {"name": "Credit selection", "kind": kind, "items": [item]}, now=NOW
    )
    rows = (
        {"key": "APPLE", "name": "Apple", "tranches": [{"figi": "BBG000B9XRY4"}]},
        {"key": "ALPHABET", "name": "Alphabet", "tranches": [{"figi": "BBG009S39JX6"}]},
    )
    coverage = CoverageService(
        ring=SnapshotRing(),
        authorizer=CoverageAuthorizer(watchlists),
        key_builder=lambda _: SnapshotKey("library", None, 0, 0, "s", (), "g", "d", "w"),
        universe_builder=lambda _: {"universe": rows},
        watchlist_store=watchlists,
    )
    host = SignalHost(
        tmp_path,
        environ={},
        watchlist_store=watchlists,
        watchlist_issuers=lambda principal, record: coverage.watchlist_issuers(principal, record),
    )
    principal = ScopePrincipal(actor.display_name, "writer", actor)
    assert (
        host.scope_provider.resolve_issuers(principal, "private_watchlist", watchlist["id"])
        == expected
    )


@pytest.fixture
def short_workspace() -> Iterator[Path]:
    with short_folder() as directory:
        yield Path(directory)


def test_hosted_briefing_resolves_the_linked_market_instrument(short_workspace: Path) -> None:
    account_dir = short_workspace / "accounts"
    account_dir.mkdir(mode=0o700)
    root = short_workspace / "workspace"
    root.mkdir()
    layout = Layout(root)
    published = _publish(layout)
    with closing(account_store.open_db(account_dir)) as db:
        account = account_store.ensure_local_admin(db, "Marie Taylor", now=NOW)
    figi = "SYN01SXS88NT"
    selected = WatchlistStore(account_dir).create(
        account, {"name": "Held instrument", "kind": "instruments", "items": [figi]}, now=NOW
    )
    values = {
        key: rv_book.RvValue(value)
        for key, value in {
            "Company": "Amber Field",
            "Borrower Name": "Amber Field Lux Sarl",
            "Bloomberg ID": "SYN4829582",
            "FIGI": figi,
            "Loan Type": "B",
            "Ranking": "1L Gtd Sr. Secd",
            "Ratings": "B3 / B-",
            "Size": Decimal(1055),
        }.items()
    }
    tab = rv_book.TabRead(
        "telecoms",
        rv_book.READ,
        (rv_book.RvRow("telecoms", 2, values),),
        {},
        False,
        NOW,
        (),
        (),
    )
    book = rv_book.RvBookRead(NOW, (tab,))
    with (
        closing(Scheduler(Settings(root, publish_on_start=False))) as scheduler,
        closing(market.Desk(root, lambda: NOW)) as desk,
    ):
        (layout.engine / "library" / "data.js").write_bytes(published)
        with closing(desk._connect()) as db, market._transaction(db, "BEGIN IMMEDIATE"):
            desk._replace_book(
                db, market._Started("", 1, NOW, 1), [market._tab_values(0, tab)], book
            )
        assert SignalProjectionPublisher(root).publish_candidate(
            1, {"identities": [{"library_key": "acme", "name": "Amber Field Lux Sarl"}]}
        )
        principal = ScopePrincipal(account.display_name, "owner", account, "local_user")
        deps = LiveDeps(layout, desk, root, WatchlistStore(account_dir))
        coverage, reader = make_coverage_service(deps)
        with closing(reader), _hosted_signal({}, account_dir, scheduler, account, coverage) as host:
            assert host.scope_provider.resolve_issuers(
                principal, "private_watchlist", selected["id"]
            ) == ("Acme",)
