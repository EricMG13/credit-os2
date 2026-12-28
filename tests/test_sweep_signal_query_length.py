"""SIGNAL-Q-005: the host's query bound must fit the longest search the feed view uses."""

import urllib.parse
from pathlib import Path

from signal_app import Live

from deploy_workflow.signal import feedview, store


def test_the_longest_search_the_feed_view_reads_is_not_refused(tmp_path: Path) -> None:
    root = tmp_path / "root"
    store.open_db(root).close()
    live = Live(root, signed_in=True)
    try:
        _, token = live.create_account_session("Ada Admin", "admin")
        cookie = f"credit_os_session={token}"
        for text in ("\u00e9", "\U0001f600", "&"):  # 2-byte, 4-byte and a reserved character
            query = urllib.parse.urlencode(
                {
                    "view": "foryou",
                    "window": "1Y",
                    "market": "Distressed & LME",
                    "q": text * feedview.MAX_QUERY,
                }
            )
            status, _, body = live.call("GET", "/api/feed?" + query, cookie=cookie)
            assert status == 200, (text, body)
    finally:
        live.close()
