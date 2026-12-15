"""The two-account Coverage HTTP access checks, run against the SQLite-backed library.

The frozen answer key (test_coverage_idor_http_answer_key) seeds ``data.js``. Here each of its
checks runs unchanged with the same seeded publication converted to ``library.db`` and the
``data.js`` export removed, so the access rules are read from SQLite.
"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path

import pytest
import test_coverage_idor_http_answer_key as key
from test_coverage_db_engine import _write

from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from react_frontend import admission
from react_frontend.coverage_engine import live_builder

env = key.env

test_watchlist_idor_two_account_and_sharing = key.test_watchlist_idor_two_account_and_sharing
test_run_portfolio_idor_standing_and_local_user_vs_unauth = (
    key.test_run_portfolio_idor_standing_and_local_user_vs_unauth
)
test_cross_principal_trace_and_obrien_pagination = (
    key.test_cross_principal_trace_and_obrien_pagination
)
test_preview_csrf_and_csv_safety = key.test_preview_csrf_and_csv_safety


@pytest.fixture(autouse=True)
def sqlite_library(monkeypatch: pytest.MonkeyPatch) -> None:
    seed_data_js = key._seed_workspace

    def seed_sqlite(root: Path, *, analyst_a_id: int | None) -> tuple[str, str]:
        hashes = seed_data_js(root, analyst_a_id=analyst_a_id)
        directory = Layout(root).engine / "library"
        data_js = directory / "data.js"
        text = data_js.read_text(encoding="utf-8")
        pub = json.loads(text.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";\n"))
        data_js.unlink()
        workspace = pub["workspace"]
        writes = [
            _write(entry["id"], workspace["runs"][entry["id"]], entry, workspace)
            for entry in pub["catalogue"]["real"]
        ]
        order = json.dumps([entry["id"] for entry in pub["catalogue"]["real"]])
        with closing(library_store.open_db(directory, create=True)) as db:
            library_store.rebuild_atomic(
                db, runs=writes, meta_updates={"catalogue_order_json": order}
            )
        return hashes

    def legacy_read(*_args: object, **_kwargs: object) -> None:
        pytest.fail("A SQLite-backed access check read the legacy data.js publication")

    monkeypatch.setattr(key, "_seed_workspace", seed_sqlite)
    monkeypatch.setattr(admission, "published", legacy_read)
    monkeypatch.setattr(live_builder, "_read_library", legacy_read)
