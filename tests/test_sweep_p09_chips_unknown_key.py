"""The unknown-key rule of ``credit_os_chips.scan`` stays linear in the cell length."""

import pytest

from deploy_workflow import credit_os_chips as chips

ROW = chips.Resolved("S1", None, "S1")
# cell -> (position, kind, source) of its one citation, with a row key "S1" to fall back on
CASES = {
    "Revenue rose, Acme Corp, page 3.": (25, "gap", None),
    "revenue rose, x, page 3.": (17, "issuer_page", "S1"),
    "Acme Corp,\npage 3": (11, "gap", None),
    "Acme Corp , page 3": (12, "gap", None),
    "A,page 3": (2, "gap", None),
    "Ärger, page 3": (7, "issuer_page", "S1"),
    "_A, page 3": (4, "issuer_page", "S1"),
    "9A, page 3": (4, "issuer_page", "S1"),
    "page 3, Acme": (0, "issuer_page", "S1"),
}


@pytest.mark.parametrize("text", list(CASES))
def test_unknown_key_cells_keep_their_output(text: str) -> None:
    found = [(at, loc["kind"], loc["source"]) for at, loc in chips.scan(text, None, ROW)]
    assert found == [CASES[text]]


class Counted(str):
    reads = 0

    def __getitem__(self, i):  # type: ignore[no-untyped-def]
        Counted.reads += 1
        return super().__getitem__(i)


def test_unknown_key_work_is_linear(monkeypatch: pytest.MonkeyPatch) -> None:
    text = " ".join(
        f"Revenue rose in the quarter, Acme Corp, page {i % 90 + 1} and margins fell."
        for i in range(200)
    )
    seen = [0]
    old = getattr(chips, "UNKNOWN_KEY", None)
    if old is not None:  # the regex form: every character it examines

        class Wrap:
            def search(self, t: str, pos: int, end: int):  # type: ignore[no-untyped-def]
                seen[0] += end - pos
                return old.search(t, pos, end)

        monkeypatch.setattr(chips, "UNKNOWN_KEY", Wrap())
        chips.scan(text, None, None)
    else:  # the walking form: every character it reads
        Counted.reads = 0
        chips.scan(Counted(text), None, None)
        seen[0] = Counted.reads
    assert seen[0] < 20_000
