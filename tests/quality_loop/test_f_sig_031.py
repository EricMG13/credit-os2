"""F-SIG-031 (D-SIG-005): the command line says what happened to a filing source it let go.
The rule is the 2026-11-25 issuers design, section 4: a source still proposed that was never
fetched and holds no story is deleted, any other is paused. Expected output is written by hand;
nothing is fetched (adding and removing an issuer reaches no network)."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

from test_signal_cli import run

from deploy_workflow.signal.issuers import Form, add_issuer, get, remove_issuer
from deploy_workflow.signal.store import (
    _write_transaction,
    insert_source,
    open_db,
    propose_source,
    remove_source,
    set_source_state,
    sources,
)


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


def test_the_replacing_source_gets_its_own_number_and_the_old_number_approves_nothing(tmp_path):
    # D-SIG-064: source 1 was proposed by the add; the new CIK's proposal is source 2, so the
    # owner's "approve 1", written down for the old CIK, cannot approve the new one.
    _add(tmp_path)
    code, out = run(tmp_path, "issuers", "edit", "1", "--cik", "0001260221")
    said = "issuer 1 changed: Altice USA; its filing source 1 is deleted"
    assert (code, out) == (0, f"{said}; its filing source 2 waits for the owner\n")
    assert run(tmp_path, "sources", "approve", "1")[0] == 2
    with closing(open_db(tmp_path)) as db:
        assert [(row["id"], row["state"]) for row in sources(db)] == [(2, "proposed")]


def test_a_hand_proposal_does_not_take_a_deleted_filing_sources_number(tmp_path):
    _add(tmp_path)
    assert run(tmp_path, "issuers", "remove", "1")[0] == 0
    with closing(open_db(tmp_path)) as db:
        assert propose_source(db, "Wire", "news", "https://wire.example/feed", "x") == 2


def test_remove_source_retires_id_for_propose_source_and_insert_source(tmp_path):
    # Approved filing source -> unlinked & paused -> removed via remove_source -> never reused.
    paused_root = tmp_path / "paused"
    with closing(open_db(paused_root)) as db:
        first_issuer = add_issuer(db, Form("Alpha Corp", cik="0000000001"), "owner")
        first_source = get(db, first_issuer).source_id
        assert first_source == 1
        set_source_state(db, first_source, "approved")
        assert remove_issuer(db, first_issuer) == "paused"
        remove_source(db, first_source, with_stories=False)

        second_issuer = add_issuer(db, Form("Beta Corp", cik="0000000002"), "owner")
        second_source = get(db, second_issuer).source_id
        assert second_source == 2
        assert propose_source(db, "Wire", "news", "https://wire.example/feed", "x") == 3

    # Hand-proposed source removed via remove_source -> neither propose_source nor insert_source
    # reuses its ID.
    hand_root = tmp_path / "hand"
    with closing(open_db(hand_root)) as db:
        hand_id = propose_source(db, "Feed A", "news", "https://a.example/feed", "x")
        assert hand_id == 1
        remove_source(db, hand_id, with_stories=False)
        next_hand = propose_source(db, "Feed B", "news", "https://b.example/feed", "x")
        assert next_hand == 2
        remove_source(db, next_hand, with_stories=False)
        with _write_transaction(db):
            next_insert = insert_source(
                db,
                "SEC Filing",
                "filing",
                "https://sec.gov/cgi-bin/browse-edgar?CIK=0000000003",
                "x",
            )
        assert next_insert == 3
