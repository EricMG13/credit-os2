"""Q-054: sealed run-local attachment choice does not depend on input order."""

from datetime import date
from itertools import permutations

from deploy_workflow.intel.news_pack import RunLocalEmailItem, _seal_local_attachments


def _item(name: str) -> RunLocalEmailItem:
    return RunLocalEmailItem("rl-1", "a" * 64, name, "2026-01-01T00:00:00Z", "s", "m", "p")


def test_duplicate_id_and_hash_seal_the_smallest_filename_in_any_order() -> None:
    items = [_item("second.eml"), _item("first.eml"), _item("third.eml")]
    for order in permutations(items):
        sealed = _seal_local_attachments(order, date(2026, 12, 1))
        assert [r["filename"] for r in sealed] == ["first.eml"]
