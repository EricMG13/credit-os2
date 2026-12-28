"""Root-cause probe on main: what the group fields of PR 1228 cost the worst Signal store."""

import pytest
import test_signal_formats as formats
from signal_reader_check import reader_part  # noqa: F401 (autouse)

from deploy_workflow.signal import group_view, groups, snapshot
from deploy_workflow.signal.store import open_db


@pytest.fixture(scope="module")
def worst(tmp_path_factory):
    db = open_db(tmp_path_factory.mktemp("worst"))
    with db:
        spare = formats._seed_stories(db)
        formats._seed_groups(db, spare)
        formats._seed_sources(db)
    formats._issuers_at_limits(db)
    yield db
    db.close()


def _measure(db, monkeypatch, label):
    seen = {}
    real = snapshot._paid

    def paid(order, costs, free, left):
        chosen = real(order, costs, free, left)
        spent = sum(costs[n] + 1 for n in chosen - free)
        seen.update(left=left, spent=spent, stories=len(chosen), card=max(costs.values()))
        return chosen

    monkeypatch.setattr(snapshot, "_paid", paid)
    snap = formats._snap(snapshot.build(db, formats.MARA, formats.NOW, fmt=2))
    monkeypatch.setattr(snapshot, "_paid", real)
    empty = {
        kind: sum(not view["latest"] for view in snap["feed"][kind].values())
        for kind in ("issuers", "topics")
    }
    print(f"PROBE signal {label}: {seen} empty views {empty}")
    return empty["issuers"]


def test_the_group_fields_empty_the_last_issuer_views(worst, monkeypatch):
    now = _measure(worst, monkeypatch, "main")
    with monkeypatch.context() as patch:
        patch.setattr(group_view, "_membership", lambda _row, _viewer: {})
        without = _measure(worst, patch, "without the PR 1228 fields")
    with worst:
        worst.execute("UPDATE groups SET description=?", ("\U0001f4a3" * groups.MAX_DESCRIPTION,))
    longest = _measure(worst, monkeypatch, "main, descriptions at their limit")
    print("PROBE signal empties:", now, without, longest)
    assert now > 0 and without == 0 and longest >= now
