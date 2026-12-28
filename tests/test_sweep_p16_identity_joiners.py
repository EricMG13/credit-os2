"""Q22: Signal display-name cleaning keeps ZWNJ/ZWJ like account names. Expected values by hand."""

from __future__ import annotations

import pytest

from deploy_workflow.signal import groups, identity
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.store import open_db

PERSIAN = "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"


def test_zwnj_is_kept():
    assert identity.clean_name(PERSIAN) == PERSIAN


def test_zwj_is_kept():
    assert identity.clean_name("a\u200db") == "a\u200db"


@pytest.mark.parametrize("raw", ["\u200c \u200d", "\u200c", " \u200d "])
def test_only_joiners_and_spaces_is_empty(raw):
    with pytest.raises(identity.IdentityError):
        identity.clean_name(raw)


@pytest.mark.parametrize("bad", ["\u200b", "\u202e", "\ufeff"])
def test_other_format_characters_are_still_dropped(bad):
    assert identity.clean_name(f"ab{bad}cd") == "abcd"


def test_invited_group_sees_member_added_by_exact_display_name(tmp_path):
    db = open_db(tmp_path)
    try:
        writer = User("Mara L", "writer")
        gid = groups.create_group(db, writer, "Desk", "invited")
        stored = groups.add_member(db, writer, gid, PERSIAN)
        assert stored == PERSIAN
        assert groups.can_see(db, PERSIAN, gid) is True
    finally:
        db.close()
