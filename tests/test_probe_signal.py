"""Root-cause probe on main: how close the worst Signal store sits to its story budget."""

import test_signal_formats as formats
from signal_reader_check import reader_part  # noqa: F401 (autouse)

from deploy_workflow.signal import group_view, snapshot
from deploy_workflow.signal.store import open_db


def test_how_close_the_worst_store_is_to_its_budget(tmp_path, monkeypatch):
    db = open_db(tmp_path)
    with db:
        spare = formats._seed_stories(db)
        formats._seed_groups(db, spare)
        formats._seed_sources(db)
    formats._issuers_at_limits(db)
    real_paid, real_priority = snapshot._paid, snapshot._priority
    seen = {}

    def priority(held, focused):
        firsts = {ids[0] for ids in held.values() if ids}
        seen["firsts"] = firsts
        return real_priority(held, focused)

    def paid(order, costs, free, left):
        chosen = real_paid(order, costs, free, left)
        need = sum(costs[n] + 1 for n in seen["firsts"] - free if n in costs)
        seen.update(left=left, need=need, short=need - left)
        return chosen

    monkeypatch.setattr(snapshot, "_priority", priority)
    monkeypatch.setattr(snapshot, "_paid", paid)

    def measure(label):
        snap = formats._snap(snapshot.build(db, formats.MARA, formats.NOW, fmt=2))
        empty = [
            f"{kind}:{key}"
            for kind in ("issuers", "topics")
            for key, view in snap["feed"][kind].items()
            if not view["latest"]
        ]
        counts = {c["id"]: c["count"] for c in snap["channels"]["issuers"]}
        shown = [counts.get(name.split(":")[1]) for name in empty]
        print(
            f"PROBE signal {label}: left {seen['left']} need {seen['need']}"
            f" headroom {-seen['short']} empty {empty} their counts {shown}"
        )

    with monkeypatch.context() as patch:
        patch.setattr(group_view, "_membership", lambda _row, _viewer: {})
        measure("before PR 1228 (no group fields)")
    for length in (0, 5, 10, 20, 40, 60, 80, 120, 160):
        with db:
            db.execute("UPDATE groups SET description=?", ("d" * length,))
        measure(f"main, description of {length} letters")
    db.close()
