"""Property checks for labels across page and session memory writes."""

from typing import Literal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from iq_1b_fixtures import iq_db
from test_iq_memory import NOW, PAGE, PRIVATE, PUBLIC, seed_session

from deploy_workflow.iq import memory
from deploy_workflow.iq.outbound import Label

Operation = tuple[bool, Literal["page", "public", "private"], Label | None, int]


@settings(max_examples=200)
@given(
    st.lists(
        st.tuples(
            st.booleans(),
            st.sampled_from(("page", "public", "private")),
            st.sampled_from((None, "public", "private")),
            st.integers(min_value=0, max_value=23),
        ),
        min_size=1,
        max_size=24,
    )
)
def test_label_only_rises(operations: list[Operation]) -> None:
    writers = {"page": PAGE, "public": PUBLIC, "private": PRIVATE}
    with iq_db() as db:
        seed_session(db, PUBLIC, "public")
        seed_session(db, PRIVATE, "private")
        db.commit()
        rows: list[memory.MemoryRow] = []
        for add, role, label, index in operations:
            writer = writers[role]
            if add or not rows:
                row = memory.add(db, writer, "Example P", now=NOW, label=label or "public")
                expected = "private" if role == "private" or label == "private" else "public"
                assert row.label == expected
                rows.append(row)
                continue

            slot = index % len(rows)
            old = rows[slot]
            change = memory.Edit(old.rev, "Example Q", label)
            if old.label == "private" and role == "public":
                with pytest.raises(memory.Missing):
                    memory.edit(db, old.id, writer, change, now=NOW)
            elif old.label == "private" and label == "public":
                with pytest.raises(memory.LabelLowered):
                    memory.edit(db, old.id, writer, change, now=NOW)
            else:
                new = memory.edit(db, old.id, writer, change, now=NOW)
                if old.label == "private" or label == "private" or role == "private":
                    assert new.label == "private"
                else:
                    assert new.label == "public"
                rows[slot] = new
            assert memory.listing(db, PAGE.owner_id) == tuple(rows)
