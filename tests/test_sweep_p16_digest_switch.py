"""Q11: the digest "In Signal" switch (spec 5.9) gates the digest rail unread mark."""

from __future__ import annotations

import pathlib
import sys
from datetime import UTC, datetime

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import signal_ai_fakes

from deploy_workflow.signal import digests, notif, snapshot, store
from deploy_workflow.signal.digests import Form
from deploy_workflow.signal.identity import User

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


def _with_digest(db, user: User) -> None:
    spec = digests.spec_from_form(
        db,
        user.name,
        Form("Brief", ["All stories"], "Weekly, Friday 07:00 UTC", "Up to 5 points", ""),
    )
    ident = digests.create(db, user.name, spec, NOW)
    digests.run_now(db, user.name, ident, NOW)


def _unread(db, user: User) -> bool:
    built = snapshot.build(db, user, NOW, service=snapshot.Service(ai=signal_ai_fakes.status_on()))
    return built["scenes"][0]["snapshot"]["channels"]["digests"][0]["unread"]


def test_digest_in_signal_switch_gates_the_unread_mark(tmp_path: pathlib.Path) -> None:
    db = store.open_db(tmp_path)
    mara, other = User("Mara L", "writer"), User("Sam K", "writer")
    _with_digest(db, mara)
    _with_digest(db, other)
    assert _unread(db, mara) is True  # default: on
    notif.set_switch(db, mara.name, "digest", "inSignal", False)
    assert _unread(db, mara) is False
    assert _unread(db, other) is True  # another user's switch is not this user's
    notif.set_switch(db, mara.name, "digest", "inSignal", True)
    assert _unread(db, mara) is True


def test_digest_on_desktop_switch_does_not_change_the_mark(tmp_path: pathlib.Path) -> None:
    db = store.open_db(tmp_path)
    mara = User("Mara L", "writer")
    _with_digest(db, mara)
    for on in (False, True):
        notif.set_switch(db, mara.name, "digest", "onDesktop", on)
        assert _unread(db, mara) is True
