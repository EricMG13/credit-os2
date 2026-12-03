"""P16 Q29: a joiner in the writer's display name must not stop an issuer being added.

The answer key is P16's Q22 rule (`identity.clean_name` keeps ZWNJ/ZWJ), expected values by hand.
"""

from __future__ import annotations

import pytest

from deploy_workflow.signal import identity, issuers
from deploy_workflow.signal.identity import clean_name
from deploy_workflow.signal.store import StoreError, open_db

PERSIAN = "می\u200cخواهم"


@pytest.fixture
def db(tmp_path):
    return open_db(tmp_path / "signal.db")


@pytest.mark.parametrize("who", [PERSIAN, "a\u200db"])
def test_joiner_named_writer_adds_issuer(db, who):
    assert clean_name(who) == who
    issuer_id = issuers.add_issuer(db, issuers.Form("Acme Holdings Inc"), who)
    stored = db.execute("SELECT created_by FROM issuers WHERE id=?", (issuer_id,)).fetchone()[0]
    assert stored == who


@pytest.mark.parametrize("who", ["\u200c \u200d", "\u200d", "ab\u200bcd", "ab\u202ecd"])
def test_names_clean_name_would_not_keep_are_still_refused(db, who):
    with pytest.raises(StoreError):
        issuers.add_issuer(db, issuers.Form("Acme Holdings Inc"), who)


REFUSAL = "who adds the issuer is at most 80 characters of plain text"


@pytest.mark.parametrize(
    "who",
    ["a" * 80 + "‍" * 1000, "a" * 79 + "‌" * 2, "a" * 81, "‍" + "a" * 80],
)
def test_bound_counts_joiners_in_the_stored_name(db, who):
    with pytest.raises(StoreError, match=REFUSAL):
        issuers.add_issuer(db, issuers.Form("Acme Holdings Inc"), who)


def test_name_of_exactly_the_bound_with_joiners_is_kept(db):
    who = "a" * 78 + "‍‌"
    issuer_id = issuers.add_issuer(db, issuers.Form("Acme Holdings Inc"), who)
    stored = db.execute("SELECT created_by FROM issuers WHERE id=?", (issuer_id,)).fetchone()[0]
    assert stored == who


@pytest.mark.parametrize("who", ["‌ ‍", "‍", "‌", " ‍ "])
def test_joiner_only_name_keeps_the_parents_refusal_text(db, who):
    with pytest.raises(StoreError, match=REFUSAL):
        issuers.add_issuer(db, issuers.Form("Acme Holdings Inc"), who)


@pytest.mark.parametrize("who", ["ab\x01cd", "a‍\x07", "ab\x7fcd"])
def test_control_character_is_refused(db, who):
    with pytest.raises(StoreError, match=REFUSAL):
        issuers.add_issuer(db, issuers.Form("Acme Holdings Inc"), who)


def test_local_joiner_set_matches_identity():
    assert {chr(c) for c in issuers._NO_JOINERS} == set(identity._JOINERS)
