"""F-SIG-031 (D-SIG-005): the command line says what happened to a filing source it let go.
The rule is the 2026-11-25 issuers design, section 4: a source still proposed that was never
fetched and holds no story is deleted, any other is paused. Expected output is written by hand;
nothing is fetched (adding and removing an issuer reaches no network)."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

from test_signal_cli import run

from deploy_workflow.signal.store import open_db, sources


def _add(root: Path) -> None:
    assert run(root, "issuers", "add", "Altice USA", "--cik", "0001702780", "--by", "x")[0] == 0


def test_remove_says_what_happened_to_a_never_fetched_source(tmp_path):
    _add(tmp_path)
    code, out = run(tmp_path, "issuers", "remove", "1")
    assert (code, out) == (0, "issuer 1 removed; its filing source 1 is deleted\n")
    assert "Altice USA" not in run(tmp_path, "sources", "list")[1]


def test_a_replaced_never_fetched_source_is_deleted_and_the_new_one_waits(tmp_path):
    _add(tmp_path)
    code, out = run(tmp_path, "issuers", "edit", "1", "--cik", "0001260221")
    assert code == 0
    assert "is paused" not in out
    assert "its filing source 1 is deleted" in out
    assert "waits for the owner" in out
    # `sources list` prints no address, so the stored addresses are read.
    with closing(open_db(tmp_path)) as db:
        (url,) = (row["url"] for row in sources(db))
    assert "CIK=0001260221" in url


def test_an_approved_source_is_still_reported_as_paused(tmp_path):
    _add(tmp_path)
    assert run(tmp_path, "sources", "approve", "1")[0] == 0
    code, out = run(tmp_path, "issuers", "remove", "1")
    assert (code, out) == (0, "issuer 1 removed; its filing source 1 is paused\n")
    assert "paused" in run(tmp_path, "sources", "list")[1]
